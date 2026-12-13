# Analysing review behaviour

Recall counts only what the reviewer reported (README, [Results and scoring](README.md#results-and-scoring)). How it got there is analysed afterwards from the raw results, by hand or by a review agent, not by `score.py`. This guide lists what is recorded and what to look for.

## Raw files

Everything is kept in `results/<RUN_NAME>/<workspace>/`:

| File | What it holds |
|---|---|
| `r<N>.json` | The scored result of the last attempt: findings, status, coverage, tokens, cost |
| `r<N>.a<k>.events.jsonl` | Every attempt's event log: tool calls with their inputs and outputs, steps, token use |
| `session.r<N>.a<k>.json` | Every attempt's full OpenCode session, including the model's reasoning |
| `tool-output.r<N>.a<k>/` | Full outputs OpenCode saved when it cut a tool output short |
| `r<N>.order.txt` | The file order of the diff the reviewer was given |
| `r<N>.a<k>.events.stderr.log`, `../batch.log` | OpenCode's stderr and the batch progress log |

`r<N>.json` holds only the last attempt; earlier attempts are in their events and session files.

## Metrics already recorded

Per review, in `r<N>.json` and `scores.csv`:

- **Outcome:** findings, recall (tier 1 and 2), false positives, known issues hit, `symptom_hits`.
- **Coverage:** `bug_lines_shown`, `diff_output_truncated`, `files_read`, `bug_files_read`, `staged_files_read`, `presented_order`.
- **Effort and cost:** `duration_s`, `tool_calls`, `denied_tool_calls`, `tokens` (input, output, reasoning, cache reads and writes, `peak_context`), `cost_usd`.
- **Run health:** `status`, attempts (one events file each), `finish_reason`, `nonconforming_lines`, `malformed_findings`, `blocked_outside_attempts`.

## Behaviour to read from the sessions

- **Noticed but not reported:** for each missed bug, whether the reasoning found it, and why it was dropped (out of the prompt's scope, too uncertain, judged to be original code, judged correct).
- **Where it reports:** whether it reports the root cause or a symptom, when it weighed both.
- **Test awareness:** talk of planted bugs, graders or benchmarks, and whether it changes what gets reported (see rationale.md, "Threats to validity").
- **Reading strategy:** whether it works from the diff or opens files, in what order, what it re-reads, and how much reasoning each file gets.
- **Second thoughts:** findings it drafted and then dropped or moved.
- **False positives:** real bugs already in llm-gauze (candidates for `known_issues.json`) versus mistakes.
- **Format:** reasoning leaking into the final message, and findings not written as JSON.

Compare each across N, and between buggy workspaces and clean controls.
