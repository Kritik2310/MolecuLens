"""HTTP client with disk cache, retries, and Retry-After handling."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Optional

import requests

from .config import Config

RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceError(Exception):
    """A data source or API failed (after retries)."""


class HttpClient:
    def __init__(self, cfg: Config, session: Any = None):
        self.cfg = cfg
        self.session = session or requests.Session()
        try:
            self.session.headers.update(
                {"User-Agent": f"MolecuLens-TargetAgent/0.1 ({cfg.contact_email or 'student-project'})"}
            )
        except AttributeError:  # custom/fake sessions
            pass
        self.cache_dir = Path(cfg.cache_dir)
        if cfg.use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---- cache -------------------------------------------------------
    def _key(self, method: str, url: str, params: Any, body: Any) -> Path:
        raw = json.dumps([method, url, params, body], sort_keys=True, default=str)
        return self.cache_dir / (hashlib.sha256(raw.encode()).hexdigest() + ".json")

    # ---- core --------------------------------------------------------
    def fetch(
        self,
        method: str,
        url: str,
        *,
        params: Optional[dict] = None,
        json_body: Any = None,
        headers: Optional[dict] = None,
        allow_404: bool = False,
    ) -> Optional[str]:
        """Return response text. Returns None for a 404 when allow_404 is set."""
        path = self._key(method, url, params, json_body) if self.cfg.use_cache else None
        if path is not None and path.exists():
            hit = json.loads(path.read_text(encoding="utf-8"))
            return hit["text"] if hit["status"] == 200 else None

        last = "unknown error"
        for attempt in range(self.cfg.retries + 1):
            try:
                resp = self.session.request(
                    method, url, params=params, json=json_body, headers=headers,
                    timeout=self.cfg.http_timeout,
                )
            except requests.RequestException as exc:
                last = f"network error: {exc}"
                self._sleep(attempt, None)
                continue
            code = resp.status_code
            if code == 200:
                if path is not None:
                    path.write_text(json.dumps({"status": 200, "text": resp.text}), encoding="utf-8")
                return resp.text
            if code == 404 and allow_404:
                if path is not None:
                    path.write_text(json.dumps({"status": 404, "text": ""}), encoding="utf-8")
                return None
            if code in RETRY_STATUS:
                last = f"HTTP {code}"
                self._sleep(attempt, resp.headers.get("Retry-After") if resp.headers else None)
                continue
            raise SourceError(f"{method} {url} -> HTTP {code}: {resp.text[:200]}")
        raise SourceError(f"{method} {url} failed after retries ({last})")

    def _sleep(self, attempt: int, retry_after: Optional[str]) -> None:
        if attempt >= self.cfg.retries:
            return
        wait = self.cfg.retry_backoff * (2 ** attempt)
        try:
            if retry_after:
                wait = max(wait, float(retry_after))
        except ValueError:
            pass
        if wait > 0:
            time.sleep(min(wait, 30))

    # ---- helpers -----------------------------------------------------
    def get_json(self, url: str, params: Optional[dict] = None, allow_404: bool = False) -> Any:
        text = self.fetch("GET", url, params=params, allow_404=allow_404)
        if text is None:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise SourceError(f"Invalid JSON from {url}: {exc}") from exc

    def get_text(self, url: str, params: Optional[dict] = None, allow_404: bool = False) -> Optional[str]:
        return self.fetch("GET", url, params=params, allow_404=allow_404)

    def post_json(self, url: str, body: Any, headers: Optional[dict] = None) -> Any:
        text = self.fetch("POST", url, json_body=body, headers=headers)
        try:
            return json.loads(text or "")
        except json.JSONDecodeError as exc:
            raise SourceError(f"Invalid JSON from {url}: {exc}") from exc
