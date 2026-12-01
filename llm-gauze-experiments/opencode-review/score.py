#!/usr/bin/env python3
"""Score review results against the bug suite.

Usage:
  python score.py bug_suite.json known_issues.json <results_dir_or_run.json> [...]
                  [--csv out.csv] [--bug-csv bugs.csv]

--csv writes one row per review. --bug-csv writes one row per (review, bug): whether
it was detected, whether its line was shown, and its file's position in the diff the
reviewer was given (presented_pos, 1 = first), for position analyses.

A finding is a true positive when its file matches and its line is inside the
bug's line_range: the exact line for single-line and token-level bugs, any changed
line for multi-line edits, within 3 lines of the gap for statement-level omissions.
A secondary, lenient metric (recall_function, detected_function) also accepts any
line of the smallest function or class enclosing the bug (function_range). Other findings are classed with known_issues.json:
  "symptom"     -> downstream line of an injected bug (neither TP nor FP)
  "preexisting" -> real bug already in the upstream code (not an FP)
Everything else is a false positive. Clean-control runs have no injected bugs,
so their findings are all checked against known_issues.json.
Only runs with status "ok" are scored (older hand-made files without a status
are accepted).
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def load_runs(paths: list[str]) -> list[tuple[Path, dict]]:
    runs = []
    for p in map(Path, paths):
        files = sorted(p.glob("*/r*.json")) + sorted(p.glob("r*.json")) if p.is_dir() else [p]
        for f in files:
            run = json.loads(f.read_text())
            if run.get("status", "ok") == "ok":
                runs.append((f, run))
            else:
                print(f"skip {f} (status {run.get('status')})", file=sys.stderr)
    return runs


def bug_at(bugs: dict, ids: list, file: str, line: int) -> str | None:
    """The injected bug a finding at (file, line) hits, if any.

    A finding hits a bug if it names the bug's file and a line inside its
    line_range: the exact line for single-line and token-level bugs, any changed
    line for multi-line edits, and within 3 lines of the gap for statement-level
    omissions (see bug_suite.json "taxonomy"). Older suites without line_range
    use the bug's line.
    """
    for i in ids:
        b = bugs[i]
        lo, hi = b.get("line_range") or (b["line"], b["line"])
        if b["file"] == file and lo <= line <= hi:
            return i
    return None


def bugs_in_function(bugs: dict, ids: list, file: str, line: int) -> set:
    """Lenient match: the injected bugs whose enclosing function (function_range) holds
    (file, line). A secondary metric for reviewers that point at the function signature
    or docstring rather than the bug's lines."""
    out = set()
    for i in ids:
        lo, hi = bugs[i].get("function_range") or (None, None)
        if lo is not None and bugs[i]["file"] == file and lo <= line <= hi:
            out.add(i)
    return out


def main() -> int:
    argv = sys.argv[1:]
    csv_path = bug_csv_path = None
    for flag in ("--csv", "--bug-csv"):
        if flag in argv:
            i = argv.index(flag)
            if flag == "--csv":
                csv_path = argv[i + 1]
            else:
                bug_csv_path = argv[i + 1]
            del argv[i:i + 2]
    if len(argv) < 3:
        print(__doc__)
        return 1
    suite = json.loads(Path(argv[0]).read_text())
    known = {(k["file"], k["line"]): k for k in json.loads(Path(argv[1]).read_text())}
    bugs = {b["id"]: b for b in suite["bugs"]}

    rows, bug_rows, per_bug = [], [], defaultdict(lambda: defaultdict(list))
    for path, run in load_runs(argv[2:]):
        clean = bool(run.get("clean"))
        ids = [] if clean else (run.get("bug_ids") or [b for b in bugs])
        found, fps, other = set(), [], []
        found_fn = set()  # lenient: a finding anywhere in the bug's enclosing function
        for f in run["findings"]:
            key = (f["file"], int(f["line"]))
            found_fn |= bugs_in_function(bugs, ids, *key)
            hit = bug_at(bugs, ids, *key)
            if hit is not None:
                found.add(hit)
            elif key in known:
                other.append(f"{known[key]['kind']}:{key[0]}:{key[1]}")
            else:
                fps.append(f"{key[0]}:{key[1]}")
        missed = [i for i in ids if i not in found]
        # Per bug: was its line in anything the reviewer was shown? (recorded by run_reviews.py;
        # results made before that was recorded leave these columns blank)
        shown = run.get("bug_lines_shown")
        has_shown = shown is not None and bool(ids)
        # Runs made before presented_order was recorded leave the position columns blank.
        order = run.get("presented_order") or []
        for i in ids:
            per_bug[i][run["n"]].append(i in found)
            pos = order.index(bugs[i]["file"]) + 1 if bugs[i]["file"] in order else ""
            bug_rows.append({
                "run": str(path), "workspace": run.get("workspace", ""), "n": run["n"],
                "repeat": run.get("repeat", ""), "order_mode": run.get("order_mode", "alpha"),
                "bug": i, "detected": int(i in found), "detected_function": int(i in found_fn | found),
                "line_shown": int(bool(shown.get(i))) if has_shown else "",
                "presented_pos": pos,
                "presented_pos_pct": round(pos / len(order), 3) if pos else "",
                "line_pos_pct": bugs[i].get("position_pct", ""),
                "diff_output_truncated": run.get("diff_output_truncated", ""),
            })
        rows.append({
            "run": str(path), "workspace": run.get("workspace", ""), "n": run["n"],
            "clean": clean, "repeat": run.get("repeat", ""),
            "staged_tokens_est": run.get("staged_tokens_est", ""),
            "detected": len(found), "injected": len(ids),
            "recall": round(len(found) / len(ids), 3) if ids else "",
            "recall_function": round(len(found_fn | found) / len(ids), 3) if ids else "",
            # Coverage, reported next to recall: how many bug lines the reviewer was shown at all,
            # and whether OpenCode cut a git diff short.
            "bug_lines_shown": sum(bool(shown.get(i)) for i in ids) if has_shown else "",
            "diff_output_truncated": run.get("diff_output_truncated", ""),
            "false_positives": len(fps), "known_other": len(other),
            "missed": " ".join(missed),
            "missed_never_shown": " ".join(i for i in missed if has_shown and not shown.get(i)),
            "missed_shown": " ".join(i for i in missed if has_shown and shown.get(i)),
            "fp_locations": " ".join(fps), "other_locations": " ".join(other),
        })

    rows.sort(key=lambda r: (r["clean"], r["n"], str(r["repeat"])))
    print(f"{'workspace':28} {'N':>3} {'rep':>3} {'det':>6} {'shown':>6} {'trunc':>5} {'FP':>3}  "
          f"missed (never shown | shown)")
    for r in rows:
        det = f"{r['detected']}/{r['injected']}" if r["injected"] else "clean"
        seen = f"{r['bug_lines_shown']}/{r['injected']}" if r["bug_lines_shown"] != "" else "-"
        trunc = {True: "yes", False: "no"}.get(r["diff_output_truncated"], "-")
        miss = r["missed"] or "-"
        if r["missed_never_shown"] or r["missed_shown"]:
            miss += f"  ({r['missed_never_shown'] or '-'} | {r['missed_shown'] or '-'})"
        print(f"{r['workspace'] or Path(r['run']).name:28} {r['n']:>3} {str(r['repeat']):>3} "
              f"{det:>6} {seen:>6} {trunc:>5} {r['false_positives']:>3}  {miss}")

    by_n = defaultdict(list)
    for r in rows:
        if not r["clean"]:
            by_n[r["n"]].append(r)
    if by_n:
        # Recall is reported with coverage: the share of bug lines the reviewer was shown, and
        # the share of reviews where OpenCode truncated a git diff. A drop in recall that tracks
        # a drop in coverage is a system-level effect (what the harness showed the agent).
        print("\nmean recall by N, with coverage (recall_fn = lenient, any line of the bug's function):")
        print(f"  {'N':>5} {'recall':>7} {'recall_fn':>9} {'bugs shown':>10} {'truncated':>10}  runs")
        for n in sorted(by_n):
            rs = by_n[n]
            recall = sum(r["recall"] for r in rs) / len(rs)
            recall_fn = sum(r["recall_function"] for r in rs) / len(rs)
            cov = [r["bug_lines_shown"] / r["injected"] for r in rs if r["bug_lines_shown"] != ""]
            trunc = [r["diff_output_truncated"] for r in rs if r["diff_output_truncated"] != ""]
            cov_s = f"{sum(cov) / len(cov):.3f}" if cov else "-"
            trunc_s = f"{sum(trunc) / len(trunc):.0%}" if trunc else "-"
            print(f"  {n:>5} {recall:>7.3f} {recall_fn:>9.3f} {cov_s:>10} {trunc_s:>10}  {len(rs)}")
        print("\nper-bug detection rate by N:")
        ns = sorted({n for d in per_bug.values() for n in d})
        print("  bug  " + " ".join(f"{n:>5}" for n in ns))
        for i in sorted(per_bug):
            cells = []
            for n in ns:
                v = per_bug[i].get(n)
                cells.append(f"{sum(v) / len(v):5.2f}" if v else "    -")
            print(f"  {i}  " + " ".join(cells))

    if csv_path and rows:
        with open(csv_path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\nwrote {csv_path}")
    if bug_csv_path and bug_rows:
        with open(bug_csv_path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(bug_rows[0]))
            w.writeheader()
            w.writerows(bug_rows)
        print(f"wrote {bug_csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
