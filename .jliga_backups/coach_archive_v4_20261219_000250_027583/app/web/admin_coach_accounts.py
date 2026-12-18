
# JLIGA_COACH_GUIDE_ADMIN_ACCOUNTS_V1

from urllib.parse import urlsplit, urlencode
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.user import User
from app.models.enums import UserRole
from app.core.security import get_password_hash
from app.api.v1.pages import get_admin_from_cookie, templates

router = APIRouter()


async def ensure_admin(request: Request, db: AsyncSession):
    admin = await get_admin_from_cookie(request, db)

    if isinstance(admin, RedirectResponse):
        raise HTTPException(
            status_code=403,
            detail="Доступ только для администратора",
        )

    return admin


def check_form_origin(request: Request):
    origin = (
        request.headers.get("origin")
        or request.headers.get("referer")
    )

    if not origin:
        raise HTTPException(
            403, "Не удалось проверить источник формы"
        )

    parsed = urlsplit(origin)

    if (
        parsed.scheme not in ("http", "https")
        or parsed.hostname != request.url.hostname
    ):
        raise HTTPException(
            403, "Запрос с другого сайта запрещён"
        )

    if parsed.hostname in ("localhost", "127.0.0.1"):
        if parsed.port != request.url.port:
            raise HTTPException(
                403, "Недопустимый порт"
            )


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")

    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]

    if len(digits) != 11 or not digits.startswith("7"):
        raise ValueError(
            "Номер должен быть в формате +7XXXXXXXXXX"
        )

    return "+" + digits


@router.get("/admin/coaches/accounts")
async def coach_accounts(
    request: Request,
    q: str = "",
    msg: str = "",
    db: AsyncSession = Depends(get_db),
):
    admin = await ensure_admin(request, db)

    stmt = select(User).where(
        User.role == UserRole.COACH
    )

    if q.strip():
        like = (
            "%"
            + q.strip()[:80]
                .replace("%", r"\%")
                .replace("_", r"\_")
            + "%"
        )

        stmt = stmt.where(
            or_(
                User.first_name.ilike(like),
                User.last_name.ilike(like),
                User.phone.ilike(like),
                User.phone_normalized.ilike(like),
            )
        )

    coaches = (
        await db.scalars(
            stmt.order_by(
                User.last_name,
                User.first_name,
                User.id,
            ).limit(500)
        )
    ).all()

    response = templates.TemplateResponse(
        request=request,
        name="admin_coach_accounts.html",
        context={
            "user": admin,
            "coaches": coaches,
            "q": q,
            "msg": msg,
        },
    )

    response.headers["Cache-Control"] = "no-store"

    return response


@router.post("/admin/coaches/accounts/{coach_id}")
async def update_coach_credentials(
    coach_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await ensure_admin(request, db)
    check_form_origin(request)

    form = await request.form()

    phone_raw = str(form.get("phone") or "").strip()
    password = str(form.get("new_password") or "")

    try:
        phone = normalize_phone(phone_raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc))

    if password:
        if (
            len(password) < 8
            or len(password.encode("utf-8")) > 72
        ):
            raise HTTPException(
                422,
                "Пароль: минимум 8 символов, максимум 72 байта",
            )

    coach = await db.get(User, coach_id)

    if coach is None or coach.role != UserRole.COACH:
        raise HTTPException(404, "Тренер не найден")

    other = await db.scalar(
        select(User.id).where(
            User.phone_normalized == phone,
            User.id != coach_id,
        )
    )

    if other is not None:
        raise HTTPException(
            409,
            "Этот номер уже зарегистрирован",
        )

    coach.phone = phone
    coach.phone_normalized = phone

    if password:
        coach.hashed_password = get_password_hash(password)
        coach.reset_token = None

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            409,
            "Этот номер занят другим пользователем",
        )

    return RedirectResponse(
        "/admin/coaches/accounts?"
        + urlencode({"msg": "Данные тренера обновлены"}),
        status_code=303,
    )


# JLIGA_COACH_TOGGLE_DELETE_V1

@router.post("/admin/coaches/accounts/{coach_id}/delete")
async def jliga_delete_coach_account(
    coach_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Удаляем только аккаунты без связанных записей."""

    from sqlalchemy import text as sql_text
    from sqlalchemy.exc import IntegrityError

    await ensure_admin(request, db)
    check_form_origin(request)

    form = await request.form()

    confirmation = str(
        form.get("confirmation") or ""
    ).strip()

    if confirmation != str(coach_id):
        raise HTTPException(
            422,
            "Для удаления введи ID тренера",
        )

    coach = await db.get(User, coach_id)

    if coach is None or coach.role != UserRole.COACH:
        raise HTTPException(
            404,
            "Аккаунт тренера не найден",
        )

    # Получаем все внешние ключи,
    # которые ссылаются на users.id.
    # Учитываем даже ON DELETE CASCADE,
    # чтобы не удалить историю заявок.

    query = sql_text("""
        SELECT
            ns.nspname AS schema_name,
            cl.relname AS table_name,
            att.attname AS column_name
        FROM pg_constraint fk
        JOIN pg_class cl
          ON cl.oid = fk.conrelid
        JOIN pg_namespace ns
          ON ns.oid = cl.relnamespace
        JOIN pg_attribute att
          ON att.attrelid = fk.conrelid
         AND att.attnum = fk.conkey[1]
        JOIN pg_attribute target_att
          ON target_att.attrelid = fk.confrelid
         AND target_att.attnum = fk.confkey[1]
        WHERE fk.contype = 'f'
          AND fk.confrelid = to_regclass('users')
          AND array_length(fk.conkey, 1) = 1
          AND array_length(fk.confkey, 1) = 1
          AND target_att.attname = 'id'
    """)

    fks = (
        await db.execute(query)
    ).mappings().all()

    quote = (
        db.bind.dialect
        .identifier_preparer.quote
    )

    related = []

    for fk in fks:
        table = (
            quote(fk["schema_name"])
            + "."
            + quote(fk["table_name"])
        )

        column = quote(
            fk["column_name"]
        )

        exists = await db.scalar(
            sql_text(
                f"SELECT EXISTS("
                f"SELECT 1 FROM {table} "
                f"WHERE {column} = :coach_id)"
            ),
            {"coach_id": coach_id},
        )

        if exists:
            related.append(
                fk["table_name"]
            )

    if related:
        raise HTTPException(
            409,
            "Удаление запрещено: тренер связан "
            "с данными в таблицах: "
            + ", ".join(
                sorted(set(related))
            ),
        )

    try:
        await db.delete(coach)
        await db.commit()

    except IntegrityError:
        await db.rollback()

        raise HTTPException(
            409,
            "Удаление заблокировано связями в БД",
        )

    return RedirectResponse(
        "/admin/coaches/accounts?"
        + urlencode({
            "msg": "Аккаунт тренера удалён"
        }),
        status_code=303,
    )
