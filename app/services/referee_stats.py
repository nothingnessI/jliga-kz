# JLIGA_REFEREES_STAGE1_V1
"""Учёт судей: завершённые матчи считаются автоматически из назначений."""
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.referee import Referee, MatchOfficial
from app.models.match import Match
from app.models.enums import MatchStatus

ROLES = ("MAIN", "ASSISTANT_1", "ASSISTANT_2", "INSPECTOR")
ROLE_NAMES = {
    "MAIN": "Главный судья",
    "ASSISTANT_1": "Ассистент 1",
    "ASSISTANT_2": "Ассистент 2",
    "INSPECTOR": "Инспектор",
}


async def referee_statistics(db: AsyncSession, referee_id: int) -> dict:
    """Не включает будущие или отменённые матчи. Инспектирование отдельно."""
    rows = (await db.execute(
        select(MatchOfficial.role, func.count(MatchOfficial.id))
        .join(Match, Match.id == MatchOfficial.match_id)
        .where(MatchOfficial.referee_id == referee_id, Match.status == MatchStatus.FINISHED)
        .group_by(MatchOfficial.role)
    )).all()
    by_role = dict.fromkeys(ROLES, 0)
    by_role.update({str(role): int(count) for role, count in rows})
    upcoming = await db.scalar(
        select(func.count(MatchOfficial.id))
        .join(Match, Match.id == MatchOfficial.match_id)
        .where(MatchOfficial.referee_id == referee_id, Match.status == MatchStatus.SCHEDULED)
    ) or 0
    return {
        "by_role": by_role,
        "refereed_matches": sum(by_role[x] for x in ROLES if x != "INSPECTOR"),
        "inspected_matches": by_role["INSPECTOR"],
        "upcoming_assignments": int(upcoming),
    }


async def assign_officials(
    db: AsyncSession,
    match_id: int,
    assignments: dict[str, int],
):
    """Сохраняет от 0 до 4 назначений судей."""

    from fastapi import HTTPException
    from sqlalchemy import delete

    if (
        not isinstance(assignments, dict)
        or set(assignments) - set(ROLES)
    ):
        raise HTTPException(
            422,
            "Неизвестная судейская роль",
        )

    ids = list(assignments.values())

    if any(
        type(x) is not int or x <= 0
        for x in ids
    ):
        raise HTTPException(
            422,
            "Некорректный ID судьи",
        )

    if len(ids) != len(set(ids)):
        raise HTTPException(
            422,
            "Один человек не может занимать две роли",
        )

    match = await db.get(Match, match_id)

    if match is None:
        raise HTTPException(
            404,
            "Матч не найден",
        )

    if ids:
        found = (
            await db.scalars(
                select(Referee.id).where(
                    Referee.id.in_(ids)
                )
            )
        ).all()

        if len(set(found)) != len(ids):
            raise HTTPException(
                422,
                "Некоторые судьи не найдены",
            )

    await db.execute(
        delete(MatchOfficial).where(
            MatchOfficial.match_id == match_id
        )
    )

    await db.flush()

    db.add_all(
        MatchOfficial(
            match_id=match_id,
            referee_id=assignments[role],
            role=role,
        )
        for role in ROLES
        if role in assignments
    )

    await db.flush()

    # Транзакцию фиксирует вызывающий обработчик после сохранения матча.

# JLIGA_OPTIONAL_OFFICIALS_V1
