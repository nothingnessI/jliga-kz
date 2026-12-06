
from pathlib import Path
from datetime import datetime
import ast
import re
import shutil
import sys

from jinja2 import Environment


ROOT = Path(__file__).resolve().parent

PAGES = ROOT / "app/api/v1/pages.py"

TEMPLATES = [
    ROOT / "app/templates/admin_matches.html",
    ROOT / "app/templates/admin_tournaments.html",
]

MARKER = "JLIGA_ADMIN_MATCH_TIME_V1"


def find_function(source, name):
    tree = ast.parse(source)

    matches = [
        node
        for node in tree.body
        if isinstance(node, ast.AsyncFunctionDef)
        and node.name == name
    ]

    if len(matches) != 1:
        raise RuntimeError(
            f"Не найдена единственная функция {name}"
        )

    return matches[0]


def ensure_local_dates(source, function_name):
    node = find_function(source, function_name)
    lines = source.splitlines(keepends=True)

    start = node.lineno - 1
    end = node.end_lineno

    fragment = "".join(lines[start:end])

    if "to_local_time(" not in source:
        raise RuntimeError(
            "В pages.py отсутствует функция to_local_time(). "
            "Неизвестный формат хранения времени."
        )

    if "local_match_date = to_local_time(" in fragment:
        return source

    if function_name == "admin_matches_list":
        anchor = re.search(
            r"(?m)^[ \t]*tournaments\s*=\s*"
            r"\(await db\.execute",
            fragment,
        )

        if not anchor:
            raise RuntimeError(
                "Не найдено место обновления дат "
                "в admin_matches_list"
            )

        insertion = (
            "    for match_item in matches:\n"
            "        match_item.local_match_date = "
            "to_local_time(match_item.match_date)\n\n"
        )

    else:
        anchor = re.search(
            r"(?m)^    seasons_result\s*=\s*await db\.execute",
            fragment,
        )

        if not anchor:
            raise RuntimeError(
                "Не найдено место обновления дат "
                "в admin_tournaments_list"
            )

        insertion = (
            "    # JLIGA_ADMIN_MATCH_TIME_V1\n"
            "    # Только отображение: БД не изменяется.\n"
            "    for tournament_item in tournaments:\n"
            "        for match_item in tournament_item.matches:\n"
            "            match_item.local_match_date = "
            "to_local_time(match_item.match_date)\n\n"
        )

    fragment = (
        fragment[:anchor.start()]
        + insertion
        + fragment[anchor.start():]
    )

    return (
        "".join(lines[:start])
        + fragment
        + "".join(lines[end:])
    )


def patch_pages(source):
    updated = ensure_local_dates(
        source, "admin_matches_list"
    )

    updated = ensure_local_dates(
        updated, "admin_tournaments_list"
    )

    return updated


def patch_template(source):
    count = 0

    # Меняем только выражения Jinja2,
    # не трогая JavaScript, формы и SQL.
    jinja_pattern = re.compile(
        r"(\{\{.*?\}\}|\{%.*?%\})",
        flags=re.DOTALL,
    )

    date_pattern = re.compile(
        r"\b(m|match)\.match_date\b"
    )

    def replace_expression(match):
        nonlocal count

        expression = match.group(0)

        updated, replacements = date_pattern.subn(
            lambda item:
                item.group(1) + ".local_match_date",
            expression,
        )

        count += replacements

        return updated

    updated = jinja_pattern.sub(
        replace_expression,
        source,
    )

    return updated, count


def validate(changes):
    ast.parse(changes[PAGES])

    environment = Environment()

    for path in TEMPLATES:
        environment.parse(changes[path])


def main():
    paths = [PAGES, *TEMPLATES]

    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(
                f"Файл не найден: {path}"
            )

    original = {
        path: path.read_text(encoding="utf-8-sig")
        for path in paths
    }

    changes = {}

    changes[PAGES] = patch_pages(
        original[PAGES]
    )

    replacements = {}

    for path in TEMPLATES:
        updated, count = patch_template(
            original[path]
        )

        changes[path] = updated
        replacements[path] = count

    validate(changes)

    modified = [
        path for path in paths
        if changes[path] != original[path]
    ]

    timestamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )

    backups = {}

    try:
        for path in modified:
            backup = path.with_name(
                path.name + ".backup-" + timestamp
            )

            shutil.copy2(path, backup)
            backups[path] = backup

        for path in modified:
            path.write_text(
                changes[path],
                encoding="utf-8"
            )

    except Exception:
        for path, backup in backups.items():
            shutil.copy2(backup, path)
        raise

    print()
    print("Проверка завершена.")
    print()

    if not modified:
        print("Изменений не требуется.")
    else:
        print("Обновлённые файлы:")

        for path in modified:
            print("-", path.relative_to(ROOT))

    print()
    print("Исправленные выражения времени:")

    for path, count in replacements.items():
        print(f"- {path.name}: {count}")

    print()
    print("Часовой пояс: Asia/Almaty (UTC+5)")
    print("Время в PostgreSQL не изменено.")
    print("Миграции не требуются.")

    if any(count == 0 for count in replacements.values()):
        print()
        print(
            "ВНИМАНИЕ: в одном из шаблонов "
            "не найдены прямые обращения "
            "m.match_date / match.match_date. "
            "Возможно, он уже использует "
            "local_match_date или другую переменную."
        )

    print()
    print("Перезапусти FastAPI.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("ОШИБКА:", error)
        sys.exit(1)
