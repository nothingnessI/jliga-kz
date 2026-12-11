
# -*- coding: utf-8 -*-
"""
J-Liga: разрешить повторные события одного игрока
в одну и ту же минуту.

Не изменяет клиентский JavaScript.
Не отключает проверки авторизации или прав доступа.
"""

import ast
import os
import sys
import uuid
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent
MESSAGE = "Такое событие уже записано"
MARK = "JLIGA_REPEATED_EVENTS_ALLOWED_V1"


def contains_message(node):
    return any(
        isinstance(item, ast.Constant)
        and isinstance(item.value, str)
        and MESSAGE in item.value
        for item in ast.walk(node)
    )


def find_duplicate_check(source):
    tree = ast.parse(source)
    matches = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue

        # Изменять можно только условие,
        # единственное действие которого — raise.
        if len(node.body) != 1:
            continue

        if node.orelse:
            continue

        statement = node.body[0]

        if not isinstance(statement, ast.Raise):
            continue

        if not contains_message(statement):
            continue

        matches.append(node)

    return matches


def patch(source):
    if MARK in source:
        return source

    matches = find_duplicate_check(source)

    if len(matches) != 1:
        raise RuntimeError(
            "Найдено подходящих проверок: "
            f"{len(matches)} вместо 1"
        )

    node = matches[0]
    lines = source.splitlines(keepends=True)

    # Удаляем только условие, которое
    # отклоняет повторное событие.
    start = node.lineno - 1
    end = node.end_lineno

    indent = lines[start][
        :len(lines[start]) - len(lines[start].lstrip())
    ]

    replacement = (
        indent
        + "# "
        + MARK
        + "\n"
    )

    updated = (
        "".join(lines[:start])
        + replacement
        + "".join(lines[end:])
    )

    ast.parse(updated)
    return updated


def main():
    # Ищем среди серверных файлов проекта.
    server_dir = ROOT / "app"

    if not server_dir.is_dir():
        raise RuntimeError(
            "Помести script.py в корень jliga-kz"
        )

    candidates = []

    for path in server_dir.rglob("*.py"):
        if any(
            part.startswith(".")
            for part in path.relative_to(ROOT).parts
        ):
            continue

        if path.is_symlink():
            continue

        source = path.read_text(
            encoding="utf-8-sig"
        )

        if MESSAGE in source:
            candidates.append((path, source))

    if not candidates:
        raise RuntimeError(
            "На сервере не найден текст ошибки: "
            + MESSAGE
            + ". Нужен актуальный Python-файл "
              "обработчика событий."
        )

    if len(candidates) != 1:
        raise RuntimeError(
            "Текст ошибки найден в нескольких файлах: "
            + ", ".join(
                str(path.relative_to(ROOT))
                for path, _ in candidates
            )
        )

    target, source = candidates[0]

    updated = patch(source)

    if updated == source:
        print("Исправление уже установлено.")
        return

    # Проверка Python перед записью.
    compile(
        updated,
        str(target),
        "exec"
    )

    # Резервная копия.
    original = target.read_bytes()

    relative = target.relative_to(ROOT)

    backup = (
        ROOT
        / ".jliga_backups"
        / (
            "repeat_events_"
            + datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )
        )
        / relative
    )

    backup.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    backup.write_bytes(original)

    newline = (
        "\r\n"
        if b"\r\n" in original
        else "\n"
    )

    bom = (
        b"\xef\xbb\xbf"
        if original.startswith(b"\xef\xbb\xbf")
        else b""
    )

    output = (
        bom
        + updated.replace(
            "\r\n", "\n"
        ).replace(
            "\n", newline
        ).encode("utf-8")
    )

    if target.read_bytes() != original:
        raise RuntimeError(
            "Исходный файл изменился во время установки"
        )

    temporary = target.with_name(
        target.name
        + "."
        + uuid.uuid4().hex
        + ".tmp"
    )

    try:
        temporary.write_bytes(output)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)

    print()
    print("ГОТОВО!")
    print("Убрана отдельная проверка повторных событий.")
    print("Файл:", relative)
    print("Резервная копия:", backup)
    print()
    print("Перезапусти FastAPI и проверь повторный гол.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(
            "ОШИБКА:",
            error,
            file=sys.stderr
        )
        sys.exit(1)
