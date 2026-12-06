"""Regression tests for chart rendering in the self-contained HTML preview.

Bug report: a ``line`` chart rendered as bars in HTML even though PPTX drew a
native line chart, and every negative value collapsed to a 0.4%-tall stub at
the baseline because the y-scale ignored zero and the data minimum.

Run with `python -m unittest discover -s tests` from the repository root.
"""

import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Import the checkout even when the package was not pip-installed first.
sys.path.insert(0, os.path.join(ROOT, "python"))

from req2deck import compose, normalize, render_html  # noqa: E402

VALUES = [30, -20, -10]
CATEGORIES = ["Q1", "Q2", "Q3"]


def render_chart(chart_type):
    """Render a one-slide chart deck through the real spec -> compose -> HTML chain."""
    doc = normalize({
        "meta": {"title": "chart"},
        "slides": [{
            "layout": "chart",
            "chart_type": chart_type,
            "title": "Chart",
            "categories": CATEGORIES,
            "series": [{"name": "s", "values": VALUES}],
        }],
    })
    slides, _ = compose(doc)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "deck.html")
        render_html.write(slides, path, meta={"title": "chart"})
        with open(path, encoding="utf-8") as handle:
            return handle.read()


def first_float(markup, pattern):
    match = re.search(pattern, markup)
    return float(match.group(1)) if match else None


class LineChartHtmlTest(unittest.TestCase):
    """A line chart must be a polyline + markers, never bars."""

    @classmethod
    def setUpClass(cls):
        cls.markup = render_chart("line")

    def test_line_series_is_a_polyline_with_point_markers(self):
        self.assertEqual(
            self.markup.count('<polyline class="cx-series"'), 1,
            "line chart did not render exactly one series polyline")
        self.assertRegex(
            self.markup,
            r'<polyline class="cx-series" data-series="s" data-kind="line" '
            r'points="[^"]+"')
        self.assertEqual(
            self.markup.count('<circle class="cx-point"'), len(VALUES),
            "every line point needs a marker")

    def test_line_series_does_not_render_bars(self):
        self.assertNotIn("cx-bar", self.markup,
                         "line chart still emitted bar rectangles")

    def test_negative_points_plot_below_the_zero_baseline(self):
        zero = first_float(self.markup,
                           r'<line class="cx-zero"[^>]*y1="([\d.]+)"')
        self.assertIsNotNone(zero, "line chart has no zero baseline")
        points = {
            float(value): float(cy)
            for value, cy in re.findall(
                r'<circle class="cx-point"[^>]*data-value="(-?[\d.]+)"'
                r'[^>]*cy="([\d.]+)"', self.markup)
        }
        self.assertEqual(set(points), set(float(v) for v in VALUES))
        for value, cy in points.items():
            if value < 0:
                self.assertGreater(
                    cy, zero,
                    "negative point %s plotted at %s, not below baseline %s"
                    % (value, cy, zero))
            else:
                self.assertLess(
                    cy, zero,
                    "positive point %s plotted at %s, not above baseline %s"
                    % (value, cy, zero))
        self.assertGreater(
            points[-20.0] - zero, 1.0,
            "negative point is a stub against the baseline")

    def test_no_negative_stub_geometry(self):
        self.assertNotIn("height:0.4%", self.markup)

    def test_preview_is_still_self_contained(self):
        self.assertTrue(self.markup.startswith("<!DOCTYPE"))
        self.assertIn('<section class="page"', self.markup)
        self.assertNotIn("<script", self.markup)
        self.assertIsNone(re.search(r'(?:src|href)="https?://', self.markup),
                          "HTML preview must not reference external assets")


class BarChartHtmlTest(unittest.TestCase):
    """A column chart keeps bars, and negatives extend below the baseline."""

    @classmethod
    def setUpClass(cls):
        cls.markup = render_chart("column")

    def test_bars_are_still_bars(self):
        self.assertEqual(self.markup.count('<div class="cx-bar"'), len(VALUES))
        self.assertNotIn("cx-series", self.markup)
        self.assertNotIn("cx-point", self.markup)

    def test_negative_bars_extend_below_the_zero_baseline(self):
        zero = first_float(self.markup,
                           r'<div class="cx-zero"[^>]*top:([\d.]+)%')
        self.assertIsNotNone(zero, "column chart has no zero baseline")
        bars = {}
        for value, top, height in re.findall(
                r'<div class="cx-bar"[^>]*data-value="(-?[\d.]+)"[^>]*'
                r'top:([\d.]+)%;width:[\d.]+%;height:([\d.]+)%',
                self.markup):
            bars[float(value)] = (float(top), float(height))
        self.assertEqual(set(bars), set(float(v) for v in VALUES))
        for value, (top, height) in bars.items():
            if value < 0:
                # A negative bar starts on the baseline and grows downwards.
                self.assertAlmostEqual(top, zero, places=2)
                self.assertGreater(height, 5.0, "negative bar is a 0.4%% stub")
                self.assertGreater(top + height, zero)
            else:
                # A positive bar ends on the baseline and grows upwards.
                self.assertAlmostEqual(top + height, zero, places=2)
                self.assertGreater(zero - top, 5.0)

    def test_no_negative_stub_geometry(self):
        self.assertNotIn("height:0.4%", self.markup)


if __name__ == "__main__":
    unittest.main()
