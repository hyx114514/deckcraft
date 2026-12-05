# req2deck-dsh

A DeepSeek Harness (Cordis) bundle that turns a requirement into an HTML preview
and a standards-compliant PPTX deck. It is a thin shell over the `req2deck`
Python CLI: it validates paths, spawns the CLI, and renders the JSON it prints.

| Tool | What it does |
| --- | --- |
| `deck_plan` | Requirement or markdown outline → spec JSON. |
| `deck_build` | Spec → `deck.html` + `deck.pptx` + gate report, in one pass. |
| `deck_qa` | Re-run the 19-check gate against artefacts already on disk. |
| `deck_icons` | Search 2,491 bundled Lucide icon names. |

## Install

The bundle is a shell over the Python pipeline, so install that first:

```bash
# the Python CLI and library, straight from the repository
pip install "git+https://github.com/hyx114514/req2deck.git"
```

Then install the bundle itself, from the plugin index or a checkout:

```bash
# from the repository
dsh plugin --profile web add "https://github.com/hyx114514/req2deck.git#path:dsh-plugin"

# or from a local checkout
dsh plugin --profile web add file:/absolute/path/to/req2deck/dsh-plugin
```

The bundle is registered on the global tool layer, so every agent sees the four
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
