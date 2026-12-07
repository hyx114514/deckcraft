"""Spec model: load, normalise and validate a deck description.

A deck is JSON. Every slide carries a `layout` naming one entry in
layouts.CATALOG. This module's job is to turn possibly-sloppy input into a
well-formed spec, and to report -- with a page number -- everything that will
not fit. It never renders.
"""

import json
import os

try:
    from . import layouts
    from . import theme
except ImportError:
    import layouts
    import theme


class SpecError(ValueError):
    """Raised when a deck cannot be interpreted at all."""


_ALIASES = {
    "type": "layout",
    "layout_type": "layout",
    "kind": "layout",
    "heading": "title",
    "headline": "title",
    "subtitle": "lead",
    "subhead": "lead",
    "description": "lead",
    "desc": "lead",
    "body": "text",
    "content": "text",
    "points": "items",
    "bullets": "items",
    "list": "items",
    "steps": "items",
    "sections": "items",
    "headings": "headers",
    "data": "rows",
    "values": "series",
}

# Old deck names -> catalog layouts. Keeps existing specs loadable.
_LAYOUT_ALIASES = {
    "title": "cover", "title_slide": "cover", "hero": "cover",
    "section_divider": "section", "divider": "section", "chapter": "section",
    "toc": "agenda", "contents": "agenda", "chapter_list": "agenda",
    "content": "bullets", "point_list": "bullets", "key_points": "bullets",
    "three_columns": "columns", "four_columns": "columns",
    "col": "columns", "card_grid": "cards", "grid": "cards",
    "stat_callout": "stats", "kpi": "stats", "metrics": "stats",
    "big_number": "stats", "quote_block": "quote", "testimonial": "quote",
    "chart_block": "chart", "data_chart": "chart", "graph": "chart",
    "table_block": "table", "data_table": "table",
    "two_column_compare": "comparison", "versus": "comparison",
    "compare": "comparison", "timeline_axis": "timeline",
    "timeline_arrows": "timeline", "milestones": "timeline",
    "roadmap": "timeline", "process_flow": "process", "flow": "process",
    "steps": "process", "pipeline": "process", "conversion": "funnel",
    "funnel_chart": "funnel", "hierarchy": "pyramid", "layers": "pyramid",
    "pyramid_chart": "pyramid", "quadrant": "matrix", "two_by_two": "matrix",
    "swot": "matrix", "image_text": "image_split", "split": "image_split",
    "end": "closing", "thank_you": "closing", "outro": "closing",
}

_ITEM_ALIASES = {
    "heading": "title", "label": "title", "name": "title", "kicker": "title",
    "detail": "text", "description": "text", "desc": "text", "body": "text",
    "content": "text", "summary": "text", "note": "text",
    "date": "kicker", "when": "kicker", "time": "kicker", "step": "kicker",
    "num": "value", "number": "value", "amount": "value", "metric": "value",
    "children": "points", "sub": "points", "bullets": "points",
}


def _norm_item(item):
    if isinstance(item, str):
        return {"title": item}
    if not isinstance(item, dict):
        return {"title": str(item)}
    # Aliases fill gaps, they never overwrite. A timeline item legitimately
    # carries both `kicker` ("立项") and `title` ("第1季度"), and collapsing
    # `kicker` into `title` would erase the event name.
    out = dict(item)
    for key, value in item.items():
        mapped = _ITEM_ALIASES.get(key, key)
        if mapped != key:
            out.setdefault(mapped, value)
    if "points" in out and isinstance(out["points"], list):
        out["points"] = [_norm_item(p) for p in out["points"]]
    return out


def _norm_slide(raw, index):
    if not isinstance(raw, dict):
        raise SpecError("slide %d is not an object" % (index + 1))
    out = {}
    for key, value in raw.items():
        out[_ALIASES.get(key, key)] = value

    layout = str(out.get("layout") or "").strip().lower().replace("-", "_")
    layout = _LAYOUT_ALIASES.get(layout, layout)
    if not layout:
        layout = _infer_layout(out)
    if not layouts.supports(layout):
        raise SpecError("slide %d: unknown layout %r" % (index + 1, layout))
    out["layout"] = layout

    for key in ("items", "meta", "takeaways", "points"):
        if isinstance(out.get(key), list):
            if key == "meta":
                out[key] = [str(m) for m in out[key]]
            else:
                out[key] = [_norm_item(i) for i in out[key]]

    if "series" in out:
        out["series"] = _norm_series(out["series"])
    if isinstance(out.get("categories"), list):
        out["categories"] = [str(c) for c in out["categories"]]

    return out


# Chart series accept three shapes, because all three are things a person or
# an LLM naturally writes: a mapping, a list of [name, values] pairs, and a
# list of {name, values} objects. Rendering only ever sees the pair form.
_SERIES_NAME_KEYS = ("name", "label", "title", "series", "key")
_SERIES_VALUE_KEYS = ("values", "data", "value", "points", "numbers")


def _norm_series_values(raw):
    """Coerce one series' values to numbers; a scalar becomes a single point."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return [raw]
    if isinstance(raw, dict):
        raw = list(raw.values())
    if not isinstance(raw, list):
        return []
    out = []
    for value in raw:
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            out.append(value)
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        # Keep whole numbers whole so value labels read "42", not "42.0".
        out.append(int(number) if number.is_integer() else number)
    return out


def _norm_series(raw):
    if isinstance(raw, dict):
        return [[str(name), _norm_series_values(values)]
                for name, values in raw.items()]
    if not isinstance(raw, list):
        return []

    pairs = []
    for entry in raw:
        if isinstance(entry, dict):
            name = next((entry[k] for k in _SERIES_NAME_KEYS if k in entry), "")
            values = next((entry[k] for k in _SERIES_VALUE_KEYS if k in entry), [])
            pairs.append([str(name), _norm_series_values(values)])
        elif isinstance(entry, (list, tuple)) and len(entry) == 2:
            pairs.append([str(entry[0]), _norm_series_values(entry[1])])
        else:
            pairs.append(["", _norm_series_values(entry)])
    return pairs


def _infer_layout(slide):
    """Guess a layout from the keys present, so hand-written JSON still works."""
    keys = set(slide)
    if keys & {"series", "chart_type"}:
        return "chart"
    if keys & {"headers", "rows", "col_widths"}:
        return "table"
    items = slide.get("items") or []
    has_value = any(isinstance(i, dict) and i.get("value") for i in items)
    if has_value:
        return "stats"
    if slide.get("image"):
        return "image_split"
    if keys & {"quote", "author"}:
        return "quote"
    return "bullets"


def load(path):
    if not os.path.isfile(path):
        raise SpecError("no such deck file: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        try:
            raw = json.load(fh)
        except ValueError as exc:
            raise SpecError("%s is not valid JSON: %s" % (path, exc))
    return normalize(raw)


def normalize(raw):
    """Return {"meta": {...}, "theme": {...}, "slides": [...]}."""
    if isinstance(raw, list):
        raw = {"slides": raw}
    if not isinstance(raw, dict):
        raise SpecError("deck must be an object or a list of slides")

    slides = raw.get("slides") or raw.get("pages") or raw.get("deck") or []
    if not isinstance(slides, list) or not slides:
        raise SpecError("deck has no slides")
    slides = [_norm_slide(s, i) for i, s in enumerate(slides)]

    meta = raw.get("meta") or {}
    if not isinstance(meta, dict):
        meta = {}
    for key, value in raw.items():
        if key in ("slides", "pages", "deck", "meta", "theme"):
            continue
        meta.setdefault(key, value)
    title = meta.get("title") or slides[0].get("title") or "Untitled"
    meta["title"] = str(title)

    th = raw.get("theme") or {}
    if isinstance(th, str):
        th = {"preset": th}
    return {"meta": meta, "theme": th, "slides": slides}


def theme_of(doc):
    return theme.resolve(doc.get("theme") or {})


def _structure_problems(slide, page, base_dir):
    """Type and readability problems the count checks cannot catch.

    These are the mistakes that used to reach a renderer and surface as a raw
    TypeError or a blank patch in the deck, with no page number attached.
    """
    problems = []
    items = slide.get("items")
    if items is not None:
        if not isinstance(items, list):
            problems.append("page %d: items must be a list, got %s"
                            % (page, type(items).__name__))
        else:
            for j, item in enumerate(items):
                if not isinstance(item, (dict, str)):
                    problems.append("page %d: items[%d] must be an object or a string, got %s"
                                    % (page, j, type(item).__name__))

    headers = slide.get("headers")
    rows = slide.get("rows")
    if rows is not None:
        if not isinstance(rows, list):
            problems.append("page %d: rows must be a list of rows, got %s"
                            % (page, type(rows).__name__))
        else:
            width = len(headers) if isinstance(headers, list) else None
            for j, row in enumerate(rows):
                if isinstance(row, (str, bytes)):
                    problems.append("page %d: rows[%d] is a string; each row must be a list of cells"
                                    % (page, j))
                    continue
                if not isinstance(row, (list, tuple)):
                    problems.append("page %d: rows[%d] must be a list of cells, got %s"
                                    % (page, j, type(row).__name__))
                    continue
                if width is not None and len(row) != width:
                    problems.append("page %d: rows[%d] has %d cell(s), headers has %d"
                                    % (page, j, len(row), width))

    if slide.get("layout") == "chart" or "series" in slide:
        series = slide.get("series")
        if not isinstance(series, list) or not series:
            problems.append("page %d: chart needs a non-empty series list" % page)
        else:
            for j, entry in enumerate(series):
                if not (isinstance(entry, (list, tuple)) and len(entry) == 2):
                    problems.append("page %d: series[%d] must be [name, values]"
                                    % (page, j))
                    continue
                values = entry[1]
                if not isinstance(values, (list, tuple)):
                    problems.append("page %d: series[%d] values must be a list"
                                    % (page, j))
                    continue
                for k, value in enumerate(values):
                    if not isinstance(value, (int, float)) or isinstance(value, bool):
                        problems.append("page %d: series[%d] value %d is not a number"
                                        % (page, j, k))

    image = slide.get("image")
    if image:
        if not isinstance(image, str):
            problems.append("page %d: image must be a path string" % page)
        else:
            path = image if os.path.isabs(image) else os.path.join(base_dir, image)
            if not os.path.isfile(path):
                problems.append("page %d: image not readable: %s" % (page, image))

    graphic = slide.get("graphic")
    if graphic is not None:
        try:
            from . import motifs as motif_mod
        except ImportError:
            import motifs as motif_mod
        name = str(graphic).strip().lower()
        if name not in ("none", "auto") and name not in motif_mod.CATALOG:
            problems.append("page %d: unknown graphic %r (available: %s)"
                            % (page, graphic, ", ".join(sorted(motif_mod.CATALOG))))
    return problems


def validate(doc, base_dir=None):
    """Return a list of human-readable problems, each tagged with a page."""
    problems = []
    base_dir = base_dir or os.getcwd()
    try:
        theme_of(doc)
    except KeyError as exc:
        problems.append("theme: %s" % (exc.args[0] if exc.args else exc))
    slides = doc["slides"]
    seen_singleton = {}
    for i, slide in enumerate(slides):
        page = i + 1
        layout = slide["layout"]
        if layout in layouts.SINGLETON:
            if layout in seen_singleton:
                problems.append(
                    "page %d: layout %r already used on page %d; it is once-per-deck"
                    % (page, layout, seen_singleton[layout]))
            else:
                seen_singleton[layout] = page
        for field, need in layouts.NEEDS.get(layout, {}).items():
            if need is True:
                if not slide.get(field):
                    problems.append("page %d: %s needs %r"
                                    % (page, layout, field))
            elif need is False:
                continue
            elif isinstance(need, tuple):
                lo, hi = need
                if field in ("categories", "headers"):
                    n = len(slide.get(field) or [])
                elif field == "rows":
                    n = len(slide.get(field) or [])
                elif field == "series":
                    n = 1 if slide.get(field) else 0
                else:
                    n = len(slide.get(field) or [])
                if not (lo <= n <= hi):
                    problems.append("page %d: %s wants %d-%d %s, got %d"
                                    % (page, layout, lo, hi, field, n))
        if not slide.get("title") and layout not in ("closing", "image_split"):
            problems.append("page %d: missing title" % page)
        problems.extend(_structure_problems(slide, page, base_dir))
    return problems


def dump(doc, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
    return path
