#!/usr/bin/env python3
"""Score review results against the bug suite.

Usage:
  python score.py bug_suite.json known_issues.json <results_dir_or_run.json> [...]
                  [--csv out.csv] [--bug-csv bugs.csv] [--findings-csv findings.csv]
                  [--manual judged.csv]

--csv writes one row per review. --bug-csv writes one row per (review, bug): whether
it was detected, whether its line was shown, and its file's position in the diff the
reviewer was given (presented_pos, 1 = first), for position analyses.
--findings-csv writes one row per finding for manual scoring (and one empty row per
review with no findings), with the candidate bugs and their root_cause, and blank
manual_bug / manual_note columns to fill in. Candidates are the bug in the finding's
file, bugs that list the file in context_files, and the bug a known symptom belongs to.
--manual reads such a sheet back and adds recall_manual: each bug counted once per
review if any finding in it was judged to identify that bug (manual_bug = its id).
Reviews are matched by <experiment>/<workspace>/r<repeat>.json, so the sheet works from
any directory or machine; reviews missing from the sheet are reported.

Recall has two automatic tiers (see bug_suite.json "taxonomy"):
  tier 1  the finding names the bug's file and a line inside line_range: the exact
          line for single-line and token-level bugs, any changed line for multi-line
          edits, within 3 lines of the gap for statement-level omissions.
  tier 2  tier 1, or a line of the enclosing function's signature or docstring
          (signature_range; null for module-level bugs such as B03).
recall / false_positives are tier 1; recall_t2 / false_positives_t2 are tier 2.
Findings that miss are classed with known_issues.json:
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


def bug_at(bugs: dict, ids: list, file: str, line: int, tier: int = 1) -> str | None:
    """The injected bug a finding at (file, line) hits at this tier, if any.

    Tier 1: the bug's file and a line inside its line_range (older suites without
    line_range use the bug's line). Tier 2 also accepts a line inside the bug's
    signature_range: the enclosing function's def line(s) and docstring.
    """
    for i in ids:
        b = bugs[i]
        if b["file"] != file:
            continue
        lo, hi = b.get("line_range") or (b["line"], b["line"])
        if lo <= line <= hi:
            return i
        sig = b.get("signature_range")
        if tier >= 2 and sig and sig[0] <= line <= sig[1]:
            return i
    return None


def run_key(path: Path) -> str:
    """A review's ID in findings.csv: <experiment>/<workspace>/r<repeat>.json. It doesn't
    depend on the working directory or machine, so a judged sheet matches when rescored
    from anywhere."""
    return "/".join(path.parts[-3:])


def candidates(bugs: dict, ids: list, known: dict, file: str, line: int | None) -> list:
    """Injected bugs a finding in this file could be about: the bug in the file, bugs
    whose context_files include it (cross-file bugs), and the bug a known symptom
    line belongs to."""
    of = known.get((file, line), {}).get("of")
    return [i for i in ids if bugs[i]["file"] == file or i == of
            or file in (bugs[i].get("context_files") or [])]


def load_manual(path: str) -> dict:
    """judged.csv -> {run key: set of bug ids judged found}. Every review is in the
    sheet (a review with no findings has one empty row), so a review missing from it
    is reported rather than scored."""
    judged: dict = defaultdict(set)
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            judged[r["run"]]
            for bid in (r.get("manual_bug") or "").replace(",", " ").split():
                judged[r["run"]].add(bid.strip())
    return judged


def finding_row(path, run, k, f, hit, hit2, kind, cand, bugs) -> dict:
    return {
        "run": run_key(path), "finding": k, "workspace": run.get("workspace", ""),
        "n": run["n"], "repeat": run.get("repeat", ""), "clean": bool(run.get("clean")),
        "file": f.get("file", ""), "line": f.get("line", ""), "explanation": f.get("explanation", ""),
        "tier1_bug": hit or "", "tier2_bug": hit2 or "", "known_kind": kind,
        "candidate_bugs": " ".join(cand),
        "candidate_files": " | ".join(
            f"{i}: {bugs[i]['file']}:{'-'.join(map(str, bugs[i].get('line_range') or [bugs[i]['line']]))}"
            for i in cand),
        "root_cause": " | ".join(f"{i}: {bugs[i].get('root_cause', '')}" for i in cand),
        "manual_bug": "", "manual_note": "",
    }


def main() -> int:
    argv = sys.argv[1:]
    opts = {}
    for flag in ("--csv", "--bug-csv", "--findings-csv", "--manual"):
        if flag in argv:
            i = argv.index(flag)
            opts[flag] = argv[i + 1]
            del argv[i:i + 2]
    csv_path, bug_csv_path = opts.get("--csv"), opts.get("--bug-csv")
    findings_csv_path = opts.get("--findings-csv")
    manual = load_manual(opts["--manual"]) if "--manual" in opts else None
    if len(argv) < 3:
        print(__doc__)
        return 1
    suite = json.loads(Path(argv[0]).read_text())
    known = {(k["file"], k["line"]): k for k in json.loads(Path(argv[1]).read_text())}
    bugs = {b["id"]: b for b in suite["bugs"]}

    rows, bug_rows, finding_rows, unjudged, matched = [], [], [], [], set()
    per_bug = defaultdict(lambda: defaultdict(list))
    for path, run in load_runs(argv[2:]):
        clean = bool(run.get("clean"))
        ids = [] if clean else (run.get("bug_ids") or [b for b in bugs])
        found, found2, fps, fps2, other = set(), set(), [], [], []
        for k, f in enumerate(run["findings"]):
            key = (f["file"], int(f["line"]))
            hit, hit2 = bug_at(bugs, ids, *key), bug_at(bugs, ids, *key, tier=2)
            kind = known[key]["kind"] if key in known else ""
            if hit is not None:
                found.add(hit)
            elif kind:
                other.append(f"{kind}:{key[0]}:{key[1]}")
            else:
                fps.append(f"{key[0]}:{key[1]}")
            if hit2 is not None:
                found2.add(hit2)
            elif not kind:
                fps2.append(f"{key[0]}:{key[1]}")
            finding_rows.append(finding_row(path, run, k, f, hit, hit2, kind,
                                            candidates(bugs, ids, known, *key), bugs))
        if not run["findings"]:
            # One empty row, so a review with no findings is in the sheet and scores 0.
            finding_rows.append(finding_row(path, run, "", {"explanation": "(no findings)"},
                                            None, None, "", [], bugs))
        missed = [i for i in ids if i not in found]
        judged = manual.get(run_key(path)) if manual is not None else None
        if manual is not None:
            if judged is None:
                unjudged.append(run_key(path))
            matched.add(run_key(path))
        found_m = {i for i in judged if i in ids} if judged is not None else None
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
                "bug": i, "detected": int(i in found), "detected_t2": int(i in found2),
                "detected_manual": int(i in found_m) if found_m is not None else "",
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
            "detected_t2": len(found2),
            "recall_t2": round(len(found2) / len(ids), 3) if ids else "",
            "recall_manual": round(len(found_m) / len(ids), 3) if ids and found_m is not None else "",
            # Coverage, reported next to recall: how many bug lines the reviewer was shown at all,
            # and whether OpenCode cut a git diff short.
            "bug_lines_shown": sum(bool(shown.get(i)) for i in ids) if has_shown else "",
            "diff_output_truncated": run.get("diff_output_truncated", ""),
            "false_positives": len(fps), "false_positives_t2": len(fps2), "known_other": len(other),
            "missed": " ".join(missed),
            "missed_never_shown": " ".join(i for i in missed if has_shown and not shown.get(i)),
            "missed_shown": " ".join(i for i in missed if has_shown and shown.get(i)),
            "fp_locations": " ".join(fps), "other_locations": " ".join(other),
        })

    if manual is not None:
        if unjudged:
            print(f"warning: {len(unjudged)} review(s) not in {opts['--manual']}, no manual "
                  f"score: {' '.join(unjudged[:5])}{' ...' if len(unjudged) > 5 else ''}",
                  file=sys.stderr)
        extra = sorted(set(manual) - matched)
        if extra:
            print(f"warning: {len(extra)} review(s) in {opts['--manual']} match no result "
                  f"given: {' '.join(extra[:5])}{' ...' if len(extra) > 5 else ''}", file=sys.stderr)
    rows.sort(key=lambda r: (r["clean"], r["n"], str(r["repeat"])))
    print(f"{'workspace':28} {'N':>3} {'rep':>3} {'det':>6} {'det2':>6} {'shown':>6} {'trunc':>5} "
          f"{'FP':>3} {'FP2':>3}  missed at tier 1 (never shown | shown)")
    for r in rows:
        det = f"{r['detected']}/{r['injected']}" if r["injected"] else "clean"
        det2 = f"{r['detected_t2']}/{r['injected']}" if r["injected"] else "clean"
        seen = f"{r['bug_lines_shown']}/{r['injected']}" if r["bug_lines_shown"] != "" else "-"
        trunc = {True: "yes", False: "no"}.get(r["diff_output_truncated"], "-")
        miss = r["missed"] or "-"
        if r["missed_never_shown"] or r["missed_shown"]:
            miss += f"  ({r['missed_never_shown'] or '-'} | {r['missed_shown'] or '-'})"
        print(f"{r['workspace'] or Path(r['run']).name:28} {r['n']:>3} {str(r['repeat']):>3} "
              f"{det:>6} {det2:>6} {seen:>6} {trunc:>5} {r['false_positives']:>3} "
              f"{r['false_positives_t2']:>3}  {miss}")

    by_n = defaultdict(list)
    for r in rows:
        if not r["clean"]:
            by_n[r["n"]].append(r)
    if by_n:
        # Recall is reported with coverage: the share of bug lines the reviewer was shown, and
        # the share of reviews where OpenCode truncated a git diff. A drop in recall that tracks
        # a drop in coverage is a system-level effect (what the harness showed the agent).
        print("\nmean recall by N, with coverage:")
        print(f"  {'N':>5} {'recall':>7} {'tier 2':>7} {'manual':>7} {'bugs shown':>10} "
              f"{'truncated':>10}  runs")
        for n in sorted(by_n):
            rs = by_n[n]
            recall = sum(r["recall"] for r in rs) / len(rs)
            recall2 = sum(r["recall_t2"] for r in rs) / len(rs)
            man = [r["recall_manual"] for r in rs if r["recall_manual"] != ""]
            man_s = f"{sum(man) / len(man):.3f}" if man else "-"
            cov = [r["bug_lines_shown"] / r["injected"] for r in rs if r["bug_lines_shown"] != ""]
            trunc = [r["diff_output_truncated"] for r in rs if r["diff_output_truncated"] != ""]
            cov_s = f"{sum(cov) / len(cov):.3f}" if cov else "-"
            trunc_s = f"{sum(trunc) / len(trunc):.0%}" if trunc else "-"
            print(f"  {n:>5} {recall:>7.3f} {recall2:>7.3f} {man_s:>7} {cov_s:>10} {trunc_s:>10}  "
                  f"{len(rs)}" + (f" ({len(man)} judged)" if man and len(man) < len(rs) else ""))
        print("\nper-bug detection rate by N (tier 1):")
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
    if findings_csv_path and finding_rows:
        with open(findings_csv_path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(finding_rows[0]))
            w.writeheader()
            w.writerows(finding_rows)
        print(f"wrote {findings_csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
