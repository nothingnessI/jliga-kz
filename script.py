
# -*- coding: utf-8 -*-
"""J-Liga: умные подсказки игроков и инструкция тренерам."""

from pathlib import Path
from datetime import datetime
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parent
MARK = "JLIGA_SMART_HINTS_SAFE_V2"

API = r'''

# JLIGA_SMART_HINTS_SAFE_V2
@router.get("/players/smart-hints")
async def jliga_smart_player_hints(
    first: str = Query(default="", max_length=100),
    last: str = Query(default="", max_length=100),
    q: str = Query(default="", max_length=100),
    birth_date: str = Query(default="", max_length=10),
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):
    from datetime import date as _date
    from difflib import SequenceMatcher

    def norm(s):
        return " ".join(
            (s or "").casefold().replace("ё", "е").split()
        )

    f, l, query = norm(first), norm(last), norm(q)

    birthday = None
    if birth_date:
        try:
            birthday = _date.fromisoformat(birth_date)
        except ValueError:
            raise HTTPException(422, "Неверная дата рождения")

    tokens = [
        s for s in (f, l, *query.split())
        if len(s) >= 2
    ]

    if not tokens and birthday is None:
        return []

    conditions = []

    if birthday is not None:
        conditions.append(
            Player.date_of_birth == birthday
        )

    for token in tokens:
        escaped = (
            token[:45]
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )

        mask = "%" + escaped + "%"

        conditions.extend([
            Player.first_name.ilike(mask, escape="\\"),
            Player.last_name.ilike(mask, escape="\\"),
        ])

    candidates = list(
        (await db.scalars(
            select(Player)
            .where(or_(*conditions))
            .limit(2500)
        )).all()
    )

    # Дополнительный поиск при опечатках.
    if tokens and len(candidates) < 15:
        extra = (
            await db.scalars(
                select(Player)
                .order_by(Player.id.desc())
                .limit(3000)
            )
        ).all()

        ids = {x.id for x in candidates}

        candidates.extend(
            p for p in extra
            if p.id not in ids
        )

    def sim(a, b):
        if not a or not b:
            return 0.0

        return SequenceMatcher(None, a, b).ratio()

    found = []

    for p in candidates:
        pf = norm(p.first_name)
        pl = norm(p.last_name)

        sf = sim(f, pf)
        sl = sim(l, pl)

        qt = max(
            [sim(t, pf) for t in query.split()]
            + [sim(t, pl) for t in query.split()]
            + [0]
        )

        same_date = (
            birthday is not None
            and p.date_of_birth == birthday
        )

        full = max(
            sim(query, pf + " " + pl),
            sim(query, pl + " " + pf),
        )

        score = (
            sf * 35
            + sl * 35
            + max(qt * 38, full * 60)
        )

        if same_date:
            score += 50
        elif birthday is not None:
            score -= 10

        same_f = bool(f) and sf > 0.92
        same_l = bool(l) and sl > 0.92

        if same_date and same_f and same_l:
            reason = "Совпадают ФИО и дата рождения"
            score += 80

        elif same_date and same_l and bool(f):
            reason = (
                "Совпали фамилия и дата рождения — "
                "проверьте имя"
            )
            score += 55

        elif same_date and same_f and bool(l):
            reason = (
                "Совпали имя и дата рождения — "
                "проверьте фамилию"
            )
            score += 55

        elif same_f and same_l and birthday is not None:
            reason = (
                "Совпадает ФИО — "
                "проверьте дату рождения"
            )
            score += 50

        elif same_date:
            reason = (
                "Совпала дата рождения — "
                "внимательно сверьте ФИО"
            )

        elif max(sf, sl, qt, full) >= 0.69:
            reason = (
                "Похожее написание — "
                "проверьте данные игрока"
            )

        else:
            continue

        found.append((score, p, reason))

    found.sort(
        key=lambda x: (-x[0], x[1].id)
    )

    return [
        {
            "id": p.id,
            "first_name": p.first_name,
            "last_name": p.last_name,
            "birth_date": (
                p.date_of_birth.isoformat()
                if p.date_of_birth else None
            ),
            "position": enum_value(p.position),
            "photo_url": p.photo_url,
            "reason": reason,
        }
        for _, p, reason in found[:12]
    ]
'''

GUIDE = '''
<details id="jl-smart-guide"
         class="mb-3 p-3 rounded"
         style="background:#edf4ff;border:1px solid #b8d4ff"
         open>
  <summary style="cursor:pointer;font-weight:700;color:#174d96">
    Как найти игрока в базе — инструкция для тренера
  </summary>

  <div class="mt-3">
    <p>
      <strong>
        Перед добавлением нового игрока проверьте базу!
      </strong>
      Поиск помогает даже при ошибках в написании.
    </p>

    <ol>
      <li>
        Введите имя или фамилию в поле
        «Найти существующего игрока».
      </li>
      <li>
        Заполните имя, фамилию и
        <strong>дату рождения</strong> ниже.
        Подсказки обновятся автоматически.
      </li>
      <li>
        Если ошиблись в имени — ищите по фамилии
        и дате рождения. Если в фамилии —
        по имени и дате рождения.
      </li>
      <li>
        Сообщение «Совпали фамилия и дата рождения»
        означает, что имя необходимо перепроверить.
      </li>
      <li>
        Сравните ФИО и дату с документами игрока.
        Нажмите на подходящего кандидата,
        затем заполните номер, позицию и фотографию.
      </li>
    </ol>

    <p class="mb-0 text-danger">
      <strong>Важно:</strong>
      похожее написание не доказывает,
      что это тот же игрок. Не выбирайте чужую карточку.
    </p>
  </div>
</details>
'''

JS = r'''
<script>
// JLIGA_SMART_HINTS_SAFE_V2
(() => {
    "use strict";

    const timers = new WeakMap();
    const versions = new WeakMap();

    function field(card, selector) {
        return (
            card.querySelector(selector)?.value?.trim()
            || ""
        );
    }

    function pane(card) {
        let element = card.querySelector(
            ".jl-smart-results"
        );

        if (element) return element;

        element = document.createElement("div");

        element.className =
            "jl-smart-results mt-2 border rounded d-none";

        element.style.cssText =
            "background:white;" +
            "max-height:310px;overflow:auto;";

        const old = card.querySelector(
            ".search-results"
        );

        (
            old ||
            card.querySelector(".player-search")
        ).after(element);

        return element;
    }

    function choose(card, player) {
        const search = card.querySelector(
            ".player-search"
        );

        const oldResults = card.querySelector(
            ".search-results"
        );

        if (!search || !oldResults) return;

        const fields = [
            [".player-first", player.first_name],
            [".player-last", player.last_name],
            [".player-birth", player.birth_date],
        ];

        for (const [selector, value] of fields) {
            const input = card.querySelector(selector);

            if (input) {
                input.value = value || "";
            }
        }

        // Сохраняем связь с игроком из базы.
        card.dataset.existingId = String(player.id);

        const position = card.querySelector(
            ".player-position"
        );

        if (
            position &&
            !position.value &&
            player.position
        ) {
            position.value = player.position;
        }

        // Не перезаписываем фото, если тренер
        // уже добавил новое.
        const photo = card.querySelector(
            ".player-photo"
        );

        if (
            photo &&
            !photo.value &&
            player.photo_url
        ) {
            photo.value = player.photo_url;

            const preview = card.querySelector(
                ".player-photo-preview"
            );

            const empty = card.querySelector(
                ".player-photo-placeholder"
            );

            if (preview) {
                preview.src = player.photo_url;
                preview.classList.remove("d-none");
            }

            empty?.classList.add("d-none");
        }

        // Запрещаем изменять личность
        // выбранного существующего игрока.
        for (const selector of [
            ".player-first",
            ".player-last",
            ".player-birth"
        ]) {
            const input = card.querySelector(selector);

            if (input) {
                input.readOnly = true;
            }
        }

        const note = card.querySelector(
            ".existing-note"
        );

        if (note) {
            note.textContent =
                "Выбран игрок из базы (ID " +
                player.id +
                "). ФИО и дату рождения менять нельзя.";
        }

        search.value = "";
        oldResults.classList.add("d-none");
        pane(card).classList.add("d-none");

        if (typeof persistDraft === "function") {
            persistDraft();
        }
    }

    async function run(card) {
        if (
            !card.isConnected ||
            card.dataset.existingId
        ) return;

        const first = field(card, ".player-first");
        const last = field(card, ".player-last");
        const q = field(card, ".player-search");
        const birth_date = field(
            card,
            ".player-birth"
        );

        const box = pane(card);

        if (
            !birth_date &&
            ![first, last, q].some(s => s.length >= 2)
        ) {
            box.classList.add("d-none");
            return;
        }

        const version = (
            versions.get(card) || 0
        ) + 1;

        versions.set(card, version);

        try {
            const params = new URLSearchParams({
                first,
                last,
                q,
                birth_date
            });

            const data = await apiRequest(
                "/players/smart-hints?" +
                params.toString()
            );

            if (
                !card.isConnected ||
                versions.get(card) !== version ||
                card.dataset.existingId
            ) return;

            box.replaceChildren();

            if (!data.length) {
                const empty = document.createElement(
                    "div"
                );

                empty.className =
                    "p-2 text-muted small";

                empty.textContent =
                    "Похожих игроков не найдено. " +
                    "Проверьте другие варианты написания.";

                box.append(empty);
            }

            for (const player of data) {
                const button = document.createElement(
                    "button"
                );

                button.type = "button";

                button.className =
                    "btn btn-light w-100 text-start " +
                    "border-bottom rounded-0";

                const name = document.createElement(
                    "strong"
                );

                name.textContent =
                    player.last_name + " " +
                    player.first_name + " · " +
                    (
                        player.birth_date ||
                        "дата неизвестна"
                    );

                const reason = document.createElement(
                    "span"
                );

                reason.className =
                    "d-block text-muted small";

                reason.textContent = player.reason;

                button.append(name, reason);

                button.addEventListener(
                    "click",
                    () => choose(card, player)
                );

                box.append(button);
            }

            box.classList.remove("d-none");

        } catch (error) {
            if (
                versions.get(card) !== version
            ) return;

            box.textContent =
                "Не удалось получить подсказки: " +
                error.message;

            box.classList.remove("d-none");
        }
    }

    function schedule(card) {
        clearTimeout(timers.get(card));

        timers.set(
            card,
            setTimeout(() => run(card), 350)
        );
    }

    document.addEventListener("input", event => {
        if (!event.target.matches(
            ".player-first," +
            ".player-last," +
            ".player-birth," +
            ".player-search"
        )) return;

        const card = event.target.closest(
            ".player-card"
        );

        if (card) schedule(card);
    });

    document.addEventListener("change", event => {
        if (!event.target.matches(
            ".player-first," +
            ".player-last," +
            ".player-birth"
        )) return;

        const card = event.target.closest(
            ".player-card"
        );

        if (card) schedule(card);
    });
})();
</script>
'''


def patch_api(source):
    if MARK in source:
        return source

    # Никакой зависимости от /players/search.
    # Новый маршрут добавляем отдельно.
    if re.search(
        r"""@router\.get\s*\(\s*["']/players/smart-hints["']""",
        source,
    ):
        raise RuntimeError(
            "Маршрут /players/smart-hints уже существует "
            "без метки. Не перезаписываю его."
        )

    required = [
        "router",
        "get_current_coach",
        "Player",
        "select",
        "or_",
        "enum_value",
        "Query",
    ]

    missing = [
        item for item in required
        if item not in source
    ]

    if missing:
        raise RuntimeError(
            "coach.py: не найдены зависимости: " +
            ", ".join(missing)
        )

    result = source.rstrip() + "\n" + API + "\n"

    ast.parse(result)

    return result


def patch_html(source):
    if MARK in source:
        return source

    if not re.search(
        r"""id\s*=\s*["']playersContainer["']""",
        source,
    ):
        raise RuntimeError(
            "В coach_panel.html нет контейнера игроков"
        )

    if (
        ".player-search" not in source
        or ".player-first" not in source
    ):
        raise RuntimeError(
            "Не найдены поля поиска игроков"
        )

    # Инструкция над списком игроков.
    source, count = re.subn(
        r"""(<div\b[^>]*\bid=["']playersContainer["'][^>]*>)""",
        lambda match: GUIDE + match.group(1),
        source,
        count=1,
        flags=re.I,
    )

    if count != 1:
        raise RuntimeError(
            "Невозможно добавить инструкцию"
        )

    # Подключаем отдельный обработчик,
    # не удаляя существующие функции.
    source, count = re.subn(
        r"</body\s*>",
        lambda match: JS + "\n" + match.group(0),
        source,
        count=1,
        flags=re.I,
    )

    if count != 1:
        raise RuntimeError(
            "Не найден единственный тег </body>"
        )

    from jinja2 import Environment

    Environment().parse(source)

    return source


def check_js():
    node = shutil.which("node")

    if not node:
        print(
            "Node.js не найден: проверка "
            "JavaScript пропущена."
        )
        return

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "smart.js"

        path.write_text(
            JS.replace("<script>", "")
            .replace("</script>", ""),
            encoding="utf-8",
        )

        result = subprocess.run(
            [
                node,
                "--check",
                str(path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        if result.returncode:
            raise RuntimeError(
                "Ошибка JavaScript:\n" +
                result.stderr
            )


def main():
    root = (
        Path(sys.argv[1]).expanduser().resolve()
        if len(sys.argv) > 1
        else ROOT
    )

    paths = [
        root / "app/api/v1/endpoints/coach.py",
        root / "app/templates/coach_panel.html",
    ]

    for path in paths:
        if not path.is_file():
            raise RuntimeError(
                f"Не найден файл: {path}"
            )

    original = [
        path.read_bytes()
        for path in paths
    ]

    sources = [
        content.decode("utf-8-sig")
        for content in original
    ]

    updated = [
        patch_api(sources[0]),
        patch_html(sources[1]),
    ]

    if updated == sources:
        print("Исправление уже установлено.")
        return

    # Защита от частичной установки.
    if (
        (updated[0] == sources[0])
        != (updated[1] == sources[1])
    ):
        raise RuntimeError(
            "Обнаружена частичная установка. "
            "Файлы не изменены."
        )

    check_js()

    outputs = []

    for before, after in zip(
        original,
        updated
    ):
        newline = (
            "\r\n"
            if b"\r\n" in before
            else "\n"
        )

        bom = (
            b"\xef\xbb\xbf"
            if before.startswith(b"\xef\xbb\xbf")
            else b""
        )

        outputs.append(
            bom +
            after.replace(
                "\r\n", "\n"
            ).replace(
                "\n", newline
            ).encode("utf-8")
        )

    # Резервные копии обоих файлов.
    backup_dir = (
        root /
        ".jliga_backups" /
        (
            "smart_hints_" +
            datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )
        )
    )

    for path, data in zip(paths, original):
        backup = (
            backup_dir /
            path.relative_to(root)
        )

        backup.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        backup.write_bytes(data)

    temporary_files = []

    try:
        for path, before, output in zip(
            paths,
            original,
            outputs,
        ):
            if path.read_bytes() != before:
                raise RuntimeError(
                    "Исходный файл изменился: " +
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
            temporary_files,
        ):
            os.replace(
                temporary,
                path
            )

    except Exception:
        # Возвращаем первоначальное содержимое
        # при ошибке записи.
        for path, before in zip(
            paths,
            original
        ):
            if path.read_bytes() != before:
                path.write_bytes(before)

        raise

    finally:
        for temporary in temporary_files:
            temporary.unlink(
                missing_ok=True
            )

    print()
    print("ГОТОВО!")
    print("Умные подсказки игроков установлены.")
    print("Инструкция для тренеров добавлена.")
    print("Резервная копия:", backup_dir)
    print()
    print(
        "Перезапусти FastAPI и обнови "
        "кабинет тренера через Ctrl+F5."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(
            "ОШИБКА:",
            error,
            file=sys.stderr,
        )
        sys.exit(1)
