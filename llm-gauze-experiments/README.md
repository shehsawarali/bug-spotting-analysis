# llm-gauze experiments

These experiments test whether an LLM code reviewer misses more bugs as the pull request it reviews gets bigger.

We inject 14 known bugs into a real Python project, [llm-gauze](https://github.com/ggeorgovassilis/llm-gauze), and stage them as a pull request. An AI agent then reviews that pull request. We repeat this while adding more unchanged files to the pull request, and measure how many of the injected bugs the agent still finds.

This is part of the project *LLM Bug Detection in a Growing Review Diff*. Why the experiment is designed this way, and the papers behind it, is in [`rationale.md`](rationale.md).

**Contents:** [Quick start](#quick-start) · [Credentials](#credentials) · [How an experiment works](#how-an-experiment-works) · [Experiment settings](#experiment-settings) · [Running a batch](#running-a-batch) · [Results and scoring](#results-and-scoring) · [Folders](#folders) · [Keeping the answers hidden](#keeping-the-answers-hidden) · [Status](#status) · [Caveats](#caveats) · [Troubleshooting](#troubleshooting)

## Quick start

You need macOS or Linux, Python 3.9+, git, and the OpenCode CLI. The study is pinned to **OpenCode 1.19.4** (`OPENCODE_VERSION` in `exp.sh`): `./exp.sh check` fails on any other version, `run_reviews.py` refuses to start, and the version is part of the locked results settings.

```bash
curl -fsSL https://opencode.ai/install | bash -s -- --version 1.19.4
```

Then, from this folder (`llm-gauze-experiments/`):

| Command | What it does | Time |
|---|---|---|
| `./exp.sh setup` | Clones llm-gauze at the pinned commit into `llm-gauze-clean/`, and logs you in to OpenCode (asks for your API key). | a minute |
| *edit `experiment.conf`* | At least set `RUN_NAME`. See [Experiment settings](#experiment-settings). | |
| `./exp.sh settings` | Shows exactly what will run, and where the files will go. | instant |
| `./exp.sh check` | Preflight. Every line must say `ok`. | seconds |
| `./exp.sh build` | Builds the review workspaces. Only builds; runs no reviews. | seconds |
| `./exp.sh test` | One review each of the smallest and largest pull request. Both lines must say `ok`. | minutes |
| `./exp.sh run` | All reviews, in the background. | hours |
| `./exp.sh status` | Progress of the background batch. | instant |
| `./exp.sh stop` | Stops the batch. `./exp.sh run` resumes it later. | instant |
| `./exp.sh score` | Scores the results. | seconds |

Run `./exp.sh` on its own to list the commands. You can also ask Claude Code to follow [`opencode-review/RUNBOOK.md`](opencode-review/RUNBOOK.md); it walks an agent through the same steps, and tells it not to change the settings on its own.

## Credentials

The reviewer runs on OpenCode's hosted model **DeepSeek V4.1 Flash Free** (`opencode/deepseek-v4.1-flash-free`). Using it requires **your own OpenCode Zen API key**:

1. Sign in at [opencode.ai](https://opencode.ai), open the console and create an API key. Zen may ask for billing details even for free models.
2. Run `./exp.sh setup`. When OpenCode asks for a provider, choose **OpenCode** (Zen), then paste your key.

Your key is saved in **`env-setup/opencode-data/`**, the study's own OpenCode data folder. It also holds your review sessions. This folder:

- **contains your credentials.** It's in `.gitignore`; never commit it or share it. Each teammate logs in with their own key.
- **is kept separate from your normal OpenCode data** on purpose. The OpenCode desktop app (version 2) upgrades its database in a way the version-1 CLI can't read, and the CLI then fails with "Database is not empty and has no session table". A separate folder avoids that, and keeps study sessions apart from your own.

To log in again or switch keys, run this from `llm-gauze-experiments/`:

```bash
XDG_DATA_HOME="$PWD/env-setup/opencode-data" opencode auth login
```

The model is free only for a limited time. If it disappears mid-study, stop and agree on a replacement as a team. A new model means a new `RUN_NAME`; never mix models within one set of results.

## How an experiment works

1. **A fixed version of llm-gauze.** Commit `f4ec37a1c2bb164c4d2eb8bdd4d3b26b628f5fdb`, so every review sees the same code.
2. **Injected bugs.** 14 by default, one per file, across four kinds (logic, data, state and ordering, error handling), each either wrong code or missing code, from easy to hard. Some span several lines or remove a whole statement. Every bug passes linting and type checks, makes at least one test fail, and doesn't interfere with the others (all 14 together fail exactly the 24 tests they fail individually). Details: [`llm-gauze-bug-suite/README.md`](llm-gauze-bug-suite/README.md).
3. **A fake pull request (a "workspace")** for each pull-request size N.
   - A fresh git repository with a single commit, "Initial commit", containing everything except the pull request's files.
   - The bug-injected files, staged as new files.
   - *N − (number of bug files)* unchanged files, also staged as new files, as distractors. They're added in a fixed random order, so each larger pull request contains the smaller one's files plus more.

   Whole files are staged, so the diff never points at the changed lines. Tests, docs and agent instruction files are removed, so the reviewer can't look up the correct behavior.
4. **A review.** An OpenCode agent named `reviewer` gets the prompt in `opencode-review/review_prompt.txt` in a fresh session. It reads the staged changes, can open any file in its workspace, and ends with one JSON line per bug (file, line, explanation) followed by `DONE`. Every review starts from scratch, so nothing carries over between reviews. With `ORDER=shuffle` (the default), the files in its `git diff --cached` come in a new random order for every review, so no bug file is stuck at the same position in the diff ([why](rationale.md#file-order-in-the-pull-request)).
5. **Scoring.** Recall is scored in two automatic tiers. **Tier 1:** a finding names the right file **and** a line of an injected bug: its exact line, any line of a multi-line bug, or within 3 lines of where missing code should be. **Tier 2:** tier 1, or the enclosing function's signature or docstring. Every finding is also written out for manual scoring against the bug's root cause ([below](#manual-scoring)).

With the default settings, N runs from 14 (only the bug files) to 34 (every non-test Python file in llm-gauze, about 7,800 lines or 74k tokens). Each size is reviewed 5 times. **Clean controls** at N = 14, 24 and 34 are the same pull requests without the bugs; they measure false positives.

Workspaces have readable names like `gauze_all_N20` (bug set and size, with `_clean` for controls; `custom` when you list bug IDs), but their folders on disk have neutral names like `run-43665f1c7f/pr-295dbc04db`. That's deliberate: **the reviewer sees its folder path in its system prompt**, and a name like `gauze_all_N34_clean` would tell it the size, or that there are no bugs. `./exp.sh where` lists which folder is which. To look inside one:

```bash
cd "$(./exp.sh where gauze_all_N20 | awk '{print $2}')"
git log --oneline                     # one commit: "Initial commit"
git diff --cached --name-status       # 20 lines, all starting with "A"
```

**How the reviewer sees a large pull request.** OpenCode caps one tool output at 2,000 lines or 51,200 bytes (checked in 1.19.4). Longer output is cut down, with `...output truncated...` at the top, and the full output is saved to a file the agent can open with its read tool. The full `git diff --cached` is 143,266 characters (3,638 lines) at N = 14 and 310,759 (8,003 lines) at N = 34, so the agent is shown at most about a third of it at N = 14 and about a sixth at N = 34. The visible part is the end of what OpenCode captured, but OpenCode sometimes stops capturing before the command finishes: in about half of large `git diff` outputs the end is lost at a random point, and the saved copy is cut at the same point. So the visible part is not always the end of the diff. The agent has to open the rest itself. This is how the reviewer genuinely behaves on a big pull request, so it's part of what the experiment measures. Every result records `diff_output_truncated` and, for each bug, whether its line was shown to the agent at all (`bug_lines_shown`).

## Experiment settings

The control variables live in **`experiment.conf`**. It's commented; edit it, then confirm with `./exp.sh settings`.

| Setting | Default | Meaning |
|---|---|---|
| `RUN_NAME` | `<you>-<model>-s<SEED>` | Names this experiment. Its workspaces, state and results are kept apart from other experiments. Include your name, so teammates never collide. Letters, digits, `.`, `_` and `-` only. |
| `BUG_SET` | `all` | Which bugs to inject: `all` (14), `pilot` (12), `spare` (2), or IDs such as `"B01 B03 B15"`. |
| `N_MIN`, `N_MAX`, `N_STEP` | `14`, `34`, `4` | Pull-request sizes, in files. `N_MIN` must be at least the number of bug files; `N_MAX` at most 34. |
| `CLEAN_NS` | `"14 34"` | Sizes that also get a bug-free control. `""` for none. |
| `SEED` | `630` | Order in which distractor files are added, and the base seed for `ORDER=shuffle`. |
| `ORDER` | `shuffle` | File order in the reviewer's `git diff --cached`. `shuffle`: a new random order per review, seeded by `SEED`, `ORDER_KEY`, workspace and repeat; retries see the same order. |
| `ORDER_KEY` | `<you>-s<SEED>` | Extra seed input for `shuffle`. Runs with the same key get the same orders: by default your runs of different models are paired, and teammates' runs differ. `alpha`: git's alphabetical order, which ties each bug file to a fixed position. |
| `REPEATS` | `1` | Reviews per workspace. |
| `TIMEOUT` | `3600` | Seconds before one review is killed (1 hour). |
| `RETRIES` | `2` | Extra attempts for a review that fails. |
| `PAUSE` | `5` | Seconds between reviews, for rate limits. |
| `WORKSPACES_ROOT` | next to the repo | Where workspaces are built. Must be outside every git repository. See [Folders](#folders). |

Two more things define an experiment, and live elsewhere:

- **The reviewer** (model, temperature, permissions): `env-setup/opencode.json`.
- **The prompt**: `opencode-review/review_prompt.txt`.

For a one-off change, set a variable on the command line, for example `REPEATS=3 ./exp.sh run`.

### One `RUN_NAME` = one set of settings

- **Fixed at build:** the design settings (`BUG_SET`, the N range, `CLEAN_NS`, `SEED`).
- **Fixed at the first review:** the reviewer config, the prompt, `ORDER` and `ORDER_KEY`. Experiments started before `ORDER` existed used alphabetical order; resume them with `ORDER=alpha`.
- **Free to change at any time:** `REPEATS`, `TIMEOUT`, `RETRIES` and `PAUSE`. Raising `REPEATS` and running again just adds reviews.

If anything fixed changes, `exp.sh` shows a was/now diff and refuses to continue, so results made under different settings never end up mixed. To try something new, pick a new `RUN_NAME`. `./exp.sh build --force` rebuilds an experiment's workspaces with new design settings, but only while it has no results yet.

## Running a batch

- **Always start with `./exp.sh test`.** It reviews the smallest and largest workspace once, and checks that each review:
  - finished with status `ok`,
  - reported at least one finding,
  - read at least one file,
  - had no leaks,
  - saw its files in the order that was set (`order=ok`), checked within each `git diff` output the agent got. `order=not checked` means no output showed two or more files.

  These test reviews count as repeat 1 and aren't redone by `run`. Note how long the largest review took: if it's more than about an hour, raise `TIMEOUT`.
- **`./exp.sh run` starts the batch in the background** and returns immediately. With the defaults that's 8 workspaces (6 sizes plus 2 clean controls) × 1 review = 8 reviews per seed. On the free tier a review can take from a few minutes to an hour, so expect the batch to run for hours, often overnight.
- **Keep the computer awake and online.** On macOS, `exp.sh` prevents idle sleep while the batch runs, but closing a laptop lid still suspends it. Plug it in and keep it open.
- **It's resumable.** If the batch stops for any reason, `./exp.sh run` continues where it left off and skips finished reviews.
- **It stops itself** if a review reached outside its workspace (`STOP: agent reached outside ...`), wasn't running in its workspace at all (`STOP: the reviewer was not running inside ...`), or changed its workspace (`STOP: agent modified ...`). Look at that review's result file before resuming.
- **Several `api_error` or `timeout` results in a row** usually mean the free model is rate-limited or unavailable. Run `./exp.sh stop`, wait, and try again later.

## Results and scoring

Each review writes `results/<RUN_NAME>/<workspace>/r<repeat>.json`. Its main fields:

| Field | Meaning |
|---|---|
| `status` | `ok` if the review finished and printed `DONE`. Otherwise `timeout`, `api_error`, `no_done`, `leaked`, `wrong_workspace` or `workspace_modified`. **Only `ok` reviews are scored.** Failed reviews are retried up to `RETRIES` times. |
| `findings` | The bugs the reviewer reported: file, line, explanation. |
| `bug_lines_shown` | For each injected bug, whether its line was in anything the reviewer was shown: a `git diff` output (the visible part), a `read` of a workspace file (exactly the lines returned), a `read` of OpenCode's saved copy of a truncated output, or a `grep` match. Exact, not per file. A line is not counted if the text cannot be placed exactly once in the staged diff, or if only part of the line was shown, so it can understate exposure but never overstate it. Empty for clean controls. |
| `bug_line_mismatch` | Bugs whose line in the suite does not match the workspace. Must be empty. |
| `files_read` | Files the reviewer opened with its read tool. Raw evidence only; it says nothing about which lines were shown. |
| `diff_output_truncated` | Whether OpenCode cut a `git diff` output short (see [How an experiment works](#how-an-experiment-works)). |
| `presented_order` | The order of the staged files in `git diff --cached` for this review (also saved as `r<repeat>.order.txt`). `order_mode` and `order_seed` record how it was made. |
| `diff_order_calls` | For each `git diff` call, the staged files in the order their headers appeared in its output. Each must follow `presented_order`. |
| `leak_evidence` | Tool calls that got data from outside the workspace. Must be empty. |
| `wrong_workspace_evidence` | Signs that OpenCode was working in another folder. Must be empty. |
| `blocked_outside_attempts` | Attempts to reach outside that OpenCode blocked. Harmless; recorded for transparency. |
| `model`, `opencode_version`, `duration_s`, `tokens` | Run details. |

Next to them, `settings.txt`, `experiment.conf.snapshot` and `config_snapshot/` record exactly what produced the results.

`./exp.sh score` prints:
- a table with one row per review (detected and false positives at tier 1 and tier 2);
- mean recall at each N (tier 1, tier 2, and manual once judged), which is the main curve;
- a grid of each bug's tier-1 detection rate at each N.

It also writes `scores.csv` (one row per review), `bug_scores.csv` (one row per review and bug: detected at each tier, whether its line was shown, and its file's position in the diff the reviewer was given, `presented_pos`) and `findings.csv` (one row per finding, for manual scoring). Use `bug_scores.csv` for per-bug and position analyses. In `scores.csv`, each missed bug is labelled **never shown** (its line was not in anything the reviewer was shown) or **shown** (the reviewer had the line and still missed the bug). That's the difference between a review that didn't cover the whole pull request and one that read the code without noticing the bug.

A finding that isn't an injected bug is a **false positive**, unless it's listed in `opencode-review/known_issues.json`. That file holds:
- real bugs already present in llm-gauze, which the reviewer found (`preexisting`);
- lines where an injected bug's effect shows up (`symptom`).

Add an entry only after checking it against the clean code in `llm-gauze-clean/`.

### Manual scoring

Location scoring misses a reviewer who names the right bug at another line, such as a correct fix placed elsewhere in the function. To judge each finding by hand:

1. Copy `findings.csv` to `judged.csv`. Each row has the finding (`file`, `line`, `explanation`) and the injected bugs it could be about (`candidate_bugs`, `candidate_files`, `root_cause`): the bug in that file, cross-file bugs whose contract involves the file (e.g. a finding in `proxy.py` lists B02, and also B01 and B03), and the bug a known symptom line belongs to. A review with no findings has one empty row; leave it as it is, so the review scores 0.
2. For each finding, set `manual_bug` to the bug's ID if the explanation identifies that bug's root cause, at any line; leave it blank otherwise. Any injected bug's ID is allowed, not just the candidates (full list in `llm-gauze-bug-suite/bug_suite.json`). Add a reason in `manual_note` if useful.
3. Hide the `workspace`, `n`, `tier1_bug` and `tier2_bug` columns while judging, so the judgment isn't swayed by the PR size or the automatic score.
4. Rescore: `python3 opencode-review/score.py llm-gauze-bug-suite/bug_suite.json opencode-review/known_issues.json results/<RUN_NAME> --manual judged.csv`. This adds `recall_manual` (each bug counted at most once per review). Reviews are matched by `<experiment>/<workspace>/r<repeat>.json`, so the sheet works from any folder or machine. Reviews missing from the sheet get no manual score and are listed in a warning, as are sheet rows that match no review.

What counts as identifying the bug:

- **Yes:** the explanation names the root cause, or a fix that would remove it, even at another line, in another function, or in a caller (e.g. B09 fixed by copying the list where it is used, B01 fixed in the proxy's retry loop).
- **No:** the right line for the wrong reason, even if tier 1 credited it. Also no for a symptom only (e.g. "UnboundLocalError at proxy.py:781" without the off-by-one), or a vague "this may be wrong" with no cause.
- **One bug per finding.** If a finding names two injected bugs, credit the one its explanation is mainly about.
- **Clean controls:** leave `manual_bug` blank. They have no injected bugs.
- **Unsure?** Leave it blank and write why in `manual_note`. If there's time, have a second person judge a sample and report how often you agree.

### Sharing results

Include your name in `RUN_NAME`, and each teammate's results stay in their own folder. Commit the `r*.json` and `r*.order.txt` files, `settings.txt`, `experiment.conf.snapshot`, `scores.csv`, `bug_scores.csv`, `findings.csv` and any `judged.csv`. The large raw logs (`*.events.jsonl`, `*.stderr.log`, `batch.log`) are ignored by git.

To score several experiments together, for example teammates' repeats of the same settings, pass their folders:

```bash
./exp.sh score results/alice-deepseek-all14 results/bob-deepseek-all14
```

Only combine folders whose `settings.txt` files match.

## Folders

| Path | What it is | In git? |
|---|---|---|
| `exp.sh` | The one script you run. Each step is a separate command. | yes |
| `rationale.md` | Why the experiment is designed this way: bug taxonomy, difficulty, settings, file order, with paper references. | yes |
| `experiment.conf` | The control variables. | yes |
| `llm-gauze-bug-suite/` | The bugs and **the answer key** (details below). | yes |
| `env-setup/` | The reviewer's configuration, and your OpenCode login (details below). | `opencode.json` only |
| `opencode-review/` | The experiment scripts, the review prompt and the runbook (details below). | yes |
| `.gitignore` | Keeps credentials, the clean clone, machine state and raw logs out of git. **Commit it.** | yes |
| `llm-gauze-clean/` | A clean clone of llm-gauze at the pinned commit. Created by `./exp.sh setup`. Never edit it. | no |
| `state/<RUN_NAME>/` | Machine-specific state: the workspace index (which names the bug files), the design the workspaces were built with, and the batch process ID. | no |
| `results/<RUN_NAME>/` | One folder per experiment (see [Results and scoring](#results-and-scoring)). | results yes, raw logs no |

**The workspaces are not in this repository.** They're built in a folder next to it, `<parent of your repo>/llm-gauze-workspaces/run-<id>/pr-<id>/`; `./exp.sh where` shows which is which. For example, if your repository is `~/code/bug-spotting-analysis/`, they go in `~/code/llm-gauze-workspaces/`. That keeps them outside every git repository, which is part of keeping the answers hidden (see the next section), and makes them easy to find. Change the location with `WORKSPACES_ROOT`; `exp.sh` refuses any location inside a git repository.

**Git repositories inside your repository** are expected:
- `llm-gauze-clean/` is a full git clone inside `llm-gauze-experiments/`. Because `.gitignore` lists it, your repository ignores it completely: it's never committed, and git doesn't warn about an embedded repository. If `.gitignore` is missing, `git add` will warn and try to record it as a submodule.
- Each workspace is also its own git repository, but those live outside your repository.

### `llm-gauze-bug-suite/`

| File | What it is |
|---|---|
| `bug_suite.json` | The answer key: for each bug, its file, line, category, original and buggy code, root cause, and the tests it breaks. |
| `patches/B01.diff` … `B14.diff` | Each bug as a standalone diff. |
| `apply_bugs.py` | Injects bugs into a copy of llm-gauze. It refuses to run on the wrong commit or a modified checkout. `exp.sh build` does this for you; use it directly only to inspect the buggy code, in a throwaway copy. |
| `test_zz_repro.py` | Extra tests for the 5 bugs llm-gauze's own tests don't catch, proving those bugs change behavior. |
| `README.md` | Every bug, and how each was validated. |

### `env-setup/`

| File | What it is |
|---|---|
| `opencode.json` | Defines the `reviewer` agent: model, temperature (1.0), compaction off, and permissions. The reviewer can read and search files in its workspace, and run only `git diff --cached`, `git diff --staged` and `git status`. It can't edit files, browse the web, start subagents, or touch anything outside its workspace. |
| `opencode-data/` | Your OpenCode login and review sessions. **Contains credentials.** Created by `./exp.sh setup`; never committed. |

### `opencode-review/`

| File | What it is |
|---|---|
| `review_prompt.txt` | **The exact prompt given to the reviewer.** Changing it means a new `RUN_NAME`. |
| `build_workspaces.py` | Builds the workspaces (called by `exp.sh build`). |
| `run_reviews.py` | Runs the reviews (called by `exp.sh test` and `exp.sh run`). It retries failed reviews and can be stopped and resumed. It checks the reviewer's permissions before starting, and every tool call afterwards. |
| `score.py` | Scores results against `bug_suite.json` (called by `exp.sh score`). |
| `known_issues.json` | Findings that aren't false positives even though they aren't injected bugs. |
| `RUNBOOK.md` | Step-by-step instructions for a Claude Code agent running the study. |

## Keeping the answers hidden

The answer key sits in this repository, so the reviewer must never be able to reach it. **You don't need to delete it** (building and scoring use it); three layers keep it hidden:

1. **Location and naming.** Workspaces are built outside every git repository, in neutrally named folders, so the folder path in the reviewer's system prompt reveals nothing about the experiment. The index naming the bug files stays in `state/`, here, not next to the workspaces. The answer key can still be reached by walking up from a workspace (`../../<your repo>/...`), which is why the next two layers matter.
2. **Permissions.** OpenCode blocks the reviewer from reading, searching or running commands outside its workspace. Its shell is limited to `git diff --cached`, `git diff --staged` and `git status`. `git diff --no-index`, which can print *any* file on disk, is explicitly blocked; an early pilot run read the answer key that way.
3. **Detection.** Every tool call is checked after each review. A review whose `git status` or `git diff --cached` shows a different repository is marked `wrong_workspace` and stops the batch. A review that got any data from outside its workspace is marked `leaked`, is never scored, and stops the batch. Attempts that OpenCode blocked are only recorded, as `blocked_outside_attempts`.

**How this was tested:** an earlier session reported that the real OpenCode CLI (1.19.5) ran against a fake model scripted to reach the answer key every way we could think of:
- absolute paths and `../` paths, including the `../../` route from the default workspace location;
- glob and grep outside the workspace;
- `cat` and chained commands;
- `git diff --no-index`;
- a different working directory, and `GIT_DIR`.

Every attempt was blocked, nothing from the answer key reached the model, and normal review actions still worked.

**Personal instruction files are switched off.** OpenCode normally loads Claude Code files such as `~/.claude/CLAUDE.md` (your personal Claude instructions) and skills into its system prompt, which would make each teammate's reviewer different. `run_reviews.py` disables this for every review (`OPENCODE_DISABLE_CLAUDE_CODE` and related switches), and keeps your normal OpenCode config out too. Tested with a planted `~/.claude/CLAUDE.md`: it no longer reaches the model.

**One more pitfall, now fixed.** OpenCode decides which folder is "the project" from the `PWD` environment variable, not from the folder it's started in. In the first real test, `PWD` still pointed at `llm-gauze-experiments/`, so the reviewer worked inside your repository, where the outside-the-workspace rules didn't apply, and it grepped the answer key. The run was caught, marked `leaked`, and discarded. `run_reviews.py` now sets `PWD` and `--dir` to the workspace for every review, and stops any review that turns out to be running elsewhere. If you ever run OpenCode by hand for this study, `cd` into the workspace first.

**If you edit `env-setup/opencode.json`,** `./exp.sh check` (and every `test` and `run`) re-verifies these rules, and refuses to run if a change would let the reviewer out.

## Status

Three pilot reviews so far, one per size, with DeepSeek V4.1 Flash Free and all 14 bugs of the **first version** of the bug suite (mostly easy single-token bugs, five of which have since been replaced; see [`llm-gauze-bug-suite/README.md`](llm-gauze-bug-suite/README.md#changes-from-the-first-version)):

| Files in PR | Lines | Injected bugs found |
|---|---|---|
| 14 | ~3,500 | 14 / 14 |
| 25 | ~6,000 | 13 / 14 |
| 34 | ~7,800 | 11 / 14 |

There were no false positives, and every reported bug was at its exact line. With one review per size this is only a trend. These pilot reviews were made by hand with an earlier configuration that still allowed `git diff --no-index`. Check their logs for that before relying on them. They are not comparable with runs on the current suite. The full sweep (three seeds per model, plus clean controls) is next.

## Caveats

- One small repository (at most ~74k tokens) and one model so far.
- OpenCode cuts long `git diff` output down to 50 KB, and sometimes loses the end of it first, so how much of the pull request the reviewer gets "for free" varies between runs. `diff_output_truncated` and `bug_lines_shown` record it; analyses should account for it.
- llm-gauze is largely AI-written and densely documented, which may make bugs easier to spot.
- The bugs were written by an LLM.
- Two early runs read the answer key and were discarded: one through `git diff --no-index`, one because OpenCode ran in the repository instead of the workspace. Both routes are now blocked and detected.

## Troubleshooting

| Problem | Fix |
|---|---|
| `./exp.sh: Permission denied` | Run `chmod +x exp.sh` once, and commit it so teammates get the executable bit. |
| "Database is not empty and has no session table" | You ran `opencode` without the study's data folder. Use `./exp.sh`, or set `XDG_DATA_HOME="$PWD/env-setup/opencode-data"`. |
| `check` says not logged in | Run `./exp.sh setup`. |
| `check` says the workspaces folder is inside a git repo | Usually your home folder or the folder above your repo is itself a git repo (for example, a dotfiles setup). Set `WORKSPACES_ROOT` in `experiment.conf` to a folder outside it, such as `/tmp/llm-gauze-workspaces`. |
| `build`, `test` or `run` refuses because settings changed | Intentional: the experiment was started with other settings. Use a new `RUN_NAME`, or undo the change. |
| Old leaked runs left answers in OpenCode's cache | Delete `env-setup/opencode-data/opencode/tool-output/`. It only holds saved tool outputs; the reviewer can't read it anyway, but there's no reason to keep answer-key text there. |
| `STOP: the reviewer was not running inside ...` | OpenCode worked in the wrong folder. Make sure you're on the latest `run_reviews.py` (it sets `PWD` and `--dir`), and report it. |
| `STOP: agent reached outside ...` | See `leak_evidence` in that review's result file. Don't resume until you know how it happened, and tell the team. |
| Reviews end in `timeout` | Raise `TIMEOUT`, then `./exp.sh run` again. Finished reviews are skipped. |
| The batch stopped when the computer slept | `./exp.sh run` resumes it. |
