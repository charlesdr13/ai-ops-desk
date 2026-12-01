# Enrichment

Upload a CSV of domains; each row becomes a background job that fetches the homepage, finds the mail provider and asks the LLM for a company summary and an ICP fit score.

## Use

- `POST /api/enrich/batches` multipart: `file` (CSV, column `domain`, optional `company`, max 500 rows), `icp` (text), `name`. Enqueues one `enrich.row` job per row.
- `POST /api/enrich/batches/{id}/run` re-queues rows that are not `done`. Done rows are never processed again.
- `GET /api/enrich/batches`, `GET /api/enrich/batches/{id}` (rows sorted by fit score), `GET /api/enrich/batches/{id}.csv` (export).
- Page: `enrich.html`. Agent tool: `enrich.lookup {domain}` (read) returns the stored result or `{"found": false}`.

## How a row runs

1. Fetch `https://<domain>` (10s timeout, follows redirects), keep the HTTP status. Visible text only (scripts, styles, tags removed), capped at 6000 characters.
2. MX lookup with `dnspython`: `google`, `microsoft`, `other` or `none`.
3. `complete_json` returns `company_name`, `industry`, `summary`, `services`, `fit_score` (0-100), `fit_reason`. The mock uses the page title, keyword industry and ICP word overlap.
4. Any error re-raises to the job queue (retry with backoff). After 3 attempts the row is `failed` and shows the error.

`enrich.fetcher` and `enrich.resolver` are module-level callables; tests replace them, so no test touches the network. Tables: `enrich_batches`, `enrich_rows`. `opsdesk seed` loads one finished demo batch of 8 fictional domains.

Limits: no robots.txt check, one page per domain, CSV export prefixes cells starting with `= + - @` with `'`.
