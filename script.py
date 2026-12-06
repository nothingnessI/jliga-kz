
from pathlib import Path
from datetime import datetime
import shutil
import sys

from jinja2 import Environment


ROOT = Path(__file__).resolve().parent

OVERLAY = (
    ROOT / "app/templates/broadcast/overlay.html"
)

THEME = (
    ROOT / "app/templates/broadcast/_theme_overlay.html"
)

LOGO_SOURCE = ROOT / "main_logo.webp"

LOGO_DEST = (
    ROOT / "app/static/img/jliga-broadcast-logo.webp"
)

MARK = "JLIGA_FULL_NAMES_LEFT_LOGO_V1"


CSS = """
/* JLIGA_FULL_NAMES_LEFT_LOGO_V1 */

/* ==========================================
   ОФИЦИАЛЬНЫЙ ЛОГОТИП СЛЕВА
   ========================================== */

#scene #btScoreboard .bt-league,
#scene #scoreboard .brand {
    position: relative !important;

    display: flex !important;
    align-items: center !important;
    justify-content: center !important;

    flex: 0 0 76px !important;

    width: 76px !important;
    min-width: 76px !important;
    height: auto !important;

    padding: 5px !important;

    font-size: 0 !important;
    color: transparent !important;

    overflow: hidden !important;

    background-color: #182746 !important;
    background-image: none !important;
}

/* Вместо надписи LIGA показываем эмблему */

#scene #btScoreboard .bt-league::before,
#scene #scoreboard .brand::before {
    content: "" !important;

    display: block !important;

    flex: 0 0 58px !important;

    width: 58px !important;
    height: 58px !important;

    background:
        url('/static/img/jliga-broadcast-logo.webp')
        center / contain no-repeat !important;
}

/* Убираем дублирующие элементы */

#scene #btScoreboard .bt-league::after,
#scene #scoreboard .brand::after,
#scene #btScoreboard::after {
    display: none !important;
    content: none !important;
}


/* ==========================================
   ПОЛНЫЕ НАЗВАНИЯ КОМАНД
   ========================================== */

#scene #btScoreboard .bt-team,
#scene #scoreboard .team {
    display: flex !important;
    align-items: center !important;

    min-width: 215px !important;
    max-width: 480px !important;

    width: auto !important;

    flex: 0 1 auto !important;

    overflow: visible !important;

    gap: 9px !important;

    padding: 7px 15px !important;
}

/* Текст названий не обрезается */

#scene #btScoreboard .bt-team .bt-name,
#scene #scoreboard .team #home,
#scene #scoreboard .team #away {
    display: block !important;

    min-width: 0 !important;
    max-width: none !important;

    width: auto !important;

    flex: 0 1 auto !important;

    overflow: visible !important;

    text-overflow: clip !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;

    line-height: 1.06 !important;
    font-size: 20px !important;
}

/* Эмблемы и футболки не сжимаются */

#scene #btScoreboard .bt-team img,
#scene #scoreboard .team img,
#scene #btScoreboard .jliga-kit-shirt,
#scene #scoreboard .jliga-kit-shirt {
    flex-shrink: 0 !important;
}

/* Удаляем маленький логотип справа */

#scene #btScoreboard:not(.bt-jliga)::after {
    display: none !important;
    content: none !important;
}
"""


def change_one(source, old, new, description):
    count = source.count(old)

    if count != 1:
        raise RuntimeError(
            f"{description}: ожидалось 1 совпадение, "
            f"найдено {count}. Файлы не изменены."
        )

    return source.replace(old, new, 1)


def patch_overlay(source):
    if MARK in source:
        return source

    # Отмечаем установку, чтобы повторный запуск
    # не добавлял один и тот же код.

    source = change_one(
        source,
        "function displayScoreboard() {",
        (
            "// JLIGA_FULL_NAMES_LEFT_LOGO_V1\n"
            "function displayScoreboard() {"
        ),
        "Поиск displayScoreboard"
    )

    # Приоритет полного названия хозяев.
    # Раньше короткое название выбиралось первым.

    source = change_one(
        source,
        '''        state.home_team_short_name ||
        team("home").short_name ||''',
        '''        state.home_team_name ||
        team("home").name ||
        state.home_team_short_name ||
        team("home").short_name ||''',
        "Полное название HOME"
    )

    # Полное название гостей.

    source = change_one(
        source,
        '''        state.away_team_short_name ||
        team("away").short_name ||''',
        '''        state.away_team_name ||
        team("away").name ||
        state.away_team_short_name ||
        team("away").short_name ||''',
        "Полное название AWAY"
    )

    return source


def patch_theme(source):
    if MARK in source:
        return source

    # Телевизионное табло раньше копировало
    # уже укороченные названия из старого HTML.
    # Теперь получает полное название из state.

    old = '''        logo("home-logo", "homeLogo");'''

    new = '''        // JLIGA_FULL_NAMES_LEFT_LOGO_V1
        // Показываем настоящие названия команд.

        const currentMatch = model();

        if (currentMatch) {
            setText(
                "home-name",
                currentMatch.display_home_name ||
                currentMatch.home_team_name ||
                currentMatch.home_team_short_name ||
                "HOME"
            );

            setText(
                "away-name",
                currentMatch.display_away_name ||
                currentMatch.away_team_name ||
                currentMatch.away_team_short_name ||
                "AWAY"
            );
        }

        logo("home-logo", "homeLogo");'''

    source = change_one(
        source,
        old,
        new,
        "Синхронизация названий в TV"
    )

    # Добавляем CSS.
    # Селекторы имеют повышенный приоритет,
    # чтобы перекрыть предыдущие стили.

    source = change_one(
        source,
        "</style>",
        CSS + "\n</style>",
        "Стили телевизионного табло"
    )

    return source


def main():
    paths = (
        OVERLAY,
        THEME
    )

    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(
                f"Не найден файл: {path}"
            )

    # Логотип можно положить рядом со script.py.
    # Если он уже установлен в static/img,
    # повторное копирование не требуется.

    if (
        not LOGO_SOURCE.is_file()
        and not LOGO_DEST.is_file()
    ):
        raise FileNotFoundError(
            "Не найден main_logo.webp. "
            "Положи его рядом со script.py "
            "или в app/static/img/"
            "jliga-broadcast-logo.webp"
        )

    originals = {
        path: path.read_text(
            encoding="utf-8-sig"
        )
        for path in paths
    }

    updated = {
        OVERLAY: patch_overlay(
            originals[OVERLAY]
        ),

        THEME: patch_theme(
            originals[THEME]
        )
    }

    # Проверяем синтаксис Jinja2
    # ещё до изменения файлов.

    environment = Environment()

    for path in paths:
        environment.parse(
            updated[path]
        )

    changed = {
        path: updated[path]
        for path in paths
        if updated[path] != originals[path]
    }

    logo_changed = (
        LOGO_SOURCE.is_file()
        and (
            not LOGO_DEST.is_file()
            or LOGO_SOURCE.read_bytes()
            != LOGO_DEST.read_bytes()
        )
    )

    if not changed and not logo_changed:
        print(
            "Изменения уже установлены."
        )
        return

    stamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )

    backups = {}
    created = []

    try:
        # Создаём резервные копии.

        affected = list(changed)

        if logo_changed:
            affected.append(LOGO_DEST)

        for path in affected:
            if path.exists():
                backup = path.with_name(
                    path.name
                    + ".backup-"
                    + stamp
                )

                shutil.copy2(
                    path,
                    backup
                )

                backups[path] = backup

            else:
                created.append(path)

        # Устанавливаем настоящий логотип.

        if logo_changed:
            LOGO_DEST.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            shutil.copy2(
                LOGO_SOURCE,
                LOGO_DEST
            )

            print(
                "Логотип:",
                LOGO_DEST.relative_to(ROOT)
            )

        # Обновляем шаблоны.

        for path, content in changed.items():
            path.write_text(
                content,
                encoding="utf-8"
            )

            print(
                "Изменён:",
                path.relative_to(ROOT)
            )

    except Exception:
        # Восстановление при ошибке записи.

        for path, backup in backups.items():
            shutil.copy2(
                backup,
                path
            )

        for path in created:
            path.unlink(
                missing_ok=True
            )

        raise

    print()
    print("Готово!")
    print()
    print("Официальный логотип J-LIGA слева.")
    print("Текстовый блок LIGA заменён.")
    print("Полные названия команд включены.")
    print("Дублирующий логотип справа скрыт.")
    print()
    print("Счёт и таймер не изменены.")
    print("Стили лиг сохранены.")
    print()
    print("Перезапусти FastAPI.")
    print("Обнови студию и OBS/vMix.")


if __name__ == "__main__":
    try:
        main()

    except Exception as error:
        print()
        print("ОШИБКА:", error)
        sys.exit(1)
