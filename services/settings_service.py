from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import BotSetting

DEFAULTS = {
    "subscription_required": "true",
    "notify_new_content": "true",
    "bot_heartbeat": "",
    "bot_username": "",
}


async def get_setting(session: AsyncSession, key: str, default: str | None = None) -> str:
    row = await session.get(BotSetting, key)
    if row is not None:
        return row.value
    return default if default is not None else DEFAULTS.get(key, "")


async def get_bool(session: AsyncSession, key: str) -> bool:
    return (await get_setting(session, key)).strip().lower() in {"1", "true", "yes", "on"}


async def set_setting(session: AsyncSession, key: str, value: str) -> None:
    row = await session.get(BotSetting, key)
    if row is None:
        session.add(BotSetting(key=key, value=value))
    else:
        row.value = value
    await session.flush()


async def all_settings(session: AsyncSession) -> dict[str, str]:
    data = dict(DEFAULTS)
    for row in (await session.execute(select(BotSetting))).scalars():
        data[row.key] = row.value
    return data
