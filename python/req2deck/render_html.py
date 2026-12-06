"""Render the same display list to one self-contained HTML file.

Because it walks the identical geometry the PPTX writer uses, the browser
preview is a faithful proof of the deck rather than a separate design. Output
is a single file with no CDN, no web fonts and base64-inlined images, so it
opens anywhere, offline, and prints to PDF at exactly 16:9.
"""

import base64
import html
import math
import os

try:
    from . import geometry
except ImportError:
    import geometry


MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}

FONT_STACK = ('"Microsoft YaHei","PingFang SC","Hiragino Sans GB",'
              '"Noto Sans CJK SC","Source Han Sans SC","Segoe UI",'
              'Calibri,system-ui,-apple-system,sans-serif')


def _esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _num(value):
    """Compact number formatting; keeps the CSS small and readable."""
    if value is None:
        return "0"
    if float(value).is_integer():
        return str(int(value))
    return ("%.3f" % value).rstrip("0").rstrip(".")


def _data_uri(path, limit=8 * 1024 * 1024):
    if not path or not os.path.isfile(path):
        return ""
    ext = os.path.splitext(path)[1].lower()
    mime = MIME.get(ext)
    if not mime or os.path.getsize(path) > limit:
        return ""
    with open(path, "rb") as fh:
        return "data:%s;base64,%s" % (mime, base64.b64encode(fh.read()).decode())


class _Writer(object):
    def __init__(self):
        self.parts = []

    def write(self, text):
        self.parts.append(text)

    def getvalue(self):
        return "".join(self.parts)


def _style(box, extra=""):
    x, y, w, h = box
    return ("left:%s%%;top:%s%%;width:%s%%;height:%s%%%s"
            % (_num(x / geometry.W * 100), _num(y / geometry.H * 100),
               _num(w / geometry.W * 100), _num(h / geometry.H * 100), extra))


def _opacity(p):
    return "" if p.opacity >= 0.999 else "opacity:%s;" % _num(p.opacity)


def _em(value):
    """Design pixels to em, so a slide scales as one unit at any viewport."""
    return "%sem" % _num(float(value) / 16.0)


def _rect(p):
    css = ["background:%s" % (p.fill or "transparent")]
    if p.radius:
        css.append("border-radius:%s" % _em(p.radius))
    if p.stroke and p.stroke_w > 0:
        dash = {"dash": "dashed", "dot": "dotted",
                "longdash": "dashed"}.get(p.dash, "solid")
        css.append("border:%s %s %s" % (_em(p.stroke_w), dash, p.stroke))
        # The border must eat into the box, matching how PPTX draws an outline.
        css.append("box-sizing:border-box")
    return '<div class="a" style="%s;%s;%s"></div>' % (
        _style(p.box), ";".join(css), _opacity(p))


def _ellipse(p):
    css = ["background:%s" % (p.fill or "transparent"), "border-radius:50%"]
    if p.stroke and p.stroke_w > 0:
        dash = {"dash": "dashed", "dot": "dotted"}.get(p.dash, "solid")
        css.append("border:%s %s %s" % (_em(p.stroke_w), dash, p.stroke))
        css.append("box-sizing:border-box")
    return '<div class="a" style="%s;%s;%s"></div>' % (
        _style(p.box), ";".join(css), _opacity(p))


def _polygon(p):
    return _svg(p.points, closed=True, fill=p.fill, stroke=p.stroke,
                stroke_w=p.stroke_w, opacity=p.opacity)


def _polyline(p):
    return _svg(p.points, closed=False, fill=None, stroke=p.stroke,
                stroke_w=p.stroke_w, opacity=p.opacity)


def _svg(points, closed, fill, stroke, stroke_w, opacity):
    """Polylines share one SVG viewBox equal to their own bounds."""
    if not points:
        return ""
    xs = [pt[0] for pt in points]
    ys = [pt[1] for pt in points]
    x0, y0 = min(xs), min(ys)
    w = max(1e-6, max(xs) - x0)
    h = max(1e-6, max(ys) - y0)
    pad = max(1.0, (stroke_w or 0) * 0.75)
    pts = " ".join("%s,%s" % (_num((px - x0) + pad), _num((py - y0) + pad))
                   for px, py in points)
    tag = "polygon" if closed else "polyline"
    attrs = ['points="%s"' % pts, 'fill="%s"' % (fill if closed and fill else "none")]
    if stroke:
        attrs.append('stroke="%s"' % stroke)
        attrs.append('stroke-width="%s"' % _num(stroke_w))
        attrs.append('stroke-linecap="round" stroke-linejoin="round"')
    if opacity < 0.999:
        attrs.append('opacity="%s"' % _num(opacity))
    return ('<svg class="a" viewBox="0 0 %s %s" preserveAspectRatio="none" '
            'style="%s;overflow:visible"><%s %s/></svg>'
            % (_num(w + pad * 2), _num(h + pad * 2),
               _style((x0 - pad, y0 - pad, w + pad * 2, h + pad * 2)),
               tag, " ".join(attrs)))


def _runs_html(p):
    """Span sizes are relative to the block size, since font-size on the block
    already establishes the design-pixel scale."""
    out = []
    for run in p.runs:
        size = float(run.get("size", p.size)) or p.size
        weight = 700 if int(run.get("weight", p.weight)) >= 600 else 400
        css = ["color:%s" % _esc(run.get("color", p.color)),
               "font-size:%sem" % _num(size / p.size),
               "font-weight:%d" % weight]
        if run.get("spacing"):
            css.append("letter-spacing:%sem" % _num(float(run["spacing"]) / size))
        out.append('<span style="%s">%s</span>'
                   % (";".join(css), _esc(run.get("text", ""))))
    return "".join(out)


def _text(p):
    weight = 700 if p.weight >= 600 else 400
    css = ["color:%s" % _esc(p.color),
           "font-size:%s" % _em(p.size),
           "font-weight:%d" % weight,
           "line-height:%s" % _num(p.line_height),
           "text-align:%s" % {"justify": "justify"}.get(p.align, p.align)]
    if p.spacing:
        css.append("letter-spacing:%sem" % _num(p.spacing / p.size))
    if p.italic:
        css.append("font-style:italic")
    if p.opacity < 0.999:
        css.append("opacity:%s" % _num(p.opacity))

    if p.runs:
        body = _runs_html(p)
    else:
        body = _esc(p.text).replace("\n", "<br>")

    # Column flex: horizontal alignment is align-items, vertical is justify-content.
    align_items = {"left": "flex-start", "center": "center",
                   "right": "flex-end", "justify": "stretch"}.get(p.align,
                                                                   "flex-start")
    justify = {"top": "flex-start", "middle": "center",
               "bottom": "flex-end"}.get(p.valign, "flex-start")
    return ('<div class="a t" style="%s;%s;display:flex;flex-direction:column;'
            'align-items:%s;justify-content:%s"><div style="width:100%%">%s</div>'
            '</div>'
            % (_style(p.box), ";".join(css), align_items, justify, body))


def _image(p):
    uri = _data_uri(p.path)
    if not uri:
        return ""
    fit = "cover" if p.mode == "cover" else "contain"
    focus = "%s%% %s%%" % (_num(p.focus[0] * 100), _num(p.focus[1] * 100))
    return ('<div class="a" style="%s;background-image:url(%s);'
            'background-size:%s;background-position:%s;%s"></div>'
            % (_style(p.box), uri, fit, focus, _opacity(p)))


LINE_KINDS = ("line", "line_plain")


def _as_float(value):
    """Coerce a chart value; junk or non-finite input plots as zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def _chart_scale(series):
    """Y range that always contains zero, plus both data extremes.

    Including zero is what makes a negative value visible: the baseline sits
    inside the plot instead of at its floor, so a bar extends below it and a
    point plots below it. A positive-only series collapses to 0..max, which
    keeps the old rendering for the common case.
    """
    values = [_as_float(v) for _, vals in series for v in (vals or [])]
    if not values:
        return 0.0, 1.0
    vmin = min(0.0, min(values))
    vmax = max(0.0, max(values))
    if vmax <= vmin:
        vmax = vmin + 1.0
    return vmin, vmax


def _y_pct(value, vmin, vmax, plot_pct):
    """Value -> position as a percentage down from the plot top.

    At v == vmax the result is 0; at v == vmin it is plot_pct. Because the
    scale contains zero, positive values land above the zero baseline and
    negative values below it.
    """
    return plot_pct * (vmax - value) / (vmax - vmin)


def _gridlines(p, plot_pct):
    """Horizontal gridlines keep the plot readable without a chart library."""
    return ['<div class="cx-grid" style="position:absolute;left:0;right:0;'
            'top:%s;height:1px;background:%s;opacity:.55"></div>'
            % (_num(plot_pct * i / 4.0) + "%", _esc(p.grid_color))
            for i in range(5)]


def _category_labels(p, slot, plot_pct, tick):
    out = []
    for c_idx, label in enumerate(p.categories):
        out.append('<div class="cx-cat" style="position:absolute;left:%s;'
                   'top:%s;width:%s;text-align:center;font-size:%s;'
                   'line-height:1.2;color:%s;overflow:hidden;'
                   'text-overflow:ellipsis;white-space:nowrap">%s</div>'
                   % (_num(c_idx * slot) + "%", _num(plot_pct) + "%",
                      _num(slot) + "%", tick, _esc(p.label_color),
                      _esc(label)))
    return out


def _chart(p):
    """Native CSS/SVG chart: no library, no canvas, prints and scales cleanly.

    Bar/column kinds stay absolutely positioned divs (percentages of the chart
    frame, so they scale with the slide); line kinds become one SVG polyline
    plus point markers per series, matching the native line chart PPTX draws.
    ``chart_type`` therefore means the same thing in both artefacts.
    """
    if p.chart_type in ("pie", "doughnut"):
        return _pie_chart(p, *p.box)

    series = [(str(name), list(vals or [])) for name, vals in (p.series or [])]
    vmin, vmax = _chart_scale(series)
    label_h = 26.0 if p.categories else 0.0
    plot_h = max(20.0, p.box[3] - label_h)
    plot_pct = plot_h / p.box[3] * 100.0
    if p.chart_type in LINE_KINDS:
        return _line_chart(p, series, vmin, vmax, plot_pct, plot_h)
    return _bar_chart(p, series, vmin, vmax, plot_pct)


def _bar_chart(p, series, vmin, vmax, plot_pct):
    """Column/bar family: divs from the zero baseline to the value."""
    n = len(p.categories) or 1
    slot = 100.0 / n
    gap = max(0.0, min(95.0, _as_float(p.gap_width)))
    bar_group = slot * (1.0 - gap / 100.0)
    per_series = len(series) or 1
    bar_w = bar_group / per_series * 0.72
    zero_pct = _y_pct(0.0, vmin, vmax, plot_pct)
    tick = _em(p.font_size)
    # One label line, expressed as a percentage of the chart frame.
    on_pct = max(1.5, 18.0 / p.box[3] * 100.0)

    out = ['<div class="a" style="%s">' % _style(p.box)]
    out.extend(_gridlines(p, plot_pct))
    for s_idx, (name, vals) in enumerate(series):
        color = p.colors[s_idx % len(p.colors)] if p.colors else "#333333"
        for c_idx, value in enumerate(vals):
            v = _as_float(value)
            edge = _y_pct(v, vmin, vmax, plot_pct)
            top = min(edge, zero_pct)
            bh = abs(edge - zero_pct)
            left = (c_idx * slot + (slot - bar_w * per_series) / 2.0
                    + s_idx * bar_w)
            # Round the growing end: the top for positives, the bottom for
            # negatives, so a bar never reads as hanging from its baseline.
            corner = ("%s %s 0 0" % (_em(2), _em(2)) if v >= 0
                      else "0 0 %s %s" % (_em(2), _em(2)))
            out.append('<div class="cx-bar" data-series="%s" data-value="%s" '
                       'style="position:absolute;left:%s;top:%s;width:%s;'
                       'height:%s;background:%s;border-radius:%s"></div>'
                       % (_esc(name), _esc(value), _num(left) + "%",
                          _num(top) + "%", _num(bar_w) + "%", _num(bh) + "%",
                          color, corner))
            if p.show_values:
                label_top = (max(0.0, edge - on_pct) if v >= 0
                             else min(plot_pct - on_pct, edge + on_pct * 0.4))
                out.append('<div class="cx-value" style="position:absolute;'
                           'left:%s;top:%s;width:%s;text-align:center;'
                           'font-size:%s;line-height:1.1;color:%s">%s</div>'
                           % (_num(left) + "%", _num(label_top) + "%",
                              _num(bar_w) + "%", tick, _esc(p.label_color),
                              _esc(value)))
    out.extend(_category_labels(p, slot, plot_pct, tick))
    # The zero baseline, not the plot floor: negatives hang below it.
    out.append('<div class="cx-zero" style="position:absolute;left:0;'
               'right:0;top:%s;height:2px;background:%s"></div>'
               % (_num(zero_pct) + "%", _esc(p.axis_color)))
    out.append("</div>")
    return "".join(out)


def _line_chart(p, series, vmin, vmax, plot_pct, plot_h):
    """Line family: one polyline plus marker circles per series, in SVG.

    The SVG viewBox is the chart box in design units, so points are drawn in
    the same coordinate space as the primitives and scale uniformly with the
    slide. Value/category labels stay HTML for consistent font rendering.
    """
    w, h = p.box[2], p.box[3]
    n = len(p.categories) or 1
    slot = 100.0 / n
    tick = _em(p.font_size)
    on_pct = max(1.5, 18.0 / h * 100.0)
    markers = p.chart_type != "line_plain"
    line_w = max(2.0, float(p.font_size) * 0.16)
    radius = max(3.0, float(p.font_size) * 0.28)
    zero_y = plot_h * (vmax - 0.0) / (vmax - vmin)

    out = ['<div class="a" style="%s;overflow:visible">' % _style(p.box)]
    out.extend(_gridlines(p, plot_pct))
    svg = ['<svg class="cx-plot" viewBox="0 0 %s %s" preserveAspectRatio="none" '
           'style="position:absolute;left:0;top:0;width:100%%;height:100%%;'
           'overflow:visible">' % (_num(w), _num(h))]
    svg.append('<line class="cx-zero" x1="0" y1="%s" x2="%s" y2="%s" '
               'stroke="%s" stroke-width="2"/>'
               % (_num(zero_y), _num(w), _num(zero_y), _esc(p.axis_color)))
    labels = []
    per_series = len(series) or 1
    label_w = slot / per_series
    for s_idx, (name, vals) in enumerate(series):
        color = p.colors[s_idx % len(p.colors)] if p.colors else "#333333"
        pts = []
        for c_idx, value in enumerate(vals):
            v = _as_float(value)
            px = (c_idx + 0.5) * (w / float(n))
            py = _y_pct(v, vmin, vmax, plot_pct) / 100.0 * h
            pts.append((px, py, v))
            if p.show_values:
                left = c_idx * slot + s_idx * label_w
                py_pct = py / h * 100.0
                label_top = (max(0.0, py_pct - on_pct) if v >= 0
                             else min(plot_pct - on_pct,
                                      py_pct + on_pct * 0.4))
                labels.append('<div class="cx-value" style="position:absolute;'
                              'left:%s;top:%s;width:%s;text-align:center;'
                              'font-size:%s;line-height:1.1;color:%s">%s</div>'
                              % (_num(left) + "%", _num(label_top) + "%",
                                 _num(label_w) + "%", tick,
                                 _esc(p.label_color), _esc(value)))
        if pts:
            svg.append('<polyline class="cx-series" data-series="%s" '
                       'data-kind="line" points="%s" fill="none" stroke="%s" '
                       'stroke-width="%s" stroke-linecap="round" '
                       'stroke-linejoin="round"/>'
                       % (_esc(name),
                          " ".join("%s,%s" % (_num(px), _num(py))
                                   for px, py, _ in pts),
                          color, _num(line_w)))
        if markers:
            for px, py, v in pts:
                svg.append('<circle class="cx-point" data-series="%s" '
                           'data-value="%s" cx="%s" cy="%s" r="%s" fill="%s"/>'
                           % (_esc(name), _esc(v), _num(px), _num(py),
                              _num(radius), color))
    svg.append("</svg>")
    out.append("".join(svg))
    out.extend(labels)
    out.extend(_category_labels(p, slot, plot_pct, tick))
    out.append("</div>")
    return "".join(out)


def _pie_chart(p, x, y, w, h):
    series = p.series[0][1] if p.series else []
    total = sum(float(v) for v in series) or 1.0
    stops = []
    acc = 0.0
    for idx, value in enumerate(series):
        start = acc / total * 360.0
        acc += float(value)
        end = acc / total * 360.0
        color = p.colors[idx % len(p.colors)] if p.colors else "#999999"
        stops.append("%s %sdeg %sdeg" % (color, _num(start), _num(end)))
    inner = "58%" if p.chart_type == "doughnut" else "0%"
    return ('<div class="a" style="%s;border-radius:50%%;'
            'background:conic-gradient(%s);'
            '-webkit-mask:radial-gradient(circle,transparent %s,#000 %s);'
            'mask:radial-gradient(circle,transparent %s,#000 %s)"></div>'
            % (_style(p.box), ",".join(stops), inner, inner, inner, inner))


def _table(p):
    n_cols = max([len(p.headers)] + [len(r) for r in p.rows] or [1])
    if p.col_widths:
        total = float(sum(p.col_widths)) or 1.0
        widths = [_num(v / total * 100) + "%" for v in p.col_widths[:n_cols]]
        while len(widths) < n_cols:
            widths.append("auto")
    else:
        widths = ["auto"] * n_cols
    head = "".join(
        '<th style="background:%s;color:%s;font-size:%sem;font-weight:700;'
        'padding:0.5em 0.6em;text-align:left;border:1px solid %s">%s</th>'
        % (_esc(p.header_fill), _esc(p.header_color),
           _num(p.header_size / 16.0), _esc(p.border_color),
           _esc(p.headers[i] if i < len(p.headers) else ""))
        for i in range(n_cols))
    body = []
    for r_idx, row in enumerate(p.rows):
        fill = p.row_fill if r_idx % 2 == 0 else p.alt_fill
        cells = "".join(
            '<td style="background:%s;color:%s;font-size:%sem;'
            'padding:0.5em 0.6em;border:1px solid %s">%s</td>'
            % (_esc(fill), _esc(p.ink), _num(p.font_size / 16.0),
               _esc(p.border_color), _esc(row[i] if i < len(row) else ""))
            for i in range(n_cols))
        body.append("<tr>%s</tr>" % cells)
    colgroup = "".join('<col style="width:%s">' % wid for wid in widths)
    return ('<div class="a" style="%s"><table style="width:100%%;height:100%%;'
            'border-collapse:collapse;table-layout:fixed"><colgroup>%s</colgroup>'
            '<thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
            % (_style(p.box), colgroup, head, "".join(body)))


def _warn_small(slides):
    """A 10% slideshow is 128 design units per line; below ~13 the CJK text
    becomes unreadable on a projector. Flagged at build time, not guessed."""
    return [i + 1 for i, s in enumerate(slides)
            if any(p.kind == "text" and p.size < 13 for p in s.prims)]


CSS = """
*,*::before,*::after{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:#0d1117;color:#e6edf3;font-family:%(font)s;
  -webkit-font-smoothing:antialiased;padding:36px 20px 72px}
.deck{max-width:1280px;margin:0 auto;display:flex;flex-direction:column;gap:28px;
  container-type:inline-size}
.page{position:relative;width:100%%;aspect-ratio:16/9;overflow:hidden;
  border-radius:12px;box-shadow:0 20px 50px rgba(0,0,0,.45);
  font-size:16px;font-size:1.25cqw}
.a{position:absolute;overflow:hidden}
.t{white-space:pre-wrap;word-break:break-word}
.t svg{vertical-align:middle}
.meta{max-width:1280px;margin:0 auto 18px;font-size:13px;color:#8b949e;
  display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
.note{max-width:1280px;margin:26px auto 0;font-size:12px;color:#6e7681;
  line-height:1.7}
@media print{
  body{background:#fff;padding:0;gap:0}
  .meta,.note{display:none}
  .deck{gap:0;max-width:none}
  .page{border-radius:0;box-shadow:none;page-break-after:always;break-after:page}
  @page{size:13.333in 7.5in;margin:0}
}
"""


def render(slides, meta=None, label=None):
    """Return the complete HTML document as a string."""
    meta = meta or {}
    title = meta.get("title") or "Deck"
    out = _Writer()
    out.write("<!DOCTYPE html>\n<html lang=\"%s\">\n<head>\n"
              % _esc(meta.get("lang") or "zh"))
    out.write('<meta charset="utf-8">\n')
    out.write('<meta name="viewport" content="width=device-width,initial-scale=1">\n')
    out.write("<title>%s</title>\n" % _esc(title))
    out.write("<style>%s</style>\n</head>\n<body>\n" % (CSS % {"font": FONT_STACK}))
    out.write('<div class="meta"><span>%s</span><span>%d 页 · 16:9</span></div>\n'
              % (_esc(title), len(slides)))
    out.write('<div class="deck">\n')
    for idx, page in enumerate(slides):
        out.write('<section class="page" data-page="%02d / %02d" '
                  'style="background:%s">\n'
                  % (idx + 1, len(slides), _esc(page.background)))
        for prim in page.prims:
            handler = _HANDLERS.get(prim.kind)
            if handler is None:
                raise ValueError("unsupported primitive %r" % (prim.kind,))
            out.write(handler(prim))
            out.write("\n")
        out.write("</section>\n")
    out.write("</div>\n")
    if label:
        out.write('<div class="note">%s</div>\n' % _esc(label))
    out.write("</body>\n</html>\n")
    return out.getvalue()


_HANDLERS = {
    "rect": _rect,
    "ellipse": _ellipse,
    "polygon": _polygon,
    "polyline": _polyline,
    "text": _text,
    "image": _image,
    "chart": _chart,
    "table": _table,
}


def write(slides, path, meta=None, label=None):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    doc = render(slides, meta=meta, label=label)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)
    return path
