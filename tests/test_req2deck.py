"""End-to-end tests for the req2deck pipeline.

Run with `python -m unittest discover -s tests` from the repository root, or
`python -m unittest` after `pip install -e .`. Each test builds into a
temporary directory so the suite never touches the checkout.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Import the checkout even when the package was not pip-installed first.
sys.path.insert(0, os.path.join(ROOT, "python"))

from req2deck import layouts, spec, theme  # noqa: E402

AIGC_KEYS = {
    "Label",
    "ContentProducer",
    "ProduceID",
    "ReservedCode1",
    "ContentPropagator",
    "PropagateID",
    "ReservedCode2",
}

OUTLINE = """# 季度复盘
面向管理层

## 业绩概览
- 营收 4.2 亿，同比 +18%
- 毛利率 31.5%，提升 2.1pt

## 关键指标
- 4.2亿 全年营收
- 31.5% 毛利率
- 96% 客户留存

## 下一步
### 渠道下沉
### 产品组合优化

## 谢谢
"""


def run_cli(*args, stdin=None):
    """Invoke the CLI the same way the dsh plugin does."""
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "run.py"), *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class SeriesNormalisationTest(unittest.TestCase):
    """Chart series arrive in three shapes; all must reach the builder as pairs."""

    def test_dict_shape(self):
        doc = spec.normalize({"slides": [
            {"layout": "chart", "title": "t", "categories": ["a", "b"],
             "series": {"one": [1, 2]}},
        ]})
        self.assertEqual(doc["slides"][0]["series"], [["one", [1, 2]]])

    def test_object_shape(self):
        doc = spec.normalize({"slides": [
            {"layout": "chart", "title": "t", "categories": ["a", "b"],
             "series": [{"name": "one", "values": [1, 2]}]},
        ]})
        self.assertEqual(doc["slides"][0]["series"], [["one", [1, 2]]])

    def test_pair_shape(self):
        doc = spec.normalize({"slides": [
            {"layout": "chart", "title": "t", "categories": ["a", "b"],
             "series": [["one", [1, 2]]]},
        ]})
        self.assertEqual(doc["slides"][0]["series"], [["one", [1, 2]]])

    def test_whole_numbers_stay_whole(self):
        """A value label must read "42", not "42.0"."""
        doc = spec.normalize({"slides": [
            {"layout": "chart", "title": "t", "categories": ["a"],
             "series": [{"name": "s", "values": ["42", "3.5"]}]},
        ]})
        self.assertEqual(doc["slides"][0]["series"], [["s", [42, 3.5]]])

    def test_unparsable_values_are_dropped(self):
        doc = spec.normalize({"slides": [
            {"layout": "chart", "title": "t", "categories": ["a"],
             "series": [{"name": "s", "values": [1, "n/a", None, 4]}]},
        ]})
        self.assertEqual(doc["slides"][0]["series"], [["s", [1, 4]]])


class NormalisationTest(unittest.TestCase):

    def test_layout_alias_resolves(self):
        doc = spec.normalize([{"layout": "title_slide", "title": "hi"}])
        self.assertEqual(doc["slides"][0]["layout"], "cover")

    def test_layout_is_inferred(self):
        doc = spec.normalize([{"categories": ["a", "b"],
                               "series": [{"name": "s", "values": [1, 2]}]}])
        self.assertEqual(doc["slides"][0]["layout"], "chart")

    def test_unknown_layout_is_rejected(self):
        with self.assertRaises(spec.SpecError):
            spec.normalize([{"layout": "no-such-layout", "title": "hi"}])

    def test_empty_deck_is_rejected(self):
        with self.assertRaises(spec.SpecError):
            spec.normalize({"slides": []})

    def test_alias_never_overwrites(self):
        """A timeline item carries both kicker and title; both must survive."""
        doc = spec.normalize([{"layout": "timeline", "title": "t", "items": [
            {"kicker": "Q1", "title": "立项", "date": "ignored"},
        ]}])
        item = doc["slides"][0]["items"][0]
        self.assertEqual(item["kicker"], "Q1")
        self.assertEqual(item["title"], "立项")


class CatalogTest(unittest.TestCase):

    def test_catalog_is_complete(self):
        self.assertEqual(len(layouts.CATALOG), 18)
        self.assertEqual(set(layouts.NEEDS), set(layouts.CATALOG))

    def test_every_layout_has_a_builder(self):
        for name in layouts.CATALOG:
            self.assertTrue(callable(getattr(layouts, "build_" + name, None))
                            or callable(layouts.CATALOG[name]),
                            "layout %r has no builder" % name)

    def test_theme_presets_resolve_to_full_palettes(self):
        keys = {"bg", "surface", "surface_alt", "ink", "muted", "line",
                "dominant", "on_dominant", "accent", "accent_soft", "series"}
        for name in theme.PRESETS:
            palette = theme.resolve({"preset": name})
            self.assertTrue(keys <= set(palette), "%s missing %s"
                            % (name, keys - set(palette)))

    def test_text_on_generated_surfaces_is_legible(self):
        """The whole point of deriving palettes: contrast is computed, not hoped."""
        for name in theme.PRESETS:
            palette = theme.resolve({"preset": name})
            for fg, bg in (("ink", "bg"), ("ink", "surface"),
                           ("on_dominant", "dominant")):
                self.assertGreaterEqual(
                    theme.contrast(palette[fg], palette[bg]), 4.5,
                    "%s: %s on %s is below AA" % (name, fg, bg))


class PipelineTest(unittest.TestCase):
    """The full chain, exercised the way the plugin drives it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _plan(self):
        result = run_cli("plan", "-", "-o", os.path.join(self.dir, "deck.json"),
                         "-j", stdin=OUTLINE)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.strip())

    def test_plan_reads_stdin_and_emits_one_json_line(self):
        summary = self._plan()
        self.assertTrue(os.path.isfile(summary["specPath"]))
        self.assertGreater(summary["slides"], 0)
        self.assertEqual(summary["warnings"], [])

    def test_plan_rejects_empty_input(self):
        result = run_cli("plan", "-", "-j", stdin="   ")
        self.assertEqual(result.returncode, 2)

    def test_build_produces_both_artefacts_and_passes_the_gate(self):
        summary = self._plan()
        result = run_cli("build", summary["specPath"], "-o", self.dir,
                         "--stem", "deck", "-j")
        self.assertEqual(result.returncode, 0, result.stderr)
        built = json.loads(result.stdout.strip())
        self.assertTrue(built["passed"], built["report"])
        self.assertTrue(os.path.isfile(built["pptxPath"]))
        self.assertTrue(os.path.isfile(built["htmlPath"]))

    def test_pptx_is_well_formed_and_carries_aigc_metadata(self):
        summary = self._plan()
        result = run_cli("build", summary["specPath"], "-o", self.dir, "-j")
        self.assertEqual(result.returncode, 0, result.stderr)
        built = json.loads(result.stdout.strip())

        with zipfile.ZipFile(built["pptxPath"]) as archive:
            custom = archive.read("docProps/custom.xml").decode("utf-8")
            content_types = archive.read("[Content_Types].xml").decode("utf-8")
            rels = archive.read("_rels/.rels").decode("utf-8")
            slides = [n for n in archive.namelist()
                      if re.match(r"ppt/slides/slide\d+\.xml$", n)]

        match = re.search(r'name="AIGC".*?<vt:lpwstr>(.*?)</vt:lpwstr>',
                          custom, re.DOTALL)
        self.assertIsNotNone(match, "custom.xml has no AIGC property")

        from html import unescape
        payload = json.loads(unescape(match.group(1)))
        self.assertEqual(set(payload), AIGC_KEYS)
        self.assertNotIn("AIGC", payload)
        self.assertIn("custom.xml", content_types)
        self.assertIn("custom-properties", rels)
        self.assertEqual(len(slides), summary["slides"])

    def test_html_is_a_self_contained_preview(self):
        summary = self._plan()
        result = run_cli("build", summary["specPath"], "-o", self.dir, "-j")
        self.assertEqual(result.returncode, 0, result.stderr)
        built = json.loads(result.stdout.strip())

        with open(built["htmlPath"], encoding="utf-8") as handle:
            markup = handle.read()
        self.assertTrue(markup.startswith("<!DOCTYPE"))
        pages = markup.count('<section class="page"')
        self.assertEqual(pages, summary["slides"])
        self.assertIn("内容由AI大模型生成，请仔细甄别", markup)

    def test_qa_accepts_good_artefacts_and_rejects_missing_ones(self):
        summary = self._plan()
        built = json.loads(run_cli("build", summary["specPath"], "-o", self.dir,
                                   "-j").stdout.strip())

        ok = run_cli("qa", summary["specPath"], "--pptx", built["pptxPath"],
                     "--html", built["htmlPath"])
        self.assertEqual(ok.returncode, 0, ok.stdout)

        missing = run_cli("qa", summary["specPath"], "--pptx",
                          os.path.join(self.dir, "nope.pptx"))
        self.assertEqual(missing.returncode, 1)

    def test_icons_search(self):
        result = run_cli("icons", "chart", "-n", "5")
        self.assertEqual(result.returncode, 0, result.stderr)
        names = result.stdout.split()
        self.assertTrue(names)
        self.assertTrue(all("chart" in name for name in names))

    def test_icons_reports_no_match(self):
        result = run_cli("icons", "zzz-not-an-icon")
        self.assertEqual(result.returncode, 1)

    def test_bad_usage_exits_two(self):
        self.assertEqual(run_cli().returncode, 2)
        self.assertEqual(
            run_cli("build", "x.json", "--no-html", "--no-pptx").returncode, 2)


class ExampleTest(unittest.TestCase):
    """The shipped example is documentation; it must always build."""

    def test_example_builds_clean(self):
        path = os.path.join(ROOT, "examples", "deck.json")
        self.assertTrue(os.path.isfile(path))
        with tempfile.TemporaryDirectory() as out:
            result = run_cli("build", path, "-o", out, "-j")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout.strip())["passed"])


if __name__ == "__main__":
    unittest.main()
