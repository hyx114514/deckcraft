"""Polish a plan: speaker notes always, per-page takeaways when a model helps.

Notes are deterministic: they restate the page in the order it reads, which is
what a presenter needs on screen. Takeaways are a judgement call, so they are
only written by an external command (`plannerCommand`-style) when one is
configured; without it the deck keeps whatever takeaways the outline declared.
"""

import json
import subprocess

try:
    from . import planner
    from . import spec as spec_mod
except ImportError:
    import planner
    import spec_mod


def notes_for(slide):
    """A speaker note built only from the page's own text."""
    parts = []
    lead = slide.get("lead")
    if lead:
        parts.append(str(lead))
    for index, item in enumerate(slide.get("items") or [], 1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        detail = str(item.get("text") or "").strip()
        line = title + ("，" + detail if detail else "")
        if line:
            parts.append("%d) %s" % (index, line))
    table = slide.get("rows")
    if table:
        headers = "、".join(str(h) for h in (slide.get("headers") or []))
        parts.append("表格 %d 行，列为 %s" % (len(table), headers))
    chart = slide.get("series")
    if chart:
        names = "、".join(str(pair[0]) for pair in chart if isinstance(pair, list))
        parts.append("图表：%s，按 %s 分组"
                     % (names or "数据", "、".join(slide.get("categories") or [])))
    takeaway = slide.get("takeaway")
    if takeaway:
        parts.append("结论：" + str(takeaway))
    if not parts:
        return ""
    return "；".join(parts) + "。"


def _prompt(doc):
    pages = []
    for index, slide in enumerate(doc.get("slides") or [], 1):
        pages.append({
            "index": index,
            "layout": slide.get("layout"),
            "title": slide.get("title") or "",
            "lead": slide.get("lead") or "",
            "items": [str((item or {}).get("title") or "")
                      for item in (slide.get("items") or [])
                      if isinstance(item, dict)],
        })
    return (
        "You are editing a slide deck. For each page below, reply with JSON only: "
        '{"slides":[{"index":1,"takeaway":"one sentence, at most 30 characters",'
        '"notes":"two or three sentences a presenter can say"}]}. '
        "Write in the language of the titles. Do not invent numbers.\n\n"
        + json.dumps(pages, ensure_ascii=False, indent=2)
    )


def _ask(command, prompt, timeout):
    argv = planner.command_argv(command)
    try:
        proc = subprocess.run(argv, input=prompt, capture_output=True,
                              text=True, encoding="utf-8", timeout=timeout)
    except FileNotFoundError:
        raise planner.PlanError("polish command not found: %s" % argv[0])
    except subprocess.TimeoutExpired:
        raise planner.PlanError("polish command timed out after %ss" % timeout)
    if proc.returncode != 0:
        raise planner.PlanError("polish command exited %d: %s"
                                % (proc.returncode, (proc.stderr or "").strip()[:300]))
    try:
        return json.loads(planner._strip_fence(proc.stdout))
    except ValueError as exc:
        raise planner.PlanError("polish output is not JSON: %s" % exc)


def polish(doc, command=None, timeout=180, notes=True):
    """Return a copy of `doc` with notes, and takeaways when a command runs."""
    out = json.loads(json.dumps(doc))
    slides = out.get("slides") or []
    if command:
        answer = _ask(command, _prompt(out), timeout)
        entries = answer.get("slides") if isinstance(answer, dict) else None
        for entry in entries or []:
            try:
                index = int(entry.get("index")) - 1
            except (TypeError, ValueError):
                continue
            if not 0 <= index < len(slides):
                continue
            if entry.get("takeaway"):
                slides[index]["takeaway"] = str(entry["takeaway"]).strip()
            if entry.get("notes"):
                slides[index]["notes"] = str(entry["notes"]).strip()
    if notes:
        for slide in slides:
            slide.setdefault("notes", notes_for(slide))
            if not slide["notes"]:
                slide.pop("notes", None)
    return spec_mod.normalize(out)
