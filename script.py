
from pathlib import Path
import os
import sys
import tempfile

from jinja2 import Environment


ROOT = Path(__file__).resolve().parent

OVERLAY = ROOT / "app/templates/broadcast/overlay.html"

CSS_FILE = (
    ROOT / "app/static/css/jliga-broadcast-unified.css"
)

MARK = "JLIGA_UNIFIED_VISUAL_2026_V1"


CSS = r"""
/* JLIGA_UNIFIED_VISUAL_2026_V1 */

/* ================================================
   ОБЩИЕ ЦВЕТА ШЕСТИ ТЕЛЕВИЗИОННЫХ СТИЛЕЙ
   ================================================ */

body.ju-original {
    --ju-accent: #c6d4e9;
    --ju-on: #14203c;
    --ju-surface: #192643;
    --ju-surface2: #0f1830;
    --ju-ink: #fff;
    --ju-muted: #c1cbdb;
    --ju-border: #7a96c055;
    --ju-radius: 8px;
    --ju-glow: #0008;
}

body.ju-jliga {
    --ju-accent: #c9f12d;
    --ju-on: #18233c;
    --ju-surface: #1b3052;
    --ju-surface2: #101b32;
    --ju-ink: #fff;
    --ju-muted: #c5d1e2;
    --ju-border: #c9f12d55;
    --ju-radius: 10px;
    --ju-glow: #0009;
}

body.ju-laliga {
    --ju-accent: #ff4d63;
    --ju-on: #fff;
    --ju-surface: #fff;
    --ju-surface2: #eef0f5;
    --ju-ink: #171924;
    --ju-muted: #525e70;
    --ju-border: #ff4d6355;
    --ju-radius: 18px;
    --ju-glow: #0005;
}

body.ju-bundesliga {
    --ju-accent: #e7192b;
    --ju-on: #fff;
    --ju-surface: #242427;
    --ju-surface2: #111113;
    --ju-ink: #fff;
    --ju-muted: #c9c9cd;
    --ju-border: #e7192b88;
    --ju-radius: 3px;
    --ju-glow: #0009;
}

body.ju-premier {
    --ju-accent: #00ff87;
    --ju-on: #3d195b;
    --ju-surface: #4a2066;
    --ju-surface2: #2d123f;
    --ju-ink: #fff;
    --ju-muted: #e1cee9;
    --ju-border: #00ff8766;
    --ju-radius: 15px;
    --ju-glow: #0009;
}

body.ju-champions {
    --ju-accent: #b4d1ff;
    --ju-on: #071633;
    --ju-surface: #16336d;
    --ju-surface2: #071431;
    --ju-ink: #fff;
    --ju-muted: #bdcce9;
    --ju-border: #b4d1ff77;
    --ju-radius: 14px;
    --ju-glow: #346aff44;
}


/* ================================================
   ВСЯ ИНФОРМАЦИОННАЯ ГРАФИКА
   МАТЧ / СРАВНЕНИЕ / ТАБЛИЦА / СОБЫТИЯ
   ЗАЯВКИ / ТРЕНЕРЫ / VAR / ПЕНАЛЬТИ
   ================================================ */

body[class*="ju-"] #scene #graphic:not(.hidden):not(.bt-manual-event) > .g-head {
    background: var(--ju-accent) !important;
    color: var(--ju-on) !important;
    border-radius: var(--ju-radius) var(--ju-radius) 0 0 !important;
    border: 1px solid var(--ju-border) !important;
    border-bottom: 0 !important;
}

body[class*="ju-"] #scene #graphic:not(.hidden):not(.bt-manual-event) > .g-body {
    background:
        linear-gradient(
            135deg,
            var(--ju-surface),
            var(--ju-surface2)
        ) !important;

    color: var(--ju-ink) !important;
    border: 1px solid var(--ju-border) !important;
    border-radius: 0 0 var(--ju-radius) var(--ju-radius) !important;
    box-shadow: 0 18px 35px var(--ju-glow) !important;
}

body[class*="ju-"] #scene #graphic .g-sub,
body[class*="ju-"] #scene #graphic .g-foot,
body[class*="ju-"] #scene #graphic .jtv-muted,
body[class*="ju-"] #scene #graphic .info-label {
    color: var(--ju-muted) !important;
}

body[class*="ju-"] #scene #graphic .g-table th,
body[class*="ju-"] #scene #graphic .compare-row strong,
body[class*="ju-"] #scene #graphic .list-num,
body[class*="ju-"] #scene #graphic .event-team,
body[class*="ju-"] #scene #graphic .event-minute {
    color: var(--ju-accent) !important;
}

body[class*="ju-"] #scene #graphic .g-table tr,
body[class*="ju-"] #scene #graphic .list-row,
body[class*="ju-"] #scene #graphic .info-row,
body[class*="ju-"] #scene #graphic .compare-row {
    border-color: var(--ju-border) !important;
}

body[class*="ju-"] #scene #graphic .g-table tbody tr.focus {
    background:
        color-mix(
            in srgb,
            var(--ju-accent) 13%,
            transparent
        ) !important;
}


/* ================================================
   КАРТОЧКИ СОБЫТИЙ
   ================================================ */

body[class*="ju-"] #scene #graphic .jtv-event,
body[class*="ju-"] #scene #graphic .jtv-events-row {
    border-color: var(--ju-border) !important;
    color: var(--ju-ink) !important;
}

body[class*="ju-"] #scene #graphic .jtv-event-symbol,
body[class*="ju-"] #scene #graphic .jl-events-pagination {
    color: var(--ju-accent) !important;
}

/* Жёлтая и красная карточки сохраняют свои цвета */

body[class*="ju-"] #scene #graphic .g-event.yellow .g-head {
    background: #ffd83d !important;
    color: #17223b !important;
}

body[class*="ju-"] #scene #graphic .g-event.red .g-head {
    background: #ef354a !important;
    color: #fff !important;
}


/* ================================================
   НИЖНЕЕ ТАБЛО
   ================================================ */

body[class*="ju-"] #scene #jlLowerBar .jl-lower-brand {
    background: var(--ju-surface2) !important;
}

body[class*="ju-"] #scene #jlLowerBar .jl-lower-team {
    background:
        linear-gradient(
            120deg,
            var(--ju-surface),
            var(--ju-surface2)
        ) !important;

    color: var(--ju-ink) !important;
    border-top: 2px solid var(--ju-border) !important;
}

body[class*="ju-"] #scene #jlLowerBar .jl-lower-center,
body[class*="ju-"] #scene #jlLowerBar .jl-lower-phase {
    background: var(--ju-accent) !important;
    color: var(--ju-on) !important;
}

body[class*="ju-"] #scene #jlLowerBar .jl-lower-clock {
    background: var(--ju-surface2) !important;
    color: var(--ju-ink) !important;
}


/* ================================================
   АВТОРЫ ГОЛОВ НАД НИЖНИМ ТАБЛО
   ================================================ */

body[class*="ju-"] #scene #jlLowerBar .jl-lower-goals {
    background:
        linear-gradient(
            120deg,
            var(--ju-surface),
            var(--ju-surface2)
        ) !important;

    color: var(--ju-ink) !important;

    border: 1px solid var(--ju-border) !important;
    border-top: 4px solid var(--ju-accent) !important;

    border-radius: var(--ju-radius) !important;
    box-shadow: 0 12px 28px var(--ju-glow) !important;
}

body[class*="ju-"] #scene #jlLowerBar .jl-lower-goal-row {
    border-color: var(--ju-border) !important;
    color: var(--ju-ink) !important;
}

body[class*="ju-"] #scene #jlLowerBar .jl-lower-goal-name {
    color: var(--ju-ink) !important;
}

body[class*="ju-"] #scene #jlLowerBar .jl-lower-goal-ball,
body[class*="ju-"] #scene #jlLowerBar .jl-lower-goal-minute {
    background: var(--ju-accent) !important;
    color: var(--ju-on) !important;
    border-radius: 6px !important;
}


/* ================================================
   ПОГОДА
   ================================================ */

body[class*="ju-"] #scene #weatherAlmaty {
    background:
        linear-gradient(
            125deg,
            var(--ju-surface),
            var(--ju-surface2)
        ) !important;

    color: var(--ju-ink) !important;

    border: 1px solid var(--ju-border) !important;
    border-left: 5px solid var(--ju-accent) !important;

    border-radius: var(--ju-radius) !important;
}

body[class*="ju-"] #scene #weatherAlmaty .weather-city {
    color: var(--ju-accent) !important;
}

body[class*="ju-"] #scene #weatherAlmaty .weather-description {
    color: var(--ju-muted) !important;
}


/* ================================================
   ТЕЛЕВИЗИОННЫЕ ГОЛЫ / КАРТОЧКИ / ЗАМЕНЫ
   ================================================ */

/* Их существующие анимации сохраняются */

body[class*="ju-"] #scene #btEvent:not(.hidden) .bt-event-top {
    border-bottom: 3px solid var(--ju-border);
}

body[class*="ju-"] #scene #btEvent:not(.hidden) .bt-event-body {
    box-shadow: 0 12px 26px var(--ju-glow);
}


/* ================================================
   ПЛАВНОСТЬ АНИМАЦИЙ
   ================================================ */

/*
   Изменяем только длительность и плавность.
   Не переносим заявки и остальные титры в центр.
*/

body[class*="ju-"] #scene #jlLowerBar,
body[class*="ju-"] #scene #weatherAlmaty,
body[class*="ju-"] #scene #graphic:not(.hidden) {
    animation-duration: .55s;
    animation-timing-function:
        cubic-bezier(.18, .85, .22, 1);
}

body[class*="ju-"] #scene #jlLowerBar .jl-lower-goals {
    animation-duration: .48s;
    animation-timing-function:
        cubic-bezier(.18, .85, .22, 1);
}

@media (prefers-reduced-motion: reduce) {
    body[class*="ju-"] #scene #graphic,
    body[class*="ju-"] #scene #jlLowerBar,
    body[class*="ju-"] #scene #weatherAlmaty {
        animation: none !important;
    }
}
"""


JS = """
<script id="jliga-unified-visual-profile">
(() => {
    "use strict";

    const params = new URLSearchParams(
        location.search
    );

    const selected = (
        params.get("style") || "original"
    ).toLowerCase();

    const aliases = {
        "default": "original",
        "original": "original",
        "jliga": "jliga",
        "jliga-tv": "jliga",
        "jliga_tv": "jliga",
        "laliga": "laliga",
        "spain": "laliga",
        "bundesliga": "bundesliga",
        "germany": "bundesliga",
        "premier": "premier",
        "england": "premier",
        "champions": "champions",
        "ucl": "champions"
    };

    const profile = aliases[selected] || "original";

    document.body.classList.add(
        "ju-" + profile
    );
})();
</script>
"""


def patch_overlay(source):
    if 'id="jliga-unified-visual-profile"' in source:
        return source

    if 'id="scene"' not in source:
        raise RuntimeError(
            "Не найдена эфирная сцена #scene"
        )

    if source.count("</head>") != 1:
        raise RuntimeError(
            "Не найден единственный </head>"
        )

    if source.count("</body>") != 1:
        raise RuntimeError(
            "Не найден единственный </body>"
        )

    stylesheet = (
        '<link rel="stylesheet" '
        'href="/static/css/'
        'jliga-broadcast-unified.css?v=20261206">'
    )

    source = source.replace(
        "</head>",
        stylesheet + "\n</head>",
        1
    )

    source = source.replace(
        "</body>",
        JS + "\n</body>",
        1
    )

    return source


def atomic_write(path, content):
    fd, temporary = tempfile.mkstemp(
        prefix=".jliga-unified-",
        dir=path.parent
    )

    try:
        with os.fdopen(
            fd,
            "w",
            encoding="utf-8"
        ) as output:
            output.write(content)

        os.replace(
            temporary,
            path
        )

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    if not OVERLAY.is_file():
        raise FileNotFoundError(
            f"Не найден файл: {OVERLAY}"
        )

    original = OVERLAY.read_text(
        encoding="utf-8-sig"
    )

    updated = patch_overlay(original)

    # Проверяем шаблон до изменения.
    Environment().parse(updated)

    previous_css = (
        CSS_FILE.read_text(encoding="utf-8")
        if CSS_FILE.exists()
        else None
    )

    if updated == original and previous_css == CSS:
        print("Единое оформление уже установлено.")
        return

    CSS_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    try:
        atomic_write(CSS_FILE, CSS)

        if updated != original:
            atomic_write(OVERLAY, updated)

    except Exception:
        if updated != original:
            atomic_write(OVERLAY, original)

        if previous_css is None:
            CSS_FILE.unlink(missing_ok=True)
        else:
            atomic_write(CSS_FILE, previous_css)

        raise

    print()
    print("ГОТОВО")
    print()
    print("Единое оформление добавлено:")
    print("- Верхнее и нижнее табло")
    print("- Авторы голов")
    print("- Матч и сравнение")
    print("- Турнирная таблица")
    print("- События матча")
    print("- Заявки и тренеры")
    print("- VAR и пенальти")
    print("- Погода")
    print("- Специальные эфирные события")
    print()
    print("Поддерживаются все 6 стилей.")
    print("Расположение графики сохранено.")
    print("API и база данных не изменены.")
    print("Новые резервные копии не создавались.")
    print()
    print("Перезапусти FastAPI и обнови OBS.")


if __name__ == "__main__":
    try:
        main()

    except Exception as error:
        print("ОШИБКА:", error)
        sys.exit(1)
