# Design rationale

Why the llm-gauze experiments are set up the way they are, and which published work each choice rests on. Read this alongside [`README.md`](README.md) (how to run things) and [`llm-gauze-bug-suite/README.md`](llm-gauze-bug-suite/README.md) (the current bugs).

The first half is about **the bug suite**: what kinds of bugs it should contain and why. Each of those decisions has a status:

- **Decided**: agreed by the team; the bug suite and scripts should follow it.
- **Implemented**: decided, and the code in this repository already does it.
- **Open**: still to be settled. The options and a recommendation are given.

The second half is about **the experiment settings**: why each setting in `experiment.conf` has the value it has. Settings are only listed if we chose them on purpose. All of them are implemented.

Full references are at the end; in the text they appear as (Author Year).

**Contents**
- Bug suite: [The redesigned suite](#the-redesigned-suite-groups-type-evidence-scope-severity) · [Why varied bugs](#why-varied-bugs-not-mutations) · [Bug taxonomy](#bug-taxonomy-4-buckets--2-modes) · [Difficulty](#difficulty) · [What fits llm-gauze](#what-fits-llm-gauze) · [Scoring and suite shape](#scoring-and-suite-shape) · [Open questions](#open-questions-about-the-bug-suite)
- Experiment settings: [Step size](#step-size-4-n_step4) · [Clean controls](#clean-controls-at-14-and-34-only-clean_ns14-34) · [Timeout](#timeout-of-1-hour-timeout3600) · [Seeds](#three-seeds-fixed-in-advance-630-632-637) · [`RUN_NAME`](#one-experiment-per-seed-named-from-the-seed-run_name) · [`MODEL`](#model-as-a-setting) · [The second model](#the-second-model-glm-53-flash) · [Repeats](#one-repeat-per-workspace-repeats1) · [Output cap](#keep-opencodes-default-output-cap) · [Review modes and arms](#two-review-modes-and-three-arms-mode) · [Context files first](#context-files-first-in-single-bug-pull-requests-context_first) · [Single-bug arm in two steps](#the-single-bug-arm-in-two-steps) · [File order](#file-order-in-the-pull-request) · [OpenCode version](#one-pinned-opencode-version-1194)
- [Threats to validity](#threats-to-validity) · [References](#references)

---

# Bug suite

## The redesigned suite: groups, type, evidence scope, severity

**Status: Implemented** (`bug_suite.json`, `"schema": 2`). This section describes the suite as it is now. The sections after it give the reasoning and references behind the first version; where they describe labels that no longer exist, they say so.

### What the first version got wrong

The December 11 pilot (PR #12) and a code review of the suite (issue #13) found:

- **Three bugs a careful reviewer could decline to report.** For B15, B19 and B20 the visible code did not clearly say the behaviour was wrong, or the consequence was minor. In the pilot the reviewer noticed B15 and B20 and wrote "minor design; skip" and "Minor, skip". A miss on such a bug measures the reviewer's reporting threshold, not whether it saw the bug.
- **Buckets on two axes.** Buckets 1-3 said what was wrong; bucket 4 (error handling & cleanup) said where the code sat. B14 is a wrong identifier that happens to be on an error path.
- **"Missing" meant two things.** A dropped token leaves a visible wrong line; a dropped statement leaves nothing wrong on the page. Only the second is the omission case the argument below is about. Pilot: 15 of 18 against 8 of 24 found.
- **Difficulty labels that did not predict detection.** "Hard" B01 was found 5 of 6 times, "easy" B17 3 of 6.
- **A tell** (B08 left `haystack = text`), and **a finding that could not score** (the other side of B03's mismatch, at `classify.py:23`).

### Three groups

| Group | Bugs | Used in |
|---|---|---|
| core | 14, one per file | 14-bug pull requests and single-bug ones |
| extra | 8 | single-bug pull requests only |
| low-severity | 3 | single-bug pull requests only, reported apart |

- **Why extras exist.** With one bug per pull request, two bugs can live in the same file, so the suite can grow past 14 without using up the files that serve as distractors. 22 core and extra bugs generalise better than 14.
- **Why not more.** llm-gauze is 34 files and about 7,700 lines. Past roughly 22 the remaining candidates were weaker: low-severity, already covered by an existing bug's failing tests, or the same slip as a bug already in the suite.
- **Why a low-severity group and not deletion.** B15 and B20 are real defects. Labelled and kept apart, they let the study measure "noticed but not reported" on purpose instead of having it leak into the main result. B33 was added as a third, timing-only one.
- **Why B19 was retired, not moved.** Its problem was not severity. The only statement that a vanished file must be tolerated was the comment the injection deleted, so nothing visible said the code was wrong.

### The labels

- **`type`** replaces `bucket`. Four values, all defined by what is wrong: `condition`, `value`, `order`, `missing-step`. The research behind the buckets ([Bug taxonomy](#bug-taxonomy-4-buckets--2-modes)) still motivates covering several kinds; only the cut changed.
- **`edit_kind`** replaces `mode`: `incorrect`, `missing-token`, `missing-statement`.
- **`evidence_scope`** replaces `scope` and the reasoning part of `difficulty`: `function`, `file`, `cross-file`. It is how far the reviewer must look to see that the code is wrong, which is the property added code should interfere with: unrelated files do little to a bug whose proof is three lines away, and more to one whose proof is in another file. This is the "delocalized defect" dimension of Baum et al. (2019), kept as a label instead of being folded into "hard". It is not the bug's position in its file.
- **`severity_proposed`**, with `severity_reason`: `high`, `medium`, `low`. One author's proposal against the rubric in `bug_suite.json`; two people should rate each bug independently before it is used.
- **`solo_detection`** replaces `difficulty` as a label: the bug's measured detection rate when reviewed alone. It is empty until run, and is filled from step 1 of the single-bug arm (see [The single-bug arm in two steps](#the-single-bug-arm-in-two-steps)). No bug is dropped on it: a separate calibration run, discarded afterwards, would cost about as much as step 1.

### What changed in the bugs

- **Kept as core, unchanged:** B01, B03, B06, B10, B13, B16, B17, B18, B21. (B14 is unchanged too, and became an extra bug when core was balanced on severity; see below.)
- **B08:** the edit no longer leaves an alias.
- **New core bugs** in the three files that lost theirs: B22 (`telemetry.py`), B28 (`analysis/reader.py`), B32 (`proxy.py`), and B29 in a file new to core, `pipeline.py`.
- **Extra:** B14, B23 to B27, B30, B31. **Low severity:** B15, B20 (moved), B33 (new). **Retired:** B19.

### Core balanced on proposed severity

Severity is to be an analysis variable, and the first core set had 3 high bugs to 11 medium. Three swaps make it 6 to 8 without writing a bug:

| In | Out, to extra | File |
|---|---|---|
| B32 (high) | B24 (medium) | `proxy.py` |
| B28 (high) | B23 (medium) | `analysis/reader.py` |
| B29 (high), `pipeline.py` | B14 (medium), `remediation/deadlines.py` | different files |

- **Why B14 steps out for B29.** It keeps the types as they were (3 condition, 5 value, 3 order, 3 missing-step), and B14 was found in all six pilot reviews, so it is among the least informative to keep.
- **Why not more high bugs.** B26's context file is not a bug file, and B31 fails two tests that B29 also fails; a core bug may do neither.
- **No low-severity bug in core.** The 14-bug pull requests compare high with medium only. The three low bugs stay in single-bug pull requests.
- **The core files changed by one**, so the pool of 20 files added to a 14-bug pull request has `remediation/deadlines.py` where it had `pipeline.py`. The seeds were re-checked against the new pool: 630, 632 and 637 still share 3 files across the five blocks, still the lowest of all trios from 621 to 640. For each seed, 4 of the 20 positions hold a different file than before. Nothing had been run with either core set.
- **What is fixed and what is not.** Which bugs are core is fixed before the runs. The severity labels are one author's proposal and can be revised afterwards, so the 6 to 8 split is a starting point, not a guarantee.
- **Checked:** every swapped bug alone, the 14 together (33 failing tests, exactly the union of the individual failures, none shared), and both ends of the 14-bug pull requests built and reviewed through the fulldiff path with a stand-in model (14 of 14 bug lines in the prompt).
- **Two files, two right answers.** B03 and B22 are a name two files disagree on. For B22 both sides are code the program runs, and `accepted_locations` credits a finding on the other side. For B03 the other side is a constant nothing references, so a finding there is checked by hand (see "What the suite still lacks").

### A constraint that shaped the core group

A cross-file bug can only be seen next to its context file. In single-bug pull requests `CONTEXT_FIRST` puts that file in at N=2. In the 14-bug pull requests nothing is forced in, so a core cross-file bug's context file must itself be one of the 14 bug files, or the bug would be invisible in the fulldiff arm until the seeded order happened to add it. That is true of B01, B03 and B22, and it is why B25 and B26, which are cross-file, are extra bugs. A test enforces it.

### Control files

Each bug with context files names one unrelated file of similar size (`control_files`). `CONTEXT_FIRST=control` adds it at N=2 in place of the context file. This is what makes "a related file helps" testable on the same bug: without it, the comparison is between the bugs that have context files and the bugs that don't.

It is run for every bug that has a control file, at N=2, as part of step 1: 12 bugs on three seeds, 36 reviews of two-file pull requests. The first plan was to run it only for bugs whose N=1 and N=2 results differed. That would have chosen the bugs after seeing results, with "differed" undefined for three reviews per size, and running all twelve costs less than writing a defensible rule.

### What the suite still lacks

- **Thin cells.** Type by evidence scope has 12 cells and 22 bugs; order bugs all have function-level evidence, and no missing-step bug is cross-file.
- **Three cross-file bugs in core**, for the reason above.
- **B03's cross-file evidence is an unused constant.** `ABORT_OUTCOMES` (`analysis/classify.py:23`) lists `"stalled"` and is referenced nowhere; no reviewed code reads the outcome label of an abort, and only hidden tests pin it. In the pilot the reviewer called the constant dead code in two of six reviews and reported nothing. B03 stays in core, because `remediation/verdicts.py` must stay a core bug file for B22's context, and because whether a reviewer reports a mismatch against a declared but unused value is itself worth seeing. But it is decided now, before the runs, that B03 is reported beside the cross-file bugs and not pooled with them: a miss on it does not separate "not noticed" from "noticed and discounted", and its N=1 to N=2 step adds evidence a careful reviewer may discount.
- **Unmeasured difficulty.** Four of the kept core bugs (B06, B08, B10, B18) were found 6 of 6 times in the pilot, among 13 others (so was B14, now an extra bug). If they are also found every time alone they can only act as anchors.
- **Severity is unrated**, and it overlaps with type: the three low-severity bugs are a missing step, a cleanup order and a timing value.
- **One author, one codebase.** All bugs are injected by hand into one small Python project, and written by an LLM.

---

## Why varied bugs, not mutations

**Status: Implemented.**

The simplest bug suite is single-token edits: an operator swap, a dropped call, a changed identifier. These are mutation-style bugs, and a suite made only of them has two problems.

1. **They are mostly easy.** The reviewer sees whole files staged as new, not a diff, so the size of an edit is invisible to it. What makes a bug easy is that the evidence it's wrong sits right next to it. For most single-token mutations it does.
2. **They cover only part of what real bugs look like.** Just et al. (2014) checked whether real faults are "coupled" to mutants made by common mutation operators, meaning tests that catch the mutants also catch the real fault. About 73% of 357 real faults were; the rest were not. The largest group of uncoupled faults were algorithm changes, followed by deleted code and calls to a similar-but-wrong method. A suite made only of mutation-style bugs leaves those kinds out.

**Decision:** a **mix of easy, medium and hard bugs of varied types**, with bugs allowed to span **several lines** (a "hunk"). See [Coverage of the suite](#coverage-of-the-suite).

---

## Bug taxonomy: 4 buckets × 2 modes

> **Superseded for the labels, kept for the reasoning.** The suite now labels bugs by `type` and `edit_kind` (see [The redesigned suite](#the-redesigned-suite-groups-type-evidence-scope-severity)). The research below is why the suite covers several kinds of bug and why omissions matter; the bucket and mode names are those of the first version.

**Status: Decided** (at most 4 buckets, each covering several kinds of bug, plus bugs of omission). Using "mode" as a second dimension rather than a fifth bucket is the recommended way to fit omission in; see the alternative at the end of this section.

Every bug gets a **bucket** (what kind of thing is wrong) and a **mode**:

- **Incorrect**: the code is there, but wrong.
- **Missing**: code that should be there is absent (an error of omission).

### Why two dimensions

The IBM Orthogonal Defect Classification (Chillarege et al. 1992) is the standard precedent. It sorts defects into types (Checking, Assignment, Interface, Timing/Serialization, Algorithm, and others) and, for every type, records whether something was missing or incorrect. Keeping omission as a mode, not a bucket, lets us ask "are missing-code bugs harder than wrong-code bugs?" within each bucket.

### Why omission matters

- Glass (1981) studied the errors that survive longest in large projects and found that most of them are errors of **omitted logic**: the code is simpler than the problem demands.
- In Defects4J, a widely used set of real Java bugs, almost 30% of fixes only *add* lines, and the most common fix actions add method calls, conditionals and assignments (Sobreira et al. 2018).
- Tan et al. (2014) list "missing features" and "missing cases" as their own root-cause subcategories.

Omission bugs are also harder to review in principle: nothing on the page is wrong, so the reviewer has to notice an absence.

### The buckets

Each bucket lists the kinds of bug it covers, as a checklist for designing bugs; they are not a label on each bug, because with 14 bugs most kinds would hold one bug or none. The kinds are language-agnostic. The "Current" column maps the suite's 14 bugs.

#### Bucket 1: Logic & control flow

Bugs in the decisions that pick which code runs. The values are fine; the program takes the wrong path.

| Kind | What it is | Incorrect | Missing | Current |
|---|---|---|---|---|
| Boundary | A limit, index or range is off by one step | `<` instead of `<=`; slice takes the first *n* instead of the last *n* | (a missing edge check counts as a guard) | B01, B06 |
| Condition | A boolean condition selects the wrong set of cases | `and`/`or` swapped; negation flipped | a clause dropped from a compound condition | |
| Guard | A check that protects later code | the guard tests the wrong thing | no empty/null/range check before use | missing: B18 |
| Missing case | A known input category has no branch | routed to the wrong branch | no branch for one status or input shape, so it hits the default | |
| Control transfer | Leaving a block or loop at the wrong point | `return` in the wrong block; loop exits early | missing `return`/`break`, so execution falls through | B13 |

#### Bucket 2: Data & values

Bugs in the values that get computed, read or passed. The path is right; the data is wrong.

| Kind | What it is | Incorrect | Missing | Current |
|---|---|---|---|---|
| Wrong identifier | Reads or writes the wrong variable, field or attribute | `name` instead of `stem`; a sibling field | | |
| Constant | A hard-coded value is wrong | wrong label, status code, threshold | | B03 |
| Arithmetic | A computed value uses the wrong formula | wrong operator or precedence | a missing conversion, e.g. ms → s, so units don't match | missing: B17 |
| API use | Calling a function the wrong way | wrong function; wrong argument value or order | a needed transform call dropped (`.lower()`); an argument left off | missing: B08 |
| Aliasing | Two references share one object | shallow copy, then nested data is mutated | no copy, so the caller's data is mutated | |
| Type or format | A value has the wrong representation | wrong parse, truncation, encoding | a missing decode or parse; a missing length cap | missing: B21 |

#### Bucket 3: State & ordering

Bugs in what an object remembers between uses, and in the order things happen. Each statement can be correct on its own; the bug is in timing or history.

| Kind | What it is | Incorrect | Missing | Current |
|---|---|---|---|---|
| Initialization | State starts with the wrong value | wrong initial value | a field never set on one path | |
| Reset | State not cleared when it should be | the wrong field is reset | a field not cleared; a cache never invalidated | missing: B15 |
| Statement order | Correct statements in the wrong sequence | cap applied before jitter; state updated before the check that reads it | | B16 |
| Iteration order | Data processed in the wrong order | wrong sort key | a dropped `reversed` or sort | missing: B10 |
| Concurrency | Correct alone, wrong when runs overlap | lock covers too little; check-then-act race | missing lock or synchronization | |

Lu et al. (2008) found that about a third of real non-deadlock concurrency bugs are **order violations**, which is why concurrency sits in the same bucket as statement order.

#### Bucket 4: Error handling & cleanup

Bugs on the failure path. The normal path works, so ordinary testing rarely exercises them.

| Kind | What it is | Incorrect | Missing | Current |
|---|---|---|---|---|
| Catch scope | The handler catches the wrong set of errors | too broad (hides failures) or too narrow | | |
| Swallowed or masked error | A failure turned into normal output | `except: pass`; a fallback that hides a failure | | |
| Wrong error signal | The failure reported in a way the caller misreads | wrong exception type, status code or label | | B14 |
| Missing handling | An expected failure has no handler | | no try/except where a call can fail | missing: B19 |
| Cleanup | Resources not released correctly | cleanup on the wrong path | no `finally`/close, so resources leak | B20 |

### How common each bucket is in real software

| Bucket | Evidence | Share in the wild |
|---|---|---|
| 1. Logic & control flow | Tan et al. 2014 (missing cases, corner cases, control flow); Pan et al. 2009 (if-condition changes); ODC Checking | largest |
| 2. Data & values | Pan et al. 2009 (method-call argument changes); Richter & Wehrheim 2022 (changed identifier, operand, function name); ODC Interface, Assignment | large |
| 3. State & ordering | ODC Timing/Serialization; Lu et al. 2008 | small |
| 4. Error handling & cleanup | Tan et al. 2014 (exception handling, roughly 1–4% of semantic bugs) | smallest |

The supporting numbers:

- Tan et al. (2014) sampled 2,060 bugs from Linux, Mozilla and Apache. Semantic (logic) bugs were 70–87% of root causes, and their share grew as projects matured. Concurrency bugs were about 1–14%.
- Pan et al. (2009): across seven Java projects, the most common single fix patterns were changing a method call's argument values (about 15–26% of fixes) and changing an `if` condition (about 6–19%).
- Simple one-statement bugs are frequent: about one per 1,600–2,500 lines of code in popular Java projects (Karampatsis & Sutton 2020). In Python projects the most common are changing the identifier used, changing a binary operand, calling the same function with more arguments, calling the wrong function, and wrapping an expression in a function call (Richter & Wehrheim 2022). Most of the current 14 bugs match these patterns, so the easy tier is realistic.

**Implication.** Buckets 1 and 2 should hold most bugs, to stay realistic. Buckets 3 and 4 are rarer in practice; a few bugs each is enough. They are there to test difficulty, not to mirror frequency, and the paper should say so.

### Coverage of the suite

**Status: Superseded.** This is the first version's coverage; for the current mix see "The mix" in [`llm-gauze-bug-suite/README.md`](llm-gauze-bug-suite/README.md). The first version covered every cell:

| Bucket | Incorrect | Missing |
|---|---|---|
| 1. Logic & control flow | B01, B06, B13 | B18 |
| 2. Data & values | B03 | B08, B17, B21 |
| 3. State & ordering | B16 | B10, B15 |
| 4. Error handling & cleanup | B14, B20 | B19 |

That's 4/4/3/3 across the buckets, close to the real-world ordering above, and 7 incorrect / 7 missing. Four of the omissions drop a **whole statement or block** (B15, B18, B19, B21), the case where nothing visible on the page is wrong. Details of each bug: [`llm-gauze-bug-suite/README.md`](llm-gauze-bug-suite/README.md).

**Alternative considered:** omission as its own bucket (1. Logic & data, 2. State & ordering, 3. Error handling, 4. Omission). It fits the 4-bucket limit, but "missing" would no longer be comparable across bug kinds.

---

## Difficulty

**Status: Superseded.** The `difficulty` label has been removed: the pilot contradicted it (see [The redesigned suite](#the-redesigned-suite-groups-type-evidence-scope-severity)). What it tried to capture is now two things: `evidence_scope`, a property of the code, and `solo_detection`, a measurement. The first version's rubric was:

Difficulty is assigned from observable properties of the bug, not from intuition, so it can be reported and challenged:

- **Easy**: the evidence is within a few lines, the code looks wrong on its own, and it breaks on ordinary inputs. Bugs: B06, B08, B14 (its own docstring and error message, two lines away, name the right exception), B17 (a character count compared directly with a token budget).
- **Medium**: you have to reason across functions in the same file (a docstring, an invariant, another method), or it only breaks on an edge case (zero, empty, last attempt, reuse). Bugs: B10, B13, B15, B18, B20, B21 (`overflow.py` states the cap itself, in the method name and two docstrings).
- **Hard**: the code looks idiomatic and correct on its own. Seeing the bug needs a contract stated in another file, or reasoning about time, ordering or concurrency. Bugs: B01 and B03 (the cross-file bugs), B16 (the statement-order swap) and B19 (a record file can vanish between being listed and being opened).

**Why "delocalized" counts as harder.** Baum et al. (2019) seeded defects into code changes reviewed by 50 people. Reviewers' working-memory capacity was associated with finding *delocalized* defects (ones that need information from several places) but hardly at all with other defect types. That makes "where the evidence lives" a sensible difficulty dimension.

**Recommended check (open):** run one strong model on each bug alone, at the smallest PR, and use its detection rate to confirm the labels. It's cheap, and it answers "how do you know it's hard?"

---

## What fits llm-gauze

**Status: Decided.** Checked against the code at the pinned commit.

Buckets 1, 2 and 4 apply throughout. Bucket 3 applies, but less of it than first assumed:

| Kind | Applies? | Where |
|---|---|---|
| Initialization | Yes | detector constructors and `from_settings()`; `Telemetry.__init__` |
| Reset | Partly | **Not** the `reset()` methods (see below). Real candidates are state cleared or updated *during* a run: `Telemetry.set_upstream_down` clearing `_upstream_down_since`; `StallDetector._prune` dropping aged-out events; the runaway detector's `_saw_content` disarm |
| Statement order | Yes, widely | backoff computation, the retry loop in `proxy.py`, telemetry emits, record writes |
| Iteration order | Yes | already covered by B10 |
| Concurrency | Not in the 14 files | `Telemetry` has a `threading.Lock`, but every caller (the proxy, the pipeline and the async `/metrics` endpoint) runs on the one asyncio event-loop thread, so the lock is never contended. The only worker thread is the recorder's file write in `recorder.py`, which is not one of the 14 bug files |

**Avoid bugs in `reset()`.** `StallDetector.reset()`, `RunawayDetector.reset()` and `ThinkingLoopDetector.reset()` are never called in production: `pipeline.py` builds fresh detectors for every stream. The only caller is one test. A bug there would be dead code, unfair to the reviewer and easy to challenge.

**Avoid redundant guards.** The check at the top of `StallDetector.note()` that skips empty events is also dead in practice: `pipeline.py` filters empty deltas before calling `note()`. A bug that removes it would change nothing.

**Result:** 3 bucket-3 bugs (B10, B15, B16) and **no concurrency bug**. Removing a lock from `Telemetry` would compile, lint and could be "caught" by a test that holds the lock, but in llm-gauze nothing ever contends for it, so it would not be a real bug. The one real concurrency site, `recorder.py`, would have meant adding a new bug file, which changes the distractor pool and the pre-registered seeds.

---

## Scoring and suite shape

**Status: Implemented.**

- **Both sides of a mismatch score.** When a bug is a disagreement between two files, a finding on the other file is the same defect. `accepted_locations` lists those lines (B22: `remediation/verdicts.py:67`) and they count at tier 1. This holds where the other side is code the program runs. B03's other side, `analysis/classify.py:23`, was an accepted location at first and is now a symptom entry in `known_issues.json`: the constant on that line is unused, a finding there may say only that, and so it is read by hand instead of credited.
- **Range scoring.** `score.py` counts a finding as a hit if it names the bug's file and a line inside its `line_range`: the exact line for single-line and token-level bugs, and any changed line for multi-line edits (B16 spans lines 78–79).
- **Omission bugs are scored at the gap.** There is no wrong line to point at, so a statement-level omission counts as found within **±3 lines** of the gap (B15, B18, B21), or for a missing `try`/`except` around a block, within 3 lines of that block (B19). Token-level omissions (B08, B10, B17) still need the exact line.
- **Two automatic tiers, plus manual.** Tier 1 is the range rule above. Tier 2 also accepts the enclosing function's signature and docstring (`signature_range`), because a reviewer who describes the right bug often points at the function. Each tier has its own false-positive count, so a finding credited at tier 2 isn't also a tier-2 false positive. Neither tier can credit a correct finding placed elsewhere (a fix at another line of the function, or in a caller), so every finding is also exported to `findings.csv` for manual judgment against the bugs' `root_cause`. Tier 1 is the strict lower bound; the gap between tier 1, tier 2 and manual shows how much the result depends on location scoring.
- **The per-bug "line shown" flag checks every line a bug needs.** Each bug lists `shown_lines`: its buggy line(s), or for a statement-level omission the lines either side of the gap. `bug_lines_shown` (see [Keep OpenCode's default output cap](#keep-opencodes-default-output-cap)) is true only if all of them were shown. Tested against real OpenCode 1.19.4 output: a read that stops one line short does not count.
- **No leftover tells.** Deleting code often leaves traces: an unused import, a variable that's assigned but never read, a now-pointless `if`. Some trip `ruff` (F401, F841). All 14 bugs pass `ruff`, and a hand check found no other traces. B13's near-pointless `if` was checked and is evidence (the bug's real consequence), not a tell; see "Evidence vs tells" in the bug-suite README.
- **Every bug keeps the existing validation:** `ruff` clean, `mypy` error count unchanged, at least one failing test (with a repro test where the upstream suite misses it), and all bugs together fail exactly the union of their individual failures.

---

## Open questions about the bug suite

| Question | Decision | Status |
|---|---|---|
| How many bugs? | **14 per pull request** (the core group). More bugs per PR would make bug density even less realistic, and bugs in one review are correlated. **8 extra and 3 low-severity bugs** are used one per pull request only | Decided, implemented |
| Which files? | **14 files, one bug each.** The smallest PR is the 14 bug files; the distractor pool, `N_STEP=4` (sizes 14–34) and the pre-registered seeds (630, 632, 637) are set for these files | Decided, implemented |
| Two bugs per file? | Never in one pull request. Across single-bug pull requests, yes: extra and low-severity bugs may share a file with a core bug (`proxy.py` hosts five). Such bugs are not independent samples; group by file | Decided, implemented |
| Include concurrency? | Include one only if it is testable and real; it was not real in these files (see [What fits llm-gauze](#what-fits-llm-gauze)) | Decided: none |
| Omission tolerance | ±3 lines of the gap | Decided, implemented |
| Real bugs from upstream history? | Synthetic only, or also revert real fixes. The repo has only a few fix commits (e.g. `3022573`, `1831229`, `c2af025`), not yet checked for clean reverts at the pinned commit. Even one or two would ease the "LLM-written bugs" threat | **Open** |
| Empirical difficulty check | Step 1 of the single-bug arm reviews each bug alone once per seed; record the rate in `solo_detection`. It replaces the difficulty label (see [The single-bug arm in two steps](#the-single-bug-arm-in-two-steps)) | **Open**: not yet run |
| Severity ratings | `severity_proposed` is one author's reading of the rubric. Two people should rate independently and report agreement | **Open** |

---

# Experiment settings

## Step size 4 (`N_STEP=4`)

Pull-request sizes are 14, 18, 22, 26, 30, 34. The sizes are nested (each size contains the previous one's files), so adjacent sizes are strongly correlated. A step of 1 would give 21 sizes but not 21 independent observations; most of the cost would buy redundancy. Step 4 keeps the shape of the recall-vs-size curve with 6 buggy workspaces.

Step 3 was considered and rejected: it gives 14, 17, ..., 32 and never reaches 34, the full-codebase size. Step 4 lands on both endpoints.

## Clean controls at 14 and 34 only (`CLEAN_NS="14 34"`)

Clean controls are the same pull request without the bugs, so any finding on them is a false positive. They exist to check whether the false-positive rate changes with size, not to trace a curve.

Both endpoints are on the size grid. A middle control (e.g. 26) adds little: with one review per control per seed, a middle point gives a very noisy rate. 34 is kept because it is the size where a false-positive check matters most.

## Timeout of 1 hour (`TIMEOUT=3600`)

A longer cap lets one hung review stall a whole batch. Test reviews took 254 s (N=14) and 403 s (N=34), so 1 hour leaves about 9× headroom over the largest.

The risk of a cap is bias: if large-N reviews are the ones that time out, the surviving results skew toward easy runs. Check `duration_s` in the first real batch and raise the cap if any review gets close to it.

## Three seeds, fixed in advance (630, 632, 637)

The seed only controls the order in which the 20 distractor files are added. One seed means one ordering, so a single unlucky file could produce a step in the curve that looks like a threshold effect. Multiple seeds turn the ordering into something we can average over.

Seeds are spent in preference to repeats because a new seed adds more independent information than re-sampling the model at the same ordering.

Three is a minimum. It gives 2 degrees of freedom, so the 95% t-multiplier is about 4.3 and confidence intervals will be wide. It is enough to see a large effect, not a small slope. Seeds 4 and 5 can be added later without invalidating anything, since each seed is its own `RUN_NAME`.

### How the values were picked

With step 4, each size adds the next block of 4 distractors. We reproduced the shuffle using `build_workspaces.py`'s own logic for seeds 621 to 640 and chose the trio whose blocks overlap least across seeds. That trio is 630, 632 and 637, with only 3 shared files across all five blocks combined. The consecutive seeds 621, 622 and 623 were worse: 621 and 622 add several of the same files early (for example `prompt_trim.py`, `cli.py`, `pipeline.py`).

The selection looked only at file order, never at results, so it does not bias the experiment. The seeds are fixed before any results exist, and should not be added to or swapped afterwards. Use the same seeds for every model so models are compared on identical workspaces.

The check was done on the llm-gauze file pool, and repeated when the core files changed (see [Core balanced on proposed severity](#core-balanced-on-proposed-severity)): the trio is still the best of the twenty seeds. A second codebase has a different pool, so the same check has to be repeated there.

## One experiment per seed, named from the seed (`RUN_NAME`)

`exp.sh` locks the design settings per `RUN_NAME` and refuses to mix results made under different settings. A different seed is a different design, so each seed needs its own `RUN_NAME`.

Hardcoding a seed into the name (`...-s630`) would drift out of sync with `SEED` as soon as someone overrode one and not the other. The name is therefore built from the values: `<you>-<model>-s<seed>`, e.g. `shehsawarali-qwen3.8-flash-s630`. `SEED=632 ./exp.sh build` then automatically becomes a separate experiment. An explicit `RUN_NAME` still wins if you set one.

The name has since gained the other settings that make a different design: the mode, the bug set, control files first, and an explicit size list (`<you>-<model>[-fulldiff][-control][-<bug IDs>][-n<sizes>]-s<seed>`). The default arm's name is unchanged.

## `MODEL` as a setting

We plan two models, and the model has to be part of what is locked: results from different models must never be mixed under one `RUN_NAME`. `MODEL` is a setting in `experiment.conf`, passed to OpenCode with `--model` (which overrides `opencode.json`), included in the locked settings, and included in the experiment name. `MODEL=opencode/<name> ./exp.sh ...` runs another model.

`opencode.json` still holds the reviewer's permissions and sampling settings, which should be the same for every model so that the model is the only thing that changes.

`small_model` in `opencode.json` is not overridden by `--model`. It was checked before the second model was run (see [What was checked](#what-was-checked-before-the-run)): OpenCode uses it for one request per session, the session's title, which does not feed the review.

## The second model: GLM 5.3 Flash

The first model was Qwen3.8 Flash (`opencode/qwen3.8-flash`). The second is **GLM 5.3 Flash (`opencode/glm-5.3-flash`), at temperature 1.0 and top_p 0.95**, the sampling the first model ran with. It is the default `MODEL` in `experiment.conf` from here on.

### Why a second model

One model's curve may be that model's quirk. In related work, longer inputs lower bug-finding accuracy by an amount that differs between models (Lee et al. 2024). A second model on the same pull requests says whether the size effect is shared. There is time and budget for one more model, not two.

### Why this one

It was picked on four criteria, after the Qwen results and before any GLM review was run.

| Criterion | GLM 5.3 Flash | Why it matters |
|---|---|---|
| Sampling can be set, and to the same values | Z.ai recommends temperature 1 and top_p 0.95 ([model page](https://docs.z.ai/guides/vlm/glm-5.3-flash)), which are the values the Qwen run used | The model is then the only thing that changes, and neither model runs off its vendor's recommendation |
| Same limits | 1M-token context, 128K-token maximum output (same page) | `OUTPUT_TOKEN_MAX=128000` and the 34-file pull requests carry over unchanged |
| Same price class | $0.15 in, $0.50 out per 1M tokens on Zen; Qwen3.8 Flash is $0.15 and $0.47 ([Zen prices](https://opencode.ai/docs/zen)) | The whole design can be repeated (about 390 reviews) within the remaining budget |
| A different lab | Z.ai; Qwen is Alibaba's | A shared result is not one vendor's training or serving |

All figures are as read on 14 December 2026.

### The models not chosen

| Model on Zen | Why not |
|---|---|
| GPT 6 Luna | Temperature cannot be set while it reasons: a request with a temperature at medium effort is reported to fail with a 400 error ([report](https://aivax.net/blog/temperature-not-supported-with-this-model-gpt-6-reasoning-effort/), a third party's test, not OpenAI's page). The reviewer configs would have to drop their sampling settings, and the two models would no longer share a config. |
| Claude Haiku 5.5 | Anthropic says to omit temperature, top_p and top_k ([model page](https://platform.claude.com/docs/en/models/haiku-5-5/overview)). On Zen its price is five times higher for prompts over 100K tokens, which the largest pull requests are. |
| DeepSeek V4.1 Flash | Its recommended sampling fits (temperature 1.0, top_p 0.95 or 1.0). But a new snapshot (1214) was reported on the day of the choice, so the model behind the name could change during the run, and its Zen price was a discount with no end date. |

### What is the same for both models

Everything but `MODEL`:

- **The pull requests.** Same bug suite, same three seeds, same file sequences. `ORDER_KEY` does not hold the model, so each review of the second model sees the files in the order the first model saw them: the runs are paired review by review.
- **The reviewer.** Same OpenCode version, same prompts, and the same reviewer config files, byte for byte: `OPENCODE_JSON` in a GLM experiment's `settings.txt` equals the Qwen experiment's. A unit test holds the two files to those hashes.
- **The limits.** Same output cap, timeout and retries.
- **The procedure.** Arm 1 in two steps, with the same rule applied to the second model's own step 1.

### What is not matched

- **Thinking effort.** Neither run sets it. Z.ai recommends `reasoning_effort: max` and says thinking cannot be turned off; OpenCode sends no effort field for this model (checked below), so each model thinks at its own default. Report it as that.
- **The kind of model.** Both are low-cost reasoning models with a 1M-token window. Two of them agreeing says little about frontier models.
- **The endpoint.** On Zen, Qwen3.8 Flash is served in the Anthropic messages format and GLM 5.3 Flash in the OpenAI chat-completions format, so OpenCode builds the two requests through different adapters.
- **Token counts.** The models tokenize differently, so one pull request has two prompt-token counts. Within a model, use its own recorded prompt tokens. Across models, compare by N or by `staged_tokens_est`, which is the same for both.
- **The middle sizes.** Step 2 picks bugs from each model's own step 1, so N=4, 8 and 16 hold different bugs for the two models. Compare the models on the two ends, which every bug has.

### What was checked before the run

With OpenCode 1.19.4, the unchanged `opencode.fulldiff.json`, `--model opencode/glm-5.3-flash` and the provider pointed at a local stand-in server (no model call, no key):

- The review is one request to `chat/completions` with `model: glm-5.3-flash`, `temperature: 1`, `top_p: 0.95`, `max_tokens: 128000` (with `OUTPUT_TOKEN_MAX=128000`), no tools and no reasoning-effort field.
- One more request per session goes to `small_model`, still `qwen3.8-flash`: it carries only "Generate a title for this conversation", at temperature 0.5, and its answer is the session's title. It does not feed the review. When that request fails, the review still completes.

So a GLM review also makes one small Qwen call, and `small_model` is left alone: changing it would change the config's hash and break the byte-for-byte match with the first model.

Not checked: a real GLM call. OpenCode used the model list built into 1.19.4, because the live list could not be reached from where the check ran. `./exp.sh test` on one experiment of each arm is the check that Zen accepts these settings, and it shows the cost and time of one review.

## One repeat per workspace (`REPEATS=1`)

Compute is limited. At one repeat a run is 8 reviews (6 buggy sizes plus 2 clean controls). Repeats re-sample the model at the same ordering, which is the least valuable use of compute (see seeds above). The setting can be raised later and `./exp.sh run` will add the missing reviews, since finished reviews are skipped and `REPEATS` is not a locked setting.

## Keep OpenCode's default output cap

OpenCode does not hand a long command output to the model in full: `git diff --cached` on a large pull request is cut down (the full diff is about 156,000 characters at N=14 and 310,000 at N=34). The agent has to open the files it didn't get itself. We do not raise or work around this limit.

The reviewer here is an agent, and real agentic reviewers also decide what to open and run inside a tool harness with its own limits. Which files the agent chooses to look at, and what the harness shows it for free, is part of the system being measured, not noise to remove. Raising the cap would model a different kind of reviewer (one that gets the whole diff in its prompt).

What this means for the analysis:

- **Report it, don't correct for it.** Every result records `diff_output_truncated` and, per bug, `bug_lines_shown`. `./exp.sh score` prints them next to recall: per review (`shown` = bug lines the reviewer was shown, `trunc` = whether OpenCode cut a diff short) and per N (mean recall, mean share of bug lines shown, share of reviews with a truncated diff). It also labels each missed bug "never shown" or "shown", and writes the same columns to `scores.csv`. Always quote recall together with these.
- **The unit is the bug's line, not the file.** A file counts as seen if its header was shown, even when the hunk with the bug was cut off, and misses a file whose lines were shown with the header cut off. So we record, per bug, whether its exact line was in anything the agent was shown. `run_reviews.py` maps each tool output to (file, line) pairs: the visible part of a `git diff` is located inside the workspace's own staged diff; a `read` of a workspace file gives its exact `N:` lines; a `read` of OpenCode's saved copy of a truncated output is located the same way; `grep` gives `Line N:` matches. It never overstates: text that cannot be placed exactly once, or a line shown only in part, is not counted. "Shown" is exposure, not attention: a line inside a 51 KB window can be shown and skimmed.
- **Scope the claim.** The result is about an OpenCode-style agent with default tool limits. It says how reviewer performance changes with PR size for that kind of system. It does not, on its own, show that the model's attention degrades with context, because part of any drop may be coverage the harness never gave it.
- **Harness-specific.** How much of a PR is shown for free is a property of this harness. Other agentic reviewers may behave differently, so do not generalize the shape of the trend beyond that.
- **The full-diff condition** that separates the tooling effect from the model effect is `MODE=fulldiff`; see [Two review modes and three arms](#two-review-modes-and-three-arms-mode).

Truncation, as measured (OpenCode 1.19.4): the cap is 2,000 lines or 51,200 bytes, and the model is shown the end of what OpenCode captured. But OpenCode reads a command's output in the background and stops as soon as the command exits, so output still in transit is lost. Running the agent's exact `git diff --cached` repeatedly through OpenCode's own shell tool (`opencode debug agent build --tool bash`), the end of the diff was lost in 5 of 10 runs at N=34 and 2 of 5 at N=14, at a random point, and the saved "full output" file was cut at the same point. The same happens on 1.19.6. So a review can be shown a window from the middle of the diff rather than its end. The bug-line flag records what was actually shown either way, so this is reported, not corrected, like the cap itself.

## Two review modes and three arms (`MODE`)

**Status: Implemented.** Run end to end against a stand-in model that returns a fixed answer; not yet against a real model.

### Why a second mode

The research question is what adding code to the reviewer's context does to detection. The agentic reviewer does not answer it on its own, for two reasons:

1. **N is not what the agent reads.** Every workspace holds the whole repository; N only sets how many files are staged. In the December 11 pilot (PR #12) the reviewer opened 16 to 27 files at N=14, and its peak context averaged about 122k tokens at N=14 against 168k at N=34: a 1.4× difference for a 2.4× difference in files.
2. **Coverage moves with N.** How much of the diff OpenCode shows for free, and what the agent then chooses to open, both change with size (see [Keep OpenCode's default output cap](#keep-opencodes-default-output-cap)).

`MODE=fulldiff` removes both: every staged file is in the prompt, whole, and the reviewer has no tools. N files is then exactly what is in the model's context. It also costs one model call per review, where an agentic review re-sends its growing context at every step.

### Why three arms

| Arm | Bugs per pull request | Mode |
|---|---|---|
| 1 | 1 | fulldiff |
| 2 | 14 | fulldiff |
| 3 | 14 | agentic |

- **One bug per pull request (arm 1)** lets N start at 1. With 14 bug files the smallest pull request is already about 37k tokens of the repository's 74k, a 2× range; a single bug file is between about 600 and 15,000 tokens. Detections are also independent, where 14 bugs in one review share its coverage and file order.
- **The number of bugs never grows with N.** That would change context size and the number of bugs competing for the reviewer's attention at once.
- **Arm 2 stands between the other two.** Without it, arms 1 and 3 differ in bugs per pull request and in mode at once. With it, each difference has a pair of arms, but neither pair is as clean as "differ only in" would suggest:
  - **Arms 1 and 2 meet at N=34 only.** That is the one size both have. Both stage all 34 files there, in the same mode, so a core bug reviewed alone can be compared with the same bug among 13 others. The two arms order the 34 files differently, 11 of arm 1's 25 bugs are not in arm 2, and arm 1 has no size between 16 and 34, so this is a comparison at one point, not of two curves.
  - **Arms 2 and 3 differ in the mode, on identical pull requests and file orders, and the mode is a bundle.** Tools or none; access to files outside the pull request; whole numbered files or a diff OpenCode may cut; one model call or many turns; and the parts of the prompt that have to differ. A difference between arms 2 and 3 is a difference between two reviewers, and can't be assigned to any one of these.

### Choices in the fulldiff mode

- **Whole files with line numbers, not a unified diff.** Every staged file is new, so a diff is the file with a `+` on each line. Findings are scored by line number, and a model given 1,500 unnumbered lines would have to count them; a miscount would be scored as a missed bug. Lines are numbered `N: text`, which is how OpenCode's read tool shows a file to the agentic reviewer, so in both modes the reviewer reports numbers it was shown.
- **Same harness.** The fulldiff review still goes through `opencode run` on the pinned version, with the same system prompt, sampling settings and output cap. Its config (`env-setup/opencode.fulldiff.json`) differs from `opencode.json` only in permissions: everything is denied, and OpenCode then offers the model no tools at all (checked on 1.19.4: the request carries an empty tool list). A test keeps the two files from drifting apart.
- **Same instructions.** `review_prompt_fulldiff.txt` keeps the agentic prompt's reporting rules and answer format word for word. It differs where it has to: it says the files follow and that there are no tools, and it repeats the instruction to answer after the pull request, which can be over 300 KB long.
- **Delivery.** The prompt goes to `opencode run` on stdin, because a command-line argument is capped (128 KB on Linux). Checked on 1.19.4: a 420 KB prompt arrived as the user message, unchanged, in a single request.
- **`bug_lines_shown` is still measured, not assumed.** It is true only if the bug's lines are in the prompt that was built and match the staged diff.

### What the modes do not fix

- **Related and unrelated files, on the same bug, at one size only.** The twelve bugs with context files are each reviewed at N=2 with the context file and with the control file (see [Control files](#control-files)). Beyond N=2 there is no such pair, and the thirteen bugs without context files have no related file to add.
- **N in files is a coarse size.** Bug files run from 62 to 1,542 lines. Use `staged_tokens_est`.
- **The size range is still one small repository** (at most ~74k tokens).
- **The fulldiff reviewer is a different system**, not a cleaner version of the agentic one: it cannot look anything up. Report the arms side by side; the gap between arms 2 and 3 at the same N is the harness effect.

## Context files first in single-bug pull requests (`CONTEXT_FIRST`)

**Status: Implemented** (on automatically when `BUG_SET` is a single bug).

**The problem.** Some bugs list `context_files`: the files that state the contract the bug breaks. For the cross-file ones (B01 and B03 in the first suite) the bug cannot be seen without that file; for others (B15, B18, B20, B21) it helps. In a 14-bug pull request this does not matter: B01's and B03's context files are bug files, so they are always staged. In a single-bug pull request the context file is a distractor like any other, and the seeded shuffle decides at which size it arrives: with seed 630 on the sizes 1, 2, 4, 8, 16, 34, `proxy.py` first appeared in B01's pull request at N=16 and `classify.py` in B03's at N=8. That skews the size curve two ways:

- For these bugs detection *rises* when the file arrives, the opposite of the hypothesis, and in a pooled curve it cancels part of any real decline.
- The rise lands at a different size for each seed, so averaged over seeds it reads as noise.

**The rule.** In a single-bug experiment the bug's context files are the first files added, in the order the suite lists them; the seeded shuffle orders the rest. So N=1 is always the bug file alone, and N=2 always adds the context file.

**Why every bug with context files, not only the cross-file ones.** (The numbers below are for the redesigned suite: 12 of its 25 bugs list context files, and for B01, B03, B22, B25, B26 and B33 the bug cannot be seen without them.)

- **The same skew, smaller.** If a context file helps at all, leaving it to the shuffle adds seed-dependent variation for the other bugs too.
- **A mechanical rule.** "If the suite lists context files, they come first" needs no judgement about which bugs are cross-file enough.
- **More data on the proposal's related-versus-unrelated question.** N=1 against N=2 is a "related file added" step for twelve bugs, not only the cross-file ones.

**Why N still starts at 1 for these bugs.** N=1 is the buggy file alone, the proposal's minimal-context baseline, and for these bugs N=1 against N=2 is the only place the design adds a related file on purpose.

**What follows for the analysis.**

- **Don't pool the N=1 to N=2 step across all bugs.** It adds a related file for the twelve bugs with context files and an unrelated one for the rest. Report the two groups side by side.
- **From the point a bug's context files are staged, every further file is unrelated**, for every bug. That part of the curve can be pooled; for the cross-file bugs it starts at N=2.
- **Between the two groups the comparison is across different bugs**, so a difference can come from the bugs, not from the file. The controlled version is `CONTEXT_FIRST=control`: the same bug at N=2 with its control file, an unrelated file of similar size (see [Control files](#control-files)).
- **For these bugs N=2 is identical in every seed**, since nothing in it is random. It gives true repeats, as N=1 does.
- **Sizes at N=2 differ a lot**: `main.py` is 73 lines, `config.py` about 7,600 tokens, `proxy.py` about 15,300. Use `staged_tokens_est`.

**Why it is off for `BUG_SET=all`.** The core cross-file bugs' context files (for B01, B03 and B22) are bug files, so they are staged at every size. Forcing the other core bugs' context files to the front would change the pull requests of the 14-bug arms, which the seeds were set up for.

## The single-bug arm in two steps

**Status: Implemented** (`opencode-review/single_bug_plan.py`). The rule below was committed before any single-bug review was in the repository. Don't change it once step 1 has run.

**The problem.** Six sizes (1, 2, 4, 8, 16, 34) for 25 bugs on three seeds is 450 reviews. For a bug that is found every time alone and every time among all 34 files, the nine to twelve reviews in between will almost certainly say the same thing again.

**The plan.**

- **Step 1: the two ends, for every bug.** N=1 and N=34, plus N=2 for the twelve bugs with context files. 62 reviews per seed, 186 on three seeds, plus 18 clean controls, plus the 36 control-file reviews at N=2 (see [Control files](#control-files)): 240 reviews in 111 experiments.
- **Step 2: the sizes in between (4, 8, 16), for the bugs the rule picks.** 9 reviews per bug, so at most 198 if all 22 core and extra bugs were picked.

**Why the ends first.** The research question is whether a bug is found less often in a large pull request than in a small one. The two ends measure that directly, for every bug. The middle sizes say *where* between the ends a change happens, which is only a question for a bug that changes.

**The rule.**

1. A bug's two ends are N=34 and the largest step-1 size below 4: N=2 if the bug has context files, N=1 if not.
2. A bug is left out of step 2 if it was found in every run at both ends, or in no run at either end.
3. Every other bug gets the middle sizes. That includes a bug with mixed results at both ends (2 of 3 and 2 of 3, say): it is neither at the floor nor at the ceiling, so more reviews of it can still show something.
4. Low-severity bugs are never given step 2.
5. A bug is decided on exactly three reviews at each end, one per seed. With fewer it waits for the missing ones; with more it is not decided, because something other than step 1 is in the count.
6. The reviews that count are step 1's: single-bug fulldiff experiments on the study's seeds, made with the current bug suite and one reviewer setup (model, OpenCode version, reviewer config, prompt). `step2` reads this from each results folder's `settings.txt`, lists the folders it leaves out, and refuses to run across two setups. Without this, a trial on a fourth seed or a second model's runs would change which bugs are picked.

**Why these choices.**

- **N=2 as the low end for bugs with context files.** For them the step from N=1 to N=2 adds the related file, and step 1 measures it in full. The middle sizes lie between 2 and 34, where every further file is unrelated, so those are the ends that say whether the middle is worth running.
- **No N=2 for the other bugs.** There it would add one unrelated file. If one unrelated file matters, step 2 shows it at N=4 with more to go on.
- **No step 2 for low-severity bugs.** They measure whether the reviewer reports a defect it may have noticed, and the two ends are enough to see whether that changes with size. With three bugs there is no curve to draw.
- **Tier-1 detection** (the bug's line, or an accepted location) decides, as scored by `score.py`. The picker does not read explanations.
- **Near misses are settled by a person, before the decision.** A reviewer can describe a bug and name the line where the wrong value is used, a line or more below the one that sets it. In the first real fulldiff run this happened to B08 (line 65 reported, line 64 expected) and turned a detection into a miss and a false positive. In a single-bug pull request one such review can change a bug from "found every time" to "moved". So a missed review with an unmatched finding within 10 lines of the bug, or on one of its known symptom lines, is read both ways. If the rule gives the same answer either way, it is only noted. If not, the bug is marked `check` and gets no step-2 commands until someone has read the finding and ruled on it (`--credit` or `--miss`, both printed with the plan). The window is wide on purpose: it only decides what a person looks at, and nothing is credited automatically.

**What three runs can and cannot tell.** The rule directs the budget; it is not a test. A bug that is really found 80% of the time at both ends shows 3 of 3 at both about a quarter of the time (0.8^6 = 0.26) and is then left out. So "left out of step 2" means "no sign of a change in six reviews", not "unaffected by size". It also assumes detection does not dip and recover between the ends: a bug found at N=1 and at N=34 but missed at N=8 would go unseen.

**What this does to the analysis.**

- **The main comparison is step 1**: the low end against N=34, over all bugs (low-severity apart). No bug was chosen on its results, so it is not biased by the selection.
- **The middle sizes are read per bug.** The reviews at 4, 8 and 16 are new and played no part in picking the bug, so each rate is a fair estimate for that bug at that size.
- **Don't average by N across the arm.** N=4, 8 and 16 hold only the picked bugs; a mean there is over other bugs than the mean at N=1. `score.py` prints a note when sizes hold different bugs.
- **Don't take the effect size from the picked bugs.** They were picked partly *because* their ends differed in three runs, and some of that difference is chance. Among them the drop from the low end to N=34 looks larger than it is. Quote the effect over all bugs, from step 1.
- **Report the selection.** State the rule, that it was fixed in advance, and how many bugs fell in each group: found every time at both ends, never at either, and picked.

**Why the sizes are in the run name.** Step 2 is the same bug, seed and mode with other sizes. `exp.sh` locks the sizes of a `RUN_NAME`, so step 2 must be its own experiment; an `N_LIST` is therefore part of the default name (`...-B26-n1_2_34-s630`, `...-B26-n4_8_16-s630`). The pull requests are the same ones a single six-size experiment would build: the files at each size are the first N of one seeded order, and the review order is seeded from `ORDER_KEY`, the workspace name and the repeat. None of these depends on which sizes are built together. Checked for one bug by building it both ways: same staged files, same order seeds.

**Clean controls.** A clean N=1 pull request is one file, the same for every bug in it and every seed, so step 1 runs it once per distinct bug file: 18 reviews. One review per file gives a count of false positives, not a rate. The clean control at N=34 is arm 2's. ("Clean controls" are pull requests without a bug; "control files" are the unrelated files added in place of a context file. They are different things.)

## File order in the pull request

**Status: Implemented** (`ORDER=shuffle`, the default).

### The problem

Without shuffling, the reviewer's `git diff --cached` lists files **alphabetically**. The `staged` list in the workspace index (bug files first, then distractors) is never what the agent sees. With the default `SEED=630`, the bug files sit here:

| N | Bug file positions in the diff |
|---|---|
| 14 | B13 1st, B28 2nd, B29 3rd, B32 4th … B03 13th, B22 14th (last) |
| 22 | B13 3rd, B28 6th, B29 8th, B32 9th … B03 21st, B22 22nd (last) |
| 34 | B13 4th, B28 10th, B29 14th, B32 15th … B03 33rd, B22 34th (last) |

That causes three confounds:

1. **Position is tied to bug identity.** B15 (`telemetry.py`) is always the last file. "B15 is hard" and "the last file gets missed" can't be told apart.
2. **Position grows with N.** Distractors fall in between alphabetically, so most bug files drift later as N grows. Part of a "detection drops with N" result could just be a position effect, which is the alternative explanation a reviewer of the paper would raise first.
3. **Repeats of a workspace see the same order**, so repeats can't average position out.

**Truncation makes it worse.** OpenCode shows the model the end of what it captured of a long `git diff`. When the whole diff is captured, that's the end of the diff, and with alphabetical order it's always the same files: the visible part of the full N=14 diff holds the headers of B06, B21, B17, B18, B16, B10, B03 and B15, and never B13, B19, B20, B01, B08 or B14. (When OpenCode loses the end of the output, the visible part is a window further up; see [Keep OpenCode's default output cap](#keep-opencodes-default-output-cap).) Which bugs the agent gets "for free" would be decided by file path.

### Why position matters

- **LLMs:** performance is often highest when the relevant information is at the beginning or end of the input, drops when it is in the middle, and drops further as the input gets longer, even for long-context models (Liu et al. 2024).
- **Human reviewers:** in a controlled experiment with 106 developers, a corner-case defect was found much less often when its file came last in the review (64% lower odds) than when it came first. A missing-`break` defect showed no position effect (Fregnan et al. 2022). So position effects can depend on the bug type.
- **Size:** review effectiveness is significantly higher for small code changes (Baum et al. 2019). This is the human counterpart of our main hypothesis.

### What the code does

- **One random order per review.** `run_reviews.py` shuffles the staged files with a seed derived from `(SEED, ORDER_KEY, workspace, repeat)`. Retries and resumed batches get the same order; different repeats get different orders.
- **Paired across models, different across people.** `ORDER_KEY` defaults to `<you>-s<seed>`, without the model. So one person's runs of two models see identical orders, paired just like the workspaces (the seeds are shared across models for the same reason), and position differences can't masquerade as model differences. Teammates running the same design get a different key, so pooling their results adds new orders instead of duplicating them. To pair across people too, set the same `ORDER_KEY`.
- **Applied without touching the workspace.** The order is written to `results/<RUN_NAME>/<workspace>/r<repeat>.order.txt`, outside the workspace, and passed to git as `diff.orderFile` through `GIT_CONFIG_*` environment variables. OpenCode's shell tool passes its process environment on (checked in the 1.19.4 and 1.19.5 binaries), so every `git diff` the agent runs uses the order. The agent can't read the order file, because `external_directory` is denied, and it only lists staged file names anyway. `git status` stays alphabetical, which git does regardless.
- **Verified twice.** Before each review, `run_reviews.py` checks that `git diff --cached --name-only` returns the intended order, and stops if not. After each review, `diff_order_calls` records, for each `git diff` call, the order of the file headers in the agent's own output, and `./exp.sh test` fails if any call doesn't follow the order set. The check is per call: a later per-file diff can show a file that comes earlier in the order. OpenCode's bash tool passing `GIT_CONFIG_*` on was also confirmed directly, by running the tool itself (`opencode debug agent build --tool bash`) in a workspace.
- **Recorded for analysis.** Each result stores `presented_order`, `order_mode` and `order_seed`. `./exp.sh score` writes `bug_scores.csv`, one row per (review, bug): detected, `line_shown`, and the bug file's position in the diff (`presented_pos`, `presented_pos_pct`).
- **No mixing.** `ORDER` and `ORDER_KEY` are part of the results settings, so shuffled and alphabetical reviews never end up in one `RUN_NAME`.

### Order is a randomized variable, not a setting

File order isn't a condition you choose and compare; it's a nuisance variable, randomized per review and recorded so it can be modelled. Don't change `SEED` to get "another order": every review already gets its own. `SEED` stays fixed because it also picks the distractor files, so changing it changes the design.

### How to use it in the analysis

Model detection per (review, bug) with PR size N, `presented_pos`, `line_shown`, the bug's line position within its file (`line_pos_pct`) and the bug as factors. `line_shown` separates "the harness never showed it" from "shown and missed"; `presented_pos` separates position from size.

This is a validity control, not a contribution. It makes the main result defensible, and it allows per-bug and per-bucket comparisons that alphabetical order rules out.

## One pinned OpenCode version (1.19.4)

The reviewer's behaviour depends on the OpenCode release: the tool-output cap, how truncated output is shown and saved, and the permission rules that keep the answer key out of reach. Results from different releases are not comparable, so the study runs on one: **1.19.4** (`OPENCODE_VERSION` in `exp.sh`).

Why 1.19.4: it is the version whose cap (2,000 lines or 51,200 bytes) and saved-output handling were checked against the binary. The isolation tests described in the README were run on 1.19.5 and have not been re-run on 1.19.4.

It is enforced three ways: `./exp.sh check` fails on any other version, `run_reviews.py` stops before the first review, and the version is part of the locked results settings, so one `RUN_NAME` never mixes releases. To change it, edit `OPENCODE_VERSION`, re-run the isolation checks and the truncation measurements, and use a new `RUN_NAME`.

---

# Validity and references

## Threats to validity

- **Two models of one kind.** Qwen3.8 Flash and GLM 5.3 Flash are both low-cost reasoning models, run at their default thinking effort (see [The second model](#the-second-model-glm-53-flash)).

- **Injected, not real bugs.** Mitigated by covering the fault types that mutation operators miss (Just et al. 2014), and possibly by reverting real upstream fixes.
- **LLM-written bugs.** The bugs were written by an LLM (Claude) and are reviewed by an LLM. Disclose it.
- **Self-written repro tests.** Four bugs (B06, B10, B17, B20) are caught only by repro tests written by the same author as the bugs, so their "it's a real bug" check is not independent. Mitigation: each repro test checks a contract stated in the code itself (a docstring, comment or setting name), or for B20 the library's documented contract, which the streaming path in the same codebase follows; each is recorded in the bug's `contract` field, not invented for the test. The other ten are caught by llm-gauze's own tests.
- **Scoring by location.** Tier 1 counts a finding only at the bug's line(s), or within 3 lines of a gap; tier 2 adds the function's signature and docstring. Both still miss a correct finding at another line, and a finding that names the right line for the wrong reason still counts. The manual audit against `root_cause` covers both, at the cost of being one person's judgment. A whole-function lenient score was considered and dropped; it double-counted findings and has no meaning for module-level code (B03).
- **Difficulty labels are judgment.** They follow a stated rubric but are not measured; the empirical check (one model, each bug alone) is still open.
- **Gaps in bug kinds.** No wrong-argument or inverted-condition (boolean logic) bug is in the suite, although the proposal lists both among the categories it covers. Filling them is open.
- **Bug position within files.** No bug sits in the first 42% of its file. Report `line_pos_pct` as a covariate; results may not generalize to bugs near the top of a file.
- **Frequency vs. difficulty.** The bucket mix favours testing difficulty over matching real-world frequencies (see [Bug taxonomy](#bug-taxonomy-4-buckets--2-modes)). Say so explicitly.
- **The evidence base.** The bug-frequency studies count bugs that were found and fixed, not bugs a reviewer missed. Most are on Java and C. Python evidence (Richter & Wehrheim 2022) covers only single-statement bugs.
- **Scope: functional defects only.** Most issues human reviewers raise are about maintainability, not functionality: about 75% in both industrial and student reviews (Mäntylä & Lassenius 2009), with a similar split in open source (Beller et al. 2014). At Microsoft, review turned out to be less about finding defects than developers expected (Bacchelli & Bird 2013). This study tests only functional defects, the minority category that automated reviewers such as Bugbot claim to target.
- **Test awareness.** In the pilot, the reviewer reasoned about "planted" bugs and "the grader" in every review, clean controls included, and dropped candidates it judged to be original code rather than planted. The first prompt said "Only your FINAL message is graded"; it now says only that the final message "must contain nothing except the lines described below". The workspace commit used a placeholder identity (`dev@example.com`); it now uses a real developer identity, with the date of the upstream commit it is built from (llm-gauze f4ec37a) instead of an exact noon timestamp. Other cues stay because they are normal in real pull requests (a single base commit, a trimmed repository). Some awareness will remain, so read it from the sessions and report it (see [analysis.md](analysis.md)).
- **One small repository so far** (see the README caveats).
- **One harness.** The agentic results describe an OpenCode-style agent with default tool limits (see [Keep OpenCode's default output cap](#keep-opencodes-default-output-cap)); the fulldiff results describe a single model call through the same harness (see [Two review modes and three arms](#two-review-modes-and-three-arms-mode)).

---

## References

1. **Bacchelli, A., & Bird, C. (2013).** Expectations, outcomes, and challenges of modern code review. *ICSE 2013*, 712–721. doi:10.1109/ICSE.2013.6606617
2. **Baum, T., Schneider, K., & Bacchelli, A. (2019).** Associating working memory capacity and code change ordering with code review performance. *Empirical Software Engineering*, 24(4), 1762–1798. doi:10.1007/s10664-018-9676-8
3. **Beller, M., Bacchelli, A., Zaidman, A., & Juergens, E. (2014).** Modern code reviews in open-source projects: Which problems do they fix? *MSR 2014*.
4. **Chillarege, R., Bhandari, I. S., Chaar, J. K., Halliday, M. J., Moebus, D. S., Ray, B. K., & Wong, M.-Y. (1992).** Orthogonal defect classification: A concept for in-process measurements. *IEEE Transactions on Software Engineering*, 18(11), 943–956.
5. **Fregnan, E., Braz, L., D'Ambros, M., Çalikli, G., & Bacchelli, A. (2022).** First come first served: The impact of file position on code review. *ESEC/FSE 2022*. arXiv:2208.04259
6. **Glass, R. L. (1981).** Persistent software errors. *IEEE Transactions on Software Engineering*, SE-7(2), 162–168. doi:10.1109/TSE.1981.230831
7. **Just, R., Jalali, D., Inozemtseva, L., Ernst, M. D., Holmes, R., & Fraser, G. (2014).** Are mutants a valid substitute for real faults in software testing? *FSE 2014*, 654–665. ACM SIGSOFT Distinguished Paper Award.
8. **Karampatsis, R.-M., & Sutton, C. (2020).** How often do single-statement bugs occur? The ManySStuBs4J dataset. *MSR 2020*. doi:10.1145/3379597.3387491
9. **Lee, H., Sharma, S., & Hu, B. (2024).** Bug in the code stack: Can LLMs find bugs in large Python code stacks? arXiv:2406.15325
10. **Liu, N. F., Lin, K., Hewitt, J., Paranjape, A., Bevilacqua, M., Petroni, F., & Liang, P. (2024).** Lost in the middle: How language models use long contexts. *Transactions of the ACL*, 12, 157–173. doi:10.1162/tacl_a_00638
11. **Lu, S., Park, S., Seo, E., & Zhou, Y. (2008).** Learning from mistakes: A comprehensive study on real world concurrency bug characteristics. *ASPLOS 2008*, 329–339. ASPLOS Influential Paper Award.
12. **Mäntylä, M. V., & Lassenius, C. (2009).** What types of defects are really discovered in code reviews? *IEEE Transactions on Software Engineering*, 35(3), 430–448. doi:10.1109/TSE.2008.71
13. **Pan, K., Kim, S., & Whitehead, E. J. (2009).** Toward an understanding of bug fix patterns. *Empirical Software Engineering*, 14(3), 286–315. doi:10.1007/s10664-008-9077-5
14. **Richter, C., & Wehrheim, H. (2022).** TSSB-3M: Mining single statement bugs at massive scale. *MSR 2022*. arXiv:2201.12046
15. **Sobreira, V., Durieux, T., Madeiral, F., Monperrus, M., & Maia, M. A. (2018).** Dissection of a bug dataset: Anatomy of 395 patches from Defects4J. *SANER 2018*, 130–140. doi:10.1109/SANER.2018.8330203
16. **Tan, L., Liu, C., Li, Z., Wang, X., Zhou, Y., & Zhai, C. (2014).** Bug characteristics in open source software. *Empirical Software Engineering*, 19(6), 1665–1705. doi:10.1007/s10664-013-9258-8
