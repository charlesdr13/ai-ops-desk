# Follow-ups

Follow-up sequences over email and SMS (R17-R19). Page: `followups.html`. API under `/api/followups`.

## Model

1. A sequence has steps: `day_offset`, `channel` (`email` or `sms`), `subject`, `template` with `{name}` and `{email}` fields, and an optional `personalize` flag.
2. An enrollment is a contact in a sequence. It is `active`, then `done` (all steps sent), `converted` or `stopped`. One enrollment per sequence and `trigger_ref`.
3. Step day = `enrolled_at + day_offset`. `fu_sent` holds one row per sent step, so a step goes out once even if `tick()` runs twice.

## tick()

Called by the worker and `uv run opsdesk tick`. In order:

1. Stop active enrollments whose quote is `accepted` (converted) or `declined` (stopped), or whose email is in the `suppression` table. That table belongs to the replies module and is read only if it exists.
2. Ready rule: a quote with status `viewed` and `viewed_at` 7 or more days ago is enrolled in the sequence whose trigger is `quote_unaccepted`.
3. Send every due step through `outbox.send` (log-only unless configured). A step with no address for its channel is skipped. Steps with `personalize` pass through `llm.complete_text`; the mock returns the filled template, and an LLM error falls back to the template.

"Now" is `followups.clock()`; tests monkeypatch it.

## API

1. `POST /quotes` upserts by `ref`: `{ref, name, email, phone, amount, status: sent|viewed|accepted|declined, viewed_at}`. `viewed_at` defaults to now for viewed, accepted and declined.
2. `GET /quotes`, `GET /sequences`, `GET /enrollments` (with `next_channel` and `next_due`).
3. `POST /enrollments/{id}/status` with `{status: converted|stopped}`.
4. Agent tool `followups.enroll` (`sequence`, `name`, `email`, `phone`, `trigger_ref`): a write tool, so it waits for approval; rollback stops the enrollment.

## Seed

`uv run opsdesk seed`: sequence "Unaccepted quote" (day 0 email, day 3 SMS, day 7 personalized email) and six fictional quotes: two viewed over 7 days ago, one viewed 3 days ago, one only sent, one accepted, one declined.
