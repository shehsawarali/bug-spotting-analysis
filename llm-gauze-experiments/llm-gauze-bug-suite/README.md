# llm-gauze bug suite

Target: `ggeorgovassilis/llm-gauze` at commit `f4ec37a1c2bb164c4d2eb8bdd4d3b26b628f5fdb`.

14 validated bugs, one per file, in the same 14 files as the first version of the suite. **The study injects all 14** (`--set all`). The `set` field in `bug_suite.json` records how the first version was grouped; it no longer affects the experiment.

**This folder is the answer key.** The reviewer must never be able to read it. `exp.sh` and the OpenCode config keep it out of reach; see the main README.

## Bugs

Every bug has a **bucket** (what kind of thing is wrong) and a **mode** (`incorrect`: the code is there but wrong; `missing`: code that should be there is absent). Why these buckets, and the papers behind them: [`../rationale.md`](../rationale.md#bug-suite).

| ID | File:line | Bucket | Mode | Difficulty | What's wrong | What breaks |
|---|---|---|---|---|---|---|
| B01 | `remediation/base.py:95` | Logic & control flow | incorrect | hard | off-by-one (`<` → `<=`), cross-file | `should_retry` is True on the last attempt; an exhausted retry crashes instead of returning 502 |
| B02 | `proxy.py:590` | Data & values | incorrect | hard | wrong argument (`delay(attempt - 1)`), cross-file | Backoff schedule shifted down one step; first retry waits initial/base |
| B03 | `remediation/verdicts.py:57` | Data & values | incorrect | hard | wrong constant (`"stalled"` → `"stall_aborted"`), cross-file | Stall aborts recorded/counted under a label consumers don't know |
| B06 | `remediation/loop.py:90` | Logic & control flow | incorrect | easy | boundary/slice (`[-w:]` → `[:w]`) | Loop detector measures the oldest window, so late loops are missed |
| B08 | `remediation/context.py:64` | Data & values | missing | easy | dropped `.lower()` | Context-overflow markers matched case-sensitively, so overflows are retried |
| B09 | `remediation/overflow.py:74` | Data & values | missing | medium | dropped `list()` (aliasing) | Guard mutates the caller's request body |
| B10 | `remediation/tool_call.py:97` | State & ordering | missing | medium | dropped `reversed` | Nested truncated tool-call JSON flagged instead of repaired |
| B13 | `analysis/classify.py:153` | Logic & control flow | incorrect | medium | misplaced `return` (in `except`) | Raw-SSE bodies yield nothing; streamed records drop out of analysis |
| B14 | `remediation/deadlines.py:62` | Error handling & cleanup | incorrect | medium | wrong exception class raised (sibling class) | Total-deadline expiry mislabelled `header_timeout` |
| B15 | `telemetry.py:113` | State & ordering | missing | medium | dropped `elif not down:` reset (2 lines) | `/metrics` reports a stale "upstream down since" time after the upstream recovers |
| B16 | `remediation/think.py:78-79` | State & ordering | incorrect | hard | two statements swapped (`guard_empty` before `relocate`) | A reply that is only a leaked `<think>` block reaches the client empty, without the placeholder |
| B17 | `remediation/runaway.py:73` | Data & values | missing | medium | dropped `* CHARS_PER_TOKEN` (unit conversion) | Runaway detector trips at a quarter of its token budget |
| B18 | `remediation/stall.py:167` | Logic & control flow | missing | medium | dropped "speed floor disabled" guard (2 lines) | The speed floor is enforced even when disabled in config |
| B19 | `analysis/reader.py:106` | Error handling & cleanup | missing | medium | dropped `try`/`except OSError` around a block | A record file that vanishes mid-read aborts the whole analysis read |

Paths are relative to `source/app/`. Mix: 4 Logic, 5 Data, 3 State, 2 Error handling; 7 incorrect, 7 missing; 2 easy, 8 medium, 4 hard. Difficulty follows the rubric in the rationale and is a label, not a measurement; a solo run per bug can check it.

`bug_suite.json` has the full ground truth for each bug: the original and buggy code, the exact edit, a root-cause write-up for root-cause scoring, the context files, the failing tests, the taxonomy fields (`bucket`, `subtype`, `mode`, `difficulty`), and the line fields described under [Scoring](#scoring).

### Changes from the first version

The first version had 14 single-token mutations, 6 of them easy and none in the State & ordering (incorrect) or Error handling cells. Five were replaced, each by a new bug in the same file, so the PR sizes, distractor pool and pre-registered seeds stay valid:

| Removed | Replaced by | Why |
|---|---|---|
| B04 `stall.py`, dropped `or tool_calls` | B18 | Duplicated B11's "dropped clause in a tool-call condition"; B18 is a statement-level omission |
| B05 `runaway.py`, `or` → `and` | B17 | Easy single-operator swap |
| B07 `telemetry.py`, `<=` → `>=` | B15 | Easy single-operator swap |
| B11 `think.py`, dropped `and not tool_calls` | B16 | Easy; B16 is the suite's statement-order bug |
| B12 `reader.py`, `path.stem` → `path.name` | B19 | Easy; B19 fills the empty Error handling (missing) cell |

**No concurrency bug.** Everything in llm-gauze that touches shared state (`Telemetry`, the `/metrics` endpoint, the proxy) runs on the single asyncio event-loop thread. The only worker thread is the recorder's file write, in `recorder.py`, which is not one of the 14 files. A lock removed from `Telemetry` would never be contended, so it would not be a real bug.

**No dead code.** Candidate bugs in code the app never runs were rejected, e.g. the watchdogs' `reset()` methods (only a test calls them) and the guard at the top of `StallDetector.note()` (`pipeline.py` already filters empty events before calling it).

## Scoring

- **`line_range`** is where a finding counts as a hit: the exact line for single-line and token-level bugs, any changed line for multi-line edits (B16: 78–79), and within 3 lines of the gap for statement-level omissions (B15: 110–116, B18: 164–170, B19: 103–113). `line` is the anchor line inside that range.
- **`shown_lines`** are the lines the reviewer must have been shown for `bug_lines_shown` to be true: the buggy line(s), or for a statement-level omission the lines either side of the gap. Each comes with its text, which `run_reviews.py` checks against the workspace (`bug_line_mismatch`).

## Validation

Each bug was applied alone to a clean copy and had to pass all of these checks:

- `ruff check` and `ruff format --check` stay clean.
- The `mypy` error count is unchanged.
- At least one test fails.
- No leftover tells: no unused names or orphaned comments from the edit (checked by hand).

The clean repo passes all 562 tests (557 upstream plus 5 repro tests).

- **Caught by the upstream suite:** B01, B03, B08, B13, B14, B15, B16, B18, B19.
- **Caught only by the repro tests** in `test_zz_repro.py`: B02, B06, B09, B10, B17. The upstream suite misses these, but each is a real behaviour change, and its repro test passes on clean code and fails with the bug.
- **All 14 bugs applied together** fail exactly the union of their individual failing tests (24), and no test is failed by more than one bug, so no bug masks or interacts with another.

## Usage

You don't need this for the experiment: `./exp.sh build` injects the bugs into each workspace. To inspect the buggy code yourself, use a throwaway copy, never `llm-gauze-clean/`:

```bash
# from llm-gauze-experiments/
git clone llm-gauze-clean /tmp/gauze-buggy
python3 llm-gauze-bug-suite/apply_bugs.py /tmp/gauze-buggy --set all     # or: --ids B01 B03 ...
```

`apply_bugs.py` refuses to run on the wrong commit or a modified tree. Every edit must match exactly once, and no edits are written unless all of them check out. `patches/*.diff` holds the same edits as unified diffs.

To confirm the injections, copy `test_zz_repro.py` into that copy's `tests/` and run `pytest`. Never put it in a review workspace.

## Notes for the study

- **Cross-file bugs:** B01, B02 and B03. Each is wrong only given a contract stated in another file (listed in `context_files`).
- **Position in file:** the bugs span 38% to 100% of their files, none in the first third. If position effects matter to your analysis, use `line_pos_pct` (from `position_pct`) as a covariate.
- **Possible tell in B13:** the `if decoded is not None:` that follows the new `return` becomes partly redundant.
- **Provenance:** these bugs were written by an LLM (Claude), and the reviewer is an LLM. Disclose it in your threats to validity.
