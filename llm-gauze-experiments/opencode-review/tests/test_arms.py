#!/usr/bin/env python3
"""Tests for the three arms: fulldiff mode, explicit sizes, and keeping arms apart.

Run from llm-gauze-experiments/:
    python3 -m unittest discover -s opencode-review/tests -v

They need git, bash and python3 only: no OpenCode, no login, no model call.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
EXP = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import build_workspaces as bw  # noqa: E402
import run_reviews as rr  # noqa: E402
import workspace_owner as wo  # noqa: E402

AGENTIC_CONFIG = EXP / "env-setup" / "opencode.json"
FULLDIFF_CONFIG = EXP / "env-setup" / "opencode.fulldiff.json"
AGENTIC_PROMPT = SCRIPTS / "review_prompt.txt"
FULLDIFF_PROMPT = SCRIPTS / "review_prompt_fulldiff.txt"


def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout


def make_workspace(root: Path, files: dict[str, str]) -> Path:
    """A workspace like build_workspaces.py makes: one base commit, then files staged as new."""
    ws = root / "ws"
    ws.mkdir()
    git(ws, "init", "-q", "-b", "main")
    (ws / "base.txt").write_text("base\n")
    git(ws, "add", "base.txt")
    git(ws, "commit", "-q", "-m", "Initial commit")
    for name, text in files.items():
        path = ws / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(ws, "add", "--", *files)
    return ws


class NumberedFile(unittest.TestCase):
    def test_lines_are_numbered_from_one(self):
        block, shown = rr.numbered_file("a/b.py", "x = 1\ny = 2\n")
        self.assertEqual(block, '<file path="a/b.py" lines="2">\n1: x = 1\n2: y = 2\n</file>')
        self.assertEqual(shown, {("a/b.py", 1): "x = 1", ("a/b.py", 2): "y = 2"})

    def test_no_final_newline_keeps_the_last_line(self):
        _, shown = rr.numbered_file("f.py", "a\nb")
        self.assertEqual(shown, {("f.py", 1): "a", ("f.py", 2): "b"})

    def test_blank_lines_keep_their_numbers(self):
        _, shown = rr.numbered_file("f.py", "a\n\n\nb\n")
        self.assertEqual(shown[("f.py", 4)], "b")
        self.assertEqual(len(shown), 4)

    def test_only_newline_ends_a_line(self):
        # A form feed or carriage return inside a line must not shift later line numbers,
        # or they would stop matching git's.
        _, shown = rr.numbered_file("f.py", "a\x0cb\rc\nlast\n")
        self.assertEqual(shown, {("f.py", 1): "a\x0cb\rc", ("f.py", 2): "last"})


class FulldiffPrompt(unittest.TestCase):
    FILES = {"src/one.py": "import os\n\n\ndef f():\n    return 1\n",
             "src/two.py": "A = 1\nB = 2",
             "three.py": "print('x')\n"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = make_workspace(Path(self.tmp.name), self.FILES)
        self.env = dict(os.environ)

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_staged_line_is_in_the_prompt_with_its_git_line_number(self):
        order = ["three.py", "src/one.py", "src/two.py"]
        prompt, shown = rr.fulldiff_prompt("before\n{{PULL_REQUEST}}\nafter\n", self.ws, order, self.env)
        staged = rr.staged_diff(self.ws, self.env)
        self.assertEqual(shown, staged.content)          # same (file, line) -> text as git's diff
        for (path, n), text in staged.content.items():
            self.assertIn(f"\n{n}: {text}\n", prompt)

    def test_files_come_in_the_given_order(self):
        order = ["src/two.py", "three.py", "src/one.py"]
        prompt, _ = rr.fulldiff_prompt("{{PULL_REQUEST}}", self.ws, order, self.env)
        self.assertEqual(re.findall(r'<file path="([^"]+)"', prompt), order)

    def test_template_text_around_the_placeholder_is_kept(self):
        prompt, _ = rr.fulldiff_prompt("HEAD\n{{PULL_REQUEST}}\nTAIL", self.ws, ["three.py"], self.env)
        self.assertTrue(prompt.startswith("HEAD\n<file "))
        self.assertTrue(prompt.endswith("</file>\nTAIL"))
        self.assertNotIn("{{PULL_REQUEST}}", prompt)

    def test_only_the_staged_files_are_included(self):
        prompt, _ = rr.fulldiff_prompt("{{PULL_REQUEST}}", self.ws, ["three.py"], self.env)
        self.assertNotIn("base.txt", prompt)
        self.assertNotIn("src/one.py", prompt)

    def test_placeholder_must_appear_exactly_once(self):
        for template in ("no placeholder", "{{PULL_REQUEST}} {{PULL_REQUEST}}"):
            with self.assertRaises(ValueError):
                rr.fulldiff_prompt(template, self.ws, ["three.py"], self.env)


class ReviewerConfigs(unittest.TestCase):
    def test_fulldiff_reviewer_has_no_tools(self):
        self.assertEqual(rr.fulldiff_problems([FULLDIFF_CONFIG], "reviewer"), [])

    def test_agentic_reviewer_is_rejected_for_fulldiff(self):
        self.assertTrue(rr.fulldiff_problems([AGENTIC_CONFIG], "reviewer"))

    def test_an_allow_anywhere_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "c.json"
            cfg.write_text(json.dumps({"agent": {"reviewer": {"permission": {
                "*": "deny", "bash": {"*": "deny", "git status": "allow"}}}}}))
            problems = rr.fulldiff_problems([cfg], "reviewer")
        self.assertEqual(len(problems), 1)
        self.assertIn("git status", problems[0])

    def test_both_reviewers_pass_the_isolation_check(self):
        for cfg in (AGENTIC_CONFIG, FULLDIFF_CONFIG):
            self.assertEqual(rr.isolation_problems([cfg], "reviewer"), [], cfg.name)

    def test_the_configs_differ_only_in_permissions(self):
        # Same model, sampling, steps and compaction in both arms: only what the reviewer
        # may do differs (and the description, which is not sent to the model).
        a, f = json.loads(AGENTIC_CONFIG.read_text()), json.loads(FULLDIFF_CONFIG.read_text())
        for cfg in (a, f):
            del cfg["agent"]["reviewer"]["permission"]
            del cfg["agent"]["reviewer"]["description"]
        self.assertEqual(a, f)


class Prompts(unittest.TestCase):
    def test_fulldiff_prompt_has_the_placeholder_once_and_agentic_none(self):
        self.assertEqual(FULLDIFF_PROMPT.read_text().count(rr.PR_PLACEHOLDER), 1)
        self.assertNotIn(rr.PR_PLACEHOLDER, AGENTIC_PROMPT.read_text())

    def test_both_prompts_ask_for_the_same_bugs_in_the_same_format(self):
        def shared(text: str) -> list[str]:
            lines = text.splitlines()
            rules = [x for x in lines if x.startswith(("such as", "Do not report"))]
            fmt = lines[lines.index("FINAL message format:"):lines.index("DONE") + 1]
            return rules + fmt
        self.assertEqual(shared(AGENTIC_PROMPT.read_text()), shared(FULLDIFF_PROMPT.read_text()))


class WorkspaceOwner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws_root = Path(self.tmp.name) / "llm-gauze-workspaces" / "run-abc"

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_claim_wins_and_can_be_repeated(self):
        self.assertIsNone(wo.claim(self.ws_root, "/clone/a", "run1"))
        self.assertIsNone(wo.claim(self.ws_root, "/clone/a", "run1"))

    def test_another_clone_is_refused(self):
        wo.claim(self.ws_root, "/clone/a", "run1")
        problem = wo.claim(self.ws_root, "/clone/b", "run1")
        self.assertIn("/clone/a", problem)
        self.assertEqual(json.loads(wo.owner_file(self.ws_root).read_text())["clone"], "/clone/a")

    def test_another_run_name_is_refused(self):
        wo.claim(self.ws_root, "/clone/a", "run1")
        self.assertIn("run1", wo.claim(self.ws_root, "/clone/a", "run2"))

    def test_folders_built_before_owners_existed_are_adopted(self):
        self.ws_root.mkdir(parents=True)                  # workspaces exist, no owner record
        self.assertIsNone(wo.claim(self.ws_root, "/clone/a", "run1"))
        self.assertIsNotNone(wo.claim(self.ws_root, "/clone/b", "run1"))

    def test_the_record_is_outside_every_workspace(self):
        wo.claim(self.ws_root, "/clone/a", "run1")
        record = wo.owner_file(self.ws_root)
        self.assertNotIn(self.ws_root, record.parents)
        self.assertEqual(list(self.ws_root.glob("**/*")) if self.ws_root.exists() else [], [])


class WorkspaceNames(unittest.TestCase):
    def test_set_tag(self):
        self.assertEqual(bw.set_tag("all", None), "all")
        self.assertEqual(bw.set_tag(None, ["B01"]), "B01")
        self.assertEqual(bw.set_tag(None, ["B01", "B03", "B15"]), "B01-B03-B15")
        self.assertEqual(bw.set_tag(None, ["B01", "B03", "B15", "B16"]), "custom")

    def test_workspace_names(self):
        self.assertEqual(bw.workspace_name("gauze", "all", None, 14), "gauze_all_N14")
        self.assertEqual(bw.workspace_name("gauze", None, ["B01"], 1, clean=True), "gauze_B01_N01_clean")

    def test_stale_names_are_the_index_entries_the_design_does_not_build(self):
        stale = bw.stale_names
        index = dict.fromkeys(["gauze_B01_N01", "gauze_B01_N05", "gauze_B01_N01_clean"])
        self.assertEqual(stale(index, "gauze", None, ["B01"], [1, 5], [1]), [])
        # Single-bug workspaces were once named gauze_custom_N..: left in the index, they would
        # be reviewed beside the renamed ones.
        old = dict.fromkeys(["gauze_custom_N01", "gauze_custom_N05"])
        self.assertEqual(stale({**index, **old}, "gauze", None, ["B01"], [1, 5], [1]),
                         ["gauze_custom_N01", "gauze_custom_N05"])
        # Sizes or clean controls the design no longer has.
        self.assertEqual(stale(index, "gauze", None, ["B01"], [1], []), ["gauze_B01_N01_clean", "gauze_B01_N05"])
        # Workspaces not built yet are not stale, and a four-bug set is still named custom.
        self.assertEqual(stale({}, "gauze", "all", None, [14, 18], [14]), [])
        self.assertEqual(stale(old, "gauze", None, ["B01", "B03", "B06", "B08"], [1, 5], []), [])

    def test_context_staged_lists_only_context_files_in_the_pull_request(self):
        bugs = [{"id": "B01", "context_files": ["proxy.py"]},
                {"id": "B03", "context_files": ["classify.py", "proxy.py"]},
                {"id": "B06", "context_files": []}]
        self.assertEqual(bw.context_staged(bugs, ["base.py", "classify.py"]),
                         {"B01": [], "B03": ["classify.py"], "B06": []})


class ContextFirst(unittest.TestCase):
    POOL = ["d.py", "ctx2.py", "a.py", "ctx1.py", "c.py"]            # as the seeded shuffle left it

    def test_context_files_lead_in_suite_order_and_the_rest_keeps_its_order(self):
        bugs = [{"id": "B1", "file": "bug.py", "context_files": ["ctx1.py", "ctx2.py"]}]
        self.assertEqual(bw.context_first(self.POOL, bugs),
                         (["ctx1.py", "ctx2.py", "d.py", "a.py", "c.py"], 2))

    def test_a_bug_without_context_files_changes_nothing(self):
        bugs = [{"id": "B1", "file": "bug.py", "context_files": []}, {"id": "B2", "file": "b2.py"}]
        self.assertEqual(bw.context_first(self.POOL, bugs), (self.POOL, 0))

    def test_a_context_file_that_is_a_bug_file_is_skipped(self):
        # It is not in the pool: it is staged with the bugs at every size already.
        bugs = [{"id": "B1", "file": "bug.py", "context_files": ["other_bug.py", "ctx1.py"]}]
        self.assertEqual(bw.context_first(self.POOL, bugs),
                         (["ctx1.py", "d.py", "ctx2.py", "a.py", "c.py"], 1))

    def test_several_bugs_share_a_context_file_once(self):
        bugs = [{"id": "B1", "file": "b1.py", "context_files": ["ctx2.py"]},
                {"id": "B2", "file": "b2.py", "context_files": ["ctx2.py", "ctx1.py"]}]
        self.assertEqual(bw.context_first(self.POOL, bugs),
                         (["ctx2.py", "ctx1.py", "d.py", "a.py", "c.py"], 2))

    def test_the_result_does_not_depend_on_where_the_shuffle_put_the_context_file(self):
        bugs = [{"id": "B1", "file": "bug.py", "context_files": ["ctx1.py"]}]
        first = {bw.context_first(pool, bugs)[0][0]
                 for pool in (self.POOL, list(reversed(self.POOL)), sorted(self.POOL))}
        self.assertEqual(first, {"ctx1.py"})

    def test_every_context_file_in_the_suite_is_a_source_file_path(self):
        suite = json.loads((EXP / "llm-gauze-bug-suite" / "bug_suite.json").read_text())
        with_context = [b["id"] for b in suite["bugs"] if b.get("context_files")]
        self.assertEqual(with_context, ["B01", "B03", "B15", "B18", "B20", "B21",
                                        "B22", "B25", "B26", "B28", "B32", "B33"])
        for b in suite["bugs"]:
            for f in b.get("context_files") or []:
                self.assertTrue(f.startswith("source/app/") and f.endswith(".py"), (b["id"], f))
                self.assertNotEqual(f, b["file"])


class ArmsStayApart(unittest.TestCase):
    """./exp.sh settings for each arm: no two share a name, a workspaces folder or a results folder."""

    ARMS = {
        "agentic, all bugs": {},
        "fulldiff, all bugs": {"MODE": "fulldiff"},
        "fulldiff, B01": {"MODE": "fulldiff", "BUG_SET": "B01", "N_LIST": "1 2 4 8 16 34"},
        "fulldiff, B03": {"MODE": "fulldiff", "BUG_SET": "B03", "N_LIST": "1 2 4 8 16 34"},
        "agentic, B01": {"BUG_SET": "B01", "N_LIST": "1 34"},
        "agentic, all bugs, seed 632": {"SEED": "632"},
        "fulldiff, all bugs, other model": {"MODE": "fulldiff", "MODEL": "opencode/other-model"},
    }

    def settings(self, overrides: dict) -> dict:
        keys = ("MODEL MODE RUN_NAME BUG_SET CONTEXT_FIRST N_MIN N_MAX N_STEP N_LIST CLEAN_NS SEED ORDER ORDER_KEY "
                "OUTPUT_TOKEN_MAX REPEATS TIMEOUT RETRIES PAUSE WORKSPACES_ROOT").split()
        env = {k: v for k, v in os.environ.items() if k not in keys}
        # The model is pinned: these tests are about how names are built, not about which model
        # experiment.conf currently runs (test_the_model_in_experiment_conf covers that).
        env.update({"USER": "tester", "WORKSPACES_ROOT": self.root, "MODEL": "opencode/qwen3.8-flash",
                    **overrides})
        env = {k: v for k, v in env.items() if v is not None}
        out = subprocess.run(["bash", str(EXP / "exp.sh"), "settings"], env=env, check=True,
                             capture_output=True, text=True).stdout
        return {"name": re.search(r"^Experiment: (\S+)", out, re.M).group(1),
                "workspaces": re.search(r"^\s+workspaces\s+(\S+)$", out, re.M).group(1),
                "results": re.search(r"^\s+results\s+(\S+)$", out, re.M).group(1),
                "text": out}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_arm_gets_its_own_name_and_folders(self):
        got = {arm: self.settings(o) for arm, o in self.ARMS.items()}
        for field in ("name", "workspaces", "results"):
            values = [g[field] for g in got.values()]
            self.assertEqual(len(set(values)), len(values), f"two arms share a {field}: {values}")

    def test_default_arm_keeps_its_earlier_name(self):
        # <you>-<model>-s<seed>: experiments started before the other arms existed still resume.
        self.assertEqual(self.settings({})["name"], "tester-qwen3.8-flash-s630")

    def test_names_say_which_arm(self):
        self.assertEqual(self.settings({"MODE": "fulldiff"})["name"], "tester-qwen3.8-flash-fulldiff-s630")
        self.assertEqual(self.settings({"MODE": "fulldiff", "BUG_SET": "B01"})["name"],
                         "tester-qwen3.8-flash-fulldiff-B01-s630")
        self.assertEqual(self.settings({"BUG_SET": "B01 B03"})["name"], "tester-qwen3.8-flash-B01_B03-s630")

    def test_an_explicit_size_list_is_in_the_name(self):
        # Sizes added later (the single-bug arm's step 2) are a new experiment beside the first.
        first = self.settings({"MODE": "fulldiff", "BUG_SET": "B26", "N_LIST": "1 2 34"})
        later = self.settings({"MODE": "fulldiff", "BUG_SET": "B26", "N_LIST": "4  8 16"})
        self.assertEqual(first["name"], "tester-qwen3.8-flash-fulldiff-B26-n1_2_34-s630")
        self.assertEqual(later["name"], "tester-qwen3.8-flash-fulldiff-B26-n4_8_16-s630")
        for field in ("name", "workspaces", "results"):
            self.assertNotEqual(first[field], later[field])
        control = self.settings({"MODE": "fulldiff", "BUG_SET": "B26", "N_LIST": "2", "CONTEXT_FIRST": "control"})
        self.assertEqual(control["name"], "tester-qwen3.8-flash-fulldiff-control-B26-n2-s630")
        # The N_MIN/N_MAX/N_STEP range is not in the name.
        self.assertEqual(self.settings({"N_MIN": "14", "N_MAX": "22"})["name"], "tester-qwen3.8-flash-s630")

    def test_an_explicit_run_name_is_kept(self):
        self.assertEqual(self.settings({"RUN_NAME": "mine", "MODE": "fulldiff"})["name"], "mine")

    def test_each_mode_uses_its_own_config_and_prompt(self):
        agentic, fulldiff = self.settings({})["text"], self.settings({"MODE": "fulldiff"})["text"]
        self.assertIn("env-setup/opencode.json;", agentic)
        self.assertIn("opencode-review/review_prompt.txt)", agentic)
        self.assertIn("env-setup/opencode.fulldiff.json;", fulldiff)
        self.assertIn("opencode-review/review_prompt_fulldiff.txt)", fulldiff)

    def test_n_list_replaces_the_range(self):
        self.assertIn("1 2 4 8 16 34  (N_LIST", self.settings({"N_LIST": "1 2 4 8 16 34"})["text"])
        self.assertIn("14 to 34, step 4", self.settings({})["text"])

    def test_context_first_is_on_for_one_bug_and_off_otherwise(self):
        on, off = "context files come first", "wherever the seeded order puts them"
        self.assertIn(on, self.settings({"BUG_SET": "B01"})["text"])
        self.assertIn(off, self.settings({})["text"])
        self.assertIn(off, self.settings({"BUG_SET": "B01 B03"})["text"])
        self.assertIn(off, self.settings({"BUG_SET": "B01", "CONTEXT_FIRST": "0"})["text"])
        self.assertIn(on, self.settings({"CONTEXT_FIRST": "1"})["text"])
        with self.assertRaises(subprocess.CalledProcessError):
            self.settings({"CONTEXT_FIRST": "yes"})

    def test_control_files_first_is_its_own_experiment(self):
        control = self.settings({"MODE": "fulldiff", "BUG_SET": "B26", "CONTEXT_FIRST": "control"})
        context = self.settings({"MODE": "fulldiff", "BUG_SET": "B26"})
        self.assertIn("control files come first", control["text"])
        self.assertEqual(control["name"], "tester-qwen3.8-flash-fulldiff-control-B26-s630")
        for field in ("name", "workspaces", "results"):
            self.assertNotEqual(control[field], context[field])

    def test_scores_of_several_experiments_do_not_go_into_the_first_folder(self):
        # ./exp.sh score results/* once wrote the combined tables into whichever folder sorted
        # first, replacing that experiment's own.
        def run(name: str, n: int) -> None:
            folder = Path(self.root) / name / f"gauze_all_N{n}"
            folder.mkdir(parents=True)
            (folder / "r1.json").write_text(json.dumps({"status": "ok", "n": n, "clean": True, "findings": []}))

        run("first", 14)
        run("second", 34)
        first, second, out = (Path(self.root) / d for d in ("first", "second", "out"))
        env = {k: v for k, v in os.environ.items() if k != "RUN_NAME"}
        env.update({"USER": "tester", "WORKSPACES_ROOT": self.root})

        def score(*args: str) -> str:
            return subprocess.run(["bash", str(EXP / "exp.sh"), "score", *args], env=env, check=True,
                                  capture_output=True, text=True).stdout

        text = score("--out", str(out), str(first), str(second))
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["scores.csv"])  # clean reviews: no bug or finding rows
        self.assertEqual(len((out / "scores.csv").read_text().splitlines()), 3)
        self.assertIn(f"wrote {out}/scores.csv", text)
        self.assertEqual([p.name for p in first.iterdir()], ["gauze_all_N14"])
        # One experiment keeps its tables in its own folder.
        score(str(first))
        self.assertTrue((first / "scores.csv").exists())
        self.assertEqual(len((first / "scores.csv").read_text().splitlines()), 2)
        # --out works after the folders too, and a wrong argument is an error message, not a traceback.
        late = Path(self.root) / "late"
        score(str(first), str(second), "--out", str(late))
        self.assertTrue((late / "scores.csv").exists())
        for bad, message in ((["--out"], "--out needs a folder"),
                             ([str(first), str(Path(self.root) / "missing")], "no such results folder"),
                             (["--outt", str(first)], "unknown option")):
            failed = subprocess.run(["bash", str(EXP / "exp.sh"), "score", *bad], env=env, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0, bad)
            self.assertIn(message, failed.stderr)
            self.assertNotIn("Traceback", failed.stderr)

    def test_the_model_in_experiment_conf(self):
        # The second model of the study. Qwen3.8 Flash was the first; its experiments keep their
        # own names, so the two never share a folder.
        default = self.settings({"MODEL": None})
        self.assertEqual(default["name"], "tester-glm-5.3-flash-s630")
        self.assertIn("opencode/glm-5.3-flash", default["text"])
        first = self.settings({"MODEL": "opencode/qwen3.8-flash"})
        for field in ("name", "workspaces", "results"):
            self.assertNotEqual(default[field], first[field])

    def test_both_reviewer_configs_set_the_sampling_and_are_the_same_for_every_model(self):
        # MODEL is passed with --model; the configs hold the sampling settings, which stay as
        # the first model's experiments locked them (their OPENCODE_JSON hashes).
        for name, sha in (("opencode.json", "19bcdc193fa67571"), ("opencode.fulldiff.json", "8d74c2d085060592")):
            path = EXP / "env-setup" / name
            reviewer = json.loads(path.read_text())["agent"]["reviewer"]
            self.assertEqual((reviewer["temperature"], reviewer["top_p"]), (1.0, 0.95), name)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest()[:16], sha, name)

    def test_scores_of_two_models_are_not_pooled(self):
        def run(name: str, model: str) -> Path:
            folder = Path(self.root) / name / "gauze_all_N14_clean"
            folder.mkdir(parents=True)
            (folder / "r1.json").write_text(json.dumps({"status": "ok", "n": 14, "clean": True, "findings": [],
                                                        "model": model}))
            return folder.parent

        qwen = run("tester-qwen3.8-flash-s630", "opencode/qwen3.8-flash")
        glm = run("tester-glm-5.3-flash-s630", "opencode/glm-5.3-flash")
        env = {k: v for k, v in os.environ.items() if k != "RUN_NAME"}
        env.update({"USER": "tester", "WORKSPACES_ROOT": self.root, "HAND_RULINGS": "none"})
        out = Path(self.root) / "out"
        both = subprocess.run(["bash", str(EXP / "exp.sh"), "score", "--out", str(out), str(qwen), str(glm)],
                              env=env, check=False, capture_output=True, text=True)
        self.assertNotEqual(both.returncode, 0)
        self.assertIn("reviews by 2 models (opencode/glm-5.3-flash, opencode/qwen3.8-flash)", both.stderr)
        self.assertFalse((out / "scores.csv").exists())
        subprocess.run(["bash", str(EXP / "exp.sh"), "score", str(glm)], env=env, check=True, capture_output=True)
        header, row = (glm / "scores.csv").read_text().splitlines()
        self.assertEqual(dict(zip(header.split(","), row.split(",")))["model"], "opencode/glm-5.3-flash")

    def test_unknown_mode_is_refused(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.settings({"MODE": "both"})


if __name__ == "__main__":
    unittest.main()
