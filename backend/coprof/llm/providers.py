"""Hosted LLM providers. Each returns raw text; JSON parsing/validation lives in the router."""
from __future__ import annotations

import logging
import random
import time

import httpx

from coprof.config import get_settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class QuotaExceeded(LLMError):
    pass


def _post(url: str, headers: dict, body: dict, attempts: int = 4) -> dict:
    s = get_settings()
    last = ""
    for i in range(attempts):
        try:
            with httpx.Client(timeout=s.llm_timeout_s) as c:
                r = c.post(url, headers=headers, json=body)
        except httpx.RequestError as exc:
            last = str(exc)
        else:
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 500, 502, 503, 529):
                last = f"HTTP {r.status_code}"
                if r.status_code == 429 and i == attempts - 1:
                    raise QuotaExceeded("The model provider is rate limiting requests. Wait a moment and retry.")
            else:
                raise LLMError(f"HTTP {r.status_code}: {r.text[:300]}")
        time.sleep(min(2 ** i * 2 + random.random(), 30))
    raise LLMError(f"Provider unavailable after {attempts} attempts: {last}")


def call_gemini(system: str, prompt: str, temperature: float) -> str:
    s = get_settings()
    model = s.llm_model or "gemini-2.0-flash"
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                 {"x-goog-api-key": s.llm_api_key}, body)
    try:
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError) as exc:
        raise LLMError(f"Gemini returned no content: {str(data)[:200]}") from exc


def call_openai(system: str, prompt: str, temperature: float) -> str:
    s = get_settings()
    base = (s.llm_base_url or "https://api.openai.com/v1").rstrip("/")
    body = {"model": s.llm_model or "gpt-4o-mini", "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    data = _post(f"{base}/chat/completions", {"Authorization": f"Bearer {s.llm_api_key}"}, body)
    return data["choices"][0]["message"]["content"]


def call_anthropic(system: str, prompt: str, temperature: float) -> str:
    s = get_settings()
    body = {"model": s.llm_model or "claude-sonnet-4-5", "max_tokens": 4096, "temperature": temperature,
            "system": system, "messages": [{"role": "user", "content": prompt}]}
    data = _post((s.llm_base_url or "https://api.anthropic.com").rstrip("/") + "/v1/messages",
                 {"x-api-key": s.llm_api_key, "anthropic-version": "2023-06-01"}, body)
    return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")


HOSTED = {"gemini": call_gemini, "openai": call_openai, "anthropic": call_anthropic}
