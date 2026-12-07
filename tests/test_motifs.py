"""Tests for the vector ornament pack.

Ornaments are decoration with a contract: every catalogue entry draws inside
its box, every page carries the topic rail, an explicit `graphic` wins, and
turning graphics off removes all of it.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))

from req2deck.build import compose as compose_deck  # noqa: E402
from req2deck import geometry as g  # noqa: E402
from req2deck import motifs, spec, theme  # noqa: E402


def _doc(slides, theme_extra=None):
    th = {"preset": "ink-brass"}
    th.update(theme_extra or {})
    return spec.normalize({"meta": {"title": "t"}, "theme": th, "slides": slides})


class CatalogueTest(unittest.TestCase):
    def test_has_a_real_pack(self):
        self.assertGreaterEqual(len(motifs.CATALOG), 10)

    def test_every_ornament_stays_inside_its_box(self):
        pal = theme.resolve({"preset": "ink-brass"})
        for name in motifs.CATALOG:
            box = (100.0, 200.0, 260.0, 200.0)
            prims = motifs.draw(None, name, box, pal, opacity=0.5)
            self.assertTrue(prims, name)
            for prim in prims:
                x, y, w, h = prim.box
                self.assertGreaterEqual(x, box[0] - 1.5, "%s left edge" % name)
                self.assertGreaterEqual(y, box[1] - 1.5, "%s top edge" % name)
                self.assertLessEqual(x + w, box[0] + box[2] + 1.5, "%s right edge" % name)
                self.assertLessEqual(y + h, box[1] + box[3] + 1.5, "%s bottom edge" % name)

    def test_every_rail_family_draws_in_the_margin(self):
        pal = theme.resolve({"preset": "ink-brass"})
        for name in motifs.CATALOG:
            prims = motifs.rail(None, name, pal)
            self.assertTrue(prims, name)
            for prim in prims:
                x, y, w, h = prim.box
                self.assertGreaterEqual(x, g.W - 90.0, name)
                self.assertLessEqual(x + w, g.W, name)

    def test_unknown_name_draws_nothing(self):
        pal = theme.resolve({"preset": "ink-brass"})
        self.assertEqual(motifs.draw(None, "no-such-motif", (0, 0, 100, 100), pal), [])


class PickTest(unittest.TestCase):
    def test_keywords_choose_a_family(self):
        self.assertEqual(motifs.pick({"title": "增长与营收"}), "rising-bars")
        self.assertEqual(motifs.pick({"title": "技术架构"}), "circuit-nodes")
        self.assertEqual(motifs.pick({"title": "团队与客户"}), "cluster-dots")
        self.assertEqual(motifs.pick({"title": "风险清单"}), "fracture")

    def test_layout_fallback(self):
        self.assertEqual(motifs.pick({"title": "随便"}, "cover"), "diagonal-bands")
        self.assertEqual(motifs.pick({"title": "随便"}, "closing"), "arc-sweep")

    def test_explicit_graphic_wins(self):
        self.assertEqual(motifs.pick({"title": "增长", "graphic": "grid"}), "grid")
        self.assertIsNone(motifs.pick({"title": "增长", "graphic": "none"}))

    def test_selection_is_deterministic(self):
        slide = {"title": "增长", "items": [{"title": "营收"}]}
        self.assertEqual(motifs.pick(slide), motifs.pick(dict(slide)))


class ComposeTest(unittest.TestCase):
    def _pages(self, **theme_extra):
        doc = _doc([
            {"layout": "cover", "title": "增长方案"},
            {"layout": "bullets", "title": "市场背景", "items": [
                {"title": "客流下滑"}, {"title": "线上不足"}]},
            {"layout": "closing", "title": "谢谢"},
        ], theme_extra)
        slides, _ = compose_deck(doc)
        return slides

    def test_every_page_gets_the_topic_rail(self):
        for page in self._pages():
            names = {p.name for p in page.prims if p.name}
            self.assertIn("graphic:rail", names, page.name)

    def test_graphics_off_removes_everything(self):
        for page in self._pages(graphics="off"):
            self.assertFalse([p for p in page.prims
                              if (p.name or "").startswith("graphic:")], page.name)

    def test_graphics_do_not_cover_text(self):
        for page in self._pages():
            # Centred title frames span the canvas but their glyphs sit in the
            # middle; a margin ornament cannot reach them.
            texts = [p.box for p in page.prims
                     if p.kind == "text" and p.box[2] < g.W * 0.7]
            for prim in page.prims:
                if not (prim.name or "").startswith("graphic:"):
                    continue
                x, y, w, h = prim.box
                for (tx, ty, tw, th) in texts:
                    overlap = (x < tx + tw and x + w > tx and y < ty + th and y + h > ty)
                    self.assertFalse(overlap, "%s overlaps a text frame" % prim.name)

    def test_motif_is_behind_content(self):
        page = self._pages()[1]
        names = [p.name or "" for p in page.prims]
        rail_indexes = [i for i, n in enumerate(names) if n == "graphic:rail"]
        text_indexes = [i for i, n in enumerate(names) if n == "" and page.prims[i].kind == "text"]
        self.assertTrue(rail_indexes and text_indexes)
        self.assertLess(min(rail_indexes), min(text_indexes))


if __name__ == "__main__":
    unittest.main()
