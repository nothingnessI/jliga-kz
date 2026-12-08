
from pathlib import Path
from datetime import datetime
import shutil
import ast
import sys

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "app/api/v1/pages.py"

MARKER = "JLIGA_ACTIVE_MATCH_TOURNAMENTS_V1"

OLD = '''@router.get("/admin/matches/create")
async def admin_match_create_form(request: Request, db: AsyncSession = Depends(get_db)):
    user = await get_admin_from_cookie(request, db)
    if isinstance(user, RedirectResponse): return user

    tournaments = (await db.execute(select(Tournament).order_by(Tournament.name))).scalars().all()
    teams = (await db.execute(select(Team).order_by(Team.name))).scalars().all()
    stadiums = await crud_stadium.get_multi(db, limit=100)
'''

NEW = '''@router.get("/admin/matches/create")
async def admin_match_create_form(request: Request, db: AsyncSession = Depends(get_db)):
    user = await get_admin_from_cookie(request, db)
    if isinstance(user, RedirectResponse): return user

    # JLIGA_ACTIVE_MATCH_TOURNAMENTS_V1
    # Обновляем статусы турниров с истекшей датой окончания.
    await check_and_finish_expired_tournaments(db)

    # Показываем только незавершённые турниры.
    tournaments = (
        await db.execute(
            select(Tournament)
            .where(
                Tournament.status.in_([
                    TournamentStatus.ACTIVE,
                    TournamentStatus.ACCEPTING_APPLICATIONS,
                ])
            )
            .order_by(
                Tournament.season.desc(),
                Tournament.sort_order.asc(),
                Tournament.name.asc(),
            )
        )
    ).scalars().all()

    teams = (await db.execute(select(Team).order_by(Team.name))).scalars().all()
    stadiums = await crud_stadium.get_multi(db, limit=100)
'''


def main():
    if not FILE.is_file():
        raise FileNotFoundError(
            f"Файл не найден: {FILE}"
        )

    original = FILE.read_text(encoding="utf-8-sig")

    if MARKER in original:
        print("Исправление уже установлено.")
        return

    count = original.count(OLD)

    if count != 1:
        raise RuntimeError(
            "Не удалось найти точный обработчик "
            "создания матча. "
            f"Совпадений: {count}. "
            "Файл не изменён."
        )

    updated = original.replace(OLD, NEW, 1)

    # Проверка синтаксиса до записи.
    ast.parse(updated)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    backup = FILE.with_name(
        FILE.name + ".bak-match-filter-" + stamp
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

    print()
    print("ГОТОВО!")
    print()
    print("В создании матча доступны:")
    print("  - Активные турниры")
    print("  - Турниры с приёмом заявок")
    print()
    print("Завершённые турниры скрыты.")
    print("Новые сезоны отображаются первыми.")
    print("История матчей не изменена.")
    print("Редактирование матчей не изменено.")
    print()
    print("Резервная копия:", backup)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ОШИБКА:", exc)
        sys.exit(1)
