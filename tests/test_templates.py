"""Web panel shablonlarini soxta ma'lumot bilan render qilish (faqat Jinja2 kerak)."""
import datetime as dt
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

import jinja2

TEMPLATES = Path(__file__).resolve().parent.parent / "admin" / "templates"


class TemplateRenderTests(unittest.TestCase):
    def setUp(self):
        self.env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), autoescape=True)
        now = dt.datetime.now()
        self.now = now
        self.base = dict(ctx=NS(name="A", role_title="Owner", level=100, is_owner=True, has=lambda p: True), csrf="t",
                         flashes=[{"t": "ok", "k": "ok"}], nav=[("/", "Dash")], path="/",
                         STATUS_LABELS={s: s for s in ("draft", "pending", "approved", "rejected", "published", "archived")})
        self.genre = NS(id=1, name="Action")
        self.content = NS(id=1, code=10001, title="Naruto", original_title=None, description="x", content_type="anime", year=2002,
                          country="JP", duration_minutes=24, rating=8.5, language="JP", poster_file_id=None, status="published",
                          views_count=3, downloads_count=1, media_broken=False, qualities=["720p"],
                          media={"720p": {"file_id": "f", "url": None}}, genres=[self.genre])

    def render(self, name, **kw):
        data = {**self.base, **kw}
        if name in ("login.html", "error.html"):
            data["ctx"] = None
        return self.env.get_template(name).render(**data)

    def test_all_templates_compile(self):
        for f in TEMPLATES.glob("*.html"):
            self.env.get_template(f.name)

    def test_login_and_error(self):
        self.assertIn("Kirish", self.render("login.html"))
        self.assertIn("403", self.render("error.html", code=403, detail="x"))

    def test_content_form_new_and_edit(self):
        new = self.render("content_form.html", c=None, genres=[self.genre], types=["movie"], selected=[], eps=[], allowed=[])
        self.assertIn("Yangi kontent", new)
        ep = NS(id=1, number=1, title=None, qualities=["720p"], media_broken=False, views_count=0)
        edit = self.render("content_form.html", c=self.content, genres=[self.genre], types=["anime"], selected=[1], eps=[(1, ep)],
                           allowed=["archived"], can_edit=True, can_delete=True)
        self.assertIn("Naruto", edit)
        self.assertIn("Qismlar", edit)

    def test_dashboard(self):
        d = dict(users_total=1, users_today=1, users_week=1, users_month=1, active_24h=1, active_7d=1, blocked=0, contents_total=1,
                 movies=0, anime=1, pending=0, views_total=1, downloads_total=1, open_reports=0,
                 top_content=[{"code": 1, "title": "N", "views": 1, "downloads": 1}],
                 recent_logs=[NS(created_at=self.now, actor_name="a", action="x", target="1")])
        series = {"labels": ["2026-12-01"], "users": [1], "views": [2], "downloads": [3]}
        html = self.render("dashboard.html", d=d, series=series)
        self.assertIn("Jami foydalanuvchilar", html)


if __name__ == "__main__":
    unittest.main()
