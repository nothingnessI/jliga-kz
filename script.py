
from pathlib import Path
from datetime import datetime
import ast
import shutil
import sys

from jinja2 import Environment


ROOT = Path(__file__).resolve().parent

PAGES = ROOT / "app/api/v1/pages.py"
TEMPLATE = ROOT / "app/templates/admin_tournament_form.html"

MARKER = "JLIGA_TOURNAMENT_DUPLICATES_V1"


CREATE_CHECK = '''
    # JLIGA_TOURNAMENT_DUPLICATES_V1
    from sqlalchemy.exc import IntegrityError

    existing_id = await db.scalar(
        select(Tournament.id).where(
            Tournament.name == name,
            Tournament.season == season,
        )
    )

    if existing_id is not None:
        return RedirectResponse(
            url="/admin/tournaments/create?duplicate=1",
            status_code=303,
        )

'''


EDIT_CHECK = '''
    # JLIGA_TOURNAMENT_DUPLICATES_V1
    from sqlalchemy.exc import IntegrityError

    existing_id = await db.scalar(
        select(Tournament.id).where(
            Tournament.name == name,
            Tournament.season == season,
            Tournament.id != tournament_id,
        )
    )

    if existing_id is not None:
        return RedirectResponse(
            url=f"/admin/tournaments/{tournament_id}/edit?duplicate=1",
            status_code=303,
        )

'''


CREATE_SAVE = '''
    try:
        await crud_tournament.create(
            db,
            obj_in=tournament_in,
        )
    except IntegrityError as exc:
        await db.rollback()

        if "uq_tournament_name_season" not in str(exc):
            raise

        return RedirectResponse(
            url="/admin/tournaments/create?duplicate=1",
            status_code=303,
        )
'''


EDIT_SAVE = '''
    try:
        await crud_tournament.update(
            db,
            db_obj=tournament,
            obj_in=tournament_in,
        )
    except IntegrityError as exc:
        await db.rollback()

        if "uq_tournament_name_season" not in str(exc):
            raise

        return RedirectResponse(
            url=f"/admin/tournaments/{tournament_id}/edit?duplicate=1",
            status_code=303,
        )
'''


ERROR_BANNER = '''
{% if request.query_params.get('duplicate') == '1' %}
<div
    class="alert alert-warning border-0 shadow-sm d-flex align-items-start gap-3 mb-4"
    role="alert"
>
    <i class="bi bi-exclamation-triangle-fill fs-4"></i>

    <div>
        <div class="fw-bold mb-1">
            Турнир уже существует
        </div>

        <div>
            Турнир с таким названием и сезоном уже существует
            в базе данных J-LIGA.
        </div>

        <div class="small mt-2">
            Укажите другое название или сезон.
            Если хотите изменить существующий турнир,
            откройте его через список турниров.
        </div>
    </div>
</div>
{% endif %}
'''


def function_node(source, name):
    tree = ast.parse(source)

    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.AsyncFunctionDef)
        and node.name == name
    ]

    if len(nodes) != 1:
        raise RuntimeError(
            f"Не удалось найти функцию {name}"
        )

    return nodes[0]


def patch_function(source, name, check, save):
    node = function_node(source, name)

    lines = source.splitlines(keepends=True)

    fragment = "".join(
        lines[node.lineno - 1:node.end_lineno]
    )

    if MARKER in fragment:
        return source

    if name == "admin_tournament_create":
        insert_anchor = (
            '    logo_url = await save_upload_file('
            'logo, "tournaments")'
        )

        save_anchor = (
            "    await crud_tournament.create("
            "db, obj_in=tournament_in)"
        )

    else:
        insert_anchor = (
            '    new_logo_url = await save_upload_file('
            'logo, "tournaments")'
        )

        save_anchor = (
            "    await crud_tournament.update("
            "db, db_obj=tournament, obj_in=tournament_in)"
        )

    if fragment.count(insert_anchor) != 1:
        raise RuntimeError(
            f"{name}: не найдено место "
            "предварительной проверки."
        )

    if fragment.count(save_anchor) != 1:
        raise RuntimeError(
            f"{name}: не найден вызов сохранения."
        )

    # Проверка перед загрузкой логотипа:
    # дубликат не должен оставлять лишний файл.
    fragment = fragment.replace(
        insert_anchor,
        check + insert_anchor,
        1,
    )

    # Перехват ошибки уникальности из PostgreSQL.
    fragment = fragment.replace(
        save_anchor,
        save.rstrip(),
        1,
    )

    return (
        "".join(lines[:node.lineno - 1])
        + fragment
        + "".join(lines[node.end_lineno:])
    )


def patch_pages(source):
    source = patch_function(
        source,
        "admin_tournament_create",
        CREATE_CHECK,
        CREATE_SAVE,
    )

    source = patch_function(
        source,
        "admin_tournament_edit",
        EDIT_CHECK,
        EDIT_SAVE,
    )

    return source


def patch_template(source):
    banner_marker = (
        "Турнир с таким названием и сезоном "
        "уже существует"
    )

    if banner_marker in source:
        return source

    anchor = "{% block admin_content %}"

    if source.count(anchor) != 1:
        raise RuntimeError(
            "Не найден блок admin_content "
            "в admin_tournament_form.html"
        )

    return source.replace(
        anchor,
        anchor + "\n" + ERROR_BANNER,
        1,
    )


def validate(changes):
    ast.parse(changes[PAGES])

    environment = Environment()
    environment.parse(changes[TEMPLATE])

    for function_name in (
        "admin_tournament_create",
        "admin_tournament_edit",
    ):
        node = function_node(
            changes[PAGES],
            function_name,
        )

        lines = changes[PAGES].splitlines()

        fragment = "\n".join(
            lines[node.lineno - 1:node.end_lineno]
        )

        required = [
            MARKER,
            "IntegrityError",
            "await db.rollback()",
            "uq_tournament_name_season",
            "duplicate=1",
        ]

        for token in required:
            if token not in fragment:
                raise RuntimeError(
                    f"{function_name}: отсутствует {token}"
                )


def main():
    for path in (PAGES, TEMPLATE):
        if not path.is_file():
            raise FileNotFoundError(
                f"Файл не найден: {path}"
            )

    originals = {
        PAGES: PAGES.read_text(
            encoding="utf-8-sig"
        ),
        TEMPLATE: TEMPLATE.read_text(
            encoding="utf-8-sig"
        ),
    }

    # Сначала подготавливаем оба файла в памяти.
    changes = {
        PAGES: patch_pages(originals[PAGES]),
        TEMPLATE: patch_template(
            originals[TEMPLATE]
        ),
    }

    # Проверяем до записи.
    validate(changes)

    modified = [
        path
        for path in (PAGES, TEMPLATE)
        if changes[path] != originals[path]
    ]

    if not modified:
        print(
            "Защита от дубликатов уже установлена."
        )
        return

    timestamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )

    backups = {}

    try:
        for path in modified:
            backup = path.with_name(
                path.name
                + ".backup-"
                + timestamp
            )

            shutil.copy2(path, backup)
            backups[path] = backup

        for path in modified:
            path.write_text(
                changes[path],
                encoding="utf-8",
            )

            print(
                "Обновлён:",
                path.relative_to(ROOT)
            )

    except Exception:
        for path, backup in backups.items():
            shutil.copy2(
                backup,
                path,
            )

        raise

    print()
    print("Защита от дубликатов установлена.")
    print()
    print("Создание турниров: защищено.")
    print("Редактирование турниров: защищено.")
    print("Ошибки уникальности: обработаны.")
    print("Откат транзакции: добавлен.")
    print("Сообщение в форме: добавлено.")
    print()
    print("Существующие данные не изменены.")
    print("Миграции Alembic не требуются.")
    print()
    print("Резервные копии:")

    for backup in backups.values():
        print(backup)

    print()
    print("Перезапусти FastAPI.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print()
        print("ОШИБКА:", error)
        print("Изменения не завершены.")
        sys.exit(1)
