"""QA must describe the artefacts on disk, not a deck rebuilt from the spec.

These tests pin the cross-artefact contract: the spec's slide count and page
titles have to agree with the real PPTX and HTML files, and a bare `qa` with no
artefact flags is a usage error rather than a vacuous pass.
"""

import contextlib
import importlib
import io
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Import the checkout even when the package was not pip-installed first.
sys.path.insert(0, os.path.join(ROOT, "python"))

from req2deck import cli, qa, spec  # noqa: E402

# `req2deck.build` is re-exported as a function by the package __init__, so ask
# importlib for the actual module before calling its build().
build_module = importlib.import_module("req2deck.build")

SMALL_DECK = {
    "meta": {"title": "Three Page Deck"},
    "slides": [
        {"layout": "cover", "title": "Small Cover", "lead": "lead"},
        {"layout": "bullets", "title": "Small Middle",
         "items": [{"title": "alpha"}, {"title": "beta"}]},
        {"layout": "closing", "title": "Small Thanks"},
    ],
}


class ArtefactAgreementTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _small(self):
        doc = spec.normalize(SMALL_DECK)
        paths, report = build_module.build(doc, self.dir, stem="small")
        self.assertTrue(report.ok, report.text())
        return doc, paths

    def _write_deck(self, raw):
        path = os.path.join(self.dir, "deck.json")
        spec.dump(spec.normalize(raw), path)
        return path

    def test_mismatched_artefacts_fail_and_name_both_counts(self):
        """8-page spec + real 3-page files: the exact false pass from the report."""
        big = spec.load(os.path.join(ROOT, "examples", "deck.json"))
        self.assertEqual(len(big["slides"]), 8)
        _, paths = self._small()

        report = qa.run(big, None, pptx_path=paths["pptx"],
                        html_path=paths["html"])

        self.assertFalse(report.ok, report.text())
        text = report.text()
        self.assertIn("spec has 8 slide(s), pptx has 3 slide(s)", text)
        self.assertIn("spec has 8 page(s), html has 3 page(s)", text)
        failed = {name for name, ok, _ in report.checks if not ok}
        self.assertIn("pptx slide count", failed)
        self.assertIn("html page count", failed)

    def test_matching_spec_and_artefacts_pass(self):
        doc, paths = self._small()

        report = qa.run(doc, None, pptx_path=paths["pptx"],
                        html_path=paths["html"])

        self.assertTrue(report.ok, report.text())
        self.assertIn("checks: pptx + html", report.text())
        for name in ("pptx slide count", "pptx page titles",
                     "html page count", "html page titles", "html aigc label"):
            self.assertIn(name, {n for n, _, _ in report.checks})

    def test_single_artefact_says_what_it_checked(self):
        doc, paths = self._small()

        report = qa.run(doc, None, pptx_path=paths["pptx"])

        self.assertTrue(report.ok, report.text())
        self.assertIn("checks: pptx only", report.text())
        self.assertNotIn("html page count", {n for n, _, _ in report.checks})

    def test_page_titles_must_be_in_spec_order(self):
        doc, paths = self._small()
        # Swap the two titled body pages without touching the files.
        doc["slides"][0]["title"], doc["slides"][1]["title"] = (
            doc["slides"][1]["title"], doc["slides"][0]["title"])

        report = qa.run(doc, None, pptx_path=paths["pptx"],
                        html_path=paths["html"])

        self.assertFalse(report.ok, report.text())
        failures = [detail for name, ok, detail in report.checks
                    if not ok and name == "pptx page titles"]
        self.assertTrue(failures)
        self.assertIn("first mismatch at page 1", failures[0])

    def test_qa_without_artefact_flags_exits_two(self):
        deck = self._write_deck(SMALL_DECK)
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = cli.main(["qa", deck])

        self.assertEqual(code, 2)
        self.assertIn("at least one artefact", stderr.getvalue())

    def test_html_missing_aigc_label_on_last_page_fails(self):
        doc, paths = self._small()
        with open(paths["html"], "r", encoding="utf-8") as fh:
            markup = fh.read()
        self.assertIn(qa.AIGC_LABEL, markup)
        with open(paths["html"], "w", encoding="utf-8") as fh:
            fh.write(markup.replace(qa.AIGC_LABEL, ""))

        report = qa.run(doc, None, html_path=paths["html"])

        self.assertFalse(report.ok, report.text())
        failed = [detail for name, ok, detail in report.checks
                  if not ok and name == "html aigc label"]
        self.assertTrue(failed)
        self.assertIn("last page", failed[0])


if __name__ == "__main__":
    unittest.main()
