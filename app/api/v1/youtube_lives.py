# JLIGA_YOUTUBE_LIVE_V1
import asyncio
from datetime import datetime, timezone, timedelta
import json
import os
import re
from urllib.parse import urlparse, parse_qs, urlencode
from urllib.request import urlopen, Request as UrlRequest
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.models.youtube_live import YoutubeLive

router = APIRouter()
_check_lock = asyncio.Lock()


def get_video_id(raw: str) -> str:
    raw = raw.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw
    url = urlparse(raw if "://" in raw else "https://" + raw)
    host = (url.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in ("youtube.com", "m.youtube.com", "youtube-nocookie.com"):
        parts = [s for s in url.path.split("/") if s]
        if url.path == "/watch":
            value = parse_qs(url.query).get("v", [""])[0]
        elif len(parts) >= 2 and parts[0] in ("live", "embed", "shorts"):
            value = parts[1]
        else:
            value = ""
    elif host == "youtu.be":
        value = url.path.strip("/").split("/")[0]
    else:
        value = ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        raise HTTPException(422, "Вставьте ссылку на конкретное видео или прямой эфир YouTube")
    return value


def _youtube_api_key() -> str:
    # Prioritize environment variables (Docker/production).
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if key:
        return key
    # The normal project .env can be loaded by Pydantic without exporting vars;
    # this route must read it explicitly instead of assuming os.environ is set.
    env_file = Path(__file__).resolve().parents[3] / ".env"
    if not env_file.is_file():
        return ""
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        if line.strip().startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == "YOUTUBE_API_KEY":
            value = value.strip().strip('"').strip("'")
            return value
    return ""


def _youtube_check_sync(ids: list[str]) -> dict[str, dict]:
    key = _youtube_api_key()
    if not key:
        raise RuntimeError("YOUTUBE_API_KEY не настроен на сервере")
    query = urlencode({"part": "snippet,liveStreamingDetails,status", "id": ",".join(ids), "key": key})
    req = UrlRequest("https://www.googleapis.com/youtube/v3/videos?" + query,
                     headers={"Accept": "application/json", "User-Agent": "J-Liga/1.0"})
    with urlopen(req, timeout=8) as response:
        payload = json.load(response)
    return {entry["id"]: entry for entry in payload.get("items", [])}


def classify_video(info: dict | None) -> str:
    if not info:
        return "unavailable"
    snippet = info.get("snippet", {})
    details = info.get("liveStreamingDetails") or {}
    if details.get("actualEndTime"):
        return "ended"
    content = snippet.get("liveBroadcastContent")
    if content == "live":
        return "live"
    if content == "upcoming":
        return "upcoming"
    if details.get("actualStartTime"):
        return "ended"  # was live and is not live any more
    return "not_live"


async def check_streams(db: AsyncSession, force=False):
    """Refresh once per minute; never hide videos on API failure."""
    async with _check_lock:
        streams = (await db.scalars(
            select(YoutubeLive).where(YoutubeLive.is_enabled.is_(True)).order_by(YoutubeLive.id)
        )).all()
        now = datetime.now(timezone.utc)
        stale = [s for s in streams if force or s.checked_at is None or
                 (now - (s.checked_at if s.checked_at.tzinfo else
                         s.checked_at.replace(tzinfo=timezone.utc))).total_seconds() >= 60]
        if not stale:
            return
        try:
            found = await asyncio.to_thread(_youtube_check_sync, [s.video_id for s in stale])
        except Exception as exc:
            # Preserve current state in case Google is offline or quota exceeded.
            print("J-Liga YouTube status check failed:", type(exc).__name__, str(exc)[:180])
            return
        for stream in stale:
            stream.checked_at = now
            state = classify_video(found.get(stream.video_id))
            if state in ("ended", "unavailable", "not_live"):
                stream.is_enabled = False
                stream.state = state
            else:
                stream.state = state
        await db.commit()


async def admin_required(request: Request, db: AsyncSession):
    from app.api.v1.pages import get_admin_from_cookie
    admin = await get_admin_from_cookie(request, db)
    if isinstance(admin, RedirectResponse):
        raise HTTPException(status_code=401, detail="Нужен вход в админку")
    return admin


@router.get("/admin/youtube-lives")
async def youtube_live_admin(request: Request, db: AsyncSession = Depends(get_db)):
    from app.api.v1.pages import render_page
    user = await admin_required(request, db)
    rows = (await db.scalars(select(YoutubeLive).order_by(YoutubeLive.id.desc()))).all()
    return await render_page(request, db, "admin_youtube_lives.html", context={
        "user": user, "streams": rows, "yt_key_ready": bool(_youtube_api_key())
    })


@router.post("/admin/youtube-lives/create")
async def youtube_live_create(request: Request, title: str = Form(...),
                              youtube_url: str = Form(...), db: AsyncSession = Depends(get_db)):
    await admin_required(request, db)
    video_id = get_video_id(youtube_url)
    title = title.strip()
    if not 1 <= len(title) <= 180:
        raise HTTPException(422, "Название: 1–180 символов")
    try:
        info = (await asyncio.to_thread(_youtube_check_sync, [video_id])).get(video_id)
    except Exception as exc:
        raise HTTPException(503, "Не удалось проверить YouTube API. Проверь YOUTUBE_API_KEY и квоту") from exc
    state = classify_video(info)
    if state not in ("live", "upcoming"):
        raise HTTPException(422, "Ссылка не ведёт на текущий или запланированный прямой эфир")
    existing = await db.scalar(select(YoutubeLive).where(YoutubeLive.video_id == video_id))
    if existing:
        existing.title = title
        existing.is_enabled = True
        existing.state = state
        existing.checked_at = datetime.now(timezone.utc)
    else:
        db.add(YoutubeLive(video_id=video_id, title=title, is_enabled=True,
                           state=state, checked_at=datetime.now(timezone.utc)))
    await db.commit()
    return RedirectResponse("/admin/youtube-lives", status_code=303)


@router.post("/admin/youtube-lives/{live_id}/toggle")
async def youtube_live_toggle(request: Request, live_id: int, db: AsyncSession = Depends(get_db)):
    await admin_required(request, db)
    live = await db.get(YoutubeLive, live_id)
    if live is None:
        raise HTTPException(404, "Трансляция не найдена")
    if not live.is_enabled:
        try:
            info = (await asyncio.to_thread(_youtube_check_sync, [live.video_id])).get(live.video_id)
        except Exception as exc:
            raise HTTPException(503, "YouTube API сейчас недоступен") from exc
        state = classify_video(info)
        if state not in ("live", "upcoming"):
            raise HTTPException(422, "Завершённую трансляцию нельзя включить заново")
        live.state = state
        live.checked_at = datetime.now(timezone.utc)
    live.is_enabled = not live.is_enabled
    await db.commit()
    return RedirectResponse("/admin/youtube-lives", status_code=303)


@router.post("/admin/youtube-lives/{live_id}/delete")
async def youtube_live_delete(request: Request, live_id: int, db: AsyncSession = Depends(get_db)):
    await admin_required(request, db)
    live = await db.get(YoutubeLive, live_id)
    if live:
        await db.delete(live)
        await db.commit()
    return RedirectResponse("/admin/youtube-lives", status_code=303)


@router.get("/api/public/youtube-lives")
async def public_youtube_lives(db: AsyncSession = Depends(get_db)):
    await check_streams(db)
    rows = (await db.scalars(select(YoutubeLive).where(
        YoutubeLive.is_enabled.is_(True), YoutubeLive.state == "live"
    ).order_by(YoutubeLive.id.desc()).limit(4))).all()
    return JSONResponse({"items": [{"id": s.id, "video_id": s.video_id,
                                     "title": s.title} for s in rows]},
                        headers={"Cache-Control": "no-store"})
