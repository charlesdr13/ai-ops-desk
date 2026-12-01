# AI ops desk

A self-hosted AI operations desk for a small service business: requests come in, an AI router hands each one to an agent, agents work through shared tools, and any tool that changes data waits for a human to approve it. Around that core sit the automations a small agency runs every day: a reply inbox with AI drafts, lead enrichment, a docs chatbot, follow-up sequences and a daily report.

Portfolio project. Written from scratch: no code, prompts, names or data from any employer or client. Generic roles only (ops, copy, research, support).

## Ground rules (every requirement)

- Python 3.12+, `uv` project. Runtime deps (all added by the core slice, nobody else edits `pyproject.toml`): `fastapi`, `uvicorn[standard]`, `httpx`, `pydantic>=2`, `dnspython`, `mcp`. Dev: `pytest`.
- Storage: stdlib `sqlite3` only, one file DB (`OPSDESK_DB`, default `opsdesk.db`), WAL mode. No ORM.
- Frontend: static HTML + vanilla JS + one shared CSS file, served by FastAPI. No build step, no npm.
- No test touches the network or a real LLM. `LLM_PROVIDER=mock` is the default; tests run with it.
- Nothing sends a real message by default. All outbound email/SMS/Telegram goes through the core outbox, which only logs unless that channel's env vars are set.
- Green command: `uv run pytest -q` passes.
- Convention source: the core slice sets the style (`opsdesk/llm.py`, `opsdesk/tools.py`, `tests/test_core.py`); module slices copy it.

## Core contract (module slices code against exactly this)

- `opsdesk/config.py`: `settings` object read from env: `OPSDESK_DB`, `LLM_PROVIDER` (`mock` | `openrouter`), `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `LLM_DAILY_CALL_CAP` (default 500), `SMTP_*`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `PUBLIC_DEMO` (bool, default false).
- `opsdesk/db.py`: `connect() -> sqlite3.Connection` (row factory = `sqlite3.Row`, foreign keys on), `migrate()` runs core schema then every module's `SCHEMA` string, idempotent (`CREATE TABLE IF NOT EXISTS`). `now() -> str` ISO-8601 UTC.
- `opsdesk/llm.py`: `complete_json(system: str, user: str, model_cls: type[BaseModel], mock: Callable[[], dict], purpose: str) -> BaseModel`. Mock provider returns `model_cls.model_validate(mock())`. OpenRouter provider calls the OpenAI-compatible chat API with `response_format` JSON, validates with pydantic, retries up to 3 times with backoff on network errors, 429/5xx and validation errors (feeding the validation error back), then raises `LLMError`. Every call (both providers) logs a row to `llm_calls` (purpose, provider, model, tokens in/out when known, ok, error, created_at). Raises `LLMCapReached` once `LLM_DAILY_CALL_CAP` real (non-mock) calls were made today. Also `complete_text(system, user, mock: Callable[[], str], purpose) -> str` with the same retry, logging and cap.
- `opsdesk/jobs.py`: `enqueue(kind, payload: dict, run_at: str | None = None) -> int`, `@handler(kind)` decorator registry, `run_pending(limit=20) -> int` claims due jobs atomically, runs the handler, marks `done` or retries with backoff up to `max_attempts` (default 3) then `failed` with the error text. `worker()` loops `run_pending` with a sleep. Table `jobs`.
- `opsdesk/tools.py`: `@tool(name, description, params: type[BaseModel], write: bool = False, undo: Callable | None = None)` registry. `call_tool(name, args: dict, actor: str) -> dict`: read tools run at once and return `{"status": "ok", "result": ...}`; write tools insert a `pending_actions` row and return `{"status": "paused", "action_id": n}`. `approve(action_id, approver) -> dict` runs it, stores the result and the undo data, writes `audit_log`. `reject(action_id, approver, reason)`. `rollback(action_id, approver)` calls the tool's `undo` with the stored result, refuses when the tool has no undo. `list_tools() -> list[dict]` (name, description, JSON schema, write). Tables `pending_actions`, `audit_log`.
- `opsdesk/outbox.py`: `send(channel: "email" | "sms" | "telegram", to: str, subject: str, body: str, ref: str = "") -> int` writes an `outbox` row (status `logged`), and only when that channel is configured also delivers it (status `sent` or `error`). SMS has no real sender (always `logged`).
- `opsdesk/app.py`: FastAPI `app`. Auto-discovers every package under `opsdesk/modules/` and for each one: includes `router` (an `APIRouter`, mounted at `/api/<module>`), registers `NAV = {"title": str, "page": "<module>.html"}`, imports it so its `@handler`/`@tool` registrations run. `GET /api/modules` lists NAV entries. `GET /api/health`. Static files from `opsdesk/web/` at `/`. `web/index.html` is the shell: top nav built from `/api/modules`, each page loads in the main area. `web/style.css` shared.
- `opsdesk/cli.py` (`uv run opsdesk <cmd>`): `serve`, `worker`, `migrate`, `seed` (calls each module's optional `seed(conn)`), `tick` (runs each module's optional `tick()` once, used by schedulers).
- Module package shape: `opsdesk/modules/<name>/__init__.py` exposing `router`, `NAV`, `SCHEMA` (str, may be empty), optional `seed(conn)`, optional `tick()`. Page at `opsdesk/web/<name>.html` (+ optional `<name>.js`). Tests at `tests/test_<name>.py`. Docs at `docs/modules/<name>.md`. A module slice touches only its own files.

## Requirements

### Core (slice `core`)

- [ ] **R1** The core contract above exists and works: config, db + migrate, llm (mock + OpenRouter with retries, validation retry, call log, daily cap), jobs (enqueue, atomic claim, retry with backoff, failed after max attempts), tools (read runs, write pauses, approve, reject, rollback, audit), outbox (log-only by default), app with module auto-discovery, CLI.
- [ ] **R2** `tests/test_core.py` covers: llm mock path and validation-retry path (OpenRouter provider with a mocked `httpx` transport returning bad JSON then good JSON), the daily cap, a job that fails twice then succeeds, a job that ends `failed`, a write tool pausing then approve then rollback with audit rows, a read tool running at once, outbox staying `logged` with no channel config, `/api/modules` listing a test module.
- [ ] **R3** Repo basics: `pyproject.toml` with the deps above and the `opsdesk` script, `Dockerfile` (single image, `opsdesk serve` + `opsdesk worker` via a tiny entrypoint), `.env.example` listing every setting with a comment, `README.md` (what it is, quickstart with `uv`, how to run with no key, how to switch to OpenRouter, architecture in 10 lines, a "Modules" section with one line per module linking `docs/modules/<name>.md`).
- [ ] **R4** UI shell: `web/index.html` + `web/style.css`, clean and plain (neutral palette, one accent, system font stack, readable at 1280px and 390px), nav from `/api/modules`, an empty-state when no modules exist.

### Ops desk (slice `desk`)

- [ ] **R5** `POST /api/desk/requests {text, source}` creates a ticket and enqueues a `desk.route` job. Routing calls `complete_json` with a `Route` model (`agent` in ops|copy|research|support, `title`, `priority` low|normal|high, `reason`); the mock routes by keywords. Then a `desk.run` job runs that agent: up to 4 steps of `complete_json` returning `{thought, tool_calls: [{name, args}], final}`; each tool call goes through `tools.call_tool`; a paused write puts the ticket in `waiting_approval` and the run resumes when the action is approved (approval hook or a re-check on tick). Ticket ends `done` with the agent's final answer, or `failed` with the error.
- [ ] **R6** Desk registers its own tools: `desk.search_tickets` (read), `desk.create_note` (write, with undo). Every step (route, thought, tool call, tool result, approval wait, final) is stored in `ticket_events` and shown on the ticket.
- [ ] **R7** `desk.html`: request box, live board (columns: queued, working, waiting approval, done, failed; polls every 2s), ticket detail with the event timeline. `POST /api/desk/telegram` accepts a Telegram webhook update and turns a message into a request (no outbound call unless configured). Tests cover routing, a full run with a paused write that resumes after approve, a failing agent ending `failed`, and the Telegram webhook.

### Reply inbox (slice `replies`)

- [ ] **R8** `POST /api/replies/inbound` accepts a reply to a cold email (from, to, subject, body, thread_id, campaign). Ingest classifies it with `complete_json` (`interested`, `question`, `not_now`, `not_interested`, `out_of_office`, `unsubscribe`, `bounce`) and drafts a reply for interested/question/not_now; the mock classifies by keywords. Unsubscribe adds the address to a `suppression` table and never gets a draft.
- [ ] **R9** Inbox page `replies.html`: one list grouped by campaign then date, filter by category, open a thread, edit the draft, approve-and-send (through `outbox.send`, email), snooze with a follow-up date (enqueues a reminder job), mark handled. Read tools `replies.list` and write tool `replies.send_draft` (paused like every write) so desk agents can use the inbox.
- [ ] **R10** Tests: each category from the mock, suppression blocks drafting and sending, send goes to the outbox, snooze enqueues a job at the right time, the write tool pauses.

### Lead enrichment (slice `enrich`)

- [ ] **R11** `POST /api/enrich/batches` takes a CSV upload (column `domain`, optional `company`) and enqueues one job per row. Each job: fetch the homepage (injectable fetcher, 10s timeout, follows redirects, stores status), look up MX records with `dnspython` (injectable resolver) and name the mail provider (Google, Microsoft, other, none), then `complete_json` extracts `company_name`, `industry`, `summary`, `services` (list), `fit_score` 0-100 with `fit_reason` against a per-batch ICP text. Failed rows retry through the job queue, then show the error.
- [ ] **R12** Rerunning a batch skips rows already `done` (no paying twice). `GET /api/enrich/batches/{id}.csv` exports results. `enrich.html` shows batches, progress, the result table sorted by fit score, and the export link.
- [ ] **R13** Tests with fake fetcher and resolver: provider detection for each case, a fetch failure that retries then fails, resume skips done rows, CSV export columns.

### Docs chatbot (slice `docs_bot`)

- [ ] **R14** Upload docs (`.md`, `.txt`, pasted text, FAQ CSV with question,answer) into named knowledge bases; split into ~800-character chunks with overlap; retrieve with a pure-Python BM25 index (no embeddings API, no extra deps).
- [ ] **R15** `POST /api/docs_bot/{kb}/ask {question, session_id}` answers with `complete_json` (`answer`, `citations` [chunk ids], `confident` bool) using only the top chunks; when nothing scores above a threshold or the model is not confident it says it does not know and offers a human handoff: a row in its own `handoffs` table, listed at `GET /api/docs_bot/handoffs` (no import of or job for any other module). Conversation history per session.
- [ ] **R16** `docs_bot.html`: manage knowledge bases, a chat panel with cited sources, and `widget.js`-style embeddable snippet shown for copy (`/api/docs_bot/{kb}/widget.js` serves a small floating chat bubble). Tests: chunking, BM25 ranking on a toy corpus, the "don't know" path, citations point at real chunks.

### Follow-ups (slice `followups`)

- [ ] **R17** Follow-up sequences: a sequence has steps (`day_offset`, `channel` email|sms, `template` with `{name}`-style fields). Enroll a contact with a trigger record (for example a quote viewed but not accepted). `tick()` sends due steps through `outbox.send` and stops a contact's sequence when it is marked `converted` or `stopped`, or when the address is on the reply inbox suppression list (read the `suppression` table if it exists, never import the replies module).
- [ ] **R18** Ships one ready rule: "quote viewed and not accepted after 7 days" over a `quotes` table (`POST /api/followups/quotes` upsert with status `sent`|`viewed`|`accepted`|`declined`, `viewed_at`). Optional AI personalization of a step through `complete_text` (mock returns the template filled in).
- [ ] **R19** `followups.html`: sequences, enrolled contacts with next step and date, quotes with their state. Tests: 7-day rule enrolls only the right quotes, steps fire on the right day, accepted quote stops the sequence, suppression stops it.

### Approval gate + MCP (slice `gate`)

- [ ] **R20** `gate.html`: pending actions (tool, args, who asked, when) with approve and reject, the audit log, and rollback on approved actions whose tool has an undo. API under `/api/gate`: list pending, approve, reject, rollback, audit, tools.
- [ ] **R21** `opsdesk/modules/gate/mcp_server.py`: an MCP server (official `mcp` SDK, stdio) exposing every registered tool; write tools return the paused status and action id instead of running. `uv run opsdesk-mcp` script entry documented in `docs/modules/gate.md` with a Claude Code / Claude Desktop config snippet. (Adding the script entry is the only allowed `pyproject.toml` edit outside core, as one line under `[project.scripts]`.)
- [ ] **R22** Tests: approve and reject through the API, rollback refused without undo, MCP tool listing includes write flags (call the server's list function directly, no subprocess).

### Daily report (slice `reports`)

- [ ] **R23** `tick()` builds a daily digest once per day (stored in `reports`): tickets by state, replies by category and how many still need an answer, enrichment rows done/failed, follow-ups sent, pending approvals, LLM calls and errors. Each section reads its table only if it exists. A short AI summary on top via `complete_text` (mock gives a fixed summary). Delivered through `outbox.send` to email and telegram.
- [ ] **R24** `reports.html` lists reports and renders one. `POST /api/reports/run` builds one now. Tests: digest on an empty DB, digest with seeded rows from each table, once-per-day guard.

### Integration and demo (orchestrator, after merge)

- [ ] **R25** `uv run opsdesk seed` loads believable sample data for every module (fictional companies only), and `uv run opsdesk serve` + `worker` gives a working demo with no API key: a request becomes a routed ticket, an agent pauses on a write, approving it in the gate finishes the ticket.
- [ ] **R26** README Modules section complete, `docs/modules/*.md` present for each module, `uv run pytest -q` green on the merged tree.
- [ ] **R27** One design system: tokens and components in `opsdesk/web/style.css`, documented in `DESIGN.md`; module pages use tokens only (no hard-coded colours); sidebar shell that collapses to a top bar under 720px; text contrast at least 4.5:1.

## Out of scope

Real deployment and DNS, user accounts and login, real SMS sending, paid APIs other than the optional OpenRouter key, n8n.

Grill waived: portfolio demo, no money moves, no real sends by default, no production data.
