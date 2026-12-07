"""Command line entry point.

Four verbs, one per stage of the chain:

    plan    requirement -> deck.json (outline parser or an LLM)
    build   deck.json   -> deck.html + deck.pptx (+ QA report)
    qa      re-check the artefacts already on disk
    icons   look up a Lucide name, so a hand-written spec can use one

Exit codes: 0 clean, 1 build or QA failure, 2 bad usage, 3 planning failure.
These are part of the contract the dsh plugin and CI rely on.
"""

import argparse
import json
import os
import sys

try:
    from .build import BuildError, build as build_deck
    from . import icons
    from . import planner
    from . import polish as polish_mod
    from . import qa
    from . import spec as spec_mod
    from . import theme
except ImportError:
    from build import BuildError, build as build_deck
    import icons
    import planner
    import polish as polish_mod
    import qa
    import spec as spec_mod
    import theme


def _force_utf8():
    """Pipes on Windows default to the console codepage, which mangles CJK.

    The plugin and the MCP server both hand us outlines on stdin, so the
    encoding has to be pinned here rather than left to the caller.
    """
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            # errors="replace" matters: a Windows pipe decodes with
            # surrogateescape, and a lone surrogate cannot be written back out
            # as UTF-8, so json.dump would fail on text it just read.
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _emit(payload, as_json, text):
    if as_json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    elif text:
        sys.stdout.write(text)
    return payload


def _read(path):
    if path == "-":
        return sys.stdin.read()
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _apply_style(doc, style_name):
    """Stamp a style onto the spec; return an error message or None."""
    if not style_name:
        return None
    try:
        theme.style(style_name)
    except KeyError as exc:
        return str(exc.args[0] if exc.args else exc)
    doc["theme"] = {"style": style_name}
    return None


def _apply_graphics(doc, value):
    """Turn the themed graphic pack on or off for this deck."""
    if not value:
        return
    th = doc.get("theme")
    if not isinstance(th, dict):
        th = {"preset": th} if th else {}
    th["graphics"] = value
    doc["theme"] = th


def _cmd_plan(args):
    text = _read(args.outline)
    if not text.strip():
        sys.stderr.write("req2deck: input is empty\n")
        return 2

    try:
        if args.command:
            doc = planner.plan_with_command(text, args.command,
                                            deck_title=args.title,
                                            max_repeats=args.max_repeats,
                                            timeout=args.timeout)
        else:
            doc = planner.plan_from_outline(text, deck_title=args.title,
                                            max_repeats=args.max_repeats)
    except planner.PlanError as exc:
        sys.stderr.write("req2deck: planning failed: %s\n" % exc)
        return 3

    style_error = _apply_style(doc, args.style)
    _apply_graphics(doc, args.graphics)
    if style_error:
        sys.stderr.write("req2deck: %s\n" % style_error)
        return 2

    problems = spec_mod.validate(doc)
    for problem in problems:
        sys.stderr.write("req2deck: %s\n" % problem)
    spec_mod.dump(doc, args.out)
    payload = {"specPath": os.path.abspath(args.out), "slides": len(doc["slides"]),
               "title": (doc.get("meta") or {}).get("title") or "",
               "warnings": problems}
    _emit(payload, args.json,
          "" if args.quiet else "planned %d slide(s) -> %s\n"
          % (payload["slides"], args.out))
    return 0


def _cmd_build(args):
    doc = spec_mod.load(args.deck)
    style_error = _apply_style(doc, args.style)
    _apply_graphics(doc, args.graphics)
    if style_error:
        sys.stderr.write("req2deck: %s\n" % style_error)
        return 2
    try:
        paths, report = build_deck(
            doc, args.out_dir, stem=args.stem, html=not args.no_html,
            pptx=not args.no_pptx, strict=args.strict,
            quiet=args.quiet)
    except (BuildError, spec_mod.SpecError) as exc:
        sys.stderr.write("req2deck: %s\n" % exc)
        return 1

    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(report.text() + "\n")

    # When repair changed the deck, keep the exact spec that was rendered next
    # to the artefacts: otherwise the build cannot be reproduced or re-checked.
    repairs = paths.get("repairs") or []
    spec_path = ""
    if repairs:
        spec_path = os.path.join(args.out_dir, args.stem + ".spec.json")
        spec_mod.dump(paths["spec"], spec_path)

    if args.json:
        _emit({"passed": report.ok, "htmlPath": paths.get("html") or "",
               "pptxPath": paths.get("pptx") or "",
               "specPath": spec_path, "repairs": repairs,
               "report": report.text()}, True, "")
    elif not args.quiet:
        sys.stdout.write(report.text() + "\n")
        for kind in ("html", "pptx"):
            path = paths.get(kind)
            if path:
                sys.stdout.write("%-5s %s\n" % (kind, path))
        if spec_path:
            sys.stdout.write("spec  %s\n" % spec_path)
    return 0 if report.ok else 1


def _cmd_qa(args):
    pptx_path = args.pptx or None
    html_path = args.html or None
    if not pptx_path and not html_path:
        sys.stderr.write(
            "req2deck: qa needs at least one artefact; "
            "pass --pptx and/or --html\n")
        return 2
    doc = spec_mod.load(args.deck)
    # Deliberately no compose(): the report must describe the files on disk,
    # not a deck rebuilt from the spec in memory.
    report = qa.run(doc, None, pptx_path=pptx_path, html_path=html_path)
    sys.stdout.write(report.text() + "\n")
    return 0 if report.ok else 1


def _cmd_icons(args):
    names = icons.available()
    if args.query:
        needle = args.query.lower()
        hits = [n for n in names if needle in n][:args.limit]
    else:
        hits = names[:args.limit]
    for name in hits:
        sys.stdout.write(name + "\n")
    if not hits:
        sys.stderr.write("req2deck: no icon matched %r\n" % args.query)
        return 1
    return 0


def _cmd_styles(args):
    rows = theme.catalog()
    if args.json:
        _emit({"styles": rows}, True, "")
        return 0
    if args.quiet:
        for row in rows:
            sys.stdout.write(row["id"] + "\n")
        return 0
    for row in rows:
        sys.stdout.write("%-10s %-5s %-10s %s\n"
                         % (row["id"], row["mode"], row["label"], row["use"]))
    return 0


def _cmd_polish(args):
    doc = spec_mod.load(args.deck)
    try:
        doc = polish_mod.polish(doc, command=args.command, timeout=args.timeout,
                                notes=not args.no_notes)
    except planner.PlanError as exc:
        sys.stderr.write("req2deck: polish failed: %s\n" % exc)
        return 3
    spec_mod.dump(doc, args.out)
    notes = sum(1 for slide in doc["slides"] if slide.get("notes"))
    takeaways = sum(1 for slide in doc["slides"] if slide.get("takeaway"))
    payload = {"specPath": os.path.abspath(args.out),
               "slides": len(doc["slides"]), "notes": notes,
               "takeaways": takeaways}
    _emit(payload, args.json,
          "" if args.quiet else
          "polished %d slide(s): %d notes, %d takeaways -> %s\n"
          % (payload["slides"], notes, takeaways, args.out))
    return 0


def _parser():
    p = argparse.ArgumentParser(
        prog="req2deck",
        description="Turn a requirement into an HTML preview and a PPTX deck.")
    sub = p.add_subparsers(dest="cmd")

    pl = sub.add_parser("plan", help="outline or requirement -> deck.json")
    pl.add_argument("outline", help="markdown/plain text file, or - for stdin")
    pl.add_argument("-o", "--out", default="deck.json")
    pl.add_argument("-t", "--title", default=None)
    pl.add_argument("--command", default=None,
                    help="shell command that prints deck JSON on stdout")
    pl.add_argument("--timeout", type=int, default=180)
    pl.add_argument("--max-repeats", type=int, default=2,
                    dest="max_repeats")
    pl.add_argument("--style", default=None,
                    help="visual style, e.g. business / tech / minimal "
                         "(see `req2deck styles`)")
    pl.add_argument("--graphics", default=None, choices=("auto", "off"),
                    help="topic ornaments: auto (default) or off")
    pl.add_argument("-j", "--json", action="store_true",
                    help="print a JSON summary on stdout instead of prose")
    pl.add_argument("-q", "--quiet", action="store_true")
    pl.set_defaults(func=_cmd_plan)

    bd = sub.add_parser("build", help="deck.json -> html + pptx")
    bd.add_argument("deck")
    bd.add_argument("-o", "--out-dir", default="out", dest="out_dir")
    bd.add_argument("--stem", default="deck")
    bd.add_argument("--no-html", action="store_true")
    bd.add_argument("--no-pptx", action="store_true")
    bd.add_argument("--strict", action="store_true",
                    help="fail instead of repairing an invalid spec")
    bd.add_argument("--report", default=None,
                    help="also write the QA report to this path")
    bd.add_argument("--style", default=None,
                    help="override the spec's visual style "
                         "(see `req2deck styles`)")
    bd.add_argument("--graphics", default=None, choices=("auto", "off"),
                    help="override the spec's ornament setting")
    bd.add_argument("-j", "--json", action="store_true",
                    help="print a JSON summary on stdout instead of prose")
    bd.add_argument("-q", "--quiet", action="store_true")
    bd.set_defaults(func=_cmd_build)

    qp = sub.add_parser("qa", help="re-check existing artefacts")
    qp.add_argument("deck")
    qp.add_argument("--html", default=None)
    qp.add_argument("--pptx", default=None)
    qp.set_defaults(func=_cmd_qa)

    ic = sub.add_parser("icons", help="list or search Lucide icon names")
    ic.add_argument("query", nargs="?", default=None)
    ic.add_argument("-n", "--limit", type=int, default=40)
    ic.set_defaults(func=_cmd_icons)

    st = sub.add_parser("styles", help="list the visual styles a spec can use")
    st.add_argument("-j", "--json", action="store_true",
                    help="print the catalog as JSON")
    st.add_argument("-q", "--quiet", action="store_true",
                    help="print ids only, one per line")
    st.set_defaults(func=_cmd_styles)

    po = sub.add_parser("polish",
                        help="add speaker notes, and takeaways via a model command")
    po.add_argument("deck")
    po.add_argument("-o", "--out", default="deck.polished.json")
    po.add_argument("--command", default=None,
                    help="command that prints polishing JSON on stdout")
    po.add_argument("--timeout", type=int, default=180)
    po.add_argument("--no-notes", action="store_true",
                    help="do not write deterministic speaker notes")
    po.add_argument("-j", "--json", action="store_true")
    po.add_argument("-q", "--quiet", action="store_true")
    po.set_defaults(func=_cmd_polish)
    return p


def main(argv=None):
    _force_utf8()
    parser = _parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    if getattr(args, "no_html", False) and getattr(args, "no_pptx", False):
        sys.stderr.write("req2deck: --no-html and --no-pptx leave nothing to do\n")
        return 2
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        sys.stderr.write("req2deck: %s\n" % exc)
        return 2
    except spec_mod.SpecError as exc:
        sys.stderr.write("req2deck: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
