---
name: Ibid
description: Research you can check. Every claim one click from its source sentence, highlighted in place.
colors:
  paper: "#ffffff"
  paper-sunk: "#f5f5f2"
  paper-hover: "#fafaf7"
  ink: "#161616"
  ink-2: "#474b52"
  ink-3: "#686d75"
  rule: "#e1e2df"
  rule-strong: "#c9cbc7"
  ink-hover: "#333333"
  custom-col: "#fcfcfa"
  custom-col-head: "#efefe9"
  spine: "#ffffff"
  spine-ink: "#161616"
  spine-ink-2: "#474b52"
  spine-rule: "#efefe9"
  spine-edge: "#161616"
  on-hl: "#161616"
  hl-support: "#ffe94d"
  hl-limit: "#ff9fcd"
  hl-verified: "#8fe6b1"
  hl-select: "#aedcff"
  ok-ink: "#17643b"
  limit-ink: "#9c1452"
  fail-ink: "#b3261e"
  wait-ink: "#7a5b00"
  warn-rule: "#d9b44a"
  warn-ground: "#fffbea"
typography:
  display:
    fontFamily: "Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "2.5rem"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.5
  title:
    fontFamily: "Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 700
    lineHeight: 1.35
  body:
    fontFamily: "Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "tnum"
  source:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.7
  label:
    fontFamily: "Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 700
    lineHeight: 1.5
  data:
    fontFamily: "Atkinson Hyperlegible Mono, ui-monospace, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.5
  wordmark:
    fontFamily: "Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "-0.02em"
rounded:
  sharp: "2px"
spacing:
  s1: "4px"
  s2: "8px"
  s3: "12px"
  s4: "16px"
  s5: "20px"
  s6: "24px"
  s8: "32px"
  s10: "40px"
  s12: "48px"
  s16: "64px"
  row: "36px"
  spine-h: "52px"
components:
  button:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.sharp}"
    padding: "0 12px"
    height: "32px"
  button-hover:
    backgroundColor: "{colors.paper-sunk}"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.sharp}"
    padding: "0 12px"
    height: "32px"
  button-primary-hover:
    backgroundColor: "{colors.ink-hover}"
  button-large:
    padding: "0 20px"
    height: "40px"
  button-on-spine:
    backgroundColor: "{colors.spine}"
    textColor: "{colors.spine-ink}"
    rounded: "{rounded.sharp}"
    padding: "0 12px"
    height: "32px"
  button-on-spine-hover:
    backgroundColor: "{colors.spine-rule}"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.sharp}"
    padding: "0 12px"
    height: "32px"
  spine:
    backgroundColor: "{colors.spine}"
    textColor: "{colors.spine-ink}"
    padding: "0 20px"
    height: "52px"
  tab:
    textColor: "{colors.ink-3}"
    typography: "{typography.body}"
    padding: "0 12px"
    height: "40px"
  tab-selected:
    textColor: "{colors.ink}"
  segmented-option:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    padding: "0 12px"
    height: "30px"
  segmented-option-pressed:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
  grid-header:
    backgroundColor: "{colors.paper-sunk}"
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
    padding: "0 12px"
    height: "32px"
  grid-cell:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    padding: "8px 12px"
    height: "{spacing.row}"
  mark-support:
    backgroundColor: "{colors.hl-support}"
    textColor: "{colors.ink}"
  mark-limit:
    backgroundColor: "{colors.hl-limit}"
    textColor: "{colors.ink}"
  mark-verified:
    backgroundColor: "{colors.hl-verified}"
    textColor: "{colors.ink}"
  banner-fail:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.fail-ink}"
    rounded: "{rounded.sharp}"
    padding: "8px 12px"
  banner-warn:
    backgroundColor: "{colors.warn-ground}"
    textColor: "{colors.wait-ink}"
    rounded: "{rounded.sharp}"
    padding: "8px 12px"
---

# Design System: Ibid

## Overview

**Creative North Star: "The Marked-Up Printout"**

Ibid's screen is a researcher's printout after a careful afternoon with highlighters. White paper, graphite ink, a paper spine ruled in ink across the top (black at night), and a table dense enough to work from. Every claim on screen sits one click from the sentence it came from, and that sentence is shown highlighted in place in the paper's own words, set in a serif that reads as the source's voice rather than the product's.

The system is quiet so that the evidence can be loud. Colour is almost entirely absent from the chrome; the only saturated colour on screen is highlighter ink, and highlighter ink always means an evidence state. Density is high and calm: 13-14px UI text, 36px table rows, hairline rules instead of boxes, square corners, no shadows. It is built for hours of reading and judgement, not a demo glance.

The world deliberately refuses the AI-dashboard default: no cards floating on tinted grounds, no glow, no decorative gradients, no summary blobs with citation chips nobody checks.

**Key Characteristics:**
- Two themes. Light: white paper and graphite ink under a paper spine with a 2px ink rule. Dark: near-black paper and warm off-white ink under a black spine. The user picks light, dark or system from a three-stop switch in the spine.
- Highlighter inks are state, never decoration: yellow supports, pink limits or contradicts, green is verified verbatim, blue is the current selection.
- Three voices: Atkinson Hyperlegible for the product, Source Serif 4 for anything quoted from a paper, Atkinson Hyperlegible Mono for citation keys and numbers.
- Hairline rules, square 2px corners, flat surfaces.
- The signature interaction is the highlighter sweep: a 280ms ink sweep across the exact supporting sentence.

## Colors

A near-monochrome paper-and-graphite palette, with four highlighter inks reserved for evidence state and a small set of dark "ink" versions of those states for text and icons.

### Primary
- **Graphite Ink** (`ink`): the body text colour, the 1px border of every button, the fill of the primary button and of a pressed segmented option, the 3px underline of the selected tab, and the focus outline. It is the product's one "accent": the system's emphasis is ink weight, not hue.
- **Spine** (`spine`, `spine-edge`): the top bar. Paper with a 2px Graphite Ink rule beneath it in light; black (#0a0a0a) with a hairline beneath it in dark.

### Secondary: the highlighter inks (evidence states only)
- **Highlighter Yellow** (`hl-support`): the sentence in the source that supports the selected value or claim. Also the wordmark's underline stroke, the favicon's stroke and text `::selection`.
- **Highlighter Pink** (`hl-limit`): a sentence that limits or contradicts the value.
- **Highlighter Green** (`hl-verified`): the "Found verbatim" mark that confirms a quote was located in the source text.
- **Highlighter Blue** (`hl-select`): what the user is currently looking at. Selected rows, cells, papers, claims and critiques are tinted with it mixed into paper (`color-mix(in srgb, hl-select 40%, paper)`), never at full strength on large areas.

### Tertiary: state inks (text and icons on paper)
- **Verified Green Ink** (`ok-ink`): done steps, passed critiques, positive direction, the verify tick.
- **Contradiction Magenta Ink** (`limit-ink`): mixed-direction findings.
- **Failure Red Ink** (`fail-ink`): failed steps, failed critiques, negative direction, errors, the wavy underline on unverified values, the failure banner.
- **Waiting Amber Ink** (`wait-ink`): waiting or unverified status and warning-banner text.
- **Warning Rule** (`warn-rule`) and **Warning Ground** (`warn-ground`): border and fill of the warning banner only.

### Neutral
- **Paper** (`paper`): the page ground, button and input fill, source pane.
- **Sunk Paper** (`paper-sunk`): table header rows, the add-column well, button hover.
- **Hover Paper** (`paper-hover`): row and list-item hover.
- **Secondary Graphite** (`ink-2`): metadata, sub-copy, table header text.
- **Faint Graphite** (`ink-3`): tertiary text, placeholders, unselected tabs, counts.
- **Hairline** (`rule`): every divider between rows, panes and sections.
- **Strong Hairline** (`rule-strong`): input borders, table header underline, scrollbar thumb, link underline at rest.
- **Pressed Graphite** (`ink-hover`): primary button hover.
- **Margin Column** (`custom-col`) and **Margin Column Head** (`custom-col-head`): user-added table columns, so the user's own columns read as their annotations on the printout.
- **Spine Text** (`spine-ink`), **Spine Secondary** (`spine-ink-2`), **Spine Rule** (`spine-rule`): text, meta and hover fill on the spine.

### Dark theme
Same roles, re-valued for a dark room: paper #121212, sunk #1a1a1a, ink #ecece8, secondary #b9bbb6, tertiary #90939a, rules #2a2b2d / #3f4144; state inks lifted (#63d297 verified, #ff8ec8 mixed, #ff7b72 failure, #e8c65a waiting). Highlighter inks keep their hue and meaning, and text on them is always dark (`on-hl`, #161616) in both themes.

### Named Rules
**The Highlighter Means Evidence Rule.** The four highlighter inks appear only to mark evidence state (supports, limits, verified, selected) or as the brand's single yellow stroke. Never use them for decoration, categories, charts or emphasis.

**The Ink Is The Accent Rule.** Emphasis in the chrome comes from Graphite Ink (fill, 1px border, 3px underline, weight 700), not from hue. If something needs to stand out and it is not evidence, make it ink.

**The Pair Rule.** A highlighter state on paper is always paired with its ink version for any text or icon (yellow and pink highlights carry Graphite Ink text; the green verified mark sits beside a Verified Green Ink tick). Highlighter inks are backgrounds, never text colours.

## Typography

**Display Font:** Atkinson Hyperlegible (with system-ui, sans-serif)
**Body Font:** Atkinson Hyperlegible (with system-ui, sans-serif)
**Source Font:** Source Serif 4 (with Georgia, serif)
**Label/Mono Font:** Atkinson Hyperlegible Mono (with ui-monospace, monospace)

**Character:** A legibility-first sans for everything the product says, a bookish serif for everything the paper says, and a matching mono for keys and figures. The switch to serif is the cue that you are reading the source's own words.

### Hierarchy
- **Display** (700, 2.5rem, 1.1, -0.025em): the home question heading only. Drops to 1.75rem below 960px.
- **Wordmark** (700, 22px, 1, -0.02em): "ibid." on the spine. Light: ink letters over a Highlighter Yellow stroke across their lower 52-94% (ink on yellow, 14.7:1). Dark: the word marked in highlighter, a solid yellow block with dark letters (14.7:1). Never light letters over yellow: that combination measured 1.1:1 and was the reason for the change.
- **Headline** (700, 1.25rem): section headings on the home page (example, recent runs).
- **Title** (700, 1rem / 0.875rem): toolbar and claim-group headings; paper titles in lists and the source pane.
- **Body** (400, 0.875rem, 1.5, tabular numerals): all UI text. Tables use 0.8125rem.
- **Source** (400, 1rem, 1.7, max 68ch): abstracts in the source pane, synthesis summary and claim text (1.5-1.65 line height, max 72ch).
- **Label** (700, 0.75rem): table headers, form labels, status words, direction tags. Sentence case, no uppercase tracking.
- **Data** (400, 0.8125rem / 0.75rem): citation keys, counts, cost, clocks, search queries, funnels and numeric table cells (right-aligned).

### Named Rules
**The Source's Own Voice Rule.** Source Serif 4 is used only for text that comes from, or summarises, a paper. Product chrome, controls and the user's own input never use the serif.

**The Key Comes First Rule.** A paper is identified by its citation key in mono (e.g. `Gao2023`), placed before its title: first column of the table, first line of every paper row and source document.

## Layout

The workspace is a two-pane printout under a sticky 52px spine: a working area on the left (`minmax(0, 1fr)`) and the Source pane on the right (`minmax(340px, 30%)`), each scrolling independently within `100vh - 52px`. The working area stacks the tab row (40px tabs on a hairline), an optional run-status strip (min 44px), banners, and the tab panel (16px top, 20px sides).

Spacing runs on a 4px grid (`s1`-`s16`). Density is deliberately high: 36px table rows, 32px controls and table headers, 12px cell padding. The dense table keeps its citation-key column sticky on the left (260-320px) and its header sticky on top; it scrolls inside a hairline-bordered frame.

Below the spine, a collapsible **project rail** (264px, Sunk Paper, hairline right edge) runs down the left of every screen; its open/closed state is remembered per browser. The start screen is a single centred column, `min(760px, 100% - 32px)`, with 48px top padding: the question, two start modes as underlined tabs, and the form. The worked example (a 2:3 claim : source split) appears only to someone with no projects yet.

Below 960px everything collapses to one column: the Source pane moves under the work area with a top hairline (and is scrolled into view on tap), the spine drops the question, the run strip wraps, paper rows stack, and the example split stacks.

## Elevation & Depth

Ibid is flat. There are no shadows anywhere; depth is a paper metaphor, carried by hairline rules (`rule`, `rule-strong`), a slightly sunk paper tone for headers and wells (`paper-sunk`), and the single dark spine. Layering in the table is handled by sticky positioning and opaque paper fills, not elevation. The only `box-shadow` values in the build are not elevation: a 1px ink ring that thickens a focused input's border, and the inset underline of the selected tab.

### Named Rules
**The Flat Printout Rule.** Surfaces never lift. Separate with a hairline or a sunk tone; signal focus with ink; signal selection with Highlighter Blue.

## Shapes

Square-cornered and ruled. Every control, frame, banner and segmented group uses a 2px corner (`rounded.sharp`), just enough to soften pixels without reading as rounded. Highlight marks use a 1px corner and `box-decoration-break: clone` so a multi-line highlight looks like a pen stroke on each line. Borders are 1px; the only heavier lines are the 3px selected-tab underline and the 1px Graphite Ink top rule on the home example. Containers are drawn with rules, not filled boxes.

## Components

### Buttons
Plain, inked and square, like a stamp on paper.
- **Shape:** 2px corners, 1px Graphite Ink border, 32px tall, 12px side padding, 0.8125rem weight 700, optional 8px-gap leading icon.
- **Default:** Paper fill, Graphite Ink text; hover sinks to Sunk Paper (120ms, `cubic-bezier(0.16, 1, 0.3, 1)`).
- **Primary:** Graphite Ink fill, Paper text; hover to Pressed Graphite. One per view (start research, add column).
- **Large:** 40px tall, 20px padding, 0.875rem (home submit).
- **Quiet:** transparent border (cancel).
- **On spine:** transparent fill, Spine Text, Spine Secondary border; hover fills Spine Rule.
- **Disabled:** 45% opacity, not-allowed cursor.
- **Focus:** 2px Graphite Ink outline, 2px offset (Spine Text outline on the spine).
- **Text link:** weight 700, underlined with Strong Hairline at 3px offset; the underline darkens to ink on hover.
- **Icon button:** 20px square, Faint Graphite icon, hover to ink on a Hairline fill.

### Inputs / Fields
- **Style:** Paper fill, 1px Strong Hairline border, 2px corners, 32px tall, 12px padding; textareas pad 12px and resize vertically. Placeholders in Faint Graphite.
- **Focus:** border turns Graphite Ink with a 1px ink ring, so the field reads as re-drawn in pen. The home question form uses the same ring on `:focus-within` around the whole form.
- **Add-column well:** labels in Label style above inputs, inside a Sunk Paper well with a hairline border.

### Navigation
- **Spine:** sticky 52px bar (paper ruled in ink, or black in dark), 20px padding: rail toggle, wordmark, the question (bold, truncated) over mono meta (field, papers, cost), and the theme switch at right.
- **Theme switch:** a 3-stop slider (Sun · SunMoon for system · MoonStar), 30px stops in a 1px bordered track. The thumb slides 220ms ease-out and is ink in light, highlighter yellow in dark; the active icon tilts slightly. Arrow keys move it; the choice is remembered and applied before first paint.
- **Tabs:** 40px tall, weight 700, Faint Graphite text, mono counts; hover to ink; selected tab is ink with a 3px inset ink underline. The row sits on a hairline and scrolls horizontally on narrow screens.

### Segmented Control
- An ink-bordered group of 30px options split by 1px ink dividers; the pressed option inverts to Graphite Ink fill with Paper text. Used to filter the critic log.

### Dense Grid Table
The working surface.
- **Frame:** hairline border, 2px corners, scrolls in both axes.
- **Header:** sticky, Sunk Paper, Label style in Secondary Graphite, 32px tall, Strong Hairline underline; sortable headers underline when active.
- **Rows:** 36px minimum, 8px/12px padding, hairline between rows, hover to Hover Paper; selected row or cell tinted with Highlighter Blue mixed into paper.
- **Key column:** sticky left, citation key in mono, finding below, paper title (two lines, Secondary Graphite) beneath.
- **User columns:** Margin Column fill so they read as the user's annotations.
- **Numbers:** right-aligned mono.
- **Unverified value:** a 1px wavy Failure Red underline.
- **Pending:** a 10px Hairline skeleton bar that pulses.

### Source Pane and Highlight Marks (signature)
The printout itself.
- **Pane:** Paper, left hairline, 20px padding. Opens with a context line (selection label in ink, value in Secondary Graphite) above a hairline.
- **Document head:** mono citation key, title in Title style, authors · year · venue meta, source list and DOI / Free PDF links.
- **Verify row:** a Verified Green Ink tick plus a **Found verbatim** Highlighter Green mark, or a Failure Red count of quotes not found; a legend of the highlight kinds present.
- **Source text:** Source Serif 4, 1rem, 1.7, max 68ch, with supporting sentences marked in Highlighter Yellow and limiting ones in Highlighter Pink.
- **The highlighter sweep:** on each new selection, marks re-mount and sweep left to right by animating `background-size` from 0% to 100% over 280ms with `cubic-bezier(0.16, 1, 0.3, 1)`, staggered 60ms per mark; the first mark is scrolled into view. With reduced motion the highlight appears at full size with no sweep.
- **Empty:** a quiet document icon and one line telling the user to select a row, cell or claim.

### Banners
- **Failure:** Paper fill, 1px Failure Red border and text, weight 700, 2px corners, leading alert icon; `role="alert"`.
- **Warning:** Warning Ground fill, Warning Rule border, Waiting Amber Ink text.
- **Inline status / error:** the same icon-plus-text line without a frame, in Secondary Graphite or Failure Red.

### Project Rail
The binder's index. "New project" (default button, full width), a search field, then projects grouped Today / Previous 7 days / Older by last activity. Each item: title (13px, two lines max) over mono meta (papers · relative time, prefixed in Failure Red or Waiting Amber Ink when failed or running). Hover lifts the item to Paper; the open project is tinted Highlighter Blue into paper. A 20px icon button opens a small ink-bordered menu (Rename, Delete); rename edits in place, delete confirms in place. Below 960px the rail becomes a fixed drawer over a 35% ink scrim.

### Start Screen
Two underlined tabs choose how to start ("Start from a question" / "Start from my own paper"), styled like the workspace tabs. The review size is a three-option radio group of hairline boxes (label over papers · minutes), the selected one drawn in ink; arrow keys move between them. Eligibility criteria sit behind a disclosure. The own-paper path uses dashed hairline drop areas for the manuscript and PDFs.

### Manuscript Editor
The author's own text, so it is set in the UI sans at 1rem/1.75 within 76ch, never the serif. A sticky toolbar holds formatting icon buttons, Cite, Check paragraph, Check all, Polish, the one primary action (Draft with Ibid), the APA/IEEE segmented control and Export. Citations are inline mono labels in Secondary Graphite, rendered from the paper records. Checked sentences carry their state as an underline only: a 3px Highlighter Green stroke under verified sentences, a dotted Waiting Amber underline for partly supported, the system's wavy Failure Red underline for unsupported or missing a citation, and a dashed Strong Hairline underline for sentences edited since they were checked. Clicking a sentence shows its quotes highlighted in the Source pane.

### PRISMA Flow Figure
An exported figure, so it uses literal print colours (white, ink, light grey bands, pale blue phase bars) and Arial, not the app tokens or web fonts: it must look the same in Word or on a poster. Layout follows the PRISMA 2020 template for databases plus other methods; boxes are 1px ink, counts read "(n = 12)" and never break across lines.

### Print Poster (A2)
A scoped exception to the Highlighter Means Evidence rule, at the user's request for a colour-popping print: on the poster the four highlighter inks become full section fields (pink problem, green verification, blue agents, yellow PRISMA, ink for results), each tied to a footnote marker in the masthead sentence. The light wordmark sets the masthead at 170pt. Every size is in mm/pt, fonts are self-hosted, and nothing but the author's details drops below about 13pt.

### Run Status Strip
A single hairline-ruled line of step names (Faint Graphite pending, ink active, Verified Green done, Failure Red failed) joined by 16px Strong Hairline connectors, the current activity in Secondary Graphite, and a mono clock; it expands to a mono-timestamped activity log.

## Do's and Don'ts

### Do:
- **Do** put the citation key, in Atkinson Hyperlegible Mono, first wherever a paper is listed.
- **Do** make every claim, cell and row selectable, and answer the selection by highlighting the exact supporting sentence in the Source pane.
- **Do** use the highlighter inks only for their evidence states: yellow supports, pink limits or contradicts, green verified verbatim, blue current selection.
- **Do** set anything quoted from or summarising a paper in Source Serif 4; set all product UI in Atkinson Hyperlegible.
- **Do** separate with 1px hairlines and Sunk Paper, keep corners at 2px, and keep surfaces flat.
- **Do** show failure plainly with Failure Red Ink: unverified values get the wavy underline, unfound quotes are counted, failed stages say so.
- **Do** honour reduced motion: the highlight still appears, without the sweep.

### Don't:
- **Don't** use highlighter colours as decoration, category colours, chart series or button fills.
- **Don't** add shadows, glow or elevation; this is a flat printout.
- **Don't** use cards on tinted grounds, decorative gradients, or summary blobs with citation chips; the only gradient in the system is the highlighter stroke itself.
- **Don't** round corners beyond 2px.
- **Don't** use the serif for product chrome or user input, or the sans for quoted source text.
- **Don't** put coloured text on a highlighter background; highlighted text is always Graphite Ink.
