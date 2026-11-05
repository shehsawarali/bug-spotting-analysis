# llm-gauze bug suite

Target: `ggeorgovassilis/llm-gauze` at commit `f4ec37a1c2bb164c4d2eb8bdd4d3b26b628f5fdb`.

14 validated bugs, each a single-line edit in its own file. **The study injects all 14** (`--set all`). The `Set` column below records how they were first grouped (11 pilot bugs plus 3 spares); it no longer affects the experiment.

**This folder is the answer key.** The reviewer must never be able to read it. `exp.sh` and the OpenCode config keep it out of reach; see the main README.

## Bugs

| ID | Set | File:line | Category | Scope | What breaks |
|---|---|---|---|---|---|
| B01 | pilot | `remediation/base.py:95` | off-by-one (`<` → `<=`) | cross-file (`proxy.py` retry loop) | `should_retry` is True on the last attempt; an exhausted retry crashes instead of returning 502 |
| B02 | pilot | `proxy.py:590` | wrong argument (`delay(attempt - 1)`) | cross-file (`base.Backoff`, `retry.py`) | Backoff schedule shifted down one step; first retry waits initial/base |
| B03 | pilot | `remediation/verdicts.py:57` | wrong constant (`"stalled"` → `"stall_aborted"`) | cross-file (`analysis/classify.py`, recorder schema) | Stall aborts recorded/counted under a label consumers don't know |
| B05 | pilot | `remediation/runaway.py:66` | boolean logic (`or` → `and`) | local | Ordinary content no longer disarms the runaway detector |
| B06 | pilot | `remediation/loop.py:90` | boundary/slice (`[-w:]` → `[:w]`) | local | Loop detector measures the oldest window, so late loops are missed |
| B07 | pilot | `telemetry.py:105` | operator swap (`<=` → `>=`) | local | Latency histogram buckets inverted |
| B08 | pilot | `remediation/context.py:64` | API use (dropped `.lower()`) | local | Context-overflow markers matched case-sensitively, so overflows are retried |
| B09 | pilot | `remediation/overflow.py:74` | API use / aliasing (dropped `list()`) | local | Guard mutates the caller's request body |
| B11 | pilot | `remediation/think.py:164` | missing check (dropped `and not tool_calls`) | local | Placeholder injected into tool-call turns |
| B12 | pilot | `analysis/reader.py:41` | wrong variable (`path.stem` → `path.name`) | local | Rotated record files sorted by name, not timestamp |
| B13 | pilot | `analysis/classify.py:153` | misplaced return (in `except`) | local | Raw-SSE bodies yield nothing; streamed records drop out of analysis |
| B04 | spare | `remediation/stall.py:108` | boolean logic (dropped `or tool_calls`) | local | Tool-call-only streams falsely aborted as stalled |
| B10 | spare | `remediation/tool_call.py:97` | wrong order (dropped `reversed`) | local | Nested truncated tool-call JSON flagged instead of repaired |
| B14 | spare | `remediation/deadlines.py:62` | wrong variable (sibling class) | local | Total-deadline expiry mislabelled `header_timeout` |

Paths are relative to `source/app/`. `bug_suite.json` has the full ground truth for each bug: the original and buggy line, a root-cause write-up for root-cause scoring, the context files, the failing tests, and the line's position in the file.

## Validation

Each bug was applied alone to a clean copy and had to pass all of these checks:

- `ruff check` and `ruff format --check` stay clean.
- The `mypy` error count is unchanged (10 pre-existing missing-stub errors at baseline).
- At least one test fails.

The clean repo passes all 562 tests (557 upstream plus 5 repro tests).

- **Caught by the upstream suite:** B01, B03, B05, B07, B08, B11, B12, B13, B14.
- **Caught only by the repro tests** in `test_zz_repro.py`: B02, B04, B06, B09, B10. The upstream suite misses these, but each is a real behaviour change, and its repro test passes on clean code and fails with the bug.
- **All 14 bugs applied together** fail exactly the union of their individual failing tests (22), so no bug masks or interacts with another.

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

- **Scoring line:** every bug is a single line, so `line` in the manifest is the exact line to score against.
- **Cross-file bugs:** B01, B02 and B03. Each is wrong only given a contract stated in another file (listed in `context_files`).
- **Position in file:** the bugs span 31% to 100% of their files, but none sits in the first 30%. If position effects matter to your analysis, record `position_pct` as a covariate.
- **Possible tell in B13:** the `if decoded is not None:` that follows the new `return` becomes partly redundant.
- **Provenance:** these bugs were written by an LLM (Claude). The edits are minimal, mutation-style single-line changes, which limits stylistic tells, but disclose it in your threats to validity.
