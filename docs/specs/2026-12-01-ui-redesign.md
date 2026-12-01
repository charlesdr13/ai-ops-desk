# UI redesign: modern polished dashboard

Replace the stock admin look with a modern product dashboard at the finish level of Linear, dark by default with a light theme switch, so a founder who has never seen it can say within 10 seconds what the builder makes, that real AI is working right now, and how to hire him. Same pages, same features, same JS behaviour; a new design system.

## Requirements

- [ ] **R1** One design system in `opsdesk/web/style.css`: tokens for surfaces, text, lines, one accent (not Tailwind blue `#2563eb`/`#1d4ed8` and not the generic violet `#7c5cff`), status colours, type scale, spacing and radius, defined for a dark theme (default) and a light theme (`:root[data-theme="light"]`). Every colour used by any page comes from a token; no page sets a colour inline.
- [ ] **R2** A theme switch in the shell toggles dark/light, is keyboard-usable with an accessible name, persists in `localStorage`, and applies to the shell and to the module page inside the iframe (including after navigating between modules) with no flash of the wrong theme on load.
- [ ] **R3** Shell (`index.html`): brand plus a one-line statement of what the builder makes, module navigation (still built from `/api/modules`), the live usage readout from `/api/llm/stats` (model, calls today, cost of cap) with a live indicator, a primary "Hire me" action and the theme switch, all visible without scrolling at 1440x900 and at 390px.
- [ ] **R4** Desk (`desk.html`) first view is the hero: a headline saying what the builder makes and that the visitor can try it, the request box with one-click examples, and the live step timeline (route, thoughts, tool calls, approval, answer) where each AI call shows model, tokens, cost and latency; Approve/Reject inline; the final answer is the most prominent element once present. Every existing element id, class and handler the page's script uses keeps working.
- [ ] **R5** The other module pages (replies, enrich, docs_bot, followups, reports, gate) use the same system: one page-header pattern, the same buttons, inputs, tables, pills, empty and error states; every existing feature and script hook keeps working.
- [ ] **R6** The hire link is defined once and used everywhere it appears.
- [ ] **R7** Accessibility and motion: WCAG AA text contrast in both themes, visible focus on every control, tab order unchanged, `prefers-reduced-motion` disables non-essential motion, no horizontal scroll at 390px, no layout shift from loading data.
- [ ] **R8** `uv run pytest -q` green (105); no new dependency, no build step; no employer or client names; the deployed path60 browser test still passes in 15s or less.
- [ ] **R9** `DESIGN.md` describes the shipped system (tokens per theme, components, layout, rules).

Files in scope: `opsdesk/web/*.html`, `opsdesk/web/style.css`, `opsdesk/web/gate.js`, `opsdesk/web/fmt.js` (shared display formatting, added in the review fix), `tests/test_web.py`, `.gitignore` (impeccable screenshots), `.impeccable/config.json` and `.impeccable/surfaces/` (the direction contract), `opsdesk/web/fonts/` (an OFL font may be added as a file), `DESIGN.md`, `PRODUCT.md`. Conventions: keep each page's existing script logic; copy the tokens-then-elements-then-components order of the current `style.css`.

## Grill verdict

Grill waived: UI router has no grill step by design.
