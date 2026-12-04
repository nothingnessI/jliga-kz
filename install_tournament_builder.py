"""Install J-LIGA tournament builder without replacing existing project code.

Run from the J-LIGA project root after unpacking the phase 2 app/ files:
    python install_tournament_builder.py

The script edits only app/main.py and the existing admin structure template.
It checks all prerequisites before writing, creates .bak backups and is idempotent.
"""

from __future__ import annotations

import ast
from pathlib import Path
import shutil

ROOT = Path.cwd()
MAIN = ROOT / "app" / "main.py"
STRUCTURE = ROOT / "app" / "templates" / "admin_tournament_structure.html"
ROUTER = ROOT / "app" / "api" / "v1" / "tournament_builder.py"
TEMPLATE = ROOT / "app" / "templates" / "admin_tournament_builder.html"
QUALIFIERS = ROOT / "app" / "services" / "tournament_qualifiers.py"

BUILDER_URL = "/admin/tournaments/{{ tournament.id }}/builder"
BUILDER_IMPORT = (
    "from app.api.v1.tournament_builder "
    "import router as tournament_builder_router"
)
BUILDER_REGISTRATION = "app.include_router(tournament_builder_router)"
BUILDER_BLOCK = (
        "\n# J-LIGA: independent tournament builder (phase 2)\n"
        + BUILDER_IMPORT
        + "\n"
        + BUILDER_REGISTRATION
        + "\n\n"
)

BUTTON = '''
        <div class="alert alert-primary d-flex flex-column flex-sm-row justify-content-between align-items-sm-center gap-2">
            <div>
                <strong><i class="bi bi-diagram-3 me-2"></i> Новый конструктор турниров</strong><br>
                <span class="small">Неограниченные этапы, таблицы, сетки и автоматический выход команд.</span>
            </div>
            <a class="btn btn-primary fw-bold" href="/admin/tournaments/{{ tournament.id }}/builder">
                Открыть конструктор <i class="bi bi-arrow-right ms-1"></i>
            </a>
        </div>
        '''


def is_main_guard(node: ast.stmt) -> bool:
    """Recognize top-level `if __name__ == '__main__'` guards."""
    if not isinstance(node, ast.If):
        return False
    test = node.test
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    if not isinstance(test.ops[0], ast.Eq) or len(test.comparators) != 1:
        return False
    left, right = test.left, test.comparators[0]
    return (
            isinstance(left, ast.Name)
            and left.id == "__name__"
            and isinstance(right, ast.Constant)
            and right.value == "__main__"
    ) or (
            isinstance(right, ast.Name)
            and right.id == "__name__"
            and isinstance(left, ast.Constant)
            and left.value == "__main__"
    )


def has_global_app(module: ast.Module) -> bool:
    """Avoid silently patching an application-factory-only module."""
    for node in module.body:
        if isinstance(node, ast.Assign):
            if any(
                    isinstance(name, ast.Name) and name.id == "app"
                    for target in node.targets
                    for name in ast.walk(target)
            ):
                return True
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == "app":
                return True
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if (alias.asname or alias.name.split(".")[-1]) == "app":
                    return True
    return False


def is_builder_registered(module: ast.Module) -> bool:
    """Check actual registration calls, not merely a stray import or comment."""
    for node in ast.walk(module):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
                isinstance(func, ast.Attribute)
                and func.attr == "include_router"
                and isinstance(func.value, ast.Name)
                and func.value.id == "app"
                and node.args
        ):
            continue
        argument = ast.unparse(node.args[0])
        if argument in {"tournament_builder.router", "tournament_builder_router"}:
            return True
    return False


def update_main(source: str) -> str:
    try:
        module = ast.parse(source, filename=str(MAIN))
    except SyntaxError as exc:
        raise RuntimeError(f"Синтаксическая ошибка в app/main.py: {exc}") from exc

    if is_builder_registered(module):
        return source

    if not has_global_app(module):
        raise RuntimeError(
            "Не найдена глобальная переменная app в app/main.py. "
            "Возможно, используется фабрика приложения. "
            "Пришли содержимое app/main.py для точного подключения."
        )

    lines = source.splitlines(keepends=True)
    guard = next((node for node in module.body if is_main_guard(node)), None)

    if guard is not None:
        insertion_index = guard.lineno - 1
    else:
        insertion_index = len(lines)

    # The app object must exist before the registration is inserted.
    if guard is not None:
        app_def_lines = [
            node.lineno
            for node in module.body
            if isinstance(node, ast.Assign)
               and any(
                isinstance(name, ast.Name) and name.id == "app"
                for target in node.targets
                for name in ast.walk(target)
            )
        ]
        if app_def_lines and min(app_def_lines) >= guard.lineno:
            raise RuntimeError(
                "app создаётся после блока запуска __main__. "
                "Автоматическое подключение остановлено."
            )

    if insertion_index > 0 and lines[insertion_index - 1] and not lines[insertion_index - 1].endswith(("\n", "\r")):
        lines[insertion_index - 1] += "\n"

    lines.insert(insertion_index, BUILDER_BLOCK)
    result = "".join(lines)
    ast.parse(result, filename=str(MAIN))
    return result


def update_structure(source: str) -> str:
    if BUILDER_URL in source:
        return source

    marker = "{% block admin_content %}"
    if marker not in source:
        raise RuntimeError(
            "Не найден блок admin_content в "
            "app/templates/admin_tournament_structure.html. "
            "Файлы не изменены."
        )

    return source.replace(marker, marker + BUTTON, 1)


def save_changed(path: Path, original: str, updated: str) -> bool:
    if original == updated:
        print(f"Без изменений: {path.relative_to(ROOT)}")
        return False

    backup = path.with_name(path.name + ".bak")
    if not backup.exists():
        shutil.copy2(path, backup)

    path.write_text(updated, encoding="utf-8")
    print(f"Обновлён: {path.relative_to(ROOT)} (резервная копия: {backup.name})")
    return True


def main() -> None:
    for path in (MAIN, STRUCTURE, ROUTER, TEMPLATE, QUALIFIERS):
        if not path.is_file():
            raise SystemExit(f"Не найден файл: {path}")

    original_main = MAIN.read_text(encoding="utf-8-sig")
    original_structure = STRUCTURE.read_text(encoding="utf-8-sig")

    # Prepare and validate BOTH changes before writing either file.
    try:
        changed_main = update_main(original_main)
        changed_structure = update_structure(original_structure)
    except RuntimeError as exc:
        raise SystemExit(f"Ошибка: {exc}") from exc

    save_changed(MAIN, original_main, changed_main)
    save_changed(STRUCTURE, original_structure, changed_structure)
    print("Готово. Перезапусти FastAPI и открой конструктор турнира.")


if __name__ == "__main__":
    main()
