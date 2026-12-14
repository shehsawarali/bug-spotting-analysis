#!/usr/bin/env python3
"""Print the commands for the single-bug arm (arm 1), in two steps.

Usage (from llm-gauze-experiments/):
  python3 opencode-review/single_bug_plan.py step1 [--seeds 630 632 637] [--model opencode/<name>]
  python3 opencode-review/single_bug_plan.py step2 results/* [--seeds 630 632 637] [--runs 3]
                                                   [--credit <r1.json> ...] [--miss <r1.json> ...]

Nothing is run. Each printed line is one experiment (one bug, one seed) as a shell command,
so the output can be read, saved, or piped to a shell:
  ... step1 | sh                                         # one experiment after another
  ... step1 | tr '\\n' '\\0' | xargs -0 -n 1 -P 4 sh -c    # four at a time
Lines starting with # are the plan's summary; a shell ignores them.
Every line names its MODEL, so a saved plan runs the model it was made for.

step1  The two ends of the size range, for every bug in the suite: N=1 (the bug file alone)
       and N=34 (every file), plus N=2 for the bugs with context files (the context file
       added). One clean N=1 control per distinct bug file, on the first seed only: a clean
       N=1 pull request is that one file, so it is the same for every bug in the file and
       for every seed.
       Then, for every bug with context files, the same N=2 pull request with its control
       file (an unrelated file of similar size) in place of the context file. All of
       them are run, so nothing about these is chosen after seeing results.

step2  The sizes in between (4, 8, 16), only for the bugs whose step-1 results leave
       something to measure. The rule is fixed in advance (rationale.md, "The single-bug
       arm in two steps"); don't change it once step 1 has run:
         - A bug's two ends are N=34 and the largest step-1 size below the middle sizes:
           N=2 if the bug has context files, N=1 if not.
         - A bug is left out if it was found in every run at both ends, or in no run at
           either end. Every other bug gets the middle sizes.
         - Low-severity bugs are never given step 2.
         - A bug without exactly --runs reviews at each end is not decided yet.
       Pass the results folders (results/*). Only step 1's own reviews are counted:
       single-bug fulldiff experiments on one of --seeds, made with the current bug suite
       and one reviewer setup (model, OpenCode version, reviewer config, prompt), as
       recorded in each folder's settings.txt. Folders left out for their seed, suite
       or model are listed with the plan; other arms, clean controls and control-file
       runs are skipped. If the folders hold more than one reviewer setup, pick one
       with --model or pass only its folders. A bug with more reviews at an end than
       --runs (default: one per seed) is not decided either: something else is being
       counted.

       "Found" is score.py's tier 1: a finding on the bug's lines. A review that missed
       the bug but has a finding near its lines, or on one of its known symptom lines, may
       have found it all the same (score.py lists these for a check by hand). If a bug's
       decision would differ depending on such a review, the bug is marked "check" and
       gets no commands. Read the finding (the review's r1.json, or findings.csv), then
       run step2 again with --credit <that r1.json> if it describes the bug, or
       --miss <that r1.json> if it does not. Both are printed with the plan.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score  # noqa: E402

SUITE = Path(__file__).resolve().parent.parent / "llm-gauze-bug-suite" / "bug_suite.json"
KNOWN = Path(__file__).resolve().parent / "known_issues.json"
FOUND, MISSED, CHECK = "found", "missed", "check"
SETUP = ("MODEL", "OPENCODE_VERSION", "OPENCODE_JSON", "REVIEW_PROMPT")  # one reviewer, in settings.txt
SEEDS = (630, 632, 637)
N_ALONE, N_WITH_CONTEXT, N_ALL = 1, 2, 34
MIDDLE = (4, 8, 16)


def low_end(bug: dict) -> int:
    """The largest step-1 size below the middle sizes."""
    return N_WITH_CONTEXT if bug.get("context_files") else N_ALONE


def step1_sizes(bug: dict) -> tuple[int, ...]:
    return (N_ALONE, N_WITH_CONTEXT, N_ALL) if bug.get("context_files") else (N_ALONE, N_ALL)


def step1(bugs: list[dict], seeds: list[int]) -> list[dict]:
    """One experiment per bug and seed, with the clean N=1 control once per distinct bug file;
    then one control-file experiment (N=2) per seed for every bug with context files."""
    plan, clean_done = [], set()
    for seed in seeds:
        for bug in bugs:
            clean = seed == seeds[0] and bug["file"] not in clean_done
            if clean:
                clean_done.add(bug["file"])
            plan.append({"seed": seed, "bug": bug["id"], "sizes": step1_sizes(bug),
                         "clean_sizes": (N_ALONE,) if clean else ()})
    for seed in seeds:
        for bug in bugs:
            if bug.get("context_files"):
                plan.append({"seed": seed, "bug": bug["id"], "sizes": (N_WITH_CONTEXT,),
                             "clean_sizes": (), "first": "control"})
    return plan


def sha16(path: Path) -> str:
    """The hash exp.sh records for a file (BUG_SUITE= in settings.txt)."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def folder_settings(folder: Path) -> dict | None:
    """What exp.sh recorded for a results folder: its design and reviewer settings."""
    file = folder / "settings.txt"
    if not file.is_file():
        return None
    return dict(line.split("=", 1) for line in file.read_text().splitlines() if "=" in line)


def step1_folders(folders: list[Path], seeds: list[int], suite_sha: str,
                  model: str | None = None) -> tuple[list[Path], list[tuple[Path, str]]]:
    """The results folders whose reviews step 2 counts, and the ones left out with why.

    Counted: single-bug fulldiff experiments on one of the seeds, made with this bug suite
    (and this model, if given). Other arms are skipped without a word; a single-bug folder
    left out for its seed, suite or model is reported, because it looks like step 1 and
    would otherwise change a bug's count silently.
    """
    kept, left_out = [], []
    for folder in folders:
        cfg = folder_settings(folder)
        if cfg is None:
            left_out.append((folder, "no settings.txt: not a results folder made by exp.sh"))
            continue
        bug_set = cfg.get("BUG_SET", "all").split()
        if cfg.get("MODE") != "fulldiff" or len(bug_set) != 1 or bug_set == ["all"]:
            continue  # another arm
        if cfg.get("SEED") not in {str(s) for s in seeds}:
            left_out.append((folder, f"seed {cfg.get('SEED')} is not one of --seeds"))
        elif cfg.get("BUG_SUITE") != suite_sha:
            left_out.append((folder, "made with another version of the bug suite"))
        elif model and cfg.get("MODEL") != model:
            left_out.append((folder, f"model {cfg.get('MODEL')}, not --model {model}"))
        else:
            kept.append(folder)
    return kept, left_out


def setups(folders: list[Path]) -> list[str]:
    """The distinct reviewer setups among results folders, written out."""
    found = {tuple((folder_settings(f) or {}).get(k, "?") for k in SETUP) for f in folders}
    return sorted(", ".join(f"{k}={v}" for k, v in zip(SETUP, values)) for values in found)


def detections(bugs: dict, known: list, runs: list[tuple[Path, dict]],
               credit: frozenset = frozenset(), miss: frozenset = frozenset()) -> dict:
    """{bug: {N: [(state, review file, findings to check), ...]}} over the single-bug
    fulldiff reviews with context files first. state is found, missed, or check: missed
    at tier 1 with a finding that may describe the bug all the same. credit and miss are
    the review files someone has read and settled.
    """
    seen = defaultdict(lambda: defaultdict(list))
    for path, run in runs:
        ids = run.get("bug_ids") or []
        if (run.get("clean") or len(ids) != 1 or ids[0] not in bugs
                or run.get("mode", "agentic") != "fulldiff" or run.get("first_files") == "control"):
            continue
        found, check = score.outcome(bugs, known, run)
        where = check.get(ids[0], [])
        state = FOUND if ids[0] in found else CHECK if where else MISSED
        if state == CHECK and Path(path).resolve() in credit:
            state = FOUND
        elif state == CHECK and Path(path).resolve() in miss:
            state = MISSED
        seen[ids[0]][run["n"]].append((state, Path(path), where))
    return seen


def verdict(low: list[bool], high: list[bool]) -> str:
    """The rule itself, on a bug's detections at its two ends."""
    if all(low) and all(high):
        return "every"
    if not any(low) and not any(high):
        return "none"
    return "moved"


def decide(bug: dict, by_n: dict, runs: int) -> tuple[str, str]:
    """('yes' | 'no' | 'check' | 'undecided', reason) for giving this bug the middle sizes."""
    if bug.get("group") == "low-severity":
        return "no", "low severity"
    ends = (low_end(bug), N_ALL)
    # Exactly the expected number: fewer means step 1 is not finished, more means reviews
    # from something else (a repeat, a second experiment on the same seed) are in the count.
    off = [f"N={n} has {len(by_n.get(n, []))} reviews, not {runs}" for n in ends
           if len(by_n.get(n, [])) != runs]
    if off:
        return "undecided", ", ".join(off)
    # Reviews to check by hand are read both ways. If the rule gives the same answer either
    # way, they don't matter here; if not, someone has to read them first.
    def read(open_as_found: bool) -> str:
        return verdict(*([state == FOUND or (state == CHECK and open_as_found) for state, _, _ in by_n[n]]
                         for n in ends))

    as_missed, as_found = read(False), read(True)
    open_reviews = [(path, where) for n in ends for state, path, where in by_n[n] if state == CHECK]
    rates = " and ".join(f"{sum(state == FOUND for state, _, _ in by_n[n])}/{len(by_n[n])} at N={n}" for n in ends)
    if as_missed != as_found:
        return "check", (f"found {rates}; depends on " + "; ".join(
            f"{path} ({', '.join(loc.rsplit('/', 1)[-1] for loc in where)})" for path, where in open_reviews))
    note = f"; {len(open_reviews)} unchecked near miss(es) would not change this" if open_reviews else ""
    if as_missed == "every":
        return "no", f"found in every run at both ends ({rates}){note}"
    if as_missed == "none":
        return "no", f"found in no run at either end ({rates}){note}"
    return "yes", f"found {rates}{note}"


def step2(bugs: list[dict], seen: dict, seeds: list[int], runs: int) -> tuple[list[dict], list[tuple]]:
    """The middle-size experiments for the bugs the rule picks, and every bug's decision."""
    decisions = [(bug["id"], *decide(bug, seen.get(bug["id"], {}), runs)) for bug in bugs]
    picked = [i for i, verdict_, _ in decisions if verdict_ == "yes"]
    plan = [{"seed": seed, "bug": i, "sizes": MIDDLE, "clean_sizes": ()}
            for seed in seeds for i in picked]
    return plan, decisions


def reviews(plan: list[dict]) -> int:
    return sum(len(e["sizes"]) + len(e["clean_sizes"]) for e in plan)


def default_model() -> str:
    """MODEL as ./exp.sh would take it: from the environment, else experiment.conf's default."""
    if os.environ.get("MODEL"):
        return os.environ["MODEL"]
    conf = (SUITE.parent.parent / "experiment.conf").read_text()
    found = re.search(r'^MODEL="\$\{MODEL:-([^}"]+)\}"', conf, re.M)
    if not found:
        sys.exit("error: no default MODEL in experiment.conf; pass --model")
    return found.group(1)


def command(entry: dict, model: str) -> str:
    """One experiment as one shell line. REPEATS is pinned: the step-2 rule counts reviews.

    MODEL is pinned as well. A plan is one model's: its step-2 bugs come from that model's
    step 1. Left to experiment.conf's default, a saved plan run again after the default has
    moved on would run the other model, on bugs chosen for this one.
    """
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", model):
        sys.exit(f"error: MODEL {model!r} has characters a shell line cannot carry safely")
    sizes, clean = (" ".join(map(str, entry[k])) for k in ("sizes", "clean_sizes"))
    # CONTEXT_FIRST is spelled out too: a value left in the caller's shell would build other
    # pull requests under the same plan.
    first = entry.get("first") or "auto"
    return (f'(export MODEL={model} MODE=fulldiff REPEATS=1 SEED={entry["seed"]} BUG_SET={entry["bug"]} '
            f'CONTEXT_FIRST={first} N_LIST="{sizes}" CLEAN_NS="{clean}"; ./exp.sh build && ./exp.sh run --wait)')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("step1", "step2"))
    ap.add_argument("results", nargs="*", help="step2: the results folders of step 1 (results/*)")
    ap.add_argument("--suite", type=Path, default=SUITE)
    ap.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    ap.add_argument("--runs", type=int, help="step2: reviews expected at each end of a bug "
                    "(default: one per seed)")
    ap.add_argument("--model", help="step1: the model the plan runs (default: MODEL, as experiment.conf "
                    "gives it). step2: count only this model's folders (MODEL in settings.txt); the plan "
                    "runs the model of the folders it counted")
    ap.add_argument("--known", type=Path, default=KNOWN, help="step2: known_issues.json")
    ap.add_argument("--credit", type=Path, nargs="+", default=[], metavar="R1_JSON",
                    help="step2: reviews read by hand whose near-miss finding does describe the bug")
    ap.add_argument("--miss", type=Path, nargs="+", default=[], metavar="R1_JSON",
                    help="step2: reviews read by hand whose near-miss finding does not")
    args = ap.parse_args()
    bugs = json.loads(args.suite.read_text())["bugs"]

    if args.step == "step1":
        if args.results:
            ap.error("step1 takes no results folders")
        plan = step1(bugs, args.seeds)
        model = args.model or default_model()
        clean = sum(len(e["clean_sizes"]) for e in plan)
        control = [e for e in plan if e.get("first") == "control"]
        print(f"# step 1 for MODEL={model}: {len(plan)} experiments, {reviews(plan)} reviews "
              f"({reviews(plan) - clean - reviews(control)} of a bug at its sizes, {clean} clean controls, "
              f"{reviews(control)} with the control file at N={N_WITH_CONTEXT})")
    else:
        if not args.results:
            ap.error("step2 needs the results folders of step 1, e.g. results/*")
        folders, left_out = step1_folders([Path(p) for p in args.results], args.seeds,
                                          sha16(args.suite), args.model)
        if len(setups(folders)) > 1:
            sys.exit("error: these folders hold step-1 reviews from more than one reviewer setup, and "
                     "the rule is applied to one:\n  " + "\n  ".join(setups(folders))
                     + "\nPass --model, or only the folders of one setup.")
        # The plan runs the model whose step 1 it was made from, whatever MODEL is in the shell.
        models = {(folder_settings(f) or {}).get("MODEL") for f in folders} - {None}
        model = models.pop() if models else (args.model or default_model())
        skipped = io.StringIO()
        with contextlib.redirect_stderr(skipped):
            runs = score.load_runs([str(f) for f in folders])
        by_id = {b["id"]: b for b in bugs}
        known = json.loads(args.known.read_text())
        credit, miss = (frozenset(p.resolve() for p in paths) for paths in (args.credit, args.miss))
        # A --credit or --miss that names no review with a finding to check is a typo or a
        # review that needs no ruling; either way the plan would not be what was meant.
        open_paths = {path.resolve() for by_n in detections(by_id, known, runs).values()
                      for states in by_n.values() for state, path, _ in states if state == CHECK}
        stray = sorted(str(p) for p in (credit | miss) - open_paths)
        if stray or credit & miss:
            sys.exit("error: --credit and --miss take reviews that step2 marked for a check by hand, "
                     f"each once; not: {', '.join(stray or sorted(map(str, credit & miss)))}")
        seen = detections(by_id, known, runs, credit, miss)
        plan, decisions = step2(bugs, seen, args.seeds, args.runs or len(args.seeds))
        for bug_id, verdict_, reason in decisions:
            print(f"# {bug_id}  {verdict_:9}  {reason}")
        for label, paths in (("credited by hand", args.credit), ("ruled a miss by hand", args.miss)):
            for path in paths:
                print(f"# {label}: {path}")
        for line in skipped.getvalue().splitlines():
            print(f"# {line}")
        for folder, why in left_out:
            print(f"# not counted: {folder} ({why})")
        for setup in setups(folders):
            print(f"# counted: {len(folders)} folders, {setup}")
        undecided = sum(v == "undecided" for _, v, _ in decisions)
        to_check = sum(v == "check" for _, v, _ in decisions)
        print(f"# step 2: {len(plan) // max(len(args.seeds), 1)} bugs x {len(args.seeds)} seeds = "
              f"{len(plan)} experiments, {reviews(plan)} reviews"
              + (f"; {undecided} bugs not decided yet (see their lines above, then run this again)"
                 if undecided else "")
              + (f"; {to_check} bugs to check by hand (read the findings named above, then run this "
                 "again with --credit or --miss)" if to_check else ""))
    for entry in plan:
        print(command(entry, model))
    return 0


if __name__ == "__main__":
    sys.exit(main())
