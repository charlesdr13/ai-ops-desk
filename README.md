# AI ops desk

A self-hosted AI operations desk for a small service business. Requests come in, an AI router hands each one to an agent, agents work through shared tools, and any tool that changes data waits for a human to approve it. Around that sit the daily automations: a reply inbox with AI drafts, lead enrichment, a docs chatbot, follow-up sequences and a daily report.

Portfolio project, written from scratch. Nothing is sent anywhere by default.

**Live demo:** https://ai-ops-desk.onrender.com (public demo mode: nothing is really sent, data resets every 6 hours; on the free plan the first load after a quiet spell can take up to a minute).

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

## Host it publicly

Set `PUBLIC_DEMO=true`. The app then never sends email or Telegram (whatever else is configured), never fetches the web pages visitors type into enrichment, rejects request bodies over 1 MB, and the worker wipes and re-seeds all data on start and every 6 hours. There is no login: anyone with the link can approve, reject and upload, which is the point of a demo.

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

- [Ops desk](docs/modules/desk.md): requests from the web or Telegram are routed by AI to an ops, copy, research or support agent; agents work through shared tools and pause for approval before changing anything.
- [Reply inbox](docs/modules/replies.md): one inbox for cold email replies; AI sorts each reply, drafts an answer, and a person edits and sends it. Unsubscribes are suppressed everywhere.
- [Lead enrichment](docs/modules/enrich.md): upload a CSV of domains; background jobs read each website, detect the mail provider and score fit against your ideal customer, with retries, resume and CSV export.
- [Docs chatbot](docs/modules/docs_bot.md): answers only from a business's own documents and FAQs, cites its sources, hands off to a person when unsure, and embeds on any site as a chat bubble.
- [Follow-ups](docs/modules/followups.md): email and SMS sequences, including a ready rule for quotes viewed but not accepted after 7 days.
- [Approvals + MCP](docs/modules/gate.md): approve, reject or roll back every AI write, with an audit log; an MCP server lets Claude and other agents use the same tools under the same rules.
- [Daily report](docs/modules/reports.md): one digest a day across every module with a short AI summary, sent by email and Telegram.
