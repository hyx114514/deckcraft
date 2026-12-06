"""Regression tests for silent data loss and input validation.

These cover the failure modes where the pipeline used to accept a deck it had
quietly changed: truncated text, dropped items, and malformed fields that only
blew up inside a renderer.
"""

import os
import tempfile
import unittest

from req2deck.build import BuildError, build as build_deck, compose, _truncations
from req2deck import spec as spec_mod
from req2deck import planner


def _doc(slides, **meta):
    meta.setdefault("title", "t")
    return spec_mod.normalize({"meta": meta, "slides": slides})


LONG = "\u5f88\u957f\u7684\u8981\u70b9" * 20


class TruncationTest(unittest.TestCase):
    def test_long_text_is_counted_and_named(self):
        doc = _doc([
            {"layout": "cover", "title": "t"},
            {"layout": "bullets", "title": "b", "items": [{"title": LONG}]},
            {"layout": "closing", "title": "\u8c22\u8c22"},
        ])
        slides, overflow = compose(doc)
        self.assertGreater(overflow, 0, "a truncated frame must count as overflow")
        rows = _truncations(slides)
        self.assertEqual(rows[0][0], 2)
        self.assertGreater(rows[0][2], 0)

    def test_gate_fails_instead_of_reporting_zero_overflow(self):
        doc = _doc([
            {"layout": "cover", "title": "t"},
            {"layout": "bullets", "title": "b", "items": [{"title": LONG}]},
            {"layout": "closing", "title": "\u8c22\u8c22"},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            paths, report = build_deck(doc, tmp)
            self.assertFalse(report.ok)
            self.assertIn("text overflow", report.text())
            self.assertIn("page 2", report.text())

    def test_strict_build_refuses_to_drop_text(self):
        doc = _doc([
            {"layout": "cover", "title": "t"},
            {"layout": "bullets", "title": "b", "items": [{"title": LONG}]},
            {"layout": "closing", "title": "\u8c22\u8c22"},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(BuildError) as caught:
                build_deck(doc, tmp, strict=True)
        self.assertIn("page 2", str(caught.exception))


class RepairReportingTest(unittest.TestCase):
    def test_dropped_items_are_reported(self):
        items = [{"title": "item %d" % i} for i in range(7)]
        doc = _doc([
            {"layout": "cover", "title": "t"},
            {"layout": "bullets", "title": "too many", "items": items},
            {"layout": "closing", "title": "\u8c22\u8c22"},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            paths, report = build_deck(doc, tmp)
        self.assertTrue(paths["repairs"], "a dropped item must be reported")
        self.assertIn("dropped 1", " ".join(paths["repairs"]))
        self.assertIn("repair:", report.text())
        self.assertEqual(len(paths["spec"]["slides"][1]["items"]), 6,
                         "the returned spec must be the one that was rendered")


class StructureValidationTest(unittest.TestCase):
    def test_scalar_rows_are_rejected_before_rendering(self):
        doc = _doc([
            {"layout": "cover", "title": "t"},
            {"layout": "table", "title": "rows", "headers": ["a", "b"],
             "rows": [1, 2]},
            {"layout": "closing", "title": "\u8c22\u8c22"},
        ])
        problems = spec_mod.validate(doc)
        self.assertTrue(any("rows[0]" in p for p in problems), problems)

    def test_row_width_must_match_headers(self):
        doc = _doc([
            {"layout": "cover", "title": "t"},
            {"layout": "table", "title": "rows", "headers": ["a", "b"],
             "rows": [["only one cell"]]},
            {"layout": "closing", "title": "\u8c22\u8c22"},
        ])
        problems = spec_mod.validate(doc)
        self.assertTrue(any("headers has 2" in p for p in problems), problems)

    def test_missing_image_is_a_problem(self):
        doc = _doc([
            {"layout": "cover", "title": "t"},
            {"layout": "image_split", "title": "img", "image": "no-such.png"},
            {"layout": "closing", "title": "\u8c22\u8c22"},
        ])
        problems = spec_mod.validate(doc)
        self.assertTrue(any("image not readable" in p for p in problems), problems)

    def test_existing_image_passes(self):
        handle, path = tempfile.mkstemp(suffix=".png")
        os.close(handle)
        try:
            doc = _doc([
                {"layout": "cover", "title": "t"},
                {"layout": "image_split", "title": "img", "image": path},
                {"layout": "closing", "title": "\u8c22\u8c22"},
            ])
            problems = spec_mod.validate(doc)
            self.assertFalse([p for p in problems if "image" in p], problems)
        finally:
            os.unlink(path)


class PlannerCommandTest(unittest.TestCase):
    def test_string_command_is_split_into_argv(self):
        argv = planner.command_argv('my-llm --model small "two words"')
        self.assertEqual(argv[0], "my-llm")
        self.assertIn("--model", argv)
        self.assertIn("two words", argv)

    def test_list_command_passes_through(self):
        self.assertEqual(planner.command_argv(["llm", "--flag"]), ["llm", "--flag"])

    def test_empty_command_is_rejected(self):
        with self.assertRaises(planner.PlanError):
            planner.command_argv("   ")


if __name__ == "__main__":
    unittest.main()
