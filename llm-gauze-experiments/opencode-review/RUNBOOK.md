# Runbook: running the study with a Claude Code agent

Instructions for a Claude Code agent driving the experiment. Run every command from the `llm-gauze-experiments/` folder. Everything goes through `./exp.sh`; don't call the Python scripts directly unless asked. The one exception is `single_bug_plan.py`, which only prints commands.

The control variables are in `experiment.conf`, and the human supervisor sets them. Start by running `./exp.sh settings` and showing the output to the user. Don't edit `experiment.conf` unless the user asks.

The study has three arms (README, "The three arms"), chosen with `MODE`, `BUG_SET` and `N_LIST`. Each arm, seed and bug is its own experiment with its own `RUN_NAME`, built from those settings. When the user gives settings on the command line (`MODE=fulldiff SEED=632 ./exp.sh run`), pass exactly the same ones to every later command for that experiment (`status`, `stop`, `where`, `score`), or the command looks at a different experiment. Several experiments can run at once from this one clone; never make a second clone to run in parallel.

The single-bug arm (arm 1) is run in two steps from a printed plan: `python3 opencode-review/single_bug_plan.py step1` and, once step 1 has finished, `... step2 results/*`. Each printed line is one experiment. Show the plan to the user before running it, run only its lines, and never choose the step-2 bugs yourself: the script applies a rule fixed in advance (README, "Arm 1 in two steps"). If `step2` marks a bug `check`, show the user the review file and the finding's explanation and let them rule on it; don't pass `--credit` or `--miss` on your own judgement.

## Rules

- Never read, print, copy or summarize `llm-gauze-bug-suite/` into a workspace, and never put any file from this repository inside a workspace.
- Never edit `env-setup/opencode.json`, `env-setup/opencode.fulldiff.json`, the two prompts in `opencode-review/` or anything in a workspace during the study.
- Never set `WORKSPACES_ROOT` to a folder inside a git repository.
- If `exp.sh` refuses because settings changed, don't work around it (no `--force`, no deleting `state/` or `results/`). Report it and let the user choose a new `RUN_NAME`.
- Never log in to OpenCode or handle API keys yourself. If credentials are missing, stop and ask the user to run `./exp.sh setup`.
- One model and one OpenCode version for the whole batch. Each result file records both.

## 1. Preflight

```bash
./exp.sh check
```

Every line must say `ok`. If any says `FAIL`, stop and report it. Don't try to fix login problems yourself.

## 2. Build the workspaces

```bash
./exp.sh build
```

This takes a few seconds. With the default settings it creates 6 workspaces (N = 14, 18, 22, 26, 30, 34 files in the pull request) plus 2 clean controls (N = 14 and 34), in `llm-gauze-workspaces/` next to the repository, under neutral folder names (`./exp.sh where` lists them). Existing workspaces are skipped.

## 3. Test run

```bash
./exp.sh test
```

This reviews the smallest and largest workspace once each. Both lines must say `ok`: status `ok`, at least one finding (not required when the pull request has a single bug), at least one file read or bug line shown, `leaks=0`, and `order=ok` (or `order=not checked` if no `git diff` output showed two or more files). With `MODE=fulldiff` the line says `order=in the prompt`, every bug line must be shown, and the reviewer must have made no tool call. `order=MISMATCH` means the shuffled file order did not reach the agent; stop and report it. `blocked=N` is fine; it means OpenCode stopped the agent from reaching outside its workspace. If either line says `FAIL`, stop and report the two `r1.json` result files under `results/<RUN_NAME>/`.

Note how long the 34-file review took. If it is over about an hour, tell the user that `TIMEOUT` (default 3600 s) may need raising.

## 4. Full batch

```bash
./exp.sh run
```

This starts in the background and takes hours (with the defaults: 8 workspaces × 1 review). `./exp.sh run --wait` stays in the foreground until the batch ends, for running experiments one after another. The test reviews count as repeat 1 and aren't redone. Check on it with:

```bash
./exp.sh status
```

- The batch can be resumed. If it stops, `./exp.sh run` continues where it left off.
- `STOP: agent reached outside ...` means a run read something outside its workspace. That run is marked `leaked` and never scored. Report it with the `leak_evidence` from its result file, and don't resume until the user says so.
- `STOP: the reviewer was not running inside ...` means OpenCode worked in the wrong folder. Report it; don't resume.
- `STOP: agent modified ...` means a workspace changed. Report it; don't rebuild without the user.
- `STOP: ... belongs to RUN_NAME ... of the clone at ...` means another clone built that workspaces folder. Report it; don't delete the owner record or the folder yourself.
- Several `api_error` or `timeout` runs in a row usually mean the model is rate-limited or unavailable, or the user's Zen balance has run out. Run `./exp.sh stop`, report it, and wait. Never switch models.

## 5. Score

Only after `./exp.sh status` says no batch is running:

```bash
./exp.sh score
```

This prints a table per review, mean recall by N (tier 1 and tier 2) and a per-bug detection grid, and writes `scores.csv`, `bug_scores.csv` and `findings.csv` (every finding, for manual scoring) to `results/<RUN_NAME>/`. Each missed bug is labelled **never shown** (its line was not in anything the agent was shown) or **shown** (it had the line and still missed the bug). To combine experiments, pass their folders, for example `./exp.sh score results/alice-qwen3.8-flash-s630 results/bob-qwen3.8-flash-s630`. Only combine folders whose `settings.txt` files match.

Findings that aren't injected bugs count as false positives unless they're listed in `opencode-review/known_issues.json`. Report new candidates to the user instead of adding them yourself; each one has to be checked against the clean code first.
