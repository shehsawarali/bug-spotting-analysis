#!/usr/bin/env python3
"""Tests for the bug suite's structure and for how the scripts use it.

Run from llm-gauze-experiments/:
    python3 -m unittest discover -s opencode-review/tests -v

These check the answer key's shape and labels. They do not run llm-gauze's tests: that
the bugs really break what they say is checked by llm-gauze-bug-suite/validate.py.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from collections import Counter
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
EXP = SCRIPTS.parent
SUITE_DIR = EXP / "llm-gauze-bug-suite"
sys.path.insert(0, str(SCRIPTS))

import build_workspaces as bw  # noqa: E402
import score  # noqa: E402

SUITE = json.loads((SUITE_DIR / "bug_suite.json").read_text())
BUGS = {b["id"]: b for b in SUITE["bugs"]}
KNOWN = json.loads((SCRIPTS / "known_issues.json").read_text())
REPO = EXP / "llm-gauze-clean"  # only there after ./exp.sh setup
CORE = [b for b in SUITE["bugs"] if b["group"] == "core"]
TAX = SUITE["taxonomy"]


class Shape(unittest.TestCase):
    REQUIRED = {"id", "group", "file", "line", "line_range", "file_lines", "position_pct", "type",
                "edit_kind", "evidence_scope", "severity_proposed", "severity_reason", "subtype",
                "context_files", "original", "buggy", "root_cause", "failing_tests", "validated_by",
                "solo_detection", "edit", "shown_lines", "signature_range"}

    def test_ids_are_unique(self):
        self.assertEqual(len(BUGS), len(SUITE["bugs"]))

    def test_every_bug_has_the_required_fields(self):
        for b in SUITE["bugs"]:
            self.assertFalse(self.REQUIRED - set(b), (b["id"], self.REQUIRED - set(b)))

    def test_labels_come_from_the_taxonomy(self):
        for b in SUITE["bugs"]:
            self.assertIn(b["group"], TAX["groups"], b["id"])
            self.assertIn(b["type"], TAX["types"], b["id"])
            self.assertIn(b["edit_kind"], TAX["edit_kinds"], b["id"])
            self.assertIn(b["evidence_scope"], TAX["evidence_scopes"], b["id"])
            self.assertIn(b["severity_proposed"], ("high", "medium", "low"), b["id"])

    def test_the_old_labels_are_gone(self):
        for b in SUITE["bugs"]:
            self.assertFalse({"bucket", "mode", "difficulty", "scope"} & set(b), b["id"])

    def test_line_fields_are_consistent(self):
        for b in SUITE["bugs"]:
            lo, hi = b["line_range"]
            self.assertTrue(1 <= lo <= b["line"] <= hi <= b["file_lines"], b["id"])
            self.assertEqual(b["position_pct"], round(b["line"] / b["file_lines"] * 100), b["id"])
            for shown in b["shown_lines"]:
                self.assertTrue(1 <= shown["line"] <= b["file_lines"], b["id"])

    def test_every_bug_names_a_failing_test(self):
        repro = (SUITE_DIR / "test_zz_repro.py").read_text()
        for b in SUITE["bugs"]:
            self.assertTrue(b["failing_tests"], b["id"])
            if b["validated_by"].startswith("repro test"):
                self.assertIn("contract", b, b["id"])
                names = [t.split("::")[1] for t in b["failing_tests"] if "test_zz_repro.py" in t]
                self.assertTrue(names, b["id"])
                for name in names:
                    self.assertIn(f"def {name}(", repro, b["id"])
                    self.assertIn(b["id"], name)

    def test_each_bug_has_its_patch_and_no_patch_is_left_over(self):
        patches = {p.stem for p in (SUITE_DIR / "patches").glob("*.diff")}
        self.assertEqual(patches, set(BUGS))


class Groups(unittest.TestCase):
    def test_fourteen_core_bugs_one_per_file(self):
        self.assertEqual(len(CORE), 14)
        self.assertEqual(len({b["file"] for b in CORE}), 14)

    def test_set_all_is_the_core_group(self):
        self.assertEqual([b["id"] for b in bw.select_bugs(SUITE, "all", None)], [b["id"] for b in CORE])

    def test_other_groups_are_selected_by_id(self):
        for b in SUITE["bugs"]:
            self.assertEqual([x["id"] for x in bw.select_bugs(SUITE, None, [b["id"]])], [b["id"]])

    def test_low_severity_bugs_are_never_core(self):
        for b in SUITE["bugs"]:
            self.assertEqual(b["severity_proposed"] == "low", b["group"] == "low-severity", b["id"])
            if b["evidence_scope"] == "external":
                self.assertEqual(b["group"], "low-severity", b["id"])

    def test_no_core_test_belongs_to_two_core_bugs(self):
        owners = Counter(t for b in CORE for t in b["failing_tests"])
        self.assertEqual([t for t, n in owners.items() if n > 1], [])

    def test_the_suite_covers_every_type_and_scope(self):
        main = [b for b in SUITE["bugs"] if b["group"] != "low-severity"]
        self.assertEqual({b["type"] for b in main}, set(TAX["types"]))
        self.assertEqual({b["evidence_scope"] for b in main}, {"function", "file", "cross-file"})


class ContextAndControl(unittest.TestCase):
    def test_cross_file_bugs_name_their_context_file(self):
        for b in SUITE["bugs"]:
            if b["evidence_scope"] == "cross-file":
                self.assertTrue(b["context_files"], b["id"])

    def test_a_core_cross_file_bug_always_has_its_context_file_staged(self):
        # In the 14-bug pull requests no context file is forced in, so a core cross-file
        # bug's first context file must itself be one of the 14 bug files.
        core_files = {b["file"] for b in CORE}
        for b in CORE:
            if b["evidence_scope"] == "cross-file":
                self.assertIn(b["context_files"][0], core_files, b["id"])

    def test_control_files_are_one_unrelated_file_per_context_bug(self):
        for b in SUITE["bugs"]:
            if not b["context_files"]:
                self.assertNotIn("control_files", b, b["id"])
                continue
            self.assertEqual(len(b["control_files"]), 1, b["id"])
            control = b["control_files"][0]
            self.assertNotIn(control, b["context_files"], b["id"])
            self.assertNotEqual(control, b["file"], b["id"])
            self.assertGreater(b["context_tokens_est"], 0)
            self.assertGreater(b["control_tokens_est"], 0)

    def test_context_first_can_move_the_control_files_instead(self):
        b = BUGS["B26"]
        pool = ["source/app/a.py", b["control_files"][0], "source/app/b.py", b["context_files"][0]]
        self.assertEqual(bw.context_first(pool, [b])[0][0], b["context_files"][0])
        ordered, moved = bw.context_first(pool, [b], "control_files")
        self.assertEqual((ordered[0], moved), (b["control_files"][0], 1))
        self.assertEqual(ordered[1:], ["source/app/a.py", "source/app/b.py", b["context_files"][0]])


class Validation(unittest.TestCase):
    def test_every_tool_gets_a_data_folder_inside_the_throwaway_copy(self):
        # llm-gauze creates DATA_DIR (default /data) when its tests import app.main; on macOS
        # / is read-only, and every check then failed at test collection.
        sys.path.insert(0, str(SUITE_DIR))
        import validate
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, 0, stdout="1 passed\n", stderr="")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(validate.subprocess, "run", fake_run), \
                mock.patch.dict(os.environ, {"DATA_DIR": "/data"}):
            (Path(tmp) / "tests").mkdir()
            result = validate.run_checks(Path(tmp), sys.executable, [])
        self.assertEqual(result["problems"], [])
        self.assertGreaterEqual(len(calls), 4)  # ruff check, ruff format, mypy, pytest
        for cmd, kwargs in calls:
            data, work = Path(kwargs["env"]["DATA_DIR"]), Path(kwargs["cwd"])
            self.assertEqual(data.parent, work.parent, cmd)
            self.assertIn("gauze-validate-", data.parent.name)
            self.assertEqual(kwargs["env"]["PATH"], os.environ["PATH"])  # the rest of the environment is kept


class AcceptedLocations(unittest.TestCase):
    CORE_IDS = [b["id"] for b in CORE]

    def test_the_other_side_of_a_mismatch_counts_as_the_bug(self):
        self.assertEqual(score.accepted_at(BUGS, self.CORE_IDS, "source/app/remediation/verdicts.py", 67), "B22")

    def test_a_line_nothing_uses_is_checked_by_hand_not_credited(self):
        # B03's other side is ABORT_OUTCOMES, a constant referenced nowhere: a finding there may
        # only say the constant is unused.
        where = ("source/app/analysis/classify.py", 23)
        self.assertIsNone(score.accepted_at(BUGS, self.CORE_IDS, *where))
        run = {"clean": False, "bug_ids": ["B03"], "n": 2,
               "findings": [{"file": where[0], "line": where[1], "explanation": "x"}]}
        self.assertEqual(score.outcome(BUGS, KNOWN, run), (set(), {"B03": [f"{where[0]}:{where[1]}"]}))
        clean = REPO / "source/app/analysis/classify.py"
        if clean.exists():  # the unused constant is what the entry points at
            self.assertTrue(clean.read_text().splitlines()[22].startswith("ABORT_OUTCOMES = "))
            used = [p for p in (REPO / "source").rglob("*.py") if "ABORT_OUTCOMES" in p.read_text()]
            self.assertEqual(used, [clean])

    def test_a_finding_beside_an_accepted_location_is_listed_for_a_check(self):
        # The near-miss check once looked only around the bug's own lines, so a finding one line
        # off verdicts.py:67 was listed for B22 only by the luck of another missed bug nearby.
        v = "source/app/remediation/verdicts.py"
        self.assertEqual(score.near_bug(BUGS, ["B22"], v, 66), "B22")
        self.assertEqual(score.near_bug(BUGS, ["B22"], v, 67 + score.NEAR), "B22")
        self.assertIsNone(score.near_bug(BUGS, ["B22"], v, 67 + score.NEAR + 1))
        self.assertIsNone(score.near_bug(BUGS, ["B01"], v, 66))  # only for a bug that is injected
        # B03's own line (57) is in that file too: the nearer place decides.
        self.assertEqual(score.near_bug(BUGS, ["B03", "B22"], v, 66), "B22")
        self.assertEqual(score.near_bug(BUGS, ["B03", "B22"], v, 59), "B03")
        # B22's own lines, in telemetry.py, still count.
        own = BUGS["B22"]
        self.assertEqual(score.near_bug(BUGS, ["B22"], own["file"], own["line_range"][1] + 1), "B22")
        run = {"clean": False, "bug_ids": ["B22"], "n": 2, "findings": [{"file": v, "line": 66, "explanation": "x"}]}
        self.assertEqual(score.outcome(BUGS, KNOWN, run), (set(), {"B22": [f"{v}:66"]}))

    def test_a_finding_is_near_the_nearest_bug_the_review_missed(self):
        # verdicts.py:66 is 1 line from B22's accepted location and 9 from B03's line. With B22
        # found on its own line, the finding is a possible near miss of B03: it was once given to
        # B22, the nearer bug, and dropped because B22 was found.
        v = "source/app/remediation/verdicts.py"
        beside = {"file": v, "line": 66, "explanation": "x"}
        on = lambda i: {"file": BUGS[i]["file"], "line": BUGS[i]["line_range"][0], "explanation": "x"}  # noqa: E731
        run = lambda *findings: {"clean": False, "bug_ids": ["B03", "B22"], "n": 18,  # noqa: E731
                                 "findings": list(findings)}
        self.assertEqual(score.outcome(BUGS, KNOWN, run(on("B22"), beside)), ({"B22"}, {"B03": [f"{v}:66"]}))
        self.assertEqual(score.outcome(BUGS, KNOWN, run(beside)), (set(), {"B22": [f"{v}:66"]}))
        self.assertEqual(score.outcome(BUGS, KNOWN, run(on("B03"), beside)), ({"B03"}, {"B22": [f"{v}:66"]}))
        self.assertEqual(score.outcome(BUGS, KNOWN, run(on("B03"), on("B22"), beside)), ({"B03", "B22"}, {}))
        # among narrows the bugs looked at; the numbering still comes from all of them.
        self.assertEqual(score.near_bug(BUGS, ["B03", "B22"], v, 66, among=["B03"]), "B03")
        self.assertIsNone(score.near_bug(BUGS, ["B03", "B22"], v, 66, among=[]))

    def test_other_lines_do_not(self):
        self.assertIsNone(score.accepted_at(BUGS, self.CORE_IDS, "source/app/remediation/verdicts.py", 68))
        self.assertIsNone(score.accepted_at(BUGS, self.CORE_IDS, "source/app/proxy.py", 67))

    def test_only_for_a_bug_that_is_injected(self):
        self.assertIsNone(score.accepted_at(BUGS, ["B01"], "source/app/remediation/verdicts.py", 67))
        self.assertEqual(score.accepted_at(BUGS, ["B22"], "source/app/remediation/verdicts.py", 67), "B22")

    def test_lines_shift_with_a_bug_injected_above_them_in_that_file(self):
        bugs = {
            "X1": {"file": "a.py", "line": 5, "edit": {"old": "x\ny\n", "new": "x\n"},
                   "accepted_locations": []},
            "X2": {"file": "b.py", "line": 9, "edit": {"old": "p\n", "new": "q\n"},
                   "accepted_locations": [{"file": "a.py", "line": 20}]},
        }
        # X1 removes one line above line 20 of a.py, so the accepted line is 19 when both are in.
        self.assertEqual(score.accepted_at(bugs, ["X1", "X2"], "a.py", 19), "X2")
        self.assertIsNone(score.accepted_at(bugs, ["X1", "X2"], "a.py", 20))
        self.assertEqual(score.accepted_at(bugs, ["X2"], "a.py", 20), "X2")
        # The lines near it shift with it.
        self.assertEqual(score.near_bug(bugs, ["X1", "X2"], "a.py", 19 + score.NEAR), "X2")
        self.assertIsNone(score.near_bug(bugs, ["X1", "X2"], "a.py", 20 + score.NEAR))
        self.assertEqual(score.near_bug(bugs, ["X2"], "a.py", 20 + score.NEAR), "X2")

    def test_accepted_locations_are_outside_the_bugs_own_range(self):
        for b in SUITE["bugs"]:
            for loc in b.get("accepted_locations") or []:
                self.assertNotEqual(loc["file"], b["file"], b["id"])
                self.assertEqual(b["evidence_scope"], "cross-file", b["id"])


class KnownIssues(unittest.TestCase):
    def test_symptoms_point_at_bugs_that_exist(self):
        known = json.loads((SCRIPTS / "known_issues.json").read_text())
        for k in known:
            if k["kind"] == "symptom":
                self.assertIn(k["of"], BUGS)

    def test_readme_table_lists_every_bug(self):
        readme = (SUITE_DIR / "README.md").read_text()
        listed = set(re.findall(r"^\| (B\d\d) \|", readme, re.M))
        self.assertEqual(listed, set(BUGS))


if __name__ == "__main__":
    unittest.main()
