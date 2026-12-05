
from pathlib import Path
from datetime import datetime
import ast
import re
import shutil


ROOT = Path(__file__).resolve().parent

PAGES = ROOT / "app/api/v1/pages.py"
TEMPLATE = ROOT / "app/templates/admin_teams.html"

MARKER = "JLIGA_GLOBAL_SEARCH_V2"
PER_PAGE = 20


ROUTE = r'''@router.get("/admin/teams")
async def admin_teams_list(
    request: Request,
    show_all: bool = False,
    page: int = 1,
    q: str = "",
    db: AsyncSession = Depends(get_db),
):
    # JLIGA_GLOBAL_SEARCH_V2

    user = await get_admin_from_cookie(request, db)

    if isinstance(user, RedirectResponse):
        return user

    from sqlalchemy import func, or_

    from app.models.tournament_team import TournamentTeam
    from app.models.tournament import Tournament
    from app.models.enums import TournamentStatus

    active_tt_stmt = (
        select(TournamentTeam.team_id)
        .join(Tournament)
        .where(
            Tournament.status == TournamentStatus.ACTIVE
        )
    )

    active_team_ids = (
        (await db.execute(active_tt_stmt))
        .scalars()
        .all()
    )

    await db.execute(
        update(Team).values(is_active=False)
    )

    if active_team_ids:
        await db.execute(
            update(Team)
            .where(Team.id.in_(active_team_ids))
            .values(is_active=True)
        )

    await db.commit()

    query = select(Team)

    if not show_all:
        query = query.where(
            Team.is_active.is_(True)
        )

    q = q.strip()[:100]

    if q:
        escaped = (
            q.replace("\\", "\\\\")
             .replace("%", "\\%")
             .replace("_", "\\_")
        )

        pattern = f"%{escaped}%"

        filters = [
            Team.name.ilike(
                pattern,
                escape="\\"
            ),
            Team.city.ilike(
                pattern,
                escape="\\"
            ),
            Team.coach_name.ilike(
                pattern,
                escape="\\"
            ),
        ]

        query = query.where(
            or_(*filters)
        )

    total_teams = await db.scalar(
        select(func.count()).select_from(
            query.order_by(None).subquery()
        )
    ) or 0

    total_pages = max(
        1,
        (total_teams + 19) // 20
    )

    page = max(
        1,
        min(page, total_pages)
    )

    query = (
        query
        .order_by(Team.name, Team.id)
        .offset((page - 1) * 20)
        .limit(20)
    )

    teams = (
        (await db.execute(query))
        .scalars()
        .all()
    )

    return await render_page(
        request,
        db,
        "admin_teams.html",
        context={
            "user": user,
            "teams": teams,
            "show_all": show_all,
            "page": page,
            "total_pages": total_pages,
            "total_teams": total_teams,
            "q": q,
        },
    )
'''


SEARCH = '''<!-- JLIGA_GLOBAL_SEARCH_V2 -->

<form
    action="/admin/teams"
    method="get"
    id="jliga-server-team-search"
    class="card border-0 shadow-sm mb-4"
>
    <div class="card-body p-3">

        <label
            for="jliga-team-search"
            class="form-label fw-bold"
        >
            Поиск по всем командам
        </label>

        <input
            type="hidden"
            name="show_all"
            value="{{ 'true' if show_all else 'false' }}"
        >

        <div class="input-group">

            <input
                id="jliga-team-search"
                name="q"
                type="search"
                class="form-control"
                placeholder="Название, город или тренер..."
                value="{{ q }}"
                maxlength="100"
                autocomplete="off"
            >

            <button
                type="submit"
                class="btn btn-primary"
            >
                Найти
            </button>

            {% if q %}
            <a
                href="/admin/teams?show_all={{ 'true' if show_all else 'false' }}"
                class="btn btn-outline-secondary"
            >
                Сбросить
            </a>
            {% endif %}

        </div>

        <div class="form-text">
            Поиск выполняется по всей базе данных,
            а не только по текущей странице.
        </div>

    </div>
</form>

<script>
(function () {
    "use strict";

    const form = document.getElementById(
        "jliga-server-team-search"
    );

    const input = document.getElementById(
        "jliga-team-search"
    );

    if (!form || !input) {
        return;
    }

    let timer;

    input.addEventListener("input", function () {
        clearTimeout(timer);

        timer = setTimeout(function () {
            form.requestSubmit();
        }, 650);
    });

    // Скрываем старый браузерный поисковик,
    // который видел только текущую страницу.

    document.querySelectorAll("input").forEach(
        function (old) {
            if (old === input) {
                return;
            }

            const placeholder =
                old.placeholder || "";

            if (
                !/название, город или тренер/i.test(
                    placeholder
                )
            ) {
                return;
            }

            const container = old.closest(".card");

            if (
                container &&
                !container.contains(form)
            ) {
                container.style.display = "none";
            } else {
                old.style.display = "none";
            }
        }
    );
})();
</script>
'''


PAGER = '''<!-- JLIGA_GLOBAL_SEARCH_V2_PAGER -->

<nav
    aria-label="Пагинация команд"
    class="d-flex flex-wrap justify-content-between align-items-center gap-3 my-4"
>
    <div class="text-muted small">
        Показано
        {{ ((page - 1) * 20 + 1) if total_teams else 0 }}
        –
        {{ [page * 20, total_teams]|min }}
        из {{ total_teams }}
    </div>

    {% if total_pages > 1 %}

    <div class="d-flex flex-wrap gap-2 align-items-center">

        {% if page > 1 %}
        <a
            class="btn btn-sm btn-outline-secondary"
            href="{{ request.url.include_query_params(page=page-1, q=q, show_all=show_all) }}"
        >
            ← Назад
        </a>
        {% endif %}

        {% for n in range(
            [1, page-2]|max,
            [total_pages, page+2]|min + 1
        ) %}

        <a
            class="btn btn-sm {{ 'btn-primary' if n == page else 'btn-outline-secondary' }}"
            href="{{ request.url.include_query_params(page=n, q=q, show_all=show_all) }}"
        >
            {{ n }}
        </a>

        {% endfor %}

        {% if page < total_pages %}
        <a
            class="btn btn-sm btn-outline-secondary"
            href="{{ request.url.include_query_params(page=page+1, q=q, show_all=show_all) }}"
        >
            Далее →
        </a>
        {% endif %}

    </div>

    {% endif %}
</nav>
'''


def update_pages(source):
    tree = ast.parse(source)

    routes = [
        node
        for node in tree.body
        if (
            isinstance(node, ast.AsyncFunctionDef)
            and node.name == "admin_teams_list"
        )
    ]

    if len(routes) != 1:
        raise RuntimeError(
            "Ожидался ровно один обработчик "
            "admin_teams_list в pages.py"
        )

    node = routes[0]

    decorator_lines = [
        decorator.lineno
        for decorator in node.decorator_list
    ]

    start_line = min(
        decorator_lines + [node.lineno]
    )

    lines = source.splitlines(
        keepends=True
    )

    current = "".join(
        lines[start_line - 1:node.end_lineno]
    )

    valid_routes = (
        '@router.get("/admin/teams")',
        "@router.get('/admin/teams')",
    )

    if not any(
        route in current
        for route in valid_routes
    ):
        raise RuntimeError(
            "Функция admin_teams_list не соответствует "
            "маршруту GET /admin/teams"
        )

    if MARKER in current:
        return source

    return (
        "".join(lines[:start_line - 1])
        + ROUTE
        + "\n"
        + "".join(lines[node.end_lineno:])
    )


def update_template(source):
    if MARKER in source:
        return source

    # Удаляем пагинацию из предыдущего скрипта.
    # Иначе на странице появятся два блока навигации.

    source = re.sub(
        r"(?s)\{#\s*JLIGA_TEAMS_SERVER_PAGINATION_V1\s*#\}.*?</nav>",
        "",
        source,
    )

    if "JLIGA_GLOBAL_TEAM_SEARCH_V1" in source:
        raise RuntimeError(
            "Обнаружена частичная установка старого "
            "глобального поиска. Автоматическая "
            "замена остановлена."
        )

    anchor = "<!-- СПИСОК КОМАНД -->"

    if source.count(anchor) != 1:
        anchor = "{% for team in teams %}"

    if source.count(anchor) != 1:
        raise RuntimeError(
            "Не найдено однозначное место списка "
            "команд в admin_teams.html"
        )

    source = source.replace(
        anchor,
        SEARCH + "\n" + anchor,
        1,
    )

    # Сохраняем поисковый запрос при смене фильтра.

    source = source.replace(
        'href="/admin/teams?show_all=true"',
        'href="/admin/teams?show_all=true&amp;q={{ q|urlencode }}"',
    )

    source = source.replace(
        'href="/admin/teams" class="btn btn-sm btn-outline-secondary"',
        'href="/admin/teams?q={{ q|urlencode }}" class="btn btn-sm btn-outline-secondary"',
    )

    if source.count("{% endblock %}") != 1:
        raise RuntimeError(
            "Нельзя однозначно найти конец шаблона"
        )

    return source.replace(
        "{% endblock %}",
        PAGER + "\n{% endblock %}",
        1,
    )


def main():
    for path in (PAGES, TEMPLATE):
        if not path.is_file():
            raise FileNotFoundError(
                f"Не найден файл: {path}"
            )

    originals = {
        path: path.read_text(
            encoding="utf-8-sig"
        )
        for path in (PAGES, TEMPLATE)
    }

    # Сначала готовим изменения в памяти.
    # Если обнаружена ошибка, исходные файлы
    # не будут перезаписаны.

    changes = {
        PAGES: update_pages(
            originals[PAGES]
        ),

        TEMPLATE: update_template(
            originals[TEMPLATE]
        ),
    }

    # Проверяем синтаксис Python.

    ast.parse(changes[PAGES])

    # Проверяем синтаксис шаблона Jinja2.

    from jinja2 import Environment

    Environment().parse(
        changes[TEMPLATE]
    )

    changed_paths = [
        path
        for path in changes
        if originals[path] != changes[path]
    ]

    if not changed_paths:
        print(
            "Глобальный поиск уже установлен."
        )
        return

    timestamp = datetime.now().strftime(
        "%Y%m%d-%H%M%S"
    )

    backups = {}

    try:
        # Создаём резервные копии.

        for path in changed_paths:
            backup = path.with_name(
                path.name
                + ".backup-"
                + timestamp
            )

            shutil.copy2(
                path,
                backup
            )

            backups[path] = backup

        # Записываем новые версии.

        for path in changed_paths:
            path.write_text(
                changes[path],
                encoding="utf-8"
            )

            print(
                "Изменён:",
                path.relative_to(ROOT)
            )

    except Exception:
        # Возвращаем прежние файлы при ошибке записи.

        for path, backup in backups.items():
            shutil.copy2(
                backup,
                path
            )

        raise

    print()
    print("Готово!")
    print()
    print("Поиск работает по всей базе данных.")
    print("По 20 команд на страницу.")
    print("Поиск по названию, городу и тренеру.")
    print("Фильтр активных команд сохранён.")
    print()
    print("Резервные копии:")

    for backup in backups.values():
        print(backup)

    print()
    print("Перезапусти FastAPI.")


if __name__ == "__main__":
    main()
