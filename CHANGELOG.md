# Changelog

## 1.8.0

- **`req2deck polish`: speaker notes, and takeaways when a model helps.** Notes
  are built from the page's own text (lead, items, table, chart, conclusion) and
  land in the PPTX notes pane; `--command "<llm>"` asks for a one-line takeaway
  and a short script per page. A `deck_polish` tool exposes the same step in
  DSH, with `useLlm` reading `plannerCommand`.
- **Numeric tables gain a chart page.** The first fully numeric column of a
  parsed table becomes a column chart with the table's first column as
  categories; a text-only table gains nothing, and 营收/增速 are never mixed on
  one axis.
- **A KPI strip** under a bullets page lists the figures the page already
  states (up to three), so dense numbers are not buried in prose.
- 101 Python tests, 25 plugin tests.

## 1.7.0

- **Markdown tables become table slides.** A `| a | b |` block with its `| --- |`
  rule is parsed into headers and rows; a table page used to be flattened into
  paragraphs.
- **`key: value` lines become a two-column table** instead of a single column of
  values, so parameter lists read as a table.
- **Statistics keep their note.** `- 4.2亿 全年营收，同比 +18%` puts the value,
  the label and `同比 +18%` on the tile instead of dropping the clause.
- **Long decks get a table of contents** built from their own section headings
  (five or more sections), inserted after the cover.
- 91 Python tests.

## 1.6.0

- **A plain outline now produces fuller pages.** A bullet whose two halves are
  joined by a comma or colon is split into a headline and a supporting line
  (`- 营收 4.2 亿，同比 +18%` → title + note), using only the user's words.
- **`###` sub-headings adopt the bullets beneath them.** A section with three
  sub-headings and three bullets becomes three cards whose body is the matching
  bullet, instead of the bullets disappearing.
- **A conclusion line becomes a band.** A line starting with `结论：`, `小结：`,
  `注：` or `→` renders as a bottom band on the page rather than being ignored.
- **Cards are measured, not stretched.** Copy of one or two lines centres a
  proportionate card instead of a half-empty full-height column, and the
  bullets layout gains a numbered marker.
- The section paragraph under a heading is used as the page lead, so a page
  reads as claim → evidence → conclusion.

## 1.5.0

- **A vector ornament pack, drawn per page from the page's subject.** Thirteen
  motifs (`rising-bars`, `circuit-nodes`, `globe-lines`, `timeline-dots`,
  `cluster-dots`, `fracture`, `orbit`, `grid`, `dot-matrix`, `wave-lines`,
  `concentric`, `arc-sweep`, `diagonal-bands`) are selected by keywords in the
  title and bullets, with a per-layout fallback, and drawn only from the same
  primitives both renderers already handle — no images, no network.
- **A topic rail on every page** in the right margin, rendered in the motif's
  language (bars, nodes, arcs, waves, fractures), so decoration survives pages
  whose content fills the canvas.
- **Placement respects content.** An occupancy probe finds a clean rectangle;
  ornaments are inserted above the page fill and behind all content, and the
  test suite asserts they never overlap a text frame.
- Controls: `--graphics auto|off`, `{"theme": {"graphics": "off"}}` per deck,
  `{"graphic": "wave-lines"}` or `"none"` per page; the plugin tools take a
  `graphics` boolean. The build report lists the motifs used.

## 1.4.0

- **Ten named styles, sixteen palettes.** `business`, `minimal`, `academic`,
  `tech`, `engineer`, `warm`, `nature`, `editorial`, `vivid`, `rose` each map to
  a curated palette; the eight original presets remain and are joined by
  `corporate-blue`, `mono-slate`, `warm-sand`, `rose-clay`, `ocean-teal`,
  `paper-ink`, `graphite-cyan` and `plum-neon`. Every palette is still checked
  for 4.5:1 body contrast when it is built, and the test suite asserts it.
- **Switch a deck's look without touching its content.** A spec may say
  `{"theme": {"style": "tech"}}`; `req2deck plan --style` records it and
  `req2deck build --style` overrides it for one build. An explicit
  `dominant`/`accent`/`mode` still wins, so brand colours are never lost.
- **New `req2deck styles` command** (`-j` for JSON, `-q` for ids) and a fifth
  plugin tool, **`deck_styles`**, which lists id, label, light/dark and intended
  use so an agent can answer "make it dark and technical" itself.
- `deck_plan` and `deck_build` take an optional `style`; the build reports the
  palette it resolved.

## 1.3.1

- **The package's `__init__.py` and `__main__.py` are in the repository at last.**
  `.gitignore` carried a `_*.py` scratch rule that also matched every dunder
  file, so the package had never been committed: a checkout (or a
  `pip install git+...`) produced a namespace package where
  `python -m req2deck` failed with "No module named req2deck.__main__" while the
  working tree and the PyPI wheel were fine. The rule now excludes
  `__init__.py`/`__main__.py`, and the wheel test in CI covers the module entry.

## 1.3.0

Everything here comes from the review that tried to break the pipeline. Each
bullet names the behaviour that was wrong, not the refactor that fixed it.

### Silent data loss

- **Truncated text is now a gate failure.** `frame.wrap_text()` used to drop the
  line count that `geometry.wrap()` returns, so a 230-character bullet was cut
  to ~50 characters and the report still said `text overflow = 0`. Every
  truncated frame now records its page, field and snippet; the gate fails, and
  `--strict` refuses the build instead of shipping the shortened deck.
- **Repair is reported and reproducible.** When a spec needs fixing (too many
  items, duplicated once-per-deck layout), the build records each change, adds
  it to the report, and writes the spec that was actually rendered to
  `<out>/<stem>.spec.json` so the result can be re-checked with `qa`.

### Verification that could not fail

- **`qa` now compares the artefacts to the spec.** Slide and page counts must
  match, and per-page titles must appear in the same order in the PPTX and the
  HTML. Passing an 8-page spec with 3-page artefacts used to return 19 passing
  checks and exit 0; it now reports four failures naming both counts.
- **`qa` refuses to certify a spec alone.** With neither `--pptx` nor `--html`
  it exits 2 with a message instead of reporting `passed: true` after the
  spec-only subset; a single artefact is reported as "checks: pptx only".
- **HTML verification is real.** It was "starts with `<!DOCTYPE`"; it now
  requires a closing `</html>`, at least one page element, the page count, the
  title order, and the AIGC label on the last page.

### Preview and deck disagreeing

- **Line charts stay line charts in HTML.** `line`/`line_plain` render as SVG
  polylines with point markers instead of bars.
- **Negative values are plotted.** The y-scale includes zero, so negative bars
  and points extend below the baseline instead of becoming 0.4 %-height stubs.
- **`fit: "contain"` is honoured in PPTX.** The picture keeps its aspect ratio
  inside the box (1780×1000 stays 1.78:1 instead of being stretched to 1.07:1);
  `cover` still crops to fill.

### Plugin behaviour

- **A failing gate is a result, not an exception.** `deck_build` used to throw
  on exit code 1 before parsing the JSON the CLI had already printed. It now
  returns `passed: false` with the report.
- **A failing deck is not published.** Builds stage into `.pending-*` and move
  the artefacts to the requested directory only after the gate passes.
- **Missing entry point is diagnosed separately.** `No module named
  req2deck.__main__` now says "upgrade with `pip install -U req2deck`" instead of
  claiming the package is not installed.
- **`deck_qa` cannot be called without artefacts**, matching the CLI.

### Input validation

- Table rows must be lists of cells whose width matches the headers; `rows:
  [1, 2]` is a page-tagged spec problem instead of a `TypeError` inside the
  renderer.
- Image paths must exist and be readable before anything is rendered.
- Chart series must be `[name, values]` with numeric values.

### Generated metadata

- **AIGC `ProduceID`/`PropagateID` are unique per render** (`req2deck_<uuid4>`),
  so two decks can be told apart. Producer, propagator, reserved codes and the
  label stay stable.

### Planner

- A configured planner command string is split with `shlex` and run as an argv
  list, so `my-llm --model small` works on Linux and macOS and not only on
  Windows. A list is accepted as-is.

### Packaging and CI

- The plugin job builds a wheel, installs it into a clean environment, and runs
  `python -m req2deck icons` to prove the `__main__` entry ships; the plugin
  suite covers the default (empty `pythonDir`) path too.
