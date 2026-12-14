#!/usr/bin/env python3
"""Tests for hand rulings in scoring (score.py --rulings, hand_rulings.json).

Run from llm-gauze-experiments/:
    python3 -m unittest discover -s opencode-review/tests -v

They need bash and python3 only: no OpenCode, no login, no model call.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
EXP = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import score  # noqa: E402

SUITE_PATH = EXP / "llm-gauze-bug-suite" / "bug_suite.json"
KNOWN_PATH = SCRIPTS / "known_issues.json"
BUGS = {b["id"]: b for b in json.loads(SUITE_PATH.read_text())["bugs"]}
RUN = "tester-qwen3.8-flash-fulldiff-B27-n1_34-s630"


def finding(bug: str, offset: int | None) -> dict:
    """A finding on the bug's line (offset None), or offset lines below its last line."""
    b = BUGS[bug]
    line = b["line_range"][0] if offset is None else b["line_range"][1] + offset
    return {"file": b["file"], "line": line, "explanation": "x"}


def where(f: dict) -> str:
    return f"{f['file']}:{f['line']}"


class HandRulings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def save(self, findings: list[dict], bugs=("B27",), workspace="gauze_B27_N01", run=RUN) -> Path:
        folder = self.root / "results" / run / workspace
        folder.mkdir(parents=True)
        (folder / "r1.json").write_text(json.dumps({
            "status": "ok", "mode": "fulldiff", "n": 1, "clean": False, "bug_ids": list(bugs),
            "findings": findings, "workspace": workspace, "repeat": 1}))
        return folder / "r1.json"

    def rulings(self, entries: list[dict]) -> Path:
        path = self.root / "hand_rulings.json"
        path.write_text(json.dumps(entries))
        return path

    def score(self, rulings: Path | None = None, expect: int = 0, folders: list[Path] | None = None):
        """Score everything saved, or only the folders given. Returns (review rows, bug rows,
        finding rows, stdout, stderr)."""
        out = self.root / "out"
        out.mkdir(exist_ok=True)
        for old in out.iterdir():
            old.unlink()
        args = [sys.executable, str(SCRIPTS / "score.py"), str(SUITE_PATH), str(KNOWN_PATH),
                *sorted(str(p) for p in (folders or (self.root / "results").iterdir())),
                "--csv", str(out / "scores.csv"), "--bug-csv", str(out / "bug_scores.csv"),
                "--findings-csv", str(out / "findings.csv")]
        if rulings:
            args += ["--rulings", str(rulings)]
        done = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, expect, done.stderr)
        self.assertNotIn("Traceback", done.stderr)

        def table(name: str) -> list[dict]:
            path = out / name
            return list(csv.DictReader(path.read_text().splitlines())) if path.exists() else []

        return table("scores.csv"), table("bug_scores.csv"), table("findings.csv"), done.stdout, done.stderr

    def test_without_rulings_a_near_miss_is_a_miss_waiting_for_a_check(self):
        self.save([finding("B27", 1)])
        (row,), (bug,), (found,), _, _ = self.score()
        self.assertEqual((row["detected"], row["detected_auto"], row["false_positives"]), ("0", "0", "1"))
        self.assertEqual((bug["detected"], bug["detected_auto"], bug["check_by_hand"], bug["hand_ruling"]),
                         ("0", "0", "1", ""))
        self.assertEqual((row["hand_credited"], row["hand_missed"], found["hand_ruling"]), ("", "", ""))

    def test_a_credit_counts_the_bug_as_found_and_its_finding_as_the_bug(self):
        near, elsewhere = finding("B27", 1), finding("B27", 60)
        review = self.save([near, elsewhere])
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "credit", "finding": where(near)}])
        (row,), (bug,), found, text, _ = self.score(rulings)
        self.assertEqual((row["detected"], row["recall"], row["detected_t2"], row["missed"]), ("1", "1.0", "1", ""))
        # The script's own verdict is kept, and the other finding is still a false positive.
        self.assertEqual((row["detected_auto"], row["hand_credited"]), ("0", "B27"))
        self.assertEqual((row["false_positives"], row["false_positives_t2"], row["fp_locations"]),
                         ("1", "1", where(elsewhere)))
        self.assertEqual(row["near_misses"], "")
        self.assertEqual((bug["detected"], bug["detected_t2"], bug["detected_auto"], bug["check_by_hand"],
                          bug["hand_ruling"]), ("1", "1", "0", "0", "credit"))
        self.assertEqual([f["hand_ruling"] for f in found], ["credit:B27", ""])
        self.assertEqual([f["tier1_bug"] for f in found], ["", ""])
        self.assertIn("1 credited, 0 ruled a miss", text)
        self.assertIn("per-bug detection rate by N", text)
        self.assertRegex(text, r"B27\s+1\.00")

    def test_a_credit_on_a_symptom_line_takes_the_finding_out_of_the_symptoms(self):
        symptom = {"file": "source/app/analysis/classify.py", "line": 23, "explanation": "x"}
        review = self.save([symptom], bugs=("B03",), workspace="gauze_B03_N02", run="tester-B03")
        (row,), (bug,), _, _, _ = self.score()
        self.assertEqual((row["known_other"], row["symptom_hits"], bug["check_by_hand"]),
                         ("1", f"B03:{where(symptom)}", "1"))
        rulings = self.rulings([{"review": str(review), "bug": "B03", "ruling": "credit", "finding": where(symptom)}])
        (row,), (bug,), _, _, _ = self.score(rulings)
        self.assertEqual((row["detected"], row["known_other"], row["symptom_hits"], row["other_locations"]),
                         ("1", "0", "", ""))
        self.assertEqual((bug["detected"], bug["check_by_hand"], bug["hand_ruling"]), ("1", "0", "credit"))

    def test_a_finding_credited_to_one_bug_no_longer_waits_for_a_check_of_another(self):
        # A finding is listed for the nearest missed bug, and a person may find it describes
        # another one in that file (B03's line and B22's accepted location are both in
        # verdicts.py). Credited to B03, it is not left listed for a check of B22.
        near = finding("B03", 9)   # one line above B22's accepted location
        review = self.save([near], bugs=("B03", "B22"), workspace="gauze_all_N18", run="tester-fulldiff-s630")
        (row,), bugs, _, _, _ = self.score()
        self.assertEqual({b["bug"]: b["check_by_hand"] for b in bugs}, {"B03": "0", "B22": "1"})
        rulings = self.rulings([{"review": str(review), "bug": "B03", "ruling": "credit", "finding": where(near)}])
        (row,), bugs, (found,), text, _ = self.score(rulings)
        self.assertEqual({b["bug"]: (b["detected"], b["check_by_hand"], b["hand_ruling"]) for b in bugs},
                         {"B03": ("1", "0", "credit"), "B22": ("0", "0", "")})
        self.assertEqual((row["near_misses"], row["false_positives"], row["hand_credited"]), ("", "0", "B03"))
        self.assertEqual((found["near_bug"], found["hand_ruling"]), ("", "credit:B03"))
        self.assertNotIn("unmatched findings within", text)

    def test_a_miss_closes_the_check_and_changes_no_score(self):
        near = finding("B27", 1)
        review = self.save([near])
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "miss"}])
        (row,), (bug,), (found,), text, _ = self.score(rulings)
        self.assertEqual((row["detected"], row["false_positives"], row["missed"]), ("0", "1", "B27"))
        self.assertEqual((row["near_misses"], row["hand_missed"], row["hand_credited"]), ("", "B27", ""))
        self.assertEqual((bug["detected"], bug["check_by_hand"], bug["hand_ruling"]), ("0", "0", "miss"))
        self.assertEqual((found["hand_ruling"], found["near_bug"]), ("miss:B27", ""))
        self.assertIn("0 credited, 1 ruled a miss", text)
        self.assertNotIn("unmatched findings within", text)

    def test_a_ruling_applies_wherever_the_results_are_scored_from(self):
        near = finding("B27", 1)
        self.save([near])
        # As step2.sh and --credit name a review: relative to llm-gauze-experiments/.
        rulings = self.rulings([{"review": f"results/{RUN}/gauze_B27_N01/r1.json", "bug": "B27",
                                 "ruling": "credit", "finding": where(near)}])
        self.assertEqual(self.score(rulings)[1][0]["detected"], "1")
        self.assertEqual(score.review_key(f"results/{RUN}/gauze_B27_N01/r1.json"),
                         score.review_key(f"/somewhere/else/{RUN}/gauze_B27_N01/r1.json"))

    def test_a_ruling_touches_only_its_own_review_and_bug(self):
        near = finding("B27", 1)
        first = self.save([near]).parent.parent
        second = self.save([near], run=RUN.replace("s630", "s632")).parent.parent
        self.save([], bugs=("B06",), workspace="gauze_B06_N01", run="another-experiment")
        rulings = self.rulings([{"review": f"results/{RUN}/gauze_B27_N01/r1.json", "bug": "B27",
                                 "ruling": "credit", "finding": where(near)},
                                {"review": "results/another-experiment/gauze_B06_N01/r1.json", "bug": "B06",
                                 "ruling": "miss"}])
        _, bugs, _, text, _ = self.score(rulings, folders=[first, second])
        self.assertEqual(sorted((b["detected"], b["check_by_hand"]) for b in bugs), [("0", "1"), ("1", "0")])
        self.assertIn("1 more ruling(s) are on reviews not scored in this call", text)

    def test_a_credit_that_names_no_finding_of_the_review_stops_the_scoring(self):
        review = self.save([finding("B27", 1)])
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "credit",
                                 "finding": where(finding("B27", 2))}])
        rows, bugs, found, _, err = self.score(rulings, expect=1)
        self.assertIn("the review has no finding there", err)
        self.assertIn("nothing was written", err)
        self.assertEqual((rows, bugs, found), ([], [], []))

    def test_a_credit_of_a_bug_the_script_found_is_noted_and_changes_nothing(self):
        hit = finding("B27", None)
        review = self.save([hit])
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "credit", "finding": where(hit)}])
        (row,), (bug,), _, _, err = self.score(rulings)
        self.assertIn("B27 is found on its own lines", err)
        self.assertEqual((row["detected"], row["detected_auto"], row["hand_credited"], row["hand_missed"]),
                         ("1", "1", "", ""))
        self.assertEqual(bug["hand_ruling"], "")

    def test_a_miss_overrules_a_hit_the_script_gave(self):
        # The right line for the wrong reason: the person's ruling is the last word.
        hit = finding("B27", None)
        review = self.save([hit])
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "miss"}])
        (row,), (bug,), (found,), text, _ = self.score(rulings)
        self.assertEqual((row["detected"], row["detected_t2"], row["detected_auto"], row["missed"]),
                         ("0", "0", "1", "B27"))
        self.assertEqual((row["false_positives"], row["false_positives_t2"], row["fp_locations"]),
                         ("1", "1", where(hit)))
        self.assertEqual((row["hand_missed"], row["hand_credited"]), ("B27", ""))
        self.assertEqual((bug["detected"], bug["detected_t2"], bug["detected_auto"], bug["hand_ruling"],
                          bug["check_by_hand"]), ("0", "0", "1", "miss", "0"))
        self.assertEqual((found["tier1_bug"], found["hand_ruling"]), ("B27", "miss:B27"))
        self.assertIn("(the script had matched a finding to it)", text)
        self.assertRegex(text, r"B27\s+0\.00")

    def test_a_finding_can_be_taken_from_the_bug_it_matched_and_credited_to_another(self):
        hit = finding("B03", None)
        review = self.save([hit], bugs=("B03", "B22"), workspace="gauze_all_N18", run="tester-fulldiff-s630")
        rulings = self.rulings([{"review": str(review), "bug": "B22", "ruling": "credit", "finding": where(hit)},
                                {"review": str(review), "bug": "B03", "ruling": "miss"}])
        (row,), bugs, (found,), _, err = self.score(rulings)
        self.assertEqual({b["bug"]: (b["detected"], b["detected_auto"], b["hand_ruling"]) for b in bugs},
                         {"B03": ("0", "1", "miss"), "B22": ("1", "0", "credit")})
        self.assertEqual((row["detected"], row["false_positives"], row["false_positives_t2"]), ("1", "0", "0"))
        self.assertEqual(found["hand_ruling"], "miss:B03 credit:B22")
        self.assertNotIn("also counts", err)

    def test_a_credit_may_name_a_finding_the_script_did_not_list(self):
        # A ruling is not held to the script's near-miss window: any finding of the review can
        # be credited. The summary says which credits were of unlisted findings.
        near, far = finding("B27", 1), {"file": "source/app/proxy.py", "line": 400, "explanation": "x"}
        review = self.save([near, far])
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "credit", "finding": where(far)}])
        (row,), (bug,), found, text, _ = self.score(rulings)
        self.assertEqual((bug["detected"], bug["hand_ruling"], bug["check_by_hand"]), ("1", "credit", "0"))
        self.assertEqual((row["false_positives"], row["fp_locations"]), ("1", where(near)))
        self.assertEqual([f["hand_ruling"] for f in found], ["", "credit:B27"])
        self.assertIn("(a finding the script had not listed for B27)", text)
        # A credit of a listed finding is not marked.
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "credit", "finding": where(near)}])
        self.assertNotIn("had not listed", self.score(rulings)[3])

    def test_one_finding_credited_to_two_bugs_is_recorded_for_both_and_noted(self):
        near = finding("B22", 1)
        review = self.save([near], bugs=("B15", "B22"), workspace="gauze_x_N02", run="tester-two")
        rulings = self.rulings([{"review": str(review), "bug": b, "ruling": "credit", "finding": where(near)}
                                for b in ("B15", "B22")])
        (row,), _, (found,), _, err = self.score(rulings)
        self.assertEqual((row["detected"], row["hand_credited"], row["false_positives"]), ("2", "B15 B22", "0"))
        self.assertEqual(found["hand_ruling"], "credit:B15 credit:B22")
        self.assertIn(f"the finding at {where(near)} is credited to B22 and also counts for B15", err)

    def test_a_ruling_that_cannot_be_applied_stops_the_scoring(self):
        near = finding("B22", 1)
        review = self.save([near], bugs=("B15", "B22"), workspace="gauze_x_N02", run="tester-two")
        ok = {"ruling": "credit", "finding": where(near)}
        for entry, message in (
                ({"review": str(review), "bug": "B9", **ok}, "a ruling is on B9, and this review holds B15 B22"),
                ({"review": str(review), "bug": "B27", **ok}, "a ruling is on B27, and this review holds B15 B22"),
                ({"review": str(review).replace("N02", "N20"), "bug": "B22", **ok},
                 "the ruling on B22 names a review that does not exist"),
                ({"review": "results/tester-tow/gauze_x_N02/r1.json", "bug": "B22", **ok},
                 "the ruling on B22 names a review that does not exist")):
            rows, bugs, _, _, err = self.score(self.rulings([entry]), expect=1)
            self.assertIn(message, err)
            self.assertIn("nothing was written", err)
            self.assertEqual((rows, bugs), ([], []))

    def test_two_scored_reviews_with_one_name_are_reported(self):
        # An archived copy of a run, or a re-run under the same RUN_NAME, has the same last
        # three path parts, so a ruling made for one applies to both.
        near = finding("B27", 1)
        review = self.save([near])
        copy = self.root / "results" / "archive" / RUN / "gauze_B27_N01"
        copy.mkdir(parents=True)
        (copy / "r1.json").write_text(review.read_text())
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "credit", "finding": where(near)}])
        folders = [review.parent.parent, copy.parent]
        _, bugs, _, _, err = self.score(rulings, folders=folders)
        self.assertEqual([b["detected"] for b in bugs], ["1", "1"])
        self.assertIn(f"2 reviews are named {RUN}/gauze_B27_N01/r1.json, and its rulings were applied to each", err)
        # Without a ruling on them, two copies are nobody's concern here.
        self.assertNotIn("reviews are named", self.score(self.rulings([]), folders=folders)[4])

    def test_a_rulings_file_with_a_mistake_is_refused(self):
        self.save([finding("B27", 1)])
        review = f"results/{RUN}/gauze_B27_N01/r1.json"
        credit = {"review": review, "bug": "B27", "ruling": "credit", "finding": "a.py:1"}
        for entries, message in (
                ([{"review": review, "bug": "B27", "ruling": "found"}], 'not "credit" or "miss"'),
                ([{"review": review, "bug": "B27", "ruling": "credit"}], "names the finding it credits"),
                ([{"review": review, "ruling": "miss"}], "no bug"),
                ([credit, {**credit, "ruling": "miss"}], "a second ruling on B27")):
            rows, _, _, _, err = self.score(self.rulings(entries), expect=1)
            self.assertIn(message, err)
            self.assertEqual(rows, [])

    def test_exp_sh_score_applies_the_rulings_file(self):
        near = finding("B27", 1)
        review = self.save([near])
        rulings = self.rulings([{"review": str(review), "bug": "B27", "ruling": "credit", "finding": where(near)}])
        env = {k: v for k, v in os.environ.items() if k != "RUN_NAME"}
        env.update({"USER": "tester", "WORKSPACES_ROOT": str(self.root), "HAND_RULINGS": str(rulings)})
        folder = review.parent.parent
        text = subprocess.run(["bash", str(EXP / "exp.sh"), "score", str(folder)], env=env, check=True,
                              capture_output=True, text=True).stdout
        self.assertIn("1 credited, 0 ruled a miss", text)
        (bug,) = csv.DictReader((folder / "bug_scores.csv").read_text().splitlines())
        self.assertEqual((bug["detected"], bug["detected_auto"], bug["hand_ruling"]), ("1", "0", "credit"))
        # HAND_RULINGS=none: scored without rulings.
        env["HAND_RULINGS"] = "none"
        text = subprocess.run(["bash", str(EXP / "exp.sh"), "score", str(folder)], env=env, check=True,
                              capture_output=True, text=True).stdout
        self.assertNotIn("hand rulings applied", text)
        (bug,) = csv.DictReader((folder / "bug_scores.csv").read_text().splitlines())
        self.assertEqual((bug["detected"], bug["check_by_hand"]), ("0", "1"))

    def test_exp_sh_score_refuses_a_rulings_file_that_is_not_there(self):
        # A misspelled HAND_RULINGS once scored without the rulings and said nothing.
        folder = self.save([finding("B27", 1)]).parent.parent
        env = {k: v for k, v in os.environ.items() if k != "RUN_NAME"}
        env.update({"USER": "tester", "WORKSPACES_ROOT": str(self.root),
                    "HAND_RULINGS": str(self.root / "hand_ruling.json")})
        done = subprocess.run(["bash", str(EXP / "exp.sh"), "score", str(folder)], env=env, check=False,
                              capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("no such file", done.stderr)
        self.assertFalse((folder / "bug_scores.csv").exists())

    def test_the_committed_rulings_file_is_well_formed(self):
        path = EXP / "hand_rulings.json"
        if not path.exists():
            self.skipTest("no hand_rulings.json")
        for (review, bug), ruling in score.load_rulings(path).items():
            self.assertIn(bug, BUGS)
            self.assertRegex(review, r"^[^/]+/gauze_[^/]+/r\d+\.json$")
            self.assertTrue(ruling.get("by"), "a ruling says who made it")


if __name__ == "__main__":
    unittest.main()
