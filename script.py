
"""
J-LIGA Broadcast Studio
Установка быстрых кнопок и погоды по запросу.

Команды:

    python install_fast_broadcast.py --check
    python install_fast_broadcast.py
    python install_fast_broadcast.py --remove

Установщик не изменяет:
    - PostgreSQL
    - модели SQLAlchemy
    - Alembic
    - FastAPI API
    - логику голов и карточек
"""

from __future__ import annotations

import argparse
import os
import shutil
import tempfile

from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent

BROADCAST_DIR = (
    ROOT
    / "app"
    / "templates"
    / "broadcast"
)

SCRIPT = (
    ROOT
    / "app"
    / "static"
    / "js"
    / "jliga-broadcast-fast-controls.js"
)

TARGETS = [
    BROADCAST_DIR / "studio.html",
    BROADCAST_DIR / "overlay.html",
]

START_MARKER = (
    "<!-- J-LIGA FAST CONTROLS START -->"
)

END_MARKER = (
    "<!-- J-LIGA FAST CONTROLS END -->"
)

SCRIPT_TAG = (
    '<script src="'
    '/static/js/jliga-broadcast-fast-controls.js?v=2'
    '"></script>'
)

INCLUDE = (
    f"\n{START_MARKER}\n"
    f"{SCRIPT_TAG}\n"
    f"{END_MARKER}\n"
)


def read_file(path: Path) -> str:
    return path.read_text(
        encoding="utf-8-sig"
    )


def build_content(
    original: str,
    remove: bool = False,
) -> str:

    has_start = START_MARKER in original
    has_end = END_MARKER in original

    if has_start != has_end:
        raise RuntimeError(
            "Обнаружено неполное подключение. "
            "Нужно проверить шаблон вручную."
        )

    if has_start:
        if (
            original.count(START_MARKER) != 1
            or original.count(END_MARKER) != 1
        ):
            raise RuntimeError(
                "Обнаружено несколько подключений "
                "быстрых кнопок."
            )

        start = original.index(START_MARKER)

        end = (
            original.index(END_MARKER)
            + len(END_MARKER)
        )

        if end <= start:
            raise RuntimeError(
                "Повреждён порядок маркеров."
            )

        if remove:
            return original[:start] + original[end:]

        # При повторной установке обновляем тег,
        # но не дублируем подключение.
        existing = original[start:end]

        desired = (
            f"{START_MARKER}\n"
            f"{SCRIPT_TAG}\n"
            f"{END_MARKER}"
        )

        if existing == desired:
            return original

        return (
            original[:start]
            + desired
            + original[end:]
        )

    if remove:
        return original

    closing = "</body>"

    if original.lower().count(closing) != 1:
        raise RuntimeError(
            "В шаблоне должен быть ровно "
            "один закрывающий тег </body>."
        )

    position = original.lower().rfind(
        closing
    )

    return (
        original[:position]
        + INCLUDE
        + original[position:]
    )


def write_atomic(
    path: Path,
    content: str,
) -> None:

    descriptor, temporary = tempfile.mkstemp(
        prefix=".jliga-broadcast-",
        suffix=".tmp",
        dir=path.parent,
    )

    try:
        with os.fdopen(
            descriptor,
            "w",
            encoding="utf-8",
            newline="",
        ) as file:
            file.write(content)

        os.replace(
            temporary,
            path,
        )

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:

    parser = argparse.ArgumentParser(
        description=(
            "Установка быстрых кнопок "
            "J-LIGA Broadcast Studio"
        )
    )

    parser.add_argument(
        "--check",
        action="store_true",
        help="Проверить установку",
    )

    parser.add_argument(
        "--remove",
        action="store_true",
        help="Удалить подключение",
    )

    args = parser.parse_args()

    try:
        if not args.remove:
            if not SCRIPT.is_file():
                raise FileNotFoundError(
                    f"Не найден скрипт: {SCRIPT}"
                )

        changes = []

        for target in TARGETS:

            if not target.is_file():
                raise FileNotFoundError(
                    f"Не найден файл: {target}"
                )

            original = read_file(target)

            updated = build_content(
                original,
                remove=args.remove,
            )

            if original != updated:
                changes.append(
                    (
                        target,
                        original,
                        updated,
                    )
                )

        if not changes:
            print(
                "Изменений не требуется."
            )
            return 0

        print()

        print(
            "Файлы для обновления:"
        )

        for target, _, _ in changes:
            print(
                " -",
                target.relative_to(ROOT),
            )

        if args.check:
            print()

            print(
                "Проверка успешна."
            )

            print(
                "Никакие файлы не изменены."
            )

            return 0

        timestamp = datetime.now().strftime(
            "%Y%m%d-%H%M%S-%f"
        )

        backups = []

        try:
            for target, _, _ in changes:

                backup = target.with_name(
                    target.name
                    + ".bak-fast-"
                    + timestamp
                )

                shutil.copy2(
                    target,
                    backup,
                )

                backups.append(
                    (target, backup)
                )

            for target, _, updated in changes:

                write_atomic(
                    target,
                    updated,
                )

                print(
                    "Обновлён:",
                    target.relative_to(ROOT),
                )

        except Exception:

            print(
                "Ошибка установки. "
                "Восстанавливаю исходные файлы."
            )

            for target, backup in backups:

                try:
                    shutil.copy2(
                        backup,
                        target,
                    )

                except OSError as error:
                    print(
                        "Ошибка восстановления:",
                        target,
                        error,
                    )

            raise

        print()

        print(
            "Установка выполнена."
        )

        print(
            "Резервные копии сохранены "
            "рядом с исходными файлами."
        )

        print(
            "Перезапустите FastAPI."
        )

        return 0

    except (
        RuntimeError,
        OSError,
        UnicodeError,
    ) as error:

        print(
            f"ОШИБКА: {error}"
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
