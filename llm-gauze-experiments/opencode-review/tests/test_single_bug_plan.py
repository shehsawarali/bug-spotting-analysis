"""The single-bug arm's two-step plan: which reviews step 1 holds, and which bugs the
step-2 rule gives the middle sizes. Run from llm-gauze-experiments/:

    python3 -m unittest discover -s opencode-review/tests
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EXP / "opencode-review"))
import score  # noqa: E402
import single_bug_plan as plan  # noqa: E402

SUITE_PATH = EXP / "llm-gauze-bug-suite" / "bug_suite.json"
KNOWN_PATH = EXP / "opencode-review" / "known_issues.json"
SUITE = json.loads(SUITE_PATH.read_text())["bugs"]
KNOWN = json.loads(KNOWN_PATH.read_text())
BUGS = {b["id"]: b for b in SUITE}
SEEDS = [630, 632, 637]


def review(bug: str, n: int, found: bool, **extra) -> dict:
    """A saved review of a single-bug pull request, as run_reviews.py records it."""
    b = BUGS[bug]
    findings = [{"file": b["file"], "line": b["line_range"][0], "explanation": "x"}] if found else []
    return {"status": "ok", "mode": "fulldiff", "n": n, "clean": False, "bug_ids": [bug],
            "findings": findings, "first_files": "context" if b["context_files"] else "",
            "workspace": f"gauze_{bug}_N{n:02d}", "repeat": 1, **extra}


def near(bug: str, n: int, offset: int = 1) -> dict:
    """A review that names a line just below the bug's: missed at tier 1, to check by hand."""
    b = BUGS[bug]
    return review(bug, n, False, findings=[{"file": b["file"], "line": b["line_range"][1] + offset,
                                            "explanation": "x"}])


def ends(bug: str, low: list, high: list) -> list[dict]:
    """Reviews at a bug's two ends: True = found, False = no finding, "near" = a near miss."""
    def one(n, f):
        return near(bug, n) if f == "near" else review(bug, n, f)
    n = plan.low_end(BUGS[bug])
    return [one(n, f) for f in low] + [one(plan.N_ALL, f) for f in high]


def save(root: Path, runs: list[dict], seeds=(630, 632, 637), **settings) -> list[str]:
    """Save reviews as exp.sh does, one results folder per bug and seed with its settings.txt.
    The k-th review of a (bug, N) goes to the k-th seed. Returns the r1.json paths, in order."""
    cfg = {"MODE": "fulldiff", "MODEL": "opencode/qwen3.8-flash", "OPENCODE_VERSION": "1.19.4",
           "OPENCODE_JSON": "aaaa", "REVIEW_PROMPT": "bbbb", "BUG_SUITE": plan.sha16(SUITE_PATH), **settings}
    # Each call makes its own folders, as a separate experiment would.
    tag = f"x{len(list(Path(root).iterdir()))}-" if any(Path(root).iterdir()) else ""
    count, paths = {}, []
    for run in runs:
        bug, n = run["bug_ids"][0], run["n"]
        k = count[bug, n] = count.get((bug, n), -1) + 1
        seed = seeds[k % len(seeds)]
        folder = Path(root) / f"{tag}{cfg['MODEL'].split('/')[-1]}-{bug}-s{seed}-{k // len(seeds)}"
        (folder / run["workspace"]).mkdir(parents=True, exist_ok=True)
        lines = {**cfg, "BUG_SET": bug, "SEED": seed}
        (folder / "settings.txt").write_text("".join(f"{a}={b}\n" for a, b in lines.items()))
        (folder / run["workspace"] / "r1.json").write_text(json.dumps(run))
        paths.append(str(folder / run["workspace"] / "r1.json"))
    return paths


def seen(runs: list[dict], **rulings) -> dict:
    """plan.detections over reviews saved as r0.json, r1.json, ... (--credit/--miss by index)."""
    paths = [Path(f"/results/r{k}.json") for k in range(len(runs))]
    sets = {k: frozenset(paths[i].resolve() for i in v) for k, v in rulings.items()}
    return plan.detections(BUGS, KNOWN, list(zip(paths, runs)), **sets)


class Step1(unittest.TestCase):
    def setUp(self):
        whole = plan.step1(SUITE, SEEDS)
        self.plan = [e for e in whole if e.get("first") != "control"]     # each bug at its sizes
        self.control = [e for e in whole if e.get("first") == "control"]  # the control-file runs
        self.whole = whole

    def test_one_experiment_per_bug_and_seed(self):
        self.assertEqual(sorted((e["bug"], e["seed"]) for e in self.plan),
                         sorted((b["id"], s) for b in SUITE for s in SEEDS))

    def test_every_bug_with_context_files_gets_a_control_file_run_at_n2(self):
        # All of them, on every seed: which bugs get the control is not chosen from results.
        with_context = [b["id"] for b in SUITE if b["context_files"]]
        self.assertEqual(len(with_context), 12)
        self.assertEqual(sorted((e["bug"], e["seed"]) for e in self.control),
                         sorted((i, s) for i in with_context for s in SEEDS))
        for e in self.control:
            self.assertEqual((e["sizes"], e["clean_sizes"]), ((2,), ()))
            self.assertTrue(BUGS[e["bug"]]["control_files"], e["bug"])
        line = plan.command(self.control[0], "opencode/some-model")
        self.assertIn('CONTEXT_FIRST=control N_LIST="2" CLEAN_NS=""', line)

    def test_every_bug_gets_both_ends_and_context_bugs_also_n2(self):
        for e in self.plan:
            expected = (1, 2, 34) if BUGS[e["bug"]]["context_files"] else (1, 34)
            self.assertEqual(e["sizes"], expected, e["bug"])

    def test_one_clean_file_alone_per_distinct_bug_file_on_the_first_seed(self):
        clean = [e for e in self.plan if e["clean_sizes"]]
        self.assertTrue(all(e["seed"] == SEEDS[0] and e["clean_sizes"] == (1,) for e in clean))
        files = [BUGS[e["bug"]]["file"] for e in clean]
        self.assertEqual(sorted(files), sorted({b["file"] for b in SUITE}))

    def test_review_count(self):
        # 13 bugs x 2 sizes + 12 bugs x 3 sizes = 62 per seed, and 18 distinct bug files;
        # then 12 control-file reviews per seed.
        self.assertEqual(plan.reviews(self.plan), 62 * 3 + 18)
        self.assertEqual(plan.reviews(self.control), 12 * 3)
        self.assertEqual((len(self.whole), plan.reviews(self.whole)), (111, 240))
        self.assertEqual(plan.reviews(plan.step1(SUITE, [630])), 62 + 18 + 12)

    def test_a_clean_size_is_always_one_of_the_experiment_s_sizes(self):
        # exp.sh refuses a CLEAN_NS that is not a pull-request size.
        for e in self.whole:
            self.assertLessEqual(set(e["clean_sizes"]), set(e["sizes"]))

    def test_command_sets_every_design_setting(self):
        line = plan.command({"seed": 632, "bug": "B26", "sizes": (1, 2, 34), "clean_sizes": ()},
                            "opencode/some-model")
        for part in ('MODEL=opencode/some-model ', 'MODE=fulldiff', 'REPEATS=1', 'SEED=632', 'BUG_SET=B26',
                     'CONTEXT_FIRST=auto',
                     'N_LIST="1 2 34"', 'CLEAN_NS=""', './exp.sh build && ./exp.sh run --wait'):
            self.assertIn(part, line)
        self.assertNotIn("\n", line)


class Step2Rule(unittest.TestCase):
    def decide(self, bug: str, runs: list[dict], needed: int = 3) -> str:
        return plan.decide(BUGS[bug], seen(runs).get(bug, {}), needed)[0]

    def test_the_low_end_is_n2_with_context_files_and_n1_without(self):
        self.assertEqual(plan.low_end(BUGS["B26"]), 2)
        self.assertEqual(plan.low_end(BUGS["B06"]), 1)

    def test_found_every_time_at_both_ends_is_left_out(self):
        self.assertEqual(self.decide("B06", ends("B06", [True] * 3, [True] * 3)), "no")

    def test_never_found_at_either_end_is_left_out(self):
        self.assertEqual(self.decide("B06", ends("B06", [False] * 3, [False] * 3)), "no")

    def test_anything_else_gets_the_middle_sizes(self):
        for low, high in (([True] * 3, [False] * 3), ([False] * 3, [True] * 3),
                          ([True, True, False], [True] * 3), ([False] * 3, [False, True, False]),
                          ([True, False, True], [False, True, False])):
            self.assertEqual(self.decide("B06", ends("B06", low, high)), "yes", (low, high))

    def test_a_context_bug_is_judged_from_n2_not_n1(self):
        # Missed alone, found once its context file is there and still found at 34: N=1 against
        # N=2 is step 1's own comparison, and nothing between 2 and 34 is left to measure.
        runs = [review("B26", 1, False) for _ in range(3)] + ends("B26", [True] * 3, [True] * 3)
        self.assertEqual(self.decide("B26", runs), "no")
        runs = [review("B26", 1, True) for _ in range(3)] + ends("B26", [True] * 3, [False] * 3)
        self.assertEqual(self.decide("B26", runs), "yes")

    def test_low_severity_bugs_never_get_step_2(self):
        for bug in (b["id"] for b in SUITE if b["group"] == "low-severity"):
            self.assertEqual(self.decide(bug, ends(bug, [True] * 3, [False] * 3)), "no")

    def test_too_few_reviews_at_an_end_is_not_decided(self):
        self.assertEqual(self.decide("B06", ends("B06", [True] * 3, [False] * 2)), "undecided")
        self.assertEqual(self.decide("B06", []), "undecided")
        self.assertEqual(self.decide("B06", ends("B06", [True] * 2, [False] * 2), needed=2), "yes")

    def test_more_reviews_at_an_end_than_expected_is_not_decided_either(self):
        # A fourth review (a repeat, a second experiment on a seed) must not tip the rule.
        runs = ends("B06", [True] * 3, [True] * 3)
        self.assertEqual(self.decide("B06", runs), "no")
        verdict, reason = plan.decide(BUGS["B06"], seen(runs + [review("B06", 34, False)])["B06"], 3)
        self.assertEqual((verdict, reason), ("undecided", "N=34 has 4 reviews, not 3"))

    def test_a_finding_at_an_accepted_location_counts_as_found(self):
        loc = BUGS["B22"]["accepted_locations"][0]
        hit = {"findings": [{"file": loc["file"], "line": loc["line"], "explanation": "x"}]}
        runs = [review("B22", n, False, **hit) for n in (2, 34) for _ in range(3)]
        self.assertEqual(self.decide("B22", runs), "no")
        self.assertIn("every run", plan.decide(BUGS["B22"], seen(runs)["B22"], 3)[1])

    def test_other_arms_controls_and_control_file_runs_are_ignored(self):
        good = ends("B26", [True] * 3, [True] * 3)
        noise = [review("B26", 34, False, mode="agentic"),
                 review("B26", 34, False, clean=True, bug_ids=[]),
                 review("B26", 2, False, first_files="control"),
                 review("B26", 34, False, bug_ids=["B01", "B26"])]
        self.assertEqual(self.decide("B26", good + noise), "no")

    def test_step2_plans_three_middle_sizes_per_picked_bug_and_seed(self):
        runs = (ends("B06", [True] * 3, [False] * 3) + ends("B08", [True] * 3, [True] * 3)
                + ends("B15", [True] * 3, [False] * 3))
        entries, decisions = plan.step2(SUITE, seen(runs), SEEDS, 3)
        self.assertEqual([(e["bug"], e["seed"], e["sizes"], e["clean_sizes"]) for e in entries],
                         [("B06", s, (4, 8, 16), ()) for s in SEEDS])
        self.assertEqual(plan.reviews(entries), 9)
        verdicts = {i: v for i, v, _ in decisions}
        self.assertEqual((verdicts["B06"], verdicts["B08"], verdicts["B15"], verdicts["B10"]),
                         ("yes", "no", "no", "undecided"))


class NearMisses(unittest.TestCase):
    """A review that missed the bug's lines but has a finding beside them may have found it."""

    def decide(self, bug: str, runs: list[dict], **rulings) -> tuple[str, str]:
        return plan.decide(BUGS[bug], seen(runs, **rulings).get(bug, {}), 3)

    def states(self, bug: str, runs: list[dict]) -> list[str]:
        return [state for by_n in [seen(runs).get(bug, {})] for n in sorted(by_n) for state, _, _ in by_n[n]]

    def test_a_finding_just_below_the_bug_line_is_to_check_not_missed(self):
        for bug in ("B06", "B27", "B28"):  # the wrong value is set on the bug line and used below it
            self.assertEqual(self.states(bug, [near(bug, 1), review(bug, 1, False), review(bug, 1, True)]),
                             ["check", "missed", "found"], bug)

    def test_how_near(self):
        self.assertEqual(self.states("B06", [near("B06", 1, score.NEAR), near("B06", 1, score.NEAR + 1),
                                             near("B06", 1, -score.NEAR - 1)]), ["check", "missed", "missed"])
        other_file = review("B06", 1, False, findings=[{"file": BUGS["B08"]["file"], "line": 90, "explanation": "x"}])
        self.assertEqual(self.states("B06", [other_file]), ["missed"])

    def test_a_finding_beside_an_accepted_location_is_to_check(self):
        # B22's other side is verdicts.py:67. One line off it is a near miss of B22, as one line
        # off its own line in telemetry.py is.
        beside = {"file": "source/app/remediation/verdicts.py", "line": 66, "explanation": "x"}
        self.assertEqual(self.states("B22", [review("B22", 2, False, findings=[beside]), near("B22", 2)]),
                         ["check", "check"])

    def test_a_finding_on_a_known_symptom_line_is_to_check(self):
        symptom = next(k for k in KNOWN if k.get("kind") == "symptom" and k.get("of") == "B26")
        line = (symptom.get("lines") or [symptom["line"]])[0]
        run = review("B26", 34, False, findings=[{"file": symptom["file"], "line": line, "explanation": "x"}])
        self.assertEqual(self.states("B26", [run]), ["check"])

    def test_a_bug_whose_decision_hangs_on_a_near_miss_gets_no_commands(self):
        # Found alone every time; among 34 files found twice and once named a line too low.
        # Credited, the bug is found everywhere and left out; not credited, it moved.
        runs = ends("B06", [True] * 3, [True, True, "near"])
        verdict, reason = self.decide("B06", runs)
        self.assertEqual(verdict, "check")
        self.assertIn("/results/r5.json (loop.py:91)", reason)
        entries, decisions = plan.step2(SUITE, seen(runs), SEEDS, 3)
        self.assertEqual(entries, [])
        self.assertEqual(self.decide("B06", runs, credit=[5])[0], "no")
        self.assertEqual(self.decide("B06", runs, miss=[5])[0], "yes")

    def test_a_near_miss_that_cannot_change_the_decision_is_only_noted(self):
        verdict, reason = self.decide("B06", ends("B06", [True] * 3, ["near", False, False]))
        self.assertEqual(verdict, "yes")
        self.assertIn("1 unchecked near miss(es) would not change this", reason)
        # Never found on its lines, but named nearby at both ends: could be "found every time".
        self.assertEqual(self.decide("B06", ends("B06", ["near"] * 3, ["near"] * 3))[0], "check")
        self.assertEqual(self.decide("B06", ends("B06", ["near", False, False], [False] * 3))[0], "check")

    def test_score_and_the_picker_agree_on_what_to_check(self):
        run = near("B27", 34)
        found, check = score.outcome(BUGS, KNOWN, run)
        self.assertEqual((found, check), (set(), {"B27": [f"{BUGS['B27']['file']}:121"]}))
        # Found on its lines as well: the other finding is just another finding.
        both = review("B27", 34, True)
        both["findings"] += near("B27", 34)["findings"]
        self.assertEqual(score.outcome(BUGS, KNOWN, both), ({"B27"}, {}))


class CommandLine(unittest.TestCase):
    def run_plan(self, *args: str, model: str | None = None) -> str:
        # MODEL in the environment is what ./exp.sh would run; None leaves experiment.conf's default.
        env = {k: v for k, v in os.environ.items() if k != "MODEL"}
        if model:
            env["MODEL"] = model
        return subprocess.run([sys.executable, str(EXP / "opencode-review" / "single_bug_plan.py"), *args],
                              check=True, capture_output=True, text=True, env=env).stdout

    def test_step1_prints_one_command_per_experiment_and_a_comment_with_the_count(self):
        lines = self.run_plan("step1", model="opencode/some-model").splitlines()
        self.assertEqual(lines[0], "# step 1 for MODEL=opencode/some-model: 111 experiments, 240 reviews "
                                   "(186 of a bug at its sizes, 18 clean controls, 36 with the control file at N=2)")
        self.assertEqual(len(lines), 112)
        self.assertEqual(sum("CONTEXT_FIRST=control" in line for line in lines), 36)
        self.assertTrue(all(line.startswith("(export MODEL=opencode/some-model MODE=fulldiff ")
                            for line in lines[1:]))

    def test_every_step1_line_names_the_model_it_runs(self):
        # A saved plan once took its model from experiment.conf when it was run, so the first
        # model's plan, run again after the default moved on, ran the second model.
        conf = self.run_plan("step1").splitlines()                      # experiment.conf's default
        self.assertTrue(all("MODEL=opencode/glm-5.3-flash " in line for line in conf[1:]), conf[1])
        asked = self.run_plan("step1", "--model", "opencode/other", model="opencode/some-model").splitlines()
        self.assertTrue(all("MODEL=opencode/other " in line for line in asked[1:]))

    def test_a_model_name_that_would_break_the_shell_line_is_refused(self):
        failed = subprocess.run([sys.executable, str(EXP / "opencode-review" / "single_bug_plan.py"), "step1",
                                 "--model", "opencode/x; rm -rf ."], check=False, capture_output=True, text=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("cannot carry safely", failed.stderr)
        self.assertNotIn("(export", failed.stdout)

    def test_step2_marks_a_bug_to_check_and_takes_a_ruling(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = save(tmp, ends("B06", [True] * 3, [True, True, "near"]))
            folders = sorted(str(p) for p in Path(tmp).iterdir())
            out = self.run_plan("step2", *folders)
            self.assertIn(f"# B06  check      found 3/3 at N=1 and 2/3 at N=34; depends on {paths[5]} (loop.py:91)", out)
            self.assertIn("1 bugs to check by hand", out)
            self.assertNotIn("(export", out)
            credited = self.run_plan("step2", *folders, "--credit", paths[5])
            self.assertIn("# B06  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)", credited)
            self.assertIn(f"# credited by hand: {paths[5]}", credited)
            ruled = self.run_plan("step2", *folders, "--miss", paths[5])
            self.assertEqual(ruled.count('BUG_SET=B06 CONTEXT_FIRST=auto N_LIST="4 8 16"'), 3)
            self.assertIn(f"# ruled a miss by hand: {paths[5]}", ruled)
            # A ruling on a review that has nothing to check is refused.
            with self.assertRaises(subprocess.CalledProcessError):
                self.run_plan("step2", *folders, "--credit", paths[0])

    def test_step2_reads_saved_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, ends("B06", [True] * 3, [False] * 3) + ends("B08", [True] * 3, [True] * 3))
            failed = Path(tmp) / "qwen3.8-flash-B08-s630-0" / "gauze_B08_N02"
            failed.mkdir()
            (failed / "r1.json").write_text(json.dumps({**review("B08", 2, False), "status": "timeout"}))
            out = self.run_plan("step2", *sorted(str(p) for p in Path(tmp).iterdir())).splitlines()
        commands = [line for line in out if not line.startswith("#")]
        self.assertEqual(len(commands), 3)
        self.assertTrue(all('BUG_SET=B06 CONTEXT_FIRST=auto N_LIST="4 8 16" CLEAN_NS=""' in line for line in commands))
        self.assertIn("# B06  yes        found 3/3 at N=1 and 0/3 at N=34", out)
        self.assertIn("# B08  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)", out)
        # A review that failed is reported, not counted.
        self.assertTrue(any(line.startswith("# skip ") and "timeout" in line for line in out))


class OnlyStepOne(unittest.TestCase):
    """step2 counts the step-1 reviews it was asked about, and nothing else in results/."""

    BASE = ends("B06", [True] * 3, [True] * 3)  # found everywhere: left out of step 2

    def run_plan(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(EXP / "opencode-review" / "single_bug_plan.py"), *args],
                              capture_output=True, text=True)

    def b06(self, tmp: str, *extra: str) -> tuple[str, str]:
        result = self.run_plan("step2", *sorted(str(p) for p in Path(tmp).iterdir()), *extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return next(line for line in result.stdout.splitlines() if line.startswith("# B06 ")), result.stdout

    def test_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE)
            line, out = self.b06(tmp)
        self.assertEqual(line, "# B06  no         found in every run at both ends (3/3 at N=1 and 3/3 at N=34)")
        self.assertIn("# counted: 3 folders, MODEL=opencode/qwen3.8-flash, OPENCODE_VERSION=1.19.4", out)

    def test_a_review_on_another_seed_is_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE)
            save(tmp, [review("B06", 34, False)], seeds=(999,))
            line, out = self.b06(tmp)
        self.assertIn("3/3 at N=1 and 3/3 at N=34", line)
        self.assertRegex(out, r"# not counted: \S+-B06-s999-0 \(seed 999 is not one of --seeds\)")

    def test_a_review_made_with_another_suite_is_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE[:5])
            save(tmp, [review("B06", 34, False)], seeds=(637,), BUG_SUITE="0123456789abcdef")
            line, out = self.b06(tmp)
        self.assertIn("undecided  N=34 has 2 reviews, not 3", line)
        self.assertIn("(made with another version of the bug suite)", out)

    def test_two_models_need_a_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE)
            save(tmp, ends("B06", [True] * 3, [False] * 3), MODEL="opencode/other-model")
            folders = sorted(str(p) for p in Path(tmp).iterdir())
            refused = self.run_plan("step2", *folders)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("more than one reviewer setup", refused.stderr)
            self.assertIn("MODEL=opencode/other-model", refused.stderr)
            self.assertEqual(refused.stdout, "")
            one, _ = self.b06(tmp, "--model", "opencode/qwen3.8-flash")
            other, out = self.b06(tmp, "--model", "opencode/other-model")
        self.assertIn("no         found in every run", one)
        self.assertIn("yes        found 3/3 at N=1 and 0/3 at N=34", other)
        self.assertEqual(out.count("# not counted: "), 3)  # the first model's three folders
        # The plan runs the model whose step 1 it counted.
        self.assertEqual(out.count("(export MODEL=opencode/other-model MODE=fulldiff "), 3)

    def test_a_step2_plan_runs_the_model_of_its_step1_whatever_the_shell_says(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, ends("B06", [True] * 3, [False] * 3), MODEL="opencode/other-model")
            folders = sorted(str(p) for p in Path(tmp).iterdir())
            out = subprocess.run([sys.executable, str(EXP / "opencode-review" / "single_bug_plan.py"), "step2",
                                  *folders], env={**os.environ, "MODEL": "opencode/qwen3.8-flash"}, check=True,
                                 capture_output=True, text=True).stdout
        commands = [line for line in out.splitlines() if line.startswith("(export")]
        self.assertEqual(len(commands), 3)
        self.assertTrue(all(line.startswith("(export MODEL=opencode/other-model ") for line in commands))

    def test_another_prompt_or_config_is_another_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE)
            save(tmp, [review("B06", 34, False)], seeds=(630,), REVIEW_PROMPT="cccc")
            refused = self.run_plan("step2", *sorted(str(p) for p in Path(tmp).iterdir()))
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("REVIEW_PROMPT=cccc", refused.stderr)

    def test_a_second_experiment_on_a_counted_seed_leaves_the_bug_undecided(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE + [review("B06", 34, False)])  # a fourth N=34 review, on seed 630 again
            line, _ = self.b06(tmp)
        self.assertEqual(line, "# B06  undecided  N=34 has 4 reviews, not 3")

    def test_other_arms_and_stray_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE)
            save(tmp, [review("B06", 34, False)], seeds=(630,), MODE="agentic")
            stray = Path(tmp) / "notes"
            (stray / "gauze_B06_N34").mkdir(parents=True)
            (stray / "gauze_B06_N34" / "r1.json").write_text(json.dumps(review("B06", 34, False)))
            line, out = self.b06(tmp)
        self.assertIn("3/3 at N=1 and 3/3 at N=34", line)
        self.assertRegex(out, r"# not counted: \S+/notes \(no settings.txt")
        self.assertEqual(out.count("# not counted: "), 1)  # the agentic folder is another arm: no line

    def test_folder_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            save(tmp, self.BASE)
            folders = sorted(Path(tmp).iterdir())
            sha = plan.sha16(SUITE_PATH)
            self.assertEqual(plan.step1_folders(folders, [630, 632, 637], sha), (folders, []))
            kept, left = plan.step1_folders(folders, [630], sha)
            self.assertEqual(([f.name for f in kept], len(left)), (["qwen3.8-flash-B06-s630-0"], 2))
            self.assertEqual(plan.step1_folders(folders, [630, 632, 637], "other")[0], [])
            self.assertEqual(len(plan.setups(folders)), 1)


class ScoreSummary(unittest.TestCase):
    """score.py keeps low-severity bugs apart and flags sizes that hold only some bugs."""

    def score(self, runs: list[dict], tables: dict | None = None) -> str:
        """score.py's summary; with tables, also its three CSV files as lists of rows."""
        with tempfile.TemporaryDirectory() as tmp:
            for k, run in enumerate(runs):
                folder = Path(tmp) / f"w{k}"
                folder.mkdir()
                (folder / "r1.json").write_text(json.dumps(run))
            flags = {"reviews": "--csv", "bugs": "--bug-csv", "findings": "--findings-csv"}
            out, argv = io.StringIO(), sys.argv
            sys.argv = ["score.py", str(SUITE_PATH), str(KNOWN_PATH), tmp]
            for name, flag in flags.items():
                sys.argv += [flag, str(Path(tmp) / f"{name}.csv")]
            try:
                with contextlib.redirect_stdout(out):
                    self.assertEqual(score.main(), 0)
            finally:
                sys.argv = argv
            if tables is not None:
                for name in flags:
                    file = Path(tmp) / f"{name}.csv"
                    text = file.read_text() if file.exists() else ""
                    tables[name] = list(csv.DictReader(text.splitlines()))
        return out.getvalue()

    def test_a_finding_near_a_missed_bug_is_listed_for_a_check_by_hand(self):
        tables: dict = {}
        out = self.score([near("B27", 34), review("B06", 34, True), review("B08", 34, False)], tables)
        where = f"B27:{BUGS['B27']['file']}:121"
        self.assertIn("unmatched findings within 10 lines of a missed bug", out)
        self.assertRegex(out, rf"\n  \S+/w0/r1\.json: {re.escape(where)}\n")
        by_bug = {r["bug"]: r for r in tables["bugs"]}
        self.assertEqual([by_bug[b]["check_by_hand"] for b in ("B27", "B06", "B08")], ["1", "0", "0"])
        self.assertEqual(by_bug["B27"]["detected"], "0")  # nothing is credited automatically
        review_row = next(r for r in tables["reviews"] if r["bug_ids"] == "B27")
        self.assertEqual((review_row["near_misses"], review_row["false_positives"]), (where, "1"))
        self.assertEqual([r["near_bug"] for r in tables["findings"] if r["line"] == "121"], ["B27"])

    def test_a_finding_near_a_bug_that_was_found_is_not_listed(self):
        both = review("B27", 34, True)
        both["findings"] += near("B27", 34)["findings"]
        tables: dict = {}
        out = self.score([both], tables)
        self.assertNotIn("unmatched findings", out)
        self.assertEqual(tables["bugs"][0]["check_by_hand"], "0")
        self.assertEqual({r["near_bug"] for r in tables["findings"]}, {""})

    def test_a_symptom_line_of_a_missed_bug_is_also_to_check(self):
        symptom = next(k for k in KNOWN if k.get("kind") == "symptom" and k.get("of") == "B26")
        line = (symptom.get("lines") or [symptom["line"]])[0]
        run = review("B26", 34, False, findings=[{"file": symptom["file"], "line": line, "explanation": "x"}])
        tables: dict = {}
        self.score([run], tables)
        self.assertEqual(tables["bugs"][0]["check_by_hand"], "1")
        self.assertEqual(tables["reviews"][0]["near_misses"], "")  # listed under symptom_hits instead
        self.assertTrue(tables["reviews"][0]["symptom_hits"].startswith("B26:"))

    def test_low_severity_bugs_get_their_own_summary(self):
        out = self.score([review("B06", 1, True), review("B06", 34, True),
                          review("B15", 1, True), review("B15", 34, False)])
        main, low = "[fulldiff, 1 bug per pull request]", "[fulldiff, 1 bug per pull request, low-severity bugs]"
        self.assertEqual(out.count(f"mean recall by N, with coverage {main}:"), 1)
        self.assertEqual(out.count(f"mean recall by N, with coverage {low}:"), 1)
        main_part = out.split(f"per-bug detection rate by N (tier 1) {main}:")[1].split("mean recall")[0]
        self.assertIn("B06", main_part)
        self.assertNotIn("B15", main_part)
        # B06's miss-free recall is not pulled down by B15's miss at N=34.
        self.assertRegex(out.split(low)[0], r"\n\s+34\s+1\.000")

    def test_a_review_of_a_bug_the_suite_does_not_have_is_skipped_not_scored(self):
        # Results made with the first suite name B19, which was retired.
        old = {**review("B06", 14, True), "bug_ids": ["B06", "B19"], "mode": "agentic"}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = self.score([old, review("B08", 1, False)])
        self.assertIn("reviewed B19, not in this bug suite", err.getvalue())
        self.assertNotIn("B06", out)
        self.assertIn("B08", out)

    def test_control_file_runs_get_their_own_summary(self):
        # Same bug, same N=2, another second file: averaged together they would hide the contrast.
        context = [review("B26", 2, True) for _ in range(3)]
        control = [review("B26", 2, False, first_files="control") for _ in range(3)]
        tables: dict = {}
        out = self.score(context + control, tables)
        plain = "[fulldiff, 1 bug per pull request]"
        marked = "[fulldiff, 1 bug per pull request, control file first]"
        self.assertRegex(out.split(f"mean recall by N, with coverage {plain}:")[1], r"\n\s+2\s+1\.000")
        self.assertRegex(out.split(f"mean recall by N, with coverage {marked}:")[1], r"\n\s+2\s+0\.000")
        self.assertEqual(sorted(r["first_files"] for r in tables["reviews"]), ["context"] * 3 + ["control"] * 3)

    def test_one_arm_keeps_the_plain_headings(self):
        out = self.score([review("B06", 1, True), review("B08", 1, False)])
        self.assertIn("mean recall by N, with coverage:", out)
        self.assertNotIn("low-severity", out)
        self.assertNotIn("note:", out)

    def test_sizes_that_hold_only_some_bugs_are_flagged(self):
        out = self.score([review("B06", 1, True), review("B08", 1, False), review("B06", 4, False),
                          review("B06", 34, True), review("B08", 34, False)])
        self.assertIn("note: not every size has the same bugs (N=4: 1 of 2).", out)


if __name__ == "__main__":
    unittest.main()
