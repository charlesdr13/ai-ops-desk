# Design system

A quiet, dense product dashboard. Dark by default: neutral near-black surfaces (the portfolio's #111) stepped by elevation, hairline borders, one red accent (Charles's portfolio red-500) for action and the running step, a status green for "live", and mono numerals for model, tokens, cost and time. The light theme is the same system on neutral paper whites. 6px corners, no gradients, no glass, no glow.

Everything lives in `opsdesk/web/style.css`, in this order: tokens, then elements, then components (shared, shell, desk). Module pages link that one file and use its tokens and classes. A page's own `<style>` block is for layout only (grids, columns, reserved heights) and uses tokens; no page sets a colour.

## Themes

Dark tokens sit on `:root`; light overrides them on `:root[data-theme="light"]`. The choice is stored in `localStorage` under `opsdesk.theme` (`"light"` or `"dark"`, missing means dark).

- Every page has the same one-line script in `<head>`, before the stylesheet, that sets `data-theme="light"` on `<html>` when stored. So there is no flash of the wrong theme, and a module page opened on its own still follows the choice.
- The shell's switch (`#theme`, a real `<button>` with `aria-label="Light theme"` and `aria-pressed`) writes the key and sets `data-theme` on the shell and on the module page inside the iframe. When the iframe loads a new module, the shell sets it again. That covers browsers where storage is blocked.
- `color-scheme` follows the theme, so native controls (date pickers, scrollbars) match.

## Tokens

| Group | Token | Dark | Light | Use |
|---|---|---|---|---|
| Surfaces | `--bg` | `#0b0b0b` | `#eeeeee` | shell chrome (sidebar) |
| | `--canvas` | `#111111` | `#f7f7f7` | page background inside the iframe |
| | `--panel` | `#171717` | `#ffffff` | cards |
| | `--raised` | `#1c1c1c` | `#f5f5f5` | secondary buttons, code, the drafted deliverable |
| | `--hover` | `#232323` | `#efefef` | row and nav hover |
| | `--control` | `#2b2b2b` | `#e5e5e5` | active nav, selected item, pills, inline code |
| | `--field` | `#0e0e0e` | `#ffffff` | inputs, textareas, selects |
| Text | `--heading` | `#f5f5f5` | `#111111` | headings, input text, emphasis |
| | `--text` | `#d4d4d4` | `#262626` | body |
| | `--muted` | `#a3a3a3` | `#595959` | secondary text, labels, table headers |
| | `--faint` | `#8f8f8f` | `#6b6b6b` | placeholders only |
| Lines | `--line` | `#262626` | `#e3e3e3` | card borders, row dividers |
| | `--line-strong` | `#383838` | `#cccccc` | button borders, timeline rail |
| | `--field-line` | `#666666` | `#8a8a8a` | input, textarea and select borders (3:1 or more, WCAG 1.4.11) |
| Accent | `--accent` | `#fb2c36` | `#c8101a` | primary buttons, Hire me, focus ring, running and waiting step |
| | `--accent-hover` | `#ff4a52` | `#a80d15` | primary hover |
| | `--on-accent` | `#1a0203` | `#ffffff` | text on the accent |
| | `--accent-text` | `#ff6b71` | `#b80f18` | links |
| | `--accent-soft` / `--accent-line` | 10% / 42% accent | 7% / 38% accent | the approval bar, user chat bubbles |
| Status | `--ok` | `#4cc38a` | `#18744a` | live dot, finished steps, the answer |
| | `--ok-soft` / `--ok-line` | 9% / 34% ok | 6% / 30% ok | the final answer box |
| | `--warn` | `#e2b546` | `#855700` | reserved for warning text |
| | `--danger` | `#fb923c` | `#b45309` | errors, failed step, destructive buttons (orange, so it never reads as the red accent) |
| | `--danger-soft` / `--danger-line` | 10% / 34% danger | 6% / 30% danger | the failed pill |
| Depth | `--shadow`, `--shadow-lg` | | | buttons and cards; the framed main area and the answer |

Type: `--font` is Open Sauce Sans (bundled, OFL, Regular for weights below 600 and Bold from 600). `--display` is Bebas Neue (bundled, OFL), used for page titles and the Desk headline, as on Charles's portfolio. `--mono` is Geist Mono (bundled, OFL, variable 100 to 900) over the platform monospace stack, used only for data: model, tokens, cost, seconds, code. Both fonts are woff2 in `web/fonts/` with their licences. Sizes: `--fs-xs` 12, `--fs-sm` 13, `--fs` 14 (body), `--fs-md` 15, `--fs-lg` 17, `--fs-title` 20 (the Desk stage title), `--fs-xl` 34 (page titles, Bebas), `--fs-display` 40 to 60 (the Desk headline, Bebas). Weights: `--w-body` 420, `--w-medium` 520, `--w-strong` 600. Numerals are tabular in tables, pills, meta and the usage readout, not in prose.

Space: `--s1` 4 to `--s7` 48 on a 4px grid. Radius: `--r` 6 (cards, controls), `--r-sm` 4 (pills, code). `--ease` is an exponential ease-out.

### Contrast (WCAG, measured from the tokens)

| Pair | Dark | Light |
|---|---|---|
| `--text` on `--panel` / `--canvas` | 12.1 / 12.7 | 15.1 / 14.1 |
| `--muted` on `--panel` / `--control` | 7.1 / 5.6 | 7.0 / 5.6 |
| `--faint` (placeholder) on `--field` | 6.0 | 5.3 |
| `--accent-text` (links) on `--panel` | 6.5 | 6.7 |
| `--on-accent` on `--accent` | 5.2 | 5.9 |
| `--ok` on `--panel` | 8.1 | 5.8 |
| `--danger` on `--panel` | 7.9 | 5.0 |
| `--heading` on the answer box (`--ok-soft` over panel) | 14.3 | 17.4 |
| `--accent` focus ring on `--canvas` (non-text, 3:1 needed) | 5.0 | 5.5 |

`--faint` drops below 4.5 on `--control` and `--hover`. It is never used there.

## Components

- **Buttons.** `button` is primary (accent fill, `--on-accent` text). `button.secondary` (raised, strong border) for everything that is not the main action in its area. `button.danger` for destructive actions. One primary per area. `.chip` is the round small secondary used for Desk examples. `.icon-btn` is a square secondary holding a 16px stroke SVG.
- **Inputs.** `input`, `textarea` and `select` share one look: `--field` fill, `--field-line` border, 34px high (buttons match), accent border and ring on focus. File inputs style `::file-selector-button` as a small secondary button.
- **Page header.** `.page-head` holds an `h1` plus a one-line purpose `p`, with an optional `.actions` slot on the right for the page's primary action or filter. A hairline sits under it. Every module page starts with one, plus a `.for` line under it ("**Who it's for:** ...") so a first-time visitor knows in seconds whether it fits their business.
- **Card.** `.card` groups one task (a form, a list, a thread). Cards do not nest. A `h2` directly inside a card is 15px.
- **Table.** Sentence-case headers in `--muted` 12.5px over a strong rule, hairline rows, row hover, no zebra. Wide tables sit in `.scroll`, which scrolls sideways inside the page on a phone.
- **Pill.** `.pill` for a status or category inside a row; `.pill.ok` (done, approved, sent), `.pill.wait` (pending, needs answer, viewed), `.pill.bad` (failed, rejected; red tint and ring like the others). Module pages format data through `fmt.js` (`fmt.when` relative or short date, `fmt.label` for snake_case, `fmt.money`, `fmt.pill`); never print raw ISO or snake_case. `button.secondary[aria-pressed=true]` is the quiet selected state (Docs bot knowledge base). The shell shows one line of `.demo-note` under the usage readout, and the 390px nav fades the edge that has more tabs behind it.
- **Text helpers.** `.muted` for secondary text. `.error` for a failed action (hidden while empty, `role="alert"` on the page's error line).
- **Empty states.** One muted line saying what is missing ("Nothing waiting.", "No reports yet."). The shell's full-page `.empty` is for "no modules" and "API down".
- **Live dot.** `.live-dot` and the usage readout's dot are status green and the Desk dot pulses gently (opacity, 2.4s) four times when a live model is connected, then holds still; offline it is grey and still. The usage dot is static.
- **Timeline (Desk).** `.steps` is a list with a 1px rail. Each `.step` has a node (`.ico`): neutral for thoughts and tool calls, green ring for done (`.ok`), accent ring for `.wait` and `.busy` with a 1.6s expanding ring, red for `.bad`. The page script writes a state word into `.ico`; CSS hides it visually and screen readers still read it. `.meta` shows model, tokens, cost and seconds in mono, separated by hairlines. `.doc` is the drafted deliverable. `.gatebar` is the inline approval: an accent-tinted bar with Approve and save and Reject. `.answer` is the final answer: 17px heading-coloured text in a green-tinted box with the deep shadow, the most prominent thing in a finished run.

## Layout

- **Portfolio home** (`index.html`, `/`). Charles's folio world, always dark: Bebas Neue hero over a red particle canvas, the whole app (`app.html`) in a same-origin iframe, then his work. Its `<style>` block uses tokens, with three sanctioned literals from his folio: the `#6b6b6b` title grey, `#9ca3af` body ink and the `#ff0000` letter-hover glow.
- **Shell** (`app.html`; `/` is the portfolio home, which keeps Charles's own folio look: Bebas Neue, #111, red-500, the red particle field). On wide screens: a 248px sidebar on `--bg` holding the brand mark and the name on one row, the statement of what Charles builds under them at full width, the module nav (built from `/api/modules`), and at the foot the usage card (`/api/llm/stats`, polled every 5s), Hire me and the theme switch. The mark is a 26px accent rounded square with a router glyph in `--on-accent`: one node branching to three, the Desk's request-to-agents idea; the same drawing is the favicon (inline SVG data URI). Each nav link has a 16px icon from one authored set (16px grid, 1.5 stroke, round ends, like the theme and hire icons, `ICONS` in `app.html`); icons sit at 80% opacity and the active one turns `--accent-text`. Approvals carries a mono count of actions waiting (`/api/gate/pending`, every 5s, hidden at 0). The usage card shows the same five lines live and offline: a dot and "Live model" or "Offline mode", the model name or "Canned answers, no AI key set", a hairline, then Calls today, Spend today and Typical reply as label-value rows with mono values. The module page fills a framed `--canvas` area with an 8px gutter. At 720px and below it becomes a stacked top bar. Row 1: brand and statement, then Hire me (short label) and the theme switch. Row 2: the nav, scrolling sideways, with the active module scrolled into view. Row 3: the usage readout on one or two lines (dot, model, calls, spend; labels and latency are dropped). The module page fills the rest.
- **Desk.** Two columns from 1080px up. On the left: the headline, the lede, the hire line, then the request card with the example chips. On the right, the largest element: the "Live run" stage with the engine status and the timeline card. Before a run, the stage shows a four-step preview of what will happen. Below 1080px the columns stack, request first. The ticket queue is a collapsed `details` under both.
- **Module pages** use `.page` (32px top, 40px sides, 1200px max) with the page header first. Two-panel pages (Replies, Reports, Docs bot) use grids that collapse to one column on narrow screens.

## Rules

- Every colour comes from a token. No hex, `rgb()` or colour in a page's `<style>` block or inline `style`. Add a token for both themes first.
- One accent. It means "act here" or "this is running". Status colours mean status only.
- The hire link is defined once: `HIRE` in `app.html` (the portfolio home links it directly). Any `<a data-hire>` in the shell or in a module page gets that URL from the shell. Until then it is `visibility: hidden`, so its space is kept. Never hard-code the URL in a page.
- Focus is always visible: a 2px accent outline, offset 2px (0 on text fields). Never remove it without a replacement.
- Motion: one system, tied to a state change, transform and opacity only. Tokens `--dur-1` 120ms (press, hover), `--dur-2` 180ms (enter, fade), `--dur-3` 240ms (reveal), `--ease` cubic-bezier(.2, .8, .2, 1). `.enter` is translateY(5px) + opacity 0. Lists are keyed (`fmt.morph` in `fmt.js`, `data-k`): a row enters once when it is new and a poll that brings nothing changes nothing, so nothing replays. One exception: a removed card collapses its height (`[data-leave] > .leave`, `interpolate-size`) so what is below does not snap up. Also: the page cross-fade in the shell, the sliding nav indicator, the pulsing running step and the live Desk dot, the approval gate sliding in and resolving, the final answer reveal, usage numbers ticking, press feedback (scale .96). A first fill enters nothing and `.enter` is removed once played. The theme switch is instant (a full-screen cross-fade dropped frames on slow CPUs). `prefers-reduced-motion: reduce` turns off all animation, movement and the collapse, and keeps the opacity fades (page cross-fade, gate resolve).
- No layout shift from loading data. The usage readout reserves its height (137px in the sidebar, 36px in the top bar). The Desk stage hugs its run; the form column sets the row height, so nothing below it moves. Follow-ups and Approvals reserve their data regions. Measured CLS: 0.01 or less on every page.
- Works at 390px with no page-level horizontal scroll. Wide tables scroll inside `.scroll`.
- Icons are inline SVG with a 1.5 to 1.8 stroke in `currentColor`, never emoji or Unicode glyphs.
- No employer or client names, logos or case studies anywhere.
