# Design system

Dark, dense, quiet UI for an operator who spends the day in it: content first, chrome barely there, one accent colour that only marks what can be clicked or what is selected.

Everything lives in `opsdesk/web/style.css`. Module pages link that one file and use its tokens and classes; a page's own `<style>` block is for layout only (grids, columns), never colours or type.

## Tokens

| Group | Tokens | Use |
|---|---|---|
| Surfaces | `--bg` `#0b0c0e`, `--panel` `#131417`, `--raised` `#1a1b1f`, `--hover` `#202227` | page, cards and sidebar, inputs and code, hover rows |
| Text | `--text` `#e6e7ea`, `--muted` `#8a8f98`, `--faint` `#5c616a` | body, labels and secondary, placeholders |
| Lines | `--line` `#23252a`, `--line-strong` `#2e3138` | dividers and card borders, input and button borders |
| Accent | `--accent` `#2563eb` blue (white text 5.2:1), `--accent-hover`, `--accent-text` `#6ea0ff` (links, 6.2:1 or better on every surface), `--accent-soft` | primary buttons, links, active state, focus ring |
| Status | `--ok` `#4cb782`, `--warn` `#e2a336`, `--danger` `#eb5757` | success, waiting, errors and destructive actions |
| Type | `--font` Inter (bundled, OFL), `--mono`; sizes `--fs-xs` 11 to `--fs-xl` 20, body 13px | |
| Space | `--s1` 4 to `--s6` 32 (4px grid); radius `--r-sm` 4, `--r` 6, `--r-lg` 8 | |

## Components

- **Buttons.** `button` is primary (accent). `button.secondary` for everything that is not the main action on the screen; `button.danger` for delete and reject. One primary button per area.
- **Inputs.** `input`, `textarea`, `select` share one look: 30px high, `--line-strong` border, accent ring on focus.
- **Card.** `.card` groups one task (a form, a list, a thread). Cards do not nest.
- **Table.** Small muted headers, row hover, no zebra stripes. Wrap wide tables in a `.scroll` div on narrow screens.
- **Pill.** `.pill` for a status or category inside a row.
- **Text helpers.** `.muted` for secondary text, `.error` for a failed action message.

## Layout

The shell (`index.html`) is a 220px sidebar plus the module page in an iframe. Below 720px the sidebar becomes a horizontal scrolling bar at the top. Module pages use `.page` (24px padding, 1200px max width).

## Rules

- No new hex values in module pages: add a token here first.
- Focus is always visible (`:focus-visible` ring); do not remove outlines without the ring.
- Text contrast: `--text` is 13.9:1 or better on every surface, `--muted` 5.3:1 or better. `--faint` (about 3:1) is only for placeholders.
