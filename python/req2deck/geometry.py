"""Resolution-independent display list shared by both renderers.

Every slide is described once, in a fixed 1280x720 design space (16:9), as a
flat list of primitives. The HTML renderer scales it into CSS, the PPTX
renderer scales it into inches. Because both walk the same list, the preview a
user approves is the deck they get -- there is no second layout engine to drift
out of sync.

Units are abstract "design units". W and H below define the canvas; callers
scale with `sx`/`sy` factors. All text sizes are in those same units.
"""

W = 1280.0
H = 720.0
ASPECT = W / H


class Prim(object):
    """Base element. `kind` lets renderers dispatch without isinstance chains."""

    __slots__ = ("kind", "box", "opacity", "name")

    def __init__(self, kind, box, opacity=1.0, name=None):
        self.kind = kind
        self.box = box              # (x, y, w, h) in design units
        self.opacity = opacity
        self.name = name

    def __repr__(self):
        return "<%s %s>" % (self.kind, self.box)


class Rect(Prim):
    __slots__ = ("fill", "stroke", "stroke_w", "radius", "dash")

    def __init__(self, box, fill=None, stroke=None, stroke_w=1.0, radius=0.0,
                 dash=None, opacity=1.0, name=None):
        Prim.__init__(self, "rect", box, opacity, name)
        self.fill = fill
        self.stroke = stroke
        self.stroke_w = stroke_w
        self.radius = radius
        self.dash = dash


class Ellipse(Prim):
    __slots__ = ("fill", "stroke", "stroke_w", "dash")

    def __init__(self, box, fill=None, stroke=None, stroke_w=1.0, dash=None,
                 opacity=1.0, name=None):
        Prim.__init__(self, "ellipse", box, opacity, name)
        self.fill = fill
        self.stroke = stroke
        self.stroke_w = stroke_w
        self.dash = dash


class Polygon(Prim):
    """Closed polygon given as absolute points; `box` is the tight bounds."""

    __slots__ = ("points", "fill", "stroke", "stroke_w")

    def __init__(self, points, fill=None, stroke=None, stroke_w=1.0,
                 opacity=1.0, name=None):
        box = _bounds(points)
        Prim.__init__(self, "polygon", box, opacity, name)
        self.points = points
        self.fill = fill
        self.stroke = stroke
        self.stroke_w = stroke_w


class Polyline(Prim):
    """Open polyline. Used for icon strokes and decorative rules."""

    __slots__ = ("points", "stroke", "stroke_w", "cap", "join")

    def __init__(self, points, stroke="#000000", stroke_w=2.0, cap="round",
                 join="round", opacity=1.0, name=None):
        box = _bounds(points)
        Prim.__init__(self, "polyline", box, opacity, name)
        self.points = points
        self.stroke = stroke
        self.stroke_w = stroke_w
        self.cap = cap
        self.join = join


class Text(Prim):
    """A text frame with uniform style. Rich runs are a list of (text, style).

    `runs` entries are dicts: {"text", "size", "weight", "color", "spacing"}.
    When `runs` is None, `text` + the frame-level style are used.
    """

    __slots__ = ("text", "runs", "size", "weight", "color", "align", "valign",
                 "line_height", "spacing", "italic", "max_lines", "tab_size")

    def __init__(self, box, text="", size=18.0, weight=400, color="#000000",
                 align="left", valign="top", line_height=1.35, spacing=0.0,
                 italic=False, max_lines=None, runs=None, opacity=1.0,
                 name=None):
        Prim.__init__(self, "text", box, opacity, name)
        self.text = text
        self.runs = runs
        self.size = size
        self.weight = weight
        self.color = color
        self.align = align
        self.valign = valign
        self.line_height = line_height
        self.spacing = spacing
        self.italic = italic
        self.max_lines = max_lines


class Image(Prim):
    __slots__ = ("path", "mode", "focus")

    def __init__(self, box, path, mode="cover", focus=(0.5, 0.5), opacity=1.0,
                 name=None):
        Prim.__init__(self, "image", box, opacity, name)
        self.path = path
        self.mode = mode
        self.focus = focus


class Chart(Prim):
    __slots__ = ("chart_type", "categories", "series", "colors", "axis_color",
                 "label_color", "grid_color", "legend", "value_format",
                 "font_size", "gap_width", "show_values")

    def __init__(self, box, chart_type, categories, series, colors,
                 axis_color="#000000", label_color="#000000",
                 grid_color="#DDDDDD", legend=False, font_size=12.0,
                 gap_width=60, show_values=False, opacity=1.0, name=None):
        Prim.__init__(self, "chart", box, opacity, name)
        self.chart_type = chart_type
        self.categories = list(categories)
        self.series = series
        self.colors = list(colors)
        self.axis_color = axis_color
        self.label_color = label_color
        self.grid_color = grid_color
        self.legend = legend
        self.font_size = font_size
        self.gap_width = gap_width
        self.show_values = show_values


class Table(Prim):
    __slots__ = ("headers", "rows", "col_widths",
                 "header_fill", "header_color", "row_fill", "alt_fill",
                 "border_color", "ink", "font_size", "header_size", "radius")

    def __init__(self, box, headers, rows, col_widths=None,
                 header_fill="#22303C", header_color="#FFFFFF",
                 row_fill="#FFFFFF", alt_fill="#F4F6F8",
                 border_color="#D8DEE4", ink="#22303C",
                 font_size=12.0, header_size=12.0, radius=6.0, opacity=1.0,
                 name=None):
        Prim.__init__(self, "table", box, opacity, name)
        self.headers = list(headers)
        self.rows = [list(r) for r in rows]
        self.col_widths = list(col_widths) if col_widths else None
        self.header_fill = header_fill
        self.header_color = header_color
        self.row_fill = row_fill
        self.alt_fill = alt_fill
        self.border_color = border_color
        self.ink = ink
        self.font_size = font_size
        self.header_size = header_size
        self.radius = radius


class Slide(object):
    """One page: a background fill plus an ordered primitive list."""

    __slots__ = ("background", "prims", "notes", "name", "truncations")

    def __init__(self, background="#FFFFFF", name=None):
        self.background = background
        self.prims = []
        self.notes = ""
        self.name = name
        # Every text frame that lost characters to its line budget records it
        # here, so the build can name the page and the field instead of
        # reporting a bare count.
        self.truncations = []

    def add(self, prim):
        self.prims.append(prim)
        return prim


def _bounds(points):
    if not points:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


# ── text measurement ──────────────────────────────────────────────────────
# Both renderers need to know whether text will overflow its frame *before*
# drawing, otherwise a long Chinese bullet silently spills off the canvas in
# PPTX (which has no reflow) while looking fine in the browser. A calibrated
# advance-width table keeps the estimate honest for CJK plus Latin.

_CJK_W = 1.0          # full-width characters occupy one em
_LATIN_W = 0.52       # average advance of a proportional Latin glyph in em
_NARROW = " .,:;'!i|()`[]{}iljfr"  # sub-average advance


def char_em(ch):
    """Advance width of one character, in em."""
    if ch == "\t":
        return 2.0
    if ord(ch) < 128:
        if ch in _NARROW:
            return 0.30
        if ch.isupper() or ch in "mwMW@%&":
            return 0.66
        return _LATIN_W
    # CJK, fullwidth punctuation, emoji: treat as one em box.
    return _CJK_W


def text_width(text, size, spacing=0.0):
    """Estimated rendered width of a single line, in design units."""
    total = 0.0
    for ch in str(text):
        total += char_em(ch) * size + spacing
    return total


def wrap(text, size, max_width, spacing=0.0, max_lines=None):
    """Greedy wrap that breaks between CJK characters and on Latin spaces.

    Returns (lines, overflow) where overflow counts lines that did not fit.
    Breaking CJK per character matches how PowerPoint actually lays it out.
    """
    text = str(text or "")
    if not text:
        return [], 0
    lines = []
    cur = ""
    cur_w = 0.0
    dropped = 0
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur, cur_w = "", 0.0
            continue
        w = char_em(ch) * size + spacing
        if cur_w + w > max_width and cur:
            # Prefer breaking at the last space for Latin runs.
            if ch.isascii() and ch not in " " and " " in cur:
                head, tail = cur.rsplit(" ", 1)
                if text_width(tail, size, spacing) < max_width * 0.5:
                    lines.append(head)
                    cur = tail + ch
                    cur_w = text_width(cur, size, spacing)
                    continue
            lines.append(cur)
            cur, cur_w = ch, w
        else:
            cur += ch
            cur_w += w
    if cur:
        lines.append(cur)
    if max_lines and len(lines) > max_lines:
        dropped = len(lines) - max_lines
        lines = lines[:max_lines]
        lines[-1] = _ellipsis(lines[-1], size, max_width, spacing)
    return lines, dropped


def _ellipsis(line, size, max_width, spacing):
    if not line:
        return line
    suffix = "…"
    out = line.rstrip()
    while out and text_width(out + suffix, size, spacing) > max_width:
        out = out[:-1]
    return (out + suffix) if out else suffix


def block_height(text, size, width, line_height=1.35, spacing=0.0):
    """Estimated height of wrapped text, in design units."""
    lines, _ = wrap(text, size, width, spacing)
    return max(1, len(lines)) * size * line_height
