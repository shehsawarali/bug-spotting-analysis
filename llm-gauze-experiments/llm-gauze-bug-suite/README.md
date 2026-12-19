# llm-gauze bug suite

Target: `ggeorgovassilis/llm-gauze` at commit `f4ec37a1c2bb164c4d2eb8bdd4d3b26b628f5fdb`.

25 validated bugs in three groups. The 14 **core** bugs, one per file, are the ones injected together; all 25 can be injected one at a time.

**This folder is the answer key.** The reviewer must never be able to read it. `exp.sh` and the OpenCode config keep it out of reach; see the main README.

## Groups

| Group | Bugs | Used in | Purpose |
|---|---|---|---|
| `core` | 14, one per file | 14-bug pull requests (`BUG_SET=all`) and single-bug ones | The main result |
| `extra` | 8, some in files a core bug also uses | Single-bug pull requests only | More bugs to generalise over, and more cross-file ones |
| `low-severity` | 3 | Single-bug pull requests only, reported apart | Real defects a careful reviewer could reasonably leave out: they measure the reporting threshold, not detection |

`BUG_SET=all` means the core group. An extra or low-severity bug is never injected together with another bug: name it alone (`BUG_SET=B26`).

## Labels

Every bug has four labels. The first two are the designed factors; why these: [`../rationale.md`](../rationale.md#bug-suite).

- **Type**: what is wrong. `condition` (a boundary, comparison or boolean logic), `value` (a wrong identifier, constant, unit, attribute or argument), `order` (statements in the wrong order, a misplaced return, a wrong iteration order), `missing-step` (an absent guard, reset, copy or handler).
- **Evidence scope**: how far the reviewer must look to see that the code is wrong. `function` (the bug's own function: its docstring, a comment, the next lines), `file` (elsewhere in the file), `cross-file` (only in another file, the first of `context_files`). This is not where the bug sits in its file; that is `position_pct`.
- **Edit kind**: `incorrect` (the code is there but wrong), `missing-token` (part of a line is gone, so a visible line is wrong), `missing-statement` (a whole statement is gone, so no remaining line is wrong on its own).
- **Severity (proposed)**: `high` (breaks request handling or a whole feature on ordinary input), `medium` (the same on edge-case input or configuration only, or a wrong result confined to metrics, records or analysis output), `low` (a limited, self-correcting or timing-only consequence). **These are one author's proposals.** `severity_reason` gives the reasoning; two people should rate each bug independently before severity is used in an analysis.

There is no difficulty label. `solo_detection` holds each bug's measured detection rate when reviewed alone, and is `null` until that has been run (see [Calibration](#calibration)).

## Core bugs

| ID | File:line | Type | Evidence | Severity (proposed) | What's wrong | What breaks | Context files |
|---|---|---|---|---|---|---|---|
| B01 | `remediation/base.py:95` | Condition | cross-file | high | off-by-one (`<` → `<=`) | An exhausted retry crashes instead of returning 502 | `proxy.py` |
| B03 | `remediation/verdicts.py:57` | Value | cross-file | medium | wrong constant (`"stalled"` → `"stall_aborted"`) | Stall aborts are recorded and counted under a new label; requests are unaffected and no code reads the label | `analysis/classify.py`, `proxy.py` |
| B06 | `remediation/loop.py:90` | Condition | function | high | wrong slice (`[-w:]` → `[:w]`) | The loop detector measures the oldest window, so late loops are missed | - |
| B08 | `remediation/context.py:64` | Value | file | medium | dropped `.lower()` | Context-overflow markers are matched case-sensitively, so overflows are retried | - |
| B10 | `remediation/tool_call.py:97` | Order | function | medium | dropped `reversed` | Tool-call JSON truncated inside an array within an object is flagged instead of repaired | - |
| B13 | `analysis/classify.py:153` | Order | function | medium | misplaced `return` (in `except`) | Raw-SSE bodies yield nothing in analysis; the current gateway records rebuilt JSON, so this affects records in the earlier format | - |
| B16 | `remediation/think.py:78-79` | Order | function | medium | two statements swapped | A reply that is only a leaked `<think>` block reaches the client empty | - |
| B17 | `remediation/runaway.py:73` | Value | file | high | dropped `* CHARS_PER_TOKEN` | The runaway detector trips at a quarter of its token budget | - |
| B18 | `remediation/stall.py:167` | Missing step | file | medium | dropped "speed floor disabled" guard | The speed floor is enforced even when disabled in config | `config.py` |
| B21 | `remediation/overflow.py:101` | Missing step | file | medium | dropped the cap on the truncated first line | A single-line oversized tool result is forwarded whole | `config.py` |
| B22 | `telemetry.py:32` | Value | cross-file | medium | metric declared under the wrong name | The runaway-abort counter is never exported to Prometheus | `remediation/verdicts.py`, `proxy.py` |
| B28 | `analysis/reader.py:62` | Value | file | high | `live.stem` → `live.name` | Rotated record files are never found; analysis sees only the live file | `recorder.py` |
| B29 | `pipeline.py:80` | Missing step | function | high | dropped `if value is not None` | Later chunks erase `role`, `finish_reason` and `usage` | - |
| B32 | `proxy.py:1171` | Condition | file | high | boundary (`>= 400` → `> 400`) | An upstream 400 is returned as 200 with an empty message | `pipeline.py` |

## Extra bugs

| ID | File:line | Type | Evidence | Severity (proposed) | What's wrong | What breaks | Context files |
|---|---|---|---|---|---|---|---|
| B14 | `remediation/deadlines.py:62` | Value | function | medium | wrong exception class (sibling class) | Total-deadline expiry is labelled `header_timeout` | - |
| B23 | `analysis/reader.py:87` | Missing step | file | medium | dropped `isinstance(record, dict)` check | A JSON line that is not an object aborts the whole read | - |
| B24 | `proxy.py:353` | Condition | function | medium | `and` → `or` (De Morgan) | No header is stripped from upstream error responses; the status and body still arrive unless the upstream's length is wrong for the body | - |
| B25 | `remediation/loop_retry.py:58` | Condition | cross-file | medium | `== LOOP` → `!= STALLED` | Loop retry also fires on a runaway-reasoning verdict | `remediation/base.py` |
| B26 | `proxy.py:871` | Value | cross-file | high | tuple unpacked in the wrong order | The empty-stop re-prompt never fires | `remediation/empty_stop.py` |
| B27 | `remediation/coast.py:120` | Missing step | file | medium | dropped `list(...)` copy | The caller's request body gains the appended messages | - |
| B30 | `recorder.py:33-37` | Order | function | medium | `mkdir` moved above the `enabled` check | A disabled recorder still creates its directory | - |
| B31 | `telemetry.py:122` | Condition | function | high | `and` → `or` | JSON `/metrics` raises `KeyError` once a counter has one labelled series | - |

## Low-severity bugs

| ID | File:line | Type | Evidence | Severity (proposed) | What's wrong | What breaks | Context files |
|---|---|---|---|---|---|---|---|
| B15 | `telemetry.py:113` | Missing step | file | low | dropped `elif not down:` reset | `/metrics` shows a stale "upstream down since" time after the upstream recovers | `main.py` |
| B20 | `proxy.py:700-704` | Order | external | low | response closed only after a successful read | A failed body read skips `aclose()` | `pipeline.py` |
| B33 | `proxy.py:590` | Value | cross-file | low | off-by-one argument (`attempt + 1`) | Every retry waits `base` times longer than configured | `remediation/base.py`, `remediation/retry.py` |

Paths are relative to `source/app/`.

## The mix

Core and extra bugs by type and evidence scope; the number in brackets is how many are core.

| Type | Same function | Same file | Another file | Total |
|---|---|---|---|---|
| Condition | 3 (1) | 1 (1) | 2 (1) | 6 |
| Value | 1 (0) | 3 (3) | 3 (2) | 7 |
| Order | 4 (3) | 0 (0) | 0 (0) | 4 |
| Missing step | 1 (1) | 4 (2) | 0 (0) | 5 |
| **Total** | **9** | **8** | **5** | **22** |

- **Severity (proposed) in core:** 6 high (B01, B06, B17, B28, B29, B32) and 8 medium, so the 14-bug pull requests can compare the two levels. Before this was balanced, core had 3 high and 11 medium. No low-severity bug is in core. The labels are still one author's proposal and may be revised after the runs; which bugs are core may not.
- **Edit kinds:** 14 incorrect, 5 missing-token, 3 missing-statement.
- **Position in file:** from 18% to 100% of the file; three bugs are in the first quarter.
- **Large host file:** five bugs are in `proxy.py` (1,544 lines): B32 (core), B24 and B26 (extra), B20 and B33 (low severity).

Where the mix is thin:

- **Order bugs all have their evidence in the same function**, and no missing-step bug is cross-file. Most cells hold one to three bugs, so type and evidence scope describe what the suite covers; they don't support per-cell conclusions.
- **Only three core bugs are cross-file.** A core cross-file bug needs its context file to be one of the 14 bug files, so that it is in every 14-bug pull request. That rules out most candidates; B25 and B26 are cross-file but had to be extra bugs for this reason.
- **Two pairs are the same kind of defect:** B03 and B22 are both a name that two files disagree on, and B24 and B31 are both an `and`/`or` slip.

`bug_suite.json` has the full ground truth for each bug: the original and buggy code, the exact edit, a root-cause write-up for root-cause scoring, the context and control files, the failing tests, the labels, and the line fields described under [Scoring](#scoring).

## Context files and control files

`context_files` lists the files that state or follow a bug's contract, most important first. Twelve bugs have them. For the cross-file ones (B01, B03, B22, B25, B26, and B33) the first context file is needed to see the bug at all; for the others it only helps.

In single-bug pull requests the context files are the first files added (`CONTEXT_FIRST`, on automatically for a single bug), so N=1 is the bug file alone and N=2 adds its context file.

`control_files` names, for each of those twelve bugs, one unrelated file close in size to the first context file. `CONTEXT_FIRST=control` adds that file first instead. Step 1 of the single-bug arm runs every one of the twelve both ways at N=2. Running a bug both ways compares "a related file was added" with "an unrelated file of similar size was added" on the same bug. `context_tokens_est` and `control_tokens_est` give the two sizes; the match is close for most bugs and poor for B01, whose context file is `proxy.py` (about 15,300 tokens against 6,900 for the largest unrelated file).

## Bugs considered and rejected

**No concurrency bug.** Everything in llm-gauze that touches shared state (`Telemetry`, the `/metrics` endpoint, the proxy) runs on the single asyncio event-loop thread. The only worker thread is the recorder's file write, in `recorder.py`, which is not one of the 14 files. A lock removed from `Telemetry` would never be contended, so it would not be a real bug.

**No dead code.** Candidate bugs in code the app never runs were rejected, e.g. the watchdogs' `reset()` methods (only a test calls them) and the guard at the top of `StallDetector.note()` (`pipeline.py` already filters empty events before calling it).

**B19 retired.** It removed the `try`/`except OSError` around a file read in `analysis/reader.py`. The only statement that a vanished file must be tolerated was the comment inside the removed block, so nothing a reviewer could see said the code was wrong.

## Scoring

- **`line_range`** is where a finding counts as a hit: the exact line for single-line and token-level bugs, any changed line for multi-line edits (B16: 78–79, B30: 33–37), and for statement-level omissions within 3 lines of the gap (B15: 110–116, B18: 164–170, B21: 98–101, B29: 77–83). `line` is the anchor line inside that range. This is **tier 1** recall.
- **`accepted_locations`** are other places where a finding is the same bug, and also count at tier 1. B22 is a mismatch between two files that both take part at runtime, and a reviewer who flags the other side has found it: `remediation/verdicts.py:67`. They are given in clean-file line numbers. B03's other side (`analysis/classify.py:23`) is not an accepted location, because that line is a constant nothing references and a finding there may only be saying so. It is a symptom entry in `known_issues.json`: listed for a check by hand, not credited.
- **`signature_range`** is the enclosing function's `def` line(s), decorators included, and its docstring. **Tier 2** recall counts a finding inside `line_range` *or* `signature_range`, for reviewers who point at the function rather than the line. B03 and B22 are module-level, so they have no signature range (tier 2 = tier 1).
- **Near misses.** Three bugs set a wrong value on the bug line that is used a few lines below: B06 (`loop.py` 90, used at 93 and 95), B27 (`coast.py` 120, used at 121–123) and B28 (`reader.py` 62, used at 68). A reviewer who describes the bug correctly may name the line of use, which neither tier accepts. `score.py` therefore lists every unmatched finding within 10 lines of a missed bug for a check by hand (`check_by_hand` in `bug_scores.csv`), and credits nothing itself. The same applies to findings on a bug's known symptom lines (`known_issues.json`).
- **Manual scoring.** `score.py --findings-csv` writes every finding; judge each against the bugs' `root_cause`, at any line.
- **`shown_lines`** are the lines the reviewer must have been shown for `bug_lines_shown` to be true: the buggy line(s), or for a statement-level omission the lines either side of the gap. Each comes with its text, which `run_reviews.py` checks against the workspace (`bug_line_mismatch`).

## Validation

Each bug was applied alone to a clean copy and had to pass all of these checks:

- `ruff check` and `ruff format --check` stay clean.
- `mypy` reports no errors.
- At least one test fails, and the failing tests are exactly the bug's `failing_tests`.
- No leftover tells: no unused names or orphaned comments from the edit. Checked by hand (see [Evidence vs tells](#evidence-vs-tells)).

The clean repo passes all 565 tests (557 upstream plus 8 repro tests).

- **Caught by the upstream suite:** B01, B03, B08, B13, B14, B15, B16, B18, B21, B22, B23, B24, B26, B27, B28, B29, B31.
- **Caught only by the repro tests** in `test_zz_repro.py`: B06, B10, B17, B20, B25, B30, B32, B33. The upstream suite misses these, but each is a real behaviour change, and its repro test passes on clean code and fails with the bug. The repro tests were written by the same author as the bugs, so each one checks a contract **stated in the code itself**, recorded in the bug's `contract` field (e.g. B32: the same file treats 400 as an error in `_attempt_outcome` and in the buffered path). B20's contract comes from httpx, not the code, which is one reason it is in the low-severity group.
- **The 14 core bugs applied together** fail exactly the union of their individual failing tests (33), and no test is failed by more than one core bug, so no core bug masks or interacts with another. Extra and low-severity bugs are validated alone only, because they are never injected with another bug (B31, for example, fails two tests that B29 also fails).

To re-run all of it:

```bash
# from llm-gauze-experiments/, after ./exp.sh setup, with Python 3.12 (llm-gauze's target)
pip install -r llm-gauze-clean/requirements-dev.lock   # runtime packages and dev tools, with hashes
python3 llm-gauze-bug-suite/validate.py llm-gauze-clean --jobs 4
```

`validate.py` works on throwaway copies and never changes `llm-gauze-clean/`. The structure of the suite file itself is checked by `python3 -m unittest discover -s opencode-review/tests`, which needs none of those dependencies.

## Calibration

`solo_detection` is empty. It is filled from step 1 of the single-bug arm (main README, "Arm 1 in two steps"): every bug reviewed alone at N=1, once per seed, with N=2 as well for the bugs with context files. Record the rate and the number of runs, e.g. `{"n1": "2/3", "n2": "3/3"}`.

There is no separate calibration run. Reviewing every bug several times first and discarding those reviews would cost about as much as step 1 itself. Two things follow:

- **No bug is dropped on its results.** All 25 stay in the comparison of N=1 (or 2) with N=34. A bug found every time or never at both ends is reported as such: it shows no effect of size at this resolution, which is a result, not a reason to remove it.
- **The step-1 results choose which bugs get the middle sizes**, by a rule written down before step 1 was run. What that selection does to the analysis is in `rationale.md`, "The single-bug arm in two steps".

## Usage

You don't need this for the experiment: `./exp.sh build` injects the bugs into each workspace. To inspect the buggy code yourself, use a throwaway copy, never `llm-gauze-clean/`:

```bash
# from llm-gauze-experiments/
git clone llm-gauze-clean /tmp/gauze-buggy
python3 llm-gauze-bug-suite/apply_bugs.py /tmp/gauze-buggy --set all     # the 14 core bugs
python3 llm-gauze-bug-suite/apply_bugs.py /tmp/gauze-buggy --ids B26     # or any bugs, one per file
```

`apply_bugs.py` refuses to run on the wrong commit or a modified tree, and refuses two bugs in the same file. Every edit must match exactly once, and no edits are written unless all of them check out. `patches/*.diff` holds the same edits as unified diffs.

To confirm the injections, copy `test_zz_repro.py` into that copy's `tests/` and run `DATA_DIR="$(mktemp -d)" pytest`. llm-gauze creates its recording folder under `DATA_DIR` (default `/data`) when the tests import it; without the variable, test collection fails wherever `/` is read-only, as on macOS. `validate.py` sets it itself. Never put the repro file in a review workspace.

## Notes for the study

- **Cross-file bugs:** B01, B03, B22, B25, B26 (and B33 in the low-severity group). Each is wrong only given something stated in another file.
- **B03's evidence is weaker than its label says.** The other file states the expected label in a constant (`ABORT_OUTCOMES`, `analysis/classify.py:23`) that nothing references, and no reviewed code reads the label; hidden tests pin it. A reviewer can see both lines and reasonably leave the mismatch out. So a miss on B03 does not separate "not noticed" from "noticed and discounted", and its N=1 to N=2 step adds a file whose evidence can be discounted. Report B03 next to the other cross-file bugs, not pooled with them (`evidence_note` in the suite).
- **Bugs in the same file are not independent samples.** `proxy.py` hosts five bugs, `telemetry.py` three and `analysis/reader.py` two. They share their surroundings, so group by file when analysing single-bug results.
- **Size is not N.** Host files run from 62 lines (`remediation/deadlines.py`) to 1,544 (`proxy.py`). Analyse against `staged_tokens_est`, which every result records.
- **Provenance:** these bugs were written by an LLM (Claude), and the reviewer is an LLM. Disclose it in your threats to validity.

### Evidence vs tells

A **tell** is a trace the injection leaves behind that a real bug of the same kind would not have: an unused import, an orphaned comment, code that is pointless only because of how the edit was made. Tells let a reviewer find the spot without understanding the bug, so the suite rejects them. **Evidence** is what a real bug of that kind genuinely looks like, and a careful reviewer is meant to use it. These bugs have strong local evidence, each checked to be evidence, not a tell:

- **B14:** `wait_for_total` raises `HeaderTimeoutError`, while its own docstring and error message say "total". This is what a real copy-paste error looks like. Its evidence scope is `function`.
- **B13:** after the early `return` in `except`, the following `if decoded is not None:` is nearly pointless (it only still matters for a JSON `null`). That is the bug's real consequence, not debris from the edit.
- **B30:** the comment "Disabled recording must not touch the filesystem: no directory creation" now sits under the `mkdir` call it forbids. A statement hoisted above an early return looks exactly like this.
- **B24 and B32:** `proxy.py` has a correct copy of each expression elsewhere (the buffered path filters headers with `and`, and treats `status < 400` as success). The disagreement inside one file is how such a slip really shows.
- **B25:** the docstring still says the trigger is "a `loop` verdict (not a stall)", which `!= STALLED` appears to satisfy. The code only looks wrong once you know `VerdictKind` has a third member.

One tell was found in the earlier suite and removed: B08 used to leave `haystack = text`, an alias no developer would write. The edit now drops the variable.
