#!/usr/bin/env python3
"""Build one review workspace per PR size N.

N = total files in the staged diff = K bug files + (N - K) distractor files.
For all 14 bugs on llm-gauze, N runs from 14 (bugs only) to 34 (all non-test
Python files).

Each workspace is a fresh git repo:
  base commit = repo minus hidden files (tests, docs, ...) minus the staged files
  staged diff = the bug files (buggy, or original with --clean) + distractors,
                all added as brand-new files so every staged file looks alike.

Distractors come from one fixed-seed shuffle, so N=20 contains N=19's files
plus one more. An index (--index) records what each workspace staged; it names
the bug files, so keep it away from the workspaces (exp.sh puts it in state/).

Single-bug pull requests: --ids B01 --ns 1 2 4 8 16 34 stages B01's file plus
0, 1, 3, ... distractors, so N can start at 1. The index records, per bug, which
of its context_files are staged (context_staged): a cross-file bug cannot be seen
in a pull request that leaves its context file out.

--context-first puts the selected bugs' context_files at the front of the distractor
order, in the order the suite lists them, ahead of the shuffled rest. For a single bug
that makes N=1 the bug file alone and N=2 the bug file plus its (first) context file,
for every seed, instead of the context file arriving at whatever size the shuffle
gives it. Files that are bug files themselves are already staged and are skipped.

--control-first does the same with the bugs' control_files: for each bug, an unrelated
file close in size to its first context file. It is the comparison run for
--context-first: N=2 adds an unrelated file where the other adds a related one.

--set all is the suite's core group (bugs built to be injected together). Extra and
low-severity bugs are for single-bug pull requests: name them with --ids.

--owner-clone and --run-name (exp.sh passes both) record who built the --out
folder, and refuse a folder that another clone or RUN_NAME built. See
workspace_owner.py.

Normally run through ../exp.sh build. Direct use:
  python3 build_workspaces.py --repo ../llm-gauze-clean \
      --suite ../llm-gauze-bug-suite/bug_suite.json \
      --out ../../../llm-gauze-workspaces/my-run --index ../state/my-run/index.json \
      --set all --ns 14 18 22 26 30 34
  python3 build_workspaces.py ... --ns 14 34 --clean   # clean controls
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspace_owner  # noqa: E402

HIDDEN = ["tests", "docs", ".github", "CONTRIBUTING.md", "DEVELOPING.md",
          "AGENTS.md", "CLAUDE.md", ".opencode", "opencode.json", "opencode.jsonc"]
TEST_MARKERS = ("/tests/", "/test/", "test_", "_test.py", "conftest")
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Shehsawar Ali", "GIT_AUTHOR_EMAIL": "21100070@lums.edu.pk",
    "GIT_COMMITTER_NAME": "Shehsawar Ali", "GIT_COMMITTER_EMAIL": "21100070@lums.edu.pk",
    "GIT_AUTHOR_DATE": "2026-10-26T16:53:17+02:00", "GIT_COMMITTER_DATE": "2026-10-26T16:53:17+02:00",
}


def git(args: list[str], cwd: Path) -> str:
    env = {**os.environ, **GIT_ENV}
    return subprocess.run(["git", *args], cwd=cwd, check=True, env=env,
                          capture_output=True, text=True).stdout


def select_bugs(suite: dict, set_name: str | None, ids: list[str] | None) -> list[dict]:
    """The bugs to inject: the given IDs, or the core group for --set all.

    Only core bugs are built to be injected together (one per file, no shared failing
    test). Extra and low-severity bugs may share a file with a core bug, so `all` leaves
    them out; name them with --ids to build single-bug pull requests.
    """
    if ids:
        bugs = [b for b in suite["bugs"] if b["id"] in ids]
        missing = set(ids) - {b["id"] for b in bugs}
        if missing:
            sys.exit(f"unknown bug ids: {sorted(missing)}")
        return bugs
    return [b for b in suite["bugs"] if b.get("group", "core") == "core"]


def set_tag(set_name: str | None, ids: list[str] | None) -> str:
    """The bug-set part of a workspace name: all, the bug IDs (up to three), or custom."""
    if not ids:
        return set_name or "all"
    return "-".join(ids) if len(ids) <= 3 else "custom"


def workspace_name(tag: str, set_name: str | None, ids: list[str] | None, n: int, clean: bool = False) -> str:
    return f"{tag}_{set_tag(set_name, ids)}_N{n:02d}{'_clean' if clean else ''}"


def stale_names(index: dict, tag: str, set_name: str | None, ids: list[str] | None,
                ns: list[int], clean_ns: list[int]) -> list[str]:
    """Index entries that a design (bug set, sizes, clean-control sizes) does not build.

    run_reviews.py reviews every workspace in the index, so a leftover entry (say from a
    version that named single-bug workspaces gauze_custom_N..) would be reviewed as well.
    """
    expected = ({workspace_name(tag, set_name, ids, n) for n in ns}
                | {workspace_name(tag, set_name, ids, n, clean=True) for n in clean_ns})
    return sorted(set(index) - expected)


def context_staged(bugs: list[dict], staged: list[str]) -> dict:
    """Per bug, the context_files that are in the pull request (staged)."""
    staged_set = set(staged)
    return {b["id"]: [f for f in b.get("context_files") or [] if f in staged_set] for b in bugs}


def context_first(pool: list[str], bugs: list[dict],
                  field: str = "context_files") -> tuple[list[str], int]:
    """pool with the bugs' context files moved to the front, and how many were moved.

    The context files come in the order the suite lists them (bug by bug, no repeats);
    everything else keeps the order it had in pool, so the seeded shuffle still decides
    the rest. A context file that is not in pool (it is one of the bug files, so it is
    staged anyway) is left out.

    field="control_files" moves the bugs' control files instead: the unrelated,
    size-matched file that stands in for the first context file.
    """
    in_pool = set(pool)
    front: list[str] = []
    for b in bugs:
        for f in b.get(field) or []:
            if f in in_pool and f not in front:
                front.append(f)
    return front + [f for f in pool if f not in front], len(front)


def build(repo: Path, suite: dict, bugs: list[dict], visible: list[str], pool: list[str],
          n_total: int, clean: bool, out: Path, seed: int, tag: str, forced: int = 0,
          first_files: str = "") -> dict:
    bug_files = sorted(b["file"] for b in bugs)
    distractors = pool[: n_total - len(bug_files)]
    staged = bug_files + distractors

    out.mkdir(parents=True)
    for f in visible:
        dst = out / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / f, dst)
    if not clean:
        for b in bugs:
            p = out / b["file"]
            text = p.read_text()
            if text.count(b["edit"]["old"]) != 1:
                shutil.rmtree(out)
                sys.exit(f"{b['id']}: edit does not match exactly once")
            p.write_text(text.replace(b["edit"]["old"], b["edit"]["new"]))

    staged_set = set(staged)
    git(["init", "-q", "-b", "main"], out)
    git(["add", "--", *[f for f in visible if f not in staged_set]], out)
    git(["commit", "-q", "-m", "Initial commit"], out)
    git(["add", "--", *staged], out)

    # Sanity: every staged entry is a new file, and exactly the intended set.
    status = git(["diff", "--cached", "--name-status"], out).splitlines()
    if sorted(line.split("\t", 1)[1] for line in status) != sorted(staged) or \
            any(not line.startswith("A\t") for line in status):
        sys.exit(f"{out}: staged diff is not exactly {len(staged)} added files")

    staged_lines = sum((out / f).read_text().count("\n") for f in staged)
    staged_chars = sum(len((out / f).read_text()) for f in staged)
    return {
        "workspace": out.name, "tag": tag, "repo": str(repo), "commit": suite["commit"],
        "N": n_total, "K": len(bug_files), "distractor_count": len(distractors),
        "clean": clean, "bug_ids": [b["id"] for b in bugs], "seed": seed,
        "bug_files": bug_files, "distractors": distractors, "staged": staged,
        # How many leading distractors were put there by --context-first or --control-first,
        # not by the shuffle, and which of the two it was.
        "context_first": min(forced, len(distractors)),
        "first_files": first_files,
        "context_staged": context_staged(bugs, staged),
        "staged_lines": staged_lines, "staged_tokens_est": staged_chars // 4,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", type=Path, required=True, help="pristine clone at the pinned commit")
    ap.add_argument("--suite", type=Path, required=True, help="bug_suite.json")
    ap.add_argument("--out", type=Path, required=True,
                    help="directory to create workspaces in; must be outside every git repo")
    ap.add_argument("--index", type=Path, help="where to write the workspace index "
                    "(default: <out>/index.json; better outside <out>)")
    sel = ap.add_mutually_exclusive_group()
    sel.add_argument("--set", choices=["all"], default="all")
    sel.add_argument("--ids", nargs="+")
    ap.add_argument("--from", dest="n_from", type=int, help="smallest N (default: K)")
    ap.add_argument("--to", dest="n_to", type=int, help="largest N (default: K + all distractors)")
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--ns", type=int, nargs="+", help="explicit list of N values instead of a range")
    ap.add_argument("--clean", action="store_true", help="build clean controls (original bug files)")
    ap.add_argument("--seed", type=int, default=630)
    ap.add_argument("--tag", default="gauze", help="prefix for workspace names")
    ap.add_argument("--force", action="store_true", help="replace workspaces that already exist")
    ap.add_argument("--context-first", action="store_true",
                    help="put the selected bugs' context_files first among the distractors")
    ap.add_argument("--control-first", action="store_true",
                    help="put the selected bugs' control_files first instead: the unrelated, size-matched "
                         "comparison for --context-first")
    ap.add_argument("--owner-clone", help="absolute path of the llm-gauze-experiments folder building "
                    "these workspaces; with --run-name, refuses an --out another clone or RUN_NAME built")
    ap.add_argument("--run-name", help="RUN_NAME of the experiment these workspaces belong to")
    args = ap.parse_args()

    repo, out = args.repo.expanduser().resolve(), args.out.expanduser().resolve()
    suite = json.loads(args.suite.expanduser().read_text())
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    if head != suite["commit"]:
        sys.exit(f"repo HEAD {head or '?'} != pinned commit {suite['commit']}")
    if subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"],
                      capture_output=True, text=True).stdout.strip():
        sys.exit("pristine repo has modifications; reset it first")
    probe = out
    while not probe.exists():
        probe = probe.parent
    top = subprocess.run(["git", "-C", str(probe), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True)
    if top.returncode == 0:
        sys.exit(f"--out {out} is inside the git repo {top.stdout.strip()}. Put workspaces outside "
                 "every repository (e.g. a folder next to your repo) so the reviewer can't reach the bug suite.")

    if args.owner_clone and args.run_name:
        problem = workspace_owner.claim(out, args.owner_clone, args.run_name)
        if problem:
            sys.exit(f"STOP: {problem}")

    bugs = select_bugs(suite, args.set, args.ids)
    bug_files = {b["file"] for b in bugs}
    if len(bug_files) != len(bugs):
        sys.exit("two selected bugs share a file")
    tracked = git(["ls-files"], repo).split()
    visible = [f for f in tracked if not any(f == h or f.startswith(h + "/") for h in HIDDEN)]
    pool = sorted(f for f in visible if f.endswith(".py") and f not in bug_files
                  and not any(m in "/" + f for m in TEST_MARKERS))
    random.Random(args.seed).shuffle(pool)
    forced = 0
    if args.context_first and args.control_first:
        sys.exit("--context-first and --control-first are alternatives; give one")
    if args.context_first or args.control_first:
        field = "control_files" if args.control_first else "context_files"
        missing = sorted({f for b in bugs for f in b.get(field) or []
                          if f not in pool and f not in bug_files})
        if missing:
            sys.exit(f"these {field} are not reviewable source files: {missing}")
        pool, forced = context_first(pool, bugs, field)

    k, n_max = len(bugs), len(bugs) + len(pool)
    ns = args.ns or list(range(args.n_from or k, (args.n_to or n_max) + 1, args.step))
    bad = [n for n in ns if not k <= n <= n_max]
    if bad:
        sys.exit(f"N must be between {k} and {n_max} for this bug set; got {bad}")

    out.mkdir(parents=True, exist_ok=True)
    index_path = args.index.expanduser().resolve() if args.index else out / "index.json"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    for n in ns:
        name = workspace_name(args.tag, args.set, args.ids, n, args.clean)
        # The reviewer sees its working-directory path in its system prompt, so the
        # folder name must not reveal the size, the bug set or that it's a clean
        # control. The index maps the readable name to this neutral folder.
        ws = out / ("pr-" + hashlib.sha256(f"{out.name}:{name}".encode()).hexdigest()[:10])
        if ws.exists():
            if not args.force:
                print(f"skip {name} (exists; use --force to rebuild)")
                continue
            shutil.rmtree(ws)
        first_files = "control" if args.control_first else "context" if args.context_first else ""
        meta = build(repo, suite, bugs, visible, pool, n, args.clean, ws, args.seed, args.tag, forced,
                     first_files)
        meta.update({"workspace": name, "dir": ws.name})
        index[name] = meta
        print(f"{name}: {meta['K']} bug + {meta['distractor_count']} distractor files, "
              f"{meta['staged_lines']} lines (~{meta['staged_tokens_est']} tokens)")
    index_path.write_text(json.dumps(index, indent=2))
    print(f"manifest: {index_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
