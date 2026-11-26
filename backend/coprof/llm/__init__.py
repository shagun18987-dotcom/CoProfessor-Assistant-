"""LLM facade: `generate(task, ...)` -> validated dict.

* hosted providers get a prompt that embeds the JSON schema; output is parsed tolerantly, validated with
  Pydantic and repaired once on failure.
* the offline provider consumes the structured `payload` instead of the prompt (extractive, deterministic).
* results are cached (hash of provider+model+prompt) and counted in Prometheus.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time

from pydantic import ValidationError

from coprof.config import get_settings
from coprof.llm.providers import HOSTED, LLMError, QuotaExceeded
from coprof.llm.schemas import TASKS

log = logging.getLogger(__name__)
__all__ = ["generate", "LLMError", "QuotaExceeded", "engine_name"]

_cache: dict[str, dict] = {}
_lock = threading.Lock()


def engine_name() -> str:
    s = get_settings()
    return "offline-extractive" if s.llm_provider == "offline" else f"{s.llm_provider}:{s.llm_model or 'default'}"


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a >= 0 and b > a:
            return json.loads(text[a:b + 1])
        raise


def generate(task: str, system: str, prompt: str, payload: dict, temperature: float = 0.4) -> dict:
    s = get_settings()
    model_cls = TASKS[task]
    key = hashlib.sha256(f"{s.llm_provider}|{s.llm_model}|{task}|{prompt}|{temperature}".encode()).hexdigest()
    if s.llm_cache:
        with _lock:
            if key in _cache:
                return json.loads(json.dumps(_cache[key]))
    t0 = time.time()
    try:
        if s.llm_provider == "offline":
            from coprof.llm.offline import run

            out = model_cls.model_validate(run(task, payload)).model_dump()
        else:
            call = HOSTED.get(s.llm_provider)
            if call is None:
                raise LLMError(f"unknown llm_provider '{s.llm_provider}'")
            if not s.llm_api_key and not s.llm_base_url:
                raise LLMError("LLM_API_KEY is not set")
            schema = json.dumps(model_cls.model_json_schema())
            full = f"{prompt}\n\nReturn ONLY a JSON object that validates against this JSON Schema:\n{schema}"
            err = ""
            for attempt in range(2):
                raw = call(system, full + (f"\n\nYour previous reply was invalid ({err}). Fix it." if err else ""), temperature)
                try:
                    out = model_cls.model_validate(_extract_json(raw)).model_dump()
                    break
                except (ValidationError, json.JSONDecodeError) as exc:
                    err = str(exc)[:300]
            else:
                raise LLMError(f"Model returned invalid structured output: {err}")
    finally:
        try:
            from coprof.observability import LLM_CALLS, LLM_LATENCY

            LLM_CALLS.labels(task, s.llm_provider).inc()
            LLM_LATENCY.labels(task).observe(time.time() - t0)
        except Exception:  # noqa: BLE001
            pass
    if s.llm_cache:
        with _lock:
            if len(_cache) > 512:
                _cache.clear()
            _cache[key] = out
    return out
