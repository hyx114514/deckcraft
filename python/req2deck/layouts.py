"""The layout catalog: every slide family, drawn from eight primitives.

A deck is a list of specs, each naming one layout here. Builders own their
geometry completely and pre-wrap their own text, so the same spec produces the
same page in HTML and in PPTX. Adding a slide family means adding one function
and one row in CATALOG -- nothing else in the pipeline changes.

Specs are plain dicts. Only two keys are universal: `layout` and `title`.
"""

try:
    from . import geometry as g
    from . import frame as F
except ImportError:
    import geometry as g
    import frame as F

W, H = g.W, g.H
M, CW = F.M, F.CW

# ── type scale ────────────────────────────────────────────────────────────
# Design units, where one unit is 0.75pt on a 13.333in-wide page. Named so a
# wrap budget and the font size it belongs to can never drift apart.
S_H1 = 32.0        # 24pt page title
S_H2 = 25.33       # 19pt secondary heading
S_LEAD = 22.0      # 16.5pt lead paragraph
S_BODY = 18.67     # 14pt body copy
S_ITEM = 21.33     # 16pt item titles
S_SMALL = 16.0     # 12pt captions and dense body
S_MICRO = 15.33    # 11.5pt metadata, the floor
S_LABEL = 14.67    # 11pt labels



# ── helpers ───────────────────────────────────────────────────────────────

def _items(spec, limit=None, need=("title",)):
    """Normalise the item list; mirrors PPTX text-frame behaviour (no reflow)."""
    raw = spec.get("items") or []
    out = []
    for it in raw:
        if isinstance(it, str):
            it = {"title": it}
        if not isinstance(it, dict):
            continue
        if not all(it.get(k) for k in need):
            it = dict(it)
            it.setdefault("title", it.get("text") or "")
        out.append(it)
    return out[:limit] if limit else out


def _fill(slide, color):
    slide.add(g.Rect((0, 0, W, H), fill=color))


def _fit_lines(value, size, width, max_lines, spacing=0):
    """Lines plus their measured height; used to centre and to budget space."""
    lines, dropped = g.wrap(value, size, width, spacing, max_lines)
    return lines, max(1, len(lines)) * size * 1.6, dropped


# ── 01 cover ──────────────────────────────────────────────────────────────

def cover(slide, spec, pal, ctx):
    _fill(slide, pal["dominant"])
    ink = pal["on_dominant"]
    # Diagonal accent wedge: geometrically simple, identical in both backends.
    slide.add(g.Polygon([(W * 0.60, 0), (W, 0), (W, H), (W * 0.42, H)],
                        fill=pal["accent"], opacity=0.16))
    slide.add(g.Polygon([(W * 0.72, 0), (W, 0), (W, H), (W * 0.54, H)],
                        fill=pal["accent"], opacity=0.14))

    x = M
    y = 150.0
    kicker = spec.get("kicker")
    if kicker:
        slide.add(g.Rect((x, y, 46.0, 3.0), fill=pal["accent_soft"]))
        F.text(slide, (x + 62.0, y - 9.0, 620.0, 22.0), kicker,
               pal["accent_soft"], size=17.33, weight=600, spacing=3.2,
               wrap=False)
        y += 44.0

    title = spec.get("title") or ""
    size = 54.0 if len(title) <= 22 else (46.0 if len(title) <= 34 else 38.0)
    lines, h, dropped = _fit_lines(title, size, 860.0, 3)
    ctx["overflow"] += dropped
    F.text(slide, (x, y, 880.0, h + 6.0), title, ink, size=size, weight=700,
           line_height=1.22, max_lines=3, wrap=False)
    y += h + 22.0

    slide.add(g.Rect((x, y, 88.0, 5.0), fill=pal["accent"]))
    y += 34.0

    lead = spec.get("lead")
    if lead:
        lines, h, dropped = _fit_lines(lead, 17.5, 700.0, 3)
        ctx["overflow"] += dropped
        F.text(slide, (x, y, 720.0, h + 4.0), lead, ink, size=23.33,
               line_height=1.62, opacity=1.0, wrap=False)

    meta = spec.get("meta") or []
    if meta:
        my = H - 108.0
        for i, chunk in enumerate(meta[:3]):
            cx = x + i * 250.0
            if i:
                slide.add(g.Polyline([(cx - 24.0, my), (cx - 24.0, my + 44.0)],
                                     stroke=ink, stroke_w=1.0, opacity=0.28))
            F.text(slide, (cx, my, 226.0, 44.0), chunk, pal["accent_soft"],
                   size=16.67, weight=600, line_height=1.5, max_lines=2)


# ── 02 section divider ────────────────────────────────────────────────────

def section(slide, spec, pal, ctx):
    _fill(slide, pal["surface_sunk"])
    slide.add(g.Rect((0, 0, W * 0.34, H), fill=pal["dominant"]))
    slide.add(g.Rect((0, 0, W * 0.34, H), fill=pal["accent"], opacity=0.10))

    num = str(spec.get("index") or ctx.get("section_no") or "01")
    F.text(slide, (M * 0.9, 210.0, 300.0, 150.0), num.zfill(2),
           pal["accent"], size=149.33, weight=700, line_height=1.0, wrap=False)
    slide.add(g.Rect((M * 0.9, 372.0, 76.0, 4.0), fill=pal["accent_soft"]))

    x = W * 0.34 + 84.0
    tw = W - x - M
    title = spec.get("title") or ""
    size = 44.0 if len(title) <= 16 else 34.0
    lines, h, dropped = _fit_lines(title, size, tw, 2)
    ctx["overflow"] += dropped
    vy = 292.0 - h / 2.0
    F.text(slide, (x, vy, tw, h + 6.0), title, pal["ink"], size=size,
           weight=700, line_height=1.24, max_lines=2, wrap=False)
    lead = spec.get("lead")
    if lead:
        lines, lh, dropped = _fit_lines(lead, 16.0, tw * 0.9, 3)
        ctx["overflow"] += dropped
        F.text(slide, (x, vy + h + 26.0, tw * 0.92, lh + 4.0), lead,
               pal["muted"], size=21.33, line_height=1.6, wrap=False)


# ── 03 agenda / chapter list ──────────────────────────────────────────────

def agenda(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "目录",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=6)
    n = max(1, len(items))
    rows = F.stack(n, 14.0, top, F.BOTTOM - 8.0)
    for i, (item, (y, h)) in enumerate(zip(items, rows)):
        h = min(h, 78.0)
        slide.add(g.Rect((M, y, CW, h), fill=pal["surface"], radius=10.0))
        slide.add(g.Rect((M, y, 4.0, h), fill=pal["accent"], radius=2.0))
        F.text(slide, (M + 28.0, y + (h - 34.0) / 2.0, 62.0, 34.0),
               "%02d" % (i + 1), pal["accent"], size=26.67, weight=700,
               line_height=1.0, wrap=False)
        tx = M + 96.0
        tw = CW - 150.0
        title = item.get("title") or ""
        desc = item.get("text") or item.get("desc") or ""
        F.text(slide, (tx, y + 15.0, tw, 24.0), title, pal["ink"], size=22,
               weight=600, line_height=1.25, max_lines=1)
        if desc:
            F.text(slide, (tx, y + 42.0, tw, h - 48.0), desc, pal["muted"],
                   size=16.67, line_height=1.35, max_lines=1)


# ── 04 bullets / key points ───────────────────────────────────────────────

def bullets(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=6)
    n = max(1, len(items))
    note = spec.get("takeaway")
    figures = F.kpis(items) if not note else []
    if note:
        bottom = F.BOTTOM - (F.takeaway_height() + 10.0)
    elif len(figures) >= 2:
        bottom = F.BOTTOM - 40.0
    else:
        bottom = F.BOTTOM - 8.0
    with_icon = any(it.get("icon") for it in items)
    rows = F.stack(n, 12.0, top, bottom)
    for index, (item, (y, h)) in enumerate(zip(items, rows)):
        h = min(h, 104.0)
        slide.add(g.Rect((M, y, CW, h), fill=pal["surface"], radius=9.0))
        slide.add(g.Rect((M + 16.0, y + 16.0, 3.0, h - 32.0),
                        fill=pal["accent"], radius=1.5))
        # The index makes a short list read as a deliberate sequence rather
        # than as two lonely rows on an empty page.
        F.text(slide, (M + CW - 64.0, y + 14.0, 44.0, 18.0),
               "%02d" % (index + 1), pal["accent"], size=F.pt(10.0),
               weight=700, align="right", wrap=False, spacing=1.2)
        tx = M + 36.0
        tw = CW - 120.0
        if with_icon:
            F.icon(slide, item.get("icon") or "circle-dot",
                   (M + 30.0, y + h / 2.0 - 13.0, 26.0, 26.0), pal["accent"],
                   weight=1.9)
            tx = M + 70.0
            tw = CW - 156.0
        title = item.get("title") or ""
        body = item.get("text") or ""
        body = body.replace("\n", " ").strip() if not body.endswith("\n") else body
        if body:
            lines, dropped = g.wrap(body, S_SMALL, tw, 0.0, 2)
            ctx["overflow"] += dropped
            th = max(1, len(lines)) * S_SMALL * 1.45
            F.text(slide, (tx, y + 14.0, tw, 24.0), title, pal["ink"],
                   size=S_ITEM, weight=600, line_height=1.25, max_lines=1)
            F.text(slide, (tx, y + 14.0 + 24.0, tw, th + 4.0),
                   "\n".join(lines), pal["muted"], size=S_SMALL,
                   line_height=1.45, wrap=False)
        else:
            F.text(slide, (tx, y + h / 2.0 - 13.0, tw, 26.0), title,
                   pal["ink"], size=S_ITEM, weight=600, line_height=1.3,
                   max_lines=1, valign="middle")
    if note:
        ctx["overflow"] += F.takeaway(slide, pal, note) or 0
    elif len(figures) >= 2:
        F.kpi_strip(slide, pal, figures)


# ── 05 columns (2-4 way) ──────────────────────────────────────────────────

def columns(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=4) or [{"title": ""}]
    n = len(items)
    top = max(top, F.BODY)
    reserved = F.takeaway_height() + 10.0 if spec.get("takeaway") else 0.0
    h = F.BOTTOM - reserved - top
    gap = 26.0 if n <= 3 else 20.0
    w = (CW - gap * (n - 1)) / n
    pad = 26.0
    tw = w - pad * 2.0

    # Titles only? The card would be 80% empty at full height, so the band
    # shrinks to a proportionate block and centres in the body area. Cards with
    # body copy keep the full height so their columns read as parallel tracks.
    titles = []
    has_body = False
    for item in items:
        lines, dropped = g.wrap(item.get("title") or "", S_ITEM, tw, 0.0, 2)
        ctx["overflow"] += dropped
        titles.append(lines)
        if item.get("text"):
            has_body = True
    icon_h = 62.0
    has_icon = any(it.get("icon") for it in items)
    if not has_body:
        block = (icon_h if has_icon else 0.0) + \
            max(len(t) for t in titles) * S_ITEM * 1.3 + 15.0
        h = min(h, max(block * 1.9, 220.0))
        top += (F.BOTTOM - reserved - top - h) / 2.0
    else:
        # Body copy of one or two lines does not justify a full-height column;
        # measure it and centre a proportionate card instead of a tall void.
        body_lines = 0
        for item in items:
            body = item.get("text") or ""
            if body:
                lines, _ = g.wrap(body, S_SMALL, tw, 0.0, 4)
                body_lines = max(body_lines, len(lines))
        est = ((icon_h if has_icon else 0.0)
               + max(len(t) for t in titles) * S_ITEM * 1.3
               + 12.0 + 18.0 + body_lines * S_SMALL * 1.6 + 46.0)
        h = min(h, max(est, 240.0))
        top += (F.BOTTOM - reserved - top - h) / 2.0

    for i, item in enumerate(items):
        x = M + i * (w + gap)
        slide.add(g.Rect((x, top, w, h), fill=pal["surface"], radius=14.0))
        slide.add(g.Rect((x, top, w, 4.0), fill=pal["accent"],
                         radius=2.0, opacity=0.9))
        lines = titles[i]
        th = max(1, len(lines)) * S_ITEM * 1.3
        iy = top + 30.0
        if not has_body:
            iy = top + max(28.0, (h - block) / 2.0)
        icon_name = item.get("icon")
        if icon_name:
            F.icon_badge(slide, icon_name, (x + pad, iy, 46.0, 46.0), pal)
            iy += icon_h
        F.text(slide, (x + pad, iy, tw, th), "\n".join(lines), pal["ink"],
               size=S_ITEM, weight=700, line_height=1.3, wrap=False)
        iy += th + 12.0
        F.rule(slide, x + pad, iy, 30.0, pal["accent"], h=3.0)
        iy += 18.0
        body = item.get("text") or ""
        avail = top + h - iy - 20.0
        if body and avail > S_SMALL:
            lines, dropped = g.wrap(body, S_SMALL, tw, 0.0,
                                    max(1, int(avail // (S_SMALL * 1.6))))
            ctx["overflow"] += dropped
            F.text(slide, (x + pad, iy, tw, avail),
                   "\n".join(lines), pal["muted"], size=S_SMALL,
                   line_height=1.6, wrap=False)
    if spec.get("takeaway"):
        ctx["overflow"] += F.takeaway(slide, pal, spec["takeaway"]) or 0


# ── 06 card grid ──────────────────────────────────────────────────────────

_CARD_GRID = {2: (2, 1), 3: (3, 1), 4: (2, 2), 5: (3, 2), 6: (3, 2),
              7: (4, 2), 8: (4, 2), 9: (3, 3)}


def cards(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=9) or [{"title": ""}]
    n = len(items)
    ncol, nrow = _CARD_GRID.get(n, (3, max(1, (n + 2) // 3)))
    ncol = min(ncol, n)
    nrow = max(1, (n + ncol - 1) // ncol)
    top = max(top, F.BODY - 4.0)
    gap = 18.0
    pad = 20.0
    bw = (CW - gap * (ncol - 1)) / ncol
    tw = bw - pad * 2.0

    # Measure first: a card grid stretched to the page bottom leaves a void when
    # the copy is short, so the row height is driven by its own content and only
    # grows when the copy actually needs it.
    sheets = []
    need = 0.0
    for item in items:
        t_lines, t_drop = g.wrap(item.get("title") or "", S_ITEM, tw, 0.0, 2)
        ctx["overflow"] += t_drop
        th = max(1, len(t_lines)) * S_ITEM * 1.32
        body = item.get("text") or ""
        b_lines = []
        if body:
            b_lines, _ = g.wrap(body, S_MICRO, tw, 0.0)
        bh_item = pad + th + 6.0 + pad
        if item.get("icon"):
            bh_item += 36.0
        if b_lines:
            bh_item += len(b_lines) * S_MICRO * 1.55 + 6.0
        sheets.append((item, t_lines, b_lines))
        need = max(need, bh_item)

    # A card row stretched to the page bottom leaves a void when the copy is
    # short, and a card squeezed onto its text looks like a sticker. Clamp
    # between the two and centre the row in the body band.
    room = (F.BOTTOM - (F.takeaway_height() + 10.0 if spec.get("takeaway") else 0.0)
            - top - gap * (nrow - 1))
    bh = min(room / nrow, max(need, 200.0))
    top += (room - bh * nrow) / 2.0

    for i, (item, t_lines, b_lines) in enumerate(sheets):
        r, c = divmod(i, ncol)
        x = M + c * (bw + gap)
        y = top + r * (bh + gap)
        slide.add(g.Rect((x, y, bw, bh), fill=pal["surface"], radius=12.0,
                         stroke=pal["line"], stroke_w=1.0))
        cy = y + pad
        icon_name = item.get("icon")
        if icon_name:
            F.icon(slide, icon_name, (x + pad, cy, 26.0, 26.0),
                   pal["accent"], weight=1.9)
            cy += 36.0
        th = max(1, len(t_lines)) * S_ITEM * 1.32
        F.text(slide, (x + pad, cy, tw, th), "\n".join(t_lines), pal["ink"],
               size=S_ITEM, weight=700, line_height=1.32, wrap=False)
        cy += th + 6.0
        avail = y + bh - cy - pad
        if b_lines and avail > S_MICRO * 1.5:
            fit = max(1, int(avail // (S_MICRO * 1.55)))
            lines = b_lines[:fit]
            ctx["overflow"] += len(b_lines) - len(lines)
            F.text(slide, (x + pad, cy, tw, avail),
                   "\n".join(lines), pal["muted"], size=S_MICRO,
                   line_height=1.55, wrap=False)
    if spec.get("takeaway"):
        ctx["overflow"] += F.takeaway(slide, pal, spec["takeaway"]) or 0


# ── 07 stat callouts ──────────────────────────────────────────────────────

def stats(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=4, need=("value",)) or [{"value": "—"}]
    for i, it in enumerate(items):
        if not it.get("value"):
            it = dict(it)
            it["value"] = it.get("title") or "—"
    n = len(items)
    top = max(top, F.BODY + 6.0)
    h = min(F.BOTTOM - top - 60.0, 220.0)
    gap = 22.0
    w = (CW - gap * (n - 1)) / n
    for i, item in enumerate(items):
        x = M + i * (w + gap)
        slide.add(g.Rect((x, top, w, h), fill=pal["surface"], radius=14.0))
        slide.add(g.Rect((x, top, w, 5.0), fill=pal["accent"], radius=2.5))
        pad = 24.0
        value = str(item.get("value") or "")
        vw = w - pad * 2.0
        vsize = 54.0 if g.text_width(value, 54.0) <= vw else 40.0
        if g.text_width(value, vsize) > vw:
            vsize = 32.0
        F.text(slide, (x + pad, top + 30.0, vw, vsize * 1.2), value,
               pal["accent"], size=vsize, weight=700, line_height=1.1,
               max_lines=1, wrap=False)
        ty = top + 30.0 + vsize * 1.2 + 12.0
        F.text(slide, (x + pad, ty, vw, 28.0), item.get("title") or "",
               pal["ink"], size=20.67, weight=600, line_height=1.3,
               max_lines=1)
        body = item.get("text") or ""
        if body:
            F.text(slide, (x + pad, ty + 32.0, vw, h - (ty - top) - 46.0),
                   body, pal["muted"], size=16.27, line_height=1.5, max_lines=3)
    note = spec.get("note")
    if note:
        F.text(slide, (M, top + h + 26.0, CW, 26.0), note, pal["muted"],
               size=15.33, line_height=1.5, max_lines=2)


# ── 08 quote ──────────────────────────────────────────────────────────────

def quote(slide, spec, pal, ctx):
    _fill(slide, pal["dominant"])
    slide.add(g.Rect((0, 0, W, H), fill=pal["accent"], opacity=0.07))
    ink = pal["on_dominant"]
    F.text(slide, (M, 96.0, 120.0, 130.0), "“", pal["accent"], size=200,
           weight=700, line_height=1.0, wrap=False)
    body = spec.get("title") or spec.get("text") or ""
    size = 30.0 if len(body) <= 46 else (24.0 if len(body) <= 80 else 20.0)
    lines, dropped = g.wrap(body, size, CW - 120.0, 0.0, 5)
    ctx["overflow"] += dropped
    h = max(1, len(lines)) * size * 1.5
    y = 280.0 - h / 2.0
    F.text(slide, (M + 74.0, y, CW - 120.0, h + 8.0), "\n".join(lines), ink,
           size=size, weight=600, line_height=1.5, wrap=False)
    ay = y + h + 34.0
    slide.add(g.Rect((M + 74.0, ay, 52.0, 3.0), fill=pal["accent"]))
    who = spec.get("lead") or spec.get("author")
    if who:
        F.text(slide, (M + 74.0, ay + 16.0, CW - 120.0, 26.0), who,
               pal["accent_soft"], size=18.67, weight=600, line_height=1.4,
               max_lines=1)


# ── 09 chart ──────────────────────────────────────────────────────────────

def chart(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    top = max(top, F.BODY)
    cats = spec.get("categories") or []
    series = spec.get("series") or []
    if isinstance(series, dict):
        series = [(k, v) for k, v in series.items()]
    series = [(str(name), list(vals)) for name, vals in series]
    kind = spec.get("chart_type") or "column"
    has_side = bool(spec.get("takeaways"))
    cw = CW * (0.605 if has_side else 1.0)
    slide.add(g.Rect((M, top, cw, F.BOTTOM - top), fill=pal["surface"],
                     radius=14.0))
    slide.add(g.Chart((M + 30.0, top + 34.0, cw - 60.0, F.BOTTOM - top - 74.0),
                      kind, cats, series, pal["series"],
                      axis_color=pal["line"], label_color=pal["muted"],
                      grid_color=pal["line"], font_size=16,
                      gap_width=int(spec.get("gap_width") or 60),
                      show_values=bool(spec.get("show_values", True))))
    if has_side:
        sx = M + cw + 24.0
        sw = CW - cw - 24.0
        slide.add(g.Rect((sx, top, sw, F.BOTTOM - top), fill=pal["surface_alt"],
                         radius=14.0))
        pad = 22.0
        iy = top + 26.0
        F.text(slide, (sx + pad, iy, sw - pad * 2.0, 22.0), "关键洞察",
               pal["accent"], size=16, weight=700, spacing=2.4, wrap=False)
        iy += 34.0
        for tk in (spec.get("takeaways") or [])[:4]:
            if isinstance(tk, dict):
                label, sub = tk.get("title") or "", tk.get("text") or ""
            else:
                label, sub = str(tk), ""
            slide.add(g.Rect((sx + pad, iy + 6.0, 5.0, 5.0),
                             fill=pal["accent"]))
            F.text(slide, (sx + pad + 15.0, iy, sw - pad * 2.0 - 15.0, 20.0),
                   label, pal["ink"], size=17.33, weight=600, line_height=1.35,
                   max_lines=2)
            iy += 22.0
            if sub:
                F.text(slide, (sx + pad + 15.0, iy, sw - pad * 2.0 - 15.0, 34.0),
                       sub, pal["muted"], size=15.33, line_height=1.45,
                       max_lines=2)
                iy += 30.0
            iy += 14.0


# ── 10 table ──────────────────────────────────────────────────────────────

def table(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    top = max(top, F.BODY)
    headers = spec.get("headers") or []
    rows = spec.get("rows") or []
    max_rows = int((F.BOTTOM - top) // 46.0)
    if len(rows) > max_rows:
        ctx["overflow"] += len(rows) - max_rows
        rows = rows[:max_rows]
    rows = [[("" if c is None else str(c)) for c in r] for r in rows]
    headers = [str(h) for h in headers]
    slide.add(g.Table((M, top, CW, min(F.BOTTOM, top + 46.0 * (len(rows) + 1))),
                      headers, rows,
                      col_widths=spec.get("col_widths"),
                      header_fill=pal["dominant"],
                      header_color=pal["on_dominant"],
                      row_fill=pal["surface"], alt_fill=pal["surface_alt"],
                      border_color=pal["line"], ink=pal["ink"],
                      font_size=16.67, header_size=16.67))
    note = spec.get("note")
    if note:
        ny = min(F.BOTTOM, top + 46.0 * (len(rows) + 1)) + 16.0
        F.text(slide, (M, ny, CW, 24.0), note, pal["muted"], size=15.33,
               line_height=1.5, max_lines=1)


# ── 11 comparison (two sides) ─────────────────────────────────────────────

def comparison(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    top = max(top, F.BODY)
    items = _items(spec, limit=2)
    while len(items) < 2:
        items.append({"title": "—"})
    h = F.BOTTOM - top
    gap = 30.0
    w = (CW - gap) / 2.0
    tones = [(pal["surface"], pal["accent"]), (pal["surface_alt"], pal["muted"])]
    for i, item in enumerate(items):
        x = M + i * (w + gap)
        fill, accent = tones[i]
        slide.add(g.Rect((x, top, w, h), fill=fill, radius=14.0))
        slide.add(g.Rect((x, top, w, 5.0), fill=accent, radius=2.5))
        pad = 28.0
        iy = top + 30.0
        F.text(slide, (x + pad, iy, w - pad * 2.0, 32.0),
               item.get("title") or "", pal["ink"], size=25.33, weight=700,
               line_height=1.28, max_lines=1)
        iy += 42.0
        head = item.get("lead") or item.get("text") or ""
        if head:
            F.text(slide, (x + pad, iy, w - pad * 2.0, 46.0), head,
                   pal["muted"], size=16.67, line_height=1.55, max_lines=2)
            iy += 52.0
        points = item.get("points") or item.get("bullets") or []
        for pt in points[:5]:
            label = pt.get("title") if isinstance(pt, dict) else str(pt)
            slide.add(g.Ellipse((x + pad + 1.0, iy + 7.0, 6.0, 6.0),
                                fill=accent))
            F.text(slide, (x + pad + 17.0, iy, w - pad * 2.0 - 17.0, 22.0),
                   label or "", pal["ink"], size=17.33, line_height=1.45,
                   max_lines=2)
            iy += 30.0


# ── 12 timeline (horizontal) ──────────────────────────────────────────────

def timeline(slide, spec, pal, ctx):
    """One axis, evenly spaced markers, every card below it.

    Cards on alternating sides of the axis read as two unrelated rows, so all
    content sits on one side and the eye follows a single left-to-right line.
    """
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=5) or [{"title": ""}]
    n = len(items)
    axis_y = max(top + 40.0, 244.0)
    gap = 20.0
    slot = CW / n
    card_w = slot - gap

    slide.add(g.Polyline([(M, axis_y), (M + CW, axis_y)],
                         stroke=pal["line"], stroke_w=2.0))
    slide.add(g.Polyline([(M, axis_y), (M + CW, axis_y)],
                         stroke=pal["accent"], stroke_w=2.0, opacity=0.55))

    card_top = axis_y + 46.0
    room = F.BOTTOM - card_top

    # Size the cards to what they actually hold. A fixed full-height card under a
    # two-word milestone is 80% empty, which reads as an unfinished page.
    need = 0.0
    for item in items:
        box = 16.0 + S_LABEL * 1.4 if (item.get("kicker") or item.get("label")
                                       or item.get("when")) else 16.0
        box += 48.0
        body = item.get("text") or ""
        if body:
            lines, _ = g.wrap(body, S_MICRO, card_w - 36.0, 0.0)
            box += len(lines) * S_MICRO * 1.5
        need = max(need, box + 18.0)
    card_h = min(room, max(need, 150.0))
    card_top += (room - card_h) / 2.0
    # The leader line has to reach the card wherever it ended up.
    lead_to = card_top - axis_y

    for i, item in enumerate(items):
        cx = M + slot * i + slot / 2.0
        slide.add(g.Polyline([(cx, axis_y), (cx, axis_y + lead_to)],
                             stroke=pal["accent"], stroke_w=1.5,
                             opacity=0.45))
        slide.add(g.Ellipse((cx - 11.0, axis_y - 11.0, 22.0, 22.0),
                            fill=pal["bg"], stroke=pal["accent"],
                            stroke_w=3.0))
        slide.add(g.Ellipse((cx - 4.0, axis_y - 4.0, 8.0, 8.0),
                            fill=pal["accent"]))

        bx = M + slot * i + gap / 2.0
        label = item.get("kicker") or item.get("label") or item.get("when")
        if label:
            slide.add(g.Rect((bx, card_top, card_w, card_h),
                             fill=pal["surface"], radius=12.0))
            F.text(slide, (bx + 18.0, card_top + 16.0, card_w - 36.0, 22.0),
                   str(label), pal["accent"], size=S_LABEL, weight=700,
                   spacing=1.6, wrap=False)
            ty = card_top + 44.0
        else:
            slide.add(g.Rect((bx, card_top, card_w, card_h),
                             fill=pal["surface"], radius=12.0))
            ty = card_top + 20.0
        F.text(slide, (bx + 18.0, ty, card_w - 36.0, 56.0),
               item.get("title") or "", pal["ink"], size=S_ITEM, weight=700,
               line_height=1.32, max_lines=2)
        body = item.get("text") or ""
        if body:
            by = ty + 58.0
            lines, dropped = g.wrap(body, S_MICRO, card_w - 36.0, 0.0,
                                    max(1, int((card_top + card_h - by - 12.0)
                                               // (S_MICRO * 1.5))))
            ctx["overflow"] += dropped
            F.text(slide, (bx + 18.0, by, card_w - 36.0,
                           card_top + card_h - by - 10.0),
                   "\n".join(lines), pal["muted"], size=S_MICRO,
                   line_height=1.5, wrap=False)


# ── 13 process (chevron chain) ────────────────────────────────────────────

def process(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=5) or [{"title": ""}]
    n = len(items)
    top = max(top, F.BODY)
    arrow_h = 78.0
    notch = 22.0
    w = (CW + notch * (n - 1)) / n
    for i, item in enumerate(items):
        x = M + i * (w - notch)
        tone = i % 2
        fill = pal["accent"] if tone == 0 else pal["dominant"]
        ink = pal["on_accent"] if tone == 0 else pal["on_dominant"]
        slide.add(F.chevron(x, top, w, arrow_h, fill, notch=notch))
        F.text(slide, (x + notch + 12.0, top, w - notch * 2.0 - 12.0,
                       arrow_h), "%02d" % (i + 1), ink, size=14.67,
               weight=700, valign="middle", wrap=False, opacity=0.75)
        F.text(slide, (x + notch + 12.0, top + 20.0, w - notch * 2.0 - 16.0,
                       arrow_h - 26.0), item.get("title") or "", ink,
               size=18.67, weight=700, line_height=1.3, max_lines=2,
               valign="middle")
        body = item.get("text") or ""
        if body:
            bx = x + (notch if i else 0) + 6.0
            bw = w - notch - 18.0
            by = top + arrow_h + 26.0
            F.rule(slide, bx, by - 10.0, 24.0, pal["accent"], h=3.0)
            lines, dropped = g.wrap(body, S_SMALL, bw, 0.0,
                                    max(1, int((F.BOTTOM - by) // (S_SMALL * 1.55))))
            ctx["overflow"] += dropped
            F.text(slide, (bx, by, bw, F.BOTTOM - by), "\n".join(lines),
                   pal["muted"], size=16.67, line_height=1.55, wrap=False)


# ── 14 funnel ─────────────────────────────────────────────────────────────

def funnel(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=5) or [{"title": ""}]
    n = len(items)
    top = max(top, F.BODY - 8.0)
    avail = F.BOTTOM - top
    band_h = min(72.0, (avail - 10.0 * (n - 1)) / n)
    gap = 10.0
    max_w = CW * 0.62
    min_w = CW * 0.30
    cx = M + CW * 0.31
    for i, item in enumerate(items):
        t0 = i / max(1, n)
        t1 = (i + 1) / max(1, n)
        w_top = max_w - (max_w - min_w) * t0
        w_bot = max_w - (max_w - min_w) * t1
        y = top + i * (band_h + gap)
        pts = [(cx - w_top / 2.0, y), (cx + w_top / 2.0, y),
               (cx + w_bot / 2.0, y + band_h), (cx - w_bot / 2.0, y + band_h)]
        tone = 0.32 + 0.68 * (1.0 - t0)
        slide.add(g.Polygon(pts, fill=pal["accent"], opacity=round(tone, 3)))
        F.text(slide, (cx - w_bot / 2.0 + 18.0, y, w_bot - 36.0, band_h),
               item.get("title") or "", pal["on_accent"], size=19.33,
               weight=700, align="center", valign="middle", line_height=1.3,
               max_lines=2)
        side = item.get("text") or ""
        sx = cx + max_w / 2.0 + 34.0
        sw = M + CW - sx
        if side and sw > 80.0:
            F.text(slide, (sx, y + 4.0, sw, band_h),
                   "\n".join(g.wrap(side, S_MICRO, sw, 0.0, 2)[0]),
                   pal["muted"], size=16.27, line_height=1.5, valign="middle",
                   wrap=False)


# ── 15 pyramid ────────────────────────────────────────────────────────────

def pyramid(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    items = _items(spec, limit=4) or [{"title": ""}]
    n = len(items)
    top = max(top, F.BODY - 8.0)
    avail = F.BOTTOM - top
    band_h = min(66.0, (avail - 8.0 * (n - 1)) / n)
    gap = 8.0
    max_w = CW * 0.60
    cx = M + CW * 0.30
    apex_w = max_w / max(1, n * 1.6)
    for i, item in enumerate(items):
        w_top = apex_w + (max_w - apex_w) * (i / max(1, n))
        w_bot = apex_w + (max_w - apex_w) * ((i + 1) / max(1, n))
        y = top + (n - 1 - i) * (band_h + gap)
        pts = [(cx - w_top / 2.0, y), (cx + w_top / 2.0, y),
               (cx + w_bot / 2.0, y + band_h), (cx - w_bot / 2.0, y + band_h)]
        tone = 1.0 - 0.55 * (i / max(1, n))
        slide.add(g.Polygon(pts, fill=pal["accent"], opacity=round(tone, 3)))
        label = item.get("title") or ""
        lw = w_bot - 30.0
        if g.text_width(label, 13.5) <= lw:
            F.text(slide, (cx - w_bot / 2.0 + 15.0, y, lw, band_h), label,
                   pal["on_accent"], size=18, weight=700, align="center",
                   valign="middle", wrap=False)
        sx = cx + max_w / 2.0 + 34.0
        sw = M + CW - sx
        if sw > 90.0:
            title = item.get("title") or ""
            body = item.get("text") or ""
            F.text(slide, (sx, y + 2.0, sw, 22.0), title, pal["ink"],
                   size=18, weight=700, line_height=1.3, max_lines=1)
            if body:
                F.text(slide, (sx, y + 24.0, sw, band_h - 20.0), body,
                       pal["muted"], size=15.33, line_height=1.45, max_lines=2)


# ── 16 matrix (2x2) ───────────────────────────────────────────────────────

def matrix(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    top = F.header(slide, pal, spec.get("title") or "",
                   spec.get("kicker"), spec.get("lead"))
    top = max(top, F.BODY)
    gap = 16.0
    w = (CW - gap) / 2.0
    h = (F.BOTTOM - top - gap) / 2.0
    axes = spec.get("axes") or {}
    items = _items(spec, limit=4)
    default = [{"title": "重要且紧急"}, {"title": "重要不紧急"},
               {"title": "紧急不重要"}, {"title": "既不紧急也不重要"}]
    while len(items) < 4:
        items.append(default[len(items)])
    for i, item in enumerate(items[:4]):
        r, c = divmod(i, 2)
        x = M + c * (w + gap)
        y = top + r * (h + gap)
        strong = (i == 0)
        slide.add(g.Rect((x, y, w, h),
                         fill=pal["accent_soft"] if strong else pal["surface"],
                         radius=12.0, stroke=pal["line"], stroke_w=1.0))
        F.text(slide, (x + 22.0, y + 18.0, w - 44.0, 26.0),
               item.get("title") or "", pal["accent"] if strong else pal["ink"],
               size=20, weight=700, line_height=1.3, max_lines=1)
        body = item.get("text") or ""
        if body:
            lines, dropped = g.wrap(body, S_MICRO, w - 44.0, 0.0,
                                    max(1, int((h - 60.0) // (S_MICRO * 1.5))))
            ctx["overflow"] += dropped
            F.text(slide, (x + 22.0, y + 50.0, w - 44.0, h - 66.0),
                   "\n".join(lines), pal["muted"], size=16,
                   line_height=1.5, wrap=False)
    xa = axes.get("x")
    ya = axes.get("y")
    if xa:
        F.text(slide, (M, F.BOTTOM + 4.0, CW, 18.0), xa, pal["muted"],
               size=14, align="center", wrap=False)
    if ya:
        F.text(slide, (M, F.BOTTOM + 4.0, 120.0, 18.0), ya, pal["muted"],
               size=14, wrap=False)


# ── 17 image + text split ─────────────────────────────────────────────────

def image_split(slide, spec, pal, ctx):
    _fill(slide, pal["bg"])
    flip = bool(spec.get("flip"))
    img_w = CW * (0.46 if not flip else 0.44)
    txt_w = CW - img_w - 46.0
    top = F.BODY - 30.0
    img_x = M + CW - img_w if flip else M
    txt_x = M if flip else M + img_w + 46.0

    path = spec.get("image")
    if path:
        slide.add(g.Image((img_x, top, img_w, F.BOTTOM - top), path,
                          mode=spec.get("fit") or "cover"))
    else:
        slide.add(g.Rect((img_x, top, img_w, F.BOTTOM - top),
                         fill=pal["surface_alt"], radius=12.0))
        F.text(slide, (img_x, top + (F.BOTTOM - top) / 2.0 - 12.0, img_w, 24.0),
               "图片占位", pal["muted"], size=16, align="center", wrap=False)

    y = F.header(slide, pal, spec.get("title") or "", spec.get("kicker"),
                 None) if spec.get("kicker") else top - 4.0
    y = top - 4.0 if not spec.get("kicker") else y - 30.0
    title = spec.get("title") or ""
    if not spec.get("kicker"):
        th = 40.0 if len(title) <= 18 else 72.0
        F.text(slide, (txt_x, top, txt_w, th), title, pal["ink"], size=32,
               weight=700, line_height=1.3, max_lines=2)
        y = top + th + 14.0
        F.rule(slide, txt_x, y, 46.0, pal["accent"], h=3.0)
        y += 20.0
    body = spec.get("lead") or spec.get("text") or ""
    if body:
        lines, dropped = g.wrap(body, S_BODY, txt_w, 0.0, 6)
        ctx["overflow"] += dropped
        h = max(1, len(lines)) * S_BODY * 1.55
        F.text(slide, (txt_x, y, txt_w, h + 6.0), "\n".join(lines),
               pal["muted"], size=18.67, line_height=1.62, wrap=False)
        y += h + 20.0
    for pt in (_items(spec, limit=4) or [])[:4]:
        if y > F.BOTTOM - 26.0:
            ctx["overflow"] += 1
            break
        F.icon(slide, pt.get("icon") or "check",
               (txt_x, y + 2.0, 16.0, 16.0), pal["accent"], weight=2.4)
        F.text(slide, (txt_x + 26.0, y, txt_w - 26.0, 22.0),
               pt.get("title") or "", pal["ink"], size=17.33, line_height=1.45,
               max_lines=1)
        y += 28.0


# ── 18 closing ────────────────────────────────────────────────────────────

def closing(slide, spec, pal, ctx):
    _fill(slide, pal["dominant"])
    slide.add(g.Polygon([(0, H * 0.55), (W, H * 0.18), (W, H), (0, H)],
                        fill=pal["accent"], opacity=0.14))
    ink = pal["on_dominant"]
    title = spec.get("title") or "谢谢"
    size = 62.0 if len(title) <= 10 else 44.0
    lines, h, dropped = _fit_lines(title, size, CW, 2)
    ctx["overflow"] += dropped
    F.text(slide, (0, 250.0 - h / 2.0, W, h + 8.0), title, ink, size=size,
           weight=700, align="center", line_height=1.2, wrap=False)
    slide.add(g.Rect((W / 2.0 - 40.0, 250.0 + h / 2.0 + 30.0, 80.0, 4.0),
                     fill=pal["accent"]))
    lead = spec.get("lead")
    if lead:
        F.text(slide, (W / 2.0 - 420.0, 250.0 + h / 2.0 + 58.0, 840.0, 60.0),
               lead, pal["accent_soft"], size=21.33, align="center",
               line_height=1.6, max_lines=2)
    meta = spec.get("meta") or []
    if meta:
        F.text(slide, (0, H - 128.0, W, 24.0), " · ".join(str(m) for m in meta),
               ink, size=16.67, align="center", wrap=False, opacity=0.72)


# ── catalog ───────────────────────────────────────────────────────────────

CATALOG = {
    "cover": cover,
    "section": section,
    "agenda": agenda,
    "bullets": bullets,
    "columns": columns,
    "cards": cards,
    "stats": stats,
    "quote": quote,
    "chart": chart,
    "table": table,
    "comparison": comparison,
    "timeline": timeline,
    "process": process,
    "funnel": funnel,
    "pyramid": pyramid,
    "matrix": matrix,
    "image_split": image_split,
    "closing": closing,
}

# Layouts that only make sense once per deck, and ones that need an anchor.
SINGLETON = ("cover", "closing")
NO_FOOTER = ("cover", "section", "quote", "closing")
NON_BODY = ("cover", "section", "quote", "closing")

# Structural requirements a spec must satisfy to use a layout. The planner and
# the validator both read this table, so "what a layout needs" has one home.
NEEDS = {
    "cover": {"title": True},
    "section": {"title": True},
    "agenda": {"items": (2, 6)},
    "bullets": {"items": (2, 6)},
    "columns": {"items": (2, 4)},
    "cards": {"items": (2, 9)},
    "stats": {"items": (2, 4)},
    "quote": {"title": True},
    "chart": {"categories": (2, 12), "series": True},
    "table": {"headers": (2, 8), "rows": (2, 12)},
    "comparison": {"items": (2, 2)},
    "timeline": {"items": (2, 5)},
    "process": {"items": (2, 5)},
    "funnel": {"items": (2, 5)},
    "pyramid": {"items": (2, 4)},
    "matrix": {"items": (2, 4)},
    "image_split": {"title": True},
    "closing": {"title": False},
}


def build(slide, spec, pal, ctx):
    layout = spec.get("layout") or "bullets"
    fn = CATALOG.get(layout)
    if fn is None:
        raise ValueError("unknown layout %r; known: %s"
                         % (layout, ", ".join(sorted(CATALOG))))
    fn(slide, spec, pal, ctx)
    if layout not in NO_FOOTER and ctx.get("footer", True):
        F.footer(slide, pal, ctx,
                 dark=False,
                 note=ctx.get("deck_title"))


def supports(layout):
    return layout in CATALOG
