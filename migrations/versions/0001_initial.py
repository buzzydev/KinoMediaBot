"""Boshlang'ich schema: barcha jadvallar.

Eslatma: bu migratsiya joriy modellar metadata'sidan jadvallarni yaratadi (checkfirst=True, qayta
ishga tushirish xavfsiz). Keyingi schema o'zgarishlari uchun YANGI migratsiya yarating:
    alembic revision --autogenerate -m "tavsif"
(avtogeneratsiyadan oldin lokal bo'sh bazada `alembic upgrade head` ni ishga tushiring).
"""
from alembic import op

import database.models  # noqa: F401
from database.base import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
