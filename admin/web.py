"""Web admin panel (FastAPI + Jinja2). Bot bilan bir xil PostgreSQL bazasidan foydalanadi."""
from __future__ import annotations

import asyncio
import hmac
import logging
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from starlette.middleware.sessions import SessionMiddleware

from app.config import Settings
from app.utils import clamp_page, paginate_count, utcnow
from database.base import db
from database.models import (
    CONTENT_STATUSES, CONTENT_TYPES, Admin, AdminLog, BroadcastCampaign, Content, Episode, Genre, Report,
    SubscriptionChannel, User,
)
from services import backup as backup_service
from services import catalog, content_admin, monitoring, rbac, stats
from services import settings_service as cfg
from services.admin_service import (
    AdminCtx, assign_admin, delete_role, get_admin_ctx, list_admins, list_roles, log_action, owner_ctx,
    remove_admin, save_role,
)
from services.rbac import STATUS_LABELS
from services.security import SlidingWindowLimiter, hash_password, new_csrf_token, safe_equals, verify_password
from services.users import search_users, set_blocked

log = logging.getLogger(__name__)
BASE = Path(__file__).parent
PER_PAGE = 20
_tasks: set = set()
login_limiter = SlidingWindowLimiter(limit=6, window=600)

NAV = [  # (url, ikonka+nom, kerakli ruxsatlar)
    ("/", "📊 Dashboard", ()),
    ("/content", "🎬 Kontentlar", ("content.view_all", "content.submit")),
    ("/content/new", "➕ Kontent qo'shish", ("content.create", "content.submit")),
    ("/users", "👥 Foydalanuvchilar", ("users.view",)),
    ("/reports", "🚨 Shikoyatlar", ("reports.manage",)),
    ("/admins", "👮 Adminlar", ("admins.manage",)),
    ("/roles", "🔐 Rollar", ("roles.manage",)),
    ("/channels", "📢 Majburiy obuna", ("channels.manage",)),
    ("/genres", "🎭 Janrlar", ("genres.manage",)),
    ("/stats", "📈 Statistika", ("stats.view",)),
    ("/broadcast", "📣 Xabar tarqatish", ("broadcast.send",)),
    ("/settings", "⚙️ Sozlamalar", ("settings.manage",)),
    ("/logs", "📝 Audit loglar", ("logs.view",)),
    ("/backup", "💾 Backup", ("backup.manage",)),
    ("/monitoring", "🚨 Monitoring", ("monitoring.view",)),
]


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Kino & Anime Admin", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=settings.web_secret_key, max_age=8 * 3600, same_site="lax",
                       https_only=settings.web_https_only, session_cookie="kino_admin")
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    templates = Jinja2Templates(directory=str(BASE / "templates"))

    # ------------------------------------------------------------ yordamchilar
    async def get_session():
        async with db.session() as s:
            try:
                yield s
            except Exception:
                await s.rollback()
                raise

    async def current_ctx(request: Request, session) -> AdminCtx | None:
        sess = request.session.get("admin")
        if not sess:
            return None
        if sess["kind"] == "env":
            return owner_ctx(settings.admin_ids[0] if settings.admin_ids else 0, sess["name"])
        ctx = await get_admin_ctx(session, sess["tg"])
        return ctx

    def need(*perms: str):
        async def dep(request: Request, session=Depends(get_session)) -> AdminCtx:
            ctx = await current_ctx(request, session)
            if ctx is None:
                raise HTTPException(status_code=303, headers={"Location": "/login"})
            if perms and not any(ctx.has(p) for p in perms):
                raise HTTPException(status_code=403, detail="Bu bo'limga ruxsatingiz yo'q")
            request.state.ctx = ctx
            return ctx
        return dep

    def flash(request: Request, text: str, kind: str = "ok") -> None:
        request.session["flash"] = (request.session.get("flash") or []) + [{"t": text, "k": kind}]

    def render(request: Request, name: str, ctx: AdminCtx | None = None, **kw):
        if "csrf" not in request.session:
            request.session["csrf"] = new_csrf_token()
        flashes = request.session.pop("flash", [])
        nav = [(u, l) for u, l, p in NAV if ctx and (not p or any(ctx.has(x) for x in p))]
        return templates.TemplateResponse(request, name, {
            "ctx": ctx, "csrf": request.session["csrf"], "flashes": flashes, "nav": nav, "path": request.url.path,
            "STATUS_LABELS": STATUS_LABELS, "bot_username": "", **kw})

    async def form(request: Request):
        f = await request.form()
        if not hmac.compare_digest(str(f.get("csrf", "")), request.session.get("csrf", "") or "x"):
            raise HTTPException(status_code=403, detail="CSRF tekshiruvi muvaffaqiyatsiz. Sahifani yangilang.")
        return f

    def back(url: str):
        return RedirectResponse(url, status_code=303)

    def ints(values) -> list[int]:
        return [int(x) for x in values if str(x).isdigit()]

    def page_of(request: Request) -> int:
        p = request.query_params.get("page", "1")
        return int(p) if p.isdigit() else 1

    @app.exception_handler(HTTPException)
    async def http_exc(request: Request, exc: HTTPException):
        if exc.status_code == 303:
            return RedirectResponse(exc.headers["Location"], status_code=303)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return templates.TemplateResponse(request, "error.html", {
            "ctx": None, "csrf": "", "flashes": [], "nav": [], "path": "", "code": exc.status_code,
            "detail": exc.detail}, status_code=exc.status_code)

    # ------------------------------------------------------------ monitoring / health
    @app.get("/health")
    async def health():
        try:
            async with db.session() as s:
                from sqlalchemy import text
                await s.execute(text("SELECT 1"))
            return {"status": "ok", "db": True}
        except Exception as e:
            log.error("Healthcheck: DB xatosi %s", e)
            return JSONResponse({"status": "error", "db": False}, status_code=503)

    # ------------------------------------------------------------ login
    @app.get("/login")
    async def login_page(request: Request):
        return render(request, "login.html")

    @app.post("/login")
    async def login(request: Request, session=Depends(get_session)):
        f = await form(request)
        ip = request.client.host if request.client else "?"
        if login_limiter.blocked(ip):
            flash(request, "Juda ko'p urinish. 10 daqiqadan keyin qayta urinib ko'ring.", "err")
            return back("/login")
        user, pwd = str(f.get("username", "")).strip(), str(f.get("password", ""))
        ok_env = safe_equals(user, settings.web_username) and safe_equals(pwd, settings.web_password)
        sess = None
        if ok_env:
            sess = {"kind": "env", "name": user, "tg": 0}
        else:
            admin = (await session.execute(select(Admin).where(Admin.web_username == user))).scalar_one_or_none()
            if admin is not None and verify_password(pwd, admin.web_password_hash):
                sess = {"kind": "db", "name": admin.name, "tg": admin.telegram_id}
        if sess is None:
            login_limiter.allow(ip)
            flash(request, "Login yoki parol noto'g'ri", "err")
            return back("/login")
        login_limiter.reset(ip)
        request.session.clear()
        request.session["admin"] = sess
        request.session["csrf"] = new_csrf_token()
        await log_action(session, owner_ctx(0, sess["name"]) if ok_env else await get_admin_ctx(session, sess["tg"]), "web.login", ip, source="web")
        await session.commit()
        return back("/")

    @app.post("/logout")
    async def logout(request: Request):
        await form(request)
        request.session.clear()
        return back("/login")

    # ------------------------------------------------------------ dashboard / statistika
    @app.get("/")
    async def dashboard(request: Request, ctx=Depends(need()), session=Depends(get_session)):
        data = series = None
        if ctx.has("stats.view"):
            data = await stats.dashboard(session, settings.timezone)
            series = await stats.series(session, 14)
        return render(request, "dashboard.html", ctx, d=data, series=series)

    @app.get("/stats")
    async def stats_page(request: Request, ctx=Depends(need("stats.view")), session=Depends(get_session)):
        return render(request, "stats.html", ctx, series=await stats.series(session, 30),
                      top_views=await stats.top_by(session, "views"), top_dl=await stats.top_by(session, "downloads"),
                      ranking=await stats.active_users_ranking(session))

    @app.get("/api/stats/summary")
    async def api_summary(ctx=Depends(need("stats.view")), session=Depends(get_session)):
        d = await stats.dashboard(session, settings.timezone)
        d.pop("recent_logs", None)
        return d

    @app.get("/api/stats/series")
    async def api_series(ctx=Depends(need("stats.view")), session=Depends(get_session)):
        return await stats.series(session, 30)

    # ------------------------------------------------------------ kontent
    @app.get("/content")
    async def content_list(request: Request, ctx=Depends(need("content.view_all", "content.submit")), session=Depends(get_session)):
        q = request.query_params
        items, total = await content_admin.admin_list(session, ctx, q.get("q", ""), q.get("status", ""), q.get("type", ""),
                                                      page_of(request), PER_PAGE)
        genres = await catalog.list_genres(session)
        return render(request, "content_list.html", ctx, items=items, total=total, page=page_of(request),
                      pages=paginate_count(total, PER_PAGE), q=q.get("q", ""), status=q.get("status", ""), ctype=q.get("type", ""),
                      statuses=CONTENT_STATUSES, types=CONTENT_TYPES, genres=genres)

    @app.get("/content/new")
    async def content_new(request: Request, ctx=Depends(need("content.create", "content.submit")), session=Depends(get_session)):
        return render(request, "content_form.html", ctx, c=None, genres=await catalog.list_genres(session), types=CONTENT_TYPES,
                      selected=[], eps=[], allowed=[])

    def _fields(f) -> dict:
        return {k: f.get(k) for k in ("title", "original_title", "description", "content_type", "year", "country",
                                      "duration_minutes", "rating", "language", "poster_file_id")}

    @app.post("/content/new")
    async def content_create(request: Request, ctx=Depends(need("content.create", "content.submit")), session=Depends(get_session)):
        f = await form(request)
        content, msg = await content_admin.create_content(session, ctx, _fields(f), ints(f.getlist("genres")), source="web")
        if content is None:
            flash(request, msg, "err")
            return back("/content/new")
        quality = str(f.get("media_quality", ""))
        fid, url = str(f.get("media_file_id", "")).strip() or None, str(f.get("media_url", "")).strip() or None
        if quality in ("480p", "720p", "1080p", "4K") and (fid or url):
            await content_admin.set_media(session, content, quality, fid, str(f.get("media_type", "video")), url)
        await session.commit()
        flash(request, f"Saqlandi: #{content.code} ({STATUS_LABELS[content.status]})")
        return back(f"/content/{content.id}")

    @app.get("/content/{cid}")
    async def content_edit(cid: int, request: Request, ctx=Depends(need("content.view_all", "content.submit")), session=Depends(get_session)):
        c = await session.get(Content, cid)
        if c is None:
            raise HTTPException(404, "Kontent topilmadi")
        if not ctx.has("content.view_all") and c.created_by != ctx.telegram_id:
            raise HTTPException(403, "Ruxsat yo'q")
        eps = []
        if c.content_type not in ("movie", "cartoon"):
            for season in await catalog.get_seasons(session, c.id):
                for ep in await catalog.get_episodes(session, season.id):
                    eps.append((season.number, ep))
        perms = frozenset(rbac.PERMISSIONS) if ctx.is_owner else ctx.perms
        allowed = [s for s in CONTENT_STATUSES if rbac.can_transition(perms, c.status, s, c.content_type)]
        return render(request, "content_form.html", ctx, c=c, genres=await catalog.list_genres(session), types=CONTENT_TYPES,
                      selected=[g.id for g in c.genres], eps=eps, allowed=allowed,
                      can_edit=content_admin._can_touch(ctx, c, "edit"), can_delete=content_admin._can_touch(ctx, c, "delete"))

    @app.post("/content/bulk")
    async def content_bulk(request: Request, ctx=Depends(need("content.bulk")), session=Depends(get_session)):
        f = await form(request)
        ids = ints(f.getlist("ids"))
        action, value = str(f.get("action", "")), str(f.get("value", ""))
        if not ids or action not in ("status", "type", "genre_add"):
            flash(request, "Kontent va amalni tanlang", "err")
            return back("/content")
        ok, failed = await content_admin.bulk_update(session, ctx, ids, action, value, "web")
        await session.commit()
        flash(request, f"Yangilandi: {ok}, bajarilmadi: {failed}", "ok" if not failed else "err")
        return back("/content")

    @app.post("/content/{cid}")
    async def content_update(cid: int, request: Request, ctx=Depends(need("content.edit", "content.submit")), session=Depends(get_session)):
        f = await form(request)
        c = await session.get(Content, cid)
        if c is None:
            raise HTTPException(404)
        ok, msg = await content_admin.update_content(session, ctx, c, _fields(f), ints(f.getlist("genres")), source="web")
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back(f"/content/{cid}")

    @app.post("/content/{cid}/status")
    async def content_status(cid: int, request: Request, ctx=Depends(need()), session=Depends(get_session)):
        f = await form(request)
        c = await session.get(Content, cid)
        if c is None:
            raise HTTPException(404)
        ok, msg = await content_admin.change_status(session, ctx, c, str(f.get("status", "")), "web")
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back(f"/content/{cid}")

    @app.post("/content/{cid}/delete")
    async def content_delete(cid: int, request: Request, ctx=Depends(need("content.delete")), session=Depends(get_session)):
        await form(request)
        c = await session.get(Content, cid)
        if c is None:
            raise HTTPException(404)
        ok, msg = await content_admin.delete_content(session, ctx, c, "web")
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back("/content" if ok else f"/content/{cid}")

    @app.post("/content/{cid}/media")
    async def content_media(cid: int, request: Request, ctx=Depends(need("content.edit", "content.submit")), session=Depends(get_session)):
        f = await form(request)
        c = await session.get(Content, cid)
        if c is None or not content_admin._can_touch(ctx, c, "edit"):
            raise HTTPException(403)
        quality = str(f.get("quality", ""))
        if str(f.get("remove", "")) == "1":
            media = dict(c.media or {})
            media.pop(quality, None)
            c.media = media
        elif quality in ("480p", "720p", "1080p", "4K"):
            fid, url = str(f.get("file_id", "")).strip() or None, str(f.get("url", "")).strip() or None
            if not (fid or url):
                flash(request, "file_id yoki havola kerak", "err")
                return back(f"/content/{cid}")
            await content_admin.set_media(session, c, quality, fid, str(f.get("type", "video")), url)
        await log_action(session, ctx, "content.media", c.code, quality, "web")
        await session.commit()
        flash(request, "Media yangilandi")
        return back(f"/content/{cid}")

    @app.post("/content/{cid}/episodes")
    async def episode_add(cid: int, request: Request, ctx=Depends(need("content.edit", "content.submit")), session=Depends(get_session)):
        f = await form(request)
        c = await session.get(Content, cid)
        if c is None:
            raise HTTPException(404)
        season = int(f.get("season") or 1)
        number = int(f["number"]) if str(f.get("number", "")).isdigit() else None
        fid, url = str(f.get("file_id", "")).strip() or None, str(f.get("url", "")).strip() or None
        quality = str(f.get("quality", "720p"))
        if not (fid or url) or quality not in ("480p", "720p", "1080p", "4K"):
            flash(request, "file_id yoki havola va sifat kerak", "err")
            return back(f"/content/{cid}")
        ep, msg = await content_admin.add_episode(session, ctx, c, season, number, str(f.get("title", "")).strip() or None, quality,
                                                  fid, str(f.get("type", "video")), url, "web")
        await session.commit()
        flash(request, "Qism saqlandi" if ep else msg, "ok" if ep else "err")
        return back(f"/content/{cid}")

    @app.post("/content/{cid}/episodes/{eid}/delete")
    async def episode_delete(cid: int, eid: int, request: Request, ctx=Depends(need("content.edit")), session=Depends(get_session)):
        await form(request)
        c = await session.get(Content, cid)
        if c is None:
            raise HTTPException(404)
        ok, msg = await content_admin.delete_episode(session, ctx, c, eid)
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back(f"/content/{cid}")

    # ------------------------------------------------------------ foydalanuvchilar
    @app.get("/users")
    async def users_page(request: Request, ctx=Depends(need("users.view")), session=Depends(get_session)):
        q = request.query_params.get("q", "")
        users, total = await search_users(session, q, page_of(request), PER_PAGE)
        return render(request, "users.html", ctx, users=users, total=total, q=q, page=page_of(request), pages=paginate_count(total, PER_PAGE))

    @app.post("/users/{tg}/{action}")
    async def user_block(tg: int, action: str, request: Request, ctx=Depends(need("users.block")), session=Depends(get_session)):
        await form(request)
        if action not in ("block", "unblock"):
            raise HTTPException(404)
        target = await get_admin_ctx(session, tg)
        if target is not None and not rbac.can_manage_admin(ctx.level, target.level, target.is_owner):
            flash(request, "Bu adminni bloklash huquqingiz yo'q", "err")
            return back("/users")
        user = await set_blocked(session, tg, action == "block", "web panel")
        await log_action(session, ctx, f"user.{action}", tg, source="web")
        await session.commit()
        flash(request, "Bajarildi" if user else "Foydalanuvchi topilmadi", "ok" if user else "err")
        return back("/users")

    # ------------------------------------------------------------ adminlar va rollar
    @app.get("/admins")
    async def admins_page(request: Request, ctx=Depends(need("admins.manage")), session=Depends(get_session)):
        roles = [r for r in await list_roles(session) if rbac.can_grant_role(ctx.level, r.level, r.name == rbac.OWNER_ROLE)]
        return render(request, "admins.html", ctx, admins=await list_admins(session), roles=roles, can_manage=rbac.can_manage_admin)

    @app.post("/admins")
    async def admin_add(request: Request, ctx=Depends(need("admins.manage")), session=Depends(get_session)):
        f = await form(request)
        tg = str(f.get("telegram_id", "")).strip()
        if not tg.isdigit() or not str(f.get("role_id", "")).isdigit():
            flash(request, "Telegram ID va rol kerak", "err")
            return back("/admins")
        ok, msg = await assign_admin(session, ctx, int(tg), int(f["role_id"]), str(f.get("name", "")).strip(), "web")
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back("/admins")

    @app.post("/admins/{aid}/web")
    async def admin_web_login(aid: int, request: Request, ctx=Depends(need("admins.manage")), session=Depends(get_session)):
        f = await form(request)
        target = await session.get(Admin, aid)
        if target is None or not rbac.can_manage_admin(ctx.level, target.role.level, target.role.name == rbac.OWNER_ROLE):
            flash(request, "Ruxsat yo'q", "err")
            return back("/admins")
        username, password = str(f.get("web_username", "")).strip(), str(f.get("web_password", ""))
        if len(password) < 8 or not username:
            flash(request, "Login kerak, parol kamida 8 belgi", "err")
            return back("/admins")
        taken = (await session.execute(select(Admin.id).where(Admin.web_username == username, Admin.id != aid))).first()
        if taken or safe_equals(username, settings.web_username):
            flash(request, "Bu login band", "err")
            return back("/admins")
        target.web_username, target.web_password_hash = username, hash_password(password)
        await log_action(session, ctx, "admin.web_login", target.telegram_id, source="web")
        await session.commit()
        flash(request, "Web login saqlandi")
        return back("/admins")

    @app.post("/admins/{aid}/delete")
    async def admin_delete(aid: int, request: Request, ctx=Depends(need("admins.manage")), session=Depends(get_session)):
        await form(request)
        target = await session.get(Admin, aid)
        if target is None:
            raise HTTPException(404)
        ok, msg = await remove_admin(session, ctx, target.telegram_id, "web")
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back("/admins")

    @app.get("/roles")
    async def roles_page(request: Request, ctx=Depends(need("roles.manage")), session=Depends(get_session)):
        return render(request, "roles.html", ctx, roles=await list_roles(session), perms=rbac.PERMISSIONS)

    @app.post("/roles")
    async def role_save(request: Request, ctx=Depends(need("roles.manage")), session=Depends(get_session)):
        f = await form(request)
        rid = int(f["role_id"]) if str(f.get("role_id", "")).isdigit() else None
        level = int(f["level"]) if str(f.get("level", "")).isdigit() else 0
        ok, msg = await save_role(session, ctx, rid, str(f.get("name", "")), str(f.get("title", "")), level, f.getlist("perms"))
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back("/roles")

    @app.post("/roles/{rid}/delete")
    async def role_delete(rid: int, request: Request, ctx=Depends(need("roles.manage")), session=Depends(get_session)):
        await form(request)
        ok, msg = await delete_role(session, ctx, rid)
        await session.commit()
        flash(request, msg, "ok" if ok else "err")
        return back("/roles")

    # ------------------------------------------------------------ majburiy obuna / janrlar
    @app.get("/channels")
    async def channels_page(request: Request, ctx=Depends(need("channels.manage")), session=Depends(get_session)):
        chans = (await session.execute(select(SubscriptionChannel).order_by(SubscriptionChannel.id))).scalars().all()
        return render(request, "channels.html", ctx, channels=chans, required=await cfg.get_bool(session, "subscription_required"))

    @app.post("/channels")
    async def channel_add(request: Request, ctx=Depends(need("channels.manage")), session=Depends(get_session)):
        f = await form(request)
        raw_id = str(f.get("chat_id", "")).strip()
        title = str(f.get("title", "")).strip()
        if not title or not raw_id.lstrip("-").isdigit():
            flash(request, "Nom va raqamli Telegram ID (-100...) kerak", "err")
            return back("/channels")
        if (await session.execute(select(SubscriptionChannel.id).where(SubscriptionChannel.chat_id == int(raw_id)))).first():
            flash(request, "Bu kanal allaqachon qo'shilgan", "err")
            return back("/channels")
        username = str(f.get("username", "")).strip().lstrip("@") or None
        invite = str(f.get("invite_url", "")).strip() or None
        if invite and not invite.startswith("https://t.me/"):
            flash(request, "Havola https://t.me/ bilan boshlanishi kerak", "err")
            return back("/channels")
        session.add(SubscriptionChannel(title=title[:200], username=username, chat_id=int(raw_id), invite_url=invite))
        await log_action(session, ctx, "channel.add", raw_id, title, "web")
        await session.commit()
        flash(request, "Kanal qo'shildi. Bot kanalda ADMIN bo'lishi shart!")
        return back("/channels")

    @app.post("/channels/global")
    async def channel_global(request: Request, ctx=Depends(need("channels.manage")), session=Depends(get_session)):
        await form(request)
        cur = await cfg.get_bool(session, "subscription_required")
        await cfg.set_setting(session, "subscription_required", "false" if cur else "true")
        await log_action(session, ctx, "settings.subscription", "off" if cur else "on", source="web")
        await session.commit()
        return back("/channels")

    @app.post("/channels/{cid}/{action}")
    async def channel_action(cid: int, action: str, request: Request, ctx=Depends(need("channels.manage")), session=Depends(get_session)):
        f = await form(request)
        ch = await session.get(SubscriptionChannel, cid)
        if ch is None or action not in ("toggle", "delete", "edit"):
            raise HTTPException(404)
        if action == "toggle":
            ch.is_active = not ch.is_active
        elif action == "delete":
            await session.delete(ch)
        else:
            ch.title = str(f.get("title", ch.title)).strip()[:200] or ch.title
            ch.username = str(f.get("username", "")).strip().lstrip("@") or None
            invite = str(f.get("invite_url", "")).strip()
            ch.invite_url = invite if invite.startswith("https://t.me/") else None
        await log_action(session, ctx, f"channel.{action}", ch.chat_id, ch.title, "web")
        await session.commit()
        return back("/channels")

    @app.get("/genres")
    async def genres_page(request: Request, ctx=Depends(need("genres.manage")), session=Depends(get_session)):
        return render(request, "genres.html", ctx, genres=await catalog.list_genres(session))

    @app.post("/genres")
    async def genre_add(request: Request, ctx=Depends(need("genres.manage")), session=Depends(get_session)):
        f = await form(request)
        name = str(f.get("name", "")).strip()[:60]
        if name and not (await session.execute(select(Genre.id).where(Genre.name == name))).first():
            session.add(Genre(name=name))
            await log_action(session, ctx, "genre.add", name, source="web")
            await session.commit()
        else:
            flash(request, "Nom bo'sh yoki janr mavjud", "err")
        return back("/genres")

    @app.post("/genres/{gid}/{action}")
    async def genre_action(gid: int, action: str, request: Request, ctx=Depends(need("genres.manage")), session=Depends(get_session)):
        f = await form(request)
        g = await session.get(Genre, gid)
        if g is None or action not in ("rename", "delete"):
            raise HTTPException(404)
        if action == "delete":
            await session.delete(g)
        else:
            new = str(f.get("name", "")).strip()[:60]
            if new:
                g.name = new
        await log_action(session, ctx, f"genre.{action}", g.name, source="web")
        try:
            await session.commit()
        except Exception:
            await session.rollback()
            flash(request, "Saqlab bo'lmadi (nom takrorlangan bo'lishi mumkin)", "err")
        return back("/genres")

    # ------------------------------------------------------------ xabar tarqatish / shikoyatlar
    @app.get("/broadcast")
    async def broadcast_page(request: Request, ctx=Depends(need("broadcast.send")), session=Depends(get_session)):
        from services.broadcast import audience_count
        camps = (await session.execute(select(BroadcastCampaign).order_by(BroadcastCampaign.id.desc()).limit(20))).scalars().all()
        return render(request, "broadcast.html", ctx, camps=camps, audience=await audience_count(session))

    @app.post("/broadcast")
    async def broadcast_create(request: Request, ctx=Depends(need("broadcast.send")), session=Depends(get_session)):
        f = await form(request)
        kind = str(f.get("kind", "text"))
        text, fid = str(f.get("text", "")).strip(), str(f.get("file_id", "")).strip() or None
        btn_t, btn_u = str(f.get("button_text", "")).strip() or None, str(f.get("button_url", "")).strip() or None
        if kind not in ("text", "photo", "video") or (kind == "text" and not text) or (kind != "text" and not fid):
            flash(request, "Xabar matni (yoki rasm/video file_id) kerak", "err")
            return back("/broadcast")
        if str(f.get("confirm", "")) != "yes":
            flash(request, "Yuborishni tasdiqlang", "err")
            return back("/broadcast")
        if (btn_t or btn_u) and not (btn_t and btn_u and btn_u.startswith(("http://", "https://"))):
            flash(request, "Tugma uchun matn va https:// havola kerak", "err")
            return back("/broadcast")
        camp = BroadcastCampaign(kind=kind, text=text, media_file_id=fid, button_text=btn_t, button_url=btn_u, status="queued",
                                 created_by=ctx.telegram_id or None)
        session.add(camp)
        await session.flush()
        await log_action(session, ctx, "broadcast.create", camp.id, kind, "web")
        await session.commit()
        flash(request, f"Kampaniya #{camp.id} navbatga qo'yildi (bot jarayoni yuboradi)")
        return back("/broadcast")

    @app.post("/broadcast/{cid}/cancel")
    async def broadcast_cancel(cid: int, request: Request, ctx=Depends(need("broadcast.send")), session=Depends(get_session)):
        await form(request)
        camp = await session.get(BroadcastCampaign, cid)
        if camp and camp.status in ("queued", "running"):
            camp.status, camp.finished_at = "canceled", utcnow()
            await log_action(session, ctx, "broadcast.cancel", cid, source="web")
            await session.commit()
        return back("/broadcast")

    @app.get("/reports")
    async def reports_page(request: Request, ctx=Depends(need("reports.manage")), session=Depends(get_session)):
        rows = (await session.execute(select(Report, Content.title, Content.code, User.first_name, User.telegram_id).join(
            User, User.id == Report.user_id).outerjoin(Content, Content.id == Report.content_id).order_by(
            (Report.status == "open").desc(), Report.id.desc()).limit(100))).all()
        return render(request, "reports.html", ctx, rows=rows)

    @app.post("/reports/{rid}/{action}")
    async def report_action(rid: int, action: str, request: Request, ctx=Depends(need("reports.manage")), session=Depends(get_session)):
        await form(request)
        rep = await session.get(Report, rid)
        if rep is None or action not in ("resolve", "reject"):
            raise HTTPException(404)
        rep.status = "resolved" if action == "resolve" else "rejected"
        rep.handled_by, rep.resolved_at = ctx.telegram_id or None, utcnow()
        await log_action(session, ctx, f"report.{action}", rid, source="web")
        await session.commit()
        return back("/reports")

    # ------------------------------------------------------------ sozlamalar / log / backup / monitoring
    @app.get("/settings")
    async def settings_page(request: Request, ctx=Depends(need("settings.manage")), session=Depends(get_session)):
        return render(request, "settings.html", ctx, s=await cfg.all_settings(session))

    @app.post("/settings")
    async def settings_save(request: Request, ctx=Depends(need("settings.manage")), session=Depends(get_session)):
        f = await form(request)
        for key in ("subscription_required", "notify_new_content"):
            await cfg.set_setting(session, key, "true" if f.get(key) == "on" else "false")
        await log_action(session, ctx, "settings.save", "web", source="web")
        await session.commit()
        flash(request, "Sozlamalar saqlandi")
        return back("/settings")

    @app.get("/logs")
    async def logs_page(request: Request, ctx=Depends(need("logs.view")), session=Depends(get_session)):
        total = (await session.execute(select(func.count()).select_from(AdminLog))).scalar_one()
        page = clamp_page(page_of(request), total, PER_PAGE)
        rows = (await session.execute(select(AdminLog).order_by(AdminLog.id.desc()).limit(PER_PAGE).offset((page - 1) * PER_PAGE))).scalars().all()
        return render(request, "logs.html", ctx, rows=rows, page=page, pages=paginate_count(total, PER_PAGE))

    @app.get("/backup")
    async def backup_page(request: Request, ctx=Depends(need("backup.manage")), session=Depends(get_session)):
        return render(request, "backup.html", ctx, runs=await backup_service.last_runs(session, 20), s=settings)

    @app.post("/backup/run")
    async def backup_run(request: Request, ctx=Depends(need("backup.manage")), session=Depends(get_session)):
        await form(request)
        task = asyncio.create_task(backup_service.run_backup(settings, None))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
        await log_action(session, ctx, "backup.run", "manual", source="web")
        await session.commit()
        flash(request, "Backup boshlandi. Natijani bir ozdan keyin sahifani yangilab ko'ring.")
        return back("/backup")

    @app.get("/monitoring")
    async def monitoring_page(request: Request, ctx=Depends(need("monitoring.view")), session=Depends(get_session)):
        info = await monitoring.collect(session)
        diag = await content_admin.diagnostics(session) if info.get("db") else {}
        return render(request, "monitoring.html", ctx, m=info, diag=diag)

    return app
