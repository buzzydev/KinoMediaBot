"""Majburiy obuna: kanallarni tekshirish (kesh bilan), xatolarni tushunarli qaytarish."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils import ensure_aware, utcnow
from database.models import SubscriptionChannel, User, UserSubscription
from services.settings_service import get_bool

log = logging.getLogger(__name__)
CACHE_TTL = timedelta(minutes=5)  # obuna bo'lgan foydalanuvchi holati shu vaqt keshlanadi


@dataclass
class SubResult:
    ok: bool = True
    missing: list[SubscriptionChannel] = field(default_factory=list)
    unverified: list[tuple[SubscriptionChannel, str]] = field(default_factory=list)


async def active_channels(session: AsyncSession) -> list[SubscriptionChannel]:
    return list((await session.execute(select(SubscriptionChannel).where(
        SubscriptionChannel.is_active.is_(True)).order_by(SubscriptionChannel.id))).scalars())


async def probe_member(bot, chat_id: int, user_id: int) -> tuple[bool | None, str | None]:
    """(obunami, xato). Tekshirib bo'lmasa (None, sabab)."""
    from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
    try:
        m = await bot.get_chat_member(chat_id, user_id)
    except TelegramForbiddenError:
        return None, "Bot kanalda admin emas yoki kanaldan chiqarilgan"
    except TelegramBadRequest as e:
        msg = str(e).lower()
        if "chat not found" in msg:
            return None, "Kanal topilmadi (ID yoki username noto'g'ri)"
        if "user not found" in msg:
            return False, None
        return None, "Tekshirib bo'lmadi: bot kanalda admin bo'lishi kerak"
    except TelegramAPIError as e:
        return None, f"Telegram xatosi: {e}"
    status = getattr(m.status, "value", m.status)
    if status in ("creator", "administrator", "member"):
        return True, None
    if status == "restricted":
        return bool(getattr(m, "is_member", False)), None
    return False, None


async def check_user(session: AsyncSession, bot, user: User, force: bool = False) -> SubResult:
    result = SubResult()
    if not await get_bool(session, "subscription_required"):
        return result
    channels = await active_channels(session)
    now = utcnow()
    for ch in channels:
        row = (await session.execute(select(UserSubscription).where(
            UserSubscription.user_id == user.id, UserSubscription.channel_id == ch.id))).scalar_one_or_none()
        if (not force and row and row.is_subscribed
                and now - (ensure_aware(row.checked_at) or now) < CACHE_TTL):
            continue
        status, error = await probe_member(bot, ch.chat_id, user.telegram_id)
        if status is None:  # tekshirib bo'lmadi: foydalanuvchini bloklamaymiz, adminga xato ko'rinadi
            ch.last_error = error
            result.unverified.append((ch, error or ""))
            log.warning("Obuna tekshiruvi xatosi: kanal=%s sabab=%s", ch.chat_id, error)
            continue
        if ch.last_error:
            ch.last_error = None
        if row is None:
            session.add(UserSubscription(user_id=user.id, channel_id=ch.id, is_subscribed=status, checked_at=now))
        else:
            row.is_subscribed, row.checked_at = status, now
        if not status:
            result.missing.append(ch)
    result.ok = not result.missing
    await session.flush()
    return result


async def resolve_channel(bot, raw: str) -> tuple[dict | None, str]:
    """@username yoki -100... ID bo'yicha kanalni aniqlaydi va botning admin huquqini tekshiradi."""
    from aiogram.exceptions import TelegramAPIError
    raw = (raw or "").strip()
    if raw.startswith("https://t.me/"):
        raw = "@" + raw.split("/")[-1]
    if not raw.startswith("@") and not raw.lstrip("-").isdigit():
        raw = "@" + raw
    try:
        chat = await bot.get_chat(int(raw) if raw.lstrip("-").isdigit() else raw)
    except TelegramAPIError as e:
        return None, f"Kanal topilmadi: {e}"
    try:
        me = await bot.get_chat_member(chat.id, bot.id)
        is_admin = getattr(me.status, "value", me.status) in ("administrator", "creator")
    except TelegramAPIError:
        is_admin = False
    info = {"chat_id": chat.id, "title": chat.title or str(chat.id), "username": chat.username, "bot_is_admin": is_admin}
    return info, "OK" if is_admin else "Bot bu kanalda ADMIN emas - obunani tekshira olmaydi"
