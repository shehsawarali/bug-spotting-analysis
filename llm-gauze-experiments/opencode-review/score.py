#!/usr/bin/env python3
"""Score review results against the bug suite.

Usage:
  python score.py bug_suite.json known_issues.json <results_dir_or_run.json> [...] [--csv out.csv]

A finding is a true positive when its file matches and its line is exactly the
bug's line. Other findings are classed with known_issues.json:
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


def main() -> int:
    argv = sys.argv[1:]
    csv_path = None
    if "--csv" in argv:
        i = argv.index("--csv")
        csv_path = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) < 3:
        print(__doc__)
        return 1
    suite = json.loads(Path(argv[0]).read_text())
    known = {(k["file"], k["line"]): k for k in json.loads(Path(argv[1]).read_text())}
    bugs = {b["id"]: b for b in suite["bugs"]}

    rows, per_bug = [], defaultdict(lambda: defaultdict(list))
    for path, run in load_runs(argv[2:]):
        clean = bool(run.get("clean"))
        ids = [] if clean else (run.get("bug_ids") or [b for b in bugs])
        by_loc = {(bugs[i]["file"], bugs[i]["line"]): i for i in ids}
        found, fps, other = set(), [], []
        for f in run["findings"]:
            key = (f["file"], int(f["line"]))
            if key in by_loc:
                found.add(by_loc[key])
            elif key in known:
                other.append(f"{known[key]['kind']}:{key[0]}:{key[1]}")
            else:
                fps.append(f"{key[0]}:{key[1]}")
        missed = [i for i in ids if i not in found]
        read = set(run.get("files_seen") or run.get("files_read") or [])
        has_reads = "files_seen" in run or "files_read" in run
        for i in ids:
            per_bug[i][run["n"]].append(i in found)
        rows.append({
            "run": str(path), "workspace": run.get("workspace", ""), "n": run["n"],
            "clean": clean, "repeat": run.get("repeat", ""),
            "staged_tokens_est": run.get("staged_tokens_est", ""),
            "detected": len(found), "injected": len(ids),
            "recall": round(len(found) / len(ids), 3) if ids else "",
            "false_positives": len(fps), "known_other": len(other),
            "missed": " ".join(missed),
            "missed_never_seen": " ".join(i for i in missed if has_reads and bugs[i]["file"] not in read),
            "missed_seen": " ".join(i for i in missed if has_reads and bugs[i]["file"] in read),
            "fp_locations": " ".join(fps), "other_locations": " ".join(other),
        })

    rows.sort(key=lambda r: (r["clean"], r["n"], str(r["repeat"])))
    print(f"{'workspace':28} {'N':>3} {'rep':>3} {'det':>6} {'FP':>3}  missed (never seen | seen)")
    for r in rows:
        det = f"{r['detected']}/{r['injected']}" if r["injected"] else "clean"
        miss = r["missed"] or "-"
        if r["missed_never_seen"] or r["missed_seen"]:
            miss += f"  ({r['missed_never_seen'] or '-'} | {r['missed_seen'] or '-'})"
        print(f"{r['workspace'] or Path(r['run']).name:28} {r['n']:>3} {str(r['repeat']):>3} "
              f"{det:>6} {r['false_positives']:>3}  {miss}")

    by_n = defaultdict(list)
    for r in rows:
        if not r["clean"]:
            by_n[r["n"]].append(r["recall"])
    if by_n:
        print("\nmean recall by N:")
        for n in sorted(by_n):
            vals = by_n[n]
            print(f"  N={n:>3}: {sum(vals) / len(vals):.3f}  ({len(vals)} runs)")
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
