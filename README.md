# 🎬 KINO & ANIME Telegram bot platformasi

Bitta **umumiy katalog** (kino, serial, anime, multfilm), majburiy obuna, RBAC ierarxiyali admin tizimi, kontent tasdiqlash oqimi,
Telegram ichidagi admin menyu **va** zamonaviy Web Dashboard. Texnologiyalar: Python 3.12, aiogram 3, SQLAlchemy 2 (async),
PostgreSQL, Alembic, FastAPI + Jinja2, Docker, Railway.

> ⚖️ Bot faqat **admin yuklagan yoki ruxsati bor** kontent bilan ishlaydi. Tashqi manbalardan avtomatik yuklab olish funksiyasi yo'q.

---

## 1. Arxitektura (qaysi biri barqarorroq?)

**Tavsiya: bitta Railway service (`RUN_MODE=all`).** Bitta jarayonda: FastAPI web panel + bot (long polling) + fon vazifalari
(xabar tarqatish navbati, kunlik backup, heartbeat). Sabablari: bitta deploy, bitta health-check (`/health`), eng arzon va oddiy.

Ikki service ham mumkin (bir xil `DATABASE_URL` bilan): `RUN_MODE=web` va `RUN_MODE=bot`. Ular DB orqali muloqot qiladi
(xabar tarqatish navbati `broadcast_campaigns`, bot holati `bot_heartbeat`), shuning uchun alohida ishlashi xavfsiz.
Bot-only service'da web yo'q, shuning uchun unga Railway healthcheck qo'ymang.

```
Telegram ──polling──▶ bot/ (handlers, middleware) ─┐
                                                   ├─▶ services/ ─▶ database/ (SQLAlchemy) ─▶ PostgreSQL
Brauzer ───HTTPS────▶ admin/web.py (FastAPI) ──────┘
Fon: broadcast worker · backup scheduler · heartbeat
```

## 2. Papka tuzilishi

```
KINO_ANIME_BOT/
├─ main.py            # kirish nuqtasi (RUN_MODE: all|web|bot)
├─ bot.py             # faqat bot rejimi (RUN_MODE=bot)
├─ Dockerfile · railway.toml · requirements.txt · requirements-dev.txt · .env.example · .gitignore
├─ alembic.ini · migrations/ (env.py, versions/0001_initial.py)
├─ app/        config.py (env), utils.py, logging_setup.py
├─ database/   base.py (engine/session), models.py (24 jadval)
├─ services/   rbac · security · textutil · texts(uz/ru/en) · catalog · content_admin · admin_service · users
│              subscription · stats · broadcast · backup · monitoring · settings_service
├─ bot/        factory.py · middleware.py (flood, DB, user, obuna) · filters.py · callbacks.py · states.py
│  └─ handlers/ user.py · admin_panel.py · admin_flows.py
├─ admin/      web.py (routes + API) · templates/ · static/ (dark/light, responsive)
└─ tests/      test_pure_logic.py · test_templates.py · test_db_services.py (+ conftest.py)
```

## 3. Environment Variables

| O'zgaruvchi | Majburiy | Izoh |
|---|---|---|
| `BOT_TOKEN` | ✅ | @BotFather tokeni |
| `DATABASE_URL` | ✅ | Railway Postgres: `${{Postgres.DATABASE_URL}}`. `postgres://`/`postgresql://`/`?sslmode=` avtomatik to'g'rilanadi |
| `ADMIN_IDS` | ✅ (bot) | Bosh admin(lar) Telegram ID, vergul bilan. Bu odamlar **o'zgartirib/o'chirib bo'lmaydigan** owner'lar |
| `WEB_SECRET_KEY` | ✅ (web) | ≥16 belgi tasodifiy |
| `WEB_USERNAME` / `WEB_PASSWORD` | ✅ (web) | Owner uchun web login |
| `REDIS_URL` | – | Bor bo'lsa FSM holati Redis'da (restartdan keyin yo'qolmaydi) |
| `TIMEZONE` | – | `Asia/Tashkent` |
| `BACKUP_STORAGE_URL` | – | Backup yuklanadigan URL (HTTP PUT). `/` bilan tugasa fayl nomi qo'shiladi, yoki `{name}` ishlating |
| `BACKUP_RETENTION_DAYS` | – | `7` |
| `BACKUP_DIR`, `BACKUP_HOUR` | – | `/tmp/backups`, `3` (mahalliy soat) |
| `BACKUP_SEND_TO_OWNER` | – | `true`: backup faylini birinchi `ADMIN_IDS` ga Telegram'da yuboradi (≤49 MB) |
| `RUN_MODE` | – | `all` (default) / `web` / `bot` |
| `WEB_HTTPS_ONLY` | – | Railway'da `true` (cookie faqat HTTPS) |
| `PER_PAGE`, `RATE_LIMIT_SECONDS`, `LOG_LEVEL` | – | 6, 0.6, INFO |

`PORT` ni Railway o'zi beradi. Maxfiy ma'lumotlar kodda yo'q — hammasi env orqali.

## 4. Railway'ga joylash

1. Loyihani GitHub'ga yuklang (`.env` yuklanmaydi — `.gitignore`da).
2. Railway → **New Project → Deploy from GitHub repo**.
3. Loyihaga **+ New → Database → PostgreSQL** qo'shing.
4. Bot service → **Variables**: yuqoridagi jadvaldan `BOT_TOKEN`, `ADMIN_IDS`, `WEB_SECRET_KEY`, `WEB_USERNAME`, `WEB_PASSWORD`,
   `WEB_HTTPS_ONLY=true` va `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (reference).
5. **Settings → Networking → Generate Domain** (web panel manzili).
6. Deploy. `railway.toml` start buyrug'i: `alembic upgrade head && python main.py` (migratsiya avtomatik), healthcheck `/health`.
7. Log'larda `Bot ishga tushdi: @...` ni ko'rasiz. Domen + `/login` → web panel.

⚠️ Railway fayl tizimi **vaqtinchalik**: backup/media faqat diskka tayanmasin. Media Telegram `file_id` sifatida saqlanadi;
backup uchun `BACKUP_STORAGE_URL` yoki `BACKUP_SEND_TO_OWNER=true` ishlating.
Backup uchun `pg_dump` kerak — Dockerfile `postgresql-client`ni o'rnatadi.

## 5. Birinchi marta ishga tushirish

1. @BotFather'da bot yarating, token oling. O'z Telegram ID'ingizni (@userinfobot) `ADMIN_IDS`ga yozing.
2. Majburiy obuna kanallarida botni **admin** qiling.
3. Botga `/start`, so'ng `/admin` → **➕ Kontent qo'shish**: nom → tur → janrlar → ma'lumotlar → poster → video/fayl → sifat.
   Serial/anime: kontent yaratilgach **➕ Qism qo'shish** (videolarni ketma-ket yuboring, raqam avtomatik, tugatish `/done`).
4. 📢 Majburiy obuna → kanal qo'shing (@username, ID yoki kanaldan forward). 🎭 Janrlar standart holda yaratiladi.

## 6. Admin tayinlash

- **Bosh admin**: faqat `ADMIN_IDS` orqali (kod/UI orqali o'zgartirilmaydi).
- Telegram: `/admin` → 👮 Adminlar → ➕ Admin tayinlash (ID, keyin rol). Yoki Web: **Adminlar** sahifasi.
- Yangi admin botga oldin `/start` bosgan bo'lishi kerak (xabar olishi uchun).
- Web login: Adminlar sahifasida 🔑 orqali admin uchun login/parol (PBKDF2 hash) o'rnatiladi.
- Rollarni yaratish/tahrirlash (har bir ruxsat alohida): Web → **Rollar**.

| Rol | Daraja | Asosiy huquqlari |
|---|---|---|
| 👑 Bosh admin | 100 | hammasi |
| 🛡 Yordamchi admin | 60 | foydalanuvchilar, kontent (kino+anime), statistika, tarqatish, janrlar, shikoyatlar |
| 🎬 Kino manager | 40 | kino/serial/multfilm: qo'shish, tahrir, o'chirish, tasdiqlash |
| 🎌 Anime manager | 40 | anime: qo'shish, qismlar, mavsumlar, tahrir |
| 📊 Moderator | 30 | foydalanuvchilar, shikoyatlar |
| 🤝 Kino/Anime helper | 20 | faqat tayyorlab **tasdiqlashga yuborish** |

Qoidalar: admin faqat o'zidan **past** darajadagini boshqaradi va faqat o'zidan past rolni beradi; Owner'ni hech kim o'zgartira olmaydi;
admin tayinlash/lavozim o'zgarishi/barcha amallar `admin_logs`ga yoziladi.
Kontent holatlari: Draft → Pending → Approved/Rejected → Published → Archived. Faqat **Published** foydalanuvchiga ko'rinadi.

## 7. Migratsiya buyruqlari

```bash
alembic upgrade head                              # jadvallarni yaratish/yangilash (start buyrug'ida avtomatik)
alembic current                                   # joriy versiya
alembic revision --autogenerate -m "tavsif"       # modellarni o'zgartirgach yangi migratsiya
alembic downgrade -1                              # bitta orqaga
```
`0001_initial` modellar metadata'sidan jadvallarni yaratadi (qayta ishga tushirish xavfsiz). Keyingi o'zgarishlar uchun yangi migratsiya yarating.

## 8. Backup va Restore

- Kunlik avtomatik backup (`BACKUP_HOUR`dan keyin, shu kuni bo'lmagan bo'lsa; restart bo'lsa ham o'tkazib yuborilmaydi): `pg_dump --format=custom`.
- Natija `backup_runs` jadvaliga yoziladi (Web → Backup, Monitoring, bot → 💾 Backup). Xato bo'lsa log + admin panelda ko'rinadi.
- Eski fayllar `BACKUP_RETENTION_DAYS` dan keyin lokal katalogdan o'chiriladi.
- **Restore** (lokal kompyuterda, `psql`/`pg_restore` o'rnatilgan):
```bash
pg_restore --clean --if-exists --no-owner --no-privileges -d "postgresql://USER:PASS@HOST:PORT/DB" backup_YYYYMMDD_HHMMSS.dump
```
Avval bo'sh/yangi bazada sinab ko'ring. Restoredan keyin `alembic upgrade head`.

## 9. Lokal ishga tushirish va testlar

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # to'ldiring; DATABASE_URL lokal PostgreSQL
export $(grep -v '^#' .env | xargs) && alembic upgrade head && python main.py

pytest                                   # hamma testlar (DB testlari SQLite/aiosqlite'da)
python -m unittest tests.test_pure_logic tests.test_templates   # faqat standart kutubxona + Jinja2 kerak
```

## 10. Xavfsizlik

Spam/flood: har foydalanuvchiga min. interval (xabar 0.6 s, tugma 0.35 s) · SQL: faqat ORM/parametrli so'rovlar, LIKE belgilari ekranlanadi ·
Web: PBKDF2 parol hash, imzolangan cookie, CSRF token, login rate-limit (10 daqiqada 6 urinish), HTTPS-only cookie ·
Callback ma'lumotlari tiplangan (`CallbackData`), admin amallari har safar ruxsat bo'yicha qayta tekshiriladi ·
Bloklash/blokdan chiqarish, shikoyat tizimi, xatolar logga yoziladi.

## 11. Ma'lum cheklovlar (ochiq aytiladi)

- Web paneldan **fayl yuklash yo'q**: video/poster Telegram orqali (bot → /admin) yuklanadi; web'da `file_id` yoki tashqi havola kiritiladi.
- Telegram bot fayli ≤2 GB; kattaroq faylga tashqi (ruxsat etilgan) havola ishlatiladi — bot tugma sifatida beradi.
- «Hujjat sifatida yuklash» video `file_id` sifatida qayta yuboriladi (Telegram baribir video ko'rsatishi mumkin); bo'lmasa avtomatik video yuboriladi.
- Admin paneli matnlari faqat o'zbekcha; foydalanuvchi interfeysi uz/ru/en.
- «Yaroqsiz media» faqat **haqiqiy yuborish xatosidan** aniqlanadi (Telegram `file_id`ni oldindan tekshirib bo'lmaydi).
- Obuna tekshiruvi kanalda bot admin bo'lmasa bajarilmaydi: foydalanuvchi bloklanmaydi, xato admin panelda ko'rinadi.
- Haftalik/oylik trend ko'rishlar tarixidan hisoblanadi (hisoblagich dedupe: bir foydalanuvchi/kontent/qism uchun 10 daqiqada 1 marta).
