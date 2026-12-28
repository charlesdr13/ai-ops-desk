# Claude provider for the live AI actions

Goal: the hosted demo's AI actions run on Claude Haiku 5.5. Today every one fails with "opengateway said HTTP 402" (gateway balance empty).

Scope: `opsdesk/llm.py`, `opsdesk/config.py`, `pyproject.toml`, `uv.lock`, `tests/test_core.py`, `.env.example` and `README.md` if they list providers. Copy conventions from the existing OpenRouter/OpenGateway path in `opsdesk/llm.py` and its tests in `tests/test_core.py`.

Green: `uv run pytest -q` (139 passed before this change).

## Requirements

- [ ] **R1** — `LLM_PROVIDER=anthropic` calls Claude through the official `anthropic` Python SDK (added as a dependency), with `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` (default `claude-haiku-5-5`) settings. The SDK client is built on `httpx.Client(transport=llm.transport, timeout=60)` with SDK retries off, so the module's own retry loop and the tests' mock transport both apply. `mock` stays the default provider; openrouter and opengateway behave as before.
- [ ] **R2** — Claude calls go through the same path as the other providers: daily call and dollar caps checked before each try, every try logged to `llm_calls` (provider `anthropic`, model, tokens in and out, latency, cost), 429 and 5xx retried up to `MAX_TRIES`, other 4xx raise `LLMError("anthropic said HTTP <code>")` without retry, invalid JSON gets the existing corrective follow-up. The system prompt goes in the SDK's `system` field, not as a message.
- [ ] **R3** — Cost is computed from the reply's usage at Haiku 5.5 list price ($0.10 per 1M input tokens, $0.50 per 1M output tokens) so the $0.50 daily cap counts Claude calls. A reply with `stop_reason == "refusal"` or no text is not treated as success.
- [ ] **R4** — Replies come back fast enough for a live demo: thinking disabled and `max_tokens` 2000, as the other providers use.
- [ ] **R5** — Tests in `tests/test_core.py` with `httpx.MockTransport` (no network, no key): a JSON success logs tokens and cost; a 429 then success retries; a 402 raises `LLMError` with no retry; the request carries the system prompt in `system` and the chosen model. `/api/llm/stats` reports provider `anthropic` and the model.

Grill waived: small provider swap, no auth, migration or data change; the spend cap is existing code covered by R2/R3 tests.
merge: hold show Charles screenshots first; production deploy only on his OK.
