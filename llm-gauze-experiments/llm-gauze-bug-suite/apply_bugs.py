"""Inject llm-gauze bugs from bug_suite.json into a checkout.

Usage:
    python apply_bugs.py <repo> --ids B01 B15 B13    # a chosen subset
    python apply_bugs.py <repo> --set all            # the 14 core bugs

`--set all` is the core group: the bugs built to be injected together. Extra and
low-severity bugs can share a file with a core bug, so apply them by ID, one at a time.

The checkout must be at the pinned commit with an unmodified working tree.
Each edit must match exactly once, so a drifted or already-bugged tree fails
loudly instead of being half-applied. Runs `ruff format` on the touched files
afterwards (a no-op for these edits) so formatting never gives a bug away.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

SUITE = Path(__file__).with_name("bug_suite.json")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--set", choices=["all"])
    group.add_argument("--ids", nargs="+")
    args = parser.parse_args()

    suite = json.loads(SUITE.read_text())
    head = subprocess.run(
        ["git", "-C", str(args.repo), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    if head != suite["commit"]:
        print(f"repo HEAD {head or '?'} != pinned commit {suite['commit']}", file=sys.stderr)
        return 1
    dirty = subprocess.run(
        ["git", "-C", str(args.repo), "status", "--porcelain", "--untracked-files=no"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    if dirty:
        print("working tree has modifications; start from a clean checkout", file=sys.stderr)
        return 1

    if args.ids:
        wanted = set(args.ids)
        bugs = [b for b in suite["bugs"] if b["id"] in wanted]
        missing = wanted - {b["id"] for b in bugs}
        if missing:
            print(f"unknown bug ids: {sorted(missing)}", file=sys.stderr)
            return 1
    else:
        bugs = [b for b in suite["bugs"] if b.get("group", "core") == "core"]

    files = [b["file"] for b in bugs]
    if len(files) != len(set(files)):
        print("two selected bugs touch the same file; pick one per file", file=sys.stderr)
        return 1

    # Check every edit first, then write, so a failure leaves the tree untouched.
    planned = []
    for bug in bugs:
        path = args.repo / bug["file"]
        text = path.read_text()
        count = text.count(bug["edit"]["old"])
        if count != 1:
            print(f"{bug['id']}: expected 1 match in {bug['file']}, found {count}", file=sys.stderr)
            return 1
        planned.append((bug, path, text.replace(bug["edit"]["old"], bug["edit"]["new"])))

    for bug, path, new_text in planned:
        path.write_text(new_text)
        print(
            f"{bug['id']}  {bug['file']}:{bug['line']}  {bug['group']}  "
            f"{bug['type']}/{bug['evidence_scope']}: {bug['subtype']}"
        )

    subprocess.run(["ruff", "format", *[str(p) for _, p, _ in planned]], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
