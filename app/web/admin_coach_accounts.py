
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
    archived: str = "0",
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import or_
    admin = await ensure_admin(request, db)
    archived = "1" if archived == "1" else "0"
    stmt = select(User).where(
        User.role == UserRole.COACH,
        User.is_active.is_(archived != "1"),
    )
    if q.strip():
        escaped = q.strip()[:80].replace("%", r"\%").replace("_", r"\_")
        like = "%" + escaped + "%"
        stmt = stmt.where(or_(
            User.first_name.ilike(like),
            User.last_name.ilike(like),
            User.phone.ilike(like),
            User.phone_normalized.ilike(like),
        ))
    coaches = (await db.scalars(
        stmt.order_by(User.last_name, User.first_name, User.id).limit(500)
    )).all()
    response = templates.TemplateResponse(
        request=request,
        name="admin_coach_accounts.html",
        context={
            "user": admin,
            "coaches": coaches,
            "q": q,
            "msg": msg,
            "archived": archived,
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
    from urllib.parse import urlencode
    await ensure_admin(request, db)
    jliga_coach_archive_check_origin(request)
    form = await request.form()
    if str(form.get("confirmation") or "").strip() != str(coach_id):
        raise HTTPException(422, "Подтверди действие ID тренера")
    coach = await db.get(User, coach_id)
    if coach is None or coach.role != UserRole.COACH:
        raise HTTPException(404, "Тренер не найден")
    coach.is_active = False
    await db.commit()
    return RedirectResponse(
        "/admin/coaches/accounts?" + urlencode({"msg": f"Тренер #{coach_id} архивирован. Заявки сохранены."}),
        status_code=303,
    )

# JLIGA_COACH_ARCHIVE_AST_V4
def jliga_coach_archive_check_origin(request: Request):
    from urllib.parse import urlsplit
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        raise HTTPException(403, "Не удалось проверить источник запроса")
    actual = urlsplit(origin)
    if (actual.scheme != request.url.scheme
            or actual.netloc != request.url.netloc):
        raise HTTPException(403, "Запрос с другого сайта запрещён")

@router.post("/admin/coaches/accounts/{coach_id}/restore")
async def jliga_restore_coach_account(
    coach_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    from urllib.parse import urlencode
    await ensure_admin(request, db)
    jliga_coach_archive_check_origin(request)
    form = await request.form()
    if str(form.get("confirmation") or "").strip() != str(coach_id):
        raise HTTPException(422, "Подтверди действие ID тренера")
    coach = await db.get(User, coach_id)
    if coach is None or coach.role != UserRole.COACH:
        raise HTTPException(404, "Тренер не найден")
    coach.is_active = True
    await db.commit()
    return RedirectResponse(
        "/admin/coaches/accounts?" + urlencode({"archived": "1", "msg": f"Тренер #{coach_id} восстановлен."}),
        status_code=303,
    )
