"""Kirish nuqtasi. RUN_MODE: all (web+bot, tavsiya), web, bot."""
from __future__ import annotations

import asyncio
import logging
import sys

from app.config import load_settings
from app.logging_setup import setup_logging
from database.base import db
from services.admin_service import seed_defaults

log = logging.getLogger("main")


async def run() -> int:
    settings = load_settings()
    setup_logging(settings.log_level)
    problems = settings.validate()
    if problems:
        for p in problems:
            log.error("Sozlama xatosi: %s", p)
        return 1
    db.init(settings.database_url)
    async with db.session() as session:
        await seed_defaults(session, settings.admin_ids)
        await session.commit()

    tasks: list[asyncio.Task] = []
    if settings.run_mode in ("all", "web"):
        import uvicorn
        from admin.web import create_app
        config = uvicorn.Config(create_app(settings), host="0.0.0.0", port=settings.port, log_level=settings.log_level.lower(),
                                proxy_headers=True, forwarded_allow_ips="*")
        tasks.append(asyncio.create_task(uvicorn.Server(config).serve(), name="web"))
    if settings.run_mode in ("all", "bot"):
        from bot.factory import run_bot
        tasks.append(asyncio.create_task(run_bot(settings), name="bot"))

    code = 0
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for d in done:
            if d.exception():
                log.error("Vazifa xato bilan tugadi: %s", d.get_name(), exc_info=d.exception())
                code = 1
        for p in pending:
            p.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    finally:
        await db.dispose()
    return code


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(run()))
    except KeyboardInterrupt:
        pass
