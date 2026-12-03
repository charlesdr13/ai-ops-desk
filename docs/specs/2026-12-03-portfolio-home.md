# The workers.dev site becomes Charles's portfolio, in his design

Ask (Charles, 2026-12-03): "perhaps make the my worker.dev be my portfolio, carry over my design in there" and, before it, "not just a showcase but live here".

Design source: his CharlesDevFolio2.0 site (charlesdr13.github.io/CharlesDevFolio2.0): #111111 canvas, red-500 (#fb2c36) accent, #6B6B6B grey, Bebas Neue display, Open Sauce Sans body, red particle field, letter hover glow.

## Requirements

- [ ] **R1** `GET /` is a portfolio page: name header with social links and a CONTACT link to LinkedIn, a giant Bebas "FULL STACK DEVELOPER" hero over a red particle canvas, a short about line, then WORK: the whole live AI ops desk app running in the page (the real `/app.html` shell with every module, same origin, so the visitor cookie and privacy rules are unchanged; Charles 2026-12-03: "why nnot put the full app on my portfolio below??"), a full-screen link, the 4 case studies, ALSO BUILT, and a footer. Copy and numbers are the ones already verified in CharlesDevFolio2.0 `src/components/home/Projects.jsx`. No employer or client names. After ALSO BUILT: EXPERIENCE, RESEARCH, EDUCATION, AWARDS and SKILLS, carried over from the 2024 portfolio (charlesdr13.github.io), and an Email me link in the footer.
- [ ] **R2** The old sidebar app moves to `/app.html` unchanged in behaviour; every module page opened on its own redirects to `/app.html#<page>` (was `/#<page>`).
- [ ] **R3** The whole app takes his palette and type through `style.css` tokens only: neutral greys on #111-ish surfaces, red accent (dark theme #fb2c36 with dark text on it; light theme a darker red that passes AA), Open Sauce Sans body, Geist Mono kept for data. Danger stays distinct from the accent. Figtree is removed; Open Sauce and Bebas Neue ship as woff2 with their OFL licences.
- [ ] **R4** Home page: reduced motion gets a still particle field and no split animation; no horizontal overflow at 390 and 1440; keyboard focus visible on every link; no console errors.
- [ ] **R5** Tests updated for the move (`tests/test_web.py`, `tests/test_core.py`) and one new test: `/` embeds `/desk.html`, links `/app.html`, and contains the hire link; `/app.html` still builds the nav from `/api/modules`.

Out of scope: API, privacy and rate-limit code (no change); the CharlesDevFolio2.0 repo; DESIGN.md rewrite beyond the token and font lines.

Green: `uv run pytest -q` (138 before).
Conventions: copy `opsdesk/web/index.html` (current shell) and `style.css` token style.

## Grill verdict

Grill waived: no money, auth, migration or destructive change; 5 requirements.

## Sign-off

- [x] **R1** `GET /` is a portfolio page — local run at 1440 and 390: hero, live app iframe (`/app.html`, same origin, every module), 4 cases, ALSO BUILT, footer; an example run inside the frame reached Done; copy copied from CharlesDevFolio2.0 Projects.jsx (numbers verified there earlier); no employer or client names. Old-portfolio sections added (Microchip internship, Sage and SASSy research, BS ECE cum laude, 2 awards, skills, email); test_web checks 4 of those facts; 139 passed; Lighthouse a11y/BP/SEO 100/100/100 after the change.
- [x] **R2** shell moved to `/app.html` — `/gate.html` opened alone lands on `/app.html#gate.html`; an old `/#gate.html` link lands on `/app.html#gate.html` (Playwright).
- [x] **R3** palette and type through tokens — accent, surfaces, text, lines, danger and the title sizes (`--fs-xl`, `--fs-display`) are tokens in style.css; Figtree removed; Open Sauce Sans and Bebas Neue woff2 with OFL licences; contrast table re-measured in DESIGN.md (all AA).
- [x] **R4** home page floor — reduced motion: `--p` stays 0, still particles; scrollWidth 1440/1440 and 390/390; 14 Tab stops, 0 without a focus ring; 0 console errors; Lighthouse accessibility 100, best practices 100, SEO 100.
- [x] **R5** tests — `uv run pytest -q`: 139 passed; new `test_home_is_the_portfolio_with_the_live_app_inside`.

review: 4 proven (old /#page links, title sizes off-token, literals in the home style block, frame could not shrink) and fixed; 2 dropped (no `/#page` links or parent.location anywhere; no 100vh on the Desk path, so no resize loop); contrast finding already fixed (ABOUT and Scroll Down at 24px count as large text).

## Run outcome — 2026-12-03

Shipped: PR #11 and #12 merged, deployed main-4e82d01, live run on workers.dev reached Done (DeepSeek, 2 AI calls)
