"""Admin tomoni: kontent yaratish/tahrirlash/holat o'zgartirish/qismlar/ommaviy yangilash."""
from __future__ import annotations

import logging

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils import escape_like, esc, utcnow
from database.models import (
    CONTENT_STATUSES, CONTENT_TYPES, BroadcastCampaign, Content, ContentGenre, Episode, Genre, Notification, Season,
)
from services import rbac
from services.admin_service import AdminCtx, log_action
from services.settings_service import get_bool

log = logging.getLogger(__name__)

EDITABLE = {"title", "original_title", "description", "poster_file_id", "content_type", "year", "country",
            "duration_minutes", "rating", "language"}


async def next_code(session: AsyncSession) -> int:
    top = (await session.execute(select(func.max(Content.code)))).scalar_one()
    return max(int(top or 0), 10000) + 1


def clean_fields(data: dict) -> dict:
    """Foydalanuvchi kiritgan qiymatlarni tekshiradi va turlarini to'g'rilaydi."""
    out: dict = {}
    for k, v in data.items():
        if k not in EDITABLE:
            continue
        if isinstance(v, str):
            v = v.strip()
            if v in ("", "-"):
                v = None
        if k in ("year", "duration_minutes") and v is not None:
            v = int(v)
            if k == "year" and not 1880 <= v <= 2100:
                raise ValueError("Yil noto'g'ri")
            if k == "duration_minutes" and not 0 < v < 2000:
                raise ValueError("Davomiylik noto'g'ri")
        if k == "rating" and v is not None:
            v = float(str(v).replace(",", "."))
            if not 0 <= v <= 10:
                raise ValueError("Reyting 0 dan 10 gacha bo'lishi kerak")
        if k == "content_type" and v not in CONTENT_TYPES:
            raise ValueError("Kontent turi noto'g'ri")
        if k == "title" and not v:
            raise ValueError("Nom kiritilishi shart")
        out[k] = v
    return out


async def set_genres(session: AsyncSession, content: Content, genre_ids: list[int]) -> None:
    ids = {int(g) for g in genre_ids}
    valid = list((await session.execute(select(Genre).where(Genre.id.in_(ids)))).scalars()) if ids else []
    content.genres = valid
    await session.flush()


async def create_content(session: AsyncSession, actor: AdminCtx, data: dict, genre_ids: list[int] | None = None,
                         source: str = "bot", as_draft: bool = False) -> tuple[Content | None, str]:
    try:
        fields = clean_fields(data)
    except (ValueError, TypeError) as e:
        return None, str(e)
    if not fields.get("title"):
        return None, "Nom kiritilishi shart"
    ctype = fields.get("content_type") or "movie"
    fields["content_type"] = ctype
    if not rbac.can_create_content(actor.perms if not actor.is_owner else frozenset(rbac.PERMISSIONS), ctype):
        return None, "Bu turdagi kontent qo'shishga ruxsatingiz yo'q"
    status = rbac.initial_status(frozenset(rbac.PERMISSIONS) if actor.is_owner else actor.perms)
    if status is None:
        return None, "Kontent qo'shishga ruxsatingiz yo'q"
    if as_draft:  # media yuklangandan keyin alohida nashr/yuborish bosqichi bor
        status = "draft"
    gids = {int(g) for g in (genre_ids or [])}
    for attempt in range(5):  # kod takrorlanishiga qarshi (parallel so'rovlar)
        valid = list((await session.execute(select(Genre).where(Genre.id.in_(gids)))).scalars()) if gids else []
        content = Content(code=await next_code(session), status=status, created_by=actor.telegram_id,
                          published_at=utcnow() if status == "published" else None, media={}, genres=valid, **fields)
        session.add(content)
        try:
            await session.flush()
            break
        except IntegrityError:
            await session.rollback()
    else:
        return None, "Kod yaratib bo'lmadi, qayta urinib ko'ring"
    await log_action(session, actor, "content.create", content.code, f"{content.title} [{status}]", source)
    if status == "published":
        await queue_new_content_notification(session, content)
    return content, "OK"


def _can_touch(actor: AdminCtx, content: Content, action: str) -> bool:
    perms = frozenset(rbac.PERMISSIONS) if actor.is_owner else actor.perms
    if rbac.can_content_action(perms, action, content.content_type):
        return True
    # Helper o'zi yaratgan va hali nashr etilmagan kontentni tahrirlay oladi
    return (action == "edit" and "content.submit" in perms and content.created_by == actor.telegram_id
            and content.status in ("draft", "pending", "rejected") and rbac.can_access_type(perms, content.content_type))


async def update_content(session: AsyncSession, actor: AdminCtx, content: Content, data: dict,
                         genre_ids: list[int] | None = None, source: str = "bot") -> tuple[bool, str]:
    if not _can_touch(actor, content, "edit"):
        return False, "Tahrirlashga ruxsatingiz yo'q"
    try:
        fields = clean_fields(data)
    except (ValueError, TypeError) as e:
        return False, str(e)
    new_type = fields.get("content_type")
    if new_type and new_type != content.content_type:
        perms = frozenset(rbac.PERMISSIONS) if actor.is_owner else actor.perms
        if not rbac.can_access_type(perms, new_type):
            return False, "Bu turga o'tkazishga ruxsatingiz yo'q"
    for k, v in fields.items():
        setattr(content, k, v)
    if genre_ids is not None:
        await set_genres(session, content, genre_ids)
    await log_action(session, actor, "content.edit", content.code, ",".join(fields), source)
    await session.flush()
    return True, "Saqlandi"


async def set_media(session: AsyncSession, target: Content | Episode, quality: str, file_id: str | None,
                    ftype: str = "video", url: str | None = None) -> None:
    media = dict(target.media or {})
    media[quality] = {"file_id": file_id, "type": ftype, "url": url}
    target.media = media  # JSON maydonni butunlay almashtiramiz (o'zgarish aniqlansin)
    target.media_broken = False
    await session.flush()


async def change_status(session: AsyncSession, actor: AdminCtx, content: Content, new_status: str,
                        source: str = "bot") -> tuple[bool, str]:
    if new_status not in CONTENT_STATUSES:
        return False, "Noto'g'ri holat"
    perms = frozenset(rbac.PERMISSIONS) if actor.is_owner else actor.perms
    if not rbac.can_transition(perms, content.status, new_status, content.content_type):
        return False, "Bu amalga ruxsat yo'q yoki holat o'tishi mumkin emas"
    old = content.status
    if new_status == "published" and not _has_media_or_children(content):
        pass  # media keyinroq qo'shilishi mumkin; faqat ogohlantirish diagnostika bo'limida chiqadi
    content.status = new_status
    if new_status == "published" and content.published_at is None:
        content.published_at = utcnow()
    await log_action(session, actor, "content.status", content.code, f"{old} -> {new_status}", source)
    await session.flush()
    if new_status == "published":
        await queue_new_content_notification(session, content)
    return True, "Holat o'zgartirildi"


def _has_media_or_children(content: Content) -> bool:
    return bool(content.media)


async def delete_content(session: AsyncSession, actor: AdminCtx, content: Content, source: str = "bot") -> tuple[bool, str]:
    if not _can_touch(actor, content, "delete"):
        return False, "O'chirishga ruxsatingiz yo'q"
    code, title = content.code, content.title
    await session.execute(delete(Content).where(Content.id == content.id))  # bog'liq jadvallar FK CASCADE orqali
    await log_action(session, actor, "content.delete", code, title, source)
    return True, "O'chirildi"


async def queue_new_content_notification(session: AsyncSession, content: Content) -> None:
    """Birinchi marta nashr etilganda bir martalik bildirishnoma kampaniyasini navbatga qo'yadi."""
    if content.notified or not await get_bool(session, "notify_new_content"):
        return
    content.notified = True
    label = {"movie": "🎬 Yangi kino", "series": "📺 Yangi serial", "anime": "🎌 Yangi anime", "cartoon": "🧸 Yangi multfilm"}
    title = label.get(content.content_type, "🎬 Yangi kontent")
    body = f"{title}: <b>{esc(content.title)}</b>\n🆔 Kod: <code>{content.code}</code>"
    session.add(BroadcastCampaign(kind="new_content", text=body, media_file_id=content.poster_file_id,
                                  content_id=content.id, status="queued", created_by=None))
    session.add(Notification(kind="new_content", title=title, body=f"{content.title} (#{content.code})", content_id=content.id))
    await session.flush()


# ---- Qismlar ----
async def get_or_create_season(session: AsyncSession, content_id: int, number: int) -> Season:
    season = (await session.execute(select(Season).where(Season.content_id == content_id, Season.number == number))).scalar_one_or_none()
    if season is None:
        season = Season(content_id=content_id, number=number)
        session.add(season)
        await session.flush()
    return season


async def next_episode_number(session: AsyncSession, season_id: int) -> int:
    top = (await session.execute(select(func.max(Episode.number)).where(Episode.season_id == season_id))).scalar_one()
    return int(top or 0) + 1


async def add_episode(session: AsyncSession, actor: AdminCtx, content: Content, season_number: int, number: int | None,
                      title: str | None, quality: str, file_id: str | None, ftype: str = "video", url: str | None = None,
                      source: str = "bot") -> tuple[Episode | None, str]:
    if not _can_touch(actor, content, "edit"):
        return None, "Qism qo'shishga ruxsatingiz yo'q"
    if content.content_type == "movie":
        return None, "Kino uchun qism qo'shilmaydi"
    season = await get_or_create_season(session, content.id, season_number)
    number = number or await next_episode_number(session, season.id)
    ep = (await session.execute(select(Episode).where(Episode.season_id == season.id, Episode.number == number))).scalar_one_or_none()
    if ep is None:
        ep = Episode(content_id=content.id, season_id=season.id, number=number, title=(title or None), media={})
        session.add(ep)
        await session.flush()
    elif title:
        ep.title = title
    await set_media(session, ep, quality, file_id, ftype, url)
    await log_action(session, actor, "episode.add", content.code, f"S{season_number}E{number} {quality}", source)
    return ep, "OK"


async def delete_episode(session: AsyncSession, actor: AdminCtx, content: Content, episode_id: int, source: str = "web") -> tuple[bool, str]:
    if not _can_touch(actor, content, "edit"):
        return False, "Ruxsat yo'q"
    await session.execute(delete(Episode).where(Episode.id == episode_id, Episode.content_id == content.id))
    await log_action(session, actor, "episode.delete", content.code, str(episode_id), source)
    return True, "Qism o'chirildi"


# ---- Ro'yxat / ommaviy yangilash (admin) ----
async def admin_list(session: AsyncSession, actor: AdminCtx, q: str = "", status: str = "", ctype: str = "",
                     page: int = 1, per_page: int = 20) -> tuple[list[Content], int]:
    stmt = select(Content)
    if not actor.has("content.view_all"):  # helper faqat o'zi yaratganlarini ko'radi
        stmt = stmt.where(Content.created_by == actor.telegram_id)
    if not actor.is_owner:
        allowed = [t for t, scope in rbac.TYPE_SCOPE.items() if scope in actor.perms]
        stmt = stmt.where(Content.content_type.in_(allowed or ["__none__"]))
    if status:
        stmt = stmt.where(Content.status == status)
    if ctype:
        stmt = stmt.where(Content.content_type == ctype)
    q = (q or "").strip()
    if q:
        if q.isdigit():
            stmt = stmt.where(Content.code == int(q))
        else:
            like = f"%{escape_like(q.lower())}%"
            stmt = stmt.where(or_(func.lower(Content.title).like(like, escape="\\"),
                                  func.lower(func.coalesce(Content.original_title, "")).like(like, escape="\\")))
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await session.execute(stmt.order_by(Content.id.desc()).limit(per_page).offset((page - 1) * per_page))).scalars().unique().all()
    return list(rows), total


async def bulk_update(session: AsyncSession, actor: AdminCtx, ids: list[int], action: str, value: str = "",
                      source: str = "web") -> tuple[int, int]:
    """Ommaviy: action = status | type | genre_add. Har bir element uchun alohida ruxsat tekshiriladi."""
    if not actor.has("content.bulk"):
        return 0, len(ids)
    ok = failed = 0
    for cid in ids:
        content = await session.get(Content, cid)
        if content is None:
            failed += 1
            continue
        if action == "status":
            done, _ = await change_status(session, actor, content, value, source)
        elif action == "type":
            done, _ = await update_content(session, actor, content, {"content_type": value}, None, source)
        elif action == "genre_add" and value.isdigit():
            genre = await session.get(Genre, int(value))
            done = genre is not None and _can_touch(actor, content, "edit")
            if done and genre not in content.genres:
                content.genres = list(content.genres) + [genre]
        else:
            done = False
        ok, failed = (ok + 1, failed) if done else (ok, failed + 1)
    await log_action(session, actor, "content.bulk", f"{action}={value}", f"ok={ok} failed={failed}", source)
    await session.flush()
    return ok, failed


async def diagnostics(session: AsyncSession) -> dict:
    """Yaroqsiz/yetishmayotgan media: haqiqiy yuborish xatolaridan belgilanganlar + media'siz kontentlar."""
    broken = (await session.execute(select(Content).where(Content.media_broken.is_(True)).limit(50))).scalars().unique().all()
    movies = (await session.execute(select(Content).where(Content.status == "published", Content.content_type.in_(("movie", "cartoon"))))).scalars().unique().all()
    no_media = [c for c in movies if not c.media][:50]
    with_eps = select(Episode.content_id).distinct()
    series_no_eps = (await session.execute(select(Content).where(
        Content.status == "published", Content.content_type.in_(("series", "anime")), Content.id.not_in(with_eps)).limit(50))).scalars().unique().all()
    broken_eps = (await session.execute(select(Episode).where(Episode.media_broken.is_(True)).limit(50))).scalars().all()
    no_poster = (await session.execute(select(func.count()).select_from(Content).where(
        Content.status == "published", Content.poster_file_id.is_(None)))).scalar_one()
    return {"broken": list(broken), "no_media": no_media, "series_no_eps": list(series_no_eps),
            "broken_episodes": list(broken_eps), "no_poster": no_poster}
