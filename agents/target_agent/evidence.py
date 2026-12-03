"""Evidence store, quote verification, and rule-based confidence (no LLM involved)."""
from __future__ import annotations

import difflib
import re
from typing import Optional

from .util import clamp, norm_ws

STUDY_WEIGHT = {
    "curated_database": 0.90, "clinical": 0.85, "in_vivo": 0.75, "in_vitro": 0.65,
    "review": 0.60, "computational": 0.50, "unclear": 0.40,
}
DIRECT_FACTOR = {"direct": 1.0, "indirect": 0.8}
LIT_STUDY_TYPES = set(STUDY_WEIGHT) - {"curated_database"}


def literature_confidence(study_type: str, directness: str) -> float:
    return round(STUDY_WEIGHT[study_type] * DIRECT_FACTOR[directness], 2)


def noisy_or(values: list[float], cap: float = 0.95) -> float:
    """Combine independent supports: 1 - prod(1 - c). Capped so nothing reaches certainty."""
    if not values:
        return 0.0
    p = 1.0
    for v in values:
        p *= 1.0 - clamp(float(v))
    return round(min(cap, 1.0 - p), 2)


def verify_quote(quote: str, text: str, max_len: int = 300) -> Optional[str]:
    """Return a quote that really occurs in `text`, or None.

    Exact (case-insensitive, whitespace-normalised) match first; otherwise accept the
    closest sentence of the text if it is at least 85% similar to what the LLM gave.
    """
    q, t = norm_ws(quote), norm_ws(text)
    if len(q) < 15 or not t:
        return None
    idx = t.lower().find(q.lower())
    found = t[idx: idx + len(q)] if idx >= 0 else None
    if found is None:
        sentences = re.split(r"(?<=[.!?])\s+", t)
        best = max(sentences, key=lambda s: difflib.SequenceMatcher(None, q.lower(), s.lower()).ratio())
        if difflib.SequenceMatcher(None, q.lower(), best.lower()).ratio() < 0.85:
            return None
        found = best
    if len(found) > max_len:
        cut = found[:max_len]
        found = cut[: cut.rfind(" ")] if " " in cut else cut
    return found


class EvidenceStore:
    def __init__(self) -> None:
        self._items: list[dict] = []
        self._index: dict[tuple, str] = {}

    def add(self, claim: str, source: str, url: str, quote: str, confidence: float,
            study_type: str = "curated_database") -> str:
        key = (norm_ws(claim).lower(), source)
        if key in self._index:
            return self._index[key]
        eid = f"ev_{len(self._items) + 1:03d}"
        self._items.append({
            "id": eid, "claim": norm_ws(claim), "source": source, "url": url,
            "quote": norm_ws(quote), "confidence": round(clamp(confidence), 2), "_study_type": study_type,
        })
        self._index[key] = eid
        return eid

    def has(self, eid: str) -> bool:
        return any(i["id"] == eid for i in self._items)

    def get(self, eid: str) -> dict:
        return next(i for i in self._items if i["id"] == eid)

    def all(self) -> list[dict]:
        return list(self._items)

    def public(self, ids: set[str]) -> list[dict]:
        """Evidence entries in the output format, only those that something cites."""
        return [{k: v for k, v in i.items() if not k.startswith("_")} for i in self._items if i["id"] in ids]

    def study_types(self) -> set[str]:
        return {i["_study_type"] for i in self._items}
