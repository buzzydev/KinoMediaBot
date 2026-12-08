"""Bot, Dispatcher va fon vazifalarini yig'ish va ishga tushirish."""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from app.config import Settings
from bot.handlers import admin_flows, admin_panel, user
from bot.middleware import DbSessionMiddleware, SubscriptionMiddleware, ThrottleMiddleware, UserMiddleware
from services import backup, broadcast, monitoring

log = logging.getLogger(__name__)


def build(settings: Settings) -> tuple[Bot, Dispatcher]:
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    storage = MemoryStorage()
    if settings.redis_url:
        try:
            from aiogram.fsm.storage.redis import RedisStorage
            storage = RedisStorage.from_url(settings.redis_url)
            log.info("FSM holati Redis'da saqlanadi")
        except Exception as e:  # redis o'rnatilmagan yoki URL xato: xotiraga qaytamiz
            log.warning("Redis ishlatib bo'lmadi (%s), MemoryStorage ishlatiladi", e)
    dp = Dispatcher(storage=storage)
    dp.workflow_data.update(settings=settings)

    throttle, db_mw, user_mw, sub_mw = (ThrottleMiddleware(settings.rate_limit_seconds), DbSessionMiddleware(),
                                        UserMiddleware(), SubscriptionMiddleware())
    for observer in (dp.message, dp.callback_query):
        for mw in (throttle, db_mw, user_mw, sub_mw):
            observer.outer_middleware(mw)

    # Tartib muhim: foydalanuvchi menyusi avval (har qanday holatda menyu tugmasi jarayonni bekor qiladi)
    dp.include_router(user.router)
    dp.include_router(admin_flows.router)
    dp.include_router(admin_panel.router)

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        log.exception("Handler xatosi: %s", event.exception, exc_info=event.exception)
        upd = event.update
        try:
            if upd.callback_query:
                await upd.callback_query.answer("⚠️ Xatolik / Ошибка / Error", show_alert=True)
            elif upd.message:
                await upd.message.answer("⚠️ Xatolik yuz berdi. Keyinroq urinib ko'ring.\n⚠️ Ошибка. Попробуйте позже.")
        except Exception:
            pass
        return True

    return bot, dp


async def run_bot(settings: Settings) -> None:
    bot, dp = build(settings)
    me = await bot.get_me()
    log.info("Bot ishga tushdi: @%s", me.username)
    await bot.delete_webhook(drop_pending_updates=False)
    await bot.set_my_commands([BotCommand(command="start", description="🏠 Bosh menyu"),
                               BotCommand(command="cancel", description="❌ Bekor qilish")])
    background = [
        asyncio.create_task(monitoring.heartbeat_loop(me.username), name="heartbeat"),
        asyncio.create_task(broadcast.worker(bot), name="broadcast"),
        asyncio.create_task(backup.scheduler(settings, bot), name="backup"),
    ]
    try:
        await dp.start_polling(bot, handle_signals=False, allowed_updates=dp.resolve_used_update_types())
    finally:
        for t in background:
            t.cancel()
        await asyncio.gather(*background, return_exceptions=True)
        await bot.session.close()
