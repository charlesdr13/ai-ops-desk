# Public demo mode

Make the app safe to host where strangers can reach it, and publish the repo with a history that names no employer product.

## Requirements

- [ ] **R1** With `PUBLIC_DEMO=true`, `outbox.send` only logs: no email or Telegram delivery even when SMTP or Telegram settings are present.
- [ ] **R2** With `PUBLIC_DEMO=true`, enrichment never fetches a real web page (no outbound HTTP from user-supplied domains); it stores a canned page that says live fetching is off. Tests that inject a fetcher keep working.
- [ ] **R3** With `PUBLIC_DEMO=true`, any POST, PUT or PATCH with no `Content-Length` or a body over 1 MB gets 413 before it reaches a route.
- [ ] **R4** With `PUBLIC_DEMO=true`, the worker wipes every table and re-seeds on start and every 6 hours, so whatever a visitor leaves is gone.
- [ ] **R5** Off by default; behaviour without `PUBLIC_DEMO` is unchanged. `uv run pytest -q` green. `.env.example` and README say what demo mode does.
- [ ] **R6** The published repo's full history names no employer, client or employer product, and has no key-shaped strings.

Files in scope: `opsdesk/outbox.py`, `opsdesk/modules/enrich/__init__.py`, `opsdesk/app.py`, `opsdesk/cli.py`, `.env.example`, `README.md`, `tests/test_public_demo.py`. Conventions: copy `tests/test_core.py`.

Grill waived: small, off by default, no money or auth change; one isolated review because it is a security change.
