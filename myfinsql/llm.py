"""Minimal client for OpenAI-compatible chat completion endpoints (stdlib only)."""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request


class LLMError(Exception):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


def _text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, list):  # some providers return content parts
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return content or ""


def chat(base_url: str, key: str, model: str, prompt: str, temperature: float,
         max_tokens: int, timeout_s: float) -> dict:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions", data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:400].decode("utf-8", "replace")
        raise LLMError(f"HTTP {exc.code}: {detail}", exc.code,
                       retryable=exc.code in (408, 409, 425, 429) or exc.code >= 500) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
        raise LLMError(f"network: {exc!r}", None, retryable=True) from exc
    choices = data.get("choices") or []
    if not choices:
        raise LLMError(f"no choices in response: {str(data)[:300]}", None, retryable=True)
    return {
        "text": _text(choices[0].get("message") or {}),
        "finish_reason": choices[0].get("finish_reason"),
        "served_model": data.get("model"),
        "usage": data.get("usage"),
        "latency_s": round(time.monotonic() - t0, 3),
    }


def chat_with_retry(cfg: dict, key: str, model: str, prompt: str) -> dict:
    router, gen = cfg["router"], cfg["generation"]
    waits = list(router.get("backoff_s", [10, 30, 90]))
    attempt = 0
    while True:
        try:
            out = chat(router["base_url"], key, model, prompt, gen["temperature"], gen["max_tokens"],
                       router["timeout_s"])
            out["attempts"] = attempt + 1
            return out
        except LLMError as exc:
            if not exc.retryable or attempt >= router.get("max_retries", 3):
                raise
            time.sleep(waits[min(attempt, len(waits) - 1)])
            attempt += 1
