"""Shared chrome: margins, headings, footers and reusable small shapes.

Every layout draws inside the same grid, so a deck assembled from different
layouts still reads as one document. Builders pre-wrap their text with the
shared metrics, which means the HTML and PPTX backends break lines at exactly
the same character -- no reflow surprises at render time.
"""

import re

try:
    from . import geometry as g
    from . import icons
except ImportError:
    import geometry as g
    import icons

W, H = g.W, g.H
M = 80.0                      # page margin
CW = W - 2.0 * M              # 1120, the content column
BODY = 188.0                  # first usable row under the heading
BOTTOM = 640.0                # last usable row above the footer
FOOT = 668.0

# The canvas is 13.333in wide, so one design unit is 0.75pt. Every type size
# below is written in points and converted, because "24pt body" is a decision a
# designer can check while "32 design units" is not. A deck that reads well at
# 100% also reads well on a projector at this scale.
def pt(value):
    return float(value) / 0.75


T_KICKER = dict(size=pt(13.0), weight=600, spacing=pt(2.2), line_height=1.3)
T_TITLE = dict(size=pt(30.0), weight=700, line_height=1.18)
T_LEAD = dict(size=pt(17.0), weight=400, line_height=1.55)
T_BODY = dict(size=pt(15.0), weight=400, line_height=1.55)
T_CARD = dict(size=pt(16.0), weight=600, line_height=1.3)
T_SMALL = dict(size=pt(12.0), weight=400, line_height=1.45)
T_MICRO = dict(size=pt(9.5), weight=400, line_height=1.35)
T_STAT = dict(size=pt(42.0), weight=700, line_height=1.05)

# Minimum legible size for any rendered run, in design units (11pt).
MIN_TEXT = pt(11.0)


def wrap_text(value, size, width, max_lines=None, spacing=0.0):
    """Pre-wrap to the box width so both backends break identically.

    Returns (text, dropped) where dropped counts lines that did not fit; the
    caller must report them instead of letting the text vanish.
    """
    lines, dropped = g.wrap(value, size, width, spacing, max_lines)
    return "\n".join(lines), dropped


def text(s, box, value, color, size=14.5, weight=400, align="left",
         valign="top", line_height=1.6, spacing=0.0, italic=False,
         max_lines=None, wrap=True, opacity=1.0, name=None):
    """Add a text frame, pre-wrapped to its own width unless told otherwise."""
    if wrap:
        body, dropped = wrap_text(value, size, box[2], max_lines, spacing)
    else:
        body, dropped = value, 0
    prim = s.add(g.Text(box, body, size=size, weight=weight, color=color,
                        align=align, valign=valign, line_height=line_height,
                        spacing=spacing, italic=italic, max_lines=max_lines,
                        opacity=opacity, name=name))
    if dropped:
        s.truncations.append({
            "field": name or (str(value)[:40] or "text"),
            "dropped": dropped,
            "text": str(value),
        })
    return prim


def header(s, pal, title, kicker=None, lead=None, dark=False, lead_w=880.0,
           size=34.0):
    """Heading block. Returns the y where body content may start."""
    ink = pal["on_dominant"] if dark else pal["ink"]
    muted = pal["on_dominant"] if dark else pal["muted"]
    accent = pal["accent_soft"] if dark else pal["accent"]
    y = 78.0
    if kicker:
        text(s, (M, y, CW, 20), str(kicker).upper(), accent,
             size=13.0, weight=600, spacing=2.2, wrap=False)
        y += 26.0
    line_h = size * 1.2
    text(s, (M, y, CW, line_h + 4.0), title, ink, size=size, weight=700,
         line_height=1.2, max_lines=2)
    y += line_h + 14.0
    s.add(g.Rect((M, y, 56.0, 4.0), fill=accent))
    y += 4.0
    if lead:
        lead_size = T_LEAD["size"]
        lines, _ = g.wrap(lead, lead_size, lead_w)
        h = max(1, len(lines)) * lead_size * T_LEAD["line_height"]
        text(s, (M, y + 20.0, lead_w, h), lead, muted, size=lead_size,
             line_height=T_LEAD["line_height"])
        return y + 20.0 + h + 26.0
    return max(BODY, y + 38.0)


def footer(s, pal, ctx, dark=False, note=None):
    muted = pal["on_dominant"] if dark else pal["muted"]
    line = pal["on_dominant"] if dark else pal["line"]
    y = FOOT - 18.0
    s.add(g.Polyline([(M, y), (W - M, y)], stroke=line, stroke_w=1.0,
                     opacity=0.45 if not dark else 0.28))
    left = note if note is not None else (ctx.get("title") or "")
    if left:
        text(s, (M, y + 8.0, 640.0, 20.0), left, muted, size=pt(10.0),
             wrap=False, name="footer-title")
    num = "%02d / %02d" % (ctx.get("index", 1), ctx.get("total", 1))
    text(s, (W - M - 160.0, y + 8.0, 160.0, 20.0), num, muted, size=pt(10.0),
         align="right", wrap=False, name="footer-page")


def icon(s, name, box, color, weight=None, opacity=1.0):
    """Draw a Lucide icon as native vector geometry. Unknown names raise."""
    for prim in icons.to_prims(name, box, color, weight=weight, opacity=opacity):
        s.add(prim)


def icon_badge(s, name, box, pal, fill=None, ink=None, radius=None):
    """Icon inside a tinted rounded square -- the standard card affordance."""
    x, y, w, h = box
    sq = min(w, h)
    s.add(g.Rect((x, y, sq, sq), fill=fill or pal["accent_soft"],
                 radius=radius if radius is not None else sq * 0.26))
    pad = sq * 0.26
    icon(s, name, (x + pad, y + pad, sq - 2 * pad, sq - 2 * pad),
         ink or pal["accent"], weight=max(1.4, sq * 0.055))
    return sq


def rule(s, x, y, w, color, h=3.0, opacity=1.0):
    s.add(g.Rect((x, y, w, h), fill=color, opacity=opacity, radius=h / 2.0))


def pill(s, x, y, label, pal, fill=None, ink=None, size=None, pad_x=14.0):
    """Small rounded tag. Width follows the measured label, not a guess."""
    size = size or pt(11.0)
    w = g.text_width(label, size) + pad_x * 2.0
    h = size * 1.9
    s.add(g.Rect((x, y, w, h), fill=fill or pal["accent_soft"], radius=h / 2.0))
    s.add(g.Text((x, y, w, h), label, size=size, weight=600,
                 color=ink or pal["accent"], align="center", valign="middle",
                 line_height=1.0))
    return w


def chevron(x, y, w, h, fill, notch=None):
    """Right-pointing arrow block, used by the process and funnel layouts."""
    n = w * 0.26 if notch is None else notch
    pts = [(x, y), (x + w - n, y), (x + w, y + h / 2.0),
           (x + w - n, y + h), (x, y + h), (x + n, y + h / 2.0)]
    return g.Polygon(pts, fill=fill)


def takeaway_height():
    """Space the one-line conclusion band occupies, for layouts that reserve it."""
    return 46.0


_KPI = re.compile(r"[+-]?\d+(?:\.\d+)?\s*(?:%|亿|万|倍|pt|个百分点|分钟|天|家|元)")


def kpis(items, limit=3):
    """Pull the numbers a page already states, for a footer ticker."""
    seen = []
    for item in items:
        if not isinstance(item, dict):
            continue
        text = "%s %s" % (item.get("title") or "", item.get("text") or "")
        for match in _KPI.finditer(text):
            value = match.group(0).strip()
            if value not in seen:
                seen.append(value)
            if len(seen) >= limit:
                return seen
    return seen


def kpi_strip(s, pal, values):
    """Slim ticker of the page's own figures, above the footer."""
    if len(values) < 2:
        return
    y = BOTTOM - 30.0
    s.add(g.Rect((M, y, CW, 28.0), fill=pal["surface_alt"], radius=8.0))
    text(s, (M + 14.0, y + 6.0, 90.0, 16.0), "关键数字", pal["muted"],
         size=pt(10.0), weight=600, wrap=False)
    x = M + 108.0
    for index, value in enumerate(values):
        if index:
            s.add(g.Rect((x - 12.0, y + 8.0, 1.0, 12.0), fill=pal["line"],
                         opacity=0.7))
        text(s, (x, y + 5.0, 120.0, 18.0), value, pal["accent"],
             size=pt(11.0), weight=700, wrap=False)
        x += g.text_width(value, pt(11.0)) + 24.0


def takeaway(s, pal, value):
    """Bottom conclusion band, drawn from an explicit 结论/→ line in the outline."""
    if not value:
        return 0
    y = BOTTOM - takeaway_height()
    s.add(g.Rect((M, y, CW, 40.0), fill=pal["accent_soft"], radius=10.0))
    s.add(g.Rect((M + 16.0, y + 12.0, 3.0, 16.0), fill=pal["accent"], radius=1.5))
    lines, dropped = g.wrap(value, pt(11.5), CW - 70.0, 0.0, 2)
    text(s, (M + 32.0, y + 9.0, CW - 56.0, 26.0), "\n".join(lines),
         pal["ink"], size=pt(11.5), weight=600, line_height=1.35, wrap=False)
    return dropped


def band(s, pal, box, fill, radius=16.0, stroke=None, opacity=1.0):
    x, y, w, h = box
    s.add(g.Rect(box, fill=fill, radius=radius,
                 stroke=stroke, stroke_w=1.0 if stroke else 1.0,
                 opacity=opacity))
    return (x, y, w, h)


def columns(n, gap=24.0, left=M, width=CW):
    """Even column boxes across the content area."""
    w = (width - gap * (n - 1)) / n
    return [(left + i * (w + gap), w) for i in range(n)]


def stack(n, gap, top, bottom, weights=None):
    """Vertical boxes of equal (or weighted) height between two edges."""
    usable = bottom - top - gap * (n - 1)
    weights = weights or [1.0] * n
    total = sum(weights)
    out = []
    y = top
    for wgt in weights:
        h = usable * wgt / total
        out.append((y, h))
        y += h + gap
    return out
