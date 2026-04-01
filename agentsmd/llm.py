"""Gemini API client helpers."""

from __future__ import annotations

import json
import os
from typing import Optional
from urllib import error, request


DEFAULT_MODEL = "gemini-2.5-flash"
API_URL_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(RuntimeError):
    """Raised when the Gemini API returns an invalid or unusable response."""


class GeminiClient:
    """Small Gemini REST client using only the Python standard library."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is not set.")

    def generate(self, *, model: str, system_instruction: str, prompt: str, max_tokens: int) -> str:
        payload = {
            "system_instruction": {
                "parts": [{"text": system_instruction}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "maxOutputTokens": max_tokens,
            },
        }
        body = json.dumps(payload).encode("utf-8")
        req = request.Request(
            API_URL_TEMPLATE.format(model=model),
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with request.urlopen(req, timeout=120) as response:
                data = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            raise LLMError(f"Gemini API request failed ({exc.code}): {details}") from exc
        except error.URLError as exc:
            raise LLMError(f"Could not reach Gemini API: {exc.reason}") from exc

        blocked_reason = data.get("promptFeedback", {}).get("blockReason")
        if blocked_reason:
            raise LLMError(f"Gemini blocked the prompt: {blocked_reason}")

        text = _extract_text(data)
        if not text:
            raise LLMError(f"Gemini returned no text output: {json.dumps(data)[:500]}")
        return text


def _extract_text(response_data: dict) -> str:
    texts: list[str] = []
    for candidate in response_data.get("candidates", []):
        content = candidate.get("content", {})
        for part in content.get("parts", []):
            text = part.get("text")
            if text:
                texts.append(text)
    return "\n".join(texts).strip()
