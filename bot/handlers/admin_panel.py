"""Telegram ichidagi admin paneli: /admin menyusi, ro'yxatlar, kartalar, sozlamalar, tarqatish."""
from __future__ import annotations

import asyncio
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select

from app.config import Settings
from app.utils import esc, paginate_count, utcnow
from bot.callbacks import AdmCB
from bot.filters import IsAdmin
from bot.handlers import admin_flows as flows
from bot.helpers import fmt_dt, render
from bot.states import AdminFlow
from database.models import (
    Admin, AdminLog, BroadcastCampaign, Content, Genre, Report, Role, SubscriptionChannel, User,
)
from services import backup as backup_service
from services import broadcast, catalog, content_admin, monitoring, rbac, stats, subscription
from services import settings_service as cfg
from services.admin_service import (
    OWNER_IDS, AdminCtx, assign_admin, get_admin_ctx, list_admins, list_roles, log_action, remove_admin,
)
from services.rbac import STATUS_LABELS, can_manage_admin, can_transition
from services.users import profile_stats, search_users, set_blocked

log = logging.getLogger(__name__)
router = Router(name="admin_panel")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
PER_PAGE = 8

PERM_FOR = {
    "st": "stats.view", "us": "users.view", "ui": "users.view", "ub": "users.block", "uu": "users.block",
    "rl": "reports.manage", "rr": "reports.manage",
    "ch": "channels.manage", "chi": "channels.manage", "chv": "channels.manage", "chd": "channels.manage",
    "chdy": "channels.manage", "cha": "channels.manage", "cht": "channels.manage",
    "gn": "genres.manage", "gnd": "genres.manage", "gna": "genres.manage",
    "bc": "broadcast.send", "bcl": "broadcast.send", "bcw": "broadcast.send", "bcy": "broadcast.send",
    "bcx": "broadcast.send", "bcc": "broadcast.send",
    "ad": "admins.manage", "adi": "admins.manage", "ada": "admins.manage", "adr": "admins.manage",
    "adx": "admins.manage", "adxy": "admins.manage",
    "rv": "roles.manage", "se": "settings.manage", "sett": "settings.manage", "lg": "logs.view",
    "bk": "backup.manage", "bkr": "backup.manage", "mn": "monitoring.view", "dg": "monitoring.view",
}


def btn(text: str, **kw) -> IB:
    return IB(text=text, callback_data=AdmCB(**kw).pack())


def home_btn() -> list[IB]:
    return [btn("🏠 Admin menyu", a="home")]


def panel_kb(admin: AdminCtx) -> IM:
    rows: list[list[IB]] = []
    pair = []

    def add(label, action, *perms):
        if any(admin.has(p) for p in perms):
            pair.append(btn(label, a=action))
            if len(pair) == 2:
                rows.append(pair[:])
                pair.clear()

    add("📊 Statistika", "st", "stats.view")
    add("➕ Kontent qo'shish", "ca", "content.create", "content.submit")
    add("🎞 Qism qo'shish", "ea", "content.edit")
    add("📋 Kontentlar", "cl", "content.view_all", "content.submit")
    add("👥 Foydalanuvchilar", "us", "users.view")
    add("🚨 Shikoyatlar", "rl", "reports.manage")
    add("📢 Majburiy obuna", "ch", "channels.manage")
    add("🎭 Janrlar", "gn", "genres.manage")
    add("📣 Xabar tarqatish", "bc", "broadcast.send")
    add("👮 Adminlar", "ad", "admins.manage")
    add("🔐 Rollar", "rv", "roles.manage")
    add("⚙️ Sozlamalar", "se", "settings.manage")
    add("📝 Audit loglar", "lg", "logs.view")
    add("💾 Backup", "bk", "backup.manage")
    add("🚨 Monitoring", "mn", "monitoring.view")
    add("🛠 Diagnostika", "dg", "monitoring.view")
    if pair:
        rows.append(pair)
    return IM(inline_keyboard=rows)


async def show_panel(event, admin: AdminCtx) -> None:
    await render(event, f"👑 <b>Admin panel</b>\nRolingiz: {esc(admin.role_title)}\n\nBo'limni tanlang:", panel_kb(admin))


@router.message(Command("admin", "panel"))
async def cmd_admin(message: Message, state: FSMContext, admin: AdminCtx):
    await state.clear()
    await show_panel(message, admin)


# ---------------------------------------------------------------- kontent ro'yxati va kartasi
def can_view_card(admin: AdminCtx, c: Content) -> bool:
    if not admin.is_owner and not rbac.can_access_type(admin.perms, c.content_type):
        return False
    return admin.has("content.view_all") or (admin.has("content.submit") and c.created_by == admin.telegram_id)


async def content_list(cb: CallbackQuery, session, admin: AdminCtx, status: str, page: int) -> None:
    status = "" if status == "all" else status
    items, total = await content_admin.admin_list(session, admin, status=status, page=page, per_page=PER_PAGE)
    pages = paginate_count(total, PER_PAGE)
    rows = [[btn(f"{STATUS_LABELS[c.status][:2]} #{c.code} {c.title}"[:60], a="ci", id=c.id)] for c in items]
    nav = []
    if page > 1:
        nav.append(btn("⬅️", a="cl", v=status or "all", p=page - 1))
    nav.append(btn(f"{page}/{pages}", a="noop"))
    if page < pages:
        nav.append(btn("➡️", a="cl", v=status or "all", p=page + 1))
    rows.append(nav)
    rows.append([btn("⏳ Kutilayotgan", a="cl", v="pending"), btn("📋 Hammasi", a="cl", v="all")])
    rows.append([btn("📝 Qoralama", a="cl", v="draft"), btn("📦 Arxiv", a="cl", v="archived")])
    rows.append(home_btn())
    title = STATUS_LABELS.get(status, "📋 Hammasi")
    await render(cb, f"📋 <b>Kontentlar</b> — {title}\nJami: {total}", IM(inline_keyboard=rows))


async def card(cb, session, admin: AdminCtx, c: Content) -> None:
    perms = flows.eff_perms(admin)
    seasons, eps = await catalog.episode_counts(session, c.id)
    lines = [f"🆔 <b>#{c.code}</b> • {flows.TYPE_LABEL.get(c.content_type, c.content_type)} • {STATUS_LABELS[c.status]}",
             f"🎬 <b>{esc(c.title)}</b>" + (f" / {esc(c.original_title)}" if c.original_title else ""),
             f"🎭 {esc(', '.join(g.name for g in c.genres)) or '—'}   📅 {c.year or '—'}   🌍 {esc(c.country) or '—'}",
             f"👁 {c.views_count}   📥 {c.downloads_count}   🖼 poster: {'bor' if c.poster_file_id else 'yo‘q'}"]
    if c.content_type in ("movie", "cartoon"):
        lines.append(f"🎞 Sifatlar: {', '.join(c.qualities) or '—'}")
    else:
        lines.append(f"📺 Mavsumlar: {seasons}, qismlar: {eps}")
    if c.media_broken:
        lines.append("⚠️ Media yuborishda xatolik qayd etilgan — faylni qayta yuklang")
    rows = []
    row = []
    for st, label in (("published", "✅ Tasdiqlash/Nashr"), ("rejected", "❌ Rad etish"), ("pending", "⏳ Tasdiqlashga"),
                      ("archived", "📦 Arxivlash"), ("draft", "♻️ Qoralamaga")):
        if can_transition(perms, c.status, st, c.content_type):
            row.append(btn(label, a="cs", id=c.id, v=st))
            if len(row) == 2:
                rows.append(row)
                row = []
    if row:
        rows.append(row)
    if content_admin._can_touch(admin, c, "edit"):
        rows.append([btn("✏️ Tahrirlash", a="ef", id=c.id), btn("🖼 Poster", a="epo", id=c.id)])
        rows.append([btn("🎞 Media", a="emd", id=c.id)] if c.content_type in ("movie", "cartoon")
                    else [btn("➕ Qism qo'shish", a="ea", id=c.id)])
    if content_admin._can_touch(admin, c, "delete"):
        rows.append([btn("🗑 O'chirish", a="cd", id=c.id)])
    rows.append([btn("⬅️ Ro'yxat", a="cl", v="all"), *home_btn()])
    await render(cb, "\n".join(lines), IM(inline_keyboard=rows), c.poster_file_id)


# ---------------------------------------------------------------- asosiy callback dispatcher
@router.callback_query(AdmCB.filter())
async def admin_cb(cb: CallbackQuery, callback_data: AdmCB, state: FSMContext, session, admin: AdminCtx, settings: Settings):
    a, i, v, p = callback_data.a, callback_data.id, callback_data.v, callback_data.p
    perm = PERM_FOR.get(a)
    if perm and not admin.has(perm):
        await cb.answer("⛔ Ruxsat yo'q", show_alert=True)
        return
    bot = cb.bot
    if a == "noop":
        await cb.answer()
    elif a == "home":
        await cb.answer()
        await state.clear()
        await show_panel(cb, admin)
    # --- statistika
    elif a == "st":
        await cb.answer()
        d = await stats.dashboard(session, settings.timezone)
        top = "\n".join(f"  {n}. {esc(x['title'])} — 👁{x['views']} 📥{x['downloads']}" for n, x in enumerate(d["top_content"], 1)) or "  —"
        text = (f"📊 <b>Statistika</b>\n\n👥 Foydalanuvchilar: <b>{d['users_total']}</b> (bugun +{d['users_today']}, hafta +{d['users_week']}, oy +{d['users_month']})\n"
                f"🟢 Faol: 24 soat {d['active_24h']}, 7 kun {d['active_7d']}\n🚫 Bloklangan: {d['blocked']}\n\n"
                f"🎬 Kontent: <b>{d['contents_total']}</b> (kino {d['movies']}, anime {d['anime']})\n⏳ Kutilayotgan: {d['pending']}\n"
                f"👁 Ko'rishlar: {d['views_total']}   📥 Yuklashlar: {d['downloads_total']}\n🚨 Ochiq shikoyatlar: {d['open_reports']}\n\n🔥 Top 5:\n{top}")
        await render(cb, text, IM(inline_keyboard=[home_btn()]))
    # --- kontent
    elif a == "ca":
        await cb.answer()
        await flows.start_add_content(cb.message, state, session, admin)
    elif a == "ea":
        await cb.answer()
        content = await session.get(Content, i) if i else None
        if content is not None and not can_view_card(admin, content):
            await cb.answer("⛔ Ruxsat yo'q", show_alert=True)
            return
        await flows.start_add_episode(cb.message, state, session, admin, content)
    elif a == "cl":
        await cb.answer()
        if not (admin.has("content.view_all") or admin.has("content.submit")):
            await cb.message.answer("⛔ Ruxsat yo'q")
            return
        await content_list(cb, session, admin, v or ("pending" if admin.has("content.approve") else "all"), p)
    elif a in ("ci", "cs", "cd", "cdy", "ef", "efs", "epo", "emd"):
        content = await session.get(Content, i)
        if content is None or not can_view_card(admin, content):
            await cb.answer("⛔ Topilmadi yoki ruxsat yo'q", show_alert=True)
            return
        await cb.answer()
        if a == "ci":
            await state.clear()
            await card(cb, session, admin, content)
        elif a == "cs":
            ok, msg = await content_admin.change_status(session, admin, content, v)
            await cb.answer(("✅ " if ok else "⛔ ") + msg, show_alert=not ok)
            await card(cb, session, admin, content)
        elif a == "cd":
            await render(cb, f"🗑 <b>#{content.code} {esc(content.title)}</b> butunlay o'chiriladi (qismlar, tarix, baholar bilan). Davom etasizmi?",
                         IM(inline_keyboard=[[btn("✅ Ha, o'chirish", a="cdy", id=i), btn("❌ Yo'q", a="ci", id=i)]]))
        elif a == "cdy":
            ok, msg = await content_admin.delete_content(session, admin, content)
            await render(cb, ("✅ " if ok else "⛔ ") + msg, IM(inline_keyboard=[[btn("⬅️ Ro'yxat", a="cl", v="all")]]))
        elif a == "ef":
            rows = [[btn(label, a="efs", id=i, v=key)] for key, label in flows.EDIT_FIELDS.items()]
            rows.append([btn("⬅️ Orqaga", a="ci", id=i)])
            await render(cb, "✏️ Qaysi maydonni tahrirlaymiz?", IM(inline_keyboard=rows))
        elif a == "efs" and v in flows.EDIT_FIELDS:
            if not content_admin._can_touch(admin, content, "edit"):
                await cb.message.answer("⛔ Ruxsat yo'q")
                return
            await flows.start_edit_value(cb.message, state, i, v)
        elif a in ("epo", "emd"):
            if not content_admin._can_touch(admin, content, "edit"):
                await cb.message.answer("⛔ Ruxsat yo'q")
                return
            await (flows.start_poster_edit if a == "epo" else flows.start_media_edit)(cb.message, state, i)
    # --- foydalanuvchilar
    elif a == "us":
        await cb.answer()
        await state.set_state(AdminFlow.user_search)
        await cb.message.answer("🔎 Foydalanuvchi <b>Telegram ID</b>, username yoki ismini yuboring:")
    elif a in ("ui", "ub", "uu"):
        target = (await session.execute(select(User).where(User.telegram_id == i))).scalar_one_or_none()
        if target is None:
            await cb.answer("Topilmadi", show_alert=True)
            return
        if a in ("ub", "uu"):
            t_admin = await get_admin_ctx(session, target.telegram_id)
            if t_admin is not None and not can_manage_admin(admin.level, t_admin.level, t_admin.is_owner):
                await cb.answer("⛔ Bu adminni bloklay olmaysiz", show_alert=True)
                return
            await set_blocked(session, target.telegram_id, a == "ub", "admin tomonidan")
            await log_action(session, admin, "user.block" if a == "ub" else "user.unblock", target.telegram_id)
            await cb.answer("✅ Bajarildi")
        else:
            await cb.answer()
        st = await profile_stats(session, target.id)
        text = (f"👤 <b>{esc(target.full_name)}</b>\n🆔 <code>{target.telegram_id}</code> • @{esc(target.username) if target.username else '—'}\n"
                f"📅 Ro'yxatdan: {fmt_dt(target.created_at)}\n🚦 Holat: {'🚫 bloklangan' if target.is_blocked else '🟢 faol'}\n"
                f"👁 {st['views']}   📥 {st['downloads']}   ❤️ {st['favorites']}")
        action = btn("✅ Blokdan chiqarish", a="uu", id=target.telegram_id) if target.is_blocked else btn("🚫 Bloklash", a="ub", id=target.telegram_id)
        rows = [[action]] if admin.has("users.block") else []
        await render(cb, text, IM(inline_keyboard=rows + [home_btn()]))
    # --- shikoyatlar
    elif a == "rl":
        await cb.answer()
        rows_db = (await session.execute(select(Report, Content.title, Content.code, User.first_name).join(
            User, User.id == Report.user_id).outerjoin(Content, Content.id == Report.content_id).where(
            Report.status == "open").order_by(Report.id).limit(8))).all()
        if not rows_db:
            await render(cb, "✅ Ochiq shikoyatlar yo'q", IM(inline_keyboard=[home_btn()]))
            return
        text = "🚨 <b>Ochiq shikoyatlar</b>\n\n" + "\n\n".join(
            f"#{r.id} • {esc(title) if title else '—'} (#{code}) \n📌 {esc(r.reason)} — {esc(name)}" for r, title, code, name in rows_db)
        rows = [[btn(f"✅ #{r.id} hal qilindi", a="rr", id=r.id)] for r, *_ in rows_db]
        await render(cb, text, IM(inline_keyboard=rows + [home_btn()]))
    elif a == "rr":
        rep = await session.get(Report, i)
        if rep and rep.status == "open":
            rep.status, rep.handled_by, rep.resolved_at = "resolved", admin.telegram_id, utcnow()
            await log_action(session, admin, "report.resolve", i)
        await cb.answer("✅ Hal qilindi")
        await render(cb, "✅ Hal qilindi", IM(inline_keyboard=[[btn("🚨 Shikoyatlar", a="rl")], home_btn()]))
    # --- majburiy obuna
    elif a in ("ch", "cht"):
        if a == "cht":
            cur = await cfg.get_bool(session, "subscription_required")
            await cfg.set_setting(session, "subscription_required", "false" if cur else "true")
            await log_action(session, admin, "settings.subscription", "off" if cur else "on")
        await cb.answer()
        channels = list((await session.execute(select(SubscriptionChannel).order_by(SubscriptionChannel.id))).scalars())
        on = await cfg.get_bool(session, "subscription_required")
        lines = [f"📢 <b>Majburiy obuna</b>: {'✅ yoqilgan' if on else '❌ o‘chirilgan'}\n"]
        for ch in channels:
            lines.append(f"{'🟢' if ch.is_active else '⚪️'} {esc(ch.title)} {('@' + ch.username) if ch.username else ''}" + (f"\n   ⚠️ {esc(ch.last_error)}" if ch.last_error else ""))
        rows = [[btn(f"{'🟢' if ch.is_active else '⚪️'} {ch.title}"[:50], a="chi", id=ch.id)] for ch in channels]
        rows.append([btn("➕ Kanal qo'shish", a="cha"), btn("🔀 Yoqish/o'chirish", a="cht")])
        rows.append(home_btn())
        await render(cb, "\n".join(lines), IM(inline_keyboard=rows))
    elif a in ("chi", "chv", "chd", "chdy"):
        ch = await session.get(SubscriptionChannel, i)
        if ch is None:
            await cb.answer("Topilmadi", show_alert=True)
            return
        await cb.answer()
        if a == "chv":
            ch.is_active = not ch.is_active
            await log_action(session, admin, "channel.toggle", ch.chat_id, str(ch.is_active))
        elif a == "chdy":
            await session.delete(ch)
            await log_action(session, admin, "channel.delete", ch.chat_id, ch.title)
            await render(cb, "🗑 Kanal o'chirildi", IM(inline_keyboard=[[btn("📢 Kanallar", a="ch")], home_btn()]))
            return
        if a == "chd":
            await render(cb, f"🗑 «{esc(ch.title)}» kanalini o'chiramizmi?", IM(inline_keyboard=[[btn("✅ Ha", a="chdy", id=i), btn("❌ Yo'q", a="chi", id=i)]]))
            return
        text = (f"📢 <b>{esc(ch.title)}</b>\n🔗 {('@' + ch.username) if ch.username else esc(ch.invite_url) or '—'}\n🆔 <code>{ch.chat_id}</code>\n"
                f"Holat: {'🟢 faol' if ch.is_active else '⚪️ nofaol'}" + (f"\n⚠️ {esc(ch.last_error)}" if ch.last_error else ""))
        await render(cb, text, IM(inline_keyboard=[[btn("🔀 Faol/nofaol", a="chv", id=i), btn("🗑 O'chirish", a="chd", id=i)],
                                                   [btn("⬅️ Kanallar", a="ch")]]))
    elif a == "cha":
        await cb.answer()
        await state.set_state(AdminFlow.channel_add)
        await cb.message.answer("📢 Kanal <b>@username</b> yoki <b>ID</b> (-100...) yuboring, yoki kanaldan xabar forward qiling.\n"
                                "❗ Bot kanalda <b>admin</b> bo'lishi shart.")
    # --- janrlar
    elif a in ("gn", "gnd"):
        if a == "gnd":
            g = await session.get(Genre, i)
            if g:
                await session.delete(g)
                await log_action(session, admin, "genre.delete", g.name)
        await cb.answer()
        genres = await catalog.list_genres(session)
        rows = [[btn(f"🗑 {g.name}", a="gnd", id=g.id)] for g in genres]
        rows.append([btn("➕ Janr qo'shish", a="gna")])
        rows.append(home_btn())
        await render(cb, "🎭 <b>Janrlar</b> (o'chirish uchun bosing):", IM(inline_keyboard=rows))
    elif a == "gna":
        await cb.answer()
        await state.set_state(AdminFlow.genre_add)
        await cb.message.answer("🎭 Yangi janr nomini yuboring:")
    # --- xabar tarqatish
    elif a in ("bc", "bcl", "bcc"):
        if a == "bcc":
            camp = await session.get(BroadcastCampaign, i)
            if camp and camp.status in ("queued", "running"):
                camp.status, camp.finished_at = "canceled", utcnow()
                await log_action(session, admin, "broadcast.cancel", i)
        await cb.answer()
        if a == "bc":
            await render(cb, "📣 <b>Xabar tarqatish</b>", IM(inline_keyboard=[
                [btn("✍️ Yangi xabar", a="bcw"), btn("📈 Jarayon", a="bcl")], home_btn()]))
            return
        camps = (await session.execute(select(BroadcastCampaign).order_by(BroadcastCampaign.id.desc()).limit(6))).scalars().all()
        text = "📈 <b>Kampaniyalar</b>\n\n" + ("\n\n".join(
            f"#{c.id} • {c.kind} • <b>{c.status}</b>\n✅ {c.sent}/{c.total}   🚫 {c.blocked}   ⚠️ {c.failed}" for c in camps) or "Hali yo'q")
        rows = [[btn(f"⛔ #{c.id} bekor qilish", a="bcc", id=c.id)] for c in camps if c.status in ("queued", "running")]
        await render(cb, text, IM(inline_keyboard=rows + [[btn("🔄 Yangilash", a="bcl")], home_btn()]))
    elif a == "bcw":
        await cb.answer()
        await state.set_state(AdminFlow.bc_message)
        await cb.message.answer("✍️ Yuboriladigan xabarni yuboring: matn, rasm yoki video (izoh bilan).")
    elif a == "bcx":
        await cb.answer("Bekor qilindi")
        await state.clear()
        await show_panel(cb, admin)
    elif a == "bcy":
        data = await state.get_data()
        draft = data.get("bc")
        if not draft:
            await cb.answer("⌛ Muddati o'tgan", show_alert=True)
            return
        camp = BroadcastCampaign(kind=draft["kind"], text=draft["text"], media_file_id=draft.get("file_id"),
                                 button_text=draft.get("button_text"), button_url=draft.get("button_url"),
                                 status="queued", created_by=admin.telegram_id)
        session.add(camp)
        await session.flush()
        await log_action(session, admin, "broadcast.create", camp.id, camp.kind)
        await state.clear()
        await cb.answer("✅ Navbatga qo'yildi", show_alert=True)
        await render(cb, f"📣 Kampaniya #{camp.id} navbatga qo'yildi. Jarayonni «📈 Jarayon» orqali kuzating.",
                     IM(inline_keyboard=[[btn("📈 Jarayon", a="bcl")], home_btn()]))
    # --- adminlar
    elif a in ("ad", "adr", "adx", "adxy"):
        if a == "adr":
            ok, msg = await assign_admin(session, admin, int(v), i, name=str(v))
            await cb.answer(("✅ " if ok else "⛔ ") + msg, show_alert=not ok)
            if ok:
                try:
                    role = await session.get(Role, i)
                    await bot.send_message(int(v), f"👮 Siz admin etib tayinlandingiz: <b>{esc(role.title)}</b>\n/admin buyrug'ini yuboring.")
                except Exception:
                    pass
        elif a in ("adx", "adxy"):
            target = await session.get(Admin, i)
            if target is None:
                await cb.answer("Topilmadi", show_alert=True)
                return
            if a == "adx":
                await cb.answer()
                await render(cb, f"🗑 {esc(target.name)} ({target.telegram_id}) adminlikdan olinsinmi?",
                             IM(inline_keyboard=[[btn("✅ Ha", a="adxy", id=i), btn("❌ Yo'q", a="adi", id=i)]]))
                return
            ok, msg = await remove_admin(session, admin, target.telegram_id)
            await cb.answer(("✅ " if ok else "⛔ ") + msg, show_alert=not ok)
        else:
            await cb.answer()
        admins = await list_admins(session)
        rows = [[btn(f"{x.role.title} • {x.name or x.telegram_id}"[:55], a="adi", id=x.id)] for x in admins]
        rows.append([btn("➕ Admin tayinlash", a="ada")])
        rows.append(home_btn())
        await render(cb, "👮 <b>Adminlar</b>", IM(inline_keyboard=rows))
    elif a == "adi":
        await cb.answer()
        target = await session.get(Admin, i)
        if target is None:
            return
        is_owner = target.role.name == rbac.OWNER_ROLE or target.telegram_id in OWNER_IDS
        text = f"👮 <b>{esc(target.name)}</b>\n🆔 <code>{target.telegram_id}</code>\nRol: {esc(target.role.title)} (daraja {target.role.level})"
        rows = []
        if can_manage_admin(admin.level, target.role.level, is_owner):
            for r in await list_roles(session):
                if rbac.can_grant_role(admin.level, r.level, r.name == rbac.OWNER_ROLE) and r.id != target.role_id:
                    rows.append([btn(f"➡️ {r.title}", a="adr", id=r.id, v=str(target.telegram_id))])
            rows.append([btn("🗑 Olib tashlash", a="adx", id=i)])
        rows.append([btn("⬅️ Adminlar", a="ad")])
        await render(cb, text, IM(inline_keyboard=rows))
    elif a == "ada":
        await cb.answer()
        await state.set_state(AdminFlow.admin_add_id)
        await cb.message.answer("👮 Yangi adminning <b>Telegram ID</b> raqamini yuboring (u botga /start bosgan bo'lishi kerak):")
    elif a == "rv":
        await cb.answer()
        lines = [f"{r.title} — daraja {r.level}, ruxsatlar: {len(r.permissions)}" for r in await list_roles(session)]
        await render(cb, "🔐 <b>Rollar</b>\n\n" + "\n".join(esc(x) for x in lines) + "\n\n✏️ Rollarni yaratish/tahrirlash web panelda.",
                     IM(inline_keyboard=[home_btn()]))
    # --- sozlamalar / log / backup / monitoring / diagnostika
    elif a in ("se", "sett"):
        if a == "sett" and v in ("subscription_required", "notify_new_content"):
            cur = await cfg.get_bool(session, v)
            await cfg.set_setting(session, v, "false" if cur else "true")
            await log_action(session, admin, "settings.change", v, "off" if cur else "on")
        await cb.answer()
        sub = await cfg.get_bool(session, "subscription_required")
        nn = await cfg.get_bool(session, "notify_new_content")
        await render(cb, "⚙️ <b>Bot sozlamalari</b>", IM(inline_keyboard=[
            [btn(f"📢 Majburiy obuna: {'✅' if sub else '❌'}", a="sett", v="subscription_required")],
            [btn(f"🔔 Yangi kontent bildirishnomasi: {'✅' if nn else '❌'}", a="sett", v="notify_new_content")], home_btn()]))
    elif a == "lg":
        await cb.answer()
        logs = (await session.execute(select(AdminLog).order_by(AdminLog.id.desc()).limit(15))).scalars().all()
        text = "📝 <b>Oxirgi harakatlar</b>\n\n" + "\n".join(
            f"{x.created_at:%d.%m %H:%M} • {esc(x.actor_name)} • {esc(x.action)} {esc(x.target)}" for x in logs)
        await render(cb, text[:4000], IM(inline_keyboard=[home_btn()]))
    elif a in ("bk", "bkr"):
        if a == "bkr":
            asyncio.create_task(backup_service.run_backup(settings, bot))
            await log_action(session, admin, "backup.run", "manual")
            await cb.answer("💾 Backup boshlandi, natija haqida xabar keladi", show_alert=True)
        else:
            await cb.answer()
        runs = await backup_service.last_runs(session, 5)
        text = "💾 <b>Backup</b>\n\n" + ("\n".join(
            f"{fmt_dt(r.started_at)} • {'✅' if r.status == 'ok' else '❌' if r.status == 'failed' else '⏳'} {esc(r.file_name or '')} {esc((r.error or '')[:80])}"
            for r in runs) or "Hali backup olinmagan")
        await render(cb, text, IM(inline_keyboard=[[btn("💾 Hozir backup olish", a="bkr")], [btn("🔄 Yangilash", a="bk")], home_btn()]))
    elif a == "mn":
        await cb.answer()
        m = await monitoring.collect(session)
        lines = ["🚨 <b>Monitoring</b>", f"🗄 Database: {'✅' if m.get('db') else '❌'}", f"🤖 Bot: {'✅' if m.get('bot') else '❌'} (heartbeat {int(m['bot_age_sec']) if m.get('bot_age_sec') is not None else '—'} s oldin)",
                 f"🌐 Web: {'✅' if m.get('web') else '❌'}   ⏱ Uptime: {m['uptime_sec'] // 60} daq",
                 f"💾 Oxirgi backup: {fmt_dt(m['last_backup'].finished_at) if m.get('last_backup') else 'yo‘q'}",
                 f"📣 Navbatdagi kampaniyalar: {m.get('queued_campaigns', 0)}   🚨 Shikoyatlar: {m.get('open_reports', 0)}"]
        errs = m.get("errors") or []
        if errs:
            lines.append("\n❗ Oxirgi xatolar:\n" + "\n".join(f"• {e['time']:%H:%M} {esc(e['message'][:90])}" for e in errs[:5]))
        await render(cb, "\n".join(lines), IM(inline_keyboard=[home_btn()]))
    elif a == "dg":
        await cb.answer()
        d = await content_admin.diagnostics(session)
        fmt = lambda xs: ", ".join(f"#{x.code}" for x in xs[:15]) or "—"  # noqa: E731
        text = (f"🛠 <b>Diagnostika</b>\n\n⚠️ Yuborishda xato bergan media: {fmt(d['broken'])}\n🎞 Media'siz kino: {fmt(d['no_media'])}\n"
                f"📺 Qismsiz serial/anime: {fmt(d['series_no_eps'])}\n🖼 Posteri yo'q (nashr etilgan): {d['no_poster']} ta\n"
                f"⚠️ Xatoli qismlar: {len(d['broken_episodes'])} ta")
        await render(cb, text, IM(inline_keyboard=[home_btn()]))
    else:
        await cb.answer()


# ---------------------------------------------------------------- matnli kiritishlar (FSM)
@router.message(AdminFlow.user_search, F.text)
async def fsm_user_search(message: Message, state: FSMContext, session, admin: AdminCtx):
    if not admin.has("users.view"):
        return
    users, total = await search_users(session, message.text, 1, 5)
    await state.clear()
    if not users:
        await message.answer("😕 Topilmadi", reply_markup=IM(inline_keyboard=[home_btn()]))
        return
    rows = [[btn(f"{u.full_name} • {u.telegram_id}"[:55], a="ui", id=u.telegram_id)] for u in users]
    await message.answer(f"👥 Topildi: {total}", reply_markup=IM(inline_keyboard=rows + [home_btn()]))


@router.message(AdminFlow.channel_add)
async def fsm_channel_add(message: Message, state: FSMContext, session, admin: AdminCtx):
    if not admin.has("channels.manage"):
        return
    raw = message.text or ""
    origin = getattr(message, "forward_origin", None)
    if origin is not None and getattr(origin, "chat", None) is not None:
        raw = str(origin.chat.id)
    if not raw.strip():
        await message.answer("❗ @username, ID yuboring yoki kanaldan forward qiling.")
        return
    info, note = await subscription.resolve_channel(message.bot, raw)
    if info is None:
        await message.answer(f"❌ {esc(note)}\nQayta yuboring yoki /cancel:")
        return
    exists = (await session.execute(select(SubscriptionChannel).where(SubscriptionChannel.chat_id == info["chat_id"]))).scalar_one_or_none()
    if exists:
        await state.clear()
        await message.answer("ℹ️ Bu kanal allaqachon qo'shilgan.")
        return
    if not info["username"]:
        await state.update_data(channel=info)
        await state.set_state(AdminFlow.channel_invite)
        await message.answer("🔒 Bu kanal shaxsiy (username yo'q). Obuna havolasini (https://t.me/+...) yuboring:")
        return
    await _save_channel(message, state, session, admin, info, None, note)


@router.message(AdminFlow.channel_invite, F.text.regexp(r"^https://t\.me/\S+$"))
async def fsm_channel_invite(message: Message, state: FSMContext, session, admin: AdminCtx):
    info = (await state.get_data()).get("channel")
    if not info:
        await state.clear()
        return
    await _save_channel(message, state, session, admin, info, message.text.strip(), "OK" if info["bot_is_admin"] else "Bot bu kanalda ADMIN emas")


@router.message(AdminFlow.channel_invite)
async def fsm_channel_invite_bad(message: Message):
    await message.answer("❗ https://t.me/... ko'rinishidagi havola yuboring.")


async def _save_channel(message, state, session, admin, info, invite, note):
    ch = SubscriptionChannel(title=info["title"], username=info["username"], chat_id=info["chat_id"], invite_url=invite,
                             is_active=True, last_error=None if info["bot_is_admin"] else note)
    session.add(ch)
    await log_action(session, admin, "channel.add", info["chat_id"], info["title"])
    await state.clear()
    warn = "" if info["bot_is_admin"] else f"\n⚠️ {esc(note)}"
    await message.answer(f"✅ Kanal qo'shildi: <b>{esc(info['title'])}</b>{warn}", reply_markup=IM(inline_keyboard=[[btn("📢 Kanallar", a="ch")]]))


@router.message(AdminFlow.genre_add, F.text)
async def fsm_genre_add(message: Message, state: FSMContext, session, admin: AdminCtx):
    if not admin.has("genres.manage"):
        return
    name = message.text.strip()[:60]
    if not name:
        return
    exists = (await session.execute(select(Genre).where(Genre.name == name))).scalar_one_or_none()
    if exists:
        await message.answer("ℹ️ Bunday janr bor. Boshqa nom yuboring yoki /cancel:")
        return
    session.add(Genre(name=name))
    await log_action(session, admin, "genre.add", name)
    await state.clear()
    await message.answer(f"✅ Janr qo'shildi: {esc(name)}", reply_markup=IM(inline_keyboard=[[btn("🎭 Janrlar", a="gn")]]))


@router.message(AdminFlow.admin_add_id, F.text)
async def fsm_admin_add(message: Message, state: FSMContext, session, admin: AdminCtx):
    if not admin.has("admins.manage"):
        return
    txt = message.text.strip()
    if not txt.isdigit():
        await message.answer("❗ Telegram ID faqat raqam bo'lishi kerak.")
        return
    roles = [r for r in await list_roles(session) if rbac.can_grant_role(admin.level, r.level, r.name == rbac.OWNER_ROLE)]
    await state.clear()
    if not roles:
        await message.answer("⛔ Siz hech qanday rol bera olmaysiz.")
        return
    rows = [[btn(r.title, a="adr", id=r.id, v=txt)] for r in roles]
    await message.answer(f"Rolni tanlang (ID <code>{txt}</code>):", reply_markup=IM(inline_keyboard=rows))


@router.message(AdminFlow.bc_message, F.text | F.photo | F.video)
async def fsm_bc_message(message: Message, state: FSMContext, admin: AdminCtx):
    if not admin.has("broadcast.send"):
        return
    if message.photo:
        draft = {"kind": "photo", "file_id": message.photo[-1].file_id, "text": message.caption or ""}
    elif message.video:
        draft = {"kind": "video", "file_id": message.video.file_id, "text": message.caption or ""}
    else:
        draft = {"kind": "text", "file_id": None, "text": message.text}
    await state.update_data(bc=draft)
    await state.set_state(AdminFlow.bc_button)
    await message.answer("🔘 Tugma qo'shasizmi? Format: <code>Tugma matni | https://havola</code>\nTugma kerak bo'lmasa «-» yuboring:")


@router.message(AdminFlow.bc_button, F.text)
async def fsm_bc_button(message: Message, state: FSMContext, session, admin: AdminCtx):
    data = await state.get_data()
    draft = dict(data.get("bc") or {})
    txt = message.text.strip()
    if txt != "-":
        if "|" not in txt or not txt.split("|", 1)[1].strip().startswith(("http://", "https://")):
            await message.answer("❗ Format noto'g'ri. Masalan: <code>Ko'rish | https://t.me/kanal</code> yoki «-»")
            return
        bt, bu = (x.strip() for x in txt.split("|", 1))
        draft["button_text"], draft["button_url"] = bt[:60], bu
    await state.update_data(bc=draft)
    snap = BroadcastCampaign(kind=draft["kind"], text=draft["text"], media_file_id=draft.get("file_id"),
                             button_text=draft.get("button_text"), button_url=draft.get("button_url"))
    await message.answer("👁 <b>Ko'rinishi:</b>")
    try:
        await broadcast._send_one(message.bot, message.from_user.id, snap, await broadcast._keyboard(snap, "", None))
    except Exception as e:
        await message.answer(f"❌ Xabarni yuborib bo'lmadi: {esc(str(e)[:200])}")
        return
    n = await broadcast.audience_count(session)
    await message.answer(f"📣 Xabar <b>{n}</b> ta foydalanuvchiga yuboriladi (bildirishnomani o'chirganlar kirmaydi). Tasdiqlaysizmi?",
                         reply_markup=IM(inline_keyboard=[[btn("✅ Yuborish", a="bcy"), btn("❌ Bekor", a="bcx")]]))
