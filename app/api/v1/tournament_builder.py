
"""HTML admin controller for the independent tournament stage builder."""

import hashlib
import hmac
from collections import defaultdict
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.pages import get_admin_from_cookie, render_page
from app.core.config import settings
from app.db.session import get_db
from app.models.match import Match
from app.models.team import Team
from app.models.tournament import Tournament
from app.models.tournament_team import TournamentTeam
from app.models.tournament_structure import (
    TournamentStage,
    TournamentStageEntry,
    TournamentStageFixture,
    TournamentStageGroup,
    TournamentStageRound,
    TournamentStageStanding,
)
from app.services.tournament_qualifiers import qualify_to_stage
from app.services.tournament_stage_service import (
    StageError,
    add_entry,
    add_group,
    advance_knockout,
    create_stage,
    generate_stage,
    preview_stage,
    recalculate_stage_standings,
)

router = APIRouter(tags=["Админ: конструктор турниров"])


def _url(tournament_id: int, **query: str) -> str:
    base = f"/admin/tournaments/{tournament_id}/builder"
    return base + ("?" + urlencode(query) if query else "")


def _back(
    tournament_id: int,
    *,
    ok: str = "",
    error: str = "",
) -> RedirectResponse:
    message = (ok or error)[:220]
    return RedirectResponse(
        _url(
            tournament_id,
            **({"ok": message} if ok else {"error": message}),
        ),
        status_code=303,
    )


def _csrf_token(request: Request) -> str:
    token = request.cookies.get("access_token", "")

    if not token:
        return ""

    return hmac.new(
        str(settings.SECRET_KEY).encode("utf-8"),
        ("jliga-tournament-builder:" + token).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _check_csrf(request: Request, supplied: str) -> None:
    expected = _csrf_token(request)

    if not expected or not hmac.compare_digest(expected, supplied):
        raise StageError(
            "Форма устарела. Обновите страницу и повторите действие"
        )


async def _auth(request: Request, db: AsyncSession):
    return await get_admin_from_cookie(request, db)


async def _stage(
    db: AsyncSession,
    tournament_id: int,
    stage_id: int,
) -> TournamentStage:
    stage = await db.scalar(
        select(TournamentStage).where(
            TournamentStage.id == stage_id,
            TournamentStage.tournament_id == tournament_id,
        )
    )

    if stage is None:
        raise StageError("Этап не найден в выбранном турнире")

    return stage


async def _editable(
    db: AsyncSession,
    stage: TournamentStage,
) -> None:
    if stage.status != "draft":
        raise StageError(
            "Изменять состав можно только до генерации календаря"
        )

    existing = await db.scalar(
        select(TournamentStageRound.id)
        .where(TournamentStageRound.stage_id == stage.id)
        .limit(1)
    )

    if existing is not None:
        raise StageError("Календарь уже создан")


async def _apply(
    request,
    db,
    tournament_id,
    csrf,
    operation,
    success,
):
    user = await _auth(request, db)

    if isinstance(user, RedirectResponse):
        return user

    try:
        _check_csrf(request, csrf)

        if await db.get(Tournament, tournament_id) is None:
            raise StageError("Турнир не найден")

        await operation()
        await db.commit()

        return _back(tournament_id, ok=success)

    except (StageError, ValueError) as exc:
        await db.rollback()
        return _back(tournament_id, error=str(exc))

    except IntegrityError:
        await db.rollback()
        return _back(
            tournament_id,
            error="Дублирующееся название, команда или запись",
        )


@router.get("/admin/tournaments/{tournament_id}/builder")
async def builder_page(
    tournament_id: int,
    request: Request,
    preview: int | None = Query(default=None),
    ok: str = Query(default=""),
    error: str = Query(default=""),
    db: AsyncSession = Depends(get_db),
):
    user = await _auth(request, db)

    if isinstance(user, RedirectResponse):
        return user

    tournament = await db.get(Tournament, tournament_id)

    if tournament is None:
        return RedirectResponse(
            "/admin/tournaments",
            status_code=303,
        )

    stages = (
        await db.scalars(
            select(TournamentStage)
            .where(TournamentStage.tournament_id == tournament_id)
            .order_by(
                TournamentStage.sort_order,
                TournamentStage.id,
            )
        )
    ).all()

    stage_ids = [stage.id for stage in stages]

    groups = []
    entries = []
    rounds = []
    fixtures = []
    standings = []

    if stage_ids:
        groups = (
            await db.scalars(
                select(TournamentStageGroup)
                .where(TournamentStageGroup.stage_id.in_(stage_ids))
                .order_by(
                    TournamentStageGroup.sort_order,
                    TournamentStageGroup.id,
                )
            )
        ).all()

        entries = (
            await db.scalars(
                select(TournamentStageEntry)
                .where(TournamentStageEntry.stage_id.in_(stage_ids))
                .order_by(
                    TournamentStageEntry.seed.asc().nullslast(),
                    TournamentStageEntry.id,
                )
            )
        ).all()

        rounds = (
            await db.scalars(
                select(TournamentStageRound)
                .where(TournamentStageRound.stage_id.in_(stage_ids))
                .order_by(
                    TournamentStageRound.number,
                    TournamentStageRound.id,
                )
            )
        ).all()

        fixtures = (
            await db.scalars(
                select(TournamentStageFixture)
                .where(TournamentStageFixture.stage_id.in_(stage_ids))
                .order_by(TournamentStageFixture.position)
            )
        ).all()

        standings = (
            await db.scalars(
                select(TournamentStageStanding)
                .where(TournamentStageStanding.stage_id.in_(stage_ids))
                .order_by(
                    TournamentStageStanding.position,
                    TournamentStageStanding.team_id,
                )
            )
        ).all()

    tournament_team_ids = (
        await db.scalars(
            select(TournamentTeam.team_id).where(
                TournamentTeam.tournament_id == tournament_id
            )
        )
    ).all()

    teams = (
        await db.scalars(
            select(Team)
            .where(Team.id.in_(tournament_team_ids))
            .order_by(Team.name)
        )
    ).all() if tournament_team_ids else []

    team_names = {
        team.id: team.name
        for team in teams
    }

    match_ids = [
        fixture.match_id
        for fixture in fixtures
        if fixture.match_id is not None
    ]

    matches = (
        {
            match.id: match
            for match in (
                await db.scalars(
                    select(Match).where(Match.id.in_(match_ids))
                )
            ).all()
        }
        if match_ids
        else {}
    )

    groups_by_stage = defaultdict(list)
    entries_by_stage = defaultdict(list)
    rounds_by_stage = defaultdict(list)
    fixtures_by_round = defaultdict(list)
    standings_by_stage = defaultdict(list)

    for group in groups:
        groups_by_stage[group.stage_id].append(group)

    for entry in entries:
        entries_by_stage[entry.stage_id].append(entry)

    for round_obj in rounds:
        rounds_by_stage[round_obj.stage_id].append(round_obj)

    for fixture in fixtures:
        fixtures_by_round[fixture.round_id].append(fixture)

    for standing in standings:
        standings_by_stage[standing.stage_id].append(standing)

    stage_views = []

    for stage in stages:
        group_names = {
            group.id: group.name
            for group in groups_by_stage[stage.id]
        }

        rounds_view = []

        for round_obj in rounds_by_stage[stage.id]:
            rounds_view.append({
                "round": round_obj,
                "group_name": group_names.get(
                    round_obj.group_id,
                    "",
                ),
                "fixtures": [
                    {
                        "fixture": fixture,
                        "match": matches.get(fixture.match_id),
                        "home": team_names.get(
                            fixture.home_team_id,
                            "Ожидается победитель",
                        ),
                        "away": team_names.get(
                            fixture.away_team_id,
                            "Ожидается победитель",
                        ),
                        "winner": team_names.get(
                            fixture.winner_team_id,
                            "",
                        ),
                    }
                    for fixture in fixtures_by_round[round_obj.id]
                ],
            })

        stage_views.append({
            "stage": stage,
            "groups": groups_by_stage[stage.id],
            "entries": entries_by_stage[stage.id],
            "entry_team_ids": [
                entry.team_id
                for entry in entries_by_stage[stage.id]
            ],
            "group_names": group_names,
            "rounds": rounds_view,
            "standings": standings_by_stage[stage.id],
            "generated": bool(rounds_by_stage[stage.id]),
        })

    preview_data = []
    preview_error = ""

    if preview is not None:
        try:
            await _stage(db, tournament_id, preview)
            plans = await preview_stage(db, preview)

            preview_data = [
                {
                    "number": plan.number,
                    "name": plan.name,
                    "group_name": next(
                        (
                            group.name
                            for group in groups
                            if str(group.id) == plan.group_key
                        ),
                        "",
                    ),
                    "fixtures": [
                        {
                            "home": team_names.get(
                                fixture.home_team_id,
                                "Ожидается победитель",
                            ),
                            "away": team_names.get(
                                fixture.away_team_id,
                                "Ожидается победитель",
                            ),
                            "bye": (
                                team_names.get(
                                    fixture.bye_winner_id,
                                    "",
                                )
                                if fixture.bye_winner_id
                                else ""
                            ),
                        }
                        for fixture in plan.fixtures
                    ],
                }
                for plan in plans
            ]

        except (StageError, ValueError) as exc:
            preview_error = str(exc)

    return await render_page(
        request,
        db,
        "admin_tournament_builder.html",
        {
            "user": user,
            "tournament": tournament,
            "stage_views": stage_views,
            "teams": teams,
            "team_names": team_names,
            "preview_id": preview,
            "preview_data": preview_data,
            "preview_error": preview_error,
            "csrf_token": _csrf_token(request),
            "success_message": ok[:220],
            "error_message": error[:220],
        },
    )


@router.post("/admin/tournaments/{tournament_id}/builder/stages")
async def builder_create_stage(
    tournament_id: int,
    request: Request,
    name: str = Form(...),
    kind: str = Form(...),
    circles: int = Form(1),
    sort_order: int = Form(0),
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        await create_stage(
            db,
            tournament_id,
            name,
            kind,
            circles,
            sort_order,
        )

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Этап создан",
    )


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/{stage_id}/edit"
)
async def builder_edit_stage(
    tournament_id: int,
    stage_id: int,
    request: Request,
    name: str = Form(...),
    circles: int = Form(1),
    sort_order: int = Form(0),
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        stage = await _stage(db, tournament_id, stage_id)
        await _editable(db, stage)

        cleaned = name.strip()

        if not cleaned or len(cleaned) > 120 or circles < 1:
            raise StageError(
                "Проверьте название этапа и количество кругов"
            )

        if stage.kind == "knockout" and circles != 1:
            raise StageError(
                "У сетки плей-офф один круг"
            )

        stage.name = cleaned
        stage.circles = circles
        stage.sort_order = sort_order

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Настройки этапа сохранены",
    )


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/{stage_id}/groups"
)
async def builder_add_group(
    tournament_id: int,
    stage_id: int,
    request: Request,
    name: str = Form(...),
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        stage = await _stage(db, tournament_id, stage_id)
        await _editable(db, stage)
        await add_group(db, stage_id, name)

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Группа добавлена",
    )


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/"
    "{stage_id}/groups/{group_id}/delete"
)
async def builder_delete_group(
    tournament_id: int,
    stage_id: int,
    group_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        stage = await _stage(db, tournament_id, stage_id)
        await _editable(db, stage)

        group = await db.get(
            TournamentStageGroup,
            group_id,
        )

        if group is None or group.stage_id != stage_id:
            raise StageError("Группа не найдена")

        used = await db.scalar(
            select(TournamentStageEntry.id)
            .where(TournamentStageEntry.group_id == group_id)
            .limit(1)
        )

        if used is not None:
            raise StageError(
                "Сначала удалите команды из группы"
            )

        await db.delete(group)

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Группа удалена",
    )


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/{stage_id}/entries"
)
async def builder_add_entry(
    tournament_id: int,
    stage_id: int,
    request: Request,
    team_id: int = Form(...),
    group_id: int | None = Form(None),
    seed: int | None = Form(None),
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        await _stage(db, tournament_id, stage_id)

        await add_entry(
            db,
            stage_id,
            team_id,
            group_id,
            seed,
        )

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Команда добавлена",
    )


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/"
    "{stage_id}/entries/{entry_id}/delete"
)
async def builder_delete_entry(
    tournament_id: int,
    stage_id: int,
    entry_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        stage = await _stage(db, tournament_id, stage_id)
        await _editable(db, stage)

        entry = await db.get(
            TournamentStageEntry,
            entry_id,
        )

        if entry is None or entry.stage_id != stage_id:
            raise StageError("Участник не найден")

        await db.delete(entry)

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Команда удалена из этапа",
    )


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/{stage_id}/generate"
)
async def builder_generate(
    tournament_id: int,
    stage_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        await _stage(db, tournament_id, stage_id)

        result = await generate_stage(
            db,
            stage_id,
        )

        operation.result = result

    operation.result = None

    response = await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Календарь создан",
    )

    if (
        operation.result is not None
        and "ok=" in response.headers.get("location", "")
    ):
        summary = operation.result

        return _back(
            tournament_id,
            ok=(
                f"Создано: {summary.rounds} туров, "
                f"{summary.matches} матчей, "
                f"{summary.byes} BYE"
            ),
        )

    return response


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/{stage_id}/sync"
)
async def builder_sync(
    tournament_id: int,
    stage_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        stage = await _stage(
            db,
            tournament_id,
            stage_id,
        )

        if stage.kind == "knockout":
            await advance_knockout(db, stage_id)
        else:
            await recalculate_stage_standings(
                db,
                stage_id,
            )

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Результаты и таблица обновлены",
    )


@router.post("/admin/tournaments/{tournament_id}/builder/qualify")
async def builder_qualify(
    tournament_id: int,
    request: Request,
    source_stage_id: int = Form(...),
    target_stage_id: int = Form(...),
    teams_per_group: int = Form(...),
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        result = await qualify_to_stage(
            db,
            tournament_id,
            source_stage_id,
            target_stage_id,
            teams_per_group,
        )

        operation.count = len(result)

    operation.count = 0

    response = await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Команды перенесены",
    )

    if (
        operation.count
        and "ok=" in response.headers.get("location", "")
    ):
        return _back(
            tournament_id,
            ok=(
                f"В следующий этап перенесено "
                f"{operation.count} команд"
            ),
        )

    return response


@router.post(
    "/admin/tournaments/{tournament_id}/builder/stages/{stage_id}/delete"
)
async def builder_delete_stage(
    tournament_id: int,
    stage_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    async def operation():
        stage = await _stage(
            db,
            tournament_id,
            stage_id,
        )

        await _editable(db, stage)
        await db.delete(stage)

    return await _apply(
        request,
        db,
        tournament_id,
        csrf_token,
        operation,
        "Пустой этап удалён",
    )
