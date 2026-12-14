# Runbook: running the study with a Claude Code agent

Instructions for a Claude Code agent driving the experiment. Run every command from the `llm-gauze-experiments/` folder. Everything goes through `./exp.sh`; don't call the Python scripts directly unless asked. The one exception is `single_bug_plan.py`, which only prints commands.

The control variables are in `experiment.conf`, and the human supervisor sets them. Start by running `./exp.sh settings` and showing the output to the user. Don't edit `experiment.conf` unless the user asks.

The study has three arms (README, "The three arms"), chosen with `MODE`, `BUG_SET` and `N_LIST`:

| Arm | Bugs per pull request | Settings | Experiments |
|---|---|---|---|
| 1 | 1 (each of the 25 bugs) | `MODE=fulldiff BUG_SET=<one ID> N_LIST=...`, from the printed plan | 111 in step 1: one per bug and seed, and one control-file run per seed for the 12 bugs with context files |
| 2 | 14 | `MODE=fulldiff` | one per seed: 3 |
| 3 | 14 | the defaults (agentic) | one per seed: 3 |

Each arm, seed and bug is its own experiment with its own `RUN_NAME`, built from those settings (an `N_LIST` is part of the name). When settings are given on the command line (`MODE=fulldiff SEED=632 ./exp.sh run`), pass exactly the same ones to every later command for that experiment (`status`, `stop`, `where`, `score`), or the command looks at a different experiment.

Sections 1 to 5 are the steps for one experiment. Section 6 is how to run all three arms at once, and section 7 is the second step of arm 1.

## Rules

- Never read, print, copy or summarize `llm-gauze-bug-suite/` into a workspace, and never put any file from this repository inside a workspace.
- Never edit `env-setup/opencode.json`, `env-setup/opencode.fulldiff.json`, the two prompts in `opencode-review/` or anything in a workspace during the study.
- Never set `WORKSPACES_ROOT` to a folder inside a git repository.
- **One clone.** Several experiments can run at once from this clone. Never make a second clone or a git worktree to run in parallel: `state/`, `results/`, the llm-gauze clone and the OpenCode login live in this folder and are not in git, and workspaces are tied to the clone that built them.
- If `exp.sh` refuses, don't work around it (no `--force`, no deleting `state/` or `results/`). Report it and let the user decide. It refuses when the settings differ from the ones an experiment was built or run with, and when an experiment's index holds workspaces the settings don't build.
- Any line starting with `STOP:` ends the batch for a reason a person has to look at. Report it; don't resume, rebuild or delete anything until the user says so.
- Never log in to OpenCode or handle API keys yourself. If credentials are missing, stop and ask the user to run `./exp.sh setup`.
- One model and one OpenCode version for the whole study. Each result file records both. Never switch models.
- Don't commit or push unless the user asks.

## 1. Preflight

```bash
./exp.sh check
```

Every line must say `ok`. If any says `FAIL`, stop and report it. Don't try to fix login problems yourself.

You can't see the user's OpenCode balance. Before a full run, ask them to confirm that it is enough, and whether auto-recharge is on or a monthly budget is set: with auto-recharge on and no budget, a run that goes wrong keeps buying credits.

## 2. Build the workspaces

```bash
./exp.sh build
```

This takes a few seconds. With the default settings it creates 6 workspaces (N = 14, 18, 22, 26, 30, 34 files in the pull request) plus 2 clean controls (N = 14 and 34), in `llm-gauze-workspaces/` next to the repository, under neutral folder names (`./exp.sh where` lists them). Existing workspaces are skipped, so `build` can be repeated.

## 3. Test run

```bash
./exp.sh test
```

This reviews the smallest and largest workspace once each. Both lines must start with `ok`, and the last line must be `Looks good. Next: ./exp.sh run`. What a line shows:

- **Agentic (the default):** `status=ok`, at least one finding, at least one file read or bug line shown, `leaks=0`, and `order=ok` (or `order=not checked` if no `git diff` output showed two or more files).
- **`MODE=fulldiff`:** `order=in the prompt`, every bug line shown (`bug_lines_shown=14/14`, or `1/1` for a single bug), and no tool call. A single-bug pull request may honestly have no findings.
- **`order=MISMATCH`** means the shuffled file order did not reach the agent; stop and report it.
- **`blocked=N`** is fine; it means OpenCode stopped the agent from reaching outside its workspace.

If either line says `FAIL`, stop and report the two `r1.json` result files under `results/<RUN_NAME>/`. `test` refuses while a batch for the same experiment is running.

Note how long the 34-file review took. If it is over about an hour, tell the user that `TIMEOUT` (default 3600 s) may need raising.

## 4. Full batch

```bash
./exp.sh run
```

This detaches and returns at once; the batch keeps running if your session ends. With the defaults it is 8 workspaces × 1 review. `./exp.sh run --wait` stays in the foreground until the batch ends, for running experiments one after another. The test reviews count as repeat 1 and aren't redone. Check on it with:

```bash
./exp.sh status
```

- The batch can be resumed. If it stops, `./exp.sh run` continues where it left off. A failed review is retried twice (`RETRIES`) before the batch moves on.
- A result's `status` is `ok`, or one of `timeout`, `api_error`, `no_done` (the reviewer never printed `DONE`), `used_tools` (a fulldiff reviewer made a tool call), `leaked`, `wrong_workspace`, `workspace_modified`. Only `ok` reviews are scored.
- Several `api_error` or `timeout` results in a row usually mean the model is rate-limited or unavailable, or the user's balance has run out. Run `./exp.sh stop`, report it, and wait.
- `STOP: agent reached outside ...` means a run read something outside its workspace. That run is marked `leaked` and never scored. Report it with the `leak_evidence` from its result file.
- `STOP: the reviewer was not running inside ...` means OpenCode worked in the wrong folder.
- `STOP: agent modified ...` means a workspace changed.
- `STOP: ... belongs to RUN_NAME ... of the clone at ...` means another clone or experiment built that workspaces folder. Don't delete the owner record or the folder yourself.
- `STOP: opencode is ..., but this experiment is pinned to ...` means the installed OpenCode is not the pinned version.
- `STOP: git did not apply the file order ...`, `STOP: the reviewer could read outside its workspace` and `STOP: --mode fulldiff needs a reviewer without tools` are setup problems found before any review. Report the full message.

## 5. Score

Only after `./exp.sh status` says no batch is running:

```bash
./exp.sh score
```

This prints a table per review, mean recall by N (tier 1 and tier 2) and a per-bug detection grid, and writes `scores.csv`, `bug_scores.csv` and `findings.csv` (every finding, for manual scoring) to `results/<RUN_NAME>/`. Each missed bug is labelled **never shown** (its line was not in anything the agent was shown) or **shown** (it had the line and still missed the bug).

To score several experiments together, pass their folders. One model at a time (`score` refuses reviews by two models), so name the model in the glob:

```bash
./exp.sh score results/*-glm-5.3-flash-*
```

- The tables then go to `scores/`, not into any experiment's folder. `scores/` is scratch: git-ignored, and overwritten by every such call. If the user wants a set of tables kept, score with `--out <folder>` (before or after the folders) and tell them where it is.
- The printed summary keeps the arms apart, and gives low-severity bugs and control-file runs (arm 1, an unrelated file at N=2) their own headings.
- Only reviews directly inside a folder you pass are read (`<folder>/<workspace>/r1.json`). The old results under `results/qwen3.8-flash/` lie three folders deeper, so `results/*` does not reach them and nothing is printed about them. They were made with the first bug suite; if their folders are passed directly, each review of a bug the current suite does not have is skipped with a message.
- In the single-bug arm the mean recall by N is not a curve once step 2 has run, because the middle sizes hold only some bugs. The summary says so; use the per-bug grid.

Three things in the output are for the user to judge, not for you:

- **Findings near a missed bug** (`unmatched findings within 10 lines of a missed bug`) may describe the bug at a neighbouring line. They are listed for a check by hand and are not credited. Show them to the user.
- **Symptom findings of missed bugs** sit on a line where a bug's effect shows. The same applies.
- **Rulings on either list go in `hand_rulings.json`** (README, "Hand rulings"), and `./exp.sh score` applies them: a `credit` counts the bug as found and a `miss` as missed, whatever the script matched. Add an entry only for a ruling the user has made, with their name in `by`. Never add one on your own judgement.
- **Other false positives.** Findings that aren't injected bugs count as false positives unless they're listed in `opencode-review/known_issues.json`. Report new candidates to the user instead of adding them yourself; each one has to be checked against the clean code first.

## 6. Running the three arms at once

The experiments are independent, so the arms can run side by side from one session. Two things to get right:

- **Start long jobs detached.** A shell command you run in the foreground is cut off or moved to the background after a few minutes. `./exp.sh run` detaches itself; the arm 1 plan does not, so start it with `nohup` as below.
- **Don't start too many at once.** Arms 2 and 3 are six batches, each reviewing one pull request at a time. Start arm 1 with two experiments at a time (`-P 2`) and raise it only if no `api_error` results appear.

**Which model.** `MODEL` in `experiment.conf` is the model `./exp.sh` runs: `opencode/glm-5.3-flash`, the study's second model. `results/` also holds the finished runs of the first one, so every command below that counts reviews, scores, or plans step 2 names this model's folders, and the plan and log files carry its name. The name is written out in each command: every command stands alone, because nothing set in one shell command (a variable, say) is there in the next. For another model, put its name in place of `glm-5.3-flash` throughout.

```bash
./exp.sh settings | head -1        # the experiment name must contain glm-5.3-flash
```

If it does not, stop and tell the user. Never edit `experiment.conf` or the reviewer configs to change the model or its sampling.

**a. Check and test, one experiment per arm.** Stop if any result line is not `ok`, and show the lines to the user.

```bash
./exp.sh check
./exp.sh build && ./exp.sh test                                    # arm 3
MODE=fulldiff ./exp.sh build && MODE=fulldiff ./exp.sh test        # arm 2
python3 opencode-review/single_bug_plan.py step1 > step1-glm-5.3-flash.sh        # arm 1: prints commands, runs nothing
```

For arm 1, take the first command line of `step1-glm-5.3-flash.sh` and run it with `./exp.sh run --wait` replaced by `./exp.sh test`. Use the line as printed, settings included: an experiment built with other settings is refused later.

**b. Wait for the user's go-ahead.** Show them `./exp.sh settings` for each arm and the first lines of `step1-glm-5.3-flash.sh`.

**c. Start everything.**

```bash
# Arm 3 and arm 2: one background batch per seed.
for s in 630 632 637; do SEED=$s ./exp.sh build && SEED=$s ./exp.sh run; done
for s in 630 632 637; do MODE=fulldiff SEED=$s ./exp.sh build && MODE=fulldiff SEED=$s ./exp.sh run; done

# Arm 1, step 1: 111 experiments, 240 reviews, two experiments at a time, detached.
# With the six batches above that is eight reviews on the model at once.
nohup sh -c "tr '\n' '\0' < step1-glm-5.3-flash.sh | xargs -0 -n 1 -P 2 sh -c" > step1-glm-5.3-flash.log 2>&1 &
```

**d. Watch it.** Report every 15 minutes or so, and at once if something stops.

```bash
SEED=630 ./exp.sh status                 # arm 3; repeat for 632 and 637
MODE=fulldiff SEED=630 ./exp.sh status   # arm 2; repeat for 632 and 637

# Arm 1
grep -c '^results in' step1-glm-5.3-flash.log                                          # experiments finished, of 111
grep -l '"status": "ok"' results/*-glm-5.3-flash-fulldiff-*-n*/*/r1.json | wc -l    # reviews finished, of 240
grep -L '"status": "ok"' results/*-glm-5.3-flash-fulldiff-*-n*/*/r1.json            # reviews that did not end ok
grep -n 'STOP\|error:' step1-glm-5.3-flash.log                                       # anything that stopped
```

- An experiment that failed can be run again by repeating its line from `step1-glm-5.3-flash.sh`. The whole file can be run again too: workspaces that exist and reviews that finished are skipped.
- To stop arm 1, end the `xargs` process, then `./exp.sh stop` with the settings of each experiment still running.
- The user must keep the computer awake and online for as long as the batches run.

The arm 1 folders are the ones with `-n<sizes>` in their name; the 36 control-file runs have `-control-` as well (`...-fulldiff-control-B26-n2-s630`).

**e. When all of it has finished,** score this model's experiments (`./exp.sh score results/*-glm-5.3-flash-*`), show the user the summary and the two hand-check lists, and go on to section 7. `score` takes one model at a time and refuses a mix.

## 7. Arm 1, step 2

Step 2 adds the sizes in between (4, 8, 16) for the bugs that a rule picks from the step-1 results. The rule is fixed in advance (README, "Arm 1 in two steps"). Never choose the bugs yourself and never change the rule.

```bash
python3 opencode-review/single_bug_plan.py step2 results/*-glm-5.3-flash-* > step2-glm-5.3-flash.sh
```

The plan is one model's: it is made from that model's step 1 and kept under its name. `step1.sh` and `step2.sh`, without a model in their names, are the first model's (Qwen3.8 Flash) plans, and `step1.log` and `step2.log` its logs. Leave all four as they are. Every line of a plan names its `MODEL`, so a plan runs the model it was made for whatever `experiment.conf` says by then.

Show the user every line of `step2-glm-5.3-flash.sh` that starts with `#`. Each bug has a decision:

- **`yes` / `no`**: decided by the rule.
- **`undecided`**: the bug does not have exactly three step-1 reviews at each end. With fewer, finish step 1 (rerun `step1-glm-5.3-flash.sh`) and print the plan again. With more, something else is being counted; report it.
- **`check`**: a review missed the bug's lines but has a finding close by, and the decision depends on whether that finding describes the bug. Show the user the review file named on the line and the finding's explanation in it. They rule on it; you then print the plan again with `--credit <that r1.json>` or `--miss <that r1.json>`. Never pass either on your own judgement.
- **`not counted`** lines name results folders left out: for their seed, suite version or model, or because they are not an experiment's folder. The last is expected for the old results under `results/qwen3.8-flash/`. Control-file runs are not part of the rule and are passed over without a line. If `step2` stops because the folders hold more than one reviewer setup, ask the user which model to count and pass `--model`.

Run `step2-glm-5.3-flash.sh` only when no bug is `undecided` or `check` and the user has said to go ahead. Start it detached, as in section 6:

```bash
nohup sh -c "tr '\n' '\0' < step2-glm-5.3-flash.sh | xargs -0 -n 1 -P 2 sh -c" > step2-glm-5.3-flash.log 2>&1 &
```

Keep `step2-glm-5.3-flash.sh`: its `#` lines are the record of which bugs were picked and why, and the user commits it with the results.
