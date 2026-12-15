
# -*- coding: utf-8 -*-

import asyncio

from sqlalchemy import select, func

from app.db.session import get_db
from app.models.player import Player


CHECK_ID = 727


async def main():
    generator = get_db()
    db = await anext(generator)

    try:
        total = await db.scalar(
            select(func.count(Player.id))
        )

        print("=" * 80)
        print("ИГРОКИ J-LIGA")
        print("Всего игроков:", total)
        print("=" * 80)

        players = (
            await db.scalars(
                select(Player).order_by(Player.id)
            )
        ).all()

        for player in players:
            position = getattr(
                player.position, "value", player.position
            )

            birth = (
                player.date_of_birth.strftime("%d.%m.%Y")
                if player.date_of_birth else "Не указана"
            )

            print(
                f"ID: {player.id:<7} | "
                f"{player.last_name} {player.first_name} | "
                f"{birth} | "
                f"{position or 'Не указана'}"
            )

        print()
        print("=" * 80)
        print(f"ПРОВЕРКА ИГРОКА ID {CHECK_ID}")
        print("=" * 80)

        player = await db.get(Player, CHECK_ID)

        if player:
            print("ИГРОК НАЙДЕН!")
            print("ID:", player.id)
            print(
                "ФИО:",
                player.last_name,
                player.first_name
            )
            print("Дата рождения:", player.date_of_birth)
            print("Позиция:", player.position)
        else:
            print(
                f"Игрок с ID {CHECK_ID} "
                "отсутствует в этой базе данных."
            )

    finally:
        await generator.aclose()


if __name__ == "__main__":
    asyncio.run(main())
