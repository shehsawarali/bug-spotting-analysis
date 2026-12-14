#!/usr/bin/env python3
"""Re-run the validation of the bug suite against a clean llm-gauze checkout.

Usage:
    python validate.py <clean-repo> [--ids B22 B23 ...] [--jobs 4] [--python /path/to/python]

Needs llm-gauze's dependencies plus pytest, ruff and mypy installed for the interpreter
given by --python (default: the one running this script):

    pip install -r <clean-repo>/requirements.lock
    pip install pytest==8.3.4 pytest-cov==6.0.0 ruff==0.16.10 mypy==2.4.0

Never touches <clean-repo>: every check runs on a throwaway copy, with llm-gauze's DATA_DIR
(where it creates its recording folder on import, /data by default) set inside that copy.
For each bug, applied alone:
  - ruff check and ruff format --check stay clean
  - mypy reports no errors
  - the failing tests are exactly the bug's failing_tests (so at least one fails)
Then, unless --ids is given:
  - the clean copy passes every test (upstream plus test_zz_repro.py)
  - the core bugs applied together fail exactly the union of their failing_tests, and no
    test belongs to two core bugs (no core bug masks or interacts with another)
  - accepted_locations, context_files and control_files point at real lines and files

Each run of the test suite takes about a minute; --jobs runs several bugs at once.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE / "bug_suite.json"
REPRO = HERE / "test_zz_repro.py"
SKIP = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache")


def run_checks(repo: Path, python: str, bugs: list[dict]) -> dict:
    """Apply bugs to a copy of repo; return static-check problems and the failing tests."""
    tmp = Path(tempfile.mkdtemp(prefix="gauze-validate-"))
    work = tmp / "repo"
    try:
        shutil.copytree(repo, work, ignore=SKIP)
        for bug in bugs:
            path = work / bug["file"]
            text = path.read_text()
            if text.count(bug["edit"]["old"]) != 1:
                return {"problems": [f"{bug['id']}: edit matches {text.count(bug['edit']['old'])} times"],
                        "failed": []}
            path.write_text(text.replace(bug["edit"]["old"], bug["edit"]["new"]))
        shutil.copy(REPRO, work / "tests" / REPRO.name)

        # llm-gauze creates its recording folder (DATA_DIR, default /data) when app.main is
        # imported, which the tests do. Where / is read-only (macOS) that fails test
        # collection, and elsewhere it would write outside the copy; so point it inside.
        env = {**os.environ, "DATA_DIR": str(tmp / "data")}

        def tool(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run([python, "-m", *args], cwd=work, capture_output=True, text=True, env=env)

        problems = []
        if tool("ruff", "check", "source").returncode:
            problems.append("ruff check reports problems")
        if tool("ruff", "format", "--check", "source").returncode:
            problems.append("ruff format would change a file")
        if tool("mypy", "source").returncode:
            problems.append("mypy reports errors")
        tests = tool("pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", "-W", "ignore",
                     "-rfE", "--tb=no")
        lines = tests.stdout.strip().splitlines()
        failed = sorted(line.split(" ")[1] for line in lines if line.startswith("FAILED "))
        if any(line.startswith("ERROR ") for line in lines) or not lines:
            problems.append("pytest reported errors: " + (lines[-1] if lines else tests.stderr[-200:]))
        return {"problems": problems, "failed": failed, "summary": lines[-1] if lines else ""}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def static_problems(repo: Path, bugs: list[dict]) -> list[str]:
    """Checks that need the files but not the test suite."""
    out = []
    for bug in bugs:
        for field in ("context_files", "control_files"):
            for f in bug.get(field) or []:
                if not (repo / f).is_file():
                    out.append(f"{bug['id']}: {field} names {f}, which is not in the repository")
        if bug.get("control_files") and not bug.get("context_files"):
            out.append(f"{bug['id']}: control_files without context_files")
        for loc in bug.get("accepted_locations") or []:
            path = repo / loc["file"]
            lo, hi = loc.get("lines") or (loc["line"], loc["line"])
            if not path.is_file() or hi > len(path.read_text().split("\n")):
                out.append(f"{bug['id']}: accepted location {loc['file']}:{lo} does not exist")
        # shown_lines must be what the buggy file really holds on those lines.
        text = (repo / bug["file"]).read_text()
        buggy = text.replace(bug["edit"]["old"], bug["edit"]["new"]).split("\n")
        for shown in bug["shown_lines"]:
            if buggy[shown["line"] - 1].strip() != shown["text"]:
                out.append(f"{bug['id']}: shown_lines {shown['line']} is not {shown['text']!r}")
        if len(buggy) - (buggy[-1] == "") != bug["file_lines"]:
            out.append(f"{bug['id']}: file_lines is {bug['file_lines']}, the buggy file has "
                       f"{len(buggy) - (buggy[-1] == '')}")
    core = [b["file"] for b in bugs if b["group"] == "core"]
    out += [f"two core bugs share {f}" for f, n in Counter(core).items() if n > 1]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("repo", type=Path, help="clean llm-gauze checkout at the pinned commit")
    ap.add_argument("--ids", nargs="+", help="validate only these bugs, each alone")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--python", default=sys.executable)
    args = ap.parse_args()

    suite = json.loads(SUITE.read_text())
    repo = args.repo.expanduser().resolve()
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True)
    if head.stdout.strip() != suite["commit"]:
        sys.exit(f"{repo} is not at the pinned commit {suite['commit']}")
    bugs = [b for b in suite["bugs"] if not args.ids or b["id"] in args.ids]
    bad = 0

    for problem in static_problems(repo, suite["bugs"]):
        print("FAIL", problem)
        bad += 1

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = list(pool.map(lambda b: run_checks(repo, args.python, [b]), bugs))
    for bug, res in zip(bugs, results):
        problems = list(res["problems"])
        if res["failed"] != sorted(bug["failing_tests"]):
            problems.append(f"failing tests differ from failing_tests: {res['failed']}")
        if not res["failed"]:
            problems.append("no test fails")
        print(f"{'FAIL' if problems else 'ok  '} {bug['id']} ({bug['group']}): "
              f"{len(res['failed'])} failing test(s)" + "".join(f"\n     - {p}" for p in problems))
        bad += bool(problems)

    if not args.ids:
        clean = run_checks(repo, args.python, [])
        if clean["problems"] or clean["failed"]:
            print("FAIL clean repository:", clean["problems"], clean["failed"])
            bad += 1
        else:
            print(f"ok   clean repository: {clean['summary']}")

        core = [b for b in suite["bugs"] if b["group"] == "core"]
        together = run_checks(repo, args.python, core)
        owners = Counter(t for b in core for t in b["failing_tests"])
        union = sorted(owners)
        shared = sorted(t for t, n in owners.items() if n > 1)
        if together["problems"] or together["failed"] != union or shared:
            print("FAIL core bugs together:", together["problems"],
                  f"{len(together['failed'])} failing, union is {len(union)}, shared: {shared}")
            bad += 1
        else:
            print(f"ok   {len(core)} core bugs together: {len(union)} failing tests, the union of the "
                  "individual failures, none shared")

    print("\nall checks passed" if not bad else f"\n{bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
