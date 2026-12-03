# Make every page after the Desk understandable at a glance

Date: 2026-12-03. Run: cstack ui. Owner ask: "i cant really understand the other pages" (the Desk is clear, the six other pages are not).

## Problem (seen on the live site, first-time visitor, 1440x900)

- Docs bot: setup forms take two thirds of the screen; nothing says "brightside" is a sample cleaning company; "knowledge base", "passages", "handoffs".
- Enrichment: the upload form is on top and the finished sample result is below the fold; "Batch", "ICP", "Fit", "Mail", "Demo score 90 against the ICP".
- Follow-ups: three admin tables, "Sequences", "Enrolled", "Trigger", "Ref", "the next tick enrolls it"; you never see what a reminder says.
- Approvals: completely empty for a new visitor; "Audit log", "Raw request".
- Replies and Reports: readable, but "Cold email", "All categories", "every module", "LLM".

## Requirements

- R1 Every one of the six pages says in its header, in plain words, what it does and who it is for (a "For:" line), the way the Desk does.
- R2 From landing on each page, a finished result is visible with 0 clicks or reachable with 1 click, with no typing or upload:
  Docs bot = click a sample question, get a cited answer; Enrichment = the scored sample list visible above the upload form;
  Follow-ups = the actual reminder messages a customer gets, shown with a sample name; Replies = the AI draft already open;
  Reports = the latest report open; Approvals = a "Send a sample request" button that files a Desk request through the existing
  `POST /api/desk/requests`, and its approval card appears on this page.
- R3 Zero banned words in the visible text of the six pages (labels, headings, buttons, empty states and sample data shown):
  KB, knowledge base, batch, tick, enroll*, sequence*, ref, categor*, payload, ICP, LLM, module, passage*, handoff*, audit, trigger, raw.
  Counted by a Playwright script over each page's rendered text.
- R4 Wording the pages display, nothing else: enrich seed "Demo batch" becomes "Sample lead list" and its fit reason drops "ICP";
  the enrich mock fit reason and the enrich model prompt ask for "your ideal customer", not "ICP"; the report section "LLM" becomes
  "AI calls" (tests/test_reports.py string updated to match) and the summary prompt asks for plain words. The enrich seed still
  recognises the old name, so an existing database does not get a second sample list.
  Charles OK 2026-12-03: the Enrichment page is renamed "Lead research" (menu title, page title, report section).
- R5 No API shape, route, privacy rule or test changes beyond R4's strings. Approvals' sample button uses the existing Desk request endpoint; the sample text asks for a saved note so the request always reaches approval. `uv run pytest -q` stays at 135 passed (plus any new test).
- R6 Same design system: only existing tokens and classes plus at most a few rules in style.css; no inline colours; CLS 0;
  Lighthouse accessibility and best practices >= 98 on the pages measured.
- R7 Proof: a fresh reviewer given only each page's screenshot answers what it does, who it is for, and what to click first,
  correctly for 6 of 6 pages; a Playwright script counts clicks to the first result (<= 1 on every page).
- R8 Charles sees the URL and before/after screenshots and says OK before any commit.

## Out of scope

New features, API changes, the Desk page, the sidebar, merging or dropping pages (only proposed if a page still fails R7).

## Grill verdict

Grill waived: UI router has no grill step by design.

## Sign-off

- [x] R1 All six headers carry a plain "what it does" line and a "Who it's for:" line (screens /after, cold reader got who right 6/6).
- [x] R2 proof.js (Playwright, local mock): clicks to first result docs_bot 1, enrich 0, followups 0, replies 0, reports 0, gate 1.
  New test_approvals_sample_request_reaches_approval proves the sample text reaches a pending desk.create_note approval.
- [x] R3 proof.js banned-word count 0 on all six (innerText + placeholder, aria-label, title). Old seed names on a live
  database are wiped at worker start and every 6 hours by reset_demo (cli.py:18), so they do not survive a deploy.
- [x] R4 Wording only; test_seed_keeps_one_sample_list_after_rename proves no second sample list on an old database.
- [x] R5 uv run pytest -q: 137 passed (135 + 2 new). No route, API shape or privacy change. ruff: 21 before, 21 after.
- [x] R6 CLS 0.0000 on all six at 1440 and 390, also with every API call delayed 600ms (enrich form now appears after
  the list loads; it shifted 0.17/0.41 before this fix). Lighthouse a11y 100/100/98/98/98/98 (98s = shell skip-link,
  pre-existing), best practices 100 on all six.
- [x] R7 Cold reviewer (fresh agent, screenshots only) named what, who and first click correctly for 6/6.
- [x] R8 Charles saw the URL and before/after screenshots and said "go" (2026-12-03), with the Lead research rename.
