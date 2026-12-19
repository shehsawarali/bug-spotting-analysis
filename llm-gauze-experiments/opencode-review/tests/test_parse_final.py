#!/usr/bin/env python3
"""Tests for reading findings from a reviewer's final answer (run_reviews.parse_final).

Run from llm-gauze-experiments/:
    python3 -m unittest discover -s opencode-review/tests -v

They need python3 only: no OpenCode, no login, no model call.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
EXP = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

from run_reviews import parse_final  # noqa: E402


class ValidFindings(unittest.TestCase):
    def test_one_finding_per_line_then_done(self):
        text = ('{"file": "a.py", "line": 3, "explanation": "off by one"}\n'
                '{"file": "b.py", "line": 7, "explanation": "wrong key"}\nDONE')
        findings, done, junk, malformed = parse_final(text)
        self.assertEqual([(f["file"], f["line"]) for f in findings], [("a.py", 3), ("b.py", 7)])
        self.assertTrue(done)
        self.assertEqual((junk, malformed), (0, []))
        self.assertFalse(any(f.get("recovered") for f in findings))

    def test_a_finding_over_several_lines_still_parses(self):
        text = '{"file": "a.py",\n "line": 3,\n "explanation": "x"}\nDONE'
        findings, done, _, malformed = parse_final(text)
        self.assertEqual([(f["file"], f["line"]) for f in findings], [("a.py", 3)])
        self.assertEqual(malformed, [])

    def test_escaped_quotes_are_read_as_json(self):
        text = '{"file": "a.py", "line": 3, "explanation": "uses \\"x\\" not \\"y\\""}\nDONE'
        findings, _, _, malformed = parse_final(text)
        self.assertEqual(findings[0]["explanation"], 'uses "x" not "y"')
        self.assertNotIn("recovered", findings[0])
        self.assertEqual(malformed, [])


class RecoveredFindings(unittest.TestCase):
    def test_unescaped_quotes_in_the_explanation(self):
        text = ('{"file": "coast.py", "line": 120, "explanation": "takes `body.get("messages")` '
                'and appends to it."}\nDONE')
        findings, done, junk, malformed = parse_final(text)
        self.assertEqual([(f["file"], f["line"]) for f in findings], [("coast.py", 120)])
        self.assertTrue(findings[0]["recovered"])
        self.assertEqual(findings[0]["explanation"], 'takes `body.get("messages")` and appends to it.')
        self.assertTrue(done)
        self.assertEqual((junk, malformed), (0, []))

    def test_an_explanation_cut_at_the_end_of_its_line(self):
        text = ('{"file": "think.py", "line": 79, "explanation": "applies the floor before `\n'
                '{"file": "context.py", "line": 60, "explanation": "no fallback"}\nDONE')
        findings, done, junk, malformed = parse_final(text)
        self.assertEqual([(f["file"], f["line"]) for f in findings], [("think.py", 79), ("context.py", 60)])
        self.assertTrue(findings[0]["recovered"])
        self.assertNotIn("recovered", findings[1])
        self.assertTrue(done)
        self.assertEqual((junk, malformed), (0, []))

    def test_two_findings_on_one_line(self):
        text = ('{"file": "a.py", "line": 1, "explanation": "uses "x" here"} '
                '{"file": "b.py", "line": 2, "explanation": "ok"}\nDONE')
        findings, done, junk, malformed = parse_final(text)
        self.assertEqual([(f["file"], f["line"]) for f in findings], [("a.py", 1), ("b.py", 2)])
        self.assertEqual(findings[0]["explanation"], 'uses "x" here')
        self.assertTrue(findings[0]["recovered"])
        self.assertNotIn("recovered", findings[1])
        self.assertTrue(done)
        self.assertEqual((junk, malformed), (0, []))

    def test_placeholders_drafted_in_reasoning_stay_malformed(self):
        text = ('1. {"file": "a.py", "line": 3, ...}\n'
                '2. {"file":"b.py","line":7,...} wrong key\nDONE')
        findings, _, _, malformed = parse_final(text)
        self.assertEqual(findings, [])
        self.assertEqual(len(malformed), 2)

    def test_a_finding_without_an_explanation_is_not_recovered(self):
        findings, _, _, malformed = parse_final('{"file": "a.py", "line": 3, "why": "x"\nDONE')
        self.assertEqual(findings, [])
        self.assertEqual(len(malformed), 1)


class RecordedReviews(unittest.TestCase):
    """The four committed reviews whose answer named a bug's line in a finding that was
    not valid JSON. Each must now yield that finding."""

    CASES = [
        ("shehsawarali-qwen3.8-flash-fulldiff-s630/gauze_all_N18", "source/app/remediation/tool_call.py", 97),
        ("shehsawarali-qwen3.8-flash-fulldiff-s637/gauze_all_N14", "source/app/remediation/think.py", 79),
        ("shehsawarali-glm-5.3-flash-fulldiff-B27-n4_8_16-s632/gauze_B27_N16", "source/app/remediation/coast.py", 120),
        ("shehsawarali-glm-5.3-flash-s632/gauze_all_N18", "source/app/analysis/classify.py", 153),
    ]

    def test_each_recovers_its_finding(self):
        for where, file, line in self.CASES:
            path = EXP / "results" / where / "r1.json"
            if not path.exists():
                self.skipTest(f"{path} is not in this checkout")
            with self.subTest(where=where):
                findings, _, _, _ = parse_final(json.loads(path.read_text())["final_text"])
                hit = [f for f in findings if (f["file"], f["line"]) == (file, line)]
                self.assertEqual(len(hit), 1)
                self.assertTrue(hit[0]["recovered"])


if __name__ == "__main__":
    unittest.main()
