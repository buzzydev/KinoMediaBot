"""Foydalanuvchi bot interfeysi: start, menyu, qidiruv, ro'yxatlar, kontent sahifasi, ko'rish/yuklash, profil."""
from __future__ import annotations

import logging
from urllib.parse import urlencode

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message
from sqlalchemy import select

from app.config import Settings
from app.utils import clamp_page, esc, make_deeplink, paginate_count, parse_start_arg
from bot import keyboards as kbs
from bot.callbacks import CC, ListCB, SetCB
from bot.helpers import TYPE_EMOJI, fmt_dt, format_detail, list_label, render, send_entry
from database.models import Genre, Notification
from services import catalog
from services.admin_service import notify_targets
from services.texts import LANG_NAMES, all_labels, lang_valid, t
from services.users import clear_history, profile_stats

log = logging.getLogger(__name__)
router = Router(name="user")
EP_PER_PAGE = 20
REPORT_REASONS = ["Video ishlamayapti", "Noto'g'ri ma'lumot", "Boshqa"]


class UserFlow(StatesGroup):
    comment = State()


# ---------------------------------------------------------------- yordamchilar
async def notify_admins(bot, session, perm: str, text: str, kb=None) -> None:
    for tg_id in await notify_targets(session, perm):
        try:
            await bot.send_message(tg_id, text, reply_markup=kb)
        except Exception:
            pass


async def show_list(event, session, state: FSMContext, user, lang: str, settings: Settings, kind: str, arg: str = "",
                    page: int = 1, ctype: str = "", silent_empty: bool = False) -> int:
    query = (await state.get_data()).get("q", "") if kind == "search" else ""
    if kind == "search" and not query:
        await render(event, t(lang, "search_prompt"))
        return 0
    items, total = await catalog.list_items(session, kind, arg, page, settings.per_page, ctype, user.id, query)
    if silent_empty and total == 0:
        return 0
    page = clamp_page(page, total, settings.per_page)
    arg_disp = arg
    if kind == "genre":
        genre = await session.get(Genre, int(arg)) if arg.isdigit() else None
        arg_disp = esc(genre.name) if genre else arg
    elif kind == "search":
        arg_disp = esc(query)
    text = t(lang, f"list_{kind}", arg=arg_disp)
    if items:
        text += "\n\n" + t(lang, "list_footer", total=total, page=page, pages=paginate_count(total, settings.per_page))
    else:
        text += "\n\n" + t(lang, "empty_list")
    await state.update_data(last_list={"k": kind, "a": arg, "p": page, "t": ctype})
    kb = kbs.list_kb(lang, items, kind, arg, page, total, settings.per_page, ctype)
    await render(event, text, kb, items[0].poster_file_id if items else None)
    return total


async def show_detail(event, session, state: FSMContext, user, lang: str, content) -> None:
    rating, n = await catalog.rating_info(session, content)
    has_eps = await catalog.has_episodes(session, content.id)
    season_info = ""
    resume_label = None
    if has_eps:
        seasons, eps = await catalog.episode_counts(session, content.id)
        season_info = f"{seasons} / {eps}"
        last = await catalog.last_watched_episode(session, user.id, content.id)
        if last:
            resume_label = await catalog.episode_label(session, last)
    is_fav = await catalog.is_favorite(session, user.id, content.id)
    text = format_detail(lang, content, rating, n, has_eps, season_info, photo=bool(content.poster_file_id))
    await render(event, text, kbs.detail_kb(lang, content, is_fav, resume_label), content.poster_file_id)


async def do_search(message: Message, session, state: FSMContext, user, lang: str, settings: Settings, q: str) -> None:
    q = q.strip()[:100]
    if not q:
        return
    if q.isdigit() and len(q) <= 9:
        content = await catalog.get_by_code(session, int(q))
        if content:
            await show_detail(message, session, state, user, lang, content)
            return
    await state.update_data(q=q)
    total = await show_list(message, session, state, user, lang, settings, "search", silent_empty=True)
    if total:
        return
    if q.isdigit():
        await message.answer(t(lang, "code_not_found"))
        return
    sug = await catalog.suggestions(session, q)
    if sug:
        rows = [[IB(text=list_label(c), callback_data=CC(id=c.id, a="open").pack())] for c in sug]
        await message.answer(f"{t(lang, 'nothing_found')}\n\n{t(lang, 'did_you_mean')}", reply_markup=IM(inline_keyboard=rows))
    else:
        await message.answer(t(lang, "nothing_found"))


async def send_media(event: CallbackQuery, session, bot, user, lang: str, content, episode, quality: str,
                     as_doc: bool, action: str) -> None:
    """Sifat tanlash (kerak bo'lsa) va mediani yuborish; hisoblagichlar faqat muvaffaqiyatli yuborilganda oshadi."""
    target = episode or content
    media = target.media or {}
    if not media:
        await event.message.answer(t(lang, "media_none"))
        return
    if not quality:
        quals = target.qualities
        if len(quals) > 1:
            rows = [[IB(text=f"🎞 {q}", callback_data=CC(id=content.id, a=action, ep=episode.id if episode else 0, q=q).pack())]
                    for q in quals]
            await event.message.answer(t(lang, "choose_quality"), reply_markup=IM(inline_keyboard=rows))
            return
        quality = quals[0]
    entry = media.get(quality) or next(iter(media.values()))
    caption = f"{TYPE_EMOJI.get(content.content_type, '🎬')} <b>{esc(content.title)}</b>"
    kb = kbs.back_to_detail(lang, content.id)
    if episode:
        label = await catalog.episode_label(session, episode)
        caption += f"\n{label}" + (f" — {esc(episode.title)}" if episode.title else "")
        prev_id, next_id = await catalog.episode_neighbors(session, episode)
        nav = []
        if prev_id:
            nav.append(IB(text=t(lang, "btn_prev"), callback_data=CC(id=content.id, a="ew", ep=prev_id).pack()))
        nav.append(IB(text=t(lang, "btn_episodes"), callback_data=CC(id=content.id, a="sn", v=episode.season_id, ep=1).pack()))
        if next_id:
            nav.append(IB(text=t(lang, "btn_next"), callback_data=CC(id=content.id, a="ew", ep=next_id).pack()))
        kb = IM(inline_keyboard=[nav, [IB(text=t(lang, "btn_as_doc"), callback_data=CC(id=content.id, a="ed", ep=episode.id, q=quality or "").pack())],
                                 [IB(text=t(lang, "btn_back"), callback_data=CC(id=content.id, a="open").pack())]])
    result = await send_entry(bot, event.from_user.id, entry, as_doc, caption, kb, lang)
    if result in ("ok", "external"):
        if as_doc:
            await catalog.record_download(session, user.id, content.id, episode.id if episode else None)
        else:
            await catalog.record_view(session, user.id, content.id, episode.id if episode else None)
    elif result == "none":
        await event.message.answer(t(lang, "media_none"))
    elif result != "forbidden":
        was_broken = bool(target.media_broken)
        await catalog.mark_media_broken(session, content.id, episode.id if episode else None)
        await event.message.answer(t(lang, "media_error"))
        if not was_broken:
            await notify_admins(bot, session, "content.edit",
                                f"⚠️ Media yuborilmadi: <b>{esc(content.title)}</b> (#{content.code})"
                                + (f" qism #{episode.number}" if episode else "") + "\nIltimos, faylni qayta yuklang.")


async def show_episodes(event, session, lang: str, content, season_id: int, page: int, mode: str) -> None:
    episodes = await catalog.get_episodes(session, season_id)
    pages = paginate_count(len(episodes), EP_PER_PAGE)
    page = min(max(1, page), pages)
    chunk = episodes[(page - 1) * EP_PER_PAGE: page * EP_PER_PAGE]
    act = "ed" if mode == "d" else "ew"
    btns = [IB(text=str(e.number), callback_data=CC(id=content.id, a=act, ep=e.id).pack()) for e in chunk]
    rows = [btns[i:i + 5] for i in range(0, len(btns), 5)]
    if pages > 1:
        nav = []
        if page > 1:
            nav.append(IB(text="⬅️", callback_data=CC(id=content.id, a="sn", v=season_id, ep=page - 1, q=mode).pack()))
        nav.append(IB(text=f"{page}/{pages}", callback_data=SetCB(a="noop").pack()))
        if page < pages:
            nav.append(IB(text="➡️", callback_data=CC(id=content.id, a="sn", v=season_id, ep=page + 1, q=mode).pack()))
        rows.append(nav)
    rows.append([IB(text=t(lang, "btn_back"), callback_data=CC(id=content.id, a="open").pack())])
    await render(event, t(lang, "choose_episode", title=esc(content.title)), IM(inline_keyboard=rows))


# ---------------------------------------------------------------- buyruqlar va menyu
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, session, state: FSMContext, user, lang: str, settings: Settings):
    await state.clear()
    await message.answer(t(lang, "welcome", name=esc(message.from_user.first_name)), reply_markup=kbs.main_menu(lang))
    code = parse_start_arg(command.args)
    if code:
        content = await catalog.get_by_code(session, code)
        if content:
            await show_detail(message, session, state, user, lang, content)
        else:
            await message.answer(t(lang, "code_not_found"))


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, lang: str):
    await state.clear()
    await message.answer(t(lang, "cancelled"), reply_markup=kbs.main_menu(lang))


@router.message(F.text.in_(all_labels("btn_search")))
async def menu_search(message: Message, state: FSMContext, lang: str):
    await state.clear()
    await message.answer(t(lang, "search_prompt"))


@router.message(F.text.in_(all_labels("btn_popular")))
async def menu_popular(message: Message, state: FSMContext, lang: str):
    await state.clear()
    await message.answer(t(lang, "popular_menu"), reply_markup=kbs.popular_menu(lang))


def _menu_list(label_key: str, kind: str):
    @router.message(F.text.in_(all_labels(label_key)))
    async def handler(message: Message, session, state: FSMContext, user, lang: str, settings: Settings):
        await state.clear()
        await show_list(message, session, state, user, lang, settings, kind)
    handler.__name__ = f"menu_{kind}"
    return handler


_menu_list("btn_downloads", "downloads")
_menu_list("btn_views", "views")
_menu_list("btn_new", "new")


@router.message(F.text.in_(all_labels("btn_genres")))
async def menu_genres(message: Message, session, state: FSMContext, lang: str):
    await state.clear()
    genres = await catalog.genres_in_use(session)
    if not genres:
        await message.answer(t(lang, "no_genres"))
        return
    await message.answer(t(lang, "genres_title"), reply_markup=kbs.genres_kb(lang, genres))


@router.message(F.text.in_(all_labels("btn_help")))
async def menu_help(message: Message, state: FSMContext, lang: str):
    await state.clear()
    await message.answer(t(lang, "help"))


async def _profile_text(session, user, lang: str) -> str:
    st = await profile_stats(session, user.id)
    return t(lang, "profile", tg_id=user.telegram_id, name=esc(user.full_name),
             username=f"@{esc(user.username)}" if user.username else "—", joined=fmt_dt(user.created_at), **st)


@router.message(F.text.in_(all_labels("btn_profile")))
async def menu_profile(message: Message, session, state: FSMContext, user, lang: str):
    await state.clear()
    await message.answer(await _profile_text(session, user, lang), reply_markup=kbs.profile_kb(lang))


# ---------------------------------------------------------------- callbacklar
@router.callback_query(ListCB.filter())
async def cb_list(cb: CallbackQuery, callback_data: ListCB, session, state: FSMContext, user, lang: str, settings: Settings):
    await cb.answer()
    if callback_data.k not in catalog.LIST_KINDS or callback_data.t not in ("", "movie", "series", "anime", "cartoon"):
        return
    await show_list(cb, session, state, user, lang, settings, callback_data.k, callback_data.a, callback_data.p, callback_data.t)


@router.callback_query(SetCB.filter())
async def cb_settings(cb: CallbackQuery, callback_data: SetCB, session, state: FSMContext, user, lang: str, settings: Settings):
    a, v = callback_data.a, callback_data.v
    if a == "noop":
        await cb.answer()
    elif a == "chk":
        from services import subscription
        res = await subscription.check_user(session, cb.bot, user, force=True)
        if not res.ok:
            await cb.answer(t(lang, "sub_not_yet"), show_alert=True)
            return
        await cb.answer(t(lang, "sub_ok"), show_alert=False)
        try:
            await cb.message.delete()
        except Exception:
            pass
        await cb.message.answer(t(lang, "welcome", name=esc(cb.from_user.first_name)), reply_markup=kbs.main_menu(lang))
        if v.isdigit() and (content := await catalog.get_by_code(session, int(v))):
            await show_detail(cb.message, session, state, user, lang, content)
    elif a == "home":
        await cb.answer()
        await state.clear()
        await cb.message.answer(t(lang, "welcome", name=esc(cb.from_user.first_name)), reply_markup=kbs.main_menu(lang))
    elif a == "profile":
        await cb.answer()
        await render(cb, await _profile_text(session, user, lang), kbs.profile_kb(lang))
    elif a == "settings":
        await cb.answer()
        notif = t(lang, "on" if user.settings.notifications_enabled else "off")
        await render(cb, t(lang, "settings_title", lang=LANG_NAMES[lang], notif=notif), kbs.settings_kb(lang))
    elif a == "ntoggle":
        user.settings.notifications_enabled = not user.settings.notifications_enabled
        await cb.answer(t(lang, "on" if user.settings.notifications_enabled else "off"))
        notif = t(lang, "on" if user.settings.notifications_enabled else "off")
        await render(cb, t(lang, "settings_title", lang=LANG_NAMES[lang], notif=notif), kbs.settings_kb(lang))
    elif a == "lang" and lang_valid(v):
        user.settings.language = v
        await cb.answer(t(v, "lang_changed"))
        await cb.message.answer(t(v, "lang_changed"), reply_markup=kbs.main_menu(v))
        notif = t(v, "on" if user.settings.notifications_enabled else "off")
        await render(cb, t(v, "settings_title", lang=LANG_NAMES[v], notif=notif), kbs.settings_kb(v))
    elif a == "notifs":
        await cb.answer()
        rows = (await session.execute(select(Notification).where(Notification.user_id.is_(None)).order_by(
            Notification.id.desc()).limit(10))).scalars().all()
        text = t(lang, "notifs_title") + "\n\n" + ("\n".join(f"• {fmt_dt(n.created_at)} — {esc(n.body or n.title)}" for n in rows)
                                                  if rows else t(lang, "no_notifs"))
        await render(cb, text, IM(inline_keyboard=[[IB(text=t(lang, "btn_back"), callback_data=SetCB(a="profile").pack())]]))
    elif a == "clear":
        await cb.answer()
        await render(cb, t(lang, "confirm_clear"), IM(inline_keyboard=[[
            IB(text=t(lang, "btn_yes"), callback_data=SetCB(a="clear_yes").pack()),
            IB(text=t(lang, "btn_no"), callback_data=SetCB(a="profile").pack())]]))
    elif a == "clear_yes":
        await clear_history(session, user.id)
        await cb.answer(t(lang, "cleared"), show_alert=True)
        await render(cb, await _profile_text(session, user, lang), kbs.profile_kb(lang))
    else:
        await cb.answer()


@router.callback_query(CC.filter())
async def cb_content(cb: CallbackQuery, callback_data: CC, session, state: FSMContext, user, lang: str, settings: Settings):
    a = callback_data.a
    content = await catalog.get_content(session, callback_data.id)
    if content is None:
        await cb.answer(t(lang, "content_gone"), show_alert=True)
        return
    bot = cb.bot
    if a == "open":
        await cb.answer()
        await show_detail(cb, session, state, user, lang, content)
    elif a == "bk":
        await cb.answer()
        last = (await state.get_data()).get("last_list")
        if last:
            await show_list(cb, session, state, user, lang, settings, last["k"], last["a"], last["p"], last["t"])
        else:
            await cb.message.answer(t(lang, "welcome", name=esc(cb.from_user.first_name)), reply_markup=kbs.main_menu(lang))
    elif a in ("w", "d"):
        await cb.answer()
        if await catalog.has_episodes(session, content.id):
            seasons = await catalog.get_seasons(session, content.id)
            seasons = [s for s in seasons]
            if len(seasons) == 1:
                await show_episodes(cb, session, lang, content, seasons[0].id, 1, a)
            else:
                rows = [[IB(text=t(lang, "season_n", n=s.number), callback_data=CC(id=content.id, a="sn", v=s.id, ep=1, q=a).pack())]
                        for s in seasons]
                rows.append([IB(text=t(lang, "btn_back"), callback_data=CC(id=content.id, a="open").pack())])
                await render(cb, t(lang, "choose_season"), IM(inline_keyboard=rows))
        else:
            await send_media(cb, session, bot, user, lang, content, None, callback_data.q, a == "d", a)
    elif a == "sn":
        await cb.answer()
        await show_episodes(cb, session, lang, content, callback_data.v, callback_data.ep or 1, callback_data.q)
    elif a in ("ew", "ed", "res"):
        await cb.answer()
        ep = await catalog.get_episode(session, callback_data.ep) if a != "res" else await catalog.last_watched_episode(session, user.id, content.id)
        if ep is None or ep.content_id != content.id:
            await cb.message.answer(t(lang, "media_none"))
            return
        await send_media(cb, session, bot, user, lang, content, ep, callback_data.q, a == "ed", "ed" if a == "ed" else "ew")
    elif a == "fav":
        added = await catalog.toggle_favorite(session, user.id, content.id)
        await cb.answer(t(lang, "fav_added" if added else "fav_removed"))
        has_last = await catalog.last_watched_episode(session, user.id, content.id)
        label = await catalog.episode_label(session, has_last) if has_last else None
        try:
            await cb.message.edit_reply_markup(reply_markup=kbs.detail_kb(lang, content, added, label))
        except Exception:
            pass
    elif a == "sh":
        await cb.answer()
        me = await bot.me()
        link = make_deeplink(me.username, content.code)
        share = "https://t.me/share/url?" + urlencode({"url": link, "text": content.title})
        await cb.message.answer(t(lang, "share_text", link=link), reply_markup=IM(inline_keyboard=[
            [IB(text=t(lang, "btn_share_send"), url=share)]]), disable_web_page_preview=True)
    elif a == "rt":
        await cb.answer()
        rows = [[IB(text="⭐" * n, callback_data=CC(id=content.id, a="rts", v=n).pack()) for n in (1, 2, 3)],
                [IB(text="⭐" * n, callback_data=CC(id=content.id, a="rts", v=n).pack()) for n in (4, 5)],
                [IB(text=t(lang, "btn_back"), callback_data=CC(id=content.id, a="open").pack())]]
        await cb.message.answer(t(lang, "rate_prompt"), reply_markup=IM(inline_keyboard=rows))
    elif a == "rts" and 1 <= callback_data.v <= 5:
        await catalog.set_rating(session, user.id, content.id, callback_data.v)
        await cb.answer(t(lang, "rate_thanks", v=callback_data.v), show_alert=True)
        try:
            await cb.message.delete()
        except Exception:
            pass
    elif a == "cm":
        await cb.answer()
        rows = await catalog.list_comments(session, content.id)
        body = "\n\n".join(f"👤 <b>{esc(name)}</b>: {esc(txt)}" for txt, _, name in rows) if rows else t(lang, "no_comments")
        kb = IM(inline_keyboard=[[IB(text=t(lang, "btn_comment_add"), callback_data=CC(id=content.id, a="cmw").pack())],
                                 [IB(text=t(lang, "btn_back"), callback_data=CC(id=content.id, a="open").pack())]])
        await cb.message.answer(f"{t(lang, 'comments_title')}\n\n{body}"[:4000], reply_markup=kb)
    elif a == "cmw":
        await cb.answer()
        await state.set_state(UserFlow.comment)
        await state.update_data(comment_content_id=content.id)
        await cb.message.answer(t(lang, "comment_prompt"))
    elif a == "rp":
        await cb.answer()
        rows = [[IB(text=t(lang, k), callback_data=CC(id=content.id, a="rps", v=i).pack())]
                for i, k in enumerate(("rp_broken", "rp_wrong", "rp_other"))]
        await cb.message.answer(t(lang, "report_prompt"), reply_markup=IM(inline_keyboard=rows))
    elif a == "rps" and 0 <= callback_data.v < len(REPORT_REASONS):
        rep = await catalog.add_report(session, user.id, content.id, REPORT_REASONS[callback_data.v])
        await cb.answer(t(lang, "report_sent"), show_alert=True)
        try:
            await cb.message.delete()
        except Exception:
            pass
        await notify_admins(bot, session, "reports.manage",
                            f"🚨 <b>Yangi shikoyat #{rep.id}</b>\n🎬 {esc(content.title)} (#{content.code})\n"
                            f"📌 Sabab: {REPORT_REASONS[callback_data.v]}\n👤 {esc(user.full_name)} (<code>{user.telegram_id}</code>)")
    else:
        await cb.answer()


# ---------------------------------------------------------------- matnli kirish
@router.message(UserFlow.comment, F.text)
async def comment_text(message: Message, session, state: FSMContext, user, lang: str):
    cid = (await state.get_data()).get("comment_content_id")
    await state.set_state(None)
    content = await catalog.get_content(session, cid) if cid else None
    if content is None:
        await message.answer(t(lang, "content_gone"))
        return
    await catalog.add_comment(session, user.id, content.id, message.text)
    await message.answer(t(lang, "comment_saved"), reply_markup=kbs.back_to_detail(lang, content.id))


@router.message(UserFlow.comment)
async def comment_nontext(message: Message, lang: str):
    await message.answer(t(lang, "send_text_only"))


@router.message(StateFilter(default_state), F.text, ~F.text.startswith("/"))
async def free_text_search(message: Message, session, state: FSMContext, user, lang: str, settings: Settings):
    await do_search(message, session, state, user, lang, settings, message.text)
