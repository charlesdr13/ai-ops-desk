# reports

A daily digest across every module's tables, with a short AI summary on top, stored as markdown in `reports` and sent through `outbox.send` to email and telegram.

- `tick()` builds one digest per day (UTC date; `tick(today="YYYY-MM-DD")` is injectable for tests).
- `POST /api/reports/run` builds one now. `GET /api/reports` lists, `GET /api/reports/{id}` returns one.
- Sections: tickets by status, replies by category plus how many still need an answer, enrichment done/failed, follow-ups sent, pending approvals, LLM calls and errors for the day.
- Each module section reads its table only if the table and the columns it needs exist (`tickets.status`, `replies.category/status`, `enrich_rows.status`, `followup_sends`, else `outbox` rows with `ref` starting `followup`). One small function per section in `opsdesk/modules/reports/__init__.py`.
- "Still need an answer" is every reply whose status is not sent/answered/done/closed/dismissed/skipped; adjust `_replies` to the replies module's real statuses.
- The summary uses `complete_text`; the mock returns a fixed line, and an LLM failure falls back to "Summary unavailable."
- Email goes to `REPORT_EMAIL_TO` (default `ops@example.com`); telegram uses the configured chat.
