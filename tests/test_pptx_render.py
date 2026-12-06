"""Focused tests for the PPTX renderer.

Two renderer contracts are pinned here:

  * `fit: "contain"` must letterbox an image, preserving its source aspect
    ratio, exactly like the HTML backend's `background-size: contain`.
  * every render must carry fresh `ProduceID`/`PropagateID` values, while the
    tool identity fields stay stable.

Both are checked against real artefacts on disk, using python-pptx and
zipfile, not against internal helpers.
"""

import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from html import unescape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Import the checkout even when the package was not pip-installed first.
sys.path.insert(0, os.path.join(ROOT, "python"))

from PIL import Image  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE_TYPE  # noqa: E402

from req2deck import compose, render_pptx, spec  # noqa: E402

AIGC_KEYS = {
    "Label",
    "ContentProducer",
    "ProduceID",
    "ReservedCode1",
    "ContentPropagator",
    "PropagateID",
    "ReservedCode2",
}

# The five fields that describe the tool, not the individual generation.
STABLE_KEYS = ("Label", "ContentProducer", "ReservedCode1",
               "ContentPropagator", "ReservedCode2")


def _read_aigc(path):
    with zipfile.ZipFile(path) as archive:
        custom = archive.read("docProps/custom.xml").decode("utf-8")
    match = re.search(r'name="AIGC".*?<vt:lpwstr>(.*?)</vt:lpwstr>',
                      custom, re.DOTALL)
    if match is None:
        raise AssertionError("custom.xml has no AIGC property")
    return json.loads(unescape(match.group(1)))


class PptxRenderTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _render(self, doc, stem):
        slides, _ = compose(spec.normalize(doc))
        path = os.path.join(self.dir, stem + ".pptx")
        return render_pptx.render(slides, path, title="renderer test",
                                  author="req2deck")

    def _image_doc(self, image_path, fit):
        return {"meta": {"title": "renderer test"}, "slides": [
            {"layout": "cover", "title": "Renderer test"},
            {"layout": "image_split", "title": "Aspect ratio",
             "image": image_path, "fit": fit,
             "lead": "The picture must keep its source ratio."},
        ]}

    def _picture(self, path, slide_index=1):
        prs = Presentation(path)
        pictures = [shape for shape in prs.slides[slide_index].shapes
                    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
        self.assertEqual(len(pictures), 1, "expected exactly one picture")
        return pictures[0]

    def test_contain_preserves_source_aspect_ratio(self):
        source_w, source_h = 1780, 1000          # 1.78:1, a typical photo
        image_path = os.path.join(self.dir, "wide.png")
        Image.new("RGB", (source_w, source_h), (32, 64, 128)).save(image_path)

        path = self._render(self._image_doc(image_path, "contain"), "contain")
        pic = self._picture(path)
        ratio = pic.width / float(pic.height)
        source_ratio = source_w / float(source_h)
        self.assertLess(abs(ratio - source_ratio) / source_ratio, 0.01,
                        "contained picture is %.3f:1, source is %.3f:1"
                        % (ratio, source_ratio))

    def test_cover_still_fills_the_box(self):
        """Cover is a real crop, not a silent fallback to contain."""
        source_w, source_h = 1780, 1000
        image_path = os.path.join(self.dir, "wide-cover.png")
        Image.new("RGB", (source_w, source_h), (32, 64, 128)).save(image_path)

        path = self._render(self._image_doc(image_path, "cover"), "cover")
        pic = self._picture(path)
        ratio = pic.width / float(pic.height)
        # image_split's frame is ~515x482 design units: ~1.07:1, not 1.78:1.
        self.assertLess(ratio, 1.2,
                        "cover should fill the box, got %.3f:1" % ratio)
        self.assertAlmostEqual(pic.crop_top + pic.crop_bottom, 0.0, places=6)
        self.assertGreater(pic.crop_left + pic.crop_right, 0.0)

    def test_aigc_ids_are_unique_per_render(self):
        doc = {"meta": {"title": "two slides"}, "slides": [
            {"layout": "cover", "title": "Unique ids"},
            {"layout": "closing", "title": "谢谢"},
        ]}
        first = _read_aigc(self._render(doc, "first"))
        second = _read_aigc(self._render(doc, "second"))

        self.assertEqual(set(first), AIGC_KEYS)
        self.assertEqual(set(second), AIGC_KEYS)
        self.assertNotEqual(first["ProduceID"], second["ProduceID"])
        self.assertNotEqual(first["PropagateID"], second["PropagateID"])
        for key in STABLE_KEYS:
            self.assertEqual(first[key], second[key],
                             "%s must describe the tool, not the run" % key)


if __name__ == "__main__":
    unittest.main()
