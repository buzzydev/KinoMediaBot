"""Sozlamalar faqat Environment Variables orqali o'qiladi (kodda maxfiy ma'lumot yo'q)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalize_database_url(url: str) -> str:
    """Railway/Neon URL'ini SQLAlchemy asyncpg formatiga o'tkazadi.

    postgres://...        -> postgresql+asyncpg://...
    postgresql://...      -> postgresql+asyncpg://...
    ?sslmode=require      -> ?ssl=require (asyncpg 'sslmode' ni tanimaydi)
    """
    url = (url or "").strip()
    if not url:
        return url
    for prefix in ("postgresql+psycopg2://", "postgresql+psycopg://", "postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
            break
    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        sslmode = query.pop("sslmode", None)
        query.pop("channel_binding", None)
        if sslmode and sslmode != "disable" and "ssl" not in query:
            query["ssl"] = "require"
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return url


def to_libpq_url(url: str) -> str:
    """pg_dump/psql uchun oddiy postgresql:// URL."""
    url = (url or "").strip()
    url = re.sub(r"^postgresql\+\w+://", "postgresql://", url)
    url = re.sub(r"^postgres://", "postgresql://", url)
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    ssl = query.pop("ssl", None)
    if ssl and "sslmode" not in query:
        query["sslmode"] = "require"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def parse_admin_ids(raw: str | None) -> list[int]:
    ids: list[int] = []
    for chunk in re.split(r"[,\s;]+", raw or ""):
        if chunk.strip().lstrip("-").isdigit():
            ids.append(int(chunk))
    return list(dict.fromkeys(ids))


def _bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(raw: str | None, default: int) -> int:
    try:
        return int(raw) if raw not in (None, "") else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    bot_token: str = ""
    database_url: str = ""
    redis_url: str = ""
    admin_ids: list[int] = field(default_factory=list)
    web_secret_key: str = ""
    web_username: str = ""
    web_password: str = ""
    timezone: str = "Asia/Tashkent"
    backup_storage_url: str = ""
    backup_retention_days: int = 7
    backup_dir: str = "/tmp/backups"
    backup_hour: int = 3
    backup_send_to_owner: bool = True
    run_mode: str = "all"  # all | web | bot
    port: int = 8000
    log_level: str = "INFO"
    per_page: int = 6
    web_https_only: bool = False
    rate_limit_seconds: float = 0.6

    def validate(self) -> list[str]:
        """Majburiy sozlamalar yetishmasa, tushunarli xatolar ro'yxatini qaytaradi."""
        errors = []
        if not self.database_url:
            errors.append("DATABASE_URL o'rnatilmagan")
        if self.run_mode in ("all", "bot") and not self.bot_token:
            errors.append("BOT_TOKEN o'rnatilmagan")
        if self.run_mode in ("all", "web"):
            if not self.web_secret_key or len(self.web_secret_key) < 16:
                errors.append("WEB_SECRET_KEY kamida 16 belgidan iborat bo'lishi kerak")
            if not self.web_username or not self.web_password:
                errors.append("WEB_USERNAME va WEB_PASSWORD o'rnatilishi kerak")
        if self.run_mode in ("all", "bot") and not self.admin_ids:
            errors.append("ADMIN_IDS bo'sh: kamida bitta Bosh admin Telegram ID kerak")
        if self.run_mode not in ("all", "web", "bot"):
            errors.append("RUN_MODE faqat all, web yoki bot bo'lishi mumkin")
        return errors


def load_settings(env: dict | None = None) -> Settings:
    e = os.environ if env is None else env
    return Settings(
        bot_token=e.get("BOT_TOKEN", "").strip(),
        database_url=normalize_database_url(e.get("DATABASE_URL", "")),
        redis_url=e.get("REDIS_URL", "").strip(),
        admin_ids=parse_admin_ids(e.get("ADMIN_IDS")),
        web_secret_key=e.get("WEB_SECRET_KEY", ""),
        web_username=e.get("WEB_USERNAME", ""),
        web_password=e.get("WEB_PASSWORD", ""),
        timezone=e.get("TIMEZONE", "Asia/Tashkent") or "Asia/Tashkent",
        backup_storage_url=e.get("BACKUP_STORAGE_URL", "").strip(),
        backup_retention_days=_int(e.get("BACKUP_RETENTION_DAYS"), 7),
        backup_dir=e.get("BACKUP_DIR", "/tmp/backups") or "/tmp/backups",
        backup_hour=_int(e.get("BACKUP_HOUR"), 3),
        backup_send_to_owner=_bool(e.get("BACKUP_SEND_TO_OWNER"), True),
        run_mode=(e.get("RUN_MODE", "all") or "all").lower(),
        port=_int(e.get("PORT"), 8000),
        log_level=(e.get("LOG_LEVEL", "INFO") or "INFO").upper(),
        per_page=max(3, min(_int(e.get("PER_PAGE"), 6), 10)),
        web_https_only=_bool(e.get("WEB_HTTPS_ONLY"), False),
        rate_limit_seconds=float(e.get("RATE_LIMIT_SECONDS", "0.6") or 0.6),
    )
