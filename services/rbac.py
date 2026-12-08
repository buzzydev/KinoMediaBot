"""Rollar, ruxsatlar va ierarxiya qoidalari (sof mantiq, DB'siz testlanadi)."""
from __future__ import annotations

OWNER_ROLE = "owner"

PERMISSIONS: dict[str, str] = {
    "content.view_all": "Barcha kontentlarni ko'rish (qoralama/kutilayotganlar ham)",
    "content.create": "Kontent qo'shish (to'g'ridan-to'g'ri)",
    "content.submit": "Kontent tayyorlab, tasdiqlashga yuborish",
    "content.edit": "Kontentni tahrirlash",
    "content.delete": "Kontentni o'chirish",
    "content.approve": "Kontentni tasdiqlash/rad etish/nashr qilish",
    "content.archive": "Kontentni arxivlash",
    "content.bulk": "Kontentni ommaviy yangilash",
    "scope.movie": "Kino/Serial/Multfilm bilan ishlash",
    "scope.anime": "Anime bilan ishlash",
    "users.view": "Foydalanuvchilarni ko'rish",
    "users.block": "Foydalanuvchini bloklash/blokdan chiqarish",
    "reports.manage": "Shikoyatlarni ko'rib chiqish",
    "stats.view": "Statistikani ko'rish",
    "broadcast.send": "Xabar tarqatish",
    "channels.manage": "Majburiy obuna kanallarini boshqarish",
    "genres.manage": "Janrlarni boshqarish",
    "admins.manage": "Adminlarni tayinlash/o'zgartirish/olib tashlash",
    "roles.manage": "Rollar va ruxsatlarni boshqarish",
    "settings.manage": "Bot sozlamalarini o'zgartirish",
    "logs.view": "Audit loglarni ko'rish",
    "backup.manage": "Backup bilan ishlash",
    "monitoring.view": "Monitoring va diagnostika",
}

_CONTENT_MANAGER = [
    "content.view_all", "content.create", "content.edit", "content.delete", "content.approve",
    "content.archive", "content.bulk", "stats.view",
]

DEFAULT_ROLES: dict[str, dict] = {
    OWNER_ROLE: {"title": "👑 Bosh admin", "level": 100, "perms": list(PERMISSIONS)},
    "helper_admin": {
        "title": "🛡 Yordamchi admin", "level": 60,
        "perms": [
            "content.view_all", "content.create", "content.edit", "content.approve", "content.archive",
            "scope.movie", "scope.anime", "users.view", "users.block", "reports.manage", "stats.view",
            "broadcast.send", "genres.manage",
        ],
    },
    "moderator": {
        "title": "📊 Moderator", "level": 30,
        "perms": ["users.view", "users.block", "reports.manage", "content.view_all"],
    },
    "movie_manager": {"title": "🎬 Kino manager", "level": 40, "perms": _CONTENT_MANAGER + ["scope.movie"]},
    "anime_manager": {"title": "🎌 Anime manager", "level": 40, "perms": _CONTENT_MANAGER + ["scope.anime"]},
    "movie_helper": {"title": "🤝 Kino helper", "level": 20, "perms": ["content.submit", "scope.movie"]},
    "anime_helper": {"title": "🤝 Anime helper", "level": 20, "perms": ["content.submit", "scope.anime"]},
}

TYPE_SCOPE = {"movie": "scope.movie", "series": "scope.movie", "cartoon": "scope.movie", "anime": "scope.anime"}

STATUS_LABELS = {
    "draft": "📝 Qoralama", "pending": "⏳ Kutilmoqda", "approved": "✔️ Tasdiqlangan",
    "rejected": "❌ Rad etilgan", "published": "✅ Nashr etilgan", "archived": "📦 Arxiv",
}

# Ruxsat etilgan holat o'tishlari
_TRANSITIONS = {
    "draft": {"pending", "published", "archived"},
    "pending": {"approved", "rejected", "published", "draft"},
    "approved": {"published", "archived", "pending"},
    "rejected": {"draft", "pending", "archived"},
    "published": {"archived", "draft"},
    "archived": {"draft", "published"},
}
_APPROVE_TARGETS = {"approved", "rejected", "published"}


def has_perm(perms, code: str) -> bool:
    return code in perms


def can_manage_admin(actor_level: int, target_level: int, target_is_owner: bool = False) -> bool:
    """Admin faqat o'zidan PASTROQ darajadagi adminni boshqara oladi. Owner'ga hech kim tegmaydi."""
    if target_is_owner:
        return False
    return actor_level > target_level


def can_grant_role(actor_level: int, role_level: int, role_is_owner: bool = False) -> bool:
    """Admin o'zidan past darajali rolnigina bera oladi (owner roli faqat ADMIN_IDS orqali)."""
    if role_is_owner:
        return False
    return role_level < actor_level


def can_access_type(perms, content_type: str) -> bool:
    return TYPE_SCOPE.get(content_type, "scope.movie") in perms


def can_content_action(perms, action: str, content_type: str) -> bool:
    """action: create|edit|delete|approve|archive|submit. Ham amal, ham tur (scope) ruxsati kerak."""
    return f"content.{action}" in perms and can_access_type(perms, content_type)


def can_transition(perms, old: str, new: str, content_type: str) -> bool:
    if new not in _TRANSITIONS.get(old, set()):
        return False
    if not can_access_type(perms, content_type):
        return False
    if new in _APPROVE_TARGETS:
        return "content.approve" in perms
    if new == "archived":
        return "content.archive" in perms
    if new == "pending":
        return "content.submit" in perms or "content.create" in perms
    if new == "draft":
        return "content.submit" in perms or "content.create" in perms or "content.edit" in perms
    return False


def initial_status(perms) -> str | None:
    """Yangi kontent qaysi holatda boshlanadi."""
    if "content.approve" in perms and "content.create" in perms:
        return "published"
    if "content.create" in perms or "content.submit" in perms:
        return "pending"
    return None


def can_create_content(perms, content_type: str) -> bool:
    return ("content.create" in perms or "content.submit" in perms) and can_access_type(perms, content_type)
