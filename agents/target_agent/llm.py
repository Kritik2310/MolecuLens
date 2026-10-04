"""Groq LLM client (OpenAI-compatible chat completions, JSON mode)."""
from __future__ import annotations

import json
import re
from typing import Any

from .config import Config
from .http_client import HttpClient, SourceError


class LLMError(Exception):
    pass


def _parse_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


class GroqClient:
    def __init__(self, cfg: Config, http: HttpClient):
        if not cfg.groq_api_key:
            raise LLMError("GROQ_API_KEY is not set")
        self.cfg = cfg
        self.http = http

    def complete_json(self, system: str, user: str, max_tokens: int = 2000, attempts: int = 3) -> dict:
        """Call the model in JSON mode. Re-ask with the error appended if the reply is not valid JSON."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        last_err = "unknown"
        for _ in range(attempts):
            body = {
                "model": self.cfg.groq_model,
                "messages": messages,
                "temperature": 0,
                "max_tokens": max_tokens,
                "response_format": {"type": "json_object"},
            }
            try:
                data = self.http.post_json(
                    self.cfg.groq_url, body,
                    headers={"Authorization": f"Bearer {self.cfg.groq_api_key}"},
                )
                content = data["choices"][0]["message"]["content"]
            except (SourceError, KeyError, IndexError, TypeError) as exc:
                last_err = f"API error: {exc}"
                continue
            try:
                return _parse_json(content)
            except (ValueError, json.JSONDecodeError) as exc:
                last_err = f"invalid JSON: {exc}"
                messages = messages + [
                    {"role": "assistant", "content": str(content)[:2000]},
                    {"role": "user", "content": f"That was not valid JSON ({exc}). Return only a valid JSON object."},
                ]
        raise LLMError(f"LLM failed after {attempts} attempts ({last_err})")
