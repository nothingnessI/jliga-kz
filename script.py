
from pathlib import Path
from datetime import datetime
import re
import shutil
import sys


ROOT = Path(__file__).resolve().parent

OVERLAY = (
    ROOT
    / "app"
    / "templates"
    / "broadcast"
    / "overlay.html"
)

MARKER = "JLIGA_SCORE_REFRESH_V2"

UPDATE_CODE = """
        // JLIGA_SCORE_REFRESH_V2
        // Синхронизируем счёт со свежим состоянием сервера.

        const scoreChanged = state && (
            Number(latest.home_score) !==
                Number(state.home_score) ||
            Number(latest.away_score) !==
                Number(state.away_score)
        );

        const revisionChanged = state && (
            Number.isFinite(Number(latest.revision)) &&
            Number.isFinite(Number(state.revision)) &&
            Number(latest.revision) >
                Number(state.revision)
        );

        if (scoreChanged || revisionChanged) {
            applyState(latest);
            return;
        }
"""


def patch_overlay(source):
    if MARKER in source:
        return source, False

    function_pattern = re.compile(
        r"async\s+function\s+refreshDisplaySettings"
        r"\s*\(\s*\)\s*\{"
    )

    matches = list(
        function_pattern.finditer(source)
    )

    if len(matches) != 1:
        raise RuntimeError(
            "Не найдена единственная функция "
            "refreshDisplaySettings(). "
            "Файл не изменён."
        )

    start = matches[0].start()

    # Определяем конец участка синхронизации,
    # не опираясь на форматирование setInterval.
    next_section = source.find(
        "/* ============================================",
        matches[0].end(),
    )

    if next_section < 0:
        raise RuntimeError(
            "Не найдена граница раздела START. "
            "Файл не изменён."
        )

    fragment = source[start:next_section]

    anchor_pattern = re.compile(
        r"const\s+latest\s*=\s*await\s+"
        r"response\.json\s*\(\s*\)\s*;"
    )

    anchors = list(
        anchor_pattern.finditer(fragment)
    )

    if len(anchors) != 1:
        raise RuntimeError(
            "Не удалось найти чтение ответа API "
            "в refreshDisplaySettings(). "
            "Файл не изменён."
        )

    anchor = anchors[0]

    # Вставляем проверку изменения счёта сразу
    # после получения свежего JSON.
    fragment = (
        fragment[:anchor.end()]
        + "\n"
        + UPDATE_CODE
        + fragment[anchor.end():]
    )

    updated = (
        source[:start]
        + fragment
        + source[next_section:]
    )

    # Ускоряем уже существующий цикл обновления.
    # Поддерживаются переносы строк и пробелы.
    interval_pattern = re.compile(
        r"setInterval\s*\(\s*"
        r"refreshDisplaySettings\s*,\s*"
        r"\d+\s*\)"
    )

    updated, count = interval_pattern.subn(
        "setInterval(refreshDisplaySettings, 1000)",
        updated,
        count=1,
    )

    if count != 1:
        raise RuntimeError(
            "Не найден существующий таймер "
            "refreshDisplaySettings(). "
            "Файл не изменён."
        )

    # Проверяем, что главная функция отрисовки
    # и функция обновления состояния сохранились.
    required = (
        "function applyState(next)",
        "function displayScoreboard()",
        "function refreshDisplaySettings()",
        "JLIGA_SCORE_REFRESH_V2",
    )

    for item in required:
        if item not in updated:
            raise RuntimeError(
                f"Проверка не пройдена: {item}. "
                "Файл не изменён."
            )

    return updated, True


def main():
    if not OVERLAY.is_file():
        raise FileNotFoundError(
            f"Не найден файл: {OVERLAY}"
        )

    original = OVERLAY.read_text(
        encoding="utf-8-sig"
    )

    updated, changed = patch_overlay(
        original
    )

    if not changed:
        print(
            "Исправление уже установлено."
        )
        return

    timestamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )

    backup = OVERLAY.with_name(
        OVERLAY.name
        + ".backup-"
        + timestamp
    )

    shutil.copy2(
        OVERLAY,
        backup
    )

    try:
        OVERLAY.write_text(
            updated,
            encoding="utf-8"
        )

    except Exception:
        shutil.copy2(
            backup,
            OVERLAY
        )
        raise

    print()
    print("Исправление установлено.")
    print()
    print(
        "Изменён:",
        OVERLAY.relative_to(ROOT)
    )
    print(
        "Резервная копия:",
        backup.name
    )
    print()
    print("Синхронизация счёта: каждые 1 секунду.")
    print("Отдельный второй таймер не добавляется.")
    print("Табло и телевизионные стили сохранены.")
    print()
    print("Перезапусти FastAPI.")
    print("Обнови студию и источник OBS.")


if __name__ == "__main__":
    try:
        main()

    except Exception as error:
        print()
        print("ОШИБКА:", error)
        print(
            "Если проверка завершилась неудачно, "
            "файл не должен был измениться."
        )
        sys.exit(1)
