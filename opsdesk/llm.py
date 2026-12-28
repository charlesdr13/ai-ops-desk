"""LLM access. Mock by default; OpenRouter, OpenGateway (DeepSeek) or Anthropic (Claude) when LLM_PROVIDER says so.

Every module goes through complete_json / complete_text so calls are logged, priced and capped.
"""
import json
import time
from collections.abc import Callable
from contextvars import ContextVar

import anthropic
import httpx
from pydantic import BaseModel

from opsdesk.config import settings
from opsdesk.db import connect, now

URLS = {
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "opengateway": "https://apis.opengateway.ai/v1/chat/completions",
}
REAL = (*URLS, "anthropic")
CLAUDE_PRICE_IN, CLAUDE_PRICE_OUT = 0.10e-6, 0.50e-6  # USD per token, Haiku 5.5 list price
PRICE_IN, PRICE_OUT = 0.30e-6, 1.20e-6  # USD per token, DeepSeek V4.1 Flash list price; used when the reply has no cost
MAX_TRIES = 3
ref: ContextVar[str] = ContextVar("llm_ref", default="")  # what the call is for, e.g. ticket:7
transport: httpx.BaseTransport | None = None  # tests inject a mock transport
_sleep = time.sleep


class LLMError(Exception):
    pass


class LLMCapReached(LLMError):
    pass


def _log(purpose, provider, model, ok, error="", tin=None, tout=None, ms=None, cost=None):
    connect().execute(
        "INSERT INTO llm_calls (purpose, provider, model, tokens_in, tokens_out, ok, error, created_at,"
        " latency_ms, cost_usd, ref) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (purpose, provider, model, tin, tout, int(ok), error, now(), ms, cost, ref.get()),
    )


def _check_cap():
    used, spent = connect().execute(
        "SELECT COUNT(*), COALESCE(SUM(cost_usd), 0) FROM llm_calls WHERE provider != 'mock' AND created_at LIKE ?",
        (now()[:10] + "%",),
    ).fetchone()
    if used >= settings.LLM_DAILY_CALL_CAP:
        raise LLMCapReached(f"daily cap of {settings.LLM_DAILY_CALL_CAP} LLM calls reached")
    if spent >= settings.LLM_DAILY_USD_CAP:
        raise LLMCapReached(f"today's AI budget of ${settings.LLM_DAILY_USD_CAP:.2f} is used up; it resets at 00:00 UTC")


def model_name() -> str:
    p = settings.LLM_PROVIDER
    return {"openrouter": settings.OPENROUTER_MODEL, "opengateway": settings.OPENGATEWAY_MODEL,
            "anthropic": settings.ANTHROPIC_MODEL}.get(p, "mock")


def _real(system, user, purpose, parse, json_mode):
    provider, model = settings.LLM_PROVIDER, model_name()
    key = settings.OPENROUTER_API_KEY if provider == "openrouter" else settings.OPENGATEWAY_API_KEY
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    body = {"model": model, "max_tokens": 2000, **({"response_format": {"type": "json_object"}} if json_mode else {})}
    headers = {"Authorization": f"Bearer {key}"}
    if provider == "anthropic" and not settings.ANTHROPIC_API_KEY:  # fail fast, not 3 retries that count against the cap
        raise LLMError("ANTHROPIC_API_KEY is not set")
    error = ""
    for attempt in range(MAX_TRIES):
        _check_cap()
        tin = tout = ms = cost = None
        text = ""
        start = time.monotonic()
        try:
            if provider == "anthropic":
                with anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, max_retries=0, base_url="https://api.anthropic.com",  # ignore ANTHROPIC_BASE_URL so the key only goes to Anthropic
                                         http_client=httpx.Client(transport=transport, timeout=60)) as client:
                    reply = client.messages.create(model=model, max_tokens=2000, system=system,
                                                   messages=messages[1:], thinking={"type": "disabled"})
                ms = round((time.monotonic() - start) * 1000)
                tin, tout = reply.usage.input_tokens, reply.usage.output_tokens
                text = "".join(b.text for b in reply.content if b.type == "text")
                cost = tin * CLAUDE_PRICE_IN + tout * CLAUDE_PRICE_OUT
                if reply.stop_reason == "refusal":
                    raise ValueError("refusal")
            else:
                with httpx.Client(transport=transport, timeout=60) as client:
                    r = client.post(URLS[provider], headers=headers, json={**body, "messages": messages})
                ms = round((time.monotonic() - start) * 1000)
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.TransportError(f"HTTP {r.status_code}")
                r.raise_for_status()
                data = r.json()
                usage = data.get("usage") or {}
                tin, tout = usage.get("prompt_tokens"), usage.get("completion_tokens")
                msg = data["choices"][0]["message"]
                text = msg["content"] or ""
                cost = usage.get("cost")
                if cost is None:  # no usage block: estimate ~4 chars a token so the dollar cap still counts the call
                    cost = ((tin if tin is not None else sum(len(m["content"]) for m in messages) // 4) * PRICE_IN
                            + (tout if tout is not None else len(text + (msg.get("reasoning_content") or "")) // 4) * PRICE_OUT)
            if not text.strip():  # reasoning models can spend the whole reply thinking
                raise ValueError("empty reply")
            result = parse(text)
            _log(purpose, provider, model, True, "", tin, tout, ms, cost)
            return result
        except (httpx.HTTPStatusError, anthropic.APIStatusError) as e:
            code = e.response.status_code
            if code == 429 or code >= 500:  # only the SDK gets here with these; raised as TransportError above
                error = f"HTTP {code}"
            else:  # other 4xx: retrying will not help
                _log(purpose, provider, model, False, f"HTTP {code}", tin, tout, ms, cost)
                raise LLMError(f"{provider} said HTTP {code}") from e
        except (httpx.TransportError, anthropic.APIConnectionError) as e:
            error = str(e)
        except (ValueError, KeyError, IndexError, TypeError) as e:  # bad JSON or schema: tell the model why
            error = str(e)
            if text or provider != "anthropic":  # Anthropic rejects an empty turn
                messages += [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": f"That reply was invalid: {error}\nReturn corrected JSON only."},
                ]
        _log(purpose, provider, model, False, error, tin, tout, ms, cost)
        if attempt < MAX_TRIES - 1:
            _sleep(2**attempt)
    raise LLMError(f"gave up after {MAX_TRIES} tries: {error}")


def complete_json(
    system: str, user: str, model_cls: type[BaseModel], mock: Callable[[], dict], purpose: str
) -> BaseModel:
    if settings.LLM_PROVIDER not in REAL:
        result = model_cls.model_validate(mock())
        _log(purpose, "mock", "mock", True)
        return result
    schema = json.dumps(model_cls.model_json_schema())
    return _real(
        f"{system}\n\nReply with JSON only, matching this JSON schema:\n{schema}",
        user, purpose, model_cls.model_validate_json, True,
    )


def complete_text(system: str, user: str, mock: Callable[[], str], purpose: str) -> str:
    if settings.LLM_PROVIDER not in REAL:
        result = mock()
        _log(purpose, "mock", "mock", True)
        return result
    return _real(system, user, purpose, lambda t: t, False)
