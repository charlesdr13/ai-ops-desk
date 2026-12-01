# Live DeepSeek desk

Make the public demo run on a real model (DeepSeek through OpenGateway) and give a founder a working "I type my problem, AI agents do the work, I approve it" moment in under 60 seconds, without letting strangers burn the shared key balance. Host it as one always-on container.

Measured 2026-12-01 (one routing call, JSON mode): `deepseek/deepseek-v4.1-flash-ultrafast` 0.63s, `-eco` 1.9s, `deepseek/deepseek-flash` 1.9s, `deepseek/deepseek-v4-flash` 4.8s (and marked deprecated). Default: ultrafast. The gateway streams `data:` without a space and puts reasoning in `reasoning_content`; token streaming is skipped (a whole call is under a second; the live step timeline is the progress signal).

## Requirements

- [ ] **R1** `LLM_PROVIDER=opengateway` sends every `complete_json` / `complete_text` call to `https://apis.opengateway.ai/v1/chat/completions` with `OPENGATEWAY_API_KEY` and `OPENGATEWAY_MODEL` (default `deepseek/deepseek-v4.1-flash-ultrafast`). Same retry, cap and logging as OpenRouter; an empty reply counts as invalid and is retried. `openrouter` and `mock` behave as before.
- [ ] **R2** Every real call's `llm_calls` row stores `latency_ms` and `cost_usd` (the gateway's `usage.cost` when sent, else tokens at list price $0.30 in / $1.20 out per million) and a `ref` (`ticket:<id>` for desk calls). An existing database gains the columns on `migrate`.
- [ ] **R3** `LLM_DAILY_USD_CAP` (default 0.50) stops real calls once today's summed `cost_usd` reaches it, with an error a visitor can read. The public-demo reset keeps `llm_calls`, so a reset never refills the budget.
- [ ] **R4** With `PUBLIC_DEMO=true`, one client IP (`CF-Connecting-IP`, else the socket address) gets at most 30 POST/PUT/PATCH requests per 10 minutes; more get 429. Off without `PUBLIC_DEMO`.
- [ ] **R5** `GET /api/llm/stats` returns provider, model, today's calls, tokens, cost, p50 latency and the daily cap, never the key. The shell shows it live, so every page says which model is running and what it has cost today.
- [ ] **R6** The Desk page is the 60-second path: a short pitch, one-click example problems, a live step timeline for the open ticket (route, thoughts, tool calls, approval, answer) where each AI call shows model, tokens, cost and latency, Approve / Reject buttons for the ticket's waiting action right there, and the final answer shown prominently. The page polls every second; the worker checks for jobs every 0.25s when idle.
- [ ] **R7** Desk agents treat a request as a business problem: the router picks the agent with a reason, the agent drafts a concrete deliverable, saves it with `desk.create_note` (which waits for approval), then gives a final answer. Mock mode still passes the existing desk tests.
- [ ] **R8** Hosting: the existing Docker image runs as one always-on container with health check `/api/health` (no cold start); README says what the public demo protects.
- [ ] **R9** `uv run pytest -q` green with tests for R1-R4; no key value in the repo, logs, API responses or browser.

Files in scope: `opsdesk/llm.py`, `opsdesk/config.py`, `opsdesk/db.py`, `opsdesk/app.py`, `opsdesk/cli.py`, `opsdesk/modules/desk/__init__.py`, `opsdesk/web/desk.html`, `opsdesk/web/index.html`, `opsdesk/web/style.css`, `.env.example`, `README.md`, `tests/test_core.py`, `tests/test_public_demo.py`, `tests/test_desk.py`. Conventions: copy `tests/test_core.py` and the existing `llm.py` retry loop.

Grill waived: the money risk is bounded by R3 and R4 and reviewed once; no auth or data-migration change beyond additive columns.
