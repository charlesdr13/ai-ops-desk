# Public demo mode

Make the app safe to host where strangers can reach it, and publish the repo with a history that names no employer product.

## Requirements

- [ ] **R1** With `PUBLIC_DEMO=true`, `outbox.send` only logs: no email or Telegram delivery even when SMTP or Telegram settings are present.
- [ ] **R2** With `PUBLIC_DEMO=true`, enrichment never fetches a real web page (no outbound HTTP from user-supplied domains); it stores a canned page that says live fetching is off. Tests that inject a fetcher keep working.
- [ ] **R3** With `PUBLIC_DEMO=true`, any POST, PUT or PATCH sent chunked (no declared length) or with a body over 1 MB gets 413 before it reaches a route; a request with no body still works.
- [ ] **R4** With `PUBLIC_DEMO=true`, the worker wipes every table and re-seeds on start and every 6 hours, so whatever a visitor leaves is gone.
- [ ] **R5** Off by default; behaviour without `PUBLIC_DEMO` is unchanged. `uv run pytest -q` green. `.env.example` and README say what demo mode does.
- [ ] **R6** The published repo's full history names no employer, client or employer product, and has no key-shaped strings.

Files in scope: `opsdesk/outbox.py`, `opsdesk/modules/enrich/__init__.py`, `opsdesk/app.py`, `opsdesk/cli.py`, `.env.example`, `README.md`, `tests/test_public_demo.py`. Conventions: copy `tests/test_core.py`.

Grill waived: small, off by default, no money or auth change; one isolated review because it is a security change.

## Sign-off

- [x] **R1** With `PUBLIC_DEMO=true`, `outbox.send` only logs: no email or Telegram delivery even when SMTP or Telegram settings are present. — test_demo_outbox_never_delivers_even_when_configured; live with SMTP_HOST set, a reply send was stored as logged with no error
- [x] **R2** With `PUBLIC_DEMO=true`, enrichment never fetches a real web page (no outbound HTTP from user-supplied domains); it stores a canned page that says live fetching is off. Tests that inject a fetcher keep working. — test_demo_fetch_makes_no_request; live, a visitor batch with 169.254.169.254 got the canned "live page fetching is off" page
- [x] **R3** With `PUBLIC_DEMO=true`, any POST, PUT or PATCH sent chunked (no declared length) or with a body over 1 MB gets 413 before it reaches a route; a request with no body still works. — test_demo_rejects_big_or_unsized_bodies; live: 2 MB upload 413, chunked 413, Content-Length 2 + chunked on the h11 parser 413, body-less reply send 200. R3 wording changed during build: a request with no length header and no chunking has no body, so it is allowed (browsers and curl send body-less button clicks that way)
- [x] **R4** With `PUBLIC_DEMO=true`, the worker wipes every table and re-seeds on start and every 6 hours, so whatever a visitor leaves is gone. — test_reset_wipes_visitor_data_and_reseeds, test_worker_resets_on_start_and_every_6_hours_only_in_demo (resets at hours 0, 6, 12; none with the flag off); live worker start seeded 12 replies; no module writes files, so the DB is all a visitor can leave
- [x] **R5** Off by default; behaviour without `PUBLIC_DEMO` is unchanged. `uv run pytest -q` green. `.env.example` and README say what demo mode does. — flag-off asserts in both tests above; README "Host it publicly" section and .env.example comment; uv run pytest -q: 92 passed
- [x] **R6** The published repo's full history names no employer, client or employer product, and has no key-shaped strings. — logged-out clone of github.com/charlesdr13/ai-ops-desk: 34 commits, 0 hits for the employer names in files or messages, 0 key-shaped strings; old history kept only in the private ai-ops-desk-private repo

Review: 2 required/critical findings unproven (chunked+length gets 413; reset tables have no ledger or FTS), 1 test gap fixed, 1 nit fixed (failed reset no longer stops the worker).

## Run outcome — 2026-12-01

Public demo mode shipped; public repo with clean history
