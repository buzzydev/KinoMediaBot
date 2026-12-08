"""Adminlar, rollar, ruxsatlar, audit log va boshlang'ich (seed) ma'lumotlar."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Admin, AdminLog, BotSetting, Genre, Permission, Role, RolePermission
from services import rbac
from services.settings_service import DEFAULTS

log = logging.getLogger(__name__)

OWNER_IDS: set[int] = set()  # ADMIN_IDS - bu odamlar doim Bosh admin, hech kim ularni o'zgartira olmaydi

DEFAULT_GENRES = ["Action", "Adventure", "Comedy", "Drama", "Fantasy", "Horror", "Romance", "Sci-Fi",
                  "Thriller", "Mystery", "Animation", "Historical", "Documentary"]


def set_owner_ids(ids) -> None:
    OWNER_IDS.clear()
    OWNER_IDS.update(int(i) for i in ids)


@dataclass
class AdminCtx:
    telegram_id: int
    name: str
    role_name: str
    role_title: str
    level: int
    is_owner: bool
    perms: frozenset = field(default_factory=frozenset)
    admin_id: int | None = None

    def has(self, code: str) -> bool:
        return self.is_owner or code in self.perms


def owner_ctx(telegram_id: int, name: str = "Owner") -> AdminCtx:
    return AdminCtx(telegram_id, name, rbac.OWNER_ROLE, rbac.DEFAULT_ROLES[rbac.OWNER_ROLE]["title"],
                    100, True, frozenset(rbac.PERMISSIONS))


def ctx_from_admin(admin: Admin) -> AdminCtx:
    is_owner = admin.role.name == rbac.OWNER_ROLE or admin.telegram_id in OWNER_IDS
    perms = frozenset(p.code for p in admin.role.permissions)
    if is_owner:
        perms = frozenset(rbac.PERMISSIONS)
    return AdminCtx(admin.telegram_id, admin.name, admin.role.name, admin.role.title,
                    100 if is_owner else admin.role.level, is_owner, perms, admin.id)


async def get_admin_ctx(session: AsyncSession, telegram_id: int) -> AdminCtx | None:
    admin = (await session.execute(select(Admin).where(Admin.telegram_id == telegram_id))).scalar_one_or_none()
    if admin is not None:
        return ctx_from_admin(admin)
    if telegram_id in OWNER_IDS:
        return owner_ctx(telegram_id)
    return None


async def log_action(session: AsyncSession, actor: AdminCtx | None, action: str, target: str = "",
                     details: str = "", source: str = "bot") -> None:
    session.add(AdminLog(actor_telegram_id=actor.telegram_id if actor else None,
                         actor_name=actor.name if actor else "system", action=action,
                         target=str(target)[:255], details=details[:2000], source=source))
    await session.flush()


async def seed_defaults(session: AsyncSession, owner_ids) -> None:
    """Idempotent: ruxsatlar, standart rollar, owner adminlar, janrlar, sozlamalar."""
    set_owner_ids(owner_ids)
    existing = {p.code: p for p in (await session.execute(select(Permission))).scalars()}
    for code, desc in rbac.PERMISSIONS.items():
        if code not in existing:
            existing[code] = Permission(code=code, description=desc)
            session.add(existing[code])
        else:
            existing[code].description = desc
    await session.flush()

    roles = {r.name: r for r in (await session.execute(select(Role))).scalars()}
    for name, spec in rbac.DEFAULT_ROLES.items():
        role = roles.get(name)
        if role is None:
            role = Role(name=name, title=spec["title"], level=spec["level"], is_system=True)
            role.permissions = [existing[c] for c in spec["perms"]]
            session.add(role)
            roles[name] = role
        elif name == rbac.OWNER_ROLE:  # owner doim barcha (shu jumladan yangi) ruxsatlarga ega
            role.permissions = [existing[c] for c in rbac.PERMISSIONS]
    await session.flush()

    owner_role = roles[rbac.OWNER_ROLE]
    for tg_id in owner_ids:
        admin = (await session.execute(select(Admin).where(Admin.telegram_id == tg_id))).scalar_one_or_none()
        if admin is None:
            session.add(Admin(telegram_id=tg_id, name="Bosh admin", role_id=owner_role.id))
        elif admin.role_id != owner_role.id:
            admin.role_id = owner_role.id  # ADMIN_IDS dagilarni hech kim pasaytira olmaydi

    have_genres = {g.name for g in (await session.execute(select(Genre))).scalars()}
    for name in DEFAULT_GENRES:
        if name not in have_genres:
            session.add(Genre(name=name))
    have_settings = {s.key for s in (await session.execute(select(BotSetting))).scalars()}
    for key, value in DEFAULTS.items():
        if key not in have_settings:
            session.add(BotSetting(key=key, value=value))
    await session.flush()


async def list_roles(session: AsyncSession) -> list[Role]:
    return list((await session.execute(select(Role).order_by(Role.level.desc(), Role.id))).scalars())


async def list_admins(session: AsyncSession) -> list[Admin]:
    return list((await session.execute(select(Admin).order_by(Admin.id))).scalars())


async def assign_admin(session: AsyncSession, actor: AdminCtx, telegram_id: int, role_id: int, name: str = "",
                       source: str = "bot") -> tuple[bool, str]:
    if not actor.has("admins.manage"):
        return False, "Ruxsat yo'q"
    role = await session.get(Role, role_id)
    if role is None:
        return False, "Rol topilmadi"
    if not rbac.can_grant_role(actor.level, role.level, role.name == rbac.OWNER_ROLE):
        return False, "Bu rolni berish huquqingiz yo'q"
    if telegram_id in OWNER_IDS:
        return False, "Bosh adminni o'zgartirib bo'lmaydi"
    admin = (await session.execute(select(Admin).where(Admin.telegram_id == telegram_id))).scalar_one_or_none()
    if admin is None:
        admin = Admin(telegram_id=telegram_id, name=name or str(telegram_id), role_id=role.id, added_by=actor.telegram_id)
        session.add(admin)
        await log_action(session, actor, "admin.assign", telegram_id, f"role={role.name}", source)
    else:
        if not rbac.can_manage_admin(actor.level, admin.role.level, admin.role.name == rbac.OWNER_ROLE):
            return False, "Bu adminni boshqarish huquqingiz yo'q"
        old = admin.role.name
        admin.role_id = role.id
        await log_action(session, actor, "admin.role_change", telegram_id, f"{old} -> {role.name}", source)
    await session.flush()
    return True, "Saqlandi"


async def remove_admin(session: AsyncSession, actor: AdminCtx, telegram_id: int, source: str = "bot") -> tuple[bool, str]:
    if not actor.has("admins.manage"):
        return False, "Ruxsat yo'q"
    if telegram_id in OWNER_IDS:
        return False, "Bosh adminni o'chirib bo'lmaydi"
    admin = (await session.execute(select(Admin).where(Admin.telegram_id == telegram_id))).scalar_one_or_none()
    if admin is None:
        return False, "Admin topilmadi"
    if not rbac.can_manage_admin(actor.level, admin.role.level, admin.role.name == rbac.OWNER_ROLE):
        return False, "Bu adminni o'chirish huquqingiz yo'q"
    await session.delete(admin)
    await log_action(session, actor, "admin.remove", telegram_id, "", source)
    await session.flush()
    return True, "Admin olib tashlandi"


async def save_role(session: AsyncSession, actor: AdminCtx, role_id: int | None, name: str, title: str,
                    level: int, perm_codes: list[str], source: str = "web") -> tuple[bool, str]:
    if not actor.has("roles.manage"):
        return False, "Ruxsat yo'q"
    name = name.strip().lower().replace(" ", "_")
    if not name or not title.strip():
        return False, "Nom va sarlavha kerak"
    if level >= actor.level or level < 1:
        return False, f"Daraja 1 dan {actor.level - 1} gacha bo'lishi kerak"
    perm_codes = [c for c in perm_codes if c in rbac.PERMISSIONS and (actor.is_owner or actor.has(c))]
    perms = {p.code: p for p in (await session.execute(select(Permission))).scalars()}
    if role_id:
        role = await session.get(Role, role_id)
        if role is None or role.name == rbac.OWNER_ROLE:
            return False, "Bu rolni o'zgartirib bo'lmaydi"
        if role.level >= actor.level:
            return False, "O'zingizdan yuqori rolni o'zgartira olmaysiz"
        role.title, role.level = title.strip(), level
    else:
        if (await session.execute(select(Role).where(Role.name == name))).scalar_one_or_none():
            return False, "Bunday nomli rol bor"
        role = Role(name=name, title=title.strip(), level=level, is_system=False)
        session.add(role)
    role.permissions = [perms[c] for c in perm_codes]
    await log_action(session, actor, "role.save", name, ",".join(perm_codes), source)
    await session.flush()
    return True, "Rol saqlandi"


async def delete_role(session: AsyncSession, actor: AdminCtx, role_id: int, source: str = "web") -> tuple[bool, str]:
    if not actor.has("roles.manage"):
        return False, "Ruxsat yo'q"
    role = await session.get(Role, role_id)
    if role is None or role.is_system:
        return False, "Tizim rolini o'chirib bo'lmaydi"
    used = (await session.execute(select(Admin.id).where(Admin.role_id == role_id).limit(1))).first()
    if used:
        return False, "Bu rolga adminlar biriktirilgan"
    await session.delete(role)
    await log_action(session, actor, "role.delete", role.name, "", source)
    await session.flush()
    return True, "Rol o'chirildi"


async def notify_targets(session: AsyncSession, perm: str) -> list[int]:
    """Berilgan ruxsatga ega adminlarning (va barcha owner'larning) Telegram ID'lari."""
    ids = set(OWNER_IDS)
    for a in await list_admins(session):
        if a.role.name == rbac.OWNER_ROLE or perm in {p.code for p in a.role.permissions}:
            ids.add(a.telegram_id)
    return sorted(ids)
