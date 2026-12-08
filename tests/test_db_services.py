"""Bazaga ulangan testlar: ro'yxatdan o'tish, obuna, qidiruv, kod, hisoblagichlar, ruxsatlar, tasdiqlash."""
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from database.models import Admin, Content, DownloadHistory, SubscriptionChannel, User, ViewingHistory
from services import admin_service, catalog, content_admin, settings_service, subscription
from services.users import get_or_create_user
from tests.conftest import ctx_for, published


async def test_user_registration_idempotent(session):
    u1, created1 = await get_or_create_user(session, 55, "Ali", None, "ali", "ru")
    u2, created2 = await get_or_create_user(session, 55, "Ali", None, "ali", "ru")
    assert created1 and not created2 and u1.id == u2.id
    assert u1.settings.language == "ru"
    count = (await session.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 1


class FakeBot:
    def __init__(self, status="member"):
        self.status = status

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(status=self.status)


async def test_subscription_verification(session):
    user, _ = await get_or_create_user(session, 77, "Vali")
    session.add(SubscriptionChannel(title="Kanal", username="kanal", chat_id=-100123))
    await session.flush()
    res = await subscription.check_user(session, FakeBot("left"), user)
    assert not res.ok and len(res.missing) == 1
    res = await subscription.check_user(session, FakeBot("member"), user, force=True)
    assert res.ok
    await settings_service.set_setting(session, "subscription_required", "false")
    res = await subscription.check_user(session, FakeBot("left"), user, force=True)
    assert res.ok  # majburiy obuna o'chirilgan


async def test_content_by_code_and_search(session):
    c = await published(session, "Interstellar", "movie", original_title="Interstellar 2014")
    await published(session, "Naruto", "anime")
    assert (await catalog.get_by_code(session, c.code)).id == c.id
    items, total = await catalog.search(session, "inter")
    assert total == 1 and items[0].id == c.id
    items, total = await catalog.search(session, "NARU")
    assert total == 1
    assert [x.title for x in await catalog.suggestions(session, "intersteler")] == ["Interstellar"]
    _, anime_total = await catalog.search(session, "a", ctype="anime")
    assert anime_total == 1


async def test_unpublished_not_visible(session):
    helper = ctx_for("movie_helper")
    c, _ = await content_admin.create_content(session, helper, {"title": "Yashirin", "content_type": "movie"})
    assert c.status == "pending"
    assert await catalog.get_by_code(session, c.code) is None
    assert (await catalog.search(session, "yashirin"))[1] == 0


async def test_view_and_download_counters_dedupe(session):
    user, _ = await get_or_create_user(session, 5, "A")
    c = await published(session)
    assert await catalog.record_view(session, user.id, c.id) is True
    assert await catalog.record_view(session, user.id, c.id) is False  # takroriy bosish
    assert await catalog.record_download(session, user.id, c.id) is True
    assert await catalog.record_download(session, user.id, c.id) is False
    await session.refresh(c)
    assert (c.views_count, c.downloads_count) == (1, 1)  # alohida hisoblanadi
    assert (await session.execute(select(func.count()).select_from(ViewingHistory))).scalar_one() == 1  # takror yozilmaydi
    assert (await session.execute(select(func.count()).select_from(DownloadHistory))).scalar_one() == 1


async def test_admin_permissions_and_scope(session):
    movie_mgr, anime_mgr = ctx_for("movie_manager"), ctx_for("anime_manager", 2001)
    ok, _ = await content_admin.create_content(session, movie_mgr, {"title": "Film", "content_type": "movie"})
    assert ok is not None and ok.status == "published"
    denied, msg = await content_admin.create_content(session, movie_mgr, {"title": "Anime", "content_type": "anime"})
    assert denied is None
    allowed, _ = await content_admin.update_content(session, anime_mgr, ok, {"title": "X"})
    assert not allowed  # boshqa tur
    deleted, _ = await content_admin.delete_content(session, ctx_for("movie_helper"), ok)
    assert not deleted


async def test_content_approval_flow(session):
    helper, manager = ctx_for("movie_helper"), ctx_for("movie_manager", 2002)
    c, _ = await content_admin.create_content(session, helper, {"title": "Yangi", "content_type": "movie"})
    ok, _ = await content_admin.change_status(session, helper, c, "published")
    assert not ok and c.status == "pending"
    ok, _ = await content_admin.change_status(session, manager, c, "published")
    assert ok and c.status == "published" and c.published_at is not None
    assert await catalog.get_by_code(session, c.code) is not None
    ok, _ = await content_admin.change_status(session, manager, c, "archived")
    assert ok and await catalog.get_by_code(session, c.code) is None


async def test_role_hierarchy_in_db(session):
    owner = admin_service.owner_ctx(1000)
    helper_admin = ctx_for("helper_admin", 3000)
    roles = {r.name: r for r in await admin_service.list_roles(session)}
    ok, _ = await admin_service.assign_admin(session, owner, 4000, roles["movie_manager"].id)
    assert ok
    # yordamchi admin'da admins.manage yo'q
    ok, _ = await admin_service.assign_admin(session, helper_admin, 4001, roles["movie_helper"].id)
    assert not ok
    # owner (ADMIN_IDS) o'chirilmaydi / o'zgartirilmaydi
    ok, msg = await admin_service.remove_admin(session, owner, 1000)
    assert not ok
    ok, _ = await admin_service.assign_admin(session, owner, 1000, roles["moderator"].id)
    assert not ok
    # owner rolini hech kim bera olmaydi
    ok, _ = await admin_service.assign_admin(session, owner, 4002, roles["owner"].id)
    assert not ok
    logs = (await session.execute(select(admin_service.AdminLog))).scalars().all()
    assert any(l.action == "admin.assign" for l in logs)  # audit logga yozilgan


async def test_database_operations_cascade(session):
    c = await published(session, "O'chiriladigan", "series")
    ctx = admin_service.owner_ctx(1000)
    ep, _ = await content_admin.add_episode(session, ctx, c, 1, None, None, "720p", "FILEID", "video")
    assert ep.number == 1
    ep2, _ = await content_admin.add_episode(session, ctx, c, 1, None, None, "720p", "FILEID2", "video")
    assert ep2.number == 2
    await session.commit()
    await content_admin.delete_content(session, ctx, c)
    await session.commit()
    assert (await session.execute(select(func.count()).select_from(Content))).scalar_one() == 0
