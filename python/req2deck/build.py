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
    from . import qa
    from . import render_html
    from . import render_pptx
    from . import spec as spec_mod
    from . import theme
except ImportError:
    import geometry as g
    import layouts
    import qa
    import render_html
    import render_pptx
    import spec as spec_mod
    import theme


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
    for i, slide_spec in enumerate(slides):
        ctx["index"] = i + 1
        ctx["footer"] = slide_spec["layout"] not in no_footer
        page = g.Slide(pal["bg"], name="%02d-%s" % (i + 1, slide_spec["layout"]))
        layouts.build(page, slide_spec, pal, ctx)
        if slide_spec.get("notes"):
            page.notes = str(slide_spec["notes"])
        out.append(page)
    return out, ctx["overflow"]


def build(doc, out_dir, stem="deck", html=True, pptx=True, strict=False,
          quiet=False):
    """Compose, render, then QA the artefacts on disk. Returns (paths, report)."""
    problems = spec_mod.validate(doc)
    if problems:
        if strict:
            raise BuildError("spec invalid:\n  " + "\n  ".join(problems))
        doc = _repair(doc, problems)

    slides, overflow = compose(doc)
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
    return {"html": html_path, "pptx": pptx_path, "stem": stem}, report


def _repair(doc, problems):
    """Best-effort fix for the problems that are cheap and unambiguous."""
    slides = doc["slides"]
    for problem in problems:
        if "already used on page" in problem and "once-per-deck" in problem:
            continue
    seen = {}
    for slide in slides:
        layout = slide["layout"]
        if layout in layouts.SINGLETON:
            if layout in seen:
                slide["layout"] = "closing" if layout == "cover" else "cover"
            seen[layout] = True
        needs = layouts.NEEDS.get(slide["layout"]) or {}
        for field, need in needs.items():
            if isinstance(need, tuple):
                lo, hi = need
                values = slide.get(field) or []
                if len(values) < lo:
                    slide[field] = list(values) + [
                        {"title": "待补充"} for _ in range(lo - len(values))]
                elif len(values) > hi:
                    slide[field] = values[:hi]
    return doc


def load_and_build(deck_path, out_dir, stem=None, **kwargs):
    doc = spec_mod.load(deck_path)
    stem = stem or os.path.splitext(os.path.basename(deck_path))[0]
    return build(doc, out_dir, stem=stem, **kwargs)
