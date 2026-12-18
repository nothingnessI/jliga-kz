# JLIGA_COACH_SEARCH_DRAFT_V2
# JLIGA_EXISTING_PLAYER_EDIT_V1
# JLIGA_COACH_FIX_20261210_V5

import re
import uuid
from pathlib import Path
from datetime import datetime, timezone
from typing import Annotated, Literal

from app.models.enums import TournamentStatus,UserRole
from app.models.tournament_team import TournamentTeam

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
    UploadFile,
    File,
)
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.security import (
    ALGORITHM,
    create_access_token,
    get_password_hash,
    verify_password,
)
from app.db.session import get_db

from app.models.enums import UserRole
from app.models.player import Player
from app.models.registration import (
    Registration,
    RegistrationPlayer,
    RegistrationStatus,
)
from app.models.team import Team
from app.models.tournament import Tournament
from app.models.user import User

from app.schemas.registration import RegistrationInput


# ============================================================
# ROUTER
# ============================================================

router = APIRouter()

bearer_scheme = HTTPBearer(auto_error=False)


# ============================================================
# CONSTANTS
# ============================================================

EDITABLE_STATUSES = {
    RegistrationStatus.DRAFT.value,
    RegistrationStatus.REVISION.value,
}

MIN_PLAYERS = 1
MAX_PLAYERS = 25


# ============================================================
# SCHEMAS: AUTH
# ============================================================

class CoachCredentials(BaseModel):
    phone: str = Field(
        min_length=10,
        max_length=25,
    )

    password: str = Field(
        min_length=1,
        max_length=72,
    )


class CoachRegister(CoachCredentials):
    password: str = Field(min_length=8, max_length=72)

    first_name: str = Field(
        min_length=1,
        max_length=100,
    )

    last_name: str = Field(
        min_length=1,
        max_length=100,
    )

    agree_terms: Literal[True]
    confirm_parent_consents: Literal[True]


# ============================================================
# HELPERS: PHONE
# ============================================================

def normalize_phone(phone: str) -> str:
    """
    Нормализует телефон к формату +7XXXXXXXXXX.

    Поддерживает:
        87001234567
        77001234567
        +7 700 123 45 67
    """

    digits = re.sub(r"\D", "", phone)

    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]

    if len(digits) != 11 or not digits.startswith("7"):
        raise HTTPException(
            status_code=422,
            detail="Введите номер в формате +7XXXXXXXXXX",
        )

    return f"+{digits}"


def validate_password(password: str) -> None:
    """
    Ограничение bcrypt: 72 байта.
    """

    if len(password.encode("utf-8")) > 72:
        raise HTTPException(
            status_code=422,
            detail="Пароль слишком длинный",
        )


# ============================================================
# HELPERS: STRING
# ============================================================

LATIN_NAME_PATTERN = re.compile(r"^[A-Za-z]+(?:[ '-][A-Za-z]+)*$")


def require_latin_name(value: str, label: str) -> str:
    value = " ".join((value or "").split())
    if not re.fullmatch(r"[A-Z][a-z]*(?:[ '-][A-Z][a-z]*)*", value):
        raise HTTPException(422, (
            f"{label}: первая буква каждого слова заглавная, "
            "остальные строчные; используйте латиницу A–Z."
        ))
    return value



async def jliga_check_duplicates(db: AsyncSession, players) -> None:
    """Запрещаем повтор внутри заявки и создание игрока, уже имеющегося в базе."""
    def identity(first_name, last_name, birth_date):
        return (
            " ".join((first_name or "").casefold().split()),
            " ".join((last_name or "").casefold().split()),
            birth_date,
        )

    seen = set()
    selected_ids = set()
    birthdays = set()

    for number, item in enumerate(players, 1):
        key = identity(item.first_name, item.last_name, item.birth_date)
        if key in seen:
            raise HTTPException(409, f"Игрок №{number} повторяется в заявке (ФИО и дата рождения)")
        seen.add(key)
        if item.existing_player_id is None:
            birthdays.add(item.birth_date)
        elif item.existing_player_id in selected_ids:
            raise HTTPException(409, "Игрок из базы выбран дважды")
        else:
            selected_ids.add(item.existing_player_id)

    if birthdays:
        candidates = (await db.scalars(
            select(Player).where(Player.date_of_birth.in_(birthdays))
        )).all()
        known = {identity(p.first_name, p.last_name, p.date_of_birth): p.id
                 for p in candidates}
        for item in players:
            if item.existing_player_id is None:
                found_id = known.get(identity(item.first_name, item.last_name, item.birth_date))
                if found_id is not None:
                    raise HTTPException(409, (
                        f"{item.last_name} {item.first_name} уже есть в базе (ID {found_id}). "
                        "Выберите игрока через поиск, не создавайте новую карточку."
                    ))

    if selected_ids:
        existing = (await db.scalars(
            select(Player).where(Player.id.in_(selected_ids))
        )).all()
        by_id = {p.id: p for p in existing}
        if set(by_id) != selected_ids:
            raise HTTPException(422, "Один из выбранных игроков отсутствует в базе")
        for item in players:
            if item.existing_player_id is None:
                continue
            p = by_id[item.existing_player_id]
            if identity(item.first_name, item.last_name, item.birth_date) != \
                    identity(p.first_name, p.last_name, p.date_of_birth):
                raise HTTPException(409, (
                    f"Данные игрока ID {p.id} не совпадают с базой. "
                    "Выберите существующего игрока заново."
                ))


def validate_registration_input(data: RegistrationInput) -> None:
    """Проверка всех полей заявки перед сохранением в базу."""
    if not data.team_id or not data.tournament_id:
        raise HTTPException(status_code=422, detail="Выберите команду и турнир")

    require_latin_name(data.coach.first_name, "Имя тренера")
    require_latin_name(data.coach.last_name, "Фамилия тренера")

    year = data.coach.birth_year
    if year is None or not 1900 <= year <= datetime.now(timezone.utc).year:
        raise HTTPException(status_code=422, detail="Некорректный год рождения тренера")
    if not clean_text(data.coach.photo_url):
        raise HTTPException(status_code=422, detail="Фотография тренера обязательна")

    if not MIN_PLAYERS <= len(data.players) <= MAX_PLAYERS:
        raise HTTPException(status_code=422, detail="В заявке должно быть от 1 до 25 игроков")

    today = datetime.now(timezone.utc).date()
    for index, player in enumerate(data.players, start=1):
        prefix = f"Игрок №{index}"
        require_latin_name(player.first_name, f"{prefix}, имя")
        require_latin_name(player.last_name, f"{prefix}, фамилия")
        if player.birth_date is None or player.birth_date > today:
            raise HTTPException(status_code=422, detail=f"{prefix}: некорректная дата рождения")
        if player.position is None:
            raise HTTPException(status_code=422, detail=f"{prefix}: выберите позицию")
        if player.jersey_number is None or not 1 <= player.jersey_number <= 99:
            raise HTTPException(status_code=422, detail=f"{prefix}: номер должен быть от 1 до 99")
        if not clean_text(player.photo_url):
            raise HTTPException(status_code=422, detail=f"{prefix}: фотография обязательна")


def clean_text(value: str | None) -> str:
    if value is None:
        return ""

    return value.strip()


def enum_value(value):
    """
    Возвращает строковое значение Enum,
    если поле является Enum.
    """

    if value is None:
        return None

    return getattr(value, "value", value)


# ============================================================
# DEPENDENCY: CURRENT COACH
# ============================================================

async def get_current_coach(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    db: AsyncSession = Depends(get_db),
) -> User:

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Необходимо авторизоваться",
            headers={
                "WWW-Authenticate": "Bearer",
            },
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.SECRET_KEY,
            algorithms=[ALGORITHM],
        )

        subject = payload.get("sub")

        if (
            not isinstance(subject, str)
            or not subject.startswith("coach:")
        ):
            raise ValueError("Invalid token type")

        coach_id = int(
            subject.split(":", 1)[1]
        )

        if coach_id <= 0:
            raise ValueError("Invalid coach ID")

    except (JWTError, ValueError, TypeError):
        raise HTTPException(
            status_code=401,
            detail="Недействительный или просроченный токен",
            headers={
                "WWW-Authenticate": "Bearer",
            },
        )

    coach = await db.get(User, coach_id)

    if coach is None:
        raise HTTPException(
            status_code=401,
            detail="Пользователь не найден",
        )

    if not coach.is_active:
        raise HTTPException(
            status_code=403,
            detail="Аккаунт заблокирован",
        )

    if coach.role != UserRole.COACH:
        raise HTTPException(
            status_code=403,
            detail="Доступ разрешён только тренерам",
        )

    return coach


# ============================================================
# AUTH: REGISTER
# ============================================================

@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
)
async def register_coach(
    data: CoachRegister,
    db: AsyncSession = Depends(get_db),
):

    phone = normalize_phone(data.phone)

    validate_password(data.password)

    first_name = require_latin_name(data.first_name, "Имя тренера")
    last_name = require_latin_name(data.last_name, "Фамилия тренера")

    if not first_name or not last_name:
        raise HTTPException(
            status_code=422,
            detail="Имя и фамилия обязательны",
        )

    existing_user = await db.scalar(
        select(User).where(
            User.phone_normalized == phone
        )
    )

    if existing_user is not None:
        raise HTTPException(
            status_code=409,
            detail="Этот номер телефона уже зарегистрирован",
        )

    coach = User(
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        phone_normalized=phone,
        email=None,
        hashed_password=get_password_hash(
            data.password
        ),
        role=UserRole.COACH,
        is_active=True,
        is_verified=False,
    )

    db.add(coach)

    try:
        await db.commit()

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Не удалось зарегистрировать номер",
        )

    await db.refresh(coach)

    return {
        "message": "Аккаунт тренера создан",
        "coach_id": coach.id,
        "phone": coach.phone_normalized,
    }


# ============================================================
# AUTH: LOGIN
# ============================================================

@router.post("/login")
async def login_coach(
    data: CoachCredentials,
    db: AsyncSession = Depends(get_db),
):

    phone = normalize_phone(data.phone)

    coach = await db.scalar(
        select(User).where(
            User.phone_normalized == phone,
            User.role == UserRole.COACH,
        )
    )

    if (
        coach is None
        or not coach.is_active
        or not verify_password(
            data.password,
            coach.hashed_password,
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Неверный номер телефона или пароль",
        )

    access_token = create_access_token(
        subject=f"coach:{coach.id}"
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "coach": {
            "id": coach.id,
            "first_name": coach.first_name,
            "last_name": coach.last_name,
            "phone": coach.phone_normalized,
        },
    }


# ============================================================
# PROFILE: ME
# ============================================================

@router.get("/me")
async def get_my_profile(
    coach: User = Depends(get_current_coach),
):

    return {
        "id": coach.id,
        "first_name": coach.first_name,
        "last_name": coach.last_name,
        "phone": coach.phone_normalized,
        "role": enum_value(coach.role),
    }


# ============================================================
# REFERENCE DATA: TEAMS
# ============================================================

@router.get("/teams")
async def get_available_teams(
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):

    teams = (
        await db.scalars(
            select(Team).order_by(
                Team.name.asc()
            )
        )
    ).all()

    return [
        {
            "id": team.id,
            "name": team.name,
        }
        for team in teams
    ]


# ============================================================
# REFERENCE DATA: TOURNAMENTS
# ============================================================


@router.get("/tournaments")
async def get_available_tournaments(
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):
    tournaments = (
        await db.scalars(
            select(Tournament).order_by(
                Tournament.id.desc()
            )
        )
    ).all()

    return [
        {
            "id": tournament.id,
            "name": tournament.name,
            "status": enum_value(tournament.status),
        }
        for tournament in tournaments
    ]



@router.get("/tournaments/{tournament_id}/teams")
async def get_tournament_teams_for_coach(
    tournament_id: int,
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):
    tournament = await db.get(
        Tournament,
        tournament_id,
    )

    if tournament is None:
        raise HTTPException(
            status_code=404,
            detail="Турнир не найден",
        )

    if tournament.status not in {
        TournamentStatus.ACTIVE,
        TournamentStatus.ACCEPTING_APPLICATIONS,
    }:
        raise HTTPException(
            status_code=409,
            detail="Приём заявок для этого турнира недоступен",
        )

    stmt = (
        select(Team)
        .join(
            TournamentTeam,
            TournamentTeam.team_id == Team.id,
        )
        .where(
            TournamentTeam.tournament_id == tournament_id
        )
        .order_by(Team.name.asc())
    )

    teams = (await db.scalars(stmt)).all()

    return [
        {
            "id": team.id,
            "name": team.name,
        }
        for team in teams
    ]



# ============================================================
# REFERENCE DATA: SEARCH PLAYERS
# ============================================================


# JLIGA_2027_MATCH_SIMILAR_V1
from datetime import date
from difflib import SequenceMatcher as _JligaMatcher
from sqlalchemy import and_ as _jliga_and


def _jliga_similarity_name(value):
    return ' '.join((value or '').casefold().split())


def _jliga_is_similar(first_name, last_name, birth_date, person):
    first = _jliga_similarity_name(first_name)
    last = _jliga_similarity_name(last_name)
    p_first = _jliga_similarity_name(person.first_name)
    p_last = _jliga_similarity_name(person.last_name)
    f_score = _JligaMatcher(None, first, p_first).ratio()
    l_score = _JligaMatcher(None, last, p_last).ratio()
    same_date = birth_date == person.date_of_birth
    same_names = first == p_first and last == p_last

    # Одной даты рождения недостаточно:
    # у разных людей она часто совпадает.
    strong = same_names or (
        same_date and f_score >= .75 and l_score >= .75
    )
    probable = strong or (
        same_date and max(f_score, l_score) >= .8
    )

    return strong, probable, round((f_score + l_score) / 2, 3)


@router.get('/players/similar')
async def jliga_similar_players(
    first_name: str = Query(..., min_length=1, max_length=100),
    last_name: str = Query(..., min_length=1, max_length=100),
    birth_date: date = Query(...),
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):
    if not first_name.strip() or not last_name.strip():
        return []

    candidates = (await db.scalars(
        select(Player).where(or_(
            Player.date_of_birth == birth_date,
            _jliga_and(
                Player.first_name.ilike(first_name.strip()),
                Player.last_name.ilike(last_name.strip()),
            ),
        )).limit(200)
    )).all()

    matches = []

    for p in candidates:
        strong, probable, score = _jliga_is_similar(
            first_name, last_name, birth_date, p
        )
        if probable:
            matches.append({
                'id': p.id,
                'first_name': p.first_name,
                'last_name': p.last_name,
                'birth_date': p.date_of_birth.isoformat()
                if p.date_of_birth else '',
                'position': enum_value(p.position),
                'photo_url': p.photo_url,
                'strong': strong,
                'score': score,
            })

    return sorted(
        matches,
        key=lambda x: (x['strong'], x['score']),
        reverse=True
    )[:6]


async def jliga_prevent_similar_new_players(db, players):
    for item in players:
        if item.existing_player_id is not None:
            continue

        candidates = (await db.scalars(
            select(Player).where(or_(
                Player.date_of_birth == item.birth_date,
                _jliga_and(
                    Player.first_name.ilike(item.first_name.strip()),
                    Player.last_name.ilike(item.last_name.strip()),
                ),
            )).limit(200)
        )).all()

        for candidate in candidates:
            strong, _, score = _jliga_is_similar(
                item.first_name,
                item.last_name,
                item.birth_date,
                candidate
            )
            if strong:
                raise HTTPException(
                    409,
                    (
                        f'Возможный дубль: {candidate.last_name} '
                        f'{candidate.first_name} '
                        f'({candidate.date_of_birth}), '
                        f'ID {candidate.id}. '
                        'Выберите существующую карточку через поиск.'
                    )
                )

@router.get("/players/search")
@router.get("/players/search")
async def search_existing_players(
    q: str = Query(min_length=2, max_length=100),
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):
    from difflib import SequenceMatcher

    query = " ".join(clean_text(q).casefold().split())

    if len(query) < 2:
        raise HTTPException(422, "Введите минимум два символа")

    def normalize(value):
        return " ".join((value or "").casefold().split())

    def similarity(player):
        first = normalize(player.first_name)
        last = normalize(player.last_name)

        variants = (
            first,
            last,
            first + " " + last,
            last + " " + first,
        )

        tokens = query.split()
        candidate_tokens = (first, last)

        if query in variants or any(
            query in part for part in variants
        ):
            return 1.0

        scores = [
            SequenceMatcher(None, query, value).ratio()
            for value in variants
        ]

        if len(tokens) > 1:
            scores.append(
                sum(
                    max(
                        SequenceMatcher(
                            None, token, name
                        ).ratio()
                        for name in candidate_tokens
                    )
                    for token in tokens
                ) / len(tokens)
            )

        return max(scores)

    # Сначала ищем обычные вхождения,
    # затем кандидатов с опечатками.
    escaped = (
        query.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    pattern = f"%{escaped}%"

    direct = (await db.scalars(
        select(Player).where(or_(
            Player.first_name.ilike(
                pattern, escape="\\"
            ),
            Player.last_name.ilike(
                pattern, escape="\\"
            ),
            (
                Player.first_name + " " + Player.last_name
            ).ilike(pattern, escape="\\"),
            (
                Player.last_name + " " + Player.first_name
            ).ilike(pattern, escape="\\"),
        )).limit(100)
    )).all()

    # Ограничиваем число кандидатов,
    # чтобы не загружать всю базу в память.
    candidates = list(direct)

    if len(direct) < 20 and len(query) >= 3:
        more = (await db.scalars(
            select(Player)
            .order_by(Player.id)
            .limit(5000)
        )).all()

        known_ids = {
            p.id for p in candidates
        }

        candidates.extend(
            p for p in more
            if p.id not in known_ids
        )

    scored = []

    min_score = (
        .82 if len(query) <= 3
        else (.63 if len(query) <= 5 else .56)
    )

    for player in candidates:
        score = similarity(player)

        if score >= min_score:
            scored.append((score, player))

    scored.sort(
        key=lambda t: (
            -t[0],
            normalize(t[1].last_name),
            normalize(t[1].first_name),
        )
    )

    return [
        {
            "id": player.id,
            "first_name": player.first_name,
            "last_name": player.last_name,
            "birth_date": player.date_of_birth,
            "position": enum_value(player.position),
            "photo_url": player.photo_url,
        }
        for _, player in scored[:20]
    ]


# ============================================================
# VALIDATION: APPLICATION REFERENCES
# ============================================================


async def jliga_validate_linked_identity(db: AsyncSession, players) -> None:
    """У связанного игрока можно менять поля заявки, но не его личность."""
    ids = {p.existing_player_id for p in players if p.existing_player_id is not None}
    if not ids:
        return
    found = (await db.scalars(select(Player).where(Player.id.in_(ids)))).all()
    by_id = {p.id: p for p in found}
    if set(by_id) != ids:
        raise HTTPException(422, "Выбранный игрок больше не существует в базе")

    def normalized(value):
        return " ".join((value or "").casefold().split())

    for item in players:
        if item.existing_player_id is None:
            continue
        actual = by_id[item.existing_player_id]
        if (normalized(item.first_name) != normalized(actual.first_name)
                or normalized(item.last_name) != normalized(actual.last_name)
                or item.birth_date != actual.date_of_birth):
            raise HTTPException(409, (
                f"Нельзя изменить имя, фамилию или дату рождения "
                f"игрока ID {actual.id}. При необходимости выберите другого игрока."
            ))


async def validate_application_references(
    db: AsyncSession,
    data: RegistrationInput,
) -> None:
    await jliga_validate_linked_identity(db, data.players)

    # Проверяем существование команды.

    team = await db.get(
        Team,
        data.team_id,
    )

    if team is None:
        raise HTTPException(
            status_code=422,
            detail="Выбранная команда не существует",
        )

    # Проверяем существование турнира.

    tournament = await db.get(
        Tournament,
        data.tournament_id,
    )

    if tournament is None:
        raise HTTPException(
            status_code=422,
            detail="Выбранный турнир не существует",
        )

    # Заявки разрешены только для турниров,
    # которые активны или принимают заявки.

    if tournament.status not in {
        TournamentStatus.ACTIVE,
        TournamentStatus.ACCEPTING_APPLICATIONS,
    }:
        raise HTTPException(
            status_code=422,
            detail=(
                "Выбранный турнир не принимает заявки. "
                "Выберите действующий турнир."
            ),
        )

    # ВАЖНО:
    # Здесь НЕ проверяем TournamentTeam.
    #
    # В J-LIGA команда добавляется в турнир
    # администратором при одобрении заявки.
    #
    # Поэтому отсутствие связи TournamentTeam
    # не должно мешать тренеру подать заявку.

    # Собираем ID существующих игроков.

    existing_player_ids = [
        player.existing_player_id
        for player in data.players
        if player.existing_player_id is not None
    ]

    # Запрещаем повторное добавление
    # одного существующего игрока.

    if len(existing_player_ids) != len(
        set(existing_player_ids)
    ):
        raise HTTPException(
            status_code=422,
            detail="Один игрок выбран несколько раз",
        )

    # Собираем игровые номера.

    jersey_numbers = [
        player.jersey_number
        for player in data.players
    ]

    # Запрещаем повторяющиеся номера
    # внутри одной заявки.

    if len(jersey_numbers) != len(
        set(jersey_numbers)
    ):
        raise HTTPException(
            status_code=422,
            detail="Игровые номера не должны повторяться",
        )

    # Проверяем существование игроков,
    # которые были выбраны из общей базы.

    if existing_player_ids:
        found_ids = set(
            (
                await db.scalars(
                    select(Player.id).where(
                        Player.id.in_(
                            existing_player_ids
                        )
                    )
                )
            ).all()
        )

        if found_ids != set(existing_player_ids):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Один или несколько выбранных "
                    "игроков отсутствуют в базе"
                ),
            )



# ============================================================
# VALIDATION: APPLICATION CONTENT
# ============================================================

def validate_application_content(
    application: Registration,
    players: list[RegistrationPlayer],
) -> None:

    if not MIN_PLAYERS <= len(players) <= MAX_PLAYERS:
        raise HTTPException(
            status_code=422,
            detail=(
                "В заявке должно быть "
                f"от {MIN_PLAYERS} до {MAX_PLAYERS} игроков"
            ),
        )

    # Латиница обязательна и при отправке уже созданного черновика.
    require_latin_name(application.coach_first_name or "", "Имя тренера")
    require_latin_name(application.coach_last_name or "", "Фамилия тренера")
    for index, player in enumerate(players, start=1):
        require_latin_name(player.first_name or "", f"Игрок №{index}, имя")
        require_latin_name(player.last_name or "", f"Игрок №{index}, фамилия")

    # Тренер

    if not all([
        clean_text(application.coach_first_name),
        clean_text(application.coach_last_name),
        application.coach_birth_year is not None,
        clean_text(application.coach_photo_url),
    ]):
        raise HTTPException(
            status_code=422,
            detail="Заполните все данные тренера",
        )

    # Игроки

    numbers = set()
    existing_ids = set()

    for player in players:

        if not all([
            clean_text(player.first_name),
            clean_text(player.last_name),
            player.birth_date is not None,
            player.position is not None,
            player.jersey_number is not None,
            clean_text(player.photo_url),
        ]):
            raise HTTPException(
                status_code=422,
                detail=(
                    "У всех игроков должны быть "
                    "заполнены обязательные поля"
                ),
            )

        if not 1 <= player.jersey_number <= 99:
            raise HTTPException(
                status_code=422,
                detail="Игровой номер должен быть от 1 до 99",
            )

        if player.jersey_number in numbers:
            raise HTTPException(
                status_code=422,
                detail="Игровые номера повторяются",
            )

        numbers.add(player.jersey_number)

        if player.existing_player_id is not None:

            if player.existing_player_id in existing_ids:
                raise HTTPException(
                    status_code=422,
                    detail="Один игрок добавлен несколько раз",
                )

            existing_ids.add(
                player.existing_player_id
            )


# ============================================================
# HELPERS: GET OWNED APPLICATION
# ============================================================

async def get_owned_application(
    db: AsyncSession,
    application_id: int,
    coach_id: int,
    *,
    lock: bool = False,
) -> Registration:

    stmt = select(Registration).where(
        Registration.id == application_id,
        Registration.author_id == coach_id,
    )

    if lock:
        stmt = stmt.with_for_update()
    else:
        stmt = stmt.options(
            selectinload(Registration.players)
        )

    application = await db.scalar(stmt)

    if application is None:
        raise HTTPException(
            status_code=404,
            detail="Заявка не найдена",
        )

    return application


# ============================================================
# HELPERS: FILL APPLICATION
# ============================================================

def fill_application_fields(
    application: Registration,
    data: RegistrationInput,
) -> None:

    application.team_id = data.team_id
    application.tournament_id = data.tournament_id

    application.coach_first_name = require_latin_name(data.coach.first_name, "Имя тренера")

    application.coach_last_name = require_latin_name(data.coach.last_name, "Фамилия тренера")

    application.coach_birth_year = (
        data.coach.birth_year
    )

    application.coach_photo_url = clean_text(
        data.coach.photo_url
    )


# ============================================================
# HELPERS: BUILD PLAYERS
# ============================================================

def build_application_players(
    data: RegistrationInput,
) -> list[RegistrationPlayer]:

    result = []

    for player in data.players:

        registration_player = RegistrationPlayer(
            existing_player_id=player.existing_player_id,
            first_name=require_latin_name(player.first_name, "Имя игрока"),
            last_name=require_latin_name(player.last_name, "Фамилия игрока"),
            birth_date=player.birth_date,
            position=player.position,
            jersey_number=player.jersey_number,
            photo_url=clean_text(player.photo_url),
        )

        result.append(registration_player)

    return result


# ============================================================
# HELPERS: APPLICATION SUMMARY
# ============================================================

def application_summary(
    application: Registration,
    players_count: int,
) -> dict:

    return {
        "id": application.id,
        "team_id": application.team_id,
        "tournament_id": application.tournament_id,
        "status": application.status,
        "players_count": players_count,
        "created_at": application.created_at,
        "updated_at": application.updated_at,
        "submitted_at": application.submitted_at,
        "admin_comment": application.admin_comment,
        "reviewed_at": application.reviewed_at,
    }


# ============================================================
# HELPERS: APPLICATION DETAIL
# ============================================================

def application_detail(
    application: Registration,
) -> dict:

    return {
        **application_summary(
            application,
            len(application.players),
        ),
        "coach": {
            "first_name": application.coach_first_name,
            "last_name": application.coach_last_name,
            "birth_year": application.coach_birth_year,
            "photo_url": application.coach_photo_url,
        },
        "players": [
            {
                "id": player.id,
                "existing_player_id": (
                    player.existing_player_id
                ),
                "first_name": player.first_name,
                "last_name": player.last_name,
                "birth_date": player.birth_date,
                "position": enum_value(
                    player.position
                ),
                "jersey_number": player.jersey_number,
                "photo_url": player.photo_url,
            }
            for player in application.players
        ],
    }


# ============================================================
# APPLICATIONS: CREATE
# ============================================================

@router.post(
    "/applications",
    status_code=status.HTTP_201_CREATED,
)
async def create_application(
    data: RegistrationInput,
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):

    validate_registration_input(data)

    await validate_application_references(
        db,
        data,
    )

    await jliga_check_duplicates(db, data.players)
    await jliga_prevent_similar_new_players(db, data.players)

    application = Registration(
        author_id=coach.id,
        team_id=data.team_id,
        tournament_id=data.tournament_id,
        status=RegistrationStatus.DRAFT.value,
    )

    fill_application_fields(
        application,
        data,
    )

    application.players = build_application_players(
        data
    )

    db.add(application)

    try:
        await db.commit()

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Не удалось сохранить заявку",
        )

    await db.refresh(application)

    return {
        "id": application.id,
        "status": application.status,
        "message": "Черновик заявки создан",
    }


# ============================================================
# APPLICATIONS: LIST
# ============================================================

@router.get("/applications")
async def get_my_applications(
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):

    stmt = (
        select(Registration)
        .options(
            selectinload(Registration.players)
        )
        .where(
            Registration.author_id == coach.id
        )
        .order_by(
            Registration.id.desc()
        )
    )

    applications = (
        await db.scalars(stmt)
    ).all()

    return [
        application_summary(
            application,
            len(application.players),
        )
        for application in applications
    ]


# ============================================================
# APPLICATIONS: DETAIL
# ============================================================

@router.get("/applications/{application_id}")
async def get_application(
    application_id: int,
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):

    application = await get_owned_application(
        db,
        application_id,
        coach.id,
    )

    return application_detail(application)


# ============================================================
# APPLICATIONS: UPDATE
# ============================================================

@router.put("/applications/{application_id}")
async def update_application(
    application_id: int,
    data: RegistrationInput,
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):

    # Блокируем заявку, чтобы администратор
    # и тренер не изменяли её одновременно.

    application = await get_owned_application(
        db,
        application_id,
        coach.id,
        lock=True,
    )

    # Разрешаем редактировать:
    # 1. Черновик
    # 2. Заявку на доработке

    if application.status not in EDITABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=(
                "Редактировать можно только черновик "
                "или заявку, возвращённую на доработку"
            ),
        )

    validate_registration_input(data)

    await validate_application_references(
        db,
        data,
    )

    await jliga_check_duplicates(db, data.players)
    await jliga_prevent_similar_new_players(db, data.players)

    fill_application_fields(
        application,
        data,
    )

    # Удаляем предыдущий состав.
    # Самих игроков из основной таблицы
    # Player НЕ удаляем.

    await db.execute(
        delete(RegistrationPlayer).where(
            RegistrationPlayer.registration_id
            == application.id
        )
    )

    # Формируем новый состав заявки.

    new_players = build_application_players(
        data
    )

    for player in new_players:
        player.registration_id = application.id

    db.add_all(new_players)

    try:
        await db.commit()

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "Не удалось обновить заявку. "
                "Проверьте игроков и игровые номера."
            ),
        )

    return {
        "id": application.id,
        "status": application.status,
        "message": (
            "Изменения сохранены. "
            "Отправьте заявку на проверку."
        ),
    }


# ============================================================
# APPLICATIONS: SUBMIT
# ============================================================

@router.post(
    "/applications/{application_id}/submit"
)
async def submit_application(
    application_id: int,
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):

    application = await get_owned_application(
        db,
        application_id,
        coach.id,
        lock=True,
    )

    # Разрешаем отправку черновика
    # и повторную отправку после замечаний.

    if application.status not in EDITABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=(
                "Эту заявку нельзя отправить. "
                "Она уже находится на рассмотрении "
                "или обработана администратором."
            ),
        )

    players = (
        await db.scalars(
            select(RegistrationPlayer).where(
                RegistrationPlayer.registration_id
                == application.id
            )
        )
    ).all()

    # Проверяем заполненность заявки.

    validate_application_content(
        application,
        players,
    )

    await jliga_validate_linked_identity(db, players)

    await jliga_check_duplicates(db, players)
    await jliga_prevent_similar_new_players(db, players)

    # Дополнительно проверяем существующих игроков.
    # Это важно, если игрок был удалён из БД
    # после создания черновика.

    existing_ids = {
        player.existing_player_id
        for player in players
        if player.existing_player_id is not None
    }

    if existing_ids:
        found_ids = set(
            (
                await db.scalars(
                    select(Player.id).where(
                        Player.id.in_(existing_ids)
                    )
                )
            ).all()
        )

        if found_ids != existing_ids:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Некоторые игроки больше "
                    "не существуют в базе. "
                    "Обновите состав заявки."
                ),
            )

    # Снова отправляем на модерацию.


    # JLIGA_NUMBER_PREFLIGHT_AST_V2
    # Проверяем номера перед изменением статуса заявки.

    from app.services.registration_number_preflight import (
        validate_official_jersey_numbers,
    )

    await validate_official_jersey_numbers(
        db,
        application.team_id,
        application.tournament_id,
        players,
    )

    application.status = (
        RegistrationStatus.SUBMITTED.value
    )

    application.submitted_at = (
        datetime.now(timezone.utc)
    )

    # Предыдущие замечания уже исправлены.
    # Очищаем прошлое решение администратора.

    application.admin_comment = None
    application.reviewed_at = None
    application.reviewed_by_id = None

    try:
        await db.commit()

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Не удалось отправить заявку",
        )

    return {
        "id": application.id,
        "status": application.status,
        "message": (
            "Заявка успешно отправлена "
            "на рассмотрение администратору"
        ),
    }



@router.post("/photos/{folder}")
async def upload_registration_photo(
    folder: str,
    photo: UploadFile = File(...),
    coach: User = Depends(get_current_coach),
):
    if folder not in {"players", "coaches"}:
        raise HTTPException(422, "Недопустимый тип фотографии")
    formats = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    suffix = Path(photo.filename or "").suffix.lower()
    if suffix not in formats or photo.content_type != formats[suffix]:
        raise HTTPException(422, "Разрешены только JPG, PNG и WebP")
    data = await photo.read(10 * 1024 * 1024 + 1)
    await photo.close()
    if not data or len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Фотография должна быть не больше 10 МБ")
    # Проверяем сигнатуру файла, а не только его имя.
    valid = (
        (suffix in {".jpg", ".jpeg"} and data.startswith(b"\xff\xd8\xff"))
        or (suffix == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n"))
        or (suffix == ".webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP")
    )
    if not valid:
        raise HTTPException(422, "Файл не является изображением указанного формата")
    base = Path(__file__).resolve().parents[3] / "static" / "uploads" / folder
    base.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + suffix
    (base / name).write_bytes(data)
    return {"photo_url": f"/static/uploads/{folder}/{name}"}


# JLIGA_SMART_HINTS_SAFE_V2
@router.get("/players/smart-hints")
async def jliga_smart_player_hints(
    first: str = Query(default="", max_length=100),
    last: str = Query(default="", max_length=100),
    q: str = Query(default="", max_length=100),
    birth_date: str = Query(default="", max_length=10),
    coach: User = Depends(get_current_coach),
    db: AsyncSession = Depends(get_db),
):
    from datetime import date as _date
    from difflib import SequenceMatcher

    def norm(s):
        return " ".join(
            (s or "").casefold().replace("ё", "е").split()
        )

    f, l, query = norm(first), norm(last), norm(q)

    birthday = None
    if birth_date:
        try:
            birthday = _date.fromisoformat(birth_date)
        except ValueError:
            raise HTTPException(422, "Неверная дата рождения")

    tokens = [
        s for s in (f, l, *query.split())
        if len(s) >= 2
    ]

    if not tokens and birthday is None:
        return []

    conditions = []

    if birthday is not None:
        conditions.append(
            Player.date_of_birth == birthday
        )

    for token in tokens:
        escaped = (
            token[:45]
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )

        mask = "%" + escaped + "%"

        conditions.extend([
            Player.first_name.ilike(mask, escape="\\"),
            Player.last_name.ilike(mask, escape="\\"),
        ])

    candidates = list(
        (await db.scalars(
            select(Player)
            .where(or_(*conditions))
            .limit(2500)
        )).all()
    )

    # Дополнительный поиск при опечатках.
    if tokens and len(candidates) < 15:
        extra = (
            await db.scalars(
                select(Player)
                .order_by(Player.id.desc())
                .limit(3000)
            )
        ).all()

        ids = {x.id for x in candidates}

        candidates.extend(
            p for p in extra
            if p.id not in ids
        )

    def sim(a, b):
        if not a or not b:
            return 0.0

        return SequenceMatcher(None, a, b).ratio()

    found = []

    for p in candidates:
        pf = norm(p.first_name)
        pl = norm(p.last_name)

        sf = sim(f, pf)
        sl = sim(l, pl)

        qt = max(
            [sim(t, pf) for t in query.split()]
            + [sim(t, pl) for t in query.split()]
            + [0]
        )

        same_date = (
            birthday is not None
            and p.date_of_birth == birthday
        )

        full = max(
            sim(query, pf + " " + pl),
            sim(query, pl + " " + pf),
        )

        score = (
            sf * 35
            + sl * 35
            + max(qt * 38, full * 60)
        )

        if same_date:
            score += 50
        elif birthday is not None:
            score -= 10

        same_f = bool(f) and sf > 0.92
        same_l = bool(l) and sl > 0.92

        if same_date and same_f and same_l:
            reason = "Совпадают ФИО и дата рождения"
            score += 80

        elif same_date and same_l and bool(f):
            reason = (
                "Совпали фамилия и дата рождения — "
                "проверьте имя"
            )
            score += 55

        elif same_date and same_f and bool(l):
            reason = (
                "Совпали имя и дата рождения — "
                "проверьте фамилию"
            )
            score += 55

        elif same_f and same_l and birthday is not None:
            reason = (
                "Совпадает ФИО — "
                "проверьте дату рождения"
            )
            score += 50

        elif same_date:
            reason = (
                "Совпала дата рождения — "
                "внимательно сверьте ФИО"
            )

        elif max(sf, sl, qt, full) >= 0.69:
            reason = (
                "Похожее написание — "
                "проверьте данные игрока"
            )

        else:
            continue

        found.append((score, p, reason))

    found.sort(
        key=lambda x: (-x[0], x[1].id)
    )

    return [
        {
            "id": p.id,
            "first_name": p.first_name,
            "last_name": p.last_name,
            "birth_date": (
                p.date_of_birth.isoformat()
                if p.date_of_birth else None
            ),
            "position": enum_value(p.position),
            "photo_url": p.photo_url,
            "reason": reason,
        }
        for _, p, reason in found[:12]
    ]

