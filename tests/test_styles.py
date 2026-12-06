"""Tests for the style catalogue and the --style switch.

A style is a user-facing name ("business", "tech") that resolves to a palette
preset; the palette itself must still clear the contrast gates, and an unknown
name must say what is available instead of producing a half-styled deck.
"""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))

from req2deck import cli, spec, theme  # noqa: E402


class StyleCatalogTest(unittest.TestCase):
    def test_every_style_points_at_a_real_preset(self):
        for name, entry in theme.STYLES.items():
            self.assertIn(entry["preset"], theme.PRESETS, name)

    def test_catalog_covers_every_style(self):
        rows = theme.catalog()
        self.assertEqual({row["id"] for row in rows}, set(theme.STYLES))
        for row in rows:
            self.assertIn(row["mode"], ("light", "dark"))
            self.assertTrue(row["label"])
            self.assertTrue(row["use"])

    def test_catalog_has_at_least_ten_styles(self):
        self.assertGreaterEqual(len(theme.catalog()), 10)

    def test_presets_have_at_least_sixteen_palettes(self):
        self.assertGreaterEqual(len(theme.PRESETS), 16)


class StyleResolutionTest(unittest.TestCase):
    def test_style_resolves_to_its_palette(self):
        pal = theme.resolve({"style": "tech"})
        self.assertEqual(pal["mode"], "dark")
        self.assertEqual(pal["style"], "tech")
        expected = theme.preset("graphite-cyan")
        self.assertEqual(pal["dominant"], expected["dominant"])

    def test_explicit_preset_beats_style(self):
        pal = theme.resolve({"style": "tech", "preset": "ink-brass"})
        self.assertEqual(pal["dominant"], theme.preset("ink-brass")["dominant"])

    def test_empty_theme_still_resolves(self):
        self.assertEqual(theme.resolve({})["dominant"],
                         theme.preset("ink-brass")["dominant"])

    def test_unknown_style_lists_alternatives(self):
        with self.assertRaises(KeyError) as caught:
            theme.style("midnight-magic")
        message = str(caught.exception)
        self.assertIn("available", message)
        self.assertIn("business", message)

    def test_every_style_palette_clears_aa_on_its_surfaces(self):
        for name in theme.STYLES:
            pal = theme.resolve({"style": name})
            for surface in ("bg", "surface", "surface_alt"):
                self.assertGreaterEqual(theme.contrast(pal["ink"], pal[surface]), 4.5,
                                        "%s ink on %s" % (name, surface))
            self.assertGreaterEqual(
                theme.contrast(pal["on_dominant"], pal["dominant"]), 4.5, name)


class StyleSpecTest(unittest.TestCase):
    def test_validate_reports_an_unknown_style(self):
        doc = spec.normalize({
            "theme": {"style": "midnight-magic"},
            "slides": [{"layout": "cover", "title": "t"},
                       {"layout": "closing", "title": "谢谢"}],
        })
        problems = spec.validate(doc)
        self.assertTrue(any("unknown style" in p for p in problems), problems)

    def test_validate_accepts_a_known_style(self):
        doc = spec.normalize({
            "theme": {"style": "business"},
            "slides": [{"layout": "cover", "title": "t"},
                       {"layout": "closing", "title": "谢谢"}],
        })
        self.assertFalse([p for p in spec.validate(doc) if "style" in p])


class StyleCliTest(unittest.TestCase):
    def _outline(self, directory):
        path = os.path.join(directory, "outline.md")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("# 标题\n\n## 一页\n- 要点\n\n## 谢谢\n")
        return path

    def test_styles_json_lists_the_catalog(self):
        import io
        from contextlib import redirect_stdout
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = cli.main(["styles", "-j"])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue())
        self.assertIn("tech", {row["id"] for row in payload["styles"]})

    def test_plan_writes_the_chosen_style(self):
        with tempfile.TemporaryDirectory() as tmp:
            outline = self._outline(tmp)
            target = os.path.join(tmp, "deck.json")
            import io
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):
                code = cli.main(["plan", outline, "--style", "tech", "-o", target, "-j"])
            self.assertEqual(code, 0)
            with open(target, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["theme"], {"style": "tech"})

    def test_plan_rejects_an_unknown_style(self):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        with tempfile.TemporaryDirectory() as tmp:
            outline = self._outline(tmp)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                code = cli.main(["plan", outline, "--style", "midnight-magic",
                                 "-o", os.path.join(tmp, "deck.json")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
