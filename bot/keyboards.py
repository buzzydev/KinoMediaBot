from __future__ import annotations

from aiogram.types import InlineKeyboardButton as IB
from aiogram.types import InlineKeyboardMarkup as IM
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from app.utils import paginate_count
from bot.callbacks import CC, ListCB, SetCB
from bot.helpers import list_label
from services.texts import LANG_NAMES, t


def main_menu(lang: str) -> ReplyKeyboardMarkup:
    b = lambda k: KeyboardButton(text=t(lang, k))  # noqa: E731
    return ReplyKeyboardMarkup(
        keyboard=[[b("btn_search"), b("btn_popular")], [b("btn_downloads"), b("btn_views")],
                  [b("btn_genres"), b("btn_new")], [b("btn_profile"), b("btn_help")]],
        resize_keyboard=True)


def home_row(lang: str) -> list[IB]:
    return [IB(text=t(lang, "btn_home"), callback_data=SetCB(a="home").pack())]


def popular_menu(lang: str) -> IM:
    cb = lambda k: ListCB(k=k).pack()  # noqa: E731
    return IM(inline_keyboard=[
        [IB(text=t(lang, "p_popular"), callback_data=cb("popular")), IB(text=t(lang, "p_rated"), callback_data=cb("rated"))],
        [IB(text=t(lang, "p_week"), callback_data=cb("week")), IB(text=t(lang, "p_month"), callback_data=cb("month"))],
    ])


def genres_kb(lang: str, genres) -> IM:
    btns = [IB(text=f"🎭 {g.name}", callback_data=ListCB(k="genre", a=str(g.id)).pack()) for g in genres]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    return IM(inline_keyboard=rows)


def list_kb(lang: str, items, kind: str, arg: str, page: int, total: int, per_page: int, ctype: str) -> IM:
    rows = [[IB(text=list_label(c), callback_data=CC(id=c.id, a="open").pack())] for c in items]
    pages = paginate_count(total, per_page)
    if pages > 1:
        nav = []
        if page > 1:
            nav.append(IB(text="⬅️", callback_data=ListCB(k=kind, a=arg, p=page - 1, t=ctype).pack()))
        nav.append(IB(text=f"{page}/{pages}", callback_data=SetCB(a="noop").pack()))
        if page < pages:
            nav.append(IB(text="➡️", callback_data=ListCB(k=kind, a=arg, p=page + 1, t=ctype).pack()))
        rows.append(nav)
    types = [("", "ty_all"), ("movie", "ty_movie"), ("anime", "ty_anime"), ("series", "ty_series"), ("cartoon", "ty_cartoon")]
    rows.append([IB(text=("• " if ctype == v else "") + t(lang, k), callback_data=ListCB(k=kind, a=arg, p=1, t=v).pack())
                 for v, k in types])
    rows.append(home_row(lang))
    return IM(inline_keyboard=rows)


def detail_kb(lang: str, c, is_fav: bool, resume_label: str | None = None) -> IM:
    cb = lambda a, **kw: CC(id=c.id, a=a, **kw).pack()  # noqa: E731
    rows = [[IB(text=t(lang, "btn_watch"), callback_data=cb("w")), IB(text=t(lang, "btn_download"), callback_data=cb("d"))]]
    if resume_label:
        rows.append([IB(text=t(lang, "btn_resume", ep=resume_label), callback_data=cb("res"))])
    rows.append([IB(text=t(lang, "btn_unfav" if is_fav else "btn_fav"), callback_data=cb("fav")),
                 IB(text=t(lang, "btn_share"), callback_data=cb("sh"))])
    rows.append([IB(text=t(lang, "btn_rate"), callback_data=cb("rt")), IB(text=t(lang, "btn_comments"), callback_data=cb("cm")),
                 IB(text=t(lang, "btn_report"), callback_data=cb("rp"))])
    rows.append([IB(text=t(lang, "btn_back"), callback_data=cb("bk"))])
    return IM(inline_keyboard=rows)


def back_to_detail(lang: str, content_id: int) -> IM:
    return IM(inline_keyboard=[[IB(text=t(lang, "btn_back"), callback_data=CC(id=content_id, a="open").pack())]])


def profile_kb(lang: str) -> IM:
    lc = lambda k: ListCB(k=k).pack()  # noqa: E731
    sc = lambda a: SetCB(a=a).pack()  # noqa: E731
    return IM(inline_keyboard=[
        [IB(text=t(lang, "btn_favs"), callback_data=lc("fav")), IB(text=t(lang, "btn_history"), callback_data=lc("hist"))],
        [IB(text=t(lang, "btn_dl_history"), callback_data=lc("dl")), IB(text=t(lang, "btn_recs"), callback_data=lc("rec"))],
        [IB(text=t(lang, "btn_settings"), callback_data=sc("settings")), IB(text=t(lang, "btn_notifs"), callback_data=sc("notifs"))],
        [IB(text=t(lang, "btn_clear"), callback_data=sc("clear"))],
    ])


def settings_kb(lang: str) -> IM:
    rows = [[IB(text=name, callback_data=SetCB(a="lang", v=code).pack()) for code, name in LANG_NAMES.items()],
            [IB(text=t(lang, "btn_notif_toggle"), callback_data=SetCB(a="ntoggle").pack())],
            [IB(text=t(lang, "btn_back"), callback_data=SetCB(a="profile").pack())]]
    return IM(inline_keyboard=rows)
