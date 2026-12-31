#!/usr/bin/env python3
"""Unit tests for bench/report.py. Run: python3 bench/test_report.py"""
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report


class ReportTests(unittest.TestCase):
    def test_row_from_summary(self):
        row = report.row_from_summary({
            "label": "plain", "requests": 10, "goodput": 9, "errors": 1,
            "rps": 5.0, "goodput_rps": 4.5, "p50_ns": 2_000_000, "p99_ns": 9_000_000,
            "p999_ns": 10_000_000, "max_ns": 12_000_000,
        })
        self.assertEqual(row["label"], "plain")
        self.assertEqual(row["p50_ms"], "2.000")
        self.assertEqual(row["errors"], 1)

    def test_render_markdown_sorts_labels(self):
        rows = [report.row_from_summary({"label": "z", "p50_ns": 1, "p99_ns": 2, "p999_ns": 3, "max_ns": 4}),
                report.row_from_summary({"label": "a", "p50_ns": 1, "p99_ns": 2, "p999_ns": 3, "max_ns": 4})]
        rows.sort(key=lambda r: r["label"])
        text = report.render_markdown("Title", rows, "notes here")
        self.assertIn("| Label |", text)
        self.assertLess(text.index("| a |"), text.index("| z |"))
        self.assertIn("notes here", text)

    def test_load_rows_reads_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "one.json"
            p.write_text(json.dumps({"label": "one", "requests": 2, "p50_ns": 0, "p99_ns": 0, "p999_ns": 0, "max_ns": 0}))
            rows = report.load_rows([p])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["label"], "one")


if __name__ == "__main__":
    unittest.main()
class ReportCliTests(unittest.TestCase):
    def test_main_writes_markdown_file(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "x.json"
            raw.write_text(json.dumps({"label": "x", "requests": 1, "goodput": 1, "p50_ns": 1, "p99_ns": 2, "p999_ns": 3, "max_ns": 4}))
            out = Path(d) / "out.md"
            rc = report.main(["--title", "T", "--out", str(out), str(raw)])
            self.assertEqual(rc, 0)
            self.assertIn("| x | 1 | 1 |", out.read_text())
class ReportDefaultsTests(unittest.TestCase):
    def test_missing_label_gets_placeholder(self):
        row = report.row_from_summary({"p50_ns": 0, "p99_ns": 0, "p999_ns": 0, "max_ns": 0})
        self.assertEqual(row["label"], "(unlabeled)")
