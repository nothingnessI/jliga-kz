
from __future__ import annotations

import re
import shutil

from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent

STUDIO = (
    ROOT / "app" / "templates"
    / "broadcast" / "studio.html"
)

OVERLAY = (
    ROOT / "app" / "templates"
    / "broadcast" / "overlay.html"
)

GRAPHICS_JS = (
    ROOT / "app" / "static"
    / "js" / "broadcast-graphics.js"
)


NEW_SHOW_GRAPHIC = r'''
/*
 * Universal graphics toggle for built-in studio buttons and add-ons.
 * An active button is identified by its stable key, not changing JSON text.
 */

async function showGraphic(
    graphic_type,
    payload = {},
    buttonKey = null
) {
    if (commandBusy || eventBusy) {
        return false;
    }

    if (
        !payload ||
        typeof payload !== "object" ||
        Array.isArray(payload)
    ) {
        statusMessage(
            "Данные графики должны быть объектом",
            true
        );

        return false;
    }

    const type = String(
        graphic_type
    ).toUpperCase();

    const key = buttonKey || (
        type === "LINEUP" && payload.template
            ? `lineup:${payload.template}:${payload.match_id || ""}`
            : `manual:${type}`
    );

    const enriched = {
        ...payload,
        __jliga_button: key
    };

    $("graphicType").value = type;

    $("graphicPayload").value = JSON.stringify(
        payload,
        null,
        2
    );

    commandBusy = true;

    try {
        for (
            let attempt = 0;
            attempt < 2;
            attempt++
        ) {
            const latest = await api(BASE);

            applyState(latest);

            const shown =
                latest.active_graphic === type &&
                (
                    latest.graphic_payload?.__jliga_button === key ||
                    (
                        !latest.graphic_payload?.__jliga_button &&
                        JSON.stringify(
                            latest.graphic_payload || {}
                        ) === JSON.stringify(payload)
                    )
                );

            const action = shown
                ? "HIDE_GRAPHIC"
                : "SHOW_GRAPHIC";

            const commandPayload = shown
                ? {}
                : {
                    graphic_type: type,
                    payload: enriched
                };

            try {
                const next = await api(
                    `${BASE}/commands`,
                    {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json"
                        },
                        body: JSON.stringify({
                            action,
                            payload: commandPayload,
                            expected_revision:
                                latest.revision
                        })
                    }
                );

                applyState(next);

                statusMessage(
                    shown
                        ? "Графика скрыта"
                        : "Графика показана"
                );

                return true;

            } catch (error) {
                if (
                    Number(error.code) !== 409 ||
                    attempt === 1
                ) {
                    throw error;
                }
            }
        }

    } catch (error) {
        statusMessage(
            `Графика: ${error.message}`,
            true
        );

    } finally {
        commandBusy = false;
    }

    return false;
}
'''


OVERLAY_WEATHER = r'''
    // Погода выводится только по нажатию её кнопки.
    const showWeather = Boolean(
        state &&
        state.active_graphic === "MATCH_INFO" &&
        state.graphic_payload?.template ===
            "J_LIGA_ALMATY_WEATHER_V1" &&
        LAYER !== "scoreboard" &&
        !(
            PARAMS.get("onair") === "1" &&
            !state.is_active
        )
    );

    $("weatherAlmaty").style.display =
        showWeather ? "flex" : "none";

    if (showWeather) {
        outer.className = "graphic hidden";
        lastGraphicKey = "";
        return;
    }
'''


FAST_PLUGIN = re.compile(
    r'\s*<!-- J-LIGA FAST CONTROLS START -->.*?'
    r'<!-- J-LIGA FAST CONTROLS END -->',
    re.DOTALL
)


def remove_old_plugin(content: str) -> str:
    return FAST_PLUGIN.sub(
        "",
        content
    )


def replace_once(
    content: str,
    old: str,
    new: str,
    label: str
) -> str:
    count = content.count(old)

    if count != 1:
        raise ValueError(
            f"{label}: ожидалось одно совпадение, "
            f"найдено {count}"
        )

    return content.replace(
        old,
        new,
        1
    )


def patch_studio(content: str) -> str:
    content = remove_old_plugin(content)

    if (
        "Universal graphics toggle for built-in studio buttons"
        in content
    ):
        return content

    expression = re.compile(
        r'function showGraphic\('
        r'\s*graphic_type,'
        r'\s*payload\s*=\s*\{\}\s*\)'
        r'\s*\{'
        r'\s*\$\("graphicType"\)\.value'
        r'\s*=\s*graphic_type;'
        r'\s*\$\("graphicPayload"\)\.value'
        r'\s*=\s*JSON\.stringify\(payload, null, 2\);'
        r'\s*return command\('
        r'\s*"SHOW_GRAPHIC",'
        r'\s*\{'
        r'\s*graphic_type,'
        r'\s*payload'
        r'\s*\}'
        r'\s*\);'
        r'\s*\}',
        re.DOTALL
    )

    match = expression.search(content)

    if not match:
        raise ValueError(
            "Не найдена исходная функция showGraphic(). "
            "studio.html не изменён."
        )

    content = (
        content[:match.start()]
        + NEW_SHOW_GRAPHIC
        + content[match.end():]
    )

    replacements = [
        (
            r'(\$\("graphicType"\)\.value,\s*payload\s*)(\);)',
            r'\1, "manual-graphics"\n        \2',
            "Ручная графика"
        ),
        (
            r'(\bsubtitle\s*\}\s*)(\);)',
            r'\1, "title"\n    \2',
            "Титры"
        ),
        (
            r'(subtitle: team\s*\}\s*)(\);)',
            r'\1, `timeout_${side}`\n            \2',
            "Тайм-ауты"
        ),
        (
            r'(subtitle: option\.textContent\s*\}\s*)(\);)',
            r'\1, "announcement"\n    \2',
            "Анонсы"
        )
    ]

    for pattern, replacement, label in replacements:
        content, count = re.subn(
            pattern,
            replacement,
            content,
            count=1
        )

        if count != 1:
            raise ValueError(
                f"{label}: структура файла отличается. "
                "Установка остановлена."
            )

    return content


def patch_overlay(content: str) -> str:
    content = remove_old_plugin(content)

    if (
        "Погода выводится только по нажатию её кнопки."
        in content
    ):
        return content

    content = replace_once(
        content,
        "animation: slide .26s ease-out;",
        "animation: slide .15s ease-out;",
        "Основная анимация"
    )

    content = replace_once(
        content,
        "animation: jliga-goal-appear .65s",
        "animation: jliga-goal-appear .16s",
        "Анимация гола"
    )

    content = replace_once(
        content,
        "animation: jliga-ball-appear .75s .18s both;",
        "animation: jliga-ball-appear .16s 0s both;",
        "Анимация мяча"
    )

    content, count = re.subn(
        r'(\.weather-almaty\s*\{[^}]*?)'
        r'display:\s*flex;',
        r'\1display: none;',
        content,
        count=1,
        flags=re.DOTALL
    )

    if count != 1:
        raise ValueError(
            "Не найден исходный CSS погоды."
        )

    content = replace_once(
        content,
        'function renderGraphic() {\n'
        '    const outer = $("graphic");',
        'function renderGraphic() {\n'
        '    const outer = $("graphic");\n\n'
        + OVERLAY_WEATHER,
        "Отображение погоды"
    )

    return content


def main() -> None:
    required = [
        STUDIO,
        OVERLAY,
        GRAPHICS_JS
    ]

    for path in required:
        if not path.is_file():
            raise FileNotFoundError(
                f"Не найден файл: {path}"
            )

    originals = {
        STUDIO: STUDIO.read_text(
            encoding="utf-8-sig"
        ),
        OVERLAY: OVERLAY.read_text(
            encoding="utf-8-sig"
        )
    }

    # Сначала готовим оба файла в памяти.
    # При ошибке структуры ничего не записывается.
    updates = {
        STUDIO: patch_studio(
            originals[STUDIO]
        ),
        OVERLAY: patch_overlay(
            originals[OVERLAY]
        )
    }

    stamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )

    backups = []

    try:
        for path in updates:
            backup = path.with_name(
                path.name + ".bak-" + stamp
            )

            shutil.copy2(
                path,
                backup
            )

            backups.append(
                (path, backup)
            )

        for path, updated in updates.items():
            path.write_text(
                updated,
                encoding="utf-8"
            )

            print(
                "Изменён:",
                path.relative_to(ROOT)
            )

    except Exception:
        for path, backup in backups:
            shutil.copy2(
                backup,
                path
            )

        raise

    print()
    print("Исправления применены.")
    print("Резервные копии сохранены.")
    print("Перезапустите FastAPI и обновите источник OBS.")


if __name__ == "__main__":
    main()

import re
import shutil

from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent

STUDIO = (
    ROOT
    / "app"
    / "templates"
    / "broadcast"
    / "studio.html"
)

OVERLAY = (
    ROOT
    / "app"
    / "templates"
    / "broadcast"
    / "overlay.html"
)

MARKER = "J-LIGA VERIFIED GRAPHICS TOGGLE V4"

OLD_PLUGIN = re.compile(
    r'\s*<!-- J-LIGA FAST CONTROLS START -->.*?'
    r'<!-- J-LIGA FAST CONTROLS END -->\s*',
    re.S
)

OLD_SCRIPT = re.compile(
    r'\s*<script\s+[^>]*src=["\'][^"\']*'
    r'jliga-broadcast-fast-controls\.js[^"\']*'
    r'["\'][^>]*></script>\s*',
    re.I
)


STUDIO_JS = r'''
/* J-LIGA VERIFIED GRAPHICS TOGGLE V4 */

function showGraphic(
    graphic_type,
    payload = {},
    buttonKey = null
) {
    const type = String(
        graphic_type || ""
    ).toUpperCase();

    if (
        !type ||
        !payload ||
        typeof payload !== "object" ||
        Array.isArray(payload)
    ) {
        statusMessage(
            "Неверный тип или параметры графики",
            true
        );

        return Promise.resolve(false);
    }

    const key = buttonKey || (
        type === "LOWER_THIRD"
            ? (
                payload.title === "ТАЙМ-АУТ"
                    ? `timeout:${payload.subtitle || ""}`
                    : payload.title === "СЛЕДУЮЩИЙ МАТЧ"
                        ? "announcement"
                        : "title"
            )
            : type === "LINEUP" && payload.template
                ? `starting-lineup:${payload.match_id || ""}`
                : `manual:${type}`
    );

    $("graphicType").value = type;

    $("graphicPayload").value = JSON.stringify(
        payload,
        null,
        2
    );

    if (commandBusy || eventBusy) {
        return Promise.resolve(false);
    }

    return (async () => {
        commandBusy = true;

        try {
            for (
                let attempt = 0;
                attempt < 2;
                attempt++
            ) {
                const current = await api(BASE);

                applyState(current);

                const activePayload =
                    current.graphic_payload || {};

                const active =
                    current.active_graphic === type &&
                    (
                        activePayload.__jliga_button === key ||
                        (
                            !activePayload.__jliga_button &&
                            JSON.stringify(activePayload) ===
                            JSON.stringify(payload)
                        )
                    );

                const action = active
                    ? "HIDE_GRAPHIC"
                    : "SHOW_GRAPHIC";

                try {
                    const result = await api(
                        `${BASE}/commands`,
                        {
                            method: "POST",

                            headers: {
                                "Content-Type": "application/json"
                            },

                            body: JSON.stringify({
                                action,

                                expected_revision:
                                    current.revision,

                                payload: active
                                    ? {}
                                    : {
                                        graphic_type: type,

                                        payload: {
                                            ...payload,
                                            __jliga_button: key
                                        }
                                    }
                            })
                        }
                    );

                    applyState(result);

                    statusMessage(
                        active
                            ? "Графика скрыта"
                            : "Графика показана"
                    );

                    return true;

                } catch (error) {
                    if (
                        Number(error.code) !== 409 ||
                        attempt === 1
                    ) {
                        throw error;
                    }
                }
            }

        } catch (error) {
            statusMessage(
                `Графика: ${error.message}`,
                true
            );

        } finally {
            commandBusy = false;
        }

        return false;
    })();
}
'''


OVERLAY_JS = r'''
    /* J-LIGA VERIFIED GRAPHICS TOGGLE V4 */

    const weatherWidget = $("weatherAlmaty");

    const weatherVisible = Boolean(
        state &&
        state.active_graphic === "MATCH_INFO" &&
        state.graphic_payload?.template ===
            "J_LIGA_ALMATY_WEATHER_V1" &&
        LAYER !== "scoreboard" &&
        !(
            PARAMS.get("onair") === "1" &&
            !state.is_active
        )
    );

    if (weatherWidget) {
        weatherWidget.style.display =
            weatherVisible ? "flex" : "none";
    }

    if (weatherVisible) {
        outer.className = "graphic hidden";
        lastGraphicKey = "";
        return;
    }
'''


def clean(text: str) -> str:
    text = OLD_PLUGIN.sub(
        "\n",
        text
    )

    text = OLD_SCRIPT.sub(
        "\n",
        text
    )

    return text


def patch_studio(text: str) -> str:
    text = clean(text)

    if MARKER in text:
        return text

    # Ищем функцию независимо от переносов строк.
    starts = list(
        re.finditer(
            r'(?m)^\s*(?:async\s+)?'
            r'function\s+showGraphic\s*\(',
            text
        )
    )

    if len(starts) != 1:
        raise ValueError(
            "studio.html: найдено функций "
            f"showGraphic(): {len(starts)} "
            "(ожидалась одна)"
        )

    start = starts[0].start()

    # Используем границу следующего раздела.
    # Никаких предположений о количестве
    # пробелов внутри функции.
    boundary = re.search(
        r'(?m)^/\*\s*={10,}',
        text[starts[0].end():]
    )

    if not boundary:
        raise ValueError(
            "studio.html: не найдена граница "
            "раздела после showGraphic()"
        )

    end = (
        starts[0].end()
        + boundary.start()
    )

    return (
        text[:start]
        + STUDIO_JS
        + "\n\n"
        + text[end:]
    )


def patch_overlay(text: str) -> str:
    text = clean(text)

    if MARKER in text:
        return text

    pattern = (
        r'function\s+renderGraphic\s*'
        r'\(\s*\)\s*\{'
        r'\s*const\s+outer\s*='
        r'\s*\$\(\s*["\']graphic["\']\s*\)'
        r'\s*;'
    )

    match = re.search(
        pattern,
        text
    )

    if not match:
        raise ValueError(
            "overlay.html: не найдено начало "
            "renderGraphic()"
        )

    text = (
        text[:match.end()]
        + "\n"
        + OVERLAY_JS
        + text[match.end():]
    )

    # По умолчанию погода скрыта.
    css_start = re.search(
        r'\.weather-almaty\s*\{',
        text
    )

    if not css_start:
        raise ValueError(
            "overlay.html: не найден CSS .weather-almaty"
        )

    css_end = text.find(
        "}",
        css_start.end()
    )

    block = text[
        css_start.start():css_end
    ]

    if not re.search(
        r'display\s*:\s*flex\s*;',
        block
    ):
        raise ValueError(
            "overlay.html: не найден display:flex "
            "у погоды"
        )

    block = re.sub(
        r'display\s*:\s*flex\s*;',
        "display: none;",
        block,
        count=1
    )

    text = (
        text[:css_start.start()]
        + block
        + text[css_end:]
    )

    return text


def main() -> None:
    if not STUDIO.is_file():
        raise FileNotFoundError(
            f"Не найден studio.html: {STUDIO}"
        )

    if not OVERLAY.is_file():
        raise FileNotFoundError(
            f"Не найден overlay.html: {OVERLAY}"
        )

    originals = {
        path: path.read_text(
            encoding="utf-8-sig"
        )
        for path in (
            STUDIO,
            OVERLAY
        )
    }

    # Сначала обрабатываем оба файла в памяти.
    # Если возникнет ошибка, файлы останутся
    # без изменений.
    new = {
        STUDIO: patch_studio(
            originals[STUDIO]
        ),

        OVERLAY: patch_overlay(
            originals[OVERLAY]
        )
    }

    changes = {
        path: content
        for path, content in new.items()
        if content != originals[path]
    }

    if not changes:
        print(
            "Исправление уже установлено. "
            "Изменений нет."
        )

        return

    stamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S-%f"
    )

    backups = {}

    try:
        for path in changes:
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

        for path, content in changes.items():
            path.write_text(
                content,
                encoding="utf-8"
            )

            print(
                "Исправлен:",
                path.relative_to(ROOT)
            )

    except Exception:
        for path, backup in backups.items():
            shutil.copy2(
                backup,
                path
            )

        raise

    print()

    print("Резервные копии:")

    for backup in backups.values():
        print(backup)

    print()

    print(
        "Готово. Перезапусти FastAPI "
        "и обнови студию и OBS."
    )


if __name__ == "__main__":
    main()
