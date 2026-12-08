from __future__ import annotations

from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils import utcnow
from database.models import (
    AdminLog, BackupRun, BroadcastCampaign, Content, DownloadHistory, Report, User, ViewingHistory,
)

MOVIE_TYPES = ("movie", "series", "cartoon")


def local_day_start(tz_name: str):
    tz = ZoneInfo(tz_name)
    now = utcnow().astimezone(tz)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


async def _count(session, stmt) -> int:
    return int((await session.execute(stmt)).scalar_one() or 0)


async def dashboard(session: AsyncSession, tz_name: str = "Asia/Tashkent") -> dict:
    today = local_day_start(tz_name)
    now = utcnow()
    pub = (Content.status == "published", Content.is_active.is_(True))
    cu = lambda *w: _count(session, select(func.count()).select_from(User).where(*w))  # noqa: E731
    cc = lambda *w: _count(session, select(func.count()).select_from(Content).where(*w))  # noqa: E731
    data = {
        "users_total": await cu(),
        "users_today": await cu(User.created_at >= today),
        "users_week": await cu(User.created_at >= now - timedelta(days=7)),
        "users_month": await cu(User.created_at >= now - timedelta(days=30)),
        "active_24h": await cu(User.last_active_at >= now - timedelta(hours=24)),
        "active_7d": await cu(User.last_active_at >= now - timedelta(days=7)),
        "blocked": await cu(User.is_blocked.is_(True)),
        "contents_total": await cc(*pub),
        "movies": await cc(*pub, Content.content_type.in_(MOVIE_TYPES)),
        "anime": await cc(*pub, Content.content_type == "anime"),
        "pending": await cc(Content.status == "pending"),
        "views_total": await _count(session, select(func.coalesce(func.sum(Content.views_count), 0))),
        "downloads_total": await _count(session, select(func.coalesce(func.sum(Content.downloads_count), 0))),
        "open_reports": await _count(session, select(func.count()).select_from(Report).where(Report.status == "open")),
    }
    top = (await session.execute(select(Content).where(*pub).order_by(
        (Content.views_count + 2 * Content.downloads_count).desc(), Content.id).limit(5))).scalars().unique().all()
    data["top_content"] = [{"code": c.code, "title": c.title, "views": c.views_count, "downloads": c.downloads_count} for c in top]
    logs = (await session.execute(select(AdminLog).order_by(AdminLog.id.desc()).limit(8))).scalars().all()
    data["recent_logs"] = logs
    return data


async def series(session: AsyncSession, days: int = 14) -> dict:
    """Kunlik yangi foydalanuvchilar, ko'rishlar va yuklashlar (haqiqiy DB ma'lumotlari)."""
    since = utcnow() - timedelta(days=days)
    out = {}
    for key, col in (("users", User.created_at), ("views", ViewingHistory.viewed_at), ("downloads", DownloadHistory.downloaded_at)):
        day = cast(col, Date)
        rows = (await session.execute(select(day, func.count()).where(col >= since).group_by(day).order_by(day))).all()
        out[key] = {str(d): n for d, n in rows}
    labels = [(utcnow() - timedelta(days=i)).date().isoformat() for i in range(days - 1, -1, -1)]
    return {"labels": labels, **{k: [v.get(l, 0) for l in labels] for k, v in out.items()}}


async def active_users_ranking(session: AsyncSession, limit: int = 10) -> list[dict]:
    n = func.count().label("n")
    rows = (await session.execute(select(User.telegram_id, User.first_name, User.username, n).join(
        ViewingHistory, ViewingHistory.user_id == User.id).group_by(User.id).order_by(n.desc()).limit(limit))).all()
    return [{"telegram_id": r[0], "name": r[1], "username": r[2], "views": r[3]} for r in rows]


async def top_by(session: AsyncSession, kind: str, limit: int = 10) -> list[Content]:
    col = {"views": Content.views_count, "downloads": Content.downloads_count}.get(kind, Content.views_count)
    return list((await session.execute(select(Content).where(Content.status == "published").order_by(col.desc()).limit(limit))).scalars().unique())
