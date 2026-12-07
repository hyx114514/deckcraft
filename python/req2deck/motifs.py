"""Vector ornaments: the graphic pack a deck draws from.

Every ornament is built from the same primitives the layouts use, so both
renderers already know how to draw it and nothing is downloaded at build time.
An ornament never carries meaning on its own: it echoes the page topic, sits in
whitespace the layout left free, and disappears when a page is too dense.

Selection is deterministic -- same spec, same ornaments -- so a rebuild of the
same deck does not shuffle its decoration.
"""

try:
    from . import geometry as g
except ImportError:
    import geometry as g

W, H = g.W, g.H

# How much of a candidate box may already be covered before it is "busy".
_FREE_RATIO = 0.18
_MIN_BOX = (180.0, 150.0)


def _pairs(box):
    x, y, w, h = box
    return x, y, w, h


def _rot(box):
    """Inset box for the right margin spine: never overlaps the content column."""
    return box


# ── ornaments ───────────────────────────────────────────────────────────────
# Each draw_* returns a list of prims inside `box`. They must not mutate `box`.

def _rising_bars(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    n = 4
    gap = w * 0.06
    bw = (w - gap * (n - 1)) / n
    heights = (0.38, 0.58, 0.78, 1.0)
    for i, ratio in enumerate(heights):
        bh = h * ratio
        out.append(g.Rect((x + i * (bw + gap), y + h - bh, bw, bh),
                          fill=pal["accent"], radius=bw * 0.15,
                          opacity=op * (0.35 + 0.2 * i)))
    out.append(g.Polyline([(x, y + h * 0.9), (x + w * 0.45, y + h * 0.62),
                           (x + w * 0.72, y + h * 0.7), (x + w, y + h * 0.34)],
                          stroke=pal["dominant"], stroke_w=2.4, opacity=op * 0.8))
    for px, py in ((x + w * 0.45, y + h * 0.62), (x + w * 0.72, y + h * 0.7)):
        out.append(g.Ellipse((px - 4.0, py - 4.0, 8.0, 8.0),
                             fill=pal["dominant"], opacity=op * 0.8))
    return out


def _circuit_nodes(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    m = 8.0
    pts = [(x + m, y + h * 0.2), (x + w * 0.35, y + h * 0.2),
           (x + w * 0.35, y + h * 0.55), (x + w * 0.72, y + h * 0.55),
           (x + w * 0.72, y + h * 0.85), (x + w - m, y + h * 0.85)]
    out.append(g.Polyline(pts, stroke=pal["line"], stroke_w=2.2, opacity=op))
    for i, (px, py) in enumerate(pts):
        fill = pal["accent"] if i in (1, 4) else pal["dominant"]
        out.append(g.Ellipse((px - 5.0, py - 5.0, 10.0, 10.0), fill=fill,
                             opacity=op * 0.95))
    out.append(g.Rect((x + w * 0.30, y + h * 0.10, w * 0.12, h * 0.06),
                      fill=pal["accent_soft"], opacity=op * 0.7))
    return out


def _globe_lines(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    d = min(w, h)
    box2 = (x + (w - d) / 2.0, y + (h - d) / 2.0, d, d)
    out.append(g.Ellipse(box2, stroke=pal["line"], stroke_w=2.0, opacity=op))
    cx, cy = box2[0] + d / 2.0, box2[1] + d / 2.0
    for ratio in (0.45, 0.75):
        out.append(g.Ellipse((cx - d * ratio / 2.0, box2[1], d * ratio, d),
                             stroke=pal["line"], stroke_w=1.4, opacity=op * 0.7))
    for ratio in (0.33, 0.66):
        yy = box2[1] + d * ratio
        span = d * (1.0 - abs(ratio - 0.5) * 1.6)
        out.append(g.Polyline([(cx - span / 2.0, yy), (cx + span / 2.0, yy)],
                              stroke=pal["line"], stroke_w=1.4, opacity=op * 0.7))
    out.append(g.Ellipse((cx - 6.0, cy - 6.0, 12.0, 12.0),
                         fill=pal["accent"], opacity=op))
    return out


def _cluster_dots(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    dots = ((0.5, 0.5, 1.0), (0.18, 0.32, 0.62), (0.82, 0.28, 0.55),
            (0.28, 0.78, 0.55), (0.74, 0.76, 0.62), (0.5, 0.16, 0.4))
    for cx, cy, scale in dots:
        r = 18.0 * scale
        out.append(g.Ellipse((x + w * cx - r, y + h * cy - r, r * 2, r * 2),
                             fill=pal["accent"] if cx == 0.5 else pal["dominant"],
                             opacity=op * (0.28 if cx == 0.5 else 0.16)))
    for cx, cy, _ in dots[1:]:
        out.append(g.Polyline([(x + w * 0.5, y + h * 0.5),
                               (x + w * cx, y + h * cy)],
                              stroke=pal["line"], stroke_w=1.2, opacity=op * 0.5))
    return out


def _timeline_dots(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    yy = y + h * 0.55
    out.append(g.Polyline([(x, yy), (x + w, yy)], stroke=pal["line"],
                          stroke_w=2.0, opacity=op * 0.8))
    for i, cx in enumerate((0.1, 0.38, 0.66, 0.92)):
        px = x + w * cx
        out.append(g.Ellipse((px - 7.0, yy - 7.0, 14.0, 14.0),
                             fill=pal["accent"] if i % 2 else pal["dominant"],
                             opacity=op))
        if i < 3:
            out.append(g.Rect((px - w * 0.06, yy - 26.0, w * 0.12, 6.0),
                              fill=pal["accent_soft"], radius=3.0,
                              opacity=op * 0.8))
    return out


def _fracture(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    out.append(g.Polyline([(x + w * 0.5, y), (x + w * 0.42, y + h * 0.32),
                           (x + w * 0.62, y + h * 0.5), (x + w * 0.46, y + h * 0.72),
                           (x + w * 0.58, y + h)],
                          stroke=pal["accent"], stroke_w=3.0, opacity=op))
    for ratio in (0.32, 0.5, 0.72):
        out.append(g.Polyline([(x + w * 0.5, y + h * ratio),
                               (x + w * (0.5 + 0.32 * ratio), y + h * (ratio - 0.12))],
                              stroke=pal["line"], stroke_w=1.5, opacity=op * 0.7))
    return out


def _orbit(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    d = min(w, h)
    bx, by = x + (w - d) / 2.0, y + (h - d) / 2.0
    out.append(g.Ellipse((bx + d * 0.28, by + d * 0.28, d * 0.44, d * 0.44),
                         fill=pal["accent"], opacity=op * 0.85))
    for ratio, tilt in ((0.98, 0.0), (0.74, 0.0)):
        out.append(g.Ellipse((bx + d * (1 - ratio) / 2.0, by + d * (1 - ratio) / 2.0,
                              d * ratio, d * ratio),
                             stroke=pal["line"], stroke_w=1.6, opacity=op * 0.75))
    out.append(g.Ellipse((bx + d * 0.9, by + d * 0.2, 12.0, 12.0),
                         fill=pal["dominant"], opacity=op))
    return out


def _grid(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    step = 26.0
    cols = max(2, int(w // step))
    rows = max(2, int(h // step))
    for i in range(1, cols):
        out.append(g.Polyline([(x + i * step, y), (x + i * step, y + h)],
                              stroke=pal["line"], stroke_w=1.0, opacity=op * 0.35))
    for j in range(1, rows):
        out.append(g.Polyline([(x, y + j * step), (x + w, y + j * step)],
                              stroke=pal["line"], stroke_w=1.0, opacity=op * 0.35))
    out.append(g.Rect((x, y + h - step * 2, step * 2, step * 2),
                      fill=pal["accent_soft"], opacity=op * 0.6))
    return out


def _diagonal_bands(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    bw = w * 0.22
    skew = w * 0.12
    for i, (start, ratio) in enumerate(((0.05, 0.5), (0.35, 0.32), (0.65, 0.18))):
        lx = x + w * start
        pts = [(lx, y), (lx + bw, y), (lx + bw + skew, y + h), (lx + skew, y + h)]
        out.append(g.Polygon(pts, fill=pal["accent"] if i == 0 else pal["dominant"],
                             opacity=op * ratio))
    return out


def _arc_sweep(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    cx, cy = x + w * 0.2, y + h
    radii = (min(h * 0.95, w * 0.78), min(h * 0.7, w * 0.58), min(h * 0.45, w * 0.38))
    for i, r in enumerate(radii):
        pts = []
        steps = 40
        for s in range(steps + 1):
            import math
            angle = math.pi * 0.5 * (s / float(steps))
            pts.append((cx + r * math.cos(angle), cy - r * math.sin(angle)))
        out.append(g.Polyline(pts, stroke=pal["accent"] if i == 1 else pal["line"],
                              stroke_w=2.4 if i == 1 else 1.4,
                              opacity=op * (0.9 if i == 1 else 0.6)))
    return out


def _concentric(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    d = min(w, h)
    bx, by = x + (w - d) / 2.0, y + (h - d) / 2.0
    for i, ratio in enumerate((1.0, 0.72, 0.46, 0.22)):
        size = d * ratio
        out.append(g.Ellipse((bx + (d - size) / 2.0, by + (d - size) / 2.0, size, size),
                             fill=None if ratio > 0.3 else pal["accent"],
                             stroke=pal["line"] if ratio > 0.3 else None,
                             stroke_w=1.5, opacity=op * (0.55 if ratio > 0.3 else 0.85)))
    return out


def _wave_lines(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    import math
    for row in range(3):
        pts = []
        base = y + h * (0.3 + row * 0.2)
        for i in range(41):
            t = i / 40.0
            pts.append((x + w * t, base + h * 0.05 * math.sin(t * math.pi * 2 + row)))
        out.append(g.Polyline(pts, stroke=pal["accent"] if row == 1 else pal["line"],
                              stroke_w=2.0 if row == 1 else 1.2,
                              opacity=op * (0.85 if row == 1 else 0.55)))
    return out


def _dot_matrix(box, pal, op):
    x, y, w, h = _pairs(box)
    out = []
    cols = max(3, int(w // 22))
    rows = max(3, int(h // 22))
    cx_step = w / cols
    cy_step = h / rows
    for i in range(cols):
        for j in range(rows):
            if (i + j) % 3 == 0:
                continue
            r = 2.4
            out.append(g.Ellipse((x + i * cx_step, y + j * cy_step, r * 2, r * 2),
                                 fill=pal["line"], opacity=op * 0.5))
    for i, j in ((0, 0), (1, 1), (2, 1)):
        out.append(g.Ellipse((x + i * cx_step, y + j * cy_step, 9, 9),
                             fill=pal["accent"], opacity=op * 0.8))
    return out


CATALOG = {
    "arc-sweep": _arc_sweep,
    "circuit-nodes": _circuit_nodes,
    "cluster-dots": _cluster_dots,
    "concentric": _concentric,
    "diagonal-bands": _diagonal_bands,
    "dot-matrix": _dot_matrix,
    "fracture": _fracture,
    "globe-lines": _globe_lines,
    "grid": _grid,
    "orbit": _orbit,
    "rising-bars": _rising_bars,
    "timeline-dots": _timeline_dots,
    "wave-lines": _wave_lines,
}

# Keyword rules, checked in order, on the page title plus its item text.
_RULES = [
    (("增长", "趋势", "营收", "业绩", "growth", "trend", "revenue", "指标"), "rising-bars"),
    (("技术", "架构", "系统", "工程", "接口", "api", "tech", "system", "code"), "circuit-nodes"),
    (("市场", "全球", "区域", "城市", "market", "global", "region"), "globe-lines"),
    (("团队", "组织", "人员", "客户", "用户", "team", "user", "people"), "cluster-dots"),
    (("阶段", "路线", "计划", "时间", "里程碑", "roadmap", "plan", "phase"), "timeline-dots"),
    (("风险", "问题", "挑战", "缺口", "risk", "issue", "gap", "challenge"), "fracture"),
    (("品牌", "设计", "创意", "体验", "brand", "design", "creative"), "orbit"),
    (("财务", "成本", "预算", "利润", "cost", "budget", "finance"), "grid"),
    (("方案", "路径", "策略", "选择", "strategy", "option", "choice"), "wave-lines"),
    (("数据", "分析", "模型", "实验", "data", "analytic", "model"), "dot-matrix"),
]

_LAYOUT_FALLBACK = {
    "cover": "diagonal-bands",
    "section": "concentric",
    "closing": "arc-sweep",
    "quote": "concentric",
    "agenda": "timeline-dots",
    "chart": "rising-bars",
    "table": "grid",
    "stats": "dot-matrix",
    "timeline": "timeline-dots",
    "process": "wave-lines",
    "comparison": "fracture",
}


def _slide_text(slide):
    parts = [str(slide.get("title") or ""), str(slide.get("lead") or "")]
    for item in slide.get("items") or []:
        if isinstance(item, dict):
            parts.append(str(item.get("title") or ""))
            parts.append(str(item.get("text") or ""))
    for key in ("headers", "categories"):
        parts.extend(str(v) for v in (slide.get(key) or []))
    return " ".join(parts).lower()


def pick(slide, layout=None):
    """Choose an ornament for one page, honouring an explicit `graphic`."""
    explicit = str(slide.get("graphic") or "").strip().lower()
    if explicit:
        return None if explicit in ("none", "off") else (
            explicit if explicit in CATALOG else _LAYOUT_FALLBACK.get(layout, "dot-matrix"))
    text = _slide_text(slide)
    for words, name in _RULES:
        if any(word in text for word in words):
            return name
    return _LAYOUT_FALLBACK.get(layout, "dot-matrix")


def draw(page, name, box, pal, opacity=0.55):
    """Return prims for one ornament, or an empty list for an unknown name."""
    fn = CATALOG.get(name)
    if fn is None:
        return []
    try:
        prims = fn(box, pal, opacity)
    except Exception:
        return []
    for prim in prims:
        prim.name = "graphic:" + name
    return prims


# ── placement ───────────────────────────────────────────────────────────────

def _covered(page, box, pad=10.0):
    """Fraction of `box` covered by existing prims, sampled on a coarse grid."""
    x, y, w, h = box
    step = 16.0
    cols = max(1, int(w // step))
    rows = max(1, int(h // step))
    hits = 0
    total = cols * rows
    page_area = float(W * H)
    boxes = [p.box for p in page.prims
             if p.box[2] * p.box[3] < page_area * 0.85]  # skip full-page fills
    for i in range(cols):
        px = x + (i + 0.5) * step
        for j in range(rows):
            py = y + (j + 0.5) * step
            for (bx, by, bw, bh) in boxes:
                if bx - pad <= px <= bx + bw + pad and by - pad <= py <= by + bh + pad:
                    hits += 1
                    break
    return hits / float(total)


def free_box(page):
    """Largest reasonably empty candidate, or None when the page is dense."""
    candidates = [
        (W - 300.0, 150.0, 240.0, 240.0),
        (W - 360.0, 380.0, 300.0, 220.0),
        (80.0, 150.0, 240.0, 220.0),
        (80.0, 380.0, 260.0, 220.0),
        # Pages whose cards stop halfway leave a bottom band free.
        (80.0, 450.0, 300.0, 170.0),
        (W - 380.0, 450.0, 320.0, 170.0),
        (W - 320.0, 300.0, 240.0, 170.0),
    ]
    best = None
    best_ratio = 1.0
    for box in candidates:
        x, y, w, h = box
        if x + w > W - 60.0 or y + h > 630.0:
            continue
        if w < _MIN_BOX[0] or h < _MIN_BOX[1]:
            continue
        ratio = _covered(page, box)
        if ratio < best_ratio:
            best, best_ratio = box, ratio
    if best is None or best_ratio > _FREE_RATIO:
        return None
    return best


def spine(page, pal, opacity=0.5):
    """A thin topic-agnostic spine in the right margin, on every page."""
    x = W - 34.0
    out = []
    y = 150.0
    i = 0
    while y < 600.0:
        h = 18.0 if i % 3 else 30.0
        out.append(g.Rect((x, y, 4.0, h), fill=pal["accent"] if i % 3 == 1 else pal["line"],
                          radius=2.0, opacity=opacity * (0.9 if i % 3 == 1 else 0.55)))
        y += 34.0
        i += 1
    return out


# ── the topic rail ─────────────────────────────────────────────────────────
# A 44-unit column in the right margin. Every page carries one, drawn in the
# language of the page's motif, so decoration survives pages with no free space.

RAIL_X = W - 72.0
RAIL_W = 44.0
RAIL_TOP = 132.0
RAIL_BOTTOM = 606.0


def rail(page, name, pal, opacity=0.55):
    """Vertical ornament for one page, keyed to the motif family."""
    out = []
    accent, line = pal["accent"], pal["line"]
    x = RAIL_X
    y0, y1 = RAIL_TOP, RAIL_BOTTOM
    family = name if name in CATALOG else "grid"

    if family in ("rising-bars", "grid"):
        step = 26.0
        i = 0
        yy = y0
        while yy < y1:
            h = 8.0 + (i * 7) % 22
            out.append(g.Rect((x + RAIL_W - 12.0, yy, 8.0, h),
                              fill=accent if i % 4 == 0 else line,
                              radius=2.0, opacity=opacity * (0.9 if i % 4 == 0 else 0.5)))
            yy += step
            i += 1
    elif family in ("circuit-nodes", "timeline-dots"):
        out.append(g.Polyline([(x + 22.0, y0), (x + 22.0, y1)],
                              stroke=line, stroke_w=1.4, opacity=opacity * 0.7))
        yy = y0 + 18.0
        i = 0
        while yy < y1:
            out.append(g.Ellipse((x + 16.0, yy - 6.0, 12.0, 12.0),
                                 fill=accent if i % 3 == 0 else line,
                                 opacity=opacity * 0.85))
            if i % 3 == 0:
                out.append(g.Rect((x + 4.0, yy - 1.5, 12.0, 3.0), fill=line,
                                  opacity=opacity * 0.5))
            yy += 34.0
            i += 1
    elif family in ("globe-lines", "orbit", "concentric"):
        import math
        yy = y0 + 26.0
        while yy < y1:
            r = 14.0
            pts = []
            for s in range(13):
                a = math.pi * (s / 12.0)
                pts.append((x + 22.0 - r * math.cos(a), yy - r * math.sin(a)))
            out.append(g.Polyline(pts, stroke=accent if int(yy) % 3 == 0 else line,
                                  stroke_w=1.6, opacity=opacity * 0.75))
            yy += 46.0
    elif family in ("wave-lines", "dot-matrix"):
        import math
        yy = y0
        while yy < y1:
            pts = [(x + 6.0 + 32.0 * (s / 8.0),
                    yy + 3.2 * math.sin(s / 8.0 * math.pi * 2))
                   for s in range(9)]
            out.append(g.Polyline(pts, stroke=line, stroke_w=1.4,
                                  opacity=opacity * 0.6))
            yy += 22.0
    elif family == "fracture":
        pts = []
        yy = y0
        i = 0
        while yy < y1:
            pts.append((x + 22.0 + (10.0 if i % 2 else -10.0), yy))
            yy += 30.0
            i += 1
        out.append(g.Polyline(pts, stroke=accent, stroke_w=2.0, opacity=opacity * 0.8))
    else:  # diagonal-bands, arc-sweep and anything else: slim ticks
        yy = y0
        i = 0
        while yy < y1:
            out.append(g.Rect((x + 14.0, yy, 18.0, 4.0),
                              fill=accent if i % 3 == 1 else line,
                              radius=2.0, opacity=opacity * (0.85 if i % 3 == 1 else 0.45)))
            yy += 20.0
            i += 1
    for prim in out:
        prim.name = "graphic:rail"
    return out
