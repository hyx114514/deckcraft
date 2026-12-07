"""Tests for the content enrichment the planner adds to plain outlines.

The point is to make a page read like a page rather than a list: bullets get a
supporting clause, sub-headings adopt the bullets under them, and an explicit
conclusion line becomes a band at the bottom.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))

from req2deck import planner  # noqa: E402

OUTLINE = """# 智慧零售
面向区域连锁

## 市场背景
区域连锁的客流与毛利正在同时承压
- 门店客流连续三年下滑，年均 -7%
- 线上渠道占比不足 8%，低于行业 15pt
结论：先稳住到店，再把会员搬到线上

## 三条路径
### 渠道下沉
- 新开 120 家县域店，单店回本 14 个月
### 产品组合优化
- 高毛利自有品牌占比提升到 25%
"""


class SplitBulletTest(unittest.TestCase):
    def test_splits_on_a_chinese_comma(self):
        head, tail = planner._split_bullet("门店客流连续三年下滑，年均 -7%")
        self.assertEqual(head, "门店客流连续三年下滑")
        self.assertEqual(tail, "年均 -7%")

    def test_keeps_short_bullets_whole(self):
        head, tail = planner._split_bullet("线上占比不足 8%")
        self.assertEqual(head, "线上占比不足 8%")
        self.assertEqual(tail, "")

    def test_does_not_split_a_lone_colon_prefix(self):
        head, tail = planner._split_bullet("结论：先稳住到店")
        self.assertEqual(tail, "")
        self.assertEqual(head, "结论：先稳住到店")


class PlanEnrichmentTest(unittest.TestCase):
    def _plan(self):
        return planner.plan_from_outline(OUTLINE)

    def _slide(self, title):
        for slide in self._plan()["slides"]:
            if slide.get("title") == title:
                return slide
        self.fail("no slide titled %r" % title)

    def test_bullets_carry_a_second_line(self):
        slide = self._slide("市场背景")
        items = slide.get("items") or []
        self.assertTrue(items)
        self.assertTrue(all(item.get("text") for item in items), items)
        self.assertIn("年均 -7%", items[0]["text"])

    def test_conclusion_becomes_a_takeaway(self):
        self.assertEqual(self._slide("市场背景")["takeaway"],
                         "先稳住到店，再把会员搬到线上")

    def test_sub_headings_adopt_the_bullets_under_them(self):
        slide = self._slide("三条路径")
        items = slide.get("items") or []
        titles = [item["title"] for item in items]
        self.assertEqual(titles, ["渠道下沉", "产品组合优化"])
        self.assertIn("120 家县域店", items[0]["text"])

    def test_section_paragraph_becomes_the_page_lead(self):
        self.assertEqual(self._slide("市场背景")["lead"],
                         "区域连锁的客流与毛利正在同时承压")

    def test_build_renders_the_takeaway(self):
        from req2deck.build import build
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            paths, report = build(self._plan(), tmp)
            self.assertTrue(report.ok, report.text())
            with open(paths["html"], encoding="utf-8") as handle:
                html = handle.read()
        self.assertIn("先稳住到店，再把会员搬到线上", html)


if __name__ == "__main__":
    unittest.main()
