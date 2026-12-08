"""Qidiruv uchun matn normallashtirish va xato yozilgan so'zlarga yaqin natijalar (sof mantiq)."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

_WORD = re.compile(r"[^\w]+", re.UNICODE)


def normalize(text: str) -> str:
    text = (text or "").lower().replace("ʻ", "'").replace("’", "'").replace("`", "'")
    return " ".join(w for w in _WORD.split(text) if w)


def similarity(query: str, title: str) -> float:
    q, t = normalize(query), normalize(title)
    if not q or not t:
        return 0.0
    if q == t:
        return 1.0
    scores = [SequenceMatcher(None, q, t).ratio()]
    for word in t.split():
        scores.append(SequenceMatcher(None, q, word).ratio())
    if t.startswith(q) or q in t:
        scores.append(0.9)
    return max(scores)


def suggest(query: str, candidates: list[tuple[int, str]], limit: int = 5, cutoff: float = 0.62) -> list[int]:
    """candidates: (content_id, nom). Eng yaqin id'larni qaytaradi (xato yozilgan so'zlar uchun)."""
    scored: dict[int, float] = {}
    for cid, title in candidates:
        s = similarity(query, title)
        if s >= cutoff and s > scored.get(cid, 0):
            scored[cid] = s
    return [cid for cid, _ in sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]
