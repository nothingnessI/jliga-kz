
from pathlib import Path
from datetime import datetime
import shutil
import re


ROOT = Path(__file__).resolve().parent

FILE = (
    ROOT
    / "app"
    / "templates"
    / "broadcast"
    / "_theme_overlay.html"
)

MARKER = "J-LIGA THEME LOGO VISIBILITY FIX V3"


def main():
    if not FILE.is_file():
        raise FileNotFoundError(
            f"Не найден файл: {FILE}"
        )

    original = FILE.read_text(encoding="utf-8-sig")

    if MARKER in original:
        print("Исправление уже установлено.")
        return

    old_logo = '''    function logo(key, fromId) {
        const src = el(fromId)?.getAttribute("src") || "";
        const image = get(key);

        if (!image) return;

        if (!src) {
            image.hidden = true;
            image.removeAttribute("src");
            return;
        }

        image.hidden = false;

        if (image.getAttribute("src") !== src) {
            image.setAttribute("src", src);
        }
    }'''

    new_logo = '''    function logo(key, fromId) {
        const image = get(key);

        if (!image) return;

        const s = model();

        // Учитываем переключатель из Broadcast Studio.
        const showLogos =
            s?.display_show_logos !== false;

        if (!showLogos) {
            image.hidden = true;
            image.style.setProperty(
                "display",
                "none",
                "important"
            );
            return;
        }

        const src =
            el(fromId)?.getAttribute("src") || "";

        if (!src) {
            image.hidden = true;
            image.style.removeProperty("display");
            image.removeAttribute("src");
            return;
        }

        // Возвращаем логотип, когда галочка включена.
        image.hidden = false;
        image.style.removeProperty("display");

        if (image.getAttribute("src") !== src) {
            image.setAttribute("src", src);
        }
    }'''

    old_sync = '''    function syncScore() {
        const visible = isVisible();
        scorebug.classList.toggle("bt-off", !visible);'''

    new_sync = '''    function syncScore() {
        const visible = isVisible();

        // J-LIGA THEME LOGO VISIBILITY FIX V3
        const showLogos =
            model()?.display_show_logos !== false;

        scorebug.classList.toggle(
            "bt-hide-team-logos",
            !showLogos
        );

        scorebug.classList.toggle("bt-off", !visible);'''

    extra_css = '''
/* J-LIGA: скрытие эмблем в телевизионных стилях */
#btScoreboard.bt-hide-team-logos
.bt-crest {
    display: none !important;
}

'''

    if original.count(old_logo) != 1:
        raise RuntimeError(
            "Функция logo() отличается от ожидаемой. "
            "Файл не изменён."
        )

    if original.count(old_sync) != 1:
        raise RuntimeError(
            "Функция syncScore() отличается от ожидаемой. "
            "Файл не изменён."
        )

    if original.count("</style>") != 1:
        raise RuntimeError(
            "Не удалось найти конец CSS. "
            "Файл не изменён."
        )

    updated = original.replace(
        old_logo,
        new_logo,
        1
    )

    updated = updated.replace(
        old_sync,
        new_sync,
        1
    )

    updated = updated.replace(
        "</style>",
        extra_css + "</style>",
        1
    )

    backup = FILE.with_name(
        FILE.name
        + ".backup-"
        + datetime.now().strftime("%Y%m%d-%H%M%S")
    )

    shutil.copy2(FILE, backup)

    try:
        FILE.write_text(
            updated,
            encoding="utf-8"
        )
    except Exception:
        shutil.copy2(backup, FILE)
        raise

    print("Исправлено:", FILE.relative_to(ROOT))
    print("Резервная копия:", backup)
    print()
    print("Готово. Перезапусти FastAPI и обнови OBS.")


if __name__ == "__main__":
    main()
