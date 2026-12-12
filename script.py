
# -*- coding: utf-8 -*-
"""Добавляет кнопку завершения матча в J-Liga Broadcast Studio."""

from pathlib import Path
from datetime import datetime
import ast
import os
import re
import subprocess
import shutil
import sys
import tempfile
import uuid

MARK = 'JLIGA_FINISH_MATCH_STUDIO_V2'

ROUTE = '''
    # JLIGA_FINISH_MATCH_STUDIO_V2
    @router.post("/sessions/{session_id}/finish-match")
    async def finish_match_from_studio(
        session_id: int,
        db: AsyncSession = Depends(get_db),
        operator: Any = Depends(require_operator),
    ):
        from app.models.enums import MatchStatus

        try:
            session = await BroadcastService.get_session(
                db, session_id, for_update=True,
            )
            match = await db.scalar(
                select(Match)
                .where(Match.id == session.match_id)
                .with_for_update()
            )
            if match is None:
                raise HTTPException(404, "Матч не найден")
            if match.status == MatchStatus.CANCELLED:
                raise HTTPException(
                    409, "Отменённый матч нельзя завершить"
                )

            if session.phase != "FINISHED":
                command = BroadcastCommandRequest(
                    action="SET_PHASE",
                    payload={"phase": "FINISHED"},
                    expected_revision=session.revision,
                )
                await BroadcastService.execute_command(
                    db=db,
                    session_id=session_id,
                    command=command,
                    operator_id=getattr(operator, "id", None),
                )

            session.clock_running = False
            session.clock_started_at = None
            match.status = MatchStatus.FINISHED

            if match.home_score is None:
                match.home_score = 0
            if match.away_score is None:
                match.away_score = 0

            session.home_score = match.home_score
            session.away_score = match.away_score

            await db.flush()
            response = await full_state(db, session)
            await db.commit()

        except Exception:
            await db.rollback()
            raise

        await broadcast_realtime.broadcast_state(
            session_id, response
        )
        return response

'''

BUTTON = '''
                <!-- JLIGA_FINISH_MATCH_STUDIO_V2 -->
                <button
                    type="button"
                    id="jligaFinishMatch"
                    class="btn wide spaced red"
                    style="
                        margin-top:12px;
                        background:#a42d33;
                        border-color:#a42d33
                    "
                >
                    ■ Завершить матч
                </button>

                <div class="hint">
                    Завершает официальный матч в базе данных
                    после подтверждения.
                </div>
'''

JS = r'''
// JLIGA_FINISH_MATCH_STUDIO_V2
let jligaFinishBusy = false;

$("jligaFinishMatch").addEventListener(
    "click",
    async () => {
        if (
            jligaFinishBusy ||
            commandBusy ||
            eventBusy
        ) return;

        if (!window.confirm(
            "Завершить официальный матч? " +
            "Таймер остановится, статус станет «Завершён», " +
            "добавление событий будет закрыто."
        )) return;

        const button = $("jligaFinishMatch");

        jligaFinishBusy = true;
        button.disabled = true;

        try {
            const updated = await api(
                `${BASE}/finish-match`,
                {
                    method: "POST"
                }
            );

            applyState(updated);

            button.disabled = true;
            button.textContent = "✓ Матч завершён";

            statusMessage(
                "Матч завершён. Статус сохранён в базе данных."
            );

        } catch (error) {
            button.disabled = false;

            statusMessage(
                "Ошибка завершения: " + error.message,
                true
            );

        } finally {
            jligaFinishBusy = false;
        }
    }
);
'''

STATE_JS = '''
    // JLIGA_FINISH_MATCH_STUDIO_V2
    // Актуальный статус из PostgreSQL.
    const jligaFinishButton = $("jligaFinishMatch");

    if (jligaFinishButton) {
        const finished =
            String(
                next.match_status || ""
            ).toUpperCase() === "FINISHED";

        jligaFinishButton.disabled = finished;

        jligaFinishButton.textContent = finished
            ? "✓ Матч завершён"
            : "■ Завершить матч";
    }
'''


def patch_backend(source):
    if MARK in source:
        return source

    if '"/sessions/{session_id}/finish-match"' in source:
        raise RuntimeError(
            "Маршрут завершения уже существует. "
            "Проверь его вручную."
        )

    # Находим границы функции full_state().
    start_match = re.search(
        r'(?m)^    async def full_state\s*\(',
        source
    )

    if not start_match:
        raise RuntimeError(
            "Не найдена функция full_state()."
        )

    remaining = source[start_match.end():]

    end_match = re.search(
        r'(?m)^    @router\.'
        r'(?:get|post|put|delete|patch)\(',
        remaining
    )

    if not end_match:
        raise RuntimeError(
            "Не удалось определить конец full_state()."
        )

    start = start_match.start()
    end = start_match.end() + end_match.start()

    block = source[start:end]

    # Добавляем статус сразу после условия if match.
    # Больше не ищем конкретную строку for side.
    block, count = re.subn(
        r'(?m)^(\s{8}if\s+match\s*:\s*\n)',
        (
            r'\1'
            '            result["match_status"] = '
            'getattr(match.status, "value", str(match.status))\n'
        ),
        block,
        count=1
    )

    if count != 1:
        raise RuntimeError(
            "В full_state() не найдено условие if match."
        )

    source = (
        source[:start] +
        block +
        source[end:]
    )

    # Добавляем отдельный защищённый API-маршрут.
    anchor = re.search(
        r'''(?m)^    @router\.put\(\s*'''
        r'''["']/sessions/\{session_id\}/display["']\s*\)''',
        source
    )

    if not anchor:
        raise RuntimeError(
            "Не найден маршрут /display."
        )

    source = (
        source[:anchor.start()] +
        ROUTE +
        source[anchor.start():]
    )

    ast.parse(source)

    return source


def patch_studio(source):
    if MARK in source:
        return source

    # Находим поле фазы по id, независимо
    # от расположения атрибутов и переносов строк.
    selector_pattern = (
        r'<select\b'
        r'''(?=[^>]*\bid\s*=\s*["']phase["'])'''
        r'[^>]*>[\s\S]*?</select>'
    )

    selector = re.search(
        selector_pattern,
        source,
        flags=re.I
    )

    selectors = re.findall(
        r'''<select\b(?=[^>]*\bid\s*=\s*["']phase["'])''',
        source,
        flags=re.I
    )

    if not selector or len(selectors) != 1:
        raise RuntimeError(
            "Не удалось однозначно найти выбор фазы матча."
        )

    # Вставляем кнопку под выбором фазы.
    source = (
        source[:selector.end()] +
        "\n" +
        BUTTON +
        source[selector.end():]
    )

    # Подключаем обработчик кнопки.
    handler = re.search(
        r'''(?m)^\s*\$\(["']phase["']\)\.onchange\s*=''',
        source
    )

    if not handler:
        raise RuntimeError(
            "Не найден обработчик phase.onchange."
        )

    source = (
        source[:handler.start()] +
        "\n" +
        JS +
        "\n" +
        source[handler.start():]
    )

    # Находим существующую функцию applyState.
    state_fn = re.search(
        r'(?m)^function applyState\s*'
        r'\(\s*next\s*\)\s*\{',
        source
    )

    if not state_fn:
        raise RuntimeError(
            "Не найдена функция applyState(next)."
        )

    state_end = source.find(
        "\n}",
        state_fn.end()
    )

    if state_end < 0:
        raise RuntimeError(
            "Не найден конец applyState(next)."
        )

    position = source.find(
        "state = next;",
        state_fn.end(),
        state_end
    )

    if position < 0:
        raise RuntimeError(
            "В applyState не найдено state = next."
        )

    position += len("state = next;")

    source = (
        source[:position] +
        "\n" +
        STATE_JS +
        source[position:]
    )

    from jinja2 import Environment

    Environment().parse(source)

    return source


def verify_js(html):
    node = shutil.which("node")

    if not node:
        print(
            "Node.js отсутствует: "
            "проверка JS пропущена."
        )
        return

    scripts = re.findall(
        r'<script\b[^>]*>(.*?)</script>',
        html,
        flags=re.I | re.S
    )

    with tempfile.TemporaryDirectory() as folder:
        for i, js in enumerate(scripts):
            # Заглушки применяются только
            # для синтаксической проверки.
            js = re.sub(
                r'\{\{.*?\}\}',
                '0',
                js,
                flags=re.S
            )

            js = re.sub(
                r'\{%.*?%\}',
                '',
                js,
                flags=re.S
            )

            if not js.strip():
                continue

            test = (
                Path(folder) /
                f"studio_{i}.js"
            )

            test.write_text(
                js,
                encoding="utf-8"
            )

            result = subprocess.run(
                [
                    node,
                    "--check",
                    str(test)
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace"
            )

            if result.returncode:
                raise RuntimeError(
                    "Ошибка синтаксиса JavaScript:\n" +
                    result.stderr[-1800:]
                )


def install(root):
    backend = (
        root /
        "app/api/v1/broadcast.py"
    )

    template_dir = (
        root /
        "app/templates"
    )

    if (
        not backend.is_file() or
        not template_dir.is_dir()
    ):
        raise RuntimeError(
            "Запусти script.py из корня J-Liga."
        )

    # Автоматически находим шаблон студии.
    studio_files = []

    for path in template_dir.rglob("*.html"):
        content = path.read_text(
            encoding="utf-8-sig"
        )

        if (
            'id="phase"' in content
            and "BROADCAST STUDIO" in content
        ):
            studio_files.append(path)

    if len(studio_files) != 1:
        raise RuntimeError(
            "Нужно найти ровно один шаблон студии. "
            f"Найдено: {len(studio_files)}."
        )

    paths = [
        backend,
        studio_files[0]
    ]

    before = [
        path.read_bytes()
        for path in paths
    ]

    sources = [
        data.decode("utf-8-sig")
        for data in before
    ]

    # Защита от повторной установки.
    if any(MARK in source for source in sources):
        if all(MARK in source for source in sources):
            print(
                "Уже установлено. "
                "Файлы не изменены."
            )
            return

        raise RuntimeError(
            "Обнаружена частичная установка. "
            "Файлы не изменены."
        )

    changed = [
        patch_backend(sources[0]),
        patch_studio(sources[1])
    ]

    verify_js(changed[1])

    outputs = []

    for raw, source in zip(before, changed):
        newline = (
            "\r\n"
            if b"\r\n" in raw
            else "\n"
        )

        bom = (
            b"\xef\xbb\xbf"
            if raw.startswith(b"\xef\xbb\xbf")
            else b""
        )

        outputs.append(
            bom +
            source.replace(
                "\r\n", "\n"
            ).replace(
                "\n", newline
            ).encode("utf-8")
        )

    # Резервные копии обоих файлов.
    backup = (
        root /
        ".jliga_backups" /
        (
            "finish_match_" +
            datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )
        )
    )

    for path, raw in zip(paths, before):
        destination = (
            backup /
            path.relative_to(root)
        )

        destination.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        destination.write_bytes(raw)

    temporary_files = []
    replaced = []

    try:
        for path, raw, output in zip(
            paths,
            before,
            outputs
        ):
            if path.read_bytes() != raw:
                raise RuntimeError(
                    "Файл изменён во время установки: " +
                    str(path)
                )

            temporary = path.with_name(
                path.name +
                "." +
                uuid.uuid4().hex +
                ".tmp"
            )

            temporary.write_bytes(output)
            temporary_files.append(temporary)

        for path, temporary in zip(
            paths,
            temporary_files
        ):
            os.replace(
                temporary,
                path
            )
            replaced.append(path)

    except Exception:
        for path, raw in zip(paths, before):
            if path in replaced:
                path.write_bytes(raw)
        raise

    finally:
        for temporary in temporary_files:
            temporary.unlink(missing_ok=True)

    print()
    print("ГОТОВО!")
    print('Добавлена кнопка «Завершить матч».')
    print("Резервная копия:", backup)
    print("Изменённые файлы:")

    for path in paths:
        print(" -", path.relative_to(root))

    print()
    print(
        "Перезапусти FastAPI "
        "и обнови студию через Ctrl+F5."
    )


if __name__ == "__main__":
    try:
        root = (
            Path(sys.argv[1]).expanduser().resolve()
            if len(sys.argv) > 1
            else Path(__file__).resolve().parent
        )

        install(root)

    except Exception as error:
        print(
            "ОШИБКА:",
            error,
            file=sys.stderr
        )
        sys.exit(1)
