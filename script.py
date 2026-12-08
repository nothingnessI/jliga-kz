
from pathlib import Path
import shutil
from datetime import datetime
import ast

path = Path("app/api/v1/pages.py")

if not path.exists():
    raise SystemExit("Ошибка: app/api/pages.py не найден")

source = path.read_text(encoding="utf-8-sig")

old = '''    keywords = ["примера", "сегунда", "терсера", "региональ", "junior", "primera", "segunda", "tersera", "regional"]
    conditions = [Tournament.name.ilike(f"%{kw}%") for kw in keywords]

    stmt_tournaments = select(Tournament).where(
        Tournament.season == latest_season,
        or_(*conditions)
    ).order_by(
        Tournament.sort_order.asc(),
        Tournament.name.asc()
    )'''

new = '''    stmt_tournaments = select(Tournament).where(
        Tournament.season == latest_season
    ).order_by(
        Tournament.sort_order.asc(),
        Tournament.name.asc()
    )'''

if old not in source:
    if new in source:
        print("Исправление уже установлено.")
    else:
        raise SystemExit(
            "Исходный фрагмент не найден. Файл не изменён."
        )
else:
    updated = source.replace(old, new, 1)

    ast.parse(updated)

    backup = path.with_name(
        path.name + ".bak-" +
        datetime.now().strftime("%Y%m%d-%H%M%S")
    )

    shutil.copy2(path, backup)
    path.write_text(updated, encoding="utf-8")

    print("Готово!")
    print("Фильтрация турниров по названию убрана.")
    print("Все турниры последнего сезона доступны в списке.")
    print("Резервная копия:", backup)
