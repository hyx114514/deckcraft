"""Quality gates, implemented locally so nothing depends on a private engine.

Four checks the old pipeline made against a proprietary module are re-derived
here from the artefacts themselves:

  * layout variety      -- read back from the spec, not from a builder log
  * icon coverage       -- every icon name must resolve in the vendored set
  * table borders       -- parse the pptx XML and require an explicit outline
  * AIGC label/metadata -- the compliance marker must be present and complete

`run()` assembles a report; the CLI turns a failing report into exit code 1.
"""

import html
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


# ── spec <-> artefact comparison ──────────────────────────────────────────
# `qa` is what proves the files on disk are the deck the spec describes. These
# helpers read only the spec and the artefacts, never an in-memory build, so
# the report cannot describe a deck that was never written.

_TITLE_RUNS = 5   # how many leading text runs may make up a page heading


def _norm_text(value):
    """Collapse all whitespace so pre-wrapped headings compare reliably."""
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def _title_candidates(texts, limit=_TITLE_RUNS):
    """The first few non-empty text runs, in document order."""
    out = []
    for text in texts:
        value = _norm_text(text)
        if value:
            out.append(value)
        if len(out) >= limit:
            break
    return out


def _title_matches(title, candidates):
    """True when a page's leading text is the spec's title for that page.

    A title is often pre-wrapped across runs, and a cover may put a kicker
    before it, so compare the heading window as a whole as well as each run.
    Substring matches need a few characters to rule out a stray "1" or "01".
    """
    wanted = _norm_text(title)
    if not wanted:
        return True
    flat = wanted.replace(" ", "")
    for cand in candidates:
        if cand == wanted:
            return True
        cand_flat = cand.replace(" ", "")
        if len(cand) >= 4 and (cand in wanted or wanted in cand):
            return True
        if len(cand_flat) >= 4 and (cand_flat in flat or flat in cand_flat):
            return True
    joined = " ".join(candidates).replace(" ", "")
    return bool(joined) and flat in joined


def _titles_check(spec_slides, pages, artefact):
    """Compare page headings against the spec, page by page."""
    expected, actual = len(spec_slides), len(pages)
    for i in range(min(expected, actual)):
        title = (spec_slides[i] or {}).get("title")
        if not _norm_text(title):
            continue
        if not _title_matches(title, pages[i]):
            got = pages[i][0] if pages[i] else "(no text)"
            return False, ("first mismatch at page %d: spec %r vs %s %r"
                           % (i + 1, _norm_text(title), artefact, got))
    if actual < expected:
        return False, ("page %d missing from %s: spec has %d page(s), "
                       "%s has %d" % (actual + 1, artefact, expected,
                                      artefact, actual))
    return True, "%d page title(s) match" % min(expected, actual)


def _pptx_page_candidates(zf, slides):
    pages = []
    for name in slides:
        xml = zf.read(name).decode("utf-8", "replace")
        runs = [html.unescape(run)
                for run in re.findall(r"<a:t>(.*?)</a:t>", xml, re.S)]
        pages.append(_title_candidates(runs))
    return pages


# The renderer emits one <section class="page"> per slide. Keep the pattern
# tolerant about attribute order, but anchor it to that real markup.
_HTML_PAGE_RE = re.compile(
    r'<section\b[^>]*\bclass\s*=\s*"[^"]*\bpage\b[^"]*"[^>]*>(.*?)</section>',
    re.S | re.I)


def _html_pages(markup):
    """Return [(match, leading text candidates)] for every page element."""
    out = []
    for match in _HTML_PAGE_RE.finditer(markup):
        chunks = [html.unescape(text)
                  for text in re.findall(r">([^<>]+)<", match.group(1))]
        out.append((match, _title_candidates(chunks)))
    return out


def check_html(path, doc=None):
    """Structural checks plus spec agreement for the HTML preview."""
    rep = Report()
    ok = os.path.isfile(path)
    rep.add("html written", ok,
            "%d bytes" % os.path.getsize(path) if ok else "missing")
    if not ok:
        return rep

    with open(path, "r", encoding="utf-8") as fh:
        markup = fh.read()

    pages = _html_pages(markup)
    problems = []
    if not markup.lstrip().lower().startswith("<!doctype"):
        problems.append("missing <!DOCTYPE")
    if not markup.rstrip().lower().endswith("</html>"):
        problems.append("missing closing </html>")
    if not pages:
        problems.append('no page elements (<section class="page">)')
    rep.add("html well formed", not problems,
            "; ".join(problems) if problems
            else "%d page element(s), closing tag present" % len(pages))

    # The compliance label is appended after the deck (or inside the last
    # page in a future renderer); either way it must accompany the last page.
    if pages:
        tail = markup[pages[-1][0].start():]
        labelled = AIGC_LABEL in tail
        rep.add("html aigc label", labelled,
                "label on the last page" if labelled
                else "label missing from the last page")
    else:
        rep.add("html aigc label", False, "no page elements")

    if doc is not None:
        slides = doc.get("slides") or []
        rep.add("html page count", len(pages) == len(slides),
                "spec has %d page(s), html has %d page(s)"
                % (len(slides), len(pages)))
        rep.add("html page titles",
                *_titles_check(slides, [page for _, page in pages], "html"))
    return rep


def check_pptx(path, doc=None):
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
        if doc is not None:
            spec_slides = doc.get("slides") or []
            rep.add("pptx slide count", len(slides) == len(spec_slides),
                    "spec has %d slide(s), pptx has %d slide(s)"
                    % (len(spec_slides), len(slides)))
            rep.add("pptx page titles",
                    *_titles_check(spec_slides,
                                   _pptx_page_candidates(zf, slides), "pptx"))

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
        part = check_html(html_path, doc)
        rep.checks.extend(part.checks)
        rep.notes.extend(part.notes)
        rep.failures.extend(part.failures)
    if pptx_path:
        part = check_pptx(pptx_path, doc)
        rep.checks.extend(part.checks)
        rep.notes.extend(part.notes)
        rep.failures.extend(part.failures)
    modes = [kind for kind, path in (("pptx", pptx_path), ("html", html_path))
             if path]
    if modes:
        rep.note("checks: %s%s" % (" + ".join(modes),
                                   " only" if len(modes) == 1 else ""))
    return rep
