"""LLM access. Mock by default; OpenRouter when LLM_PROVIDER=openrouter.

Every module goes through complete_json / complete_text so calls are logged and capped.
"""
import json
import time
from collections.abc import Callable

import httpx
from pydantic import BaseModel

from opsdesk.config import settings
from opsdesk.db import connect, now

URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_TRIES = 3
transport: httpx.BaseTransport | None = None  # tests inject a mock transport
_sleep = time.sleep


class LLMError(Exception):
    pass


class LLMCapReached(LLMError):
    pass


def _log(purpose, provider, model, ok, error="", tin=None, tout=None):
    connect().execute(
        "INSERT INTO llm_calls (purpose, provider, model, tokens_in, tokens_out, ok, error, created_at)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (purpose, provider, model, tin, tout, int(ok), error, now()),
    )


def _check_cap():
    used = connect().execute(
        "SELECT COUNT(*) FROM llm_calls WHERE provider != 'mock' AND created_at LIKE ?",
        (now()[:10] + "%",),
    ).fetchone()[0]
    if used >= settings.LLM_DAILY_CALL_CAP:
        raise LLMCapReached(f"daily cap of {settings.LLM_DAILY_CALL_CAP} LLM calls reached")


def _openrouter(system, user, purpose, parse, json_mode):
    model = settings.OPENROUTER_MODEL
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    body = {"model": model, **({"response_format": {"type": "json_object"}} if json_mode else {})}
    headers = {"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"}
    error = ""
    for attempt in range(MAX_TRIES):
        _check_cap()
        tin = tout = None
        text = ""
        try:
            with httpx.Client(transport=transport, timeout=60) as client:
                r = client.post(URL, headers=headers, json={**body, "messages": messages})
            if r.status_code == 429 or r.status_code >= 500:
                raise httpx.TransportError(f"HTTP {r.status_code}")
            r.raise_for_status()
            data = r.json()
            usage = data.get("usage") or {}
            tin, tout = usage.get("prompt_tokens"), usage.get("completion_tokens")
            text = data["choices"][0]["message"]["content"]
            result = parse(text)
            _log(purpose, "openrouter", model, True, "", tin, tout)
            return result
        except httpx.HTTPStatusError as e:  # other 4xx: retrying will not help
            _log(purpose, "openrouter", model, False, str(e))
            raise LLMError(str(e)) from e
        except httpx.TransportError as e:
            error = str(e)
        except (ValueError, KeyError, IndexError) as e:  # bad JSON or schema: tell the model why
            error = str(e)
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": f"That reply was invalid: {error}\nReturn corrected JSON only."},
            ]
        _log(purpose, "openrouter", model, False, error, tin, tout)
        if attempt < MAX_TRIES - 1:
            _sleep(2**attempt)
    raise LLMError(f"gave up after {MAX_TRIES} tries: {error}")


def complete_json(
    system: str, user: str, model_cls: type[BaseModel], mock: Callable[[], dict], purpose: str
) -> BaseModel:
    if settings.LLM_PROVIDER != "openrouter":
        result = model_cls.model_validate(mock())
        _log(purpose, "mock", "mock", True)
        return result
    schema = json.dumps(model_cls.model_json_schema())
    return _openrouter(
        f"{system}\n\nReply with JSON only, matching this JSON schema:\n{schema}",
        user, purpose, model_cls.model_validate_json, True,
    )


def complete_text(system: str, user: str, mock: Callable[[], str], purpose: str) -> str:
    if settings.LLM_PROVIDER != "openrouter":
        result = mock()
        _log(purpose, "mock", "mock", True)
        return result
    return _openrouter(system, user, purpose, lambda t: t, False)
