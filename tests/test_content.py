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


class StructureTest(unittest.TestCase):
    def test_markdown_table_becomes_a_table_slide(self):
        outline = """# 表格
## 区域业绩
| 区域 | 营收 | 增速 |
| --- | --- | --- |
| 华东 | 1.8亿 | 12% |
| 华南 | 1.2亿 | 8% |
"""
        doc = planner.plan_from_outline(outline)
        slide = [s for s in doc["slides"] if s.get("title") == "区域业绩"][0]
        self.assertEqual(slide["layout"], "table")
        self.assertEqual(slide["headers"], ["区域", "营收", "增速"])
        self.assertEqual(slide["rows"][0], ["华东", "1.8亿", "12%"])

    def test_key_value_lines_become_two_columns(self):
        outline = """# 参数
## 交付参数
交付周期：14 天
验收方式：现场验收
"""
        doc = planner.plan_from_outline(outline)
        slide = [s for s in doc["slides"] if s.get("title") == "交付参数"][0]
        self.assertEqual(slide["layout"], "table")
        self.assertEqual(slide["headers"], ["项目", "内容"])
        self.assertEqual(slide["rows"][0], ["交付周期", "14 天"])

    def test_stats_carry_a_note(self):
        outline = """# 数字
## 关键指标
- 4.2亿 全年营收，同比 +18%
- 96% 客户留存，高于行业 8pt
"""
        doc = planner.plan_from_outline(outline)
        slide = [s for s in doc["slides"] if s.get("title") == "关键指标"][0]
        self.assertEqual(slide["layout"], "stats")
        self.assertEqual(slide["items"][0]["value"], "4.2亿")
        self.assertEqual(slide["items"][0]["text"], "同比 +18%")

    def test_long_deck_gets_an_agenda_from_its_headings(self):
        outline = "# 年度计划\n" + "\n".join(
            "## %s\n- 要点 A\n- 要点 B\n" % name
            for name in ("市场", "产品", "渠道", "组织", "财务")) + "\n## 谢谢\n"
        doc = planner.plan_from_outline(outline)
        self.assertEqual(doc["slides"][1]["layout"], "agenda")
        self.assertEqual([item["title"] for item in doc["slides"][1]["items"]],
                         ["市场", "产品", "渠道", "组织", "财务"])

    def test_short_deck_gets_no_agenda(self):
        outline = "# 简版\n## 一\n- a\n- b\n## 谢谢\n"
        doc = planner.plan_from_outline(outline)
        self.assertNotIn("agenda", [s["layout"] for s in doc["slides"]])

    def test_numeric_table_gains_a_chart_page(self):
        outline = """# 数据
## 区域业绩
| 区域 | 营收 | 增速 |
| --- | --- | --- |
| 华东 | 1.8 | 12 |
| 华南 | 1.2 | 8 |
| 西南 | 0.9 | 21 |
"""
        doc = planner.plan_from_outline(outline)
        charts = [s for s in doc["slides"] if s["layout"] == "chart"]
        self.assertEqual(len(charts), 1)
        self.assertEqual(charts[0]["categories"], ["华东", "华南", "西南"])
        # 营收 and 增速 carry different units; mixing them on one axis would
        # invent a comparison, so only the first numeric column is charted.
        self.assertEqual([pair[0] for pair in charts[0]["series"]], ["营收"])

    def test_text_only_table_gains_no_chart(self):
        outline = """# 说明
## 名词
| 术语 | 含义 |
| --- | --- |
| SKU | 单品 |
| POS | 收银 |
"""
        doc = planner.plan_from_outline(outline)
        self.assertNotIn("chart", [s["layout"] for s in doc["slides"]])

    def test_bullets_page_with_figures_renders_a_kpi_strip(self):
        outline = """# 渠道
## 开店计划
- 新开 60 家门店，投入 2 亿
- 改造 120 家老店，投入 1 亿
"""
        from req2deck.build import build
        import tempfile
        doc = planner.plan_from_outline(outline)
        page = [s for s in doc["slides"] if s.get("title") == "开店计划"][0]
        self.assertNotEqual(page["layout"], "stats")
        with tempfile.TemporaryDirectory() as tmp:
            paths, report = build(doc, tmp)
            self.assertTrue(report.ok, report.text())
            with open(paths["html"], encoding="utf-8") as handle:
                html = handle.read()
        self.assertIn("关键数字", html)
        self.assertIn("60 家", html)


if __name__ == "__main__":
    unittest.main()
