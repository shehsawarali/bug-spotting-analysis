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

Normally run through ../exp.sh build. Direct use:
  python3 build_workspaces.py --repo ../llm-gauze-clean \
      --suite ../llm-gauze-bug-suite/bug_suite.json \
      --out ../../../llm-gauze-workspaces/my-run --index ../state/my-run/index.json \
      --ns 14 18 22 26 30 34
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

HIDDEN = ["tests", "docs", ".github", "CONTRIBUTING.md", "DEVELOPING.md",
          "AGENTS.md", "CLAUDE.md", ".opencode", "opencode.json", "opencode.jsonc"]
TEST_MARKERS = ("/tests/", "/test/", "test_", "_test.py", "conftest")
GIT_ENV = {
    "GIT_AUTHOR_NAME": "dev", "GIT_AUTHOR_EMAIL": "dev@example.com",
    "GIT_COMMITTER_NAME": "dev", "GIT_COMMITTER_EMAIL": "dev@example.com",
    "GIT_AUTHOR_DATE": "2026-10-26T12:00:00", "GIT_COMMITTER_DATE": "2026-10-26T12:00:00",
}


def git(args: list[str], cwd: Path) -> str:
    env = {**os.environ, **GIT_ENV}
    return subprocess.run(["git", *args], cwd=cwd, check=True, env=env,
                          capture_output=True, text=True).stdout


def select_bugs(suite: dict, ids: list[str] | None) -> list[dict]:
    """All bugs, or the ones named in ids."""
    if not ids:
        return list(suite["bugs"])
    bugs = [b for b in suite["bugs"] if b["id"] in ids]
    missing = set(ids) - {b["id"] for b in bugs}
    if missing:
        sys.exit(f"unknown bug ids: {sorted(missing)}")
    return bugs


def build(repo: Path, suite: dict, bugs: list[dict], visible: list[str], pool: list[str],
          n_total: int, clean: bool, out: Path, seed: int, tag: str) -> dict:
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
        # The suite's line numbers must match the built file, or the per-bug "shown" flag
        # would look at the wrong lines.
        for b in bugs:
            lines = (out / b["file"]).read_text().split("\n")
            for x in b.get("shown_lines") or []:
                got = lines[x["line"] - 1].strip() if x["line"] <= len(lines) else None
                if got != x["text"].strip():
                    shutil.rmtree(out)
                    sys.exit(f"{b['id']}: line {x['line']} of {b['file']} is {got!r}, "
                             f"bug_suite.json says {x['text'].strip()!r}")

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
    ap.add_argument("--ids", nargs="+", help="inject only these bugs (default: all)")
    ap.add_argument("--ns", type=int, nargs="+", required=True, help="PR sizes (files) to build")
    ap.add_argument("--clean", action="store_true", help="build clean controls (original bug files)")
    ap.add_argument("--seed", type=int, default=630)
    ap.add_argument("--tag", default="gauze", help="prefix for workspace names")
    ap.add_argument("--force", action="store_true", help="replace workspaces that already exist")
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

    bugs = select_bugs(suite, args.ids)
    bug_files = {b["file"] for b in bugs}
    if len(bug_files) != len(bugs):
        sys.exit("two selected bugs share a file")
    tracked = git(["ls-files"], repo).split()
    visible = [f for f in tracked if not any(f == h or f.startswith(h + "/") for h in HIDDEN)]
    pool = sorted(f for f in visible if f.endswith(".py") and f not in bug_files
                  and not any(m in "/" + f for m in TEST_MARKERS))
    random.Random(args.seed).shuffle(pool)

    k, n_max = len(bugs), len(bugs) + len(pool)
    ns = args.ns
    bad = [n for n in ns if not k <= n <= n_max]
    if bad:
        sys.exit(f"N must be between {k} and {n_max} for this bug set; got {bad}")

    out.mkdir(parents=True, exist_ok=True)
    index_path = args.index.expanduser().resolve() if args.index else out / "index.json"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    for n in ns:
        name = f"{args.tag}_{'custom' if args.ids else 'all'}_N{n:02d}{'_clean' if args.clean else ''}"
        # The reviewer sees its working-directory path in its system prompt, so the
        # folder name must not reveal the size, the bug set or that it's a clean
        # control. The index maps the readable name to this neutral folder.
        ws = out / ("pr-" + hashlib.sha256(f"{out.name}:{name}".encode()).hexdigest()[:10])
        if ws.exists():
            if not args.force:
                print(f"skip {name} (exists; use --force to rebuild)")
                continue
            shutil.rmtree(ws)
        meta = build(repo, suite, bugs, visible, pool, n, args.clean, ws, args.seed, args.tag)
        meta.update({"workspace": name, "dir": ws.name})
        index[name] = meta
        print(f"{name}: {meta['K']} bug + {meta['distractor_count']} distractor files, "
              f"{meta['staged_lines']} lines (~{meta['staged_tokens_est']} tokens)")
    index_path.write_text(json.dumps(index, indent=2))
    print(f"manifest: {index_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
