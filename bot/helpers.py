from __future__ import annotations

import logging
from datetime import datetime

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, Message,
)

from app.utils import esc, truncate
from bot.callbacks import SetCB
from database.models import Content, Episode
from services.texts import T, t

log = logging.getLogger(__name__)
TYPE_EMOJI = {"movie": "🎬", "series": "📺", "anime": "🎌", "cartoon": "🧸"}
CAPTION_LIMIT = 1024


async def render(event, text: str, kb: InlineKeyboardMarkup | None = None, photo: str | None = None) -> None:
    """Xabarni tahrirlaydi (callback) yoki yangisini yuboradi. Matn <-> rasm almashganda eskisini o'chiradi."""
    msg: Message = event.message if isinstance(event, CallbackQuery) else event
    if isinstance(event, CallbackQuery):
        same_kind = bool(msg.photo) == bool(photo)
        if same_kind:
            try:
                if photo:
                    await msg.edit_media(InputMediaPhoto(media=photo, caption=text[:CAPTION_LIMIT], parse_mode="HTML"), reply_markup=kb)
                else:
                    await msg.edit_text(text[:4096], reply_markup=kb, disable_web_page_preview=True)
                return
            except TelegramBadRequest as e:
                if "not modified" in str(e).lower():
                    return
                log.debug("edit muvaffaqiyatsiz, yangi xabar yuboriladi: %s", e)
        try:
            await msg.delete()
        except TelegramBadRequest:
            pass
    if photo:
        try:
            await msg.answer_photo(photo, caption=text[:CAPTION_LIMIT], reply_markup=kb)
            return
        except TelegramBadRequest:  # yaroqsiz poster file_id - matn bilan davom etamiz
            pass
    await msg.answer(text[:4096], reply_markup=kb, disable_web_page_preview=True)


def type_label(lang: str, ctype: str) -> str:
    return t(lang, f"type_{ctype}") if f"type_{ctype}" in T else ctype


def format_detail(lang: str, c: Content, rating: float | None, rating_count: int, has_eps: bool,
                  season_info: str = "", photo: bool = True) -> str:
    lines = [f"{TYPE_EMOJI.get(c.content_type, '🎬')} <b>{esc(c.title)}</b>"]
    if c.original_title and c.original_title != c.title:
        lines.append(f"<i>{esc(c.original_title)}</i>")
    lines.append(f"{t(lang, 'lbl_code')}: <code>{c.code}</code>  •  {type_label(lang, c.content_type)}")
    if c.genres:
        lines.append(f"{t(lang, 'lbl_genre')}: {esc(', '.join(g.name for g in c.genres))}")
    if c.year:
        lines.append(f"{t(lang, 'lbl_year')}: {c.year}")
    if c.country:
        lines.append(f"{t(lang, 'lbl_country')}: {esc(c.country)}")
    if c.duration_minutes:
        lines.append(f"{t(lang, 'lbl_duration')}: {c.duration_minutes} {t(lang, 'minutes')}")
    if c.language:
        lines.append(f"{t(lang, 'lbl_language')}: {esc(c.language)}")
    if c.qualities and not has_eps:
        lines.append(f"{t(lang, 'lbl_quality')}: {', '.join(c.qualities)}")
    if season_info:
        lines.append(f"{t(lang, 'lbl_seasons')}: {season_info}")
    if rating:
        extra = f" ({t(lang, 'ratings_n', n=rating_count)})" if rating_count else ""
        lines.append(f"{t(lang, 'lbl_rating')}: {rating}/10{extra}")
    lines.append(f"{t(lang, 'lbl_views')}: {c.views_count}   {t(lang, 'lbl_downloads')}: {c.downloads_count}")
    head = "\n".join(lines)
    if c.description:
        room = (CAPTION_LIMIT if photo else 4000) - len(head) - 4
        if room > 40:
            head += "\n\n📝 " + esc(truncate(c.description, room - 3))
    return head


def list_label(c: Content) -> str:
    label = f"{TYPE_EMOJI.get(c.content_type, '🎬')} {c.title}"
    if c.year:
        label += f" ({c.year})"
    return truncate(label, 56)


def fmt_dt(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d") if dt else "-"


async def send_sub_prompt(message: Message, lang: str, channels, code: int | None = None) -> None:
    rows = [[InlineKeyboardButton(text=t(lang, "sub_join", title=truncate(ch.title, 40)), url=ch.url)] for ch in channels if ch.url]
    rows.append([InlineKeyboardButton(text=t(lang, "sub_check"), callback_data=SetCB(a="chk", v=str(code or "")).pack())])
    names = "\n".join(f"• {esc(ch.title)}" for ch in channels)
    await message.answer(f"{t(lang, 'sub_required')}\n\n{names}", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


def _with_extra(kb: InlineKeyboardMarkup | None, extra_rows: list) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=extra_rows + (list(kb.inline_keyboard) if kb else []))


async def send_entry(bot, chat_id: int, entry: dict, as_document: bool, caption: str, kb, lang: str) -> str:
    """Mediani yuboradi. Natija: ok | external | none | toobig | broken | forbidden."""
    file_id, url, ftype = entry.get("file_id"), entry.get("url"), entry.get("type", "video")
    try:
        if file_id:
            if as_document or ftype == "document":
                try:
                    await bot.send_document(chat_id, file_id, caption=caption, reply_markup=kb)
                except TelegramBadRequest:
                    if ftype == "document":
                        raise
                    await bot.send_video(chat_id, file_id, caption=caption, reply_markup=kb, supports_streaming=True)
            else:
                await bot.send_video(chat_id, file_id, caption=caption, reply_markup=kb, supports_streaming=True)
            return "ok"
        if url:
            btn = InlineKeyboardButton(text=t(lang, "btn_external"), url=url)
            await bot.send_message(chat_id, f"{caption}\n\n{t(lang, 'media_too_big')}", reply_markup=_with_extra(kb, [[btn]]))
            return "external"
        return "none"
    except TelegramForbiddenError:
        return "forbidden"
    except TelegramBadRequest as e:
        msg = str(e).lower()
        if "too big" in msg or "too large" in msg:
            if url:
                btn = InlineKeyboardButton(text=t(lang, "btn_external"), url=url)
                await bot.send_message(chat_id, f"{caption}\n\n{t(lang, 'media_too_big')}", reply_markup=_with_extra(kb, [[btn]]))
                return "external"
            return "toobig"
        log.warning("Media yuborib bo'lmadi: %s", e)
        return "broken"
