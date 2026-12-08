
from pathlib import Path
from datetime import datetime
import shutil
import sys

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "app/templates/coach_panel.html"

MARK = "JLIGA_COACH_PHOTO_RESTORE_V1"

PATCH = r"""
<!-- JLIGA_COACH_PHOTO_RESTORE_V1 -->
<script>
document.addEventListener("DOMContentLoaded", () => {
    "use strict";

    const button = document.getElementById("coachPhotoButton");
    const hidden = document.getElementById("coachPhoto");
    const preview = document.getElementById("coachPhotoPreview");
    const placeholder = document.getElementById(
        "coachPhotoPlaceholder"
    );

    if (!button || !hidden || !preview || !placeholder) {
        console.error(
            "J-LIGA: элементы фотографии тренера не найдены"
        );
        return;
    }

    const fileInput = document.createElement("input");

    fileInput.type = "file";
    fileInput.accept = ".jpg,.jpeg,.png,.webp";
    fileInput.style.display = "none";
    document.body.appendChild(fileInput);

    let uploading = false;

    function notice(message, type = "danger") {
        const existing = document.getElementById("notice");

        if (existing) {
            existing.className = "alert alert-" + type;
            existing.textContent = message;
            existing.scrollIntoView({
                behavior: "smooth",
                block: "nearest"
            });
        } else {
            alert(message);
        }
    }

    // Заменяем старый обработчик кнопки.
    button.onclick = function (event) {
        event.preventDefault();

        if (uploading || button.disabled) {
            return;
        }

        fileInput.click();
    };

    fileInput.onchange = async function () {
        const file = fileInput.files &&
            fileInput.files[0];

        if (!file) {
            return;
        }

        const extensions = /\.(jpg|jpeg|png|webp)$/i;

        if (!extensions.test(file.name)) {
            notice("Разрешены только JPG, PNG и WebP");
            fileInput.value = "";
            return;
        }

        if (file.size > 10 * 1024 * 1024) {
            notice("Размер фотографии превышает 10 МБ");
            fileInput.value = "";
            return;
        }

        const previousText = button.innerHTML;
        const previousDisabled = button.disabled;

        uploading = true;
        button.disabled = true;
        button.textContent = "Загрузка фотографии...";

        try {
            const formData = new FormData();
            formData.append("photo", file, file.name);

            const token = sessionStorage.getItem(
                "jliga_coach_token"
            );

            if (!token) {
                throw new Error(
                    "Сессия тренера не найдена. " +
                    "Войдите в кабинет заново."
                );
            }

            const response = await fetch(
                "/api/v1/coach/photos/coaches",
                {
                    method: "POST",
                    headers: {
                        "Authorization": "Bearer " + token
                    },
                    body: formData,
                    credentials: "same-origin"
                }
            );

            let data = {};

            try {
                data = await response.json();
            } catch (error) {
                // Ниже покажем HTTP-статус.
            }

            if (!response.ok) {
                let detail = data.detail;

                if (Array.isArray(detail)) {
                    detail = detail.map(
                        item => item.msg || JSON.stringify(item)
                    ).join("; ");
                }

                throw new Error(
                    String(
                        detail ||
                        "Сервер вернул HTTP " + response.status
                    )
                );
            }

            if (
                !data.photo_url ||
                typeof data.photo_url !== "string"
            ) {
                throw new Error(
                    "Сервер не вернул адрес фотографии."
                );
            }

            const photoURL = data.photo_url.trim();

            if (
                !photoURL.startsWith("/") &&
                !photoURL.startsWith("https://")
            ) {
                throw new Error(
                    "Сервер вернул некорректный адрес фото."
                );
            }

            hidden.value = photoURL;

            preview.onload = () => {
                preview.classList.remove("d-none");
                placeholder.classList.add("d-none");
            };

            preview.onerror = () => {
                preview.classList.add("d-none");
                placeholder.classList.remove("d-none");

                notice(
                    "Фото загружено, но сервер не смог " +
                    "отобразить изображение по адресу: " +
                    photoURL
                );
            };

            preview.src = photoURL;

            notice(
                "Фотография тренера успешно загружена",
                "success"
            );

        } catch (error) {
            console.error(
                "J-LIGA: ошибка загрузки фотографии",
                error
            );

            notice(
                "Не удалось загрузить фото: " +
                (error.message || "Неизвестная ошибка")
            );

        } finally {
            uploading = false;
            button.innerHTML = previousText;
            button.disabled = previousDisabled;
            fileInput.value = "";
        }
    };
});
</script>
"""


def main():
    if not FILE.is_file():
        raise FileNotFoundError(
            f"Не найден файл: {FILE}"
        )

    original = FILE.read_text(
        encoding="utf-8-sig"
    )

    if MARK in original:
        print("Обработчик уже установлен.")
        return

    required = [
        'id="coachPhotoButton"',
        'id="coachPhoto"',
        'id="coachPhotoPreview"',
        'id="coachPhotoPlaceholder"',
        "</body>",
    ]

    for value in required:
        if value not in original:
            raise RuntimeError(
                f"Не найден элемент {value}. "
                "Файл не изменён."
            )

    updated = original.replace(
        "</body>",
        PATCH + "\n</body>",
        1
    )

    from jinja2 import Environment
    Environment().parse(updated)

    stamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )

    backup = FILE.with_name(
        FILE.name + ".bak-photo-" + stamp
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

    print("ГОТОВО!")
    print("Обработчик фотографии тренера восстановлен.")
    print("Шаблон:", FILE)
    print("Резервная копия:", backup)
    print("API и база данных не изменены.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ОШИБКА:", exc)
        sys.exit(1)
