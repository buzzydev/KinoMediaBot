from __future__ import annotations

import asyncio
import logging
import platform
import time
from datetime import timedelta

from sqlalchemy import func, select, text

from app.logging_setup import ERROR_BUFFER
from app.utils import ensure_aware, utcnow
from database.base import db
from database.models import BackupRun, BroadcastCampaign, Content, Report
from services.settings_service import get_setting, set_setting

log = logging.getLogger(__name__)
STARTED = time.time()
HEARTBEAT_KEY = "bot_heartbeat"


async def heartbeat_loop(bot_username: str, interval: float = 30.0) -> None:
    """Bot jarayoni o'z holatini DB ga yozib turadi (web panel shu orqali 'bot ishlayaptimi' ni biladi)."""
    while True:
        try:
            async with db.session() as s:
                await set_setting(s, HEARTBEAT_KEY, utcnow().isoformat())
                await set_setting(s, "bot_username", bot_username)
                await s.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Heartbeat xatosi")
        await asyncio.sleep(interval)


async def collect(session) -> dict:
    info: dict = {"python": platform.python_version(), "uptime_sec": int(time.time() - STARTED), "web": True}
    try:
        await session.execute(text("SELECT 1"))
        info["db"] = True
    except Exception as e:
        info["db"] = False
        info["db_error"] = str(e)[:200]
        return info
    hb = await get_setting(session, HEARTBEAT_KEY)
    info["bot_username"] = await get_setting(session, "bot_username")
    age = None
    if hb:
        from datetime import datetime
        try:
            age = (utcnow() - ensure_aware(datetime.fromisoformat(hb))).total_seconds()
        except ValueError:
            age = None
    info["bot_age_sec"] = age
    info["bot"] = age is not None and age < 120
    last = (await session.execute(select(BackupRun).where(BackupRun.status == "ok").order_by(BackupRun.id.desc()).limit(1))).scalar_one_or_none()
    info["last_backup"] = last
    last_fail = (await session.execute(select(BackupRun).where(BackupRun.status == "failed").order_by(BackupRun.id.desc()).limit(1))).scalar_one_or_none()
    info["last_backup_failed"] = last_fail
    info["queued_campaigns"] = (await session.execute(select(func.count()).select_from(BroadcastCampaign).where(
        BroadcastCampaign.status.in_(("queued", "running"))))).scalar_one()
    info["open_reports"] = (await session.execute(select(func.count()).select_from(Report).where(Report.status == "open"))).scalar_one()
    info["pending_content"] = (await session.execute(select(func.count()).select_from(Content).where(Content.status == "pending"))).scalar_one()
    info["errors"] = list(ERROR_BUFFER)[-10:][::-1]
    return info
