"""DB va tashqi kutubxonasiz ishlaydigan testlar (unittest, pytest ham ishga tushiradi)."""
import unittest

from app.config import load_settings, normalize_database_url, parse_admin_ids, to_libpq_url
from app.utils import clamp_page, escape_like, make_deeplink, paginate_count, parse_start_arg, truncate
from services import rbac
from services.security import MinIntervalLimiter, SlidingWindowLimiter, hash_password, safe_equals, verify_password
from services.textutil import normalize, suggest


class ConfigTests(unittest.TestCase):
    def test_db_url_variants(self):
        self.assertEqual(normalize_database_url("postgres://u:p@h:5432/d"), "postgresql+asyncpg://u:p@h:5432/d")
        self.assertEqual(normalize_database_url("postgresql://u:p@h/d"), "postgresql+asyncpg://u:p@h/d")
        self.assertEqual(
            normalize_database_url("postgresql://u:p@h/d?sslmode=require&channel_binding=require"),
            "postgresql+asyncpg://u:p@h/d?ssl=require",
        )
        self.assertEqual(normalize_database_url("sqlite+aiosqlite:///x.db"), "sqlite+aiosqlite:///x.db")

    def test_libpq(self):
        self.assertEqual(to_libpq_url("postgresql+asyncpg://u:p@h/d?ssl=require"), "postgresql://u:p@h/d?sslmode=require")

    def test_admin_ids(self):
        self.assertEqual(parse_admin_ids("1, 2;3  2 x"), [1, 2, 3])

    def test_validate(self):
        s = load_settings({"BOT_TOKEN": "t", "DATABASE_URL": "postgres://a/b", "ADMIN_IDS": "5",
                           "WEB_SECRET_KEY": "x" * 20, "WEB_USERNAME": "a", "WEB_PASSWORD": "b"})
        self.assertEqual(s.validate(), [])
        self.assertTrue(load_settings({}).validate())


class UtilTests(unittest.TestCase):
    def test_deeplink(self):
        link = make_deeplink("@my_bot", 10245)
        self.assertEqual(link, "https://t.me/my_bot?start=c_10245")
        self.assertEqual(parse_start_arg("c_10245"), 10245)
        self.assertIsNone(parse_start_arg("c_abc"))
        self.assertIsNone(parse_start_arg(None))

    def test_like_escape_and_paging(self):
        self.assertEqual(escape_like("50%_x"), "50\\%\\_x")
        self.assertEqual(paginate_count(0, 6), 1)
        self.assertEqual(paginate_count(13, 6), 3)
        self.assertEqual(clamp_page(99, 13, 6), 3)
        self.assertEqual(clamp_page(-4, 13, 6), 1)
        self.assertEqual(truncate("abcdef", 4), "abc…")


class SearchTests(unittest.TestCase):
    CAND = [(1, "Naruto"), (2, "Interstellar"), (3, "Attack on Titan"), (4, "Shingeki no Kyojin")]

    def test_typos(self):
        self.assertEqual(suggest("narto", self.CAND)[0], 1)
        self.assertEqual(suggest("intersteler", self.CAND)[0], 2)
        self.assertEqual(suggest("atack on titan", self.CAND)[0], 3)
        self.assertEqual(suggest("zzzzqqq", self.CAND), [])

    def test_normalize(self):
        self.assertEqual(normalize("  Attack-on TITAN!! "), "attack on titan")
        self.assertEqual(normalize("O’zbek"), "o zbek")


class SecurityTests(unittest.TestCase):
    def test_password(self):
        h = hash_password("sir123", iterations=1000)
        self.assertTrue(verify_password("sir123", h))
        self.assertFalse(verify_password("boshqa", h))
        self.assertFalse(verify_password("x", None))
        self.assertNotEqual(h, hash_password("sir123", iterations=1000))  # tuz har safar boshqa

    def test_safe_equals(self):
        self.assertTrue(safe_equals("a", "a"))
        self.assertFalse(safe_equals("a", "b"))

    def test_login_limiter(self):
        t = [0.0]
        lim = SlidingWindowLimiter(3, 60, clock=lambda: t[0])
        self.assertTrue(all(lim.allow("ip") for _ in range(3)))
        self.assertFalse(lim.allow("ip"))
        t[0] = 61
        self.assertTrue(lim.allow("ip"))

    def test_flood_control(self):
        t = [0.0]
        lim = MinIntervalLimiter(1.0, clock=lambda: t[0])
        self.assertTrue(lim.allow(1))
        self.assertFalse(lim.allow(1))
        self.assertTrue(lim.allow(2))
        t[0] = 1.5
        self.assertTrue(lim.allow(1))


class RoleHierarchyTests(unittest.TestCase):
    def perms(self, role):
        return set(rbac.DEFAULT_ROLES[role]["perms"])

    def test_owner_has_everything(self):
        self.assertEqual(self.perms("owner"), set(rbac.PERMISSIONS))

    def test_default_role_perms_are_valid(self):
        for name, r in rbac.DEFAULT_ROLES.items():
            for p in r["perms"]:
                self.assertIn(p, rbac.PERMISSIONS, f"{name}:{p}")

    def test_hierarchy(self):
        lv = {n: r["level"] for n, r in rbac.DEFAULT_ROLES.items()}
        self.assertFalse(rbac.can_manage_admin(lv["helper_admin"], lv["owner"], True))   # yordamchi owner'ni boshqara olmaydi
        self.assertFalse(rbac.can_manage_admin(lv["owner"], lv["owner"], True))         # owner'ga hech kim tegmaydi
        self.assertFalse(rbac.can_manage_admin(lv["movie_manager"], lv["helper_admin"])) # pastdagi yuqoridagini emas
        self.assertFalse(rbac.can_manage_admin(lv["moderator"], lv["moderator"]))        # teng daraja ham emas
        self.assertTrue(rbac.can_manage_admin(lv["helper_admin"], lv["movie_helper"]))
        self.assertTrue(rbac.can_manage_admin(lv["owner"], lv["helper_admin"]))

    def test_grant_role(self):
        self.assertFalse(rbac.can_grant_role(60, 100, True))
        self.assertFalse(rbac.can_grant_role(60, 60))
        self.assertTrue(rbac.can_grant_role(60, 20))
        self.assertFalse(rbac.can_grant_role(100, 100, True))

    def test_scopes(self):
        mm, am = self.perms("movie_manager"), self.perms("anime_manager")
        self.assertTrue(rbac.can_content_action(mm, "create", "movie"))
        self.assertFalse(rbac.can_content_action(mm, "create", "anime"))
        self.assertTrue(rbac.can_content_action(am, "edit", "anime"))
        self.assertFalse(rbac.can_content_action(am, "delete", "series"))

    def test_helper_cannot_publish(self):
        h = self.perms("movie_helper")
        self.assertEqual(rbac.initial_status(h), "pending")
        self.assertFalse(rbac.can_transition(h, "pending", "published", "movie"))
        self.assertFalse(rbac.can_transition(h, "draft", "published", "movie"))
        self.assertTrue(rbac.can_transition(h, "draft", "pending", "movie"))
        self.assertFalse(rbac.can_content_action(h, "delete", "movie"))

    def test_manager_flow(self):
        m = self.perms("movie_manager")
        self.assertEqual(rbac.initial_status(m), "published")
        self.assertTrue(rbac.can_transition(m, "pending", "published", "movie"))
        self.assertTrue(rbac.can_transition(m, "pending", "rejected", "movie"))
        self.assertTrue(rbac.can_transition(m, "published", "archived", "movie"))
        self.assertFalse(rbac.can_transition(m, "published", "published", "movie"))
        self.assertFalse(rbac.can_transition(m, "rejected", "published", "movie"))  # avval qaytarish kerak
        self.assertFalse(rbac.can_transition(m, "pending", "published", "anime"))   # boshqa tur

    def test_moderator_no_content_rights(self):
        mod = self.perms("moderator")
        self.assertIsNone(rbac.initial_status(mod))
        self.assertFalse(rbac.can_create_content(mod, "movie"))


if __name__ == "__main__":
    unittest.main()
