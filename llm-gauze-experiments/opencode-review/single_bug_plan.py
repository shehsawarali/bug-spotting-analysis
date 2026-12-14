#!/usr/bin/env python3
"""Print the commands for the single-bug arm (arm 1), in two steps.

Usage (from llm-gauze-experiments/):
  python3 opencode-review/single_bug_plan.py step1 [--seeds 630 632 637]
  python3 opencode-review/single_bug_plan.py step2 results/* [--seeds 630 632 637] [--runs 3]

Nothing is run. Each printed line is one experiment (one bug, one seed) as a shell command,
so the output can be read, saved, or piped to a shell:
  ... step1 | sh                                         # one experiment after another
  ... step1 | tr '\\n' '\\0' | xargs -0 -n 1 -P 4 sh -c    # four at a time
Lines starting with # are the plan's summary; a shell ignores them.

step1  The two ends of the size range, for every bug in the suite: N=1 (the bug file alone)
       and N=34 (every file), plus N=2 for the bugs with context files (the context file
       added). One clean N=1 control per distinct bug file, on the first seed only: a clean
       N=1 pull request is that one file, so it is the same for every bug in the file and
       for every seed.

step2  The sizes in between (4, 8, 16), only for the bugs whose step-1 results leave
       something to measure. The rule is fixed in advance (rationale.md, "The single-bug
       arm in two steps"); don't change it once step 1 has run:
         - A bug's two ends are N=34 and the largest step-1 size below the middle sizes:
           N=2 if the bug has context files, N=1 if not.
         - A bug is left out if it was found in every run at both ends, or in no run at
           either end. Every other bug gets the middle sizes.
         - Low-severity bugs are never given step 2.
         - A bug with fewer than --runs reviews at an end is not decided yet.
       Pass the results folders of step 1; anything else in them (other arms, clean
       controls, control-file runs) is ignored.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score  # noqa: E402

SUITE = Path(__file__).resolve().parent.parent / "llm-gauze-bug-suite" / "bug_suite.json"
SEEDS = (630, 632, 637)
N_ALONE, N_WITH_CONTEXT, N_ALL = 1, 2, 34
MIDDLE = (4, 8, 16)


def low_end(bug: dict) -> int:
    """The largest step-1 size below the middle sizes."""
    return N_WITH_CONTEXT if bug.get("context_files") else N_ALONE


def step1_sizes(bug: dict) -> tuple[int, ...]:
    return (N_ALONE, N_WITH_CONTEXT, N_ALL) if bug.get("context_files") else (N_ALONE, N_ALL)


def step1(bugs: list[dict], seeds: list[int]) -> list[dict]:
    """One experiment per bug and seed; the clean N=1 control once per distinct bug file."""
    plan, clean_done = [], set()
    for seed in seeds:
        for bug in bugs:
            clean = seed == seeds[0] and bug["file"] not in clean_done
            if clean:
                clean_done.add(bug["file"])
            plan.append({"seed": seed, "bug": bug["id"], "sizes": step1_sizes(bug),
                         "clean_sizes": (N_ALONE,) if clean else ()})
    return plan


def detections(bugs: dict, runs: list[dict]) -> dict:
    """{bug: {N: [found, ...]}} over the single-bug fulldiff reviews with context files first."""
    seen = defaultdict(lambda: defaultdict(list))
    for run in runs:
        ids = run.get("bug_ids") or []
        if (run.get("clean") or len(ids) != 1 or ids[0] not in bugs
                or run.get("mode", "agentic") != "fulldiff" or run.get("first_files") == "control"):
            continue
        seen[ids[0]][run["n"]].append(ids[0] in score.detected(bugs, run))
    return seen


def decide(bug: dict, by_n: dict, runs: int) -> tuple[str, str]:
    """('yes' | 'no' | 'undecided', reason) for giving this bug the middle sizes."""
    if bug.get("group") == "low-severity":
        return "no", "low severity"
    ends = (low_end(bug), N_ALL)
    short = [f"N={n} has {len(by_n.get(n, []))} of {runs} reviews" for n in ends
             if len(by_n.get(n, [])) < runs]
    if short:
        return "undecided", ", ".join(short)
    rates = " and ".join(f"{sum(by_n[n])}/{len(by_n[n])} at N={n}" for n in ends)
    if all(all(by_n[n]) for n in ends):
        return "no", f"found in every run at both ends ({rates})"
    if not any(any(by_n[n]) for n in ends):
        return "no", f"found in no run at either end ({rates})"
    return "yes", f"found {rates}"


def step2(bugs: list[dict], seen: dict, seeds: list[int], runs: int) -> tuple[list[dict], list[tuple]]:
    """The middle-size experiments for the bugs the rule picks, and every bug's decision."""
    decisions = [(bug["id"], *decide(bug, seen.get(bug["id"], {}), runs)) for bug in bugs]
    picked = [i for i, verdict, _ in decisions if verdict == "yes"]
    plan = [{"seed": seed, "bug": i, "sizes": MIDDLE, "clean_sizes": ()}
            for seed in seeds for i in picked]
    return plan, decisions


def reviews(plan: list[dict]) -> int:
    return sum(len(e["sizes"]) + len(e["clean_sizes"]) for e in plan)


def command(entry: dict) -> str:
    """One experiment as one shell line. REPEATS is pinned: the step-2 rule counts reviews."""
    sizes, clean = (" ".join(map(str, entry[k])) for k in ("sizes", "clean_sizes"))
    return (f'(export MODE=fulldiff REPEATS=1 SEED={entry["seed"]} BUG_SET={entry["bug"]} '
            f'N_LIST="{sizes}" CLEAN_NS="{clean}"; ./exp.sh build && ./exp.sh run --wait)')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("step1", "step2"))
    ap.add_argument("results", nargs="*", help="step2: the results folders of step 1 (results/*)")
    ap.add_argument("--suite", type=Path, default=SUITE)
    ap.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    ap.add_argument("--runs", type=int, help="step2: reviews needed at each end before a bug is "
                    "decided (default: one per seed)")
    args = ap.parse_args()
    bugs = json.loads(args.suite.read_text())["bugs"]

    if args.step == "step1":
        if args.results:
            ap.error("step1 takes no results folders")
        plan = step1(bugs, args.seeds)
        clean = sum(len(e["clean_sizes"]) for e in plan)
        print(f"# step 1: {len(bugs)} bugs x {len(args.seeds)} seeds = {len(plan)} experiments, "
              f"{reviews(plan)} reviews ({reviews(plan) - clean} with a bug, {clean} clean controls)")
    else:
        if not args.results:
            ap.error("step2 needs the results folders of step 1, e.g. results/*")
        skipped = io.StringIO()
        with contextlib.redirect_stderr(skipped):
            runs = [run for _, run in score.load_runs(args.results)]
        seen = detections({b["id"]: b for b in bugs}, runs)
        plan, decisions = step2(bugs, seen, args.seeds, args.runs or len(args.seeds))
        for bug_id, verdict, reason in decisions:
            print(f"# {bug_id}  {verdict:9}  {reason}")
        for line in skipped.getvalue().splitlines():
            print(f"# {line}")
        undecided = sum(v == "undecided" for _, v, _ in decisions)
        print(f"# step 2: {len(plan) // max(len(args.seeds), 1)} bugs x {len(args.seeds)} seeds = "
              f"{len(plan)} experiments, {reviews(plan)} reviews"
              + (f"; {undecided} bugs not decided yet (finish their step-1 reviews and run this again)"
                 if undecided else ""))
    for entry in plan:
        print(command(entry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
