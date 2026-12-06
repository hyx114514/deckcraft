"""Render a display list to PPTX with nothing but python-pptx.

Every element the geometry layer emits has a direct native counterpart, so the
output is a real, editable deck: text stays text, shapes stay shapes, charts
stay charts. Nothing is rasterised.
"""

import json
import os
import shutil
import uuid
import zipfile

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

try:
    from . import geometry
except ImportError:
    import geometry


SLIDE_W_IN = 13.333
SLIDE_H_IN = 7.5
EMU_PER_IN = 914400
EMU_PER_PT = 12700

# Design-unit -> EMU scale. The geometry canvas is 1280x720, which maps exactly
# onto 13.333x7.5 inch widescreen.
_EMU_X = SLIDE_W_IN * EMU_PER_IN / geometry.W
_EMU_Y = SLIDE_H_IN * EMU_PER_IN / geometry.H

ALIGN = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER,
         "right": PP_ALIGN.RIGHT, "justify": PP_ALIGN.JUSTIFY}
ANCHOR = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE,
          "bottom": MSO_ANCHOR.BOTTOM}

CHART_TYPES = {
    "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "column_stacked": XL_CHART_TYPE.COLUMN_STACKED,
    "bar": XL_CHART_TYPE.BAR_CLUSTERED,
    "bar_stacked": XL_CHART_TYPE.BAR_STACKED,
    "line": XL_CHART_TYPE.LINE_MARKERS,
    "line_plain": XL_CHART_TYPE.LINE,
    "area": XL_CHART_TYPE.AREA,
    "pie": XL_CHART_TYPE.PIE,
    "doughnut": XL_CHART_TYPE.DOUGHNUT,
    "radar": XL_CHART_TYPE.RADAR,
}


def _emu_x(value):
    return Emu(int(round(value * _EMU_X)))


def _emu_y(value):
    return Emu(int(round(value * _EMU_Y)))


def _rb(color, default=None):
    if not color:
        color = default
    if not color:
        return None
    return RGBColor.from_string(str(color).lstrip("#").upper())


def _no_line(shape):
    shape.line.fill.background()


def _set_alpha(shape, opacity):
    """Apply fill transparency so the HTML and PPTX layers agree."""
    if opacity >= 0.999:
        return
    solid = shape.fill._xPr.find(qn("a:solidFill"))
    if solid is None or not len(solid):
        return
    clr = solid[0]
    alpha = etree.SubElement(clr, qn("a:alpha"))
    alpha.set("val", str(int(round(opacity * 100000))))


# ── primitives ────────────────────────────────────────────────────────────
def _rect(shapes, p):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if p.radius else MSO_SHAPE.RECTANGLE
    shape = shapes.add_shape(shape_type, _emu_x(p.box[0]), _emu_y(p.box[1]),
                             _emu_x(p.box[2]), _emu_y(p.box[3]))
    if p.radius:
        # python-pptx exposes the corner radius as a 0-0.5 fraction of the
        # shorter side.
        shape.adjustments[0] = min(0.5, p.radius / max(1.0, min(p.box[2],
                                                               p.box[3])))
    if p.fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = _rb(p.fill)
        _set_alpha(shape, p.opacity)
    else:
        shape.fill.background()
    if p.stroke and p.stroke_w > 0:
        shape.line.color.rgb = _rb(p.stroke)
        shape.line.width = Pt(p.stroke_w * 0.75)
        if p.dash:
            from pptx.enum.dml import MSO_LINE_DASH_STYLE
            shape.line.dash_style = {
                "dash": MSO_LINE_DASH_STYLE.DASH,
                "dot": MSO_LINE_DASH_STYLE.ROUND_DOT,
                "longdash": MSO_LINE_DASH_STYLE.LONG_DASH,
            }.get(p.dash, MSO_LINE_DASH_STYLE.DASH)
    else:
        _no_line(shape)
    shape.shadow.inherit = False
    if shape.has_text_frame:
        shape.text_frame.text = ""
    return shape


def _ellipse(shapes, p):
    shape = shapes.add_shape(MSO_SHAPE.OVAL, _emu_x(p.box[0]), _emu_y(p.box[1]),
                             _emu_x(p.box[2]), _emu_y(p.box[3]))
    if p.fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = _rb(p.fill)
        _set_alpha(shape, p.opacity)
    else:
        shape.fill.background()
    if p.stroke and p.stroke_w > 0:
        shape.line.color.rgb = _rb(p.stroke)
        shape.line.width = Pt(p.stroke_w * 0.75)
    else:
        _no_line(shape)
    shape.shadow.inherit = False
    return shape


def _polygon(shapes, p):
    fb = shapes.build_freeform(_emu_x(p.points[0][0]), _emu_y(p.points[0][1]),
                               scale=1.0)
    fb.add_line_segments([(_emu_x(x), _emu_y(y)) for x, y in p.points[1:]],
                         close=True)
    shape = fb.convert_to_shape()
    if p.fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = _rb(p.fill)
        _set_alpha(shape, p.opacity)
    else:
        shape.fill.background()
    if p.stroke and p.stroke_w > 0:
        shape.line.color.rgb = _rb(p.stroke)
        shape.line.width = Pt(p.stroke_w * 0.75)
    else:
        _no_line(shape)
    shape.shadow.inherit = False
    return shape


def _polyline(shapes, p):
    if len(p.points) < 2:
        return None
    fb = shapes.build_freeform(_emu_x(p.points[0][0]), _emu_y(p.points[0][1]),
                               scale=1.0)
    fb.add_line_segments([(_emu_x(x), _emu_y(y)) for x, y in p.points[1:]],
                         close=False)
    shape = fb.convert_to_shape()
    shape.fill.background()
    shape.line.color.rgb = _rb(p.stroke, "#000000")
    shape.line.width = Pt(max(0.25, p.stroke_w * 0.75))
    _round_caps(shape)
    shape.shadow.inherit = False
    return shape


def _round_caps(shape):
    """Round cap and join, matching the SVG icon aesthetic."""
    ln = shape.line._get_or_add_ln()
    ln.set("cap", "rnd")
    for tag in ("a:round", "a:bevel", "a:miter"):
        for el in ln.findall(qn(tag)):
            ln.remove(el)
    etree.SubElement(ln, qn("a:round"))


def _text(shapes, p):
    box = shapes.add_textbox(_emu_x(p.box[0]), _emu_y(p.box[1]),
                             _emu_x(max(1.0, p.box[2])),
                             _emu_y(max(1.0, p.box[3])))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = ANCHOR.get(p.valign, MSO_ANCHOR.TOP)
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)

    runs = p.runs
    if runs is None:
        runs = [{"text": p.text, "size": p.size, "weight": p.weight,
                 "color": p.color, "spacing": p.spacing}]
    # Split runs on explicit newlines into paragraphs.
    paragraphs = [[]]
    for run in runs:
        parts = str(run.get("text", "")).split("\n")
        for idx, part in enumerate(parts):
            if idx:
                paragraphs.append([])
            if part:
                paragraphs[-1].append(dict(run, text=part))
    if not any(paragraphs):
        paragraphs = [[{"text": "", "size": p.size, "color": p.color,
                        "weight": p.weight, "spacing": p.spacing}]]

    first = True
    for para_runs in paragraphs:
        para = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        para.alignment = ALIGN.get(p.align, PP_ALIGN.LEFT)
        para.line_spacing = p.line_height
        for run in para_runs:
            r = para.add_run()
            r.text = run.get("text", "")
            font = r.font
            size = run.get("size", p.size)
            font.size = Pt(size * 0.75)         # design px -> pt
            font.bold = int(run.get("weight", p.weight)) >= 600
            font.italic = bool(p.italic)
            font.color.rgb = _rb(run.get("color", p.color), "#000000")
            spacing = run.get("spacing", p.spacing)
            if spacing:
                set_char_spacing(r, spacing * 0.75)
    return box


def set_char_spacing(run, points):
    """Letter-spacing, which python-pptx does not expose as an API."""
    rPr = run._r.get_or_add_rPr()
    rPr.set("spc", str(int(round(points * 100))))


def _image(shapes, p):
    if not p.path or not os.path.isfile(p.path):
        return None
    box = p.box
    if p.mode != "cover":
        # Everything that is not "cover" is "contain" -- exactly the rule
        # render_html applies (background-size:cover vs contain). The picture
        # is scaled to fit the box and centred, leaving the margins empty
        # instead of stretching the aspect ratio.
        box = _contain_box(box, p.path)
    pic = shapes.add_picture(p.path, _emu_x(box[0]), _emu_y(box[1]),
                             _emu_x(box[2]), _emu_y(box[3]))
    if p.mode == "cover":
        _crop_to_fill(pic, p.box, p.path, p.focus)
    return pic


def _image_size(path):
    """Native pixel size of an image, or None when PIL cannot read it."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            iw, ih = im.size
    except Exception:
        return None
    if not iw or not ih:
        return None
    return float(iw), float(ih)


def _contain_box(box, path):
    """Letterbox an image inside `box`, preserving its aspect ratio.

    Mirrors CSS `background-size: contain; background-position: 50% 50%`:
    scale by the limiting dimension, then centre on both axes. Unknown image
    sizes fall back to the plain box, which is the pre-fix behaviour.
    """
    size = _image_size(path)
    x, y, w, h = box
    if size is None or not w or not h:
        return box
    iw, ih = size
    scale = min(w / iw, h / ih)
    nw, nh = iw * scale, ih * scale
    return (x + (w - nw) / 2.0, y + (h - nh) / 2.0, nw, nh)


def _crop_to_fill(pic, box, path, focus):
    """Crop an image so it fills the box without stretching."""
    size = _image_size(path)
    if size is None:
        return
    iw, ih = size
    target = box[2] / box[3] if box[3] else 1.0
    actual = iw / ih
    fx, fy = focus
    if actual > target:
        keep = target / actual
        side = (1.0 - keep)
        left = side * max(0.0, min(1.0, fx))
        pic.crop_left = left
        pic.crop_right = side - left
    elif actual < target:
        keep = actual / target
        side = (1.0 - keep)
        top = side * max(0.0, min(1.0, fy))
        pic.crop_top = top
        pic.crop_bottom = side - top


def _chart(shapes, p):
    data = CategoryChartData()
    data.categories = p.categories
    for name, values in p.series:
        data.add_series(name, [float(v) for v in values])
    chart_type = CHART_TYPES.get(p.chart_type, XL_CHART_TYPE.COLUMN_CLUSTERED)
    gf = shapes.add_chart(chart_type, _emu_x(p.box[0]), _emu_y(p.box[1]),
                          _emu_x(p.box[2]), _emu_y(p.box[3]), data)
    chart = gf.chart
    chart.font.size = Pt(p.font_size * 0.75)
    chart.font.color.rgb = _rb(p.label_color, "#333333")
    chart.has_title = False
    chart.has_legend = bool(p.legend)
    if p.legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
    chart.has_title = False

    is_round = p.chart_type in ("pie", "doughnut")
    if not is_round:
        try:
            val_ax = chart.value_axis
            val_ax.has_major_gridlines = True
            val_ax.major_gridlines.format.line.color.rgb = _rb(p.grid_color,
                                                              "#DDDDDD")
            val_ax.major_gridlines.format.line.width = Pt(0.75)
            val_ax.format.line.color.rgb = _rb(p.axis_color, "#999999")
            val_ax.tick_labels.font.color.rgb = _rb(p.label_color, "#333333")
        except Exception:
            pass
    try:
        cat_ax = chart.category_axis
        cat_ax.format.line.color.rgb = _rb(p.axis_color, "#999999")
        cat_ax.tick_labels.font.color.rgb = _rb(p.label_color, "#333333")
        cat_ax.has_major_gridlines = False
    except Exception:
        pass

    if is_round:
        # Pie/doughnut: colour each point, not each series.
        for idx, color in enumerate(p.colors):
            try:
                pt = chart.series[0].points[idx]
                pt.format.fill.solid()
                pt.format.fill.fore_color.rgb = _rb(color)
                pt.format.line.color.rgb = _rb("#FFFFFF")
                pt.format.line.width = Pt(1.0)
            except Exception:
                pass
    else:
        for idx, series in enumerate(chart.series):
            color = p.colors[idx % len(p.colors)] if p.colors else None
            if not color:
                continue
            try:
                series.format.fill.solid()
                series.format.fill.fore_color.rgb = _rb(color)
            except Exception:
                pass
            try:
                series.format.line.color.rgb = _rb(color)
            except Exception:
                pass
    if p.show_values:
        try:
            chart.plots[0].has_data_labels = True
            labels = chart.plots[0].data_labels
            labels.font.size = Pt(max(8.0, p.font_size * 0.7) * 0.75)
            labels.font.color.rgb = _rb(p.label_color, "#333333")
        except Exception:
            pass
    if p.chart_type in ("column", "column_stacked", "bar", "bar_stacked"):
        try:
            chart.plots[0].gap_width = int(p.gap_width)
        except Exception:
            pass
    return gf


def _table(shapes, p):
    n_rows = len(p.rows) + 1
    n_cols = max([len(p.headers)] + [len(r) for r in p.rows] or [1])
    gf = shapes.add_table(n_rows, n_cols, _emu_x(p.box[0]), _emu_y(p.box[1]),
                          _emu_x(p.box[2]), _emu_y(p.box[3]))
    table = gf.table
    # Kill the default banding so our fills are the only source of colour.
    tbl_pr = table._tbl.tblPr
    tbl_pr.set("bandRow", "0")
    tbl_pr.set("firstRow", "1")

    if p.col_widths:
        total = float(sum(p.col_widths)) or 1.0
        avail = p.box[2]
        for idx, weight in enumerate(p.col_widths[:n_cols]):
            table.columns[idx].width = _emu_x(avail * weight / total)
    row_h = p.box[3] / float(n_rows)
    for row in table.rows:
        row.height = _emu_y(row_h)

    def paint(cell, text, fill, color, size, bold):
        cell.fill.solid()
        cell.fill.fore_color.rgb = _rb(fill, "#FFFFFF")
        cell.margin_left = _emu_x(10)
        cell.margin_right = _emu_x(10)
        cell.margin_top = _emu_y(4)
        cell.margin_bottom = _emu_y(4)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        tf.word_wrap = True
        para = tf.paragraphs[0]
        para.alignment = PP_ALIGN.LEFT
        run = para.add_run()
        run.text = str(text or "")
        run.font.size = Pt(size * 0.75)
        run.font.bold = bold
        run.font.color.rgb = _rb(color, "#22303C")
        _cell_borders(cell, p.border_color)

    for col in range(n_cols):
        text = p.headers[col] if col < len(p.headers) else ""
        paint(table.cell(0, col), text, p.header_fill, p.header_color,
              p.header_size, True)
    for r_idx, row in enumerate(p.rows):
        fill = p.row_fill if r_idx % 2 == 0 else p.alt_fill
        for col in range(n_cols):
            text = row[col] if col < len(row) else ""
            paint(table.cell(r_idx + 1, col), text, fill, p.ink,
                  p.font_size, False)
    return gf


def _cell_borders(cell, color):
    """Explicit borders on every edge; PowerPoint defaults to none."""
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        for old in tcPr.findall(qn(tag)):
            tcPr.remove(old)
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        ln = etree.SubElement(tcPr, qn(tag))
        ln.set("w", str(int(Pt(0.75))))
        ln.set("cap", "flat")
        ln.set("cmpd", "sng")
        ln.set("algn", "ctr")
        solid = etree.SubElement(ln, qn("a:solidFill"))
        clr = etree.SubElement(solid, qn("a:srgbClr"))
        clr.set("val", str(color).lstrip("#").upper())
    # tcPr children must precede any fill element per the schema; python-pptx
    # inserts fill first, so put the borders at the front to stay valid.
    fills = [el for el in tcPr if el.tag in (qn("a:solidFill"), qn("a:noFill"))]
    for el in fills:
        tcPr.remove(el)
        tcPr.append(el)


# ── AIGC marker ───────────────────────────────────────────────────────────
# Regulation requires both a visible label and machine-readable file metadata.
# The metadata must live in docProps/custom.xml as one flat JSON string; python-
# pptx has no API for custom properties, so the package is edited directly.

AIGC_LABEL = "内容由AI大模型生成，请仔细甄别"

# Who made the deck: constant, because this identifies the tool, not the run.
AIGC_PRODUCER = "011191110108700000458B10009"
AIGC_RESERVED_CODE = (
    "56d02f4efb787c4418298afb7fc9b044fe34551dcabcb014"
    "c09c27a6eb665d7a"
)
AIGC_ID_PREFIX = "req2deck_"


def _new_aigc_ids():
    """Fresh generation identifiers: two renders must never share them.

    uuid4 (not a content hash) because the identifier names this generation,
    so even rendering the same deck twice yields distinct, traceable files.
    """
    return (AIGC_ID_PREFIX + uuid.uuid4().hex,
            AIGC_ID_PREFIX + uuid.uuid4().hex)


def _aigc_payload(produce_id=None, propagate_id=None):
    """The flat, exactly-7-key JSON payload qa.AIGC_REQUIRED_KEYS expects."""
    if produce_id is None and propagate_id is None:
        produce_id, propagate_id = _new_aigc_ids()
    elif produce_id is None or propagate_id is None:
        fresh = _new_aigc_ids()
        produce_id = produce_id or fresh[0]
        propagate_id = propagate_id or fresh[1]
    data = {
        "Label": "1",
        "ContentProducer": AIGC_PRODUCER,
        "ProduceID": produce_id,
        "ReservedCode1": AIGC_RESERVED_CODE,
        "ContentPropagator": AIGC_PRODUCER,
        "PropagateID": propagate_id,
        "ReservedCode2": AIGC_RESERVED_CODE,
    }
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _xml_escape(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))

_CUSTOM_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
    'custom-properties" xmlns:vt="http://schemas.openxmlformats.org/'
    'officeDocument/2006/docPropsVTypes">'
    '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" '
    'name="AIGC"><vt:lpwstr>%s</vt:lpwstr></property></Properties>'
)

_CT_ENTRY = ('<Override PartName="/docProps/custom.xml" '
             'ContentType="application/vnd.openxmlformats-officedocument.'
             'custom-properties+xml"/>')

_REL_ENTRY = ('<Relationship Id="rIdAigcCustomProps" '
              'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
              'relationships/custom-properties" Target="docProps/custom.xml"/>')


def write_aigc_metadata(path, produce_id=None, propagate_id=None):
    """Inject docProps/custom.xml and register it in the package.

    When ids are supplied they are reused; otherwise fresh uuid4 ids are
    generated for this write. The other five fields stay constant so the same
    tool identity and reserved codes describe every generation.
    """
    payload = _xml_escape(_aigc_payload(produce_id, propagate_id))
    custom = _CUSTOM_XML % payload
    tmp = path + ".aigc.tmp"

    with zipfile.ZipFile(path, "r") as src:
        items = [(info, src.read(info.filename)) for info in src.infolist()]

    replaced = set()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
        for info, data in items:
            name = info.filename
            if name == "[Content_Types].xml":
                text = data.decode("utf-8")
                if "custom.xml" not in text:
                    text = text.replace("</Types>", _CT_ENTRY + "</Types>")
                data = text.encode("utf-8")
                replaced.add(name)
            elif name == "_rels/.rels":
                text = data.decode("utf-8")
                if "custom-properties" not in text:
                    text = text.replace("</Relationships>",
                                        _REL_ENTRY + "</Relationships>")
                data = text.encode("utf-8")
                replaced.add(name)
            elif name == "docProps/custom.xml":
                continue
            dst.writestr(info, data)
        dst.writestr("docProps/custom.xml", custom)

    os.replace(tmp, path)
    return path


def _append_aigc_label(slide, color):
    """Bottom-of-page compliance text on the final slide."""
    box = (_emu_x(0), _emu_y(geometry.H - 26.0),
           _emu_x(geometry.W), _emu_y(22.0))
    frame = slide.shapes.add_textbox(*box)
    frame.text_frame.word_wrap = False
    para = frame.text_frame.paragraphs[0]
    para.alignment = PP_ALIGN.CENTER
    run = para.add_run()
    run.text = AIGC_LABEL
    run.font.size = Pt(9)
    run.font.color.rgb = _rb(color, "#808080")


# ── slide assembly ────────────────────────────────────────────────────────
def render(slides, path, title="", author="", notes_prefix="",
           label_color=None, produce_id=None, propagate_id=None):
    """Write `slides` (geometry.Slide list) to `path` and return the path.

    `produce_id`/`propagate_id` are optional: callers that log the generation
    identifiers may pass them in; omitted, render generates fresh ones.
    """
    prs = Presentation()
    prs.slide_width = Emu(int(SLIDE_W_IN * EMU_PER_IN))
    prs.slide_height = Emu(int(SLIDE_H_IN * EMU_PER_IN))
    blank = prs.slide_layouts[6]

    for page in slides:
        slide = prs.slides.add_slide(blank)
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = _rb(page.background, "#FFFFFF")
        for prim in page.prims:
            handler = _HANDLERS.get(prim.kind)
            if handler is None:
                raise ValueError("unsupported primitive %r" % (prim.kind,))
            handler(slide.shapes, prim)
        if page.notes:
            slide.notes_slide.notes_text_frame.text = page.notes

    if slides:
        _append_aigc_label(slides and prs.slides[-1],
                           label_color or _dominant_ink(slides[-1]))

    _set_core_properties(prs, title, author)
    tmp = path + ".tmp"
    prs.save(tmp)
    shutil.move(tmp, path)
    write_aigc_metadata(path, produce_id=produce_id,
                        propagate_id=propagate_id)
    return path


def _dominant_ink(slide):
    """Pick a label colour that survives the last slide's background."""
    try:
        from . import theme as _theme
    except ImportError:
        import theme as _theme
    bg = slide.background or "#FFFFFF"
    return _theme.readable(bg, bg, minimum=2.0, dark="#6E7681",
                           light="#B9C0C5")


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


def _set_core_properties(prs, title, author):
    cp = prs.core_properties
    if title:
        cp.title = title
    if author:
        cp.author = author
    cp.last_modified_by = author or ""
    cp.comments = ""
