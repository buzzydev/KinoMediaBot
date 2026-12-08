"""Telegram admin menyusidagi ko'p bosqichli jarayonlar: kontent qo'shish, qism qo'shish, tahrirlash."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup as IM, Message

from app.utils import esc
from bot.callbacks import AdmCB
from bot.filters import IsAdmin
from bot.handlers.user import notify_admins
from bot.states import AddContent, AddEpisode, AdminFlow
from database.models import CONTENT_TYPES, Content
from services import catalog, content_admin, rbac
from services.admin_service import AdminCtx
from services.rbac import can_access_type, can_transition

log = logging.getLogger(__name__)
router = Router(name="admin_flows")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

FLOW = ["title", "original_title", "@type", "@genres", "year", "country", "duration_minutes", "rating", "language",
        "description", "@poster", "@media"]
PROMPTS = {
    "title": "🎬 <b>Kontent nomini</b> yuboring:",
    "original_title": "🔤 <b>Original nomi</b> (yo'q bo'lsa «-»):",
    "year": "📅 <b>Chiqarilgan yili</b> (masalan 2014, yo'q bo'lsa «-»):",
    "country": "🌍 <b>Davlati</b> (yo'q bo'lsa «-»):",
    "duration_minutes": "⏱ <b>Davomiyligi</b> daqiqada (yo'q bo'lsa «-»):",
    "rating": "⭐ <b>Reyting</b> 0 dan 10 gacha (masalan 8.5, yo'q bo'lsa «-»):",
    "language": "🗣 <b>Til</b> (masalan O'zbek tilida, yo'q bo'lsa «-»):",
    "description": "📝 <b>Tavsif</b> (yo'q bo'lsa «-»):",
}
TYPE_LABEL = {"movie": "🎬 Kino", "series": "📺 Serial", "anime": "🎌 Anime", "cartoon": "🧸 Multfilm"}
QUALITIES = ["480p", "720p", "1080p", "4K"]
FLOW_ACTIONS = {"at", "ag", "agd", "aq", "amm", "amd", "eq"}
EDIT_FIELDS = {"title": "Nomi", "original_title": "Original nomi", "description": "Tavsif", "year": "Yil",
               "country": "Davlat", "duration_minutes": "Davomiylik", "rating": "Reyting", "language": "Til"}


def eff_perms(admin: AdminCtx):
    return frozenset(rbac.PERMISSIONS) if admin.is_owner else admin.perms


def quality_kb(action: str) -> IM:
    return IM(inline_keyboard=[[IB(text=q, callback_data=AdmCB(a=action, v=q).pack()) for q in QUALITIES[:2]],
                               [IB(text=q, callback_data=AdmCB(a=action, v=q).pack()) for q in QUALITIES[2:]]])


def card_btn(cid: int, text: str = "📄 Kontent kartasi") -> IM:
    return IM(inline_keyboard=[[IB(text=text, callback_data=AdmCB(a="ci", id=cid).pack())]])


# ------------------------------------------------------------------ kontent qo'shish
async def start_add_content(message: Message, state: FSMContext, session, admin: AdminCtx) -> None:
    if not (admin.has("content.create") or admin.has("content.submit")):
        await message.answer("⛔ Kontent qo'shishga ruxsatingiz yo'q")
        return
    await state.clear()
    await state.update_data(step=0, fields={}, genres=[], cid=None, edit=False)
    await prompt_step(message, state, session, admin)


async def prompt_step(message: Message, state: FSMContext, session, admin: AdminCtx) -> None:
    data = await state.get_data()
    step = FLOW[data["step"]]
    if step == "@type":
        await state.set_state(AddContent.ctype)
        allowed = [t for t in CONTENT_TYPES if can_access_type(eff_perms(admin), t)]
        rows = [[IB(text=TYPE_LABEL[t], callback_data=AdmCB(a="at", v=t).pack())] for t in allowed]
        await message.answer("📂 <b>Kontent turini</b> tanlang:", reply_markup=IM(inline_keyboard=rows))
    elif step == "@genres":
        await state.set_state(AddContent.genres)
        await send_genres(message, session, data.get("genres", []))
    elif step == "@poster":
        if data.get("cid") is None:
            content, msg = await content_admin.create_content(session, admin, data["fields"], data.get("genres", []), as_draft=True)
            if content is None:
                await state.clear()
                await message.answer(f"❌ Saqlab bo'lmadi: {esc(msg)}")
                return
            await state.update_data(cid=content.id, ctype=content.content_type)
        await state.set_state(AddContent.poster)
        await message.answer("🖼 <b>Poster rasmini</b> yuboring (o'tkazish: «-»):")
    elif step == "@media":
        await state.set_state(AddContent.media)
        await message.answer("🎞 <b>Video yoki fayl</b> yuboring (Telegram'ga yuklang) yoki ruxsat etilgan tashqi havola (https://...):")
    else:
        await state.set_state(AddContent.text)
        await message.answer(PROMPTS[step])


async def send_genres(message: Message, session, selected: list[int], edit: bool = False) -> None:
    genres = await catalog.list_genres(session)
    btns = [IB(text=("✅ " if g.id in selected else "") + g.name, callback_data=AdmCB(a="ag", id=g.id).pack()) for g in genres]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([IB(text="➡️ Davom etish", callback_data=AdmCB(a="agd").pack())])
    kb = IM(inline_keyboard=rows)
    text = "🎭 <b>Janrlarni</b> tanlang (bir nechta mumkin), so'ng «Davom etish»:"
    if edit:
        await message.edit_reply_markup(reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)


@router.message(AddContent.text, F.text)
async def flow_text(message: Message, state: FSMContext, session, admin: AdminCtx):
    data = await state.get_data()
    key = FLOW[data["step"]]
    try:
        content_admin.clean_fields({key: message.text})
    except (ValueError, TypeError) as e:
        await message.answer(f"❗ {esc(str(e) or 'Qiymat noto‘g‘ri')}. Qayta yuboring:")
        return
    fields = dict(data["fields"])
    fields[key] = message.text.strip()
    await state.update_data(fields=fields, step=data["step"] + 1)
    await prompt_step(message, state, session, admin)


@router.message(AddContent.text)
async def flow_text_invalid(message: Message):
    await message.answer("✍️ Iltimos, matn yuboring.")


@router.callback_query(AdmCB.filter(F.a.in_(FLOW_ACTIONS)))
async def flow_callbacks(cb: CallbackQuery, callback_data: AdmCB, state: FSMContext, session, admin: AdminCtx):
    a = callback_data.a
    data = await state.get_data()
    cur = await state.get_state()
    if a == "at" and cur == AddContent.ctype.state:
        if callback_data.v not in CONTENT_TYPES or not can_access_type(eff_perms(admin), callback_data.v):
            await cb.answer("⛔ Ruxsat yo'q", show_alert=True)
            return
        fields = dict(data["fields"])
        fields["content_type"] = callback_data.v
        await state.update_data(fields=fields, step=data["step"] + 1)
        await cb.answer()
        await cb.message.edit_text(f"📂 Tur: <b>{TYPE_LABEL[callback_data.v]}</b>")
        await prompt_step(cb.message, state, session, admin)
    elif a == "ag" and cur == AddContent.genres.state:
        sel = list(data.get("genres", []))
        sel.remove(callback_data.id) if callback_data.id in sel else sel.append(callback_data.id)
        await state.update_data(genres=sel)
        await cb.answer()
        await send_genres(cb.message, session, sel, edit=True)
    elif a == "agd" and cur == AddContent.genres.state:
        await cb.answer()
        await state.update_data(step=data["step"] + 1)
        await prompt_step(cb.message, state, session, admin)
    elif a == "aq" and cur == AddContent.quality.state:
        await cb.answer()
        await save_pending_media(cb.message, state, session, callback_data.v)
    elif a == "amm" and cur in (AddContent.quality.state, AddContent.media.state):
        await cb.answer()
        await state.set_state(AddContent.media)
        await cb.message.answer("🎞 Yana bir sifatdagi faylni yuboring:")
    elif a == "amd":
        await cb.answer()
        await finalize(cb.message, state, session, admin, cb.bot)
    elif a == "eq" and cur == AddEpisode.quality.state:
        await cb.answer()
        await save_episode(cb.message, state, session, admin, callback_data.v)
    else:
        await cb.answer("⌛ Bu bosqich tugagan. /admin orqali qaytadan boshlang.", show_alert=True)


@router.message(AddContent.poster, F.photo)
async def poster_photo(message: Message, state: FSMContext, session, admin: AdminCtx):
    data = await state.get_data()
    content = await session.get(Content, data["cid"])
    if content is None:
        await state.clear()
        return
    content.poster_file_id = message.photo[-1].file_id
    await after_poster(message, state, session, admin, content)


@router.message(AddContent.poster, F.text == "-")
async def poster_skip(message: Message, state: FSMContext, session, admin: AdminCtx):
    data = await state.get_data()
    content = await session.get(Content, data["cid"])
    await after_poster(message, state, session, admin, content)


@router.message(AddContent.poster)
async def poster_invalid(message: Message):
    await message.answer("🖼 Rasm yuboring yoki «-» deb yozing.")


async def after_poster(message: Message, state: FSMContext, session, admin: AdminCtx, content: Content) -> None:
    data = await state.get_data()
    if data.get("edit"):
        await state.clear()
        await message.answer("✅ Poster saqlandi", reply_markup=card_btn(content.id))
        return
    if content.content_type in ("series", "anime"):
        await finalize(message, state, session, admin, message.bot)
    else:
        await state.update_data(step=FLOW.index("@media"))
        await prompt_step(message, state, session, admin)


@router.message(AddContent.media, F.video | F.document | F.text.regexp(r"^https?://\S+$"))
async def media_received(message: Message, state: FSMContext):
    if message.video:
        pending = {"file_id": message.video.file_id, "type": "video", "url": None}
    elif message.document:
        pending = {"file_id": message.document.file_id, "type": "document", "url": None}
    else:
        pending = {"file_id": None, "type": "video", "url": message.text.strip()}
    await state.update_data(pending=pending)
    await state.set_state(AddContent.quality)
    await message.answer("🎞 Bu faylning <b>sifati</b>:", reply_markup=quality_kb("aq"))


@router.message(AddContent.media)
async def media_invalid(message: Message):
    await message.answer("🎞 Video, fayl yoki https:// havola yuboring.")


async def save_pending_media(message: Message, state: FSMContext, session, quality: str) -> None:
    data = await state.get_data()
    content = await session.get(Content, data["cid"])
    p = data.get("pending") or {}
    if content is None or not p or quality not in QUALITIES:
        await message.answer("⚠️ Xatolik, qaytadan yuboring.")
        return
    await content_admin.set_media(session, content, quality, p.get("file_id"), p.get("type", "video"), p.get("url"))
    await state.update_data(pending=None)
    await message.answer(f"✅ <b>{quality}</b> saqlandi. Hozirgi sifatlar: {', '.join(content.qualities)}",
                         reply_markup=IM(inline_keyboard=[[IB(text="➕ Yana sifat", callback_data=AdmCB(a="amm").pack()),
                                                           IB(text="✅ Tayyor", callback_data=AdmCB(a="amd").pack())]]))


async def finalize(message: Message, state: FSMContext, session, admin: AdminCtx, bot) -> None:
    data = await state.get_data()
    content = await session.get(Content, data.get("cid")) if data.get("cid") else None
    if content is None:
        await state.clear()
        return
    if data.get("edit"):
        await state.clear()
        await message.answer("✅ Saqlandi", reply_markup=card_btn(content.id))
        return
    if content.content_type in ("movie", "cartoon") and not content.media:
        await message.answer("❗ Kamida bitta video/fayl yoki havola kerak. Yuboring:")
        await state.set_state(AddContent.media)
        return
    perms = eff_perms(admin)
    if can_transition(perms, "draft", "published", content.content_type):
        _, msg = await content_admin.change_status(session, admin, content, "published")
        text = f"✅ Nashr etildi: <b>{esc(content.title)}</b>\n🆔 Kod: <code>{content.code}</code>"
    elif can_transition(perms, "draft", "pending", content.content_type):
        await content_admin.change_status(session, admin, content, "pending")
        text = f"⏳ Tasdiqlashga yuborildi: <b>{esc(content.title)}</b> (#{content.code})"
        await notify_admins(bot, session, "content.approve",
                            f"⏳ <b>Tasdiq kutilmoqda</b>\n🎬 {esc(content.title)} (#{content.code})\n👤 {esc(admin.name)}", card_btn(content.id, "📄 Ko'rib chiqish"))
    else:
        text = f"📝 Qoralama sifatida saqlandi: #{content.code}"
    await state.clear()
    rows = [[IB(text="📄 Kontent kartasi", callback_data=AdmCB(a="ci", id=content.id).pack())]]
    if content.content_type in ("series", "anime"):
        rows.insert(0, [IB(text="➕ Qism qo'shish", callback_data=AdmCB(a="ea", id=content.id).pack())])
    await message.answer(text, reply_markup=IM(inline_keyboard=rows))


async def start_poster_edit(message: Message, state: FSMContext, content_id: int) -> None:
    await state.clear()
    await state.update_data(cid=content_id, edit=True)
    await state.set_state(AddContent.poster)
    await message.answer("🖼 Yangi poster rasmini yuboring:")


async def start_media_edit(message: Message, state: FSMContext, content_id: int) -> None:
    await state.clear()
    await state.update_data(cid=content_id, edit=True)
    await state.set_state(AddContent.media)
    await message.answer("🎞 Video/fayl yoki https:// havola yuboring:")


# ------------------------------------------------------------------ qism qo'shish
async def start_add_episode(message: Message, state: FSMContext, session, admin: AdminCtx, content: Content | None = None) -> None:
    await state.clear()
    if content is not None:
        await state.update_data(cid=content.id, season=1, number=None)
        await state.set_state(AddEpisode.season)
        await message.answer(f"🎞 <b>{esc(content.title)}</b>\n📺 Mavsum raqami (masalan 1):")
    else:
        await state.set_state(AddEpisode.code)
        await message.answer("🆔 Serial/anime <b>kodini</b> yuboring:")


@router.message(AddEpisode.code, F.text)
async def ep_code(message: Message, state: FSMContext, session, admin: AdminCtx):
    if not message.text.strip().isdigit():
        await message.answer("❗ Kod raqam bo'lishi kerak.")
        return
    content = await catalog.get_by_code(session, int(message.text.strip()), public_only=False)
    if content is None or content.content_type == "movie":
        await message.answer("❗ Bunday serial/anime topilmadi (kino uchun qism qo'shilmaydi).")
        return
    await start_add_episode(message, state, session, admin, content)


@router.message(AddEpisode.season, F.text)
async def ep_season(message: Message, state: FSMContext):
    txt = message.text.strip()
    if not (txt.isdigit() and 0 < int(txt) < 100):
        await message.answer("❗ Mavsum 1 dan 99 gacha raqam bo'lishi kerak.")
        return
    await state.update_data(season=int(txt))
    await state.set_state(AddEpisode.number)
    await message.answer("🔢 Qism raqami (avtomatik uchun «-»):")


@router.message(AddEpisode.number, F.text)
async def ep_number(message: Message, state: FSMContext):
    txt = message.text.strip()
    if txt != "-" and not (txt.isdigit() and 0 < int(txt) < 5000):
        await message.answer("❗ Raqam yoki «-» yuboring.")
        return
    await state.update_data(number=None if txt == "-" else int(txt))
    await state.set_state(AddEpisode.media)
    await message.answer("🎞 Qism videosi/fayli yoki https:// havolasini yuboring (tugatish: /done):")


@router.message(Command("done"), StateFilter(AddEpisode.media, AddEpisode.quality, AddEpisode.number, AddEpisode.season, AddEpisode.code))
async def ep_done(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("✅ Qism qo'shish tugadi. /admin")


@router.message(AddEpisode.media, F.video | F.document | F.text.regexp(r"^https?://\S+$"))
async def ep_media(message: Message, state: FSMContext):
    if message.video:
        pending = {"file_id": message.video.file_id, "type": "video", "url": None}
    elif message.document:
        pending = {"file_id": message.document.file_id, "type": "document", "url": None}
    else:
        pending = {"file_id": None, "type": "video", "url": message.text.strip()}
    await state.update_data(pending=pending)
    await state.set_state(AddEpisode.quality)
    await message.answer("🎞 Sifatini tanlang:", reply_markup=quality_kb("eq"))


@router.message(AddEpisode.media)
async def ep_media_invalid(message: Message):
    await message.answer("🎞 Video, fayl yoki https:// havola yuboring (tugatish: /done).")


async def save_episode(message: Message, state: FSMContext, session, admin: AdminCtx, quality: str) -> None:
    data = await state.get_data()
    content = await session.get(Content, data["cid"])
    p = data.get("pending") or {}
    if content is None or not p or quality not in QUALITIES:
        await message.answer("⚠️ Xatolik, /admin orqali qaytadan boshlang.")
        await state.clear()
        return
    ep, msg = await content_admin.add_episode(session, admin, content, data.get("season", 1), data.get("number"), None,
                                              quality, p.get("file_id"), p.get("type", "video"), p.get("url"))
    if ep is None:
        await message.answer(f"❌ {esc(msg)}")
        await state.clear()
        return
    label = await catalog.episode_label(session, ep)
    await state.update_data(number=None, pending=None)
    await state.set_state(AddEpisode.media)
    await message.answer(f"✅ {label} ({quality}) saqlandi.\nKeyingi qism (raqam avtomatik) videosini yuboring yoki shu qismga boshqa sifatni qo'shing. Tugatish: /done")


# ------------------------------------------------------------------ maydonni tahrirlash
async def start_edit_value(message: Message, state: FSMContext, content_id: int, field: str) -> None:
    await state.clear()
    await state.update_data(cid=content_id, field=field)
    await state.set_state(AdminFlow.edit_value)
    await message.answer(f"✏️ <b>{EDIT_FIELDS[field]}</b> uchun yangi qiymatni yuboring (o'chirish: «-»):")


@router.message(AdminFlow.edit_value, F.text)
async def edit_value(message: Message, state: FSMContext, session, admin: AdminCtx):
    data = await state.get_data()
    content = await session.get(Content, data["cid"])
    if content is None or data.get("field") not in EDIT_FIELDS:
        await state.clear()
        return
    ok, msg = await content_admin.update_content(session, admin, content, {data["field"]: message.text})
    if not ok:
        await message.answer(f"❗ {esc(msg)}. Qayta yuboring yoki /cancel:")
        return
    await state.clear()
    await message.answer("✅ Saqlandi", reply_markup=card_btn(content.id))
