# Below-hero redesign: every section a visual

Goal: every section under the hero on the portfolio home (`opsdesk/web/index.html`) stops being plain stacked text. Each one gets its own layout, drawn icons, and data visuals built from the numbers the page already states.

Direction: "every system drawn as its wiring". The page's world stays (black #111, red-500, Bebas Neue headings, Open Sauce body, the red particle field). The work reads like schematics: nodes, hairline traces, and a red signal that runs along a trace when it scrolls into view. The numbers become marks you can count: bars to scale, one dot per mailbox, one square per service.

## Requirements

- **R1** Every case study in Work gets a flow diagram of how the system works (nodes with drawn icons joined by traces), plus a visual for each number it states (bars to scale, counted grids, pips).
- **R2** Also built is a bento grid of tiles with different sizes, each with its own small visual, not one repeated card.
- **R3** Experience is a timeline with a rail and icon nodes. Research is two device panels, each with a drawn schematic. Education and Awards each get their own visual (rank, 1 of 10 finalists). Skills become icon groups with each tool as a chip. The footer becomes a clear contact block with icons.
- **R4** At least 25 inline SVG icons from one set (24px grid, 1.5 stroke, round ends, `currentColor`), defined once as a sprite. No emoji or Unicode stand-ins.
- **R5** Every fact on the page stays word for word. Nothing new is claimed and no employer or client is named.
- **R6** The ask bot still finds all 23 facts. Its scores on `dev.json`, `questions.json` and `questions2.json` and its self-retrieval (57/60) do not drop.
- **R7** Lighthouse is 99 or more on all four categories over 3 runs, with no layout shift. No sideways scroll at 390px. Keyboard focus is visible. With reduced motion, nothing moves and every visual shows its final state.
- **R8** No new libraries, fonts or network requests. The page stays at or under 20 KB gzipped.
- **R9** `pytest` passes.

Files in scope: `opsdesk/web/index.html` only. Conventions: DESIGN.md "Portfolio home" and the existing `<style>` block.
Green: `.venv/bin/python -m pytest -q`.

Grill waived: a single-file UI change with no money, auth or data paths.
