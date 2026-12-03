"""Quality gates, implemented locally so nothing depends on a private engine.

Four checks the old pipeline made against a proprietary module are re-derived
here from the artefacts themselves:

  * layout variety      -- read back from the spec, not from a builder log
  * icon coverage       -- every icon name must resolve in the vendored set
  * table borders       -- parse the pptx XML and require an explicit outline
  * AIGC label/metadata -- the compliance marker must be present and complete

`run()` assembles a report; the CLI turns a failing report into exit code 1.
"""

import json
import os
import re
import zipfile

try:
    from . import geometry as g
    from . import icons
    from . import layouts
except ImportError:
    import geometry as g
    import icons
    import layouts


COVERAGE_MIN = 0.30

AIGC_REQUIRED_KEYS = ("Label", "ContentProducer", "ProduceID", "ReservedCode1",
                      "ContentPropagator", "PropagateID", "ReservedCode2")
AIGC_LABEL = "内容由AI大模型生成，请仔细甄别"

_SMALL_TEXT = 13.0       # design units; below this a projector can't read it


class Report(object):
    def __init__(self):
        self.checks = []
        self.notes = []
        self.failures = []

    def add(self, name, ok, detail=""):
        self.checks.append((name, bool(ok), detail))
        if not ok:
            self.failures.append("%s: %s" % (name, detail) if detail else name)
        return ok

    def note(self, text):
        self.notes.append(text)

    @property
    def ok(self):
        return not self.failures

    def text(self):
        width = max([len(n) for n, _, _ in self.checks] + [4])
        lines = []
        for name, ok, detail in self.checks:
            lines.append("%s %-*s %s" % ("PASS" if ok else "FAIL",
                                         width, name, detail))
        for note in self.notes:
            lines.append("     %s" % note)
        if self.failures:
            lines.append("")
            lines.append("%d check(s) failed" % len(self.failures))
        return "\n".join(lines)


# ── spec-level gates ──────────────────────────────────────────────────────

def check_spec(doc):
    """Structure, required fields, and the layout-variety contract."""
    rep = Report()
    slides = doc.get("slides") or []
    rep.add("slides present", bool(slides), "%d page(s)" % len(slides))

    problems = []
    try:
        from . import spec as spec_mod
    except ImportError:
        import spec as spec_mod
    problems = spec_mod.validate(doc)
    rep.add("spec valid", not problems, "; ".join(problems[:6]))

    counts = {}
    for slide in slides:
        counts[slide["layout"]] = counts.get(slide["layout"], 0) + 1
    body = {k: v for k, v in counts.items() if k not in layouts.SINGLETON}
    worst = max(body.values()) if body else 0
    n_body = sum(body.values())
    # Allowing a layout 3 times is fine on a long deck; dominating is not.
    limit = max(2, int(round(n_body * 0.4)))
    rep.add("layout variety", worst <= limit,
            "max %d use(s) of one layout across %d body page(s) (limit %d); "
            "used: %s" % (worst, n_body, limit,
                          ", ".join("%s x%d" % (k, v)
                                    for k, v in sorted(counts.items()))))
    rep.add("layout count", len(body) >= min(3, max(1, n_body // 3)),
            "%d distinct body layout(s)" % len(body))

    cover = slides[0]["layout"] if slides else None
    rep.add("opens with cover", cover == "cover", "first page is %r" % cover)
    last = slides[-1]["layout"] if slides else None
    rep.add("closes properly", last == "closing", "last page is %r" % last)
    return rep


def check_icons(doc):
    """Every referenced icon must resolve; unknown names are hard failures."""
    rep = Report()
    used, missing = [], []
    for i, slide in enumerate(doc.get("slides") or []):
        names = []
        if slide.get("icon"):
            names.append(slide["icon"])
        for item in slide.get("items") or []:
            if isinstance(item, dict) and item.get("icon"):
                names.append(item["icon"])
        for name in names:
            used.append(name)
            if not icons.exists(name):
                missing.append("page %d: %r" % (i + 1, name))
    rep.add("icons resolve", not missing, "; ".join(missing[:6]))
    rep.note("icons used: %d distinct of %d available"
             % (len(set(used)), len(icons.available())))
    return rep


def check_density(doc):
    """Text that nobody can read from the back of the room."""
    rep = Report()
    tiny = []
    for i, slide in enumerate(doc.get("slides") or []):
        for item in slide.get("items") or []:
            if not isinstance(item, dict):
                continue
            body = item.get("text") or ""
            if len(body) > 120:
                tiny.append("page %d: item text %d chars" % (i + 1, len(body)))
    rep.add("item text length", not tiny, "; ".join(tiny[:5]))
    return rep


def check_geometry(slides, overflow=0):
    """Post-render: nothing may sit outside the canvas or collide silently."""
    rep = Report()
    outside = []
    small = []
    for i, slide in enumerate(slides):
        for p in slide.prims:
            x, y, w, h = p.box
            if x < -1.0 or y < -1.0 or x + w > g.W + 1.5 or y + h > g.H + 1.5:
                outside.append("page %d: %s at (%.0f,%.0f,%.0f,%.0f)"
                               % (i + 1, p.kind, x, y, w, h))
            if p.kind == "text" and p.size < _SMALL_TEXT:
                small.append("page %d: %.1fpt text %r"
                             % (i + 1, p.size, (p.text or "")[:18]))
    rep.add("inside canvas", not outside, "; ".join(outside[:5]))
    rep.add("text overflow", overflow == 0,
            "%d block(s) dropped lines" % overflow)
    rep.add("readable size", not small,
            "%d run(s) under %.0f design units" % (len(small), _SMALL_TEXT))
    return rep


# ── pptx-level gates ──────────────────────────────────────────────────────

def _slide_xmls(zf):
    names = [n for n in zf.namelist()
             if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    return sorted(names, key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))


def check_pptx(path):
    rep = Report()
    ok = os.path.isfile(path)
    rep.add("pptx exists", ok, path if ok else "missing")
    if not ok:
        return rep
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        rep.add("pptx readable", False, str(exc))
        return rep

    with zf:
        bad = zf.testzip()
        rep.add("zip integrity", bad is None, bad or "%d entries" % len(zf.namelist()))

        slides = _slide_xmls(zf)
        rep.add("slides written", bool(slides), "%d slide xml" % len(slides))

        table_xml = ""
        decorative = 0
        for name in slides:
            xml = zf.read(name).decode("utf-8", "replace")
            table_xml += xml
            decorative += len(re.findall(r'<a:prstDash val="(?:dash|sysDash)"',
                                         xml))
        n_tables = table_xml.count("<a:tbl>")
        if n_tables:
            # A table without explicit cell outlines renders as a loose grid;
            # require real border elements for every cell.
            borders = len(re.findall(r"<a:ln[LRTB]\b", table_xml))
            expect = n_tables * 4
            rep.add("table borders", borders >= expect,
                    "%d border edge(s) for %d table(s), expected >= %d"
                    % (borders, n_tables, expect))
        else:
            rep.add("table borders", True, "no tables on this deck")

        rep.add("aigc metadata", *_aigc_check(zf))
        rep.add("aigc label", *_label_check(zf, slides))
    return rep


def _aigc_check(zf):
    wanted = "docProps/custom.xml"
    if wanted not in zf.namelist():
        return False, "docProps/custom.xml missing"
    xml = zf.read(wanted).decode("utf-8", "replace")
    if 'name="AIGC"' not in xml:
        return False, 'no property named "AIGC"'
    m = re.search(r'name="AIGC".*?<vt:lpwstr>(.*?)</vt:lpwstr>', xml, re.S)
    if not m:
        return False, "AIGC property has no vt:lpwstr value"
    payload = m.group(1)
    payload = (payload.replace("&quot;", '"').replace("&amp;", "&")
               .replace("&lt;", "<").replace("&gt;", ">"))
    try:
        data = json.loads(payload)
    except ValueError as exc:
        return False, "AIGC payload is not JSON: %s" % exc
    missing = [k for k in AIGC_REQUIRED_KEYS if k not in data]
    extra = [k for k in data if k not in AIGC_REQUIRED_KEYS]
    if missing:
        return False, "AIGC missing keys: %s" % ", ".join(missing)
    if extra:
        return False, "AIGC has unexpected keys: %s" % ", ".join(extra)
    if "AIGC" in data:
        return False, "AIGC payload is nested inside an AIGC field"
    if wanted.replace("docProps/custom.xml", "[Content_Types].xml") in zf.namelist():
        ct = zf.read("[Content_Types].xml").decode("utf-8", "replace")
        if "custom.xml" not in ct:
            return False, "custom.xml not registered in [Content_Types].xml"
    rels = "_rels/.rels"
    if rels in zf.namelist():
        body = zf.read(rels).decode("utf-8", "replace")
        if "custom-properties" not in body:
            return False, "_rels/.rels lacks the custom-properties relation"
    return True, "7 keys, flat JSON"


def _label_check(zf, slides):
    if not slides:
        return False, "no slides"
    xml = zf.read(slides[-1]).decode("utf-8", "replace")
    text = "".join(re.findall(r"<a:t>(.*?)</a:t>", xml, re.S))
    text = text.replace("&amp;", "&")
    if AIGC_LABEL in text:
        return True, "label on the last slide"
    return False, "label missing from the last slide"


# ── umbrella ──────────────────────────────────────────────────────────────

def run(doc, slides=None, pptx_path=None, overflow=0, html_path=None):
    rep = Report()
    for part in (check_spec(doc), check_icons(doc), check_density(doc)):
        rep.checks.extend(part.checks)
        rep.notes.extend(part.notes)
        rep.failures.extend(part.failures)
    if slides is not None:
        part = check_geometry(slides, overflow)
        rep.checks.extend(part.checks)
        rep.failures.extend(part.failures)
    if html_path:
        exists = os.path.isfile(html_path)
        rep.add("html written", exists,
                "%d bytes" % os.path.getsize(html_path) if exists else "missing")
        if exists:
            with open(html_path, "r", encoding="utf-8") as fh:
                head = fh.read(400)
            rep.add("html well formed", head.lstrip().startswith("<!DOCTYPE"),
                    head[:40].replace("\n", " "))
    if pptx_path:
        part = check_pptx(pptx_path)
        rep.checks.extend(part.checks)
        rep.failures.extend(part.failures)
    return rep
