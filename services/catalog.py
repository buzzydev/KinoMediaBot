"""Foydalanuvchi tomoni: qidiruv, ro'yxatlar, hisoblagichlar, sevimlilar, baho, izoh, shikoyat."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils import escape_like, utcnow
from database.models import (
    Content, ContentComment, ContentGenre, ContentRating, DownloadHistory, Episode, Genre, Report, Season,
    UserFavorite, ViewingHistory,
)
from services.textutil import suggest

PUBLIC = (Content.status == "published", Content.is_active.is_(True))
DEDUP_WINDOW = timedelta(minutes=10)  # shu vaqt ichida takroriy bosish hisoblagichni oshirmaydi

LIST_KINDS = {"popular", "downloads", "views", "new", "rated", "week", "month", "genre", "fav", "hist", "dl", "rec", "search"}


async def get_by_code(session: AsyncSession, code: int, public_only: bool = True) -> Content | None:
    stmt = select(Content).where(Content.code == code)
    if public_only:
        stmt = stmt.where(*PUBLIC)
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_content(session: AsyncSession, content_id: int, public_only: bool = True) -> Content | None:
    stmt = select(Content).where(Content.id == content_id)
    if public_only:
        stmt = stmt.where(*PUBLIC)
    return (await session.execute(stmt)).scalar_one_or_none()


def _apply_type(stmt, ctype: str):
    return stmt.where(Content.content_type == ctype) if ctype else stmt


async def _page(session: AsyncSession, stmt, page: int, per_page: int) -> tuple[list[Content], int]:
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    pages = max(1, -(-total // per_page))
    page = min(max(page, 1), pages)
    rows = (await session.execute(stmt.limit(per_page).offset((page - 1) * per_page))).scalars().unique().all()
    return list(rows), total


async def search(session: AsyncSession, q: str, page: int = 1, per_page: int = 6, ctype: str = "") -> tuple[list[Content], int]:
    like = f"%{escape_like(q.strip().lower())}%"
    stmt = select(Content).where(*PUBLIC).where(or_(
        func.lower(Content.title).like(like, escape="\\"),
        func.lower(func.coalesce(Content.original_title, "")).like(like, escape="\\"),
    ))
    stmt = _apply_type(stmt, ctype).order_by(Content.views_count.desc(), Content.id.desc())
    return await _page(session, stmt, page, per_page)


async def suggestions(session: AsyncSession, q: str, limit: int = 5) -> list[Content]:
    rows = (await session.execute(select(Content.id, Content.title, Content.original_title).where(*PUBLIC).limit(5000))).all()
    cands = []
    for cid, title, orig in rows:
        cands.append((cid, title))
        if orig:
            cands.append((cid, orig))
    ids = suggest(q, cands, limit=limit)
    if not ids:
        return []
    found = {c.id: c for c in (await session.execute(select(Content).where(Content.id.in_(ids)))).scalars().unique()}
    return [found[i] for i in ids if i in found]


async def list_items(session: AsyncSession, kind: str, arg: str = "", page: int = 1, per_page: int = 6,
                     ctype: str = "", user_id: int | None = None, query: str = "") -> tuple[list[Content], int]:
    if kind == "search":
        return await search(session, query, page, per_page, ctype)
    stmt = select(Content).where(*PUBLIC)
    if kind == "new":
        stmt = stmt.order_by(Content.published_at.desc().nulls_last(), Content.id.desc())
    elif kind == "popular":
        stmt = stmt.order_by((Content.views_count + 2 * Content.downloads_count).desc(), Content.id.desc())
    elif kind == "downloads":
        stmt = stmt.order_by(Content.downloads_count.desc(), Content.id.desc())
    elif kind == "views":
        stmt = stmt.order_by(Content.views_count.desc(), Content.id.desc())
    elif kind == "rated":
        avg = select(ContentRating.content_id.label("cid"), func.avg(ContentRating.value).label("avg")).group_by(
            ContentRating.content_id).subquery()
        stmt = stmt.outerjoin(avg, avg.c.cid == Content.id).order_by(
            func.coalesce(avg.c.avg, Content.rating, 0).desc(), Content.id.desc())
    elif kind in ("week", "month"):
        since = utcnow() - timedelta(days=7 if kind == "week" else 30)
        sub = select(ViewingHistory.content_id.label("cid"), func.count().label("n")).where(
            ViewingHistory.viewed_at >= since).group_by(ViewingHistory.content_id).subquery()
        stmt = stmt.join(sub, sub.c.cid == Content.id).order_by(sub.c.n.desc(), Content.id.desc())
    elif kind == "genre":
        stmt = stmt.join(ContentGenre, ContentGenre.content_id == Content.id).where(
            ContentGenre.genre_id == int(arg or 0)).order_by(Content.published_at.desc().nulls_last(), Content.id.desc())
    elif kind == "fav":
        stmt = stmt.join(UserFavorite, UserFavorite.content_id == Content.id).where(
            UserFavorite.user_id == user_id).order_by(UserFavorite.added_at.desc())
    elif kind in ("hist", "dl"):
        model, col = (ViewingHistory, ViewingHistory.viewed_at) if kind == "hist" else (DownloadHistory, DownloadHistory.downloaded_at)
        sub = select(model.content_id.label("cid"), func.max(col).label("last")).where(model.user_id == user_id).group_by(
            model.content_id).subquery()
        stmt = stmt.join(sub, sub.c.cid == Content.id).order_by(sub.c.last.desc())
    elif kind == "rec":
        return await recommendations(session, user_id or 0, page, per_page, ctype)
    else:
        stmt = stmt.order_by(Content.id.desc())
    return await _page(session, _apply_type(stmt, ctype), page, per_page)


async def recommendations(session: AsyncSession, user_id: int, page: int = 1, per_page: int = 6,
                          ctype: str = "") -> tuple[list[Content], int]:
    """Foydalanuvchi ko'rgan/sevimli kontent janrlari asosida, hali ko'rmaganlari."""
    seen_sub = select(ViewingHistory.content_id.label("content_id")).where(ViewingHistory.user_id == user_id).union(
        select(UserFavorite.content_id).where(UserFavorite.user_id == user_id)).subquery()
    seen_ids = select(seen_sub.c.content_id)
    top_genres = (await session.execute(
        select(ContentGenre.genre_id, func.count().label("n")).where(ContentGenre.content_id.in_(seen_ids))
        .group_by(ContentGenre.genre_id).order_by(func.count().desc()).limit(3))).all()
    stmt = select(Content).where(*PUBLIC).where(Content.id.not_in(seen_ids))
    if top_genres:
        gids = [g for g, _ in top_genres]
        stmt = stmt.where(Content.id.in_(select(ContentGenre.content_id).where(ContentGenre.genre_id.in_(gids))))
    stmt = _apply_type(stmt, ctype).order_by((Content.views_count + 2 * Content.downloads_count).desc(), Content.id.desc())
    return await _page(session, stmt, page, per_page)


async def list_genres(session: AsyncSession) -> list[Genre]:
    return list((await session.execute(select(Genre).order_by(Genre.name))).scalars())


async def genres_in_use(session: AsyncSession) -> list[Genre]:
    stmt = select(Genre).where(Genre.id.in_(select(ContentGenre.genre_id).join(
        Content, Content.id == ContentGenre.content_id).where(*PUBLIC))).order_by(Genre.name)
    return list((await session.execute(stmt)).scalars())


# ---- Seasons / episodes ----
async def get_seasons(session: AsyncSession, content_id: int) -> list[Season]:
    return list((await session.execute(select(Season).where(Season.content_id == content_id).order_by(Season.number))).scalars())


async def get_episodes(session: AsyncSession, season_id: int) -> list[Episode]:
    return list((await session.execute(select(Episode).where(Episode.season_id == season_id).order_by(Episode.number))).scalars())


async def get_episode(session: AsyncSession, episode_id: int) -> Episode | None:
    return await session.get(Episode, episode_id)


async def episode_neighbors(session: AsyncSession, ep: Episode) -> tuple[int | None, int | None]:
    prev_ = (await session.execute(select(Episode.id).where(Episode.season_id == ep.season_id, Episode.number < ep.number)
                                   .order_by(Episode.number.desc()).limit(1))).scalar_one_or_none()
    next_ = (await session.execute(select(Episode.id).where(Episode.season_id == ep.season_id, Episode.number > ep.number)
                                   .order_by(Episode.number).limit(1))).scalar_one_or_none()
    return prev_, next_


async def has_episodes(session: AsyncSession, content_id: int) -> bool:
    return (await session.execute(select(Episode.id).where(Episode.content_id == content_id).limit(1))).first() is not None


# ---- Hisoblagichlar (takrorlanishdan himoyalangan) ----
async def _record(session: AsyncSession, model, time_col, counter_col_name: str, user_id: int, content_id: int,
                  episode_id: int | None) -> bool:
    since = utcnow() - DEDUP_WINDOW
    stmt = select(model.id).where(model.user_id == user_id, model.content_id == content_id, time_col >= since)
    stmt = stmt.where(model.episode_id == episode_id) if episode_id else stmt.where(model.episode_id.is_(None))
    already = (await session.execute(stmt.limit(1))).first() is not None
    if already:  # takroriy bosish: na hisoblagich, na tarix/trend o'zgaradi
        return False
    session.add(model(user_id=user_id, content_id=content_id, episode_id=episode_id))
    await session.execute(update(Content).where(Content.id == content_id).values(
        **{counter_col_name: getattr(Content, counter_col_name) + 1}))  # atomik UPDATE
    if episode_id:
        await session.execute(update(Episode).where(Episode.id == episode_id).values(
            **{counter_col_name: getattr(Episode, counter_col_name) + 1}))
    await session.flush()
    return True


async def record_view(session: AsyncSession, user_id: int, content_id: int, episode_id: int | None = None) -> bool:
    return await _record(session, ViewingHistory, ViewingHistory.viewed_at, "views_count", user_id, content_id, episode_id)


async def record_download(session: AsyncSession, user_id: int, content_id: int, episode_id: int | None = None) -> bool:
    return await _record(session, DownloadHistory, DownloadHistory.downloaded_at, "downloads_count", user_id, content_id, episode_id)


async def last_watched_episode(session: AsyncSession, user_id: int, content_id: int) -> Episode | None:
    ep_id = (await session.execute(select(ViewingHistory.episode_id).where(
        ViewingHistory.user_id == user_id, ViewingHistory.content_id == content_id, ViewingHistory.episode_id.is_not(None))
        .order_by(ViewingHistory.viewed_at.desc(), ViewingHistory.id.desc()).limit(1))).scalar_one_or_none()
    return await session.get(Episode, ep_id) if ep_id else None


# ---- Sevimlilar / baho / izoh / shikoyat ----
async def is_favorite(session: AsyncSession, user_id: int, content_id: int) -> bool:
    return (await session.get(UserFavorite, (user_id, content_id))) is not None


async def toggle_favorite(session: AsyncSession, user_id: int, content_id: int) -> bool:
    fav = await session.get(UserFavorite, (user_id, content_id))
    if fav:
        await session.delete(fav)
        await session.flush()
        return False
    session.add(UserFavorite(user_id=user_id, content_id=content_id))
    await session.flush()
    return True


async def set_rating(session: AsyncSession, user_id: int, content_id: int, value: int) -> None:
    value = max(1, min(5, int(value)))
    row = await session.get(ContentRating, (user_id, content_id))
    if row:
        row.value, row.updated_at = value, utcnow()
    else:
        session.add(ContentRating(user_id=user_id, content_id=content_id, value=value))
    await session.flush()


async def rating_info(session: AsyncSession, content: Content) -> tuple[float | None, int]:
    """(ko'rsatiladigan reyting, baholar soni). Foydalanuvchi baholari bo'lsa 10 ballik shkalaga o'tkaziladi."""
    avg, cnt = (await session.execute(select(func.avg(ContentRating.value), func.count()).where(
        ContentRating.content_id == content.id))).one()
    if cnt:
        return round(float(avg) * 2, 1), int(cnt)
    return content.rating, 0


async def add_comment(session: AsyncSession, user_id: int, content_id: int, text: str) -> None:
    session.add(ContentComment(user_id=user_id, content_id=content_id, text=text.strip()[:1000]))
    await session.flush()


async def list_comments(session: AsyncSession, content_id: int, limit: int = 5):
    from database.models import User
    rows = (await session.execute(
        select(ContentComment.text, ContentComment.created_at, User.first_name)
        .join(User, User.id == ContentComment.user_id)
        .where(ContentComment.content_id == content_id, ContentComment.is_visible.is_(True))
        .order_by(ContentComment.id.desc()).limit(limit))).all()
    return rows


async def add_report(session: AsyncSession, user_id: int, content_id: int | None, reason: str, details: str | None = None) -> Report:
    rep = Report(user_id=user_id, content_id=content_id, reason=reason[:64], details=(details or "")[:1000] or None)
    session.add(rep)
    await session.flush()
    return rep


async def mark_media_broken(session: AsyncSession, content_id: int, episode_id: int | None = None) -> None:
    if episode_id:
        await session.execute(update(Episode).where(Episode.id == episode_id).values(media_broken=True))
    else:
        await session.execute(update(Content).where(Content.id == content_id).values(media_broken=True))
    await session.flush()


async def episode_counts(session: AsyncSession, content_id: int) -> tuple[int, int]:
    seasons = (await session.execute(select(func.count()).select_from(Season).where(Season.content_id == content_id))).scalar_one()
    eps = (await session.execute(select(func.count()).select_from(Episode).where(Episode.content_id == content_id))).scalar_one()
    return int(seasons), int(eps)


async def episode_label(session: AsyncSession, ep: Episode) -> str:
    season = await session.get(Season, ep.season_id)
    return f"S{season.number if season else 1}E{ep.number}"
