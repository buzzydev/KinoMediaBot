from __future__ import annotations

import logging

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message

from database.base import db
from services import subscription
from services.admin_service import get_admin_ctx
from services.security import MinIntervalLimiter
from services.texts import t
from services.users import get_or_create_user

log = logging.getLogger(__name__)


class ThrottleMiddleware(BaseMiddleware):
    """Flood control: bir foydalanuvchidan juda tez ketma-ket so'rovlarni tashlab yuboradi."""

    def __init__(self, message_interval: float = 0.6, callback_interval: float = 0.35):
        self.messages = MinIntervalLimiter(message_interval)
        self.callbacks = MinIntervalLimiter(callback_interval)

    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user is not None:
            if isinstance(event, CallbackQuery):
                if not self.callbacks.allow(user.id):
                    await event.answer("⏳")
                    return None
            elif isinstance(event, Message) and event.text is not None:  # media (admin yuklashi) cheklanmaydi
                if not self.messages.allow(user.id):
                    return None
        return await handler(event, data)


class DbSessionMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        async with db.session() as session:
            data["session"] = session
            try:
                result = await handler(event, data)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise


class UserMiddleware(BaseMiddleware):
    """Foydalanuvchini ro'yxatdan o'tkazadi, bloklanganini tekshiradi, admin huquqlarini yuklaydi."""

    async def __call__(self, handler, event, data):
        tg = data.get("event_from_user")
        if tg is None or tg.is_bot:
            return None
        if isinstance(event, Message) and event.chat.type != "private":
            return None
        session = data["session"]
        user, _ = await get_or_create_user(session, tg.id, tg.first_name, tg.last_name, tg.username, tg.language_code)
        admin = await get_admin_ctx(session, tg.id)
        lang = user.settings.language if user.settings else "uz"
        if user.is_blocked and admin is None:
            text = t(lang, "blocked")
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            elif isinstance(event, Message):
                await event.answer(text)
            return None
        data.update(user=user, lang=lang, admin=admin)
        return await handler(event, data)


class SubscriptionMiddleware(BaseMiddleware):
    """Majburiy obuna: obuna bo'lmaguncha asosiy funksiyalar yopiq (adminlar bundan mustasno)."""

    async def __call__(self, handler, event, data):
        user, admin, session = data.get("user"), data.get("admin"), data["session"]
        if user is None or admin is not None:
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and (event.data or "").startswith("s:chk"):
            return await handler(event, data)
        res = await subscription.check_user(session, data["bot"], user)
        data["sub_unverified"] = res.unverified
        if res.ok:
            return await handler(event, data)
        from bot.helpers import send_sub_prompt
        code = None
        if isinstance(event, Message) and event.text and event.text.startswith("/start "):
            from app.utils import parse_start_arg
            code = parse_start_arg(event.text.split(maxsplit=1)[1])
        target = event.message if isinstance(event, CallbackQuery) else event
        if isinstance(event, CallbackQuery):
            await event.answer()
        await send_sub_prompt(target, data["lang"], res.missing, code)
        return None
