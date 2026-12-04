
"""Transactional stage operations. Caller owns commit/rollback."""

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MatchStage, MatchStatus
from app.models.match import Match
from app.models.tournament import Tournament
from app.models.tournament_team import TournamentTeam
from app.models.tournament_structure import (
    TournamentStage, TournamentStageEntry, TournamentStageFixture,
    TournamentStageGroup, TournamentStageRound, TournamentStageStanding,
)
from app.services.tournament_rounds import (
    RoundPlan, generate_knockout_rounds, generate_league_rounds,
)


class StageError(ValueError):
    """Validation or unsafe modification; suitable for HTTP 409/422 translation."""


@dataclass(frozen=True)
class GenerationSummary:
    rounds: int
    fixtures: int
    matches: int
    byes: int


async def _get_stage(db: AsyncSession, stage_id: int, lock: bool = False) -> TournamentStage:
    stmt = select(TournamentStage).where(TournamentStage.id == stage_id)
    if lock:
        stmt = stmt.with_for_update()
    stage = await db.scalar(stmt)
    if stage is None:
        raise StageError("Этап турнира не найден")
    return stage


async def create_stage(
    db: AsyncSession, tournament_id: int, name: str,
    kind: str, circles: int = 1, sort_order: int = 0,
) -> TournamentStage:
    if await db.get(Tournament, tournament_id) is None:
        raise StageError("Турнир не найден")
    name = name.strip()
    if not name or len(name) > 120:
        raise StageError("Название этапа должно содержать от 1 до 120 символов")
    if kind not in {"league", "groups", "knockout"}:
        raise StageError("Тип этапа: league, groups или knockout")
    if type(circles) is not int or circles < 1:
        raise StageError("Количество кругов должно быть положительным")
    if kind == "knockout" and circles != 1:
        raise StageError("Для сетки плей-офф количество кругов должно быть 1")
    stage = TournamentStage(
        tournament_id=tournament_id, name=name, kind=kind,
        circles=circles, sort_order=sort_order, status="draft", settings={},
    )
    db.add(stage)
    await db.flush()
    return stage


async def add_group(
    db: AsyncSession, stage_id: int, name: str, sort_order: int = 0,
) -> TournamentStageGroup:
    stage = await _get_stage(db, stage_id)
    if stage.kind != "groups":
        raise StageError("Группы можно добавлять только в групповой этап")
    name = name.strip()
    if not name or len(name) > 100:
        raise StageError("Название группы должно содержать от 1 до 100 символов")
    if await db.scalar(select(TournamentStageRound.id).where(
        TournamentStageRound.stage_id == stage_id
    ).limit(1)) is not None:
        raise StageError("После генерации календаря состав групп заблокирован")
    group = TournamentStageGroup(stage_id=stage_id, name=name, sort_order=sort_order)
    db.add(group)
    await db.flush()
    return group


async def add_entry(
    db: AsyncSession, stage_id: int, team_id: int,
    group_id: int | None = None, seed: int | None = None,
) -> TournamentStageEntry:
    stage = await _get_stage(db, stage_id)
    if seed is not None and (type(seed) is not int or seed < 1):
        raise StageError("Посев должен быть положительным целым числом")
    if await db.scalar(select(TournamentStageRound.id).where(
        TournamentStageRound.stage_id == stage_id
    ).limit(1)) is not None:
        raise StageError("После генерации календаря состав участников заблокирован")
    registered = await db.scalar(select(TournamentTeam.id).where(
        TournamentTeam.tournament_id == stage.tournament_id,
        TournamentTeam.team_id == team_id,
    ))
    if registered is None:
        raise StageError("Команда не зарегистрирована в этом турнире")
    if stage.kind == "groups":
        group = await db.get(TournamentStageGroup, group_id) if group_id else None
        if group is None or group.stage_id != stage_id:
            raise StageError("Выберите группу этого этапа")
    elif group_id is not None:
        raise StageError("Для этого типа этапа группа не требуется")
    if await db.scalar(select(TournamentStageEntry.id).where(
        TournamentStageEntry.stage_id == stage_id,
        TournamentStageEntry.team_id == team_id,
    )) is not None:
        raise StageError("Команда уже участвует в этом этапе")
    entry = TournamentStageEntry(
        stage_id=stage_id, group_id=group_id, team_id=team_id, seed=seed,
    )
    db.add(entry)
    await db.flush()
    return entry


async def preview_stage(db: AsyncSession, stage_id: int) -> list[RoundPlan]:
    stage = await _get_stage(db, stage_id)
    entries = (await db.scalars(
        select(TournamentStageEntry).where(TournamentStageEntry.stage_id == stage_id)
        .order_by(TournamentStageEntry.seed.asc().nullslast(), TournamentStageEntry.id)
    )).all()
    if len(entries) < 2:
        raise StageError("Для этапа нужно минимум две команды")

    if stage.kind == "knockout":
        return generate_knockout_rounds([entry.team_id for entry in entries])
    if stage.kind == "league":
        return generate_league_rounds([entry.team_id for entry in entries], stage.circles)

    groups = (await db.scalars(
        select(TournamentStageGroup).where(TournamentStageGroup.stage_id == stage_id)
        .order_by(TournamentStageGroup.sort_order, TournamentStageGroup.id)
    )).all()
    if not groups:
        raise StageError("Сначала создайте хотя бы одну группу")
    grouped: dict[int, list[int]] = defaultdict(list)
    for entry in entries:
        if entry.group_id is None:
            raise StageError("Все команды группового этапа должны быть распределены")
        grouped[entry.group_id].append(entry.team_id)

    plans: list[RoundPlan] = []
    for group in groups:
        ids = grouped[group.id]
        if len(ids) < 2:
            raise StageError(f"В группе «{group.name}» должно быть минимум две команды")
        plans.extend(generate_league_rounds(ids, stage.circles, str(group.id)))
    if sum(len(plan.fixtures) for plan in plans) > 100_000:
        raise StageError("Слишком много матчей для одной операции генерации")
    return plans


async def _make_match(
    db: AsyncSession, stage: TournamentStage,
    fixture: TournamentStageFixture, number: int,
    group_name: str | None = None,
) -> None:
    if fixture.match_id is not None:
        return
    home, away = fixture.home_team_id, fixture.away_team_id
    if home is None or away is None:
        return
    if home == away:
        raise StageError("Команда не может играть сама с собой")
    match = Match(
        tournament_id=stage.tournament_id,
        home_team_id=home,
        away_team_id=away,
        round=number,
        group_name=group_name[:50] if group_name else None,
        stage=MatchStage.PLAYOFF if stage.kind == "knockout" else MatchStage.GROUP,
        stage_name=stage.name[:50],
        status=MatchStatus.SCHEDULED,
    )
    db.add(match)
    await db.flush()
    fixture.match_id = match.id


async def generate_stage(db: AsyncSession, stage_id: int) -> GenerationSummary:
    """Creates only new stage data. Never deletes or modifies legacy matches."""
    stage = await _get_stage(db, stage_id, lock=True)
    if stage.status == "finished":
        raise StageError("Завершённый этап нельзя перегенерировать")
    existing = await db.scalar(select(TournamentStageRound.id).where(
        TournamentStageRound.stage_id == stage_id
    ).limit(1))
    if existing is not None:
        raise StageError("Календарь уже создан. Повторная генерация запрещена")

    plans = await preview_stage(db, stage_id)
    groups = (await db.scalars(select(TournamentStageGroup).where(
        TournamentStageGroup.stage_id == stage_id
    ))).all()
    group_names = {str(group.id): group.name for group in groups}
    fixture_lookup: dict[tuple[str, int, int], TournamentStageFixture] = {}
    matches = 0
    byes = 0

    for plan in plans:
        group_id = int(plan.group_key) if plan.group_key else None
        round_obj = TournamentStageRound(
            stage_id=stage_id, group_id=group_id, group_key=plan.group_key,
            number=plan.number, name=plan.name,
        )
        db.add(round_obj)
        await db.flush()
        for spec in plan.fixtures:
            home_source = fixture_lookup.get((plan.group_key, *spec.home_source)) if spec.home_source else None
            away_source = fixture_lookup.get((plan.group_key, *spec.away_source)) if spec.away_source else None
            if spec.home_source and home_source is None:
                raise StageError("Не найден предыдущий матч домашнего участника")
            if spec.away_source and away_source is None:
                raise StageError("Не найден предыдущий матч гостевого участника")
            fixture = TournamentStageFixture(
                stage_id=stage_id, round_id=round_obj.id, position=spec.position,
                home_team_id=spec.home_team_id,
                away_team_id=spec.away_team_id,
                home_source_id=home_source.id if home_source else None,
                away_source_id=away_source.id if away_source else None,
                winner_team_id=spec.bye_winner_id,
                is_bye=spec.bye_winner_id is not None,
            )
            db.add(fixture)
            await db.flush()
            fixture_lookup[(plan.group_key, plan.number, spec.position)] = fixture
            if fixture.is_bye:
                byes += 1
            elif fixture.home_team_id is not None and fixture.away_team_id is not None:
                await _make_match(db, stage, fixture, plan.number, group_names.get(plan.group_key))
                matches += 1

    stage.status = "active"
    if stage.kind == "knockout":
        matches += await advance_knockout(db, stage_id)
    else:
        await recalculate_stage_standings(db, stage_id)
    await db.flush()
    return GenerationSummary(
        rounds=len(plans),
        fixtures=sum(len(plan.fixtures) for plan in plans),
        matches=matches,
        byes=byes,
    )


def _match_winner(match: Match) -> int | None:
    if match.status != MatchStatus.FINISHED:
        return None
    if match.home_score is None or match.away_score is None:
        return None
    if match.home_score > match.away_score:
        return match.home_team_id
    if match.away_score > match.home_score:
        return match.away_team_id
    if match.home_penalty is None or match.away_penalty is None:
        return None
    if match.home_penalty > match.away_penalty:
        return match.home_team_id
    if match.away_penalty > match.home_penalty:
        return match.away_team_id
    return None


async def advance_knockout(db: AsyncSession, stage_id: int) -> int:
    """Resolve winners and materialize later matches when both teams are known."""
    stage = await _get_stage(db, stage_id, lock=True)
    if stage.kind != "knockout":
        raise StageError("Продвижение победителей доступно только для плей-офф")
    rows = (await db.execute(
        select(TournamentStageFixture, TournamentStageRound.number)
        .join(TournamentStageRound, TournamentStageFixture.round_id == TournamentStageRound.id)
        .where(TournamentStageFixture.stage_id == stage_id)
        .order_by(TournamentStageRound.number, TournamentStageFixture.position)
    )).all()
    fixtures = {fixture.id: fixture for fixture, _ in rows}
    match_ids = [fixture.match_id for fixture, _ in rows if fixture.match_id is not None]
    matches = {}
    if match_ids:
        matches = {match.id: match for match in (await db.scalars(
            select(Match).where(Match.id.in_(match_ids))
        )).all()}
    created = 0

    for fixture, number in rows:
        for source_id, side in (
            (fixture.home_source_id, "home_team_id"),
            (fixture.away_source_id, "away_team_id"),
        ):
            if source_id is None:
                continue
            source = fixtures.get(source_id)
            if source is None:
                raise StageError("Повреждена связь между раундами")
            if source.winner_team_id is None:
                continue
            previous = getattr(fixture, side)
            if previous is not None and previous != source.winner_team_id:
                raise StageError("Победитель изменён: требуется ручная проверка сетки")
            setattr(fixture, side, source.winner_team_id)

        if fixture.match_id is None and not fixture.is_bye:
            if fixture.home_team_id is not None and fixture.away_team_id is not None:
                await _make_match(db, stage, fixture, number)
                created += 1

        match = matches.get(fixture.match_id)
        if match is not None:
            winner = _match_winner(match)
            if winner is None and fixture.winner_team_id is not None:
                raise StageError("Результат ранее определённого победителя стал неопределённым")
            if winner is not None:
                if fixture.winner_team_id is not None and fixture.winner_team_id != winner:
                    raise StageError("Результат изменён после продвижения победителя")
                fixture.winner_team_id = winner

    await db.flush()
    return created


async def recalculate_stage_standings(db: AsyncSession, stage_id: int) -> None:
    """Separate stage table; does not change existing tournament standings."""
    stage = await _get_stage(db, stage_id)
    if stage.kind == "knockout":
        raise StageError("Для сетки плей-офф таблица очков не рассчитывается")
    tournament = await db.get(Tournament, stage.tournament_id)
    entries = (await db.scalars(select(TournamentStageEntry).where(
        TournamentStageEntry.stage_id == stage_id
    ))).all()
    existing = (await db.scalars(select(TournamentStageStanding).where(
        TournamentStageStanding.stage_id == stage_id
    ))).all()
    by_team = {row.team_id: row for row in existing}
    groups: dict[int | None, list[TournamentStageStanding]] = defaultdict(list)

    for entry in entries:
        row = by_team.get(entry.team_id)
        if row is None:
            row = TournamentStageStanding(
                stage_id=stage_id, group_id=entry.group_id,
                team_id=entry.team_id, points_adjustment=0,
            )
            db.add(row)
        row.group_id = entry.group_id
        row.played = row.wins = row.draws = row.losses = 0
        row.goals_for = row.goals_against = 0
        row.points = row.points_adjustment or 0
        row.position = None
        by_team[entry.team_id] = row
        groups[entry.group_id].append(row)

    match_ids = (await db.scalars(select(TournamentStageFixture.match_id).where(
        TournamentStageFixture.stage_id == stage_id,
        TournamentStageFixture.match_id.isnot(None),
    ))).all()
    if match_ids:
        matches = (await db.scalars(select(Match).where(
            Match.id.in_(match_ids), Match.status == MatchStatus.FINISHED,
        ))).all()
        for match in matches:
            if match.home_score is None or match.away_score is None:
                continue
            home = by_team.get(match.home_team_id)
            away = by_team.get(match.away_team_id)
            if home is None or away is None:
                raise StageError("В календаре найдена команда вне состава этапа")
            home.played += 1
            away.played += 1
            if match.tech_loss:
                home_goals = 3 if match.home_score > match.away_score else 0
                away_goals = 3 if match.away_score > match.home_score else 0
                if not tournament.tech_loss_goals:
                    home_goals = away_goals = 0
            else:
                home_goals, away_goals = match.home_score, match.away_score
            home.goals_for += home_goals
            home.goals_against += away_goals
            away.goals_for += away_goals
            away.goals_against += home_goals
            if home_goals > away_goals:
                home.wins += 1
                away.losses += 1
                home.points += tournament.points_win if tournament.points_win is not None else 3
                away.points += tournament.points_loss if tournament.points_loss is not None else 0
            elif home_goals < away_goals:
                away.wins += 1
                home.losses += 1
                away.points += tournament.points_win if tournament.points_win is not None else 3
                home.points += tournament.points_loss if tournament.points_loss is not None else 0
            else:
                home.draws += 1
                away.draws += 1
                home.points += tournament.points_draw if tournament.points_draw is not None else 1
                away.points += tournament.points_draw if tournament.points_draw is not None else 1

    for rows in groups.values():
        rows.sort(key=lambda row: (
            -row.points,
            -(row.goals_for - row.goals_against),
            -row.goals_for,
            -row.wins,
            row.team_id,
        ))
        for position, row in enumerate(rows, start=1):
            row.position = position
    await db.flush()


async def sync_finished_match(db: AsyncSession, match_id: int) -> None:
    """Hook for existing match-edit handlers (integration in next phase)."""
    stage_id = await db.scalar(select(TournamentStageFixture.stage_id).where(
        TournamentStageFixture.match_id == match_id
    ))
    if stage_id is None:
        return
    stage = await _get_stage(db, stage_id)
    if stage.kind == "knockout":
        await advance_knockout(db, stage_id)
    else:
        await recalculate_stage_standings(db, stage_id)
