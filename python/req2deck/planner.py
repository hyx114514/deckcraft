"""Planner: outline or prose in, validated deck spec out.

Two paths. `plan_from_outline` is deterministic and offline: it recognises
markers in a Markdown-ish outline and picks a layout for each page. `plan_with_*`
hands the same job to a model or any external command, then repairs the answer
through the same normaliser and validator.

The layout-variety rule lives here, not in the renderer: a layout is used at
most `max_repeats` times, and when the preferred layout is exhausted the
candidate list degrades in a fixed order instead of silently repeating.
"""

import json
import os
import re
import shlex
import subprocess

try:
    from . import layouts
    from . import spec as spec_mod
    from . import icons
except ImportError:
    import layouts
    import spec_mod
    import icons


class PlanError(RuntimeError):
    pass


def command_argv(command):
    """Split a configured planner command into an argv list.

    A shell string is a convenience for the profile file, but handing the whole
    string to ``subprocess.run`` only works on Windows: on POSIX the first word
    would be treated as the executable path. Split it the same way a shell
    would, on every platform, so ``my-llm --model x`` names a real program.
    """
    if isinstance(command, (list, tuple)):
        argv = [str(part) for part in command]
    else:
        # posix=False on Windows keeps backslashes in paths such as
        # C:\Python\python.exe; a POSIX split would eat them.
        argv = shlex.split(str(command), posix=(os.name != "nt"))
        if os.name == "nt":
            argv = [part[1:-1] if len(part) > 1 and part[0] == part[-1] == '"'
                    else part for part in argv]
    if not argv:
        raise PlanError("planner command is empty")
    return argv


# ── icon hints ────────────────────────────────────────────────────────────
# Every value must exist in the vendored Lucide set; icons.ALIASES covers the
# legacy names so old outlines keep working without a silent drop.

_ICON_HINTS = [
    (("战略", "strategy", "vision", "愿景", "目标", "goal"), "target"),
    (("增长", "growth", "提升", "grow", "trend"), "trending-up"),
    (("下降", "decline", "下滑", "loss"), "trending-down"),
    (("用户", "客户", "customer", "user", "用户群"), "users"),
    (("数据", "data", "分析", "analytic", "insight"), "chart-line"),
    (("市场", "market", "份额", "share"), "pie-chart"),
    (("产品", "product", "功能", "feature"), "package"),
    (("技术", "tech", "架构", "platform", "平台"), "cpu"),
    (("研发", "research", "实验", "lab"), "flask-conical"),
    (("团队", "team", "组织", "people", "人才"), "users-round"),
    (("流程", "process", "步骤", "step", "工作流"), "workflow"),
    (("时间", "时间表", "timeline", "季度", "roadmap"), "calendar-clock"),
    (("成本", "cost", "预算", "budget", "价格"), "wallet"),
    (("风险", "risk", "问题", "issue", "挑战"), "triangle-alert"),
    (("安全", "security", "合规", "compliance"), "shield-check"),
    (("效率", "efficiency", "性能", "performance", "速度"), "gauge"),
    (("沟通", "communication", "协作", "collab"), "messages-square"),
    (("创新", "innovation", "创意", "idea"), "lightbulb"),
    (("质量", "quality", "标准", "standard"), "badge-check"),
    (("全球", "global", "国际", "world"), "globe"),
    (("渠道", "channel", "销售", "sales"), "store"),
    (("供应链", "supply", "物流", "logistics"), "truck"),
    (("财务", "finance", "收入", "revenue"), "banknote"),
    (("品牌", "brand", "营销", "marketing"), "megaphone"),
    (("教育", "training", "培训"), "graduation-cap"),
    (("医疗", "health", "健康"), "heart-pulse"),
    (("环境", "sustain", "可持续", "green"), "leaf"),
    (("服务", "service", "支持", "support"), "life-buoy"),
    (("文档", "document", "报告", "report"), "file-text"),
    (("合作", "partner", "生态", "ecosystem"), "handshake"),
    (("方案", "plan", "策略", "tactic"), "clipboard-list"),
    (("成果", "result", "业绩", "outcome"), "trophy"),
    (("里程碑", "milestone", "阶段"), "flag"),
    (("入口", "gateway", "通道"), "door-open"),
    (("云", "cloud", "saas"), "cloud"),
    (("AI", "智能", "算法", "model"), "sparkles"),
]

_FALLBACK_ICONS = ["circle-dot", "square", "diamond", "hexagon", "triangle",
                   "circle", "square-dashed", "octagon"]

_GHOSTS = ("chart-bar", "chart-area", "chart-pie", "lightning", "rocket",
           "idea", "growth", "speed", "gear", "flag-2", "star")


def _ensure_icon(name):
    """Return a name that definitely exists; aliases first, then a fallback."""
    if not name:
        return _FALLBACK_ICONS[0]
    try:
        return icons.resolve(name)
    except icons.IconError:
        return _FALLBACK_ICONS[0]


def pick_icon(text, index=0):
    low = str(text or "").lower()
    for keys, icon in _ICON_HINTS:
        for key in keys:
            if key.lower() in low:
                return _ensure_icon(icon)
    return _FALLBACK_ICONS[index % len(_FALLBACK_ICONS)]


# ── outline parsing ───────────────────────────────────────────────────────

_H1 = re.compile(r"^#\s+(.*)$")
_H2 = re.compile(r"^##\s+(.*)$")
_H3 = re.compile(r"^###\s+(.*)$")
_BULLET = re.compile(r"^\s*[-*+•]\s+(.*)$")
_NUM = re.compile(r"^\s*(\d+)[.)、]\s+(.*)$")
_KV = re.compile(r"^([^:：]{1,18})[:：]\s*(.+)$")

_MARK = {
    "cover": ("封面", "cover", "标题页", "title slide"),
    "agenda": ("目录", "agenda", "contents", "内容概要", "大纲"),
    "section": ("章节", "section", "part", "第一部分", "第1部分"),
    "quote": ("引言", "quote", "语录", "名言", "引用"),
    "closing": ("谢谢", "thank", "结束", "closing", "q&a", "问答"),
    "stats": ("数据亮点", "关键指标", "kpi", "metrics", "数字"),
    "timeline": ("时间线", "timeline", "里程碑", "roadmap", "路线图",
                 "节奏", "阶段", "季度", "排期"),
    "process": ("流程", "process", "步骤流程", "flow", "工作流"),
    "funnel": ("漏斗", "funnel", "转化"),
    "pyramid": ("金字塔", "pyramid", "层级", "hierarchy"),
    "comparison": ("对比", "comparison", "versus", "vs", "差异"),
    "matrix": ("矩阵", "matrix", "四象限", "quadrant", "swot"),
    "table": ("表格", "table"),
    "chart": ("图表", "chart", "趋势", "trend"),
    "cards": ("卡片", "cards", "要点", "highlights"),
    "columns": ("并列", "columns", "三栏", "四栏"),
    "image_split": ("图文", "image", "配图"),
}


def _mark_layout(title):
    low = str(title or "").lower()
    for layout, marks in _MARK.items():
        for mark in marks:
            if mark in low:
                return layout
    return None


def parse_outline(text):
    """Split a Markdown-ish outline into sections of (title, blocks)."""
    sections = []
    current = None
    lines = str(text or "").splitlines()
    index = 0
    while index < len(lines):
        raw = lines[index]
        index += 1
        line = raw.rstrip()
        if not line.strip():
            continue
        m1, m2 = _H1.match(line), _H2.match(line)
        if m2:
            current = {"title": m2.group(1).strip(), "blocks": []}
            sections.append(current)
            continue
        if m1:
            current = {"title": m1.group(1).strip(), "blocks": [],
                       "is_root": True}
            sections.append(current)
            continue
        if current is None:
            current = {"title": line.strip(), "blocks": [], "is_root": True}
            sections.append(current)
            continue
        if line.lstrip().startswith("|") and line.count("|") >= 2:
            rows, index = _read_table(lines, index - 1)
            if rows:
                current["blocks"].append(("table", rows))
                continue
        m3 = _H3.match(line)
        if m3:
            current["blocks"].append(("sub", m3.group(1).strip()))
            continue
        mb = _BULLET.match(line)
        if mb:
            current["blocks"].append(("bullet", mb.group(1).strip()))
            continue
        mn = _NUM.match(line)
        if mn:
            current["blocks"].append(("bullet", mn.group(2).strip()))
            continue
        mtk = _TAKEAWAY.match(line.strip())
        if mtk:
            current["blocks"].append(("takeaway", mtk.group(1).strip()))
            continue
        mkv = _KV.match(line.strip())
        if mkv and len(mkv.group(2)) < 90:
            current["blocks"].append(("kv", (mkv.group(1).strip(),
                                             mkv.group(2).strip())))
            continue
        current["blocks"].append(("para", line.strip()))
    return [s for s in sections if s["blocks"] or s.get("is_root")]


_TEMPORAL = re.compile(
    r"(第[一二三四五六七八九十\d]+[季度年月周天日]|"
    r"[Qq][1-4]|"
    r"\d{4}\s*年|"
    r"[上中下]半年|"
    r"阶段\s*[一二三四五六七八九十\d]+|"
    r"Phase\s*\d+|"
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))")


_NUMBER = re.compile(r"^[+-]?\d+(?:[.,]\d+)?\s*(?:%|亿|万|倍|pt|个百分点|元|美元)?")


def _cell_number(value):
    """Parse a numeric table cell, ignoring decoration like '%' or '亿'."""
    text = str(value or "").strip().replace(",", "")
    match = _NUMBER.match(text)
    if not match:
        return None
    token = match.group(0).strip()
    number = re.match(r"[+-]?\d+(?:\.\d+)?", token.replace(",", ""))
    if not number:
        return None
    try:
        return float(number.group(0))
    except ValueError:
        return None


def chart_from_table(table, max_columns=3):
    """Build a chart slide from the first numeric column of a parsed table.

    One column keeps the axis honest: 营收 and 增速 share neither scale nor
    unit, and two bars per category would imply a comparison that is not there.
    """
    headers = table.get("headers") or []
    rows = table.get("rows") or []
    if len(rows) < 2 or len(headers) < 2:
        return None
    categories = [str(row[0]) for row in rows if row]
    if len(categories) < 2:
        return None
    for column in range(1, min(len(headers), max_columns + 1)):
        values = [_cell_number(row[column]) if column < len(row) else None
                  for row in rows]
        if any(value is None for value in values):
            continue
        return {"chart_type": "column", "categories": categories,
                "series": [[str(headers[column]), values]]}
    return None


_TAKEAWAY = re.compile(r"^(?:→|->|=>|结论[:：]|小结[:：]|注[:：]|takeaway[:：])\s*(.+)$",
                       re.IGNORECASE)

_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _split_row(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _read_table(lines, start):
    """Read a GitHub-flavoured markdown table; return (table, next index)."""
    block = []
    i = start
    while i < len(lines) and lines[i].lstrip().startswith("|"):
        block.append(lines[i])
        i += 1
    if len(block) < 2:
        return None, max(start + 1, i)
    header = _split_row(block[0])
    body_at = 1
    if len(block) > 1 and _TABLE_RULE.match(block[1]) and "-" in block[1]:
        body_at = 2
    rows = []
    for line in block[body_at:]:
        cells = _split_row(line)
        if not any(cells):
            continue
        cells = (cells + [""] * len(header))[:len(header)]
        rows.append(cells)
    if not header or not rows:
        return None, i
    return {"headers": header[:8], "rows": rows[:12]}, i


def _split_bullet(text):
    """Split one bullet into a headline and a supporting clause.

    "- 营收 4.2 亿，同比 +18%" becomes title "营收 4.2 亿" plus the note
    "同比 +18%", which gives a bullets page a second line of content without
    inventing anything: both halves are the user's own words.
    """
    text = str(text or "").strip()
    if not text:
        return text, ""
    for sep in ("：", ":", "，", ",", "；", ";"):
        cut = text.find(sep)
        if cut < 3:
            continue
        head, tail = text[:cut].strip(), text[cut + 1:].strip()
        if 2 <= len(head) <= 30 and len(tail) >= 4:
            return head, tail
    return text, ""



def _looks_temporal(value):
    """True when the token reads as a point in time rather than an action."""
    return bool(_TEMPORAL.search(str(value or "")))


def _numbered(items):
    """Pull '12%'/'3000万' style metrics out of a bullet list."""
    out = []
    for key, value in items:
        if key != "bullet":
            continue
        m = re.match(r"^([\d.,]+\s*[%‰万亿倍kKmMbB\+]*"
                     r"|[¥$€]\s*[\d.,]+\s*[万亿倍kKmMbB]*)"
                     r"\s*[:：\-–—]?\s*(.+)$", value)
        if m:
            out.append({"value": m.group(1).strip(), "title": m.group(2).strip()})
        else:
            out.append(value)
    return out


# ── deterministic planning ────────────────────────────────────────────────

_MAX_REPEATS_BODY = 2


class _Picker(object):
    """Chooses layouts while enforcing per-layout uniqueness."""

    def __init__(self, total, max_repeats):
        self.total = total
        self.max_repeats = max(1, max_repeats)
        self.used = {}

    def take(self, candidates):
        for layout in candidates:
            if layout in layouts.SINGLETON:
                if self.used.get(layout):
                    continue
                self.used[layout] = 1
                return layout
            if self.used.get(layout, 0) < self.max_repeats:
                self.used[layout] = self.used.get(layout, 0) + 1
                return layout
        # Everything is exhausted: fall back to the least-used known layout so
        # the deck still builds instead of failing outright.
        ranked = sorted(layouts.CATALOG, key=lambda k: (
            k in layouts.SINGLETON, self.used.get(k, 0)))
        layout = ranked[0]
        self.used[layout] = self.used.get(layout, 0) + 1
        return layout


def _best_body_layout(section, picker):
    blocks = section["blocks"]
    bullets = [v for k, v in blocks if k == "bullet"]
    kvs = [v for k, v in blocks if k == "kv"]
    paras = [v for k, v in blocks if k == "para"]
    subs = [v for k, v in blocks if k == "sub"]
    marked = _mark_layout(section["title"])
    n = len(bullets) or len(kvs)

    if marked:
        return marked

    if kvs and len(kvs) >= 2 and len(kvs) != n:
        return picker.take(["comparison", "columns", "cards", "bullets"])

        metrics = _numbered([("bullet", b) for b in bullets])
        with_value = [m for m in metrics if isinstance(m, dict)]
        if len(with_value) >= 2 and len(with_value) >= len(bullets) * 0.6:
            return picker.take(["stats", "cards", "columns", "bullets"])
    if len(bullets) >= 5:
        return picker.take(["cards", "columns", "bullets", "bullets"])
    if len(bullets) == 4:
        return picker.take(["cards", "columns", "bullets", "bullets"])
    if len(bullets) == 3:
        return picker.take(["columns", "cards", "bullets", "bullets"])
    if len(bullets) in (1, 2):
        return picker.take(["bullets", "cards", "columns"])
    if subs:
        return picker.take(["cards", "columns", "bullets"])
    if paras:
        return picker.take(["bullets", "cards", "columns"])
    return picker.take(["bullets", "columns", "cards"])


def plan_from_outline(text, deck_title=None, max_repeats=_MAX_REPEATS_BODY):
    sections = parse_outline(text)
    if not sections:
        raise PlanError("outline is empty")

    first = sections[0]
    title = deck_title or first["title"]
    lead_bits = [v for k, v in first["blocks"] if k == "para"]
    lead = lead_bits[0] if lead_bits else None
    body = sections[1:] if len(sections) > 1 else []
    has_closing = any(_mark_layout(s["title"]) == "closing" for s in body)

    picker = _Picker(len(body), max_repeats)
    slides = [{"layout": "cover", "title": title, "lead": lead,
               "kicker": first["title"] if deck_title else None}]

    section_no = 0
    chart_budget = 2
    for idx, sec in enumerate(body):
        layout = _mark_layout(sec["title"]) or _best_body_layout(sec, picker)
        has_table = any(k == "table" for k, _ in sec["blocks"])
        has_kv = any(k == "kv" for k, _ in sec["blocks"])
        plain = not any(k in ("bullet", "sub", "para") for k, _ in sec["blocks"])
        if not _mark_layout(sec["title"]) and (has_table or (has_kv and plain)):
            layout = "table"
        bullets = [v for k, v in sec["blocks"] if k == "bullet"]
        kvs = [v for k, v in sec["blocks"] if k == "kv"]
        paras = [v for k, v in sec["blocks"] if k == "para"]
        subs = [v for k, v in sec["blocks"] if k == "sub"]
        takeaways = [v for k, v in sec["blocks"] if k == "takeaway"]
        tables = [v for k, v in sec["blocks"] if k == "table"]

        slide = {"layout": layout, "title": sec["title"]}
        if layout == "section":
            section_no += 1
            slide["index"] = section_no
            slide["lead"] = paras[0] if paras else None
        elif layout in ("cover", "quote", "closing"):
            slide["lead"] = paras[0] if paras else (bullets[0] if bullets else None)
        elif layout == "agenda":
            slide["items"] = bullets or subs
        elif layout == "stats":
            stats = []
            for bullet in bullets:
                head, tail = _split_bullet(bullet)
                numbered = _numbered([("bullet", head)])[0]
                if isinstance(numbered, dict):
                    item = {"value": numbered["value"], "title": numbered["title"]}
                    if tail:
                        item["text"] = tail
                    stats.append(item)
            slide["items"] = stats[:4]
        elif layout == "comparison":
            slide["items"] = [{"title": k, "text": v,
                               "points": bullets} for k, v in kvs[:2]]
            if not slide["items"]:
                slide["items"] = bullets[:2]
        elif layout in ("timeline", "process", "funnel", "pyramid"):
            entries = []
            for b in bullets:
                m = re.match(r"^(\S{1,10})[\s:：\-–—]+(.+)$", b)
                if m:
                    head, tail = m.group(1).strip(), m.group(2).strip()
                    # "立项 第1季度" names the step first; the axis wants the
                    # time on the marker and the step in the card.
                    if _looks_temporal(tail) and not _looks_temporal(head):
                        head, tail = tail, head
                    entries.append({"kicker": head, "title": tail})
                else:
                    entries.append({"title": b})
            slide["items"] = entries or [{"title": s} for s in subs][:5]
        elif layout == "table":
            slide["items"] = []
            if tables:
                slide["headers"] = tables[0]["headers"]
                slide["rows"] = tables[0]["rows"]
            elif kvs:
                # A run of "key: value" lines is a two-column table, not a
                # single-column list of values.
                slide["headers"] = ["项目", "内容"]
                slide["rows"] = [[k, v] for k, v in kvs][:10]
            else:
                slide["headers"] = [k for k, _ in kvs][:6]
                slide["rows"] = [[v] for _, v in kvs][:10]
        else:
            text_bits = []
            for bullet in bullets:
                head, tail = _split_bullet(bullet)
                text_bits.append({"title": head, "text": tail})
            # A heading with three ### cards and three bullets reads best when
            # the cards take the sub-headings and the bullets become their
            # supporting line, instead of the bullets disappearing.
            if subs and len(subs) == len(text_bits) and 2 <= len(subs) <= 6:
                paired = []
                for sub, item in zip(subs, text_bits):
                    detail = item["text"]
                    if detail:
                        detail = (item["title"] + "，" + detail) if item["title"] else detail
                    paired.append({"title": sub, "text": detail or item["title"]})
                text_bits = paired
            elif subs and layout in ("cards", "columns", "bullets"):
                text_bits = [{"title": s} for s in subs[:6]] or text_bits
            if not text_bits:
                text_bits = [{"title": p} for p in paras[:6]]
            slide["items"] = text_bits
        if takeaways:
            slide["takeaway"] = takeaways[0]
        if layout in ("cards", "columns", "bullets") and slide.get("items"):
            for i, item in enumerate(slide["items"]):
                if isinstance(item, dict) and "icon" not in item:
                    item["icon"] = pick_icon(item.get("title"), i)
        if paras and layout not in ("section", "quote", "cover", "closing"):
            slide.setdefault("lead", paras[0] if len(paras[0]) < 110 else None)
        slides.append(slide)
        if layout == "table" and tables and chart_budget > 0:
            chart = chart_from_table(tables[0])
            if chart:
                slides.append(dict(chart, layout="chart",
                                   title="%s · 图表" % sec["title"]))
                chart_budget -= 1

    if not has_closing:
        slides.append({"layout": "closing", "title": "谢谢",
                       "lead": "欢迎提问与交流"})
    if len(slides) > 4 and not any(s.get("layout") == "agenda" for s in slides):
        # A long deck gets a table of contents built from its own headings.
        # Chart pages generated from a table are not chapters.
        chapters = [s["title"] for s in body
                    if _mark_layout(s["title"]) != "closing"][:6]
        if 3 <= len(chapters) <= 6:
            slides.insert(1, {"layout": "agenda", "title": "目录",
                              "items": chapters})
    return spec_mod.normalize({"meta": {"title": title}, "slides": slides})


# ── repair after an external planner ─────────────────────────────────────

def _finalize(raw, deck_title=None, max_repeats=_MAX_REPEATS_BODY):
    doc = spec_mod.normalize(raw)
    slides = doc["slides"]
    if not any(s["layout"] == "cover" for s in slides):
        slides.insert(0, {"layout": "cover",
                          "title": deck_title or doc["meta"]["title"]})
    if not any(s["layout"] == "closing" for s in slides):
        slides.append({"layout": "closing", "title": "谢谢"})

    used = {}
    for slide in slides:
        layout = slide["layout"]
        if layout in layouts.SINGLETON:
            continue
        count = used.get(layout, 0)
        if count >= max_repeats:
            for alt in ("cards", "columns", "bullets", "process", "table"):
                if alt != layout and used.get(alt, 0) < max_repeats:
                    slide["layout"] = layout = alt
                    break
        used[layout] = used.get(layout, 0) + 1

    for i, slide in enumerate(slides):
        if slide["layout"] in ("cards", "columns", "bullets"):
            for j, item in enumerate(slide.get("items") or []):
                if isinstance(item, dict) and not item.get("icon"):
                    item["icon"] = pick_icon(item.get("title"), j)
        slide.setdefault("layout", "bullets")

    doc["meta"]["title"] = deck_title or doc["meta"]["title"]
    return doc


# ── LLM planning ──────────────────────────────────────────────────────────

SYSTEM_PROMPT = """你是资深演示文稿架构师。用户给出需求，你输出一份 PPT 的 JSON 规格。

输出严格为 JSON 对象，不要 Markdown 代码围栏，不要任何解释：
{"meta":{"title":"..."},"slides":[...]}

可用 layout（只能用这些名字）：
%s

约束：
1. 首页必须是 cover，末页必须是 closing。
2. 每个正文章节换一种 layout，同一 layout 最多出现 %d 次。
3. items 2-6 个，标题 <= 18 字，正文 <= 46 字。
4. 需要图标时用 icon 字段，图标名只能取：%s
5. chart 需要 categories（2-12 个）和 series（[[名称,[数值...]],...]）。
6. table 需要 headers 和 rows（rows 每行长度等于 headers）。
7. 只讲用户给的内容，不要编造数据；缺数据就不要用 chart/table。
"""

_ICON_WHITELIST = ("target, trending-up, users, chart-line, pie-chart, package, "
                   "cpu, workflow, calendar-clock, wallet, triangle-alert, "
                   "shield-check, gauge, lightbulb, badge-check, globe, store, "
                   "banknote, megaphone, trophy, flag, sparkles")


def _schema_doc():
    lines = []
    for name in sorted(layouts.CATALOG):
        needs = layouts.NEEDS.get(name) or {}
        fields = []
        for key, need in needs.items():
            if need is True:
                fields.append(key)
            elif isinstance(need, tuple):
                fields.append("%s(%d-%d)" % (key, need[0], need[1]))
        lines.append("- %s: %s" % (name, ", ".join(fields) or "title"))
    return "\n".join(lines)


def build_prompt(requirement, max_repeats=_MAX_REPEATS_BODY):
    return ("%s\n\n需求：\n%s\n\n请输出 JSON 规格。"
            % (SYSTEM_PROMPT % (_schema_doc(), max_repeats, _ICON_WHITELIST),
               requirement))


def _strip_fence(text):
    text = str(text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"```\s*$", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    return text


def plan_with_llm(requirement, call, deck_title=None,
                  max_repeats=_MAX_REPEATS_BODY):
    """`call(prompt) -> str` so any provider plugs in without this module
    knowing about HTTP, keys or SDKs."""
    answer = call(build_prompt(requirement, max_repeats))
    try:
        raw = json.loads(_strip_fence(answer))
    except ValueError as exc:
        raise PlanError("model did not return JSON: %s" % exc)
    return _finalize(raw, deck_title, max_repeats)


def plan_with_command(requirement, command, deck_title=None,
                      max_repeats=_MAX_REPEATS_BODY, timeout=180):
    prompt = build_prompt(requirement, max_repeats)
    argv = command_argv(command)
    try:
        proc = subprocess.run(argv, input=prompt, capture_output=True,
                              text=True, encoding="utf-8", timeout=timeout)
    except FileNotFoundError:
        raise PlanError("planner command not found: %s" % argv[0])
    except subprocess.TimeoutExpired:
        raise PlanError("planner command timed out after %ss" % timeout)
    if proc.returncode != 0:
        raise PlanError("planner exited %d: %s"
                        % (proc.returncode, (proc.stderr or "").strip()[:400]))
    try:
        raw = json.loads(_strip_fence(proc.stdout))
    except ValueError as exc:
        raise PlanError("planner output is not JSON: %s" % exc)
    return _finalize(raw, deck_title, max_repeats)
