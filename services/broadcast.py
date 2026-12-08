"""Xabar tarqatish: DB navbatidan ishlaydi (bot va web alohida servis bo'lsa ham ishlaydi)."""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select, update

from app.utils import utcnow
from database.base import db
from database.models import BroadcastCampaign, User, UserSettings
from services.settings_service import get_setting

log = logging.getLogger(__name__)
SEND_DELAY = 0.05  # ~20 xabar/soniya: Telegram limitidan (30/s) past


async def _keyboard(campaign: BroadcastCampaign, bot_username: str, code: int | None):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    rows = []
    if campaign.kind == "new_content" and code and bot_username:
        rows.append([InlineKeyboardButton(text="▶️ Ochish", url=f"https://t.me/{bot_username}?start=c_{code}")])
    if campaign.button_text and campaign.button_url and campaign.button_url.startswith(("http://", "https://", "tg://")):
        rows.append([InlineKeyboardButton(text=campaign.button_text, url=campaign.button_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


async def _send_one(bot, chat_id: int, c: BroadcastCampaign, kb) -> None:
    html_mode = "HTML" if c.kind == "new_content" else None
    if c.kind in ("photo", "new_content") and c.media_file_id:
        await bot.send_photo(chat_id, c.media_file_id, caption=c.text[:1024] or None, parse_mode=html_mode, reply_markup=kb)
    elif c.kind == "video" and c.media_file_id:
        await bot.send_video(chat_id, c.media_file_id, caption=c.text[:1024] or None, reply_markup=kb)
    else:
        await bot.send_message(chat_id, c.text or "📣", parse_mode=html_mode, reply_markup=kb, disable_web_page_preview=True)


async def process_campaign(bot, campaign_id: int) -> None:
    from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
    from database.models import Content
    async with db.session() as s:
        c = await s.get(BroadcastCampaign, campaign_id)
        if c is None or c.status != "queued":
            return
        c.status, c.started_at = "running", utcnow()
        bot_username = await get_setting(s, "bot_username")
        code = None
        if c.content_id:
            content = await s.get(Content, c.content_id)
            code = content.code if content else None
        total = len((await s.execute(select(User.id).join(UserSettings, UserSettings.user_id == User.id).where(
            User.is_blocked.is_(False), User.bot_blocked.is_(False), UserSettings.notifications_enabled.is_(True)))).all())
        c.total = total
        await s.commit()
        snap = BroadcastCampaign(kind=c.kind, text=c.text, media_file_id=c.media_file_id, button_text=c.button_text,
                                 button_url=c.button_url, content_id=c.content_id)
        creator = c.created_by
    kb = await _keyboard(snap, bot_username, code)
    sent = failed = blocked = 0
    last_id, last_error = 0, None
    while True:
        async with db.session() as s:
            rows = (await s.execute(select(User.id, User.telegram_id).join(UserSettings, UserSettings.user_id == User.id).where(
                User.id > last_id, User.is_blocked.is_(False), User.bot_blocked.is_(False),
                UserSettings.notifications_enabled.is_(True)).order_by(User.id).limit(100))).all()
            current = await s.get(BroadcastCampaign, campaign_id)
            if current.status == "canceled":
                return
        if not rows:
            break
        blocked_ids = []
        for uid, tg_id in rows:
            last_id = uid
            for attempt in range(3):
                try:
                    await _send_one(bot, tg_id, snap, kb)
                    sent += 1
                    break
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after + 1)
                except TelegramForbiddenError:
                    blocked += 1
                    blocked_ids.append(uid)
                    break
                except TelegramAPIError as e:
                    failed += 1
                    last_error = str(e)[:300]
                    break
                except Exception as e:  # tarmoq xatolari
                    failed += 1
                    last_error = str(e)[:300]
                    break
            await asyncio.sleep(SEND_DELAY)
        async with db.session() as s:
            if blocked_ids:
                await s.execute(update(User).where(User.id.in_(blocked_ids)).values(bot_blocked=True))
            await s.execute(update(BroadcastCampaign).where(BroadcastCampaign.id == campaign_id).values(
                sent=sent, failed=failed, blocked=blocked, last_error=last_error))
            await s.commit()
    async with db.session() as s:
        await s.execute(update(BroadcastCampaign).where(BroadcastCampaign.id == campaign_id).values(
            status="done", sent=sent, failed=failed, blocked=blocked, last_error=last_error, finished_at=utcnow()))
        await s.commit()
    if creator:
        try:
            await bot.send_message(creator, f"📣 Xabar tarqatish #{campaign_id} yakunlandi\n✅ Yuborildi: {sent}\n"
                                            f"🚫 Botni bloklaganlar: {blocked}\n⚠️ Xatolik: {failed}")
        except Exception:
            pass


async def worker(bot, interval: float = 5.0) -> None:
    """Navbatdagi kampaniyalarni birin-ketin bajaradi. Restartdan keyin 'running' bo'lib qolganlarini 'failed' qiladi."""
    async with db.session() as s:
        await s.execute(update(BroadcastCampaign).where(BroadcastCampaign.status == "running").values(
            status="failed", last_error="Bot qayta ishga tushgani sababli to'xtadi", finished_at=utcnow()))
        await s.commit()
    while True:
        try:
            async with db.session() as s:
                cid = (await s.execute(select(BroadcastCampaign.id).where(BroadcastCampaign.status == "queued").order_by(
                    BroadcastCampaign.id).limit(1))).scalar_one_or_none()
            if cid:
                await process_campaign(bot, cid)
                continue
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Broadcast worker xatosi")
        await asyncio.sleep(interval)


async def audience_count(session) -> int:
    from sqlalchemy import func
    return int((await session.execute(select(func.count()).select_from(User).join(
        UserSettings, UserSettings.user_id == User.id).where(
        User.is_blocked.is_(False), User.bot_blocked.is_(False), UserSettings.notifications_enabled.is_(True)))).scalar_one())
