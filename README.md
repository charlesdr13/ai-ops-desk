# AI ops desk

A self-hosted AI operations desk for a small service business. Requests come in, an AI router hands each one to an agent, agents work through shared tools, and any tool that changes data waits for a human to approve it. Around that sit the daily automations: a reply inbox with AI drafts, lead enrichment, a docs chatbot, follow-up sequences and a daily report.

Portfolio project, written from scratch. Nothing is sent anywhere by default.

## Quickstart

```sh
uv sync
uv run opsdesk seed      # sample data (fictional)
uv run opsdesk serve     # http://127.0.0.1:8000
uv run opsdesk worker    # in a second terminal: runs queued jobs
uv run pytest -q
```

## Run with no key

The default `LLM_PROVIDER=mock` returns canned, keyword-based answers. No network, no key. Outbound email, SMS and Telegram are only written to the `outbox` table.

## Switch to OpenRouter

```sh
cp .env.example .env   # then set:
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=sk-or-...
```

Calls retry on network errors, 429/5xx and invalid JSON, are logged in `llm_calls`, and stop at `LLM_DAILY_CALL_CAP` per day. Set `SMTP_HOST` or `TELEGRAM_BOT_TOKEN` to turn on real delivery for that channel.

## Architecture

1. One SQLite file (WAL), stdlib `sqlite3`, no ORM (`opsdesk/db.py`).
2. `llm.py`: `complete_json` / `complete_text`, mock or OpenRouter, logged and capped.
3. `jobs.py`: a queue in the DB; `@handler(kind)`, retries with backoff, `opsdesk worker` runs them.
4. `tools.py`: `@tool` registry. Read tools run at once; write tools pause as `pending_actions` until approved. Approvals are audited and can be rolled back when the tool has an undo.
5. `outbox.py`: the only way to send a message; it logs, and delivers only if configured.
6. `app.py`: FastAPI. Every package in `opsdesk/modules/` is auto-discovered: its `router` is mounted at `/api/<module>` and its `NAV` entry appears in the UI.
7. A module package exposes `router`, `NAV`, `SCHEMA`, optionally `seed(conn)` and `tick()`; its page lives in `opsdesk/web/<name>.html`.
8. `web/index.html` is a plain shell: nav built from `/api/modules`, one page per module.
9. `cli.py`: `serve`, `worker`, `migrate`, `seed`, `tick` (for cron-style schedulers).
10. Docker: one image, `entrypoint.sh` starts the worker and the server.

## Modules

<!-- one line per module: - [name](docs/modules/name.md): what it does -->
