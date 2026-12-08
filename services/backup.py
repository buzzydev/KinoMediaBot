"""PostgreSQL backup: pg_dump (custom format), saqlash muddati, tashqi yuklash, Telegram orqali yuborish."""
from __future__ import annotations

import asyncio
import logging
import os
import urllib.request
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.config import Settings, to_libpq_url
from app.utils import ensure_aware, utcnow
from database.base import db
from database.models import BackupRun

log = logging.getLogger(__name__)
TG_FILE_LIMIT = 49 * 1024 * 1024


def _upload_sync(url_template: str, path: Path) -> str:
    name = path.name
    url = url_template.replace("{name}", name) if "{name}" in url_template else (
        url_template + name if url_template.endswith("/") else url_template)
    req = urllib.request.Request(url, data=path.read_bytes(), method="PUT",
                                 headers={"Content-Type": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310 - admin bergan URL
        if resp.status >= 300:
            raise RuntimeError(f"Yuklash xatosi: HTTP {resp.status}")
    return url.split("?")[0]


def cleanup_old(directory: Path, retention_days: int) -> int:
    cutoff = utcnow() - timedelta(days=retention_days)
    removed = 0
    for f in directory.glob("backup_*.dump"):
        if f.stat().st_mtime < cutoff.timestamp():
            f.unlink(missing_ok=True)
            removed += 1
    return removed


async def run_backup(settings: Settings, bot=None) -> tuple[bool, str]:
    """Backup oladi va BackupRun jadvaliga natijani yozadi. (muvaffaqiyat, xabar) qaytaradi."""
    async with db.session() as s:
        run = BackupRun(status="running")
        s.add(run)
        await s.commit()
        run_id = run.id
    directory = Path(settings.backup_dir)
    error = None
    path: Path | None = None
    location = "local"
    try:
        if not settings.database_url.startswith("postgresql"):
            raise RuntimeError("Backup faqat PostgreSQL uchun (pg_dump)")
        directory.mkdir(parents=True, exist_ok=True)
        stamp = utcnow().strftime("%Y%m%d_%H%M%S")
        path = directory / f"backup_{stamp}.dump"
        proc = await asyncio.create_subprocess_exec(
            "pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(path),
            "--dbname", to_libpq_url(settings.database_url),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, err = await asyncio.wait_for(proc.communicate(), timeout=1800)
        if proc.returncode != 0:
            raise RuntimeError(f"pg_dump xatosi: {err.decode(errors='replace')[:500]}")
        size = path.stat().st_size
        if settings.backup_storage_url:
            location = await asyncio.to_thread(_upload_sync, settings.backup_storage_url, path)
        if bot is not None and settings.backup_send_to_owner and settings.admin_ids and size <= TG_FILE_LIMIT:
            from aiogram.types import FSInputFile
            try:
                await bot.send_document(settings.admin_ids[0], FSInputFile(path), caption=f"💾 Backup: {path.name}")
                location += "+telegram"
            except Exception as e:  # yuborilmasa ham backup yaroqli
                log.warning("Backupni Telegramga yuborib bo'lmadi: %s", e)
        cleanup_old(directory, settings.backup_retention_days)
    except FileNotFoundError:
        error = "pg_dump topilmadi (postgresql-client o'rnatilmagan)"
    except Exception as e:
        error = str(e)[:1000]
    async with db.session() as s:
        run = await s.get(BackupRun, run_id)
        run.finished_at = utcnow()
        if error:
            run.status, run.error = "failed", error
            log.error("Backup muvaffaqiyatsiz: %s", error)
        else:
            run.status, run.file_name, run.location = "ok", path.name, location
            run.size_bytes = path.stat().st_size
        await s.commit()
    return (error is None), (error or f"Backup tayyor: {path.name}")


async def last_runs(session, limit: int = 10) -> list[BackupRun]:
    return list((await session.execute(select(BackupRun).order_by(BackupRun.id.desc()).limit(limit))).scalars())


async def scheduler(settings: Settings, bot=None, check_every: int = 600) -> None:
    """Har kuni backup_hour (mahalliy vaqt) dan keyin, shu kuni hali muvaffaqiyatli backup bo'lmasa, backup oladi.
    Railway restart bo'lib ketsa ham o'tkazib yuborilmaydi."""
    tz = ZoneInfo(settings.timezone)
    await asyncio.sleep(30)
    while True:
        try:
            now = utcnow().astimezone(tz)
            if now.hour >= settings.backup_hour:
                day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
                async with db.session() as s:
                    done = (await s.execute(select(BackupRun.id).where(
                        BackupRun.status.in_(("ok", "running")), BackupRun.started_at >= day_start).limit(1))).first()
                if not done:
                    await run_backup(settings, bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Backup scheduler xatosi")
        await asyncio.sleep(check_every)
