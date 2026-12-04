
"""Safely transfer standings qualifiers to a new independent tournament stage."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MatchStatus
from app.models.match import Match
from app.models.tournament_structure import (
    TournamentStage,
    TournamentStageEntry,
    TournamentStageFixture,
    TournamentStageGroup,
    TournamentStageRound,
    TournamentStageStanding,
)
from app.services.tournament_stage_service import (
    StageError,
    recalculate_stage_standings,
)


async def qualify_to_stage(
    db: AsyncSession,
    tournament_id: int,
    source_stage_id: int,
    target_stage_id: int,
    teams_per_group: int,
) -> list[int]:
    """Transfer top teams to an empty stage. Caller commits the transaction."""

    if source_stage_id == target_stage_id:
        raise StageError("Исходный и следующий этап должны различаться")

    if not 1 <= teams_per_group <= 256:
        raise StageError("Укажите количество проходящих команд от 1 до 256")

    locked = (
        await db.scalars(
            select(TournamentStage)
            .where(
                TournamentStage.id.in_([source_stage_id, target_stage_id])
            )
            .order_by(TournamentStage.id)
            .with_for_update()
        )
    ).all()

    stages = {stage.id: stage for stage in locked}
    source = stages.get(source_stage_id)
    target = stages.get(target_stage_id)

    if source is None or target is None:
        raise StageError("Один из этапов не найден")

    if (
        source.tournament_id != tournament_id
        or target.tournament_id != tournament_id
    ):
        raise StageError("Этапы должны принадлежать одному турниру")

    if source.kind not in {"groups", "league"}:
        raise StageError(
            "Отбор по таблице возможен только из лиги или групп"
        )

    if target.kind not in {"knockout", "league"}:
        raise StageError(
            "Автоматический перенос сейчас доступен в лигу или плей-офф"
        )

    if target.status != "draft":
        raise StageError("Следующий этап уже запущен")

    existing_entries = await db.scalar(
        select(TournamentStageEntry.id)
        .where(TournamentStageEntry.stage_id == target_stage_id)
        .limit(1)
    )

    if existing_entries is not None:
        raise StageError(
            "Следующий этап должен быть пустым: иначе посев неоднозначен"
        )

    existing_rounds = await db.scalar(
        select(TournamentStageRound.id)
        .where(TournamentStageRound.stage_id == target_stage_id)
        .limit(1)
    )

    if existing_rounds is not None:
        raise StageError("В следующем этапе уже создан календарь")

    fixtures = (
        await db.scalars(
            select(TournamentStageFixture).where(
                TournamentStageFixture.stage_id == source_stage_id
            )
        )
    ).all()

    if not fixtures:
        raise StageError("В исходном этапе ещё нет календаря")

    if any(fixture.match_id is None for fixture in fixtures):
        raise StageError(
            "Исходный этап содержит неоформленные матчи"
        )

    match_ids = [fixture.match_id for fixture in fixtures]

    completed = await db.scalar(
        select(func.count(Match.id)).where(
            Match.id.in_(match_ids),
            Match.tournament_id == tournament_id,
            Match.status == MatchStatus.FINISHED,
            Match.home_score.isnot(None),
            Match.away_score.isnot(None),
        )
    )

    if completed != len(match_ids):
        raise StageError(
            "Сначала завершите все матчи исходного этапа"
        )

    technical_losses = await db.scalar(
        select(func.count(Match.id)).where(
            Match.id.in_(match_ids),
            Match.tech_loss.is_(True),
        )
    )

    if technical_losses:
        raise StageError(
            "Есть технические поражения: автоматический отбор временно "
            "заблокирован до подключения регламентного расчёта"
        )

    await recalculate_stage_standings(db, source_stage_id)

    rows = (
        await db.scalars(
            select(TournamentStageStanding).where(
                TournamentStageStanding.stage_id == source_stage_id
            )
        )
    ).all()

    selected: list[int] = []

    def ensure_clear_cutoff(
        ordered: list[TournamentStageStanding],
    ) -> None:
        if len(ordered) > teams_per_group:
            if (
                ordered[teams_per_group - 1].points
                == ordered[teams_per_group].points
            ):
                raise StageError(
                    "На границе прохода равенство очков. "
                    "Проверьте личные встречи и регламент перед переносом"
                )

    if source.kind == "groups":
        groups = (
            await db.scalars(
                select(TournamentStageGroup)
                .where(
                    TournamentStageGroup.stage_id == source_stage_id
                )
                .order_by(
                    TournamentStageGroup.sort_order,
                    TournamentStageGroup.id,
                )
            )
        ).all()

        if not groups:
            raise StageError("У исходного этапа нет групп")

        by_group = {
            group.id: sorted(
                (
                    row
                    for row in rows
                    if row.group_id == group.id
                ),
                key=lambda row: (
                    row.position or 10**9,
                    row.team_id,
                ),
            )
            for group in groups
        }

        if any(
            len(group_rows) < teams_per_group
            for group_rows in by_group.values()
        ):
            raise StageError(
                "В одной из групп недостаточно команд для отбора"
            )

        for group_rows in by_group.values():
            ensure_clear_cutoff(group_rows)

        # A1, B1, C1, A2, B2, C2 ...
        for rank in range(teams_per_group):
            for group in groups:
                selected.append(
                    by_group[group.id][rank].team_id
                )

    else:
        sorted_rows = sorted(
            rows,
            key=lambda row: (
                row.position or 10**9,
                row.team_id,
            ),
        )

        if len(sorted_rows) < teams_per_group:
            raise StageError("В таблице недостаточно команд")

        ensure_clear_cutoff(sorted_rows)

        selected = [
            row.team_id
            for row in sorted_rows[:teams_per_group]
        ]

    if len(set(selected)) != len(selected):
        raise StageError(
            "Повторяющаяся команда в результатах отбора"
        )

    if len(selected) < 2:
        raise StageError(
            "В следующий этап должны пройти минимум две команды"
        )

    for seed, team_id in enumerate(selected, start=1):
        db.add(
            TournamentStageEntry(
                stage_id=target_stage_id,
                team_id=team_id,
                group_id=None,
                seed=seed,
            )
        )

    source.status = "finished"

    await db.flush()

    return selected
