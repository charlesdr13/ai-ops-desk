# Replies

One inbox for replies to cold email. Each reply is classified (`interested`, `question`, `not_now`, `not_interested`, `out_of_office`, `unsubscribe`, `bounce`); the first three get an AI draft. A human edits the draft and approves it.

## API (`/api/replies`)

1. `POST /inbound` `{from_addr, to_addr, subject, body, thread_id, campaign}`: classify, draft, store.
2. `GET /list?category=&status=`: grouped by campaign, newest first.
3. `PUT /{id}/draft`, `POST /{id}/send`, `POST /{id}/snooze {until}`, `POST /{id}/handled`.

## Rules

1. `unsubscribe` adds the sender to `suppression(email, reason, created_at)` (the followups module reads it). A suppressed address gets no draft and `send` refuses it.
2. Every send goes through `outbox.send` (email; log-only unless SMTP is set). The page button sends directly because a human clicked it.
3. Snooze takes a date (09:00 UTC) or ISO datetime, sets status `snoozed` and enqueues `replies.snooze_due` at that time. When it runs, a still-snoozed reply goes back to `needs_answer` and a Telegram note is logged to the outbox.
4. Statuses: `needs_answer`, `snoozed`, `sent`, `handled`, `no_action`.

## Agent tools

1. `replies.list` (read): optional `category`, `status`.
2. `replies.send_draft` (write, pauses for approval): `{reply_id}`. Not undoable: an email cannot be unsent.

`opsdesk seed` loads 12 fictional replies across 3 campaigns, every category included.

Page: `opsdesk/web/replies.html`. Tests: `tests/test_replies.py`.
