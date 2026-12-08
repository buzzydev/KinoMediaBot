"""Faqat bot jarayoni (alohida Railway service sifatida ishlatish uchun)."""
import os
import sys

os.environ["RUN_MODE"] = "bot"

from main import run  # noqa: E402
import asyncio  # noqa: E402

if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
