# req2deck-dsh

A DeepSeek Harness (Cordis) bundle that turns a requirement into an HTML preview
and a standards-compliant PPTX deck. It is a thin shell over the `req2deck`
Python CLI: it validates paths, spawns the CLI, and renders the JSON it prints.

| Tool | What it does |
| --- | --- |
| `deck_plan` | Requirement or markdown outline → spec JSON. Takes a `style`. |
| `deck_build` | Spec → `deck.html` + `deck.pptx` + gate report. Takes a `style` override. |
| `deck_qa` | Re-run the gate against artefacts already on disk and compare them to the spec. |
| `deck_polish` | Speaker notes on every page, plus takeaways via the planner command. |
| `deck_icons` | Search 2,491 bundled Lucide icon names. |
| `deck_styles` | List the 10 visual styles (palette, light/dark, what each suits). |

## Styles

Ten named styles cover the briefs that keep coming up: `business`, `minimal`,
`academic`, `tech`, `engineer`, `warm`, `nature`, `editorial`, `vivid`, `rose`.
Each maps to one of 16 palettes, and every palette is contrast-checked at build
time. Pass `style` to `deck_plan` (and optionally to `deck_build` to override
what the spec already has), or set it by hand:

```json
{ "theme": { "style": "tech" }, "slides": [ ... ] }
```

An explicit palette still wins when a deck needs exact brand colours:

```json
{ "theme": { "dominant": "#17365D", "accent": "#2E86AB", "mode": "light" } }
```

## Graphics

Every page also gets a vector ornament chosen from the page's subject — a
margin rail in the motif's language, plus a larger motif where the layout
leaves whitespace. Pass `graphics: false` to `deck_plan` or `deck_build` for a
bare deck; `{"theme": {"graphics": "off"}}` does the same in a spec, and a
single page can opt out with `{"graphic": "none"}`.

## Install

The bundle is a shell over the Python pipeline, so install that first:

```bash
pip install req2deck
```

Then install the bundle itself, from npm, the plugin index, or a checkout:

```bash
# from npm
dsh plugin --profile web add req2deck-dsh

# from the repository
dsh plugin --profile web add "https://github.com/hyx114514/req2deck.git#path:dsh-plugin"

# or from a local checkout
dsh plugin --profile web add file:/absolute/path/to/req2deck/dsh-plugin
```

The bundle is registered on the global tool layer, so every agent sees the five
tools and no agent-preset edit is required.

## Configure

The plugin needs to find the Python side. With the `pip install` above, the
default `python -m req2deck` already works. To use a checkout instead, edit
`~/.dsh/profiles/web/cordis.patch.yml`:

```yaml
- id: req2deck
  config:
    pythonDir: /absolute/path/to/req2deck   # a checkout holding run.py
    # python: python3
    # workspace: /path/to/decks
    # plannerCommand: your-llm-cli
```

A patch replaces the row's whole `config`, so restate any other key you set.

| Key | Default | Meaning |
| --- | --- | --- |
| `pythonDir` | `''` | Checkout holding `run.py`. Empty → `python -m req2deck`. |
| `python` | `''` | Interpreter. Empty → `REQ2DECK_PYTHON` → `python`. |
| `workspace` | `''` | Base for relative tool paths. Empty → session cwd. |
| `plannerCommand` | `''` | Shell command printing deck JSON on stdout. Only for `useLlm`. |

Verify the layer landed:

```bash
dsh --profile web --dump-config | tail -20
```

## Test

```bash
node test.mjs
```

The suite covers the module contract, schemastery validation, tool registration,
output renderers, and path-rejection messages. The live pipeline block is skipped
when no `python` is on PATH.

## Licence

MIT. Bundled Lucide icons are ISC; the Feather-derived subset is MIT.
