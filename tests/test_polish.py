"""Tests for the polish step: speaker notes always, takeaways via a command."""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))

from req2deck import cli, planner, polish, spec  # noqa: E402

OUTLINE = """# 年度计划
区域连锁的升级路线

## 今年目标
- 营收 5.2 亿，同比 +24%
- 毛利率 33%，提升 1.5pt
结论：增长来自同店提升

## 区域业绩
| 区域 | 营收 |
| --- | --- |
| 华东 | 1.8亿 |
| 华南 | 1.2亿 |
"""


def _plan():
    return planner.plan_from_outline(OUTLINE)


class NotesTest(unittest.TestCase):
    def test_every_page_gets_notes(self):
        doc = polish.polish(_plan())
        for slide in doc["slides"]:
            self.assertTrue(slide.get("notes"), slide.get("title"))

    def test_notes_restate_the_page(self):
        doc = polish.polish(_plan())
        goal = [s for s in doc["slides"] if s["title"] == "今年目标"][0]
        self.assertIn("营收 5.2 亿", goal["notes"])
        self.assertIn("结论：增长来自同店提升", goal["notes"])

    def test_table_page_notes_mention_the_table(self):
        doc = polish.polish(_plan())
        table = [s for s in doc["slides"] if s["title"] == "区域业绩"][0]
        self.assertIn("表格", table["notes"])

    def test_notes_can_be_skipped(self):
        doc = polish.polish(_plan(), notes=False)
        self.assertFalse(any(s.get("notes") for s in doc["slides"]))


class CommandTest(unittest.TestCase):
    def test_command_supplies_takeaways_and_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "polisher.py")
            with open(script, "w", encoding="utf-8") as handle:
                handle.write(
                    "import json, sys\n"
                    "sys.stdin.read()\n"
                    "print(json.dumps({'slides': [{'index': 2, 'takeaway': '同店是主引擎', "
                    "'notes': '先讲同店，再讲结构。'}]}))\n"
                )
            doc = polish.polish(_plan(), command="%s %s" % (sys.executable, script))
        goal = [s for s in doc["slides"] if s["title"] == "今年目标"][0]
        self.assertEqual(goal["takeaway"], "同店是主引擎")
        self.assertEqual(goal["notes"], "先讲同店，再讲结构。")

    def test_bad_command_is_a_plan_error(self):
        with self.assertRaises(planner.PlanError):
            polish.polish(_plan(), command="no-such-polisher-xyz --flag")


class CliTest(unittest.TestCase):
    def test_polish_writes_a_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "deck.json")
            target = os.path.join(tmp, "polished.json")
            spec.dump(_plan(), source)
            import io
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):
                code = cli.main(["polish", source, "-o", target, "-j"])
            self.assertEqual(code, 0)
            with open(target, encoding="utf-8") as handle:
                doc = json.load(handle)
        self.assertTrue(any(slide.get("notes") for slide in doc["slides"]))


if __name__ == "__main__":
    unittest.main()
