"""DB testlari uchun fixture'lar (SQLite + aiosqlite). Ishga tushirish: pip install -r requirements-dev.txt && pytest"""
import pytest_asyncio

from database.base import Base, db
from database.models import Content
from services import rbac
from services.admin_service import AdminCtx, seed_defaults, set_owner_ids


@pytest_asyncio.fixture
async def session(tmp_path):
    db.init(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    async with db.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with db.session() as s:
        await seed_defaults(s, [1000])
        await s.commit()
        yield s
    await db.dispose()


def ctx_for(role: str, tg: int = 2000) -> AdminCtx:
    spec = rbac.DEFAULT_ROLES[role]
    return AdminCtx(tg, role, role, spec["title"], spec["level"], role == "owner", frozenset(spec["perms"]))


async def published(session, title="Naruto", ctype="anime", **kw) -> Content:
    from services import content_admin
    c, msg = await content_admin.create_content(session, ctx_for("owner", 1000), {"title": title, "content_type": ctype, **kw})
    assert c is not None, msg
    return c
