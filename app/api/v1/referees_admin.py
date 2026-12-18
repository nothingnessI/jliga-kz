# JLIGA_REFEREES_STAGE2_V1
from datetime import datetime as _dt
from pathlib import Path as _Path
import uuid as _uuid
from fastapi import APIRouter, Request, Depends, HTTPException, Form, UploadFile, File
from fastapi.responses import RedirectResponse
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.models.referee import Referee, MatchOfficial
from app.models.match import Match
from app.models.enums import MatchStatus

router = APIRouter()

async def _admin(request, db):
    from app.api.v1.pages import get_admin_from_cookie
    user = await get_admin_from_cookie(request, db)
    if isinstance(user, RedirectResponse):
        return None
    return user

async def _page(request, db, name, context):
    from app.api.v1.pages import render_page
    return await render_page(request, db, name, context)

async def _photo(upload):
    if upload is None or not upload.filename:
        return None
    ext = _Path(upload.filename).suffix.lower()
    if ext not in ('.jpg', '.jpeg', '.png', '.webp'):
        raise HTTPException(422, 'Разрешены JPG, PNG, WebP')
    data = await upload.read(5 * 1024 * 1024 + 1)
    await upload.close()
    if not data or len(data) > 5 * 1024 * 1024:
        raise HTTPException(422, 'Фото должно быть до 5 МБ')
    valid = ((ext in ('.jpg','.jpeg') and data.startswith(b'\xff\xd8\xff'))
             or (ext == '.png' and data.startswith(b'\x89PNG\r\n\x1a\n'))
             or (ext == '.webp' and data.startswith(b'RIFF') and data[8:12] == b'WEBP'))
    if not valid:
        raise HTTPException(422, 'Файл не соответствует формату фотографии')
    folder = _Path(__file__).resolve().parents[2] / 'static' / 'uploads' / 'referees'
    folder.mkdir(parents=True, exist_ok=True)
    name = _uuid.uuid4().hex + ext
    (folder / name).write_bytes(data)
    return '/static/uploads/referees/' + name

@router.get('/admin/referees')
async def referee_list(request: Request, search: str = '', db: AsyncSession = Depends(get_db)):
    user = await _admin(request, db)
    if user is None: return RedirectResponse('/login', status_code=303)
    q = select(Referee).order_by(Referee.last_name, Referee.first_name, Referee.id)
    search = search.strip()
    if search:
        filters = [Referee.first_name.ilike('%'+search+'%'), Referee.last_name.ilike('%'+search+'%')]
        if search.isdecimal(): filters.append(Referee.id == int(search))
        q = q.where(or_(*filters))
    judges = (await db.scalars(q.limit(500))).all()
    from app.services.referee_stats import referee_statistics
    entries = [(judge, await referee_statistics(db, judge.id)) for judge in judges]
    return await _page(request, db, 'admin_referees.html', {'user':user, 'entries':entries, 'search':search})

@router.get('/admin/referees/create')
async def referee_create_form(request: Request, db: AsyncSession = Depends(get_db)):
    user = await _admin(request, db)
    if user is None: return RedirectResponse('/login',status_code=303)
    return await _page(request, db, 'admin_referee_form.html', {'user':user, 'referee':None})

@router.post('/admin/referees/create')
async def referee_create(request: Request, first_name: str = Form(...), last_name: str = Form(...),
                         date_of_birth: str = Form(...), photo: UploadFile | None = File(None),
                         db: AsyncSession = Depends(get_db)):
    user = await _admin(request, db)
    if user is None: return RedirectResponse('/login', status_code=303)
    first_name, last_name = first_name.strip(), last_name.strip()
    if not first_name or not last_name or len(first_name)>100 or len(last_name)>100:
        raise HTTPException(422, 'Укажите корректные имя и фамилию')
    try: dob = _dt.strptime(date_of_birth, '%Y-%m-%d').date()
    except ValueError: raise HTTPException(422, 'Неверная дата рождения')
    url = await _photo(photo)
    judge = Referee(first_name=first_name, last_name=last_name, date_of_birth=dob, photo_url=url)
    db.add(judge)
    await db.commit()
    await db.refresh(judge)
    return RedirectResponse(f'/admin/referees/{judge.id}',status_code=303)

@router.get('/admin/referees/{referee_id}')
async def referee_detail(referee_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    user = await _admin(request, db)
    if user is None: return RedirectResponse('/login',status_code=303)
    judge = await db.get(Referee, referee_id)
    if judge is None: raise HTTPException(404, 'Судья не найден')
    from app.services.referee_stats import referee_statistics
    assignments = (await db.execute(
        select(MatchOfficial, Match).join(Match, Match.id == MatchOfficial.match_id)
        .where(MatchOfficial.referee_id == referee_id)
        .order_by(Match.match_date.desc().nullslast(), Match.id.desc())
    )).all()
    stats = await referee_statistics(db, referee_id)
    return await _page(request, db, 'admin_referee_detail.html',
                      {'user':user,'referee':judge,'assignments':assignments,'stats':stats})

@router.get('/admin/referees/{referee_id}/edit')
async def referee_edit_form(referee_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    user = await _admin(request, db)
    if user is None: return RedirectResponse('/login',status_code=303)
    judge = await db.get(Referee, referee_id)
    if judge is None: raise HTTPException(404, 'Судья не найден')
    return await _page(request, db,'admin_referee_form.html',{'user':user,'referee':judge})

@router.post('/admin/referees/{referee_id}/edit')
async def referee_edit(referee_id: int, request: Request, first_name: str = Form(...), last_name: str = Form(...),
                       date_of_birth: str = Form(...), photo: UploadFile | None = File(None),
                       db: AsyncSession = Depends(get_db)):
    user = await _admin(request, db)
    if user is None: return RedirectResponse('/login',status_code=303)
    judge = await db.get(Referee, referee_id)
    if judge is None: raise HTTPException(404,'Судья не найден')
    first_name, last_name = first_name.strip(), last_name.strip()
    if not first_name or not last_name or len(first_name)>100 or len(last_name)>100:
        raise HTTPException(422, 'Укажите корректные имя и фамилию')
    try: dob = _dt.strptime(date_of_birth,'%Y-%m-%d').date()
    except ValueError: raise HTTPException(422,'Неверная дата рождения')
    url = await _photo(photo)
    judge.first_name, judge.last_name, judge.date_of_birth = first_name, last_name, dob
    if url: judge.photo_url = url
    await db.commit()
    return RedirectResponse(f'/admin/referees/{referee_id}',status_code=303)


# JLIGA_STUDIO_REFEREE_ASSIGN_V1
@router.get('/admin/api/broadcast/match-officials')
async def jliga_studio_officials_get(request: Request, match_id: int, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select as _select
    from app.models.referee import Referee as _Referee, MatchOfficial as _MatchOfficial
    from app.models.match import Match as _Match
    user = await _admin(request, db)
    if user is None:
        raise HTTPException(status_code=403, detail='Доступ только для администратора')
    if await db.get(_Match, match_id) is None:
        raise HTTPException(404, 'Матч не найден')
    referees = (await db.scalars(
        _select(_Referee).order_by(_Referee.last_name, _Referee.first_name, _Referee.id)
    )).all()
    officials = (await db.scalars(
        _select(_MatchOfficial).where(_MatchOfficial.match_id == match_id)
    )).all()
    return {
        'match_id': match_id,
        'referees': [
            {
                'id': r.id,
                'name': f'{r.last_name} {r.first_name}',
                'photo_url': r.photo_url
            }
            for r in referees
        ],
        'assignments': {o.role: o.referee_id for o in officials},
    }


@router.post('/admin/api/broadcast/match-officials')
async def jliga_studio_officials_save(request: Request, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select as _select, delete as _delete
    from app.models.referee import Referee as _Referee, MatchOfficial as _MatchOfficial
    from app.models.match import Match as _Match
    from urllib.parse import urlsplit as _urlsplit

    user = await _admin(request, db)
    if user is None:
        raise HTTPException(status_code=403, detail='Доступ только для администратора')

    origin = request.headers.get('origin') or request.headers.get('referer')
    if (
        not origin
        or _urlsplit(origin).netloc != request.url.netloc
        or _urlsplit(origin).scheme != request.url.scheme
    ):
        raise HTTPException(403, 'Недопустимый источник запроса')

    if not request.headers.get('content-type', '').lower().startswith('application/json'):
        raise HTTPException(415, 'Ожидается JSON')

    try:
        payload = await request.json()
    except (ValueError, UnicodeError):
        raise HTTPException(422, 'Неверный JSON')

    if not isinstance(payload, dict):
        raise HTTPException(422, 'Неверные данные')

    match_id = payload.get('match_id')
    assignments = payload.get('assignments')

    if (
        type(match_id) is not int
        or match_id <= 0
        or not isinstance(assignments, dict)
    ):
        raise HTTPException(422, 'Неверный матч или назначения')

    if await db.get(_Match, match_id) is None:
        raise HTTPException(404, 'Матч не найден')

    roles = ('MAIN', 'ASSISTANT_1', 'ASSISTANT_2', 'INSPECTOR')

    if set(assignments) - set(roles):
        raise HTTPException(422, 'Неизвестная роль')

    selected = {
        role: value
        for role, value in assignments.items()
        if value is not None and value != ''
    }

    ids = list(selected.values())

    if (
        any(type(value) is not int or value <= 0 for value in ids)
        or len(set(ids)) != len(ids)
    ):
        raise HTTPException(422, 'Нужно выбрать разных судей')

    if ids:
        found = (await db.scalars(
            _select(_Referee.id).where(_Referee.id.in_(ids))
        )).all()

        if len(set(found)) != len(ids):
            raise HTTPException(422, 'Один из судей не найден')

    # Все назначения заменяются в рамках одной транзакции.
    await db.execute(
        _delete(_MatchOfficial).where(_MatchOfficial.match_id == match_id)
    )
    await db.flush()

    db.add_all(
        _MatchOfficial(
            match_id=match_id,
            referee_id=selected[role],
            role=role
        )
        for role in roles
        if role in selected
    )

    await db.commit()

    return {
        'ok': True,
        'match_id': match_id,
        'assignments': selected
    }
