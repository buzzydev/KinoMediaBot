from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils import ensure_aware, escape_like, utcnow
from database.models import (
    ContentRating, DownloadHistory, User, UserFavorite, UserSettings, ViewingHistory,
)


def detect_language(code: str | None) -> str:
    code = (code or "").lower()
    if code.startswith("ru"):
        return "ru"
    if code.startswith("en"):
        return "en"
    return "uz"


async def get_or_create_user(
    session: AsyncSession, telegram_id: int, first_name: str = "", last_name: str | None = None,
    username: str | None = None, language_code: str | None = None,
) -> tuple[User, bool]:
    user = (await session.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
    now = utcnow()
    if user is not None:
        changed = False
        for attr, val in (("first_name", first_name or ""), ("last_name", last_name), ("username", username)):
            if getattr(user, attr) != val:
                setattr(user, attr, val)
                changed = True
        last = ensure_aware(user.last_active_at)
        if changed or last is None or now - last > timedelta(seconds=60) or user.bot_blocked:
            user.last_active_at = now
            user.bot_blocked = False
        return user, False
    user = User(telegram_id=telegram_id, first_name=first_name or "", last_name=last_name, username=username,
                created_at=now, last_active_at=now)
    user.settings = UserSettings(language=detect_language(language_code), notifications_enabled=True)
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:  # parallel /start - boshqa so'rov oldin yaratgan
        await session.rollback()
        user = (await session.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one()
        return user, False
    return user, True


async def set_blocked(session: AsyncSession, telegram_id: int, blocked: bool, reason: str | None = None) -> User | None:
    user = (await session.execute(select(User).where(User.telegram_id == telegram_id))).scalar_one_or_none()
    if user is None:
        return None
    user.is_blocked = blocked
    user.block_reason = reason if blocked else None
    await session.flush()
    return user


async def search_users(session: AsyncSession, q: str, page: int = 1, per_page: int = 20) -> tuple[list[User], int]:
    stmt = select(User)
    q = (q or "").strip()
    if q:
        if q.lstrip("-").isdigit():
            stmt = stmt.where(User.telegram_id == int(q))
        else:
            like = f"%{escape_like(q.lstrip('@').lower())}%"
            stmt = stmt.where(or_(func.lower(User.first_name).like(like, escape="\\"),
                                  func.lower(func.coalesce(User.username, "")).like(like, escape="\\")))
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await session.execute(stmt.order_by(User.id.desc()).limit(per_page).offset((page - 1) * per_page))).scalars().all()
    return list(rows), total


async def profile_stats(session: AsyncSession, user_id: int) -> dict:
    views = (await session.execute(select(func.count(func.distinct(ViewingHistory.content_id))).where(ViewingHistory.user_id == user_id))).scalar_one()
    dls = (await session.execute(select(func.count(func.distinct(DownloadHistory.content_id))).where(DownloadHistory.user_id == user_id))).scalar_one()
    favs = (await session.execute(select(func.count()).select_from(UserFavorite).where(UserFavorite.user_id == user_id))).scalar_one()
    week = utcnow() - timedelta(days=7)
    recent = (await session.execute(select(func.count()).select_from(ViewingHistory).where(
        ViewingHistory.user_id == user_id, ViewingHistory.viewed_at >= week))).scalar_one()
    rated = (await session.execute(select(func.count()).select_from(ContentRating).where(ContentRating.user_id == user_id))).scalar_one()
    return {"views": views, "downloads": dls, "favorites": favs, "week_views": recent, "ratings": rated}


async def clear_history(session: AsyncSession, user_id: int) -> None:
    from sqlalchemy import delete
    await session.execute(delete(ViewingHistory).where(ViewingHistory.user_id == user_id))
    await session.execute(delete(DownloadHistory).where(DownloadHistory.user_id == user_id))
    await session.flush()
