# JLIGA_NUMBER_PREFLIGHT_AST_V2
"""Read-only pre-submit jersey conflict check for a coach application."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.player import Player
from app.models.team_player import TeamPlayer


async def validate_official_jersey_numbers(
    db: AsyncSession,
    team_id: int,
    tournament_id: int,
    players,
) -> None:
    """
    Проверяем номера, занятые официальным составом.

    Игроки, присутствующие в текущей заявке,
    могут менять номера между собой.

    Финальная проверка при одобрении сохраняется.
    """

    selected_ids = {
        item.existing_player_id
        for item in players
        if item.existing_player_id is not None
    }

    numbers = {
        item.jersey_number
        for item in players
        if item.jersey_number is not None
    }

    if not numbers:
        return

    rows = (
        await db.execute(
            select(TeamPlayer, Player)
            .join(
                Player,
                Player.id == TeamPlayer.player_id,
            )
            .where(
                TeamPlayer.team_id == team_id,
                TeamPlayer.tournament_id == tournament_id,
                TeamPlayer.is_active.is_(True),
                TeamPlayer.jersey_number.in_(numbers),
            )
        )
    ).all()

    conflicts = []

    for official, owner in rows:
        if official.player_id in selected_ids:
            continue

        owner_name = (
            f"{owner.last_name} {owner.first_name}"
        ).strip()

        for applicant in players:
            if (
                applicant.jersey_number
                != official.jersey_number
            ):
                continue

            applicant_name = (
                f"{applicant.last_name} "
                f"{applicant.first_name}"
            ).strip()

            conflicts.append(
                f"№{official.jersey_number}: "
                f"{applicant_name} — "
                f"номер занят игроком "
                f"официального состава "
                f"{owner_name} "
                f"(ID {owner.id})"
            )

    if conflicts:
        raise HTTPException(
            status_code=409,
            detail=(
                "Невозможно отправить заявку: "
                "обнаружены занятые номера. "
                "Измените номера игроков или "
                "обратитесь к администратору. "
                + "; ".join(conflicts[:12])
            ),
        )
