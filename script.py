
"""Install additive broadcast themes without rewriting existing J-LIGA logic.

Run from the project root:
    python enhance_broadcast.py --check
    python enhance_broadcast.py

The installer only adds one Jinja include to each existing HTML template.
It never touches Python routes, database models, migrations or match results.
"""

from __future__ import annotations

import argparse
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "app" / "templates" / "broadcast"
TARGETS = {
    "overlay.html": '_theme_overlay.html',
    "studio.html": '_theme_studio.html',
}


def prepare_changes() -> list[tuple[Path, str, str]]:
    changes: list[tuple[Path, str, str]] = []
    for target_name, include_name in TARGETS.items():
        target = TEMPLATES / target_name
        addition = TEMPLATES / include_name
        if not target.is_file():
            raise RuntimeError(f"Не найден исходный шаблон: {target}")
        if not addition.is_file():
            raise RuntimeError(f"Не найден новый шаблон: {addition}")
        source = target.read_text(encoding="utf-8-sig")
        marker = f'{{% include "broadcast/{include_name}" %}}'
        if marker in source:
            print(f"Уже установлен: {target_name}")
            continue
        if source.lower().count("</body>") != 1:
            raise RuntimeError(f"Неоднозначный </body> в {target_name}; ничего не изменено")
        index = source.lower().rfind("</body>")
        updated = source[:index] + marker + "\n" + source[index:]
        changes.append((target, source, updated))
    return changes


def atomic_write(path: Path, content: str) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".broadcast-", suffix=".html", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser(description="Добавить стили табло и анимации событий J-LIGA")
    parser.add_argument("--check", action="store_true", help="Проверить возможность установки без изменений")
    args = parser.parse_args()
    try:
        changes = prepare_changes()
    except (OSError, UnicodeError, RuntimeError) as error:
        print(f"ОШИБКА: {error}")
        return 1

    if not changes:
        print("Все стили уже подключены. Повторная установка не требуется.")
        return 0
    if args.check:
        for path, _, _ in changes:
            print(f"Готов к обновлению: {path.relative_to(ROOT)}")
        print("Проверка завершена. Исходные файлы не изменены.")
        return 0

    suffix = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[tuple[Path, Path]] = []
    try:
        for path, _, _ in changes:
            backup = path.with_name(f"{path.name}.bak-theme-{suffix}")
            if backup.exists():
                raise RuntimeError(f"Резервная копия уже существует: {backup}")
            shutil.copy2(path, backup)
            backups.append((path, backup))
        for path, _, updated in changes:
            atomic_write(path, updated)
            print(f"Подключено: {path.relative_to(ROOT)}")
    except Exception as error:
        print(f"ОШИБКА установки: {error}. Восстанавливаю исходные файлы...")
        for path, backup in backups:
            try:
                shutil.copy2(backup, path)
            except OSError as restore_error:
                print(f"НЕ УДАЛОСЬ ВОССТАНОВИТЬ {path}: {restore_error}")
        return 1

    print("Готово. Резервные копии исходных шаблонов сохранены рядом с файлами.")
    print("Перезапустите FastAPI и откройте /broadcast/studio/<session_id>.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
