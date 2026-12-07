"""Deck assembly: spec in, geometry out, both artefacts written.

This is the only module that knows the whole chain order:

    spec -> layout builders -> display list -> QA -> HTML + PPTX

Keeping the order in one place means the QA report always describes the exact
artefacts that were written, never a stale intermediate.
"""

import os

try:
    from . import geometry as g
    from . import layouts
    from . import motifs
    from . import qa
    from . import render_html
    from . import render_pptx
    from . import spec as spec_mod
except ImportError:
    import geometry as g
    import layouts
    import motifs
    import qa
    import render_html
    import render_pptx
    import spec as spec_mod


class BuildError(RuntimeError):
    pass


def compose(doc):
    """Turn a validated spec into a list of geometry.Slide objects."""
    pal = spec_mod.theme_of(doc)
    meta = doc.get("meta") or {}
    deck_title = meta.get("title") or ""
    slides = doc["slides"]
    total = len(slides)
    out = []
    ctx = {"title": deck_title, "deck_title": deck_title, "total": total,
           "overflow": 0, "footer": True}
    no_footer = set(layouts.NO_FOOTER)
    graphics = str((doc.get("theme") or {}).get("graphics") or "auto").lower()
    graphics_on = graphics not in ("off", "none", "false", "0")
    for i, slide_spec in enumerate(slides):
        ctx["index"] = i + 1
        ctx["footer"] = slide_spec["layout"] not in no_footer
        page = g.Slide(pal["bg"], name="%02d-%s" % (i + 1, slide_spec["layout"]))
        layouts.build(page, slide_spec, pal, ctx)
        if graphics_on and slide_spec.get("graphic") != "none":
            decor = _decorate(page, slide_spec, pal)
            if decor:
                # Behind the content: a page ornament must never sit on text.
                _place_background(page, decor)
        # Text frames that lost characters to their line budget are counted
        # here, where the page number and field are still known.
        for truncated in page.truncations:
            ctx["overflow"] += truncated["dropped"]
        if slide_spec.get("notes"):
            page.notes = str(slide_spec["notes"])
        out.append(page)
    return out, ctx["overflow"]


# Layouts that are already a designed piece of art: a second ornament would
# compete with the cover bands or the closing sweep, so they keep only the rail.
_COVER_LIKE = {"cover", "section", "closing", "quote"}


def _decorate(page, slide_spec, pal):
    """Pick an ornament for the page and place it in whitespace it left free."""
    name = motifs.pick(slide_spec, slide_spec["layout"])
    if not name:
        return []
    out = []
    if slide_spec["layout"] not in _COVER_LIKE:
        box = motifs.free_box(page)
        if box:
            out.extend(motifs.draw(page, name, box, pal, opacity=0.55))
    out.extend(motifs.rail(page, name, pal))
    return out


def _place_background(page, prims):
    """Insert ornaments behind the page content but above full-page fills."""
    page_area = float(g.W * g.H)
    index = 0
    for i, prim in enumerate(page.prims):
        if prim.box[2] * prim.box[3] >= page_area * 0.85:
            index = i + 1
    page.prims[index:index] = prims


def _truncations(slides):
    """Flatten per-slide truncation records into (page, field, dropped, text)."""
    rows = []
    for i, page in enumerate(slides):
        for record in page.truncations:
            rows.append((i + 1, record.get("field") or "", record.get("dropped", 0),
                         record.get("text") or ""))
    return rows


def build(doc, out_dir, stem="deck", html=True, pptx=True, strict=False,
          quiet=False):
    """Compose, render, then QA the artefacts on disk. Returns (paths, report)."""
    problems = spec_mod.validate(doc)
    repairs = []
    if problems:
        if strict:
            raise BuildError("spec invalid:\n  " + "\n  ".join(problems))
        doc, repairs = _repair(doc, problems)

    slides, overflow = compose(doc)
    truncations = _truncations(slides)
    if strict and truncations:
        detail = "; ".join("page %d %r lost %d line(s)"
                           % (page, field, dropped)
                           for page, field, dropped, _ in truncations[:6])
        raise BuildError("strict build refuses to drop text: " + detail)

    os.makedirs(out_dir, exist_ok=True)
    meta = doc.get("meta") or {}
    title = meta.get("title") or stem

    html_path = os.path.join(out_dir, stem + ".html") if html else None
    pptx_path = os.path.join(out_dir, stem + ".pptx") if pptx else None

    if html_path:
        render_html.write(slides, html_path,
                          {"title": title, "lang": meta.get("lang") or "zh"},
                          qa.AIGC_LABEL)
    if pptx_path:
        render_pptx.render(slides, pptx_path, title=title,
                           author=meta.get("author") or "req2deck")

    report = qa.run(doc, slides, pptx_path=pptx_path, overflow=overflow,
                    html_path=html_path)
    used = sorted({(p.name or "").split(":", 1)[1] for slide in slides
                   for p in slide.prims if (p.name or "").startswith("graphic:")})
    if used:
        report.note("graphics used: %s" % ", ".join(used))
    for page, field, dropped, snippet in truncations[:8]:
        report.note("page %d: %r lost %d line(s) of %r"
                    % (page, field, dropped, snippet[:48]))
    for repair in repairs:
        report.note("repair: " + repair)
    return {"html": html_path, "pptx": pptx_path, "stem": stem,
            "repairs": repairs, "spec": doc}, report


def _repair(doc, problems):
    """Best-effort fix for the problems that are cheap and unambiguous.

    Every change is recorded: silently dropping content produced a deck that
    passed the gate while saying something different from the spec.
    """
    slides = doc["slides"]
    repairs = []
    seen = {}
    for i, slide in enumerate(slides):
        page = i + 1
        layout = slide["layout"]
        if layout in layouts.SINGLETON:
            if layout in seen:
                replacement = "closing" if layout == "cover" else "cover"
                repairs.append("page %d: second %r layout changed to %r"
                               % (page, layout, replacement))
                slide["layout"] = replacement
            seen[layout] = True
        needs = layouts.NEEDS.get(slide["layout"]) or {}
        for field, need in needs.items():
            if not isinstance(need, tuple):
                continue
            lo, hi = need
            values = slide.get(field) or []
            if len(values) < lo:
                added = lo - len(values)
                slide[field] = list(values) + [
                    {"title": "待补充"} for _ in range(added)]
                repairs.append("page %d: added %d placeholder %s item(s)"
                               % (page, added, field))
            elif len(values) > hi:
                removed = len(values) - hi
                slide[field] = values[:hi]
                repairs.append("page %d: dropped %d of %d %s item(s) to fit the layout"
                               % (page, removed, len(values), field))
    return doc, repairs


def load_and_build(deck_path, out_dir, stem=None, **kwargs):
    doc = spec_mod.load(deck_path)
    stem = stem or os.path.splitext(os.path.basename(deck_path))[0]
    return build(doc, out_dir, stem=stem, **kwargs)
