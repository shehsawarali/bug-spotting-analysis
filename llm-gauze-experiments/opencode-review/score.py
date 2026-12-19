#!/usr/bin/env python3
"""Score review results against the bug suite.

Usage:
  python score.py bug_suite.json known_issues.json <results_dir_or_run.json> [...]
                  [--csv out.csv] [--bug-csv bugs.csv] [--findings-csv findings.csv]
                  [--rulings hand_rulings.json]

--csv writes one row per review. --bug-csv writes one row per (review, bug): whether
it was detected, whether its line was shown, and its file's position in the diff the
reviewer was given (presented_pos, 1 = first), for position analyses. Both carry the
review's mode (agentic or fulldiff) and staged_tokens_est, the size of the pull request
in tokens: files differ a lot in length, so analyse size in tokens, not in files.
The bug rows also say how many of the bug's context_files were in the pull request
(context_staged of context_files): a cross-file bug can't be seen without them.
--csv also has low_severity (1 for a single-bug review of a low-severity bug) and
first_files; low-severity reviews and control-file reviews (first_files = control) each
get their own summary, apart from the rest.
context_first is 1 when at least one of the pull request's leading added files was put
there as a context or control file. It is 0 at N=1 and for a bug without context files,
so it does not select the reviews of an experiment built with CONTEXT_FIRST on:
first_files does (context, control, or empty when the setting was off). The
bug's group, type, evidence_scope, edit_kind and severity_proposed are copied from the
suite.
--findings-csv writes every finding, one per row, for manual scoring. Its recovered column is 1
for a finding read from a one-line answer that was not valid JSON (unescaped quotes in the
explanation, or an explanation cut off at the end of its line; see run_reviews.LINE_FINDING).

A finding can describe a bug and still miss its lines: the reviewer names the line where
the wrong value is used, a few lines below the one that sets it. Such a finding is scored
as a false positive and the bug as missed, at both tiers. So every finding that hits
nothing, in the file of a bug the review missed and within NEAR (10) lines of its
line_range, is listed for a check by hand: near_misses in --csv, near_bug in
--findings-csv, and check_by_hand in --bug-csv (1 for a missed bug with such a finding, or
with a finding on one of its known symptom lines). Nothing is credited automatically.

--rulings names a file of rulings a person made (see load_rulings). A ruling is the last
word on its bug in its review, whatever the script found:
  "credit"  the bug is found at both tiers, and the finding it names is that bug's, no longer
            a false positive or a symptom. The finding need not be one the script listed
            for a check.
  "miss"    the bug is missed. If the script had matched a finding to it, that finding
            becomes a false positive.
Either way the bug is no longer listed for a check. The script's own verdict stays in
detected_auto, and hand_ruling (--bug-csv, --findings-csv) and hand_credited, hand_missed
(--csv) say where a person decided, so results can be quoted with and without the rulings.
A ruling that cannot be applied at all stops the scoring: its review does not exist, its
bug is not in that review, or the review has no finding where its credit points.

Recall has two automatic tiers (see bug_suite.json "taxonomy"):
  tier 1  the finding names the bug's file and a line inside line_range (or a line in the
          bug's accepted_locations, the other side of a two-file mismatch): the exact
          line for single-line and token-level bugs, any changed line for multi-line
          edits, within 3 lines of the gap for statement-level omissions.
  tier 2  tier 1, or a line of the enclosing function's signature or docstring
          (signature_range; null for module-level bugs such as B03).
recall / false_positives are tier 1; recall_t2 / false_positives_t2 are tier 2.
Findings that miss are classed with known_issues.json. Each entry gives a "line" or
a "lines" range [first, last] (the whole statement) in the clean files; both ends
are shifted for injected bugs that add or remove lines above them:
  "symptom"     -> downstream line of an injected bug (neither TP nor FP)
  "preexisting" -> real bug already in the upstream code (not an FP)
Everything else is a false positive. Clean-control runs have no injected bugs,
so their findings are all checked against known_issues.json.
A symptom finding never credits its bug automatically. The "symptom_hits" column
lists them (bug:file:line) so manual scoring can check whether the explanation
names the bug's root cause.

Findings are re-read from each run's saved final_text with run_reviews.parse_final,
so older results are scored with the current parser (e.g. findings that span lines).
Only runs with status "ok" are scored (older hand-made files without a status
are accepted).
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_reviews import parse_final  # noqa: E402  (same parser the runner uses)


def findings_of(run: dict) -> list[dict]:
    """The run's findings, re-parsed from its final text when that was saved."""
    if isinstance(run.get("final_text"), str):
        return parse_final(run["final_text"])[0]
    return run["findings"]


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


def known_for(known: list, bugs: dict, ids: list) -> list[tuple[str, int, int, dict]]:
    """Known issues as (file, first line, last line, entry) in one run's workspace.

    known_issues.json gives a "line" or a "lines" range [first, last] in the clean
    files. An injected bug that adds or removes lines above a line, in the same file,
    shifts it by that many lines (each end of a range separately), so clean controls,
    subsets of bugs and the full suite all match the right lines. A symptom entry only
    applies when the bug it belongs to is injected.
    """
    def shifted(file: str, line: int) -> int:
        for i in ids:
            b = bugs[i]
            if b["file"] == file and b["line"] < line:
                line += b["edit"]["new"].count("\n") - b["edit"]["old"].count("\n")
        return line

    out = []
    for k in known:
        if k.get("kind") == "symptom" and k.get("of") not in ids:
            continue  # a symptom of a bug that isn't injected in this run
        lo, hi = k.get("lines") or (k["line"], k["line"])
        out.append((k["file"], shifted(k["file"], lo), shifted(k["file"], hi), k))
    return out


def shifted_line(bugs: dict, ids: list, file: str, n: int) -> int:
    """Clean-file line n of file, as numbered once the bugs in ids are injected above it."""
    for i in ids:
        b = bugs[i]
        if b["file"] == file and b["line"] < n:
            n += b["edit"]["new"].count("\n") - b["edit"]["old"].count("\n")
    return n


def accepted_places(bugs: dict, ids: list, i: str) -> list[tuple[str, int, int]]:
    """Bug i's accepted locations as (file, first line, last line), in the numbering of a pull
    request that holds the bugs in ids.

    accepted_locations are other places where a finding is the same bug: the other side
    of a mismatch between two files (B22: telemetry.py declares one counter name, verdicts.py
    and the proxy use another; either line is the defect). They are given in clean-file line
    numbers and shifted like known issues, for bugs injected above them in that file.
    """
    out = []
    for loc in bugs[i].get("accepted_locations") or []:
        lo, hi = loc.get("lines") or (loc["line"], loc["line"])
        out.append((loc["file"], shifted_line(bugs, ids, loc["file"], lo), shifted_line(bugs, ids, loc["file"], hi)))
    return out


def accepted_at(bugs: dict, ids: list, file: str, line: int) -> str | None:
    """The injected bug that lists (file, line) as an accepted location, if any."""
    for i in ids:
        if any(f == file and lo <= line <= hi for f, lo, hi in accepted_places(bugs, ids, i)):
            return i
    return None


NEAR = 10  # lines either side of a bug's lines that count as "near" it


def near_bug(bugs: dict, ids: list, file: str, line: int, among: list | None = None) -> str | None:
    """The injected bug with lines at most NEAR lines away in this file, if any: its own
    line_range, or one of its accepted locations. A finding exactly on an accepted location
    is the bug, so one a line or two off it is as worth a look as one beside the bug's lines.

    among narrows the bugs looked at (ids still gives the line numbering). classified passes
    the bugs the review missed: a finding next to a found bug and a few lines from a missed
    one is a possible near miss of the missed one, not of the nearer one.
    """
    best = None
    for i in ids if among is None else among:
        b = bugs[i]
        own = b.get("line_range") or (b["line"], b["line"])
        for f, lo, hi in [(b["file"], *own), *accepted_places(bugs, ids, i)]:
            gap = max(lo - line, line - hi, 0)
            if f == file and gap <= NEAR and (best is None or gap < best[0]):
                best = (gap, i)
    return best[1] if best else None


def classified(bugs: dict, known: list, ids: list, findings: list[dict]):
    """Each finding with what it hits: (finding, (file, line), tier-1 bug, tier-2 bug,
    known-issue entry, near bug). A finding on the other side of a two-file mismatch
    (accepted_locations) is the bug at both tiers. near is only looked for when the finding
    hits nothing else: no bug at tier 1 and no known issue. It is the nearest bug among those
    the review missed at tier 1, so it takes the whole review to say.
    """
    hits = []
    for f in findings:
        key = (f["file"], int(f["line"]))
        hit, hit2 = bug_at(bugs, ids, *key), bug_at(bugs, ids, *key, tier=2)
        accepted = accepted_at(bugs, ids, *key)
        hits.append((f, key, hit or accepted, hit2 or accepted, known_at(known, *key)))
    found = {hit for _, _, hit, _, _ in hits if hit}
    missed = [i for i in ids if i not in found]
    for f, key, hit, hit2, entry in hits:
        near = None if hit or entry else near_bug(bugs, ids, *key, among=missed)
        yield f, key, hit, hit2, entry, near


def outcome(bugs: dict, known_list: list, run: dict) -> tuple[set[str], dict[str, list[str]]]:
    """One review's tier-1 detections, and for each bug it missed the findings to check
    by hand ("file:line"): those on a known symptom line of the bug or near its lines.
    """
    ids = [] if run.get("clean") else (run.get("bug_ids") or list(bugs))
    items = list(classified(bugs, known_for(known_list, bugs, ids), ids, findings_of(run)))
    found = {hit for _, _, hit, _, _, _ in items if hit}
    check: dict[str, list[str]] = {}
    for _, key, hit, _, entry, near in items:
        of = entry.get("of") if entry and entry["kind"] == "symptom" else near
        if not hit and of in ids and of not in found:
            check.setdefault(of, []).append(f"{key[0]}:{key[1]}")
    return found, check


def known_at(known: list, file: str, line: int) -> dict | None:
    return next((k for f, lo, hi, k in known if f == file and lo <= line <= hi), None)


def review_key(path: Path | str) -> str:
    """A review's name in the rulings file: <RUN_NAME>/<workspace>/r<repeat>.json, the end of
    its path, so a ruling applies wherever the results folder is scored from."""
    return "/".join(Path(path).resolve().parts[-3:])


def load_rulings(path: Path | str) -> dict[tuple[str, str], dict]:
    """Rulings made by hand on checks, by (review, bug). The file is a JSON list of
      {"review": "<RUN_NAME>/<workspace>/r1.json" (a longer path is fine), "bug": "B27",
       "ruling": "credit" or "miss", "finding": "<file>:<line>", "by": "...", "note": "..."}
    "credit": the finding named describes the bug, so the bug was found. "miss": no finding of
    the review describes the bug, whatever the script matched. A credit must name its finding.
    """
    out: dict[tuple[str, str], dict] = {}
    for n, r in enumerate(json.loads(Path(path).read_text()), 1):
        where = f"{path}, ruling {n}"
        missing = [k for k in ("review", "bug", "ruling") if not r.get(k)]
        if missing:
            raise ValueError(f"{where}: no {', '.join(missing)}")
        if r["ruling"] not in ("credit", "miss"):
            raise ValueError(f"{where}: ruling is {r['ruling']!r}, not \"credit\" or \"miss\"")
        if r["ruling"] == "credit":
            file, _, line = str(r.get("finding", "")).rpartition(":")
            if not file or not line.isdigit():
                raise ValueError(f"{where}: a credit names the finding it credits, as \"<file>:<line>\"")
        key = (review_key(r["review"]), r["bug"])
        if key in out:
            raise ValueError(f"{where}: a second ruling on {r['bug']} in {key[0]}")
        out[key] = r
    return out


def main() -> int:
    argv = sys.argv[1:]
    opts = {}
    for flag in ("--csv", "--bug-csv", "--findings-csv", "--rulings"):
        if flag in argv:
            i = argv.index(flag)
            opts[flag] = argv[i + 1]
            del argv[i:i + 2]
    csv_path, bug_csv_path = opts.get("--csv"), opts.get("--bug-csv")
    findings_csv_path = opts.get("--findings-csv")
    if len(argv) < 3:
        print(__doc__)
        return 1
    suite = json.loads(Path(argv[0]).read_text())
    known_list = json.loads(Path(argv[1]).read_text())
    bugs = {b["id"]: b for b in suite["bugs"]}
    try:
        rulings = load_rulings(opts["--rulings"]) if "--rulings" in opts else {}
    except (OSError, ValueError) as err:
        print(f"score: {err}", file=sys.stderr)
        return 1
    used, problems, not_needed = set(), [], []
    scored = defaultdict(list)        # review key -> the paths scored under it
    unlisted, overruled = set(), set()  # (path, bug): credits of unlisted findings; hits ruled a miss

    rows, bug_rows, finding_rows = [], [], []
    # Summaries are kept per arm (review mode, bugs per pull request): recall in a single-bug
    # pull request and in a 14-bug one, or agentic and fulldiff, are different quantities and
    # are never averaged together, even when their results are scored in one call.
    per_bug = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for path, run in load_runs(argv[2:]):
        clean = bool(run.get("clean"))
        ids = [] if clean else (run.get("bug_ids") or [b for b in bugs])
        # A review of a bug this suite does not have was made with another version of the
        # suite (B19 was retired, for one). Its line numbers and labels are not these.
        unknown = [i for i in ids if i not in bugs]
        if unknown:
            print(f"skip {path} (reviewed {' '.join(unknown)}, not in this bug suite: score it "
                  "with the suite and known_issues.json of the commit it was made at)", file=sys.stderr)
            continue
        # Low-severity bugs measure the reporting threshold, not detection, so their
        # single-bug reviews are summarised apart from the core and extra bugs'.
        low = bool(ids) and all(bugs[i].get("group") == "low-severity" for i in ids)
        # Control-file runs (an unrelated file first, in place of the context file) are another
        # pull request at the same N, so they are summarised apart as well.
        control = bool(ids) and run.get("first_files") == "control"
        arm = (run.get("mode", "agentic"), len(ids), low, control)
        known = known_for(known_list, bugs, ids)
        found, found2, fps, fps2, other, symptoms, nears = set(), set(), [], [], [], [], []
        first_row = len(finding_rows)
        for f, key, hit, hit2, entry, near in classified(bugs, known, ids, findings_of(run)):
            kind = entry["kind"] if entry else ""
            known_of = (entry or {}).get("of", "")
            if hit is not None:
                found.add(hit)
            elif kind:
                other.append(f"{kind}:{key[0]}:{key[1]}")
                if kind == "symptom":
                    symptoms.append(f"{known_of}:{key[0]}:{key[1]}")
            else:
                fps.append(f"{key[0]}:{key[1]}")
                if near:
                    nears.append(f"{near}:{key[0]}:{key[1]}")
            if hit2 is not None:
                found2.add(hit2)
            elif not kind:
                fps2.append(f"{key[0]}:{key[1]}")
            finding_rows.append({
                "run": str(path), "model": run.get("model", ""),
                "workspace": run.get("workspace", ""), "n": run["n"],
                "repeat": run.get("repeat", ""), "clean": clean, "file": key[0], "line": key[1],
                "explanation": f.get("explanation", ""),
                "tier1_bug": hit or "", "tier2_bug": hit2 or "", "known_kind": kind,
                "known_of": known_of if hit is None else "",
                "near_bug": near or "",
                "hand_ruling": "",
                "recovered": 1 if f.get("recovered") else 0,
            })
        # Rulings a person made on this review. A ruling is the last word on its bug here: a
        # miss takes a hit away, a credit gives one, whatever the script matched.
        auto = set(found)
        mine = finding_rows[first_row:]
        where = review_key(path)
        scored[where].append(str(path))
        here = {b: r for (k, b), r in rulings.items() if k == where}
        used.update((where, b) for b in here)
        problems += [f"{path}: a ruling is on {b}, and this review holds {' '.join(ids) or 'no bug'}"
                     for b in here if b not in ids]
        ruled = {i: here[i] for i in ids if i in here}
        closed = {i for i, r in ruled.items() if r["ruling"] == "miss"}

        def mark(row: dict, what: str) -> None:
            row["hand_ruling"] = " ".join(filter(None, [row["hand_ruling"], what]))

        # Misses first, so that a finding the script matched to one bug can be taken from it
        # and credited to another.
        unhit = set()
        for i in closed:
            for row in mine:
                loc, kind = f"{row['file']}:{row['line']}", row["known_kind"]
                if row["tier1_bug"] == i:
                    unhit.add(id(row))
                    mark(row, f"miss:{i}")
                    if kind:
                        other.append(f"{kind}:{loc}")
                    else:
                        fps.append(loc)
                        fps2.append(loc)
                elif row["tier2_bug"] == i:
                    mark(row, f"miss:{i}")
                    if not kind:
                        fps2.append(loc)
            if i in found or i in found2:
                overruled.add((str(path), i))
            found.discard(i)
            found2.discard(i)
        for i, r in ruled.items():
            if r["ruling"] != "credit":
                continue
            if i in auto:
                not_needed.append(f"{path}: {i} is found on its own lines")
                continue
            loc = r["finding"]
            named = [row for row in mine if f"{row['file']}:{row['line']}" == loc]
            if not named:
                problems.append(f"{path}: the credit of {i} names {loc}, and the review has no finding there")
                continue
            # One finding counted for two bugs is the ruling's to make; it is said, not refused.
            for row in named:
                taken = row["tier1_bug"] if row["tier1_bug"] and id(row) not in unhit else ""
                also = [taken] if taken else []
                also += [w.split(":")[1] for w in row["hand_ruling"].split() if w.startswith("credit:")]
                if also:
                    not_needed.append(f"{path}: the finding at {loc} is credited to {i} and also counts "
                                      f"for {' '.join(also)}")
            if not any(row["near_bug"] == i or (row["known_kind"] == "symptom" and row["known_of"] == i)
                       for row in named):
                unlisted.add((str(path), i))
            for row in named:
                mark(row, f"credit:{i}")
                row["near_bug"] = ""
            found.add(i)
            found2.add(i)
            fps, fps2 = [x for x in fps if x != loc], [x for x in fps2 if x != loc]
            other = [x for x in other if x.split(":", 1)[1] != loc]
            # The finding is this bug's now: it no longer waits for a check of another bug.
            nears = [x for x in nears if x.split(":", 1)[1] != loc]
            symptoms = [x for x in symptoms if x.split(":", 1)[1] != loc]
        missed = [i for i in ids if i not in found]
        # Near a bug the review found elsewhere is just another finding; near a missed one
        # is worth a look.
        nears = [x for x in nears if x.split(":")[0] in missed]
        for row in mine:
            if row["near_bug"] not in missed:
                row["near_bug"] = ""
        # A bug ruled a miss no longer waits for a check.
        nears = [x for x in nears if x.split(":")[0] not in closed]
        symptoms = [x for x in symptoms if x.split(":")[0] not in closed]
        for row in mine:
            of = row["near_bug"] or (row["known_of"] if row["known_kind"] == "symptom" else "")
            if of in closed and f"miss:{of}" not in row["hand_ruling"].split() and "credit:" not in row["hand_ruling"]:
                mark(row, f"miss:{of}")
            if row["near_bug"] in closed:
                row["near_bug"] = ""
        check = {x.split(":")[0] for x in nears} | {x.split(":")[0] for x in symptoms if x.split(":")[0] in missed}
        # Per bug: was its line in anything the reviewer was shown? (recorded by run_reviews.py;
        # results made before that was recorded leave these columns blank)
        shown = run.get("bug_lines_shown")
        has_shown = shown is not None and bool(ids)
        # Runs made before presented_order was recorded leave the position columns blank.
        order = run.get("presented_order") or []
        for i in ids:
            per_bug[arm][i][run["n"]].append(i in found)
            pos = order.index(bugs[i]["file"]) + 1 if bugs[i]["file"] in order else ""
            bug_rows.append({
                "run": str(path), "model": run.get("model", ""),
                "workspace": run.get("workspace", ""), "n": run["n"],
                "repeat": run.get("repeat", ""), "order_mode": run.get("order_mode", "alpha"),
                "bug": i, "detected": int(i in found), "detected_t2": int(i in found2),
                # detected is with the hand rulings; detected_auto is the script's own tier 1.
                "detected_auto": int(i in auto),
                "hand_ruling": "credit" if i in found and i not in auto else "miss" if i in closed else "",
                # Missed at tier 1, with a finding near its lines or on one of its symptom
                # lines: read that finding before counting the bug as missed.
                "check_by_hand": int(i in check),
                "line_shown": int(bool(shown.get(i))) if has_shown else "",
                "presented_pos": pos,
                "presented_pos_pct": round(pos / len(order), 3) if pos else "",
                "line_pos_pct": bugs[i].get("position_pct", ""),
                "diff_output_truncated": run.get("diff_output_truncated", ""),
                "mode": run.get("mode", "agentic"),
                "staged_tokens_est": run.get("staged_tokens_est", ""),
                "bugs_in_pr": len(ids),
                # Blank for runs made before the index recorded context_staged.
                "context_staged": len(ctx[i]) if (ctx := run.get("context_staged")) and i in ctx else "",
                "context_files": len(bugs[i].get("context_files") or []),
                # 1 if the pull request's leading distractors were the bugs' context files.
                "context_first": int(bool(run.get("context_first"))),
                "first_files": run.get("first_files", ""),
                # The bug's design labels, so the rows can be analysed without the suite file.
                "group": bugs[i].get("group", ""),
                "type": bugs[i].get("type", ""),
                "evidence_scope": bugs[i].get("evidence_scope", ""),
                "edit_kind": bugs[i].get("edit_kind", ""),
                "severity_proposed": bugs[i].get("severity_proposed", ""),
            })
        rows.append({
            "run": str(path), "model": run.get("model", ""),
            "workspace": run.get("workspace", ""), "n": run["n"],
            "clean": clean, "repeat": run.get("repeat", ""),
            "staged_tokens_est": run.get("staged_tokens_est", ""),
            "detected": len(found), "injected": len(ids),
            "recall": round(len(found) / len(ids), 3) if ids else "",
            # Without the hand rulings (--rulings): what the script found on its own.
            "detected_auto": len(auto),
            "hand_credited": " ".join(i for i in ids if i in found and i not in auto),
            "detected_t2": len(found2),
            "recall_t2": round(len(found2) / len(ids), 3) if ids else "",
            # Coverage, reported next to recall: how many bug lines the reviewer was shown at all,
            # and whether OpenCode cut a git diff short.
            "bug_lines_shown": sum(bool(shown.get(i)) for i in ids) if has_shown else "",
            "diff_output_truncated": run.get("diff_output_truncated", ""),
            "false_positives": len(fps), "false_positives_t2": len(fps2), "known_other": len(other),
            "missed": " ".join(missed),
            "missed_never_shown": " ".join(i for i in missed if has_shown and not shown.get(i)),
            "missed_shown": " ".join(i for i in missed if has_shown and shown.get(i)),
            "fp_locations": " ".join(fps), "other_locations": " ".join(other),
            # Symptom findings of bugs that were missed: check by hand whether the explanation
            # names the root cause (if it does, manual scoring credits the bug).
            "symptom_hits": " ".join(s for s in symptoms if s.split(":")[0] not in found),
            "hand_missed": " ".join(sorted(closed)),
            # Unmatched findings within NEAR lines of a missed bug, as bug:file:line. They are
            # counted in false_positives until someone has read them.
            "near_misses": " ".join(nears),
            # Cost and context, for the size analysis (blank for runs made before they were recorded).
            "peak_context": (run.get("tokens") or {}).get("peak_context", ""),
            "cost_usd": run.get("cost_usd", ""),
            "mode": run.get("mode", "agentic"),
            "bug_ids": " ".join(ids),
            "low_severity": int(low),
            "first_files": run.get("first_files", ""),
        })

    # A ruling that cannot be applied would leave the tables saying something other than what
    # the person ruled, so nothing is written. A ruling on a review that was not scored in this
    # call is fine: the file covers every experiment.
    # Two models' reviews in one call would be averaged together in every summary: the arms are
    # kept apart by mode and bugs per pull request, not by model.
    models = sorted({r["model"] for r in rows if r["model"]})
    if len(models) > 1:
        print(f"score: these are reviews by {len(models)} models ({', '.join(models)}). Score one model "
              "at a time: pass its folders only, as results/*-<model>-*", file=sys.stderr)
        return 1

    # A ruling on a review that was not scored here is fine if that review exists; if it does
    # not, the path is wrong and the ruling would never be applied.
    if rulings:
        base = Path(opts["--rulings"]).resolve().parent
        for (where, b), r in rulings.items():
            places = (Path(r["review"]), base / r["review"], base / "results" / where)
            if where not in scored and not any(p.is_file() for p in places):
                problems.append(f"the ruling on {b} names a review that does not exist: {r['review']}")
        for where, paths in scored.items():
            if len(paths) > 1 and any(k == where for k, _ in rulings):
                not_needed.append(f"{len(paths)} reviews are named {where}, and its rulings were applied "
                                  f"to each: {' '.join(paths)}")
    if problems:
        for p in problems:
            print(f"score: {p}", file=sys.stderr)
        print("score: fix the rulings file; nothing was written", file=sys.stderr)
        return 1
    for p in not_needed:
        print(f"note on the rulings: {p}", file=sys.stderr)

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
    sym = [(r, s) for r in rows for s in r["symptom_hits"].split()]
    if sym:
        print("\nsymptom findings of missed bugs (check by hand whether they name the root cause):")
        for r, s in sym:
            print(f"  {r['workspace'] or Path(r['run']).name} r{r['repeat']}: {s}")

    near = [(r, s) for r in rows for s in r["near_misses"].split()]
    if near:
        print(f"\nunmatched findings within {NEAR} lines of a missed bug (check by hand whether they "
              "describe it; they are counted as false positives above):")
        for r, s in near:
            print(f"  {r['run']}: {s}")

    if rulings:
        credited = [(r, i) for r in rows for i in r["hand_credited"].split()]
        ruled_miss = [(r, i) for r in rows for i in r["hand_missed"].split()]
        print(f"\nhand rulings applied ({Path(opts['--rulings']).name}): {len(credited)} credited, "
              f"{len(ruled_miss)} ruled a miss. The counts above and below are with the rulings; "
              "detected_auto in the tables is without them.")
        for r, i in credited:
            print(f"  credit {i}: {r['run']}"
                  + (f"  (a finding the script had not listed for {i})" if (r["run"], i) in unlisted else ""))
        for r, i in ruled_miss:
            print(f"  miss   {i}: {r['run']}"
                  + ("  (the script had matched a finding to it)" if (r["run"], i) in overruled else ""))
        unused = len(rulings) - len(used)
        if unused:
            print(f"  {unused} more ruling(s) are on reviews not scored in this call")

    by_arm = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if not r["clean"]:
            by_arm[(r["mode"], r["injected"], bool(r["low_severity"]),
                    r["first_files"] == "control")][r["n"]].append(r)
    for arm in sorted(by_arm):
        by_n = by_arm[arm]
        # With one arm the output is what it always was; with several, each gets a heading.
        title = (f" [{arm[0]}, {arm[1]} bug{'s' if arm[1] != 1 else ''} per pull request"
                 f"{', low-severity bugs' if arm[2] else ''}"
                 f"{', control file first' if arm[3] else ''}]") if len(by_arm) > 1 else ""
        # Recall is reported with coverage: the share of bug lines the reviewer was shown, and
        # the share of reviews where OpenCode truncated a git diff. A drop in recall that tracks
        # a drop in coverage is a system-level effect (what the harness showed the agent).
        print(f"\nmean recall by N, with coverage{title}:")
        print(f"  {'N':>5} {'recall':>7} {'tier 2':>7} {'bugs shown':>10} {'truncated':>10}  runs")
        for n in sorted(by_n):
            rs = by_n[n]
            recall = sum(r["recall"] for r in rs) / len(rs)
            recall2 = sum(r["recall_t2"] for r in rs) / len(rs)
            cov = [r["bug_lines_shown"] / r["injected"] for r in rs if r["bug_lines_shown"] != ""]
            trunc = [r["diff_output_truncated"] for r in rs if r["diff_output_truncated"] != ""]
            cov_s = f"{sum(cov) / len(cov):.3f}" if cov else "-"
            trunc_s = f"{sum(trunc) / len(trunc):.0%}" if trunc else "-"
            print(f"  {n:>5} {recall:>7.3f} {recall2:>7.3f} {cov_s:>10} {trunc_s:>10}  {len(rs)}")
        # Sizes run for only some of the bugs (the single-bug arm's middle sizes) have a mean
        # over other bugs than the rest, so the means are not a curve.
        sets = {n: {r["bug_ids"] for r in by_n[n]} for n in by_n}
        if len({frozenset(v) for v in sets.values()}) > 1:
            every = set().union(*sets.values())
            part = ", ".join(f"N={n}: {len(sets[n])}" for n in sorted(sets) if sets[n] != every)
            print(f"  note: not every size has the same bugs ({part} of {len(every)}). "
                  "Compare sizes per bug, below, not by these means.")
        print(f"\nper-bug detection rate by N (tier 1){title}:")
        arm_bugs = per_bug[arm]
        ns = sorted({n for d in arm_bugs.values() for n in d})
        print("  bug  " + " ".join(f"{n:>5}" for n in ns))
        for i in sorted(arm_bugs):
            cells = []
            for n in ns:
                v = arm_bugs[i].get(n)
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
