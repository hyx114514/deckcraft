"""Turn Lucide's stroke SVG icons into resolution-independent polylines.

Lucide icons are pure strokes on a 24x24 grid, so they can be represented as
open polylines plus ellipse outlines. That single representation renders
faithfully in both back ends: inline `<polyline>` in the browser, and native
freeform shapes in PPTX. No rasterisation, no bundled font, no runtime deps.

Only the path grammar Lucide actually uses is implemented (M L H V C S Q T A Z
in both cases); anything else raises so a bad icon fails loudly at build time
rather than silently drawing nothing.
"""

import math
import os
import re

try:
    from . import geometry
except ImportError:                     # flat checkout, run from the package dir
    import geometry

_HERE = os.path.dirname(os.path.abspath(__file__))
ICON_DIR = os.path.join(_HERE, "assets", "icons")

VIEWBOX = 24.0
_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")

_ATTR = re.compile(r'(?:(\w[\w-]*)\s*=\s*"([^"]*)")')
_ELEMENT = re.compile(r"<(path|circle|rect|line|ellipse|polyline|polygon)\b([^>]*)>")

# Icon names are a public part of the spec format, so a rename upstream must not
# silently break existing decks. Each legacy name maps to its current one.
ALIASES = {
    "target-arrow": "target",
    "arrow-trend-up": "trending-up",
    "arrow-trend-down": "trending-down",
    "arrows-left-right": "arrow-left-right",
    "gauge-high": "gauge",
    "sitemap": "network",
    "cube": "box",
    "service-bell": "bell",
    "chart-simple": "chart-column",
    "presentation-chart": "presentation",
    "building-office": "building",
    "cloud-arrow-up": "cloud-upload",
    "exclamation-triangle": "triangle-alert",
    "question-mark-circle": "circle-help",
}


class IconError(ValueError):
    pass


def available():
    """Sorted icon names that ship with the package."""
    try:
        return sorted(f[:-4] for f in os.listdir(ICON_DIR) if f.endswith(".svg"))
    except OSError:
        return []


def resolve(name):
    """Map a requested icon name to a file that exists, or raise."""
    name = str(name or "").strip()
    if not name:
        raise IconError("empty icon name")
    for candidate in (name, ALIASES.get(name)):
        if candidate and os.path.isfile(os.path.join(ICON_DIR, candidate + ".svg")):
            return candidate
    raise IconError("unknown icon %r (see `python -m req2deck icons` for the "
                    "full list of %d)" % (name, len(available())))


def exists(name):
    try:
        resolve(name)
        return True
    except IconError:
        return False


def _attrs(blob):
    return {k: v for k, v in _ATTR.findall(blob)}


def _floats(blob):
    return [float(v) for v in _ATTR.findall(blob) or []]


# ── path parsing ──────────────────────────────────────────────────────────
def _bezier(p0, pts):
    """Sample a cubic bezier chain into points (t in 8 steps is plenty at 24px)."""
    out = []
    p = p0
    i = 0
    while i + 2 < len(pts) + 1 and i + 3 <= len(pts):
        c1, c2, p3 = pts[i], pts[i + 1], pts[i + 2]
        for step in range(1, 9):
            t = step / 8.0
            mt = 1.0 - t
            x = (mt ** 3 * p[0] + 3 * mt * mt * t * c1[0]
                 + 3 * mt * t * t * c2[0] + t ** 3 * p3[0])
            y = (mt ** 3 * p[1] + 3 * mt * mt * t * c1[1]
                 + 3 * mt * t * t * c2[1] + t ** 3 * p3[1])
            out.append((x, y))
        p = p3
        i += 3
    return out


def _arc_to_points(p0, rx, ry, rot_deg, large_arc, sweep, p1, steps=12):
    """Endpoint-parameterised elliptical arc -> sampled points (SVG spec F.6)."""
    if p0 == p1:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return [p1]
    phi = math.radians(rot_deg)
    cosp, sinp = math.cos(phi), math.sin(phi)
    dx2, dy2 = (p0[0] - p1[0]) / 2.0, (p0[1] - p1[1]) / 2.0
    x1 = cosp * dx2 + sinp * dy2
    y1 = -sinp * dx2 + cosp * dy2
    lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
    if lam > 1:
        scale = math.sqrt(lam)
        rx, ry = rx * scale, ry * scale
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large_arc == sweep:
        coef = -coef
    cx1 = coef * rx * y1 / ry
    cy1 = -coef * ry * x1 / rx
    cx = cosp * cx1 - sinp * cy1 + (p0[0] + p1[0]) / 2.0
    cy = sinp * cx1 + cosp * cy1 + (p0[1] + p1[1]) / 2.0
    ux, uy = (x1 - cx1) / rx, (y1 - cy1) / ry
    vx, vy = (-x1 - cx1) / rx, (-y1 - cy1) / ry
    a0 = math.atan2(uy, ux)
    da = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    if not sweep and da > 0:
        da -= 2 * math.pi
    elif sweep and da < 0:
        da += 2 * math.pi
    out = []
    for i in range(1, steps + 1):
        t = a0 + da * i / steps
        x = cosp * rx * math.cos(t) - sinp * ry * math.sin(t) + cx
        y = sinp * rx * math.cos(t) + cosp * ry * math.sin(t) + cy
        out.append((x, y))
    return out


class _Scanner(object):
    """Cursor over an SVG path string.

    Numbers and arc flags need different readers (see _ARC note above), so the
    scanner exposes both instead of pre-tokenising.
    """

    _NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
    _WSC = frozenset(chr(c) for c in (32, 44, 9, 13, 10))

    def __init__(self, text):
        self.s = text or ""
        self.i = 0

    def _skip(self):
        while self.i < len(self.s) and self.s[self.i] in self._WSC:
            self.i += 1

    def eof(self):
        self._skip()
        return self.i >= len(self.s)

    def has_command(self):
        self._skip()
        return self.i < len(self.s) and self.s[self.i].isalpha()

    def command(self):
        self._skip()
        ch = self.s[self.i]
        self.i += 1
        if not ch.isalpha():
            raise IconError("expected a path command at %d, got %r"
                            % (self.i, ch))
        return ch

    def number(self):
        self._skip()
        m = self._NUM.match(self.s, self.i)
        if not m:
            raise IconError("expected a number at %d in %r"
                            % (self.i, self.s[:48]))
        self.i = m.end()
        return float(m.group(0))

    def flag(self):
        self._skip()
        ch = self.s[self.i:self.i + 1]
        if ch not in ("0", "1"):
            raise IconError("expected an arc flag (0/1) at %d, got %r"
                            % (self.i, ch))
        self.i += 1
        return int(ch)


def parse_path(d):
    """Return a list of subpaths; each subpath is (points, closed)."""
    sc = _Scanner(d)
    subs = []
    pts = []
    closed = False
    x = y = start_x = start_y = 0.0
    prev_ctrl = None
    prev_cmd = ""
    # Tracks whether the previous command was a moveto, so extra coordinate
    # pairs after M become implicit linetos (SVG spec 8.3.2).
    after_move = False

    def flush():
        nonlocal pts, closed
        if len(pts) >= 2:
            subs.append((list(pts), closed))
        pts = []
        closed = False

    while not sc.eof():
        if sc.has_command():
            cmd = sc.command()
            if cmd.upper() != "M":
                after_move = False
        else:
            if not prev_cmd:
                raise IconError("path starts with a number: %r" % (d,))
            cmd = ("l" if prev_cmd == "M" else "L") if after_move else prev_cmd
            after_move = False

        rel = cmd.islower()
        c = cmd.upper()

        if c == "M":
            nx, ny = sc.number(), sc.number()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            flush()
            start_x, start_y = x, y
            pts = [(x, y)]
            prev_ctrl = None
            after_move = True
        elif c == "L":
            nx, ny = sc.number(), sc.number()
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            pts.append((x, y))
            prev_ctrl = None
        elif c == "H":
            v = sc.number()
            x = x + v if rel else v
            pts.append((x, y))
            prev_ctrl = None
        elif c == "V":
            v = sc.number()
            y = y + v if rel else v
            pts.append((x, y))
            prev_ctrl = None
        elif c in ("C", "S"):
            if c == "C":
                p1x, p1y = sc.number(), sc.number()
                c1 = (x + p1x, y + p1y) if rel else (p1x, p1y)
            elif prev_cmd.upper() in ("C", "S") and prev_ctrl:
                c1 = (2 * x - prev_ctrl[0], 2 * y - prev_ctrl[1])
            else:
                c1 = (x, y)
            p2x, p2y = sc.number(), sc.number()
            ex, ey = sc.number(), sc.number()
            c2 = (x + p2x, y + p2y) if rel else (p2x, p2y)
            end = (x + ex, y + ey) if rel else (ex, ey)
            pts.extend(_bezier((x, y), [c1, c2, end]))
            prev_ctrl = c2
            x, y = end
        elif c in ("Q", "T"):
            if c == "Q":
                qx, qy = sc.number(), sc.number()
                q = (x + qx, y + qy) if rel else (qx, qy)
            elif prev_cmd.upper() in ("Q", "T") and prev_ctrl:
                q = (2 * x - prev_ctrl[0], 2 * y - prev_ctrl[1])
            else:
                q = (x, y)
            ex, ey = sc.number(), sc.number()
            end = (x + ex, y + ey) if rel else (ex, ey)
            c1 = (x + 2.0 / 3.0 * (q[0] - x), y + 2.0 / 3.0 * (q[1] - y))
            c2 = (end[0] + 2.0 / 3.0 * (q[0] - end[0]),
                  end[1] + 2.0 / 3.0 * (q[1] - end[1]))
            pts.extend(_bezier((x, y), [c1, c2, end]))
            prev_ctrl = q
            x, y = end
        elif c == "A":
            rx, ry, rot = sc.number(), sc.number(), sc.number()
            large, sweep = sc.flag(), sc.flag()
            ex, ey = sc.number(), sc.number()
            end = (x + ex, y + ey) if rel else (ex, ey)
            pts.extend(_arc_to_points((x, y), rx, ry, rot, large, sweep, end))
            x, y = end
            prev_ctrl = None
        elif c == "Z":
            if pts:
                x, y = start_x, start_y
                pts.append((x, y))
                closed = True
                flush()
            prev_ctrl = None
        else:
            raise IconError("unsupported path command %r in %r" % (cmd, d))

        prev_cmd = cmd

    flush()
    return subs


def _path_prims(d):
    out = []
    for points, closed in parse_path(d):
        if closed and len(points) >= 3:
            out.append(("polygon", points))
        elif len(points) >= 2:
            out.append(("polyline", points))
    return out


def _element_prims(tag, a):
    def f(key, default=0.0):
        try:
            return float(a.get(key, default))
        except (TypeError, ValueError):
            return default

    if tag == "path":
        return _path_prims(a.get("d", ""))
    if tag == "circle":
        cx, cy, r = f("cx"), f("cy"), f("r")
        return [("ellipse", (cx - r, cy - r, 2 * r, 2 * r))]
    if tag == "ellipse":
        cx, cy, rx, ry = f("cx"), f("cy"), f("rx"), f("ry")
        return [("ellipse", (cx - rx, cy - ry, 2 * rx, 2 * ry))]
    if tag == "rect":
        x, y, w, h = f("x"), f("y"), f("width"), f("height")
        r = f("rx", None) if a.get("rx") else f("ry")
        if r and r > 0:
            return [("roundrect", (x, y, w, h, r))]
        return [("rect", (x, y, w, h))]
    if tag == "line":
        return [("polyline", [(f("x1"), f("y1")), (f("x2"), f("y2"))])]
    if tag in ("polyline", "polygon"):
        nums = [float(v) for v in re.findall(r"-?\d*\.?\d+", a.get("points", ""))]
        pts = list(zip(nums[0::2], nums[1::2]))
        if len(pts) >= 2:
            return [(tag, pts)]
        return []
    return []


_CACHE = {}


def load(name):
    """Parsed icon geometry: list of (kind, payload) on the 24x24 grid."""
    if name in _CACHE:
        return _CACHE[name]
    path = os.path.join(ICON_DIR, "%s.svg" % name)
    with open(path, "r", encoding="utf-8") as fh:
        svg = fh.read()
    prims = []
    for m in _ELEMENT.finditer(svg):
        tag, blob = m.group(1), m.group(2)
        if tag == "svg":
            continue
        prims.extend(_element_prims(tag, _attrs(blob)))
    if not prims:
        raise IconError("icon %r produced no drawable geometry" % (name,))
    _CACHE[name] = prims
    return prims


def _rounded_rect_points(x, y, w, h, r, steps=4):
    r = min(r, w / 2.0, h / 2.0)
    pts = []
    corners = (
        (x + w - r, y + r, -math.pi / 2, 0.0),
        (x + w - r, y + h - r, 0.0, math.pi / 2),
        (x + r, y + h - r, math.pi / 2, math.pi),
        (x + r, y + r, math.pi, 1.5 * math.pi),
    )
    for cx, cy, a0, a1 in corners:
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append(pts[0])
    return pts


def to_prims(name, box, color, weight=None, opacity=1.0):
    """Scale an icon into `box`, emitting geometry primitives.

    `weight` is the stroke width in design units; icons are drawn with round
    caps and joins so they stay crisp at any size.
    """
    x, y, w, h = box
    name = resolve(name)
    sx = w / VIEWBOX
    sy = h / VIEWBOX
    stroke = weight if weight is not None else max(1.0, 2.0 * min(sx, sy))

    out = []
    for kind, payload in load(name):
        if kind == "polyline":
            pts = [(x + p[0] * sx, y + p[1] * sy) for p in payload]
            out.append(geometry.Polyline(pts, stroke=color, stroke_w=stroke,
                                         opacity=opacity, name=name))
        elif kind == "polygon":
            pts = [(x + p[0] * sx, y + p[1] * sy) for p in payload]
            out.append(geometry.Polygon(pts, fill=color, opacity=opacity,
                                        name=name))
        elif kind == "ellipse":
            ex, ey, ew, eh = payload
            out.append(geometry.Ellipse(
                (x + ex * sx, y + ey * sy, ew * sx, eh * sy),
                stroke=color, stroke_w=stroke, opacity=opacity, name=name))
        elif kind == "rect":
            ex, ey, ew, eh = payload
            out.append(geometry.Rect(
                (x + ex * sx, y + ey * sy, ew * sx, eh * sy),
                stroke=color, stroke_w=stroke, opacity=opacity, name=name))
        elif kind == "roundrect":
            ex, ey, ew, eh, er = payload
            pts = _rounded_rect_points(x + ex * sx, y + ey * sy,
                                       ew * sx, eh * sy, (er or 0) * sx)
            out.append(geometry.Polyline(pts, stroke=color, stroke_w=stroke,
                                         opacity=opacity, name=name))
        else:
            raise IconError("unhandled icon primitive %r" % (kind,))
    return out
