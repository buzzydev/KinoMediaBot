"""Foydalanuvchi interfeysi matnlari: O'zbekcha / Русский / English. Admin paneli matnlari O'zbekcha."""
from __future__ import annotations

LANGS = ("uz", "ru", "en")
LANG_NAMES = {"uz": "🇺🇿 O'zbekcha", "ru": "🇷🇺 Русский", "en": "🇬🇧 English"}
_IDX = {"uz": 0, "ru": 1, "en": 2}

T: dict[str, tuple[str, str, str]] = {
    "welcome": (
        "🎬 <b>Assalomu alaykum, {name}!</b>\n\n🍿 Kino va anime olamiga xush kelibsiz!\n\nBu yerda o'zingiz yoqtirgan filmlar va animelarni tez va oson topishingiz mumkin.\n\n🔎 Qidiruvdan foydalaning va sevimli kontentingizni kashf eting!\n💡 Kod yoki nom yuboring.",
        "🎬 <b>Здравствуйте, {name}!</b>\n\n🍿 Добро пожаловать в мир кино и аниме!\n\nЗдесь вы легко найдёте любимые фильмы и аниме.\n\n🔎 Воспользуйтесь поиском!\n💡 Отправьте код или название.",
        "🎬 <b>Hello, {name}!</b>\n\n🍿 Welcome to the world of movies and anime!\n\nFind your favorite films and anime quickly and easily.\n\n🔎 Use search to discover content!\n💡 Send a code or a title.",
    ),
    "btn_search": ("🔍 Qidirish", "🔍 Поиск", "🔍 Search"),
    "btn_popular": ("🔥 Mashhurlar", "🔥 Популярное", "🔥 Popular"),
    "btn_downloads": ("📊 Top yuklamalar", "📊 Топ загрузок", "📊 Top downloads"),
    "btn_views": ("👁 Top ko'rilganlar", "👁 Топ просмотров", "👁 Top viewed"),
    "btn_genres": ("🎭 Janrlar", "🎭 Жанры", "🎭 Genres"),
    "btn_new": ("🆕 Yangi qo'shilganlar", "🆕 Новинки", "🆕 New additions"),
    "btn_profile": ("👤 Mening profilim", "👤 Мой профиль", "👤 My profile"),
    "btn_help": ("ℹ️ Yordam", "ℹ️ Помощь", "ℹ️ Help"),
    "help": (
        "ℹ️ <b>Yordam</b>\n\n🔢 Kontent kodini yuboring (masalan: <code>10245</code>)\n🔤 Yoki nomini yozing (masalan: <i>Naruto</i>)\n🎭 Janrlar bo'limidan tanlang\n❤️ Yoqqanlarini sevimlilarga qo'shing\n🚨 Muammo bo'lsa, kontent sahifasidagi «Shikoyat» tugmasidan foydalaning.",
        "ℹ️ <b>Помощь</b>\n\n🔢 Отправьте код (например: <code>10245</code>)\n🔤 Или название (например: <i>Naruto</i>)\n🎭 Выберите в разделе «Жанры»\n❤️ Добавляйте в избранное\n🚨 При проблеме нажмите «Жалоба» на странице.",
        "ℹ️ <b>Help</b>\n\n🔢 Send a content code (e.g. <code>10245</code>)\n🔤 Or type a title (e.g. <i>Naruto</i>)\n🎭 Browse by genre\n❤️ Add favorites\n🚨 Use «Report» on a content page if something is wrong.",
    ),
    "sub_required": (
        "📢 <b>Botdan foydalanish uchun quyidagi kanallarga obuna bo'ling:</b>\n\nObuna bo'lgach, «🔄 Tekshirish» tugmasini bosing.",
        "📢 <b>Подпишитесь на каналы ниже, чтобы пользоваться ботом:</b>\n\nПосле подписки нажмите «🔄 Проверить».",
        "📢 <b>Subscribe to the channels below to use the bot:</b>\n\nThen press «🔄 Check».",
    ),
    "sub_join": ("➕ Obuna bo'lish: {title}", "➕ Подписаться: {title}", "➕ Join: {title}"),
    "sub_check": ("🔄 Tekshirish", "🔄 Проверить", "🔄 Check"),
    "sub_not_yet": ("❗ Hali barcha kanallarga obuna bo'lmadingiz", "❗ Вы ещё не подписались на все каналы", "❗ You haven't joined all channels yet"),
    "sub_ok": ("✅ Rahmat! Obuna tasdiqlandi.", "✅ Спасибо! Подписка подтверждена.", "✅ Thanks! Subscription confirmed."),
    "sub_unverified": (
        "⚠️ Ba'zi kanallarni tekshirib bo'lmadi (admin sozlamasi muammosi): {names}",
        "⚠️ Не удалось проверить некоторые каналы (проблема настройки): {names}",
        "⚠️ Could not verify some channels (admin setup issue): {names}",
    ),
    "search_prompt": ("🔎 Kontent <b>kodi</b> yoki <b>nomini</b> yuboring:", "🔎 Отправьте <b>код</b> или <b>название</b>:", "🔎 Send a content <b>code</b> or <b>title</b>:"),
    "nothing_found": ("😕 Hech narsa topilmadi.", "😕 Ничего не найдено.", "😕 Nothing found."),
    "did_you_mean": ("🤔 Balki quyidagilarni qidirgandirsiz:", "🤔 Возможно, вы искали:", "🤔 Did you mean:"),
    "code_not_found": ("😕 Bu kod bo'yicha kontent topilmadi.", "😕 Контент с таким кодом не найден.", "😕 No content with this code."),
    "list_search": ("🔎 <b>Qidiruv:</b> {arg}", "🔎 <b>Поиск:</b> {arg}", "🔎 <b>Search:</b> {arg}"),
    "list_popular": ("🔥 <b>Eng mashhurlar</b>", "🔥 <b>Самое популярное</b>", "🔥 <b>Most popular</b>"),
    "list_downloads": ("📥 <b>Eng ko'p yuklab olinganlar</b>", "📥 <b>Больше всего загрузок</b>", "📥 <b>Most downloaded</b>"),
    "list_views": ("👁 <b>Eng ko'p ko'rilganlar</b>", "👁 <b>Больше всего просмотров</b>", "👁 <b>Most viewed</b>"),
    "list_new": ("🆕 <b>Yangi qo'shilganlar</b>", "🆕 <b>Новинки</b>", "🆕 <b>New additions</b>"),
    "list_rated": ("⭐ <b>Eng yuqori reytingdagilar</b>", "⭐ <b>Самый высокий рейтинг</b>", "⭐ <b>Top rated</b>"),
    "list_week": ("📈 <b>Haftalik trend</b>", "📈 <b>Тренды недели</b>", "📈 <b>Weekly trend</b>"),
    "list_month": ("📅 <b>Oylik trend</b>", "📅 <b>Тренды месяца</b>", "📅 <b>Monthly trend</b>"),
    "list_genre": ("🎭 <b>Janr:</b> {arg}", "🎭 <b>Жанр:</b> {arg}", "🎭 <b>Genre:</b> {arg}"),
    "list_fav": ("❤️ <b>Sevimlilar</b>", "❤️ <b>Избранное</b>", "❤️ <b>Favorites</b>"),
    "list_hist": ("🕘 <b>Ko'rish tarixi</b>", "🕘 <b>История просмотров</b>", "🕘 <b>Watch history</b>"),
    "list_dl": ("📥 <b>Yuklab olish tarixi</b>", "📥 <b>История загрузок</b>", "📥 <b>Download history</b>"),
    "list_rec": ("🎯 <b>Siz uchun tavsiyalar</b>", "🎯 <b>Рекомендации для вас</b>", "🎯 <b>Recommended for you</b>"),
    "list_footer": ("Jami: {total} • Sahifa {page}/{pages}", "Всего: {total} • Страница {page}/{pages}", "Total: {total} • Page {page}/{pages}"),
    "empty_list": ("📭 Bu yerda hozircha hech narsa yo'q.", "📭 Здесь пока ничего нет.", "📭 Nothing here yet."),
    "popular_menu": ("🔥 Qaysi reytingni ko'rasiz?", "🔥 Какой рейтинг показать?", "🔥 Which ranking?"),
    "genres_title": ("🎭 <b>Janrni tanlang:</b>", "🎭 <b>Выберите жанр:</b>", "🎭 <b>Choose a genre:</b>"),
    "no_genres": ("Hozircha janrlar yo'q.", "Жанров пока нет.", "No genres yet."),
    "ty_all": ("Hammasi", "Все", "All"), "ty_movie": ("Kino", "Кино", "Movie"), "ty_anime": ("Anime", "Аниме", "Anime"),
    "ty_series": ("Serial", "Сериал", "Series"), "ty_cartoon": ("Multfilm", "Мультфильм", "Cartoon"),
    "p_popular": ("🔥 Eng mashhur", "🔥 Популярные", "🔥 Popular"), "p_rated": ("⭐ Yuqori reyting", "⭐ Лучший рейтинг", "⭐ Top rated"),
    "p_week": ("📈 Haftalik trend", "📈 Неделя", "📈 Weekly"), "p_month": ("📅 Oylik trend", "📅 Месяц", "📅 Monthly"),
    "lbl_code": ("🆔 Kod", "🆔 Код", "🆔 Code"), "lbl_type": ("📂 Turi", "📂 Тип", "📂 Type"), "lbl_genre": ("🎭 Janr", "🎭 Жанр", "🎭 Genre"),
    "lbl_year": ("📅 Yili", "📅 Год", "📅 Year"), "lbl_country": ("🌍 Davlat", "🌍 Страна", "🌍 Country"),
    "lbl_duration": ("⏱ Davomiyligi", "⏱ Длительность", "⏱ Duration"), "lbl_language": ("🗣 Til", "🗣 Язык", "🗣 Language"),
    "lbl_quality": ("🎞 Sifat", "🎞 Качество", "🎞 Quality"), "lbl_rating": ("⭐ Reyting", "⭐ Рейтинг", "⭐ Rating"),
    "lbl_views": ("👁 Ko'rilgan", "👁 Просмотры", "👁 Views"), "lbl_downloads": ("📥 Yuklangan", "📥 Загрузки", "📥 Downloads"),
    "lbl_seasons": ("📺 Mavsumlar/Qismlar", "📺 Сезоны/Серии", "📺 Seasons/Episodes"), "minutes": ("daqiqa", "мин", "min"),
    "ratings_n": ("{n} ta baho", "{n} оценок", "{n} votes"),
    "type_movie": ("🎬 Kino", "🎬 Фильм", "🎬 Movie"), "type_series": ("📺 Serial", "📺 Сериал", "📺 Series"),
    "type_anime": ("🎌 Anime", "🎌 Аниме", "🎌 Anime"), "type_cartoon": ("🧸 Multfilm", "🧸 Мультфильм", "🧸 Cartoon"),
    "btn_watch": ("▶️ Ko'rish", "▶️ Смотреть", "▶️ Watch"), "btn_download": ("📥 Yuklab olish", "📥 Скачать", "📥 Download"),
    "btn_fav": ("❤️ Sevimlilarga", "❤️ В избранное", "❤️ Add to favorites"), "btn_unfav": ("💔 Sevimlilardan olib tashlash", "💔 Убрать из избранного", "💔 Remove favorite"),
    "btn_share": ("🔗 Ulashish", "🔗 Поделиться", "🔗 Share"), "btn_back": ("⬅️ Orqaga", "⬅️ Назад", "⬅️ Back"),
    "btn_rate": ("⭐ Baholash", "⭐ Оценить", "⭐ Rate"), "btn_comments": ("💬 Izohlar", "💬 Комментарии", "💬 Comments"),
    "btn_report": ("🚨 Shikoyat", "🚨 Жалоба", "🚨 Report"), "btn_resume": ("⏯ Davom ettirish ({ep})", "⏯ Продолжить ({ep})", "⏯ Resume ({ep})"),
    "btn_home": ("🏠 Menyu", "🏠 Меню", "🏠 Menu"), "btn_prev": ("⏮ Oldingi", "⏮ Пред.", "⏮ Prev"), "btn_next": ("Keyingi ⏭", "След. ⏭", "Next ⏭"),
    "btn_episodes": ("📋 Qismlar", "📋 Серии", "📋 Episodes"), "btn_comment_add": ("✍️ Izoh yozish", "✍️ Написать", "✍️ Write comment"),
    "btn_as_doc": ("📥 Hujjat sifatida", "📥 Как файл", "📥 As file"), "btn_cancel": ("❌ Bekor qilish", "❌ Отмена", "❌ Cancel"),
    "choose_season": ("📺 Mavsumni tanlang:", "📺 Выберите сезон:", "📺 Choose a season:"),
    "choose_episode": ("📋 <b>{title}</b>\nQismni tanlang:", "📋 <b>{title}</b>\nВыберите серию:", "📋 <b>{title}</b>\nChoose an episode:"),
    "choose_quality": ("🎞 Sifatni tanlang:", "🎞 Выберите качество:", "🎞 Choose quality:"),
    "season_n": ("{n}-mavsum", "Сезон {n}", "Season {n}"), "episode_n": ("{n}-qism", "Серия {n}", "Episode {n}"),
    "media_none": ("😕 Bu kontent uchun media hali yuklanmagan.", "😕 Для этого контента медиа ещё не загружено.", "😕 No media uploaded for this content yet."),
    "media_error": ("⚠️ Faylni yuborib bo'lmadi. Admin xabardor qilindi, keyinroq urinib ko'ring.", "⚠️ Не удалось отправить файл. Админ уведомлён, попробуйте позже.", "⚠️ Couldn't send the file. Admins were notified, try later."),
    "media_too_big": ("⚠️ Fayl Telegram limitidan katta. Tashqi havola orqali ko'ring:", "⚠️ Файл больше лимита Telegram. Откройте по ссылке:", "⚠️ File exceeds Telegram limits. Open via link:"),
    "btn_external": ("🌐 Tashqi havola", "🌐 Внешняя ссылка", "🌐 External link"),
    "content_gone": ("😕 Bu kontent mavjud emas yoki olib tashlangan.", "😕 Контент недоступен или удалён.", "😕 This content is unavailable."),
    "fav_added": ("❤️ Sevimlilarga qo'shildi", "❤️ Добавлено в избранное", "❤️ Added to favorites"),
    "fav_removed": ("💔 Sevimlilardan olib tashlandi", "💔 Удалено из избранного", "💔 Removed from favorites"),
    "share_text": ("🔗 Ulashish havolasi:\n{link}", "🔗 Ссылка для отправки:\n{link}", "🔗 Share link:\n{link}"),
    "btn_share_send": ("📤 Do'stga yuborish", "📤 Отправить другу", "📤 Send to a friend"),
    "rate_prompt": ("⭐ Bahoni tanlang (1–5):", "⭐ Выберите оценку (1–5):", "⭐ Choose a rating (1–5):"),
    "rate_thanks": ("✅ Bahoyingiz uchun rahmat: {v}⭐", "✅ Спасибо за оценку: {v}⭐", "✅ Thanks for rating: {v}⭐"),
    "comment_prompt": ("✍️ Izohingizni yozing (bekor qilish: /cancel):", "✍️ Напишите комментарий (отмена: /cancel):", "✍️ Write your comment (cancel: /cancel):"),
    "comment_saved": ("✅ Izohingiz saqlandi", "✅ Комментарий сохранён", "✅ Comment saved"),
    "comments_title": ("💬 <b>Izohlar:</b>", "💬 <b>Комментарии:</b>", "💬 <b>Comments:</b>"),
    "no_comments": ("Hozircha izohlar yo'q.", "Комментариев пока нет.", "No comments yet."),
    "report_prompt": ("🚨 Muammo turini tanlang:", "🚨 Выберите тип проблемы:", "🚨 Choose the problem type:"),
    "rp_broken": ("Video ishlamayapti", "Видео не работает", "Video doesn't work"), "rp_wrong": ("Noto'g'ri ma'lumot", "Неверная информация", "Wrong information"),
    "rp_other": ("Boshqa", "Другое", "Other"),
    "report_sent": ("✅ Shikoyatingiz adminlarga yuborildi. Rahmat!", "✅ Жалоба отправлена админам. Спасибо!", "✅ Your report was sent to admins. Thanks!"),
    "profile": (
        "👤 <b>Mening profilim</b>\n\n🆔 Telegram ID: <code>{tg_id}</code>\n👤 Ism: {name}\n🔗 Username: {username}\n📅 Ro'yxatdan o'tgan: {joined}\n\n👁 Ko'rgan kontentlar: <b>{views}</b>\n📥 Yuklab olganlar: <b>{downloads}</b>\n❤️ Sevimlilar: <b>{favorites}</b>\n📈 So'nggi 7 kunda ko'rishlar: <b>{week_views}</b>\n⭐ Bergan baholar: <b>{ratings}</b>",
        "👤 <b>Мой профиль</b>\n\n🆔 Telegram ID: <code>{tg_id}</code>\n👤 Имя: {name}\n🔗 Username: {username}\n📅 Регистрация: {joined}\n\n👁 Просмотрено: <b>{views}</b>\n📥 Скачано: <b>{downloads}</b>\n❤️ Избранное: <b>{favorites}</b>\n📈 Просмотров за 7 дней: <b>{week_views}</b>\n⭐ Оценок: <b>{ratings}</b>",
        "👤 <b>My profile</b>\n\n🆔 Telegram ID: <code>{tg_id}</code>\n👤 Name: {name}\n🔗 Username: {username}\n📅 Joined: {joined}\n\n👁 Watched: <b>{views}</b>\n📥 Downloaded: <b>{downloads}</b>\n❤️ Favorites: <b>{favorites}</b>\n📈 Views in last 7 days: <b>{week_views}</b>\n⭐ Ratings given: <b>{ratings}</b>",
    ),
    "btn_favs": ("❤️ Sevimlilar", "❤️ Избранное", "❤️ Favorites"), "btn_history": ("🕘 Ko'rish tarixi", "🕘 История", "🕘 Watch history"),
    "btn_dl_history": ("📥 Yuklab olish tarixi", "📥 Загрузки", "📥 Downloads"), "btn_settings": ("⚙️ Sozlamalar", "⚙️ Настройки", "⚙️ Settings"),
    "btn_notifs": ("🔔 Bildirishnomalar", "🔔 Уведомления", "🔔 Notifications"), "btn_lang": ("🌐 Tilni tanlash", "🌐 Язык", "🌐 Language"),
    "btn_clear": ("🗑 Tarixni tozalash", "🗑 Очистить историю", "🗑 Clear history"), "btn_recs": ("🎯 Tavsiyalar", "🎯 Рекомендации", "🎯 Recommendations"),
    "settings_title": ("⚙️ <b>Sozlamalar</b>\n🌐 Til: {lang}\n🔔 Bildirishnomalar: {notif}", "⚙️ <b>Настройки</b>\n🌐 Язык: {lang}\n🔔 Уведомления: {notif}", "⚙️ <b>Settings</b>\n🌐 Language: {lang}\n🔔 Notifications: {notif}"),
    "on": ("yoqilgan ✅", "включены ✅", "on ✅"), "off": ("o'chirilgan ❌", "выключены ❌", "off ❌"),
    "btn_notif_toggle": ("🔔 Bildirishnomani almashtirish", "🔔 Переключить уведомления", "🔔 Toggle notifications"),
    "choose_lang": ("🌐 Tilni tanlang:", "🌐 Выберите язык:", "🌐 Choose language:"),
    "lang_changed": ("✅ Til o'zgartirildi", "✅ Язык изменён", "✅ Language changed"),
    "notifs_title": ("🔔 <b>So'nggi bildirishnomalar:</b>", "🔔 <b>Последние уведомления:</b>", "🔔 <b>Recent notifications:</b>"),
    "no_notifs": ("Bildirishnomalar yo'q.", "Уведомлений нет.", "No notifications."),
    "confirm_clear": ("🗑 Ko'rish va yuklab olish tarixi butunlay o'chiriladi. Davom etasizmi?", "🗑 История просмотров и загрузок будет удалена. Продолжить?", "🗑 Watch and download history will be erased. Continue?"),
    "btn_yes": ("✅ Ha", "✅ Да", "✅ Yes"), "btn_no": ("❌ Yo'q", "❌ Нет", "❌ No"),
    "cleared": ("✅ Tarix tozalandi", "✅ История очищена", "✅ History cleared"),
    "blocked": ("🚫 Siz botdan foydalanishdan bloklangansiz.", "🚫 Вы заблокированы.", "🚫 You are blocked."),
    "throttled": ("⏳ Iltimos, sekinroq.", "⏳ Помедленнее, пожалуйста.", "⏳ Please slow down."),
    "err_generic": ("⚠️ Xatolik yuz berdi. Keyinroq urinib ko'ring.", "⚠️ Произошла ошибка. Попробуйте позже.", "⚠️ Something went wrong. Try again later."),
    "cancelled": ("❌ Bekor qilindi", "❌ Отменено", "❌ Cancelled"),
    "send_text_only": ("✍️ Iltimos, matn yuboring.", "✍️ Отправьте текст.", "✍️ Please send text."),
}


def t(lang: str, key: str, **kw) -> str:
    row = T.get(key)
    if row is None:
        return key
    text = row[_IDX.get(lang, 0)]
    return text.format(**kw) if kw else text


def all_labels(key: str) -> set[str]:
    return set(T[key])


def lang_valid(lang: str) -> bool:
    return lang in _IDX
