"""Umumiy sof (pure) yordamchi funksiyalar. Tashqi kutubxona talab qilmaydi."""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def esc(value) -> str:
    """Telegram HTML uchun xavfsiz matn."""
    return html.escape(str(value if value is not None else ""), quote=False)


def truncate(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: max(limit - 1, 0)].rstrip() + "…"


def escape_like(value: str) -> str:
    """LIKE/ILIKE uchun maxsus belgilarni (%, _, \\) ekranlash."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def make_deeplink(bot_username: str, code: int | str) -> str:
    return f"https://t.me/{bot_username.lstrip('@')}?start=c_{code}"


_START_RE = re.compile(r"^c_(\d{1,12})$")


def parse_start_arg(arg: str | None) -> int | None:
    """'/start c_10245' dagi parametrdan kontent kodini ajratadi."""
    if not arg:
        return None
    m = _START_RE.match(arg.strip())
    return int(m.group(1)) if m else None


def human_size(num: int | None) -> str:
    n = float(num or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def paginate_count(total: int, per_page: int) -> int:
    return max(1, -(-int(total) // int(per_page)))


def clamp_page(page: int, total: int, per_page: int) -> int:
    return min(max(1, int(page)), paginate_count(total, per_page))
