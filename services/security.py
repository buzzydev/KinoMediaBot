"""Parol hash, CSRF, rate limit - faqat standart kutubxona."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

ITERATIONS = 240_000


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str | None) -> bool:
    try:
        algo, it, salt_b64, hash_b64 = (stored or "").split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(it))
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except Exception:
        return False


def safe_equals(a: str, b: str) -> bool:
    """Vaqtga bog'liq bo'lmagan taqqoslash (env'dagi login/parol uchun)."""
    return hmac.compare_digest(hashlib.sha256(a.encode()).digest(), hashlib.sha256(b.encode()).digest())


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)


class SlidingWindowLimiter:
    """key bo'yicha: window soniya ichida ko'pi bilan limit ta urinish."""

    def __init__(self, limit: int, window: float, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._hits: dict[str, deque] = defaultdict(deque)

    def _prune(self, key: str) -> deque:
        now, q = self.clock(), self._hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def allow(self, key: str) -> bool:
        """Urinishni qayd etadi va ruxsat bo'lsa True qaytaradi."""
        q = self._prune(key)
        if len(q) >= self.limit:
            return False
        q.append(self.clock())
        return True

    def blocked(self, key: str) -> bool:
        return len(self._prune(key)) >= self.limit

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)


class MinIntervalLimiter:
    """Flood control: bir foydalanuvchidan ketma-ket so'rovlar orasida min. interval."""

    def __init__(self, interval: float, clock=time.monotonic, max_keys: int = 50_000):
        self.interval, self.clock, self.max_keys = interval, clock, max_keys
        self._last: dict[int, float] = {}

    def allow(self, key: int) -> bool:
        now = self.clock()
        last = self._last.get(key)
        if last is not None and now - last < self.interval:
            return False
        if len(self._last) > self.max_keys:
            cutoff = now - 60
            self._last = {k: v for k, v in self._last.items() if v > cutoff}
        self._last[key] = now
        return True
