from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message, TelegramObject


class HasPerm(BaseFilter):
    """Handler faqat berilgan ruxsatlardan kamida bittasiga ega admin uchun ishlaydi."""

    def __init__(self, *codes: str):
        self.codes = codes

    async def __call__(self, event: TelegramObject, admin=None) -> bool:
        return admin is not None and any(admin.has(c) for c in self.codes)


class IsAdmin(BaseFilter):
    async def __call__(self, event: TelegramObject, admin=None) -> bool:
        return admin is not None
