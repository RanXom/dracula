#!/usr/bin/env python3
"""Small unit tests for benchmark helper scripts."""
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_suite


class ToolTests(unittest.TestCase):
    def test_concurrency_for_suffixes(self):
        self.assertEqual(run_suite.concurrency_for("plain-c1"), 1)
        self.assertEqual(run_suite.concurrency_for("plain-c64"), 64)
        self.assertEqual(run_suite.concurrency_for("plain-c16"), 16)
        self.assertEqual(run_suite.concurrency_for("other"), 16)

    def test_fixture_table_has_baselines(self):
        self.assertIn("bench.raw", run_suite.FIXTURES)
        self.assertIn("bench.appa", run_suite.FIXTURES)
        self.assertTrue(any(c[0] == "plain-c16" for c in run_suite.CLOSED_CASES))


if __name__ == "__main__":
    unittest.main()
def test_compare_cases_cover_three_backends(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import compare
        labels = [c[0] for c in compare.CASES]
        self.assertEqual(labels, ["dracula", "raw", "appa"])
def test_closed_case_labels_are_unique(self):
        labels = [c[0] for c in run_suite.CLOSED_CASES]
        self.assertEqual(len(labels), len(set(labels)))
