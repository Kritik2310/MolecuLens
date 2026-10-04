"""Small text/typing helpers."""
from __future__ import annotations

import re
from typing import Any

_TAG = re.compile(r"<[^>]+>")
_STOP = {"the", "and", "with", "type", "disease", "syndrome", "disorder"}


def norm_ws(s: Any) -> str:
    return " ".join(str(s or "").split())


def strip_html(s: Any) -> str:
    return norm_ws(_TAG.sub(" ", str(s or "")))


def as_str(v: Any, default: str = "") -> str:
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return default


def as_list(v: Any) -> list:
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def truncate_sentences(text: Any, max_chars: int = 400) -> str:
    """Shorten text at a sentence boundary when possible."""
    text = norm_ws(text)
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    idx = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if idx >= 80:
        return cut[: idx + 1]
    idx = cut.rfind(" ")
    return (cut[:idx] if idx > 0 else cut).rstrip(",;:") + "..."


def tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(t) > 2 and t not in _STOP}


def name_overlap(a: str, b: str) -> bool:
    """True when two disease/protein names share at least half of the shorter name's tokens."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.5
