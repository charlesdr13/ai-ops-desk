# Design system

Light, boxy operator UI: a cool grey canvas, white bordered boxes with square-ish corners, one blue accent for actions and the current page. Small corner radii, quiet gradients on secondary buttons, uppercase table headers.

Everything lives in `opsdesk/web/style.css`. Module pages link that one file and use its tokens and classes; a page's own `<style>` block is for layout only (grids, columns), never colours or type.

## Tokens

| Group | Tokens | Use |
|---|---|---|
| Surfaces | `--bg` `#f3f6f9`, `--panel` `#ffffff`, `--raised` `#f8fafc`, `--hover` `#eef2f6`, `--control` `#e7ecf2` | canvas, boxes, table headers and code, hover rows, pills |
| Text | `--heading` `#17212c`, `--text` `#202731`, `--muted` `#56616e`, `--faint` `#8b96a3` | headings, body, labels and secondary, placeholders only |
| Lines | `--line` `#d6dee7`, `--line-strong` `#bbc6d2` | box borders and dividers, input borders |
| Accent | `--accent` `#2563eb` (white text 5.2:1), `--accent-hover` and `--accent-text` `#1d4ed8` (links, 6.2:1 on the canvas), `--accent-soft` | primary buttons, links, focus ring, chat bubbles |
| Status | `--ok` `#1f7a4d`, `--warn` `#8a5400`, `--danger` `#b3261e` | success, waiting, errors and destructive actions |
| Type | `--font` Figtree (bundled, OFL), `--mono`; body 14px weight 420, strong weight 480; `--fs-xs` 11 to `--fs-xl` 26 | |
| Space | `--s1` 4 to `--s6` 32 (4px grid); radius `--r-sm` 3, `--r` 4, `--r-lg` 6 | |
| Depth | `--shadow` (buttons, active nav), `--shadow-card` (boxes) | |

## Components

- **Buttons.** `button` is primary (accent). `button.secondary` for everything that is not the main action on the screen; `button.danger` for delete and reject. One primary button per area.
- **Inputs.** `input`, `textarea`, `select` share one look: 34px high, `--line-strong` border, accent ring on focus.
- **Card.** `.card` groups one task (a form, a list, a thread). Cards do not nest.
- **Table.** Uppercase spaced headers on `--raised`, row hover, no zebra stripes. Wrap wide tables in a `.scroll` div on narrow screens.
- **Pill.** `.pill` for a status or category inside a row.
- **Text helpers.** `.muted` for secondary text, `.error` for a failed action message.

## Layout

The shell (`index.html`) is a 220px sidebar plus the module page in an iframe. Below 720px the sidebar becomes a horizontal scrolling bar at the top. Module pages use `.page` (24px padding, 1200px max width).

## Rules

- No new hex values in module pages: add a token here first.
- Focus is always visible (`:focus-visible` ring); do not remove outlines without the ring.
- Text contrast: `--text` is 12.6:1 or better on every surface, `--muted` 5.3:1 or better. `--faint` (about 3:1) is only for placeholders.
