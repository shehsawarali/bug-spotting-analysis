# llm-gauze experiments

These experiments test whether an LLM code reviewer misses more bugs as the pull request it reviews gets bigger.

We inject 14 known bugs into a real Python project, [llm-gauze](https://github.com/ggeorgovassilis/llm-gauze), and stage them as a pull request. An AI agent then reviews that pull request. We repeat this while adding more unchanged files to the pull request, and measure how many of the injected bugs the agent still finds.

This is part of the project *LLM Bug Detection in a Growing Review Diff*. Why the experiment is designed this way, and the papers behind it, is in [`rationale.md`](rationale.md).

**Contents:** [Verifying the results](#verifying-the-results) · [Quick start](#quick-start) · [Credentials](#credentials) · [How an experiment works](#how-an-experiment-works) · [The three arms](#the-three-arms) · [Experiment settings](#experiment-settings) · [Running a batch](#running-a-batch) · [Results and scoring](#results-and-scoring) · [Folders](#folders) · [Keeping the answers hidden](#keeping-the-answers-hidden) · [Status](#status) · [Caveats](#caveats) · [Troubleshooting](#troubleshooting)

## Verifying the results

A full rerun of the reviews needs a paid OpenCode Zen API key and many hours, and the reviewers are hosted models sampled at temperature 1.0 whose versions can't be pinned, so a rerun will not give exactly the same numbers. The closest practical check uses the committed raw reviews instead, with no API key and no model calls. From this folder, with Python 3.11+:

```bash
pip install -r requirements-verify.txt
./verify.sh
```

It re-scores every committed review of both models and checks that the score tables and printed summaries match the committed `scores-qwen3.8-flash/` and `scores-glm-5.3-flash/` byte for byte. It then runs `analyze.py` on the re-made tables and checks its output against `analyze-output.txt`. `analyze.py` prints the paper's numbers, labelled with the findings list's numbers; the key and the definitions are in its docstring. F10 and F11 are not printed (both left out of the paper). It also reads the raw reviews in `results/` for the agent's opened files, durations and the reviewers' reasoning. `python3 analyze.py` alone prints the numbers from the committed tables (about a minute). The expected output was made with the versions in `requirements-verify.txt`; other versions can change a last digit, which `verify.sh` reports. To rerun the reviews themselves, follow [Quick start](#quick-start) and [The three arms](#the-three-arms).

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
| `./exp.sh run` | All reviews, in the background. `./exp.sh run --wait` stays in the foreground until they finish. | hours |
| `./exp.sh status` | Progress of the background batch. | instant |
| `./exp.sh stop` | Stops the batch. `./exp.sh run` resumes it later. | instant |
| `./exp.sh score` | Scores the results. Given several results folders, scores them together and writes the tables to `scores/`. | seconds |

Run `./exp.sh` on its own to list the commands. You can also ask Claude Code to follow [`opencode-review/RUNBOOK.md`](opencode-review/RUNBOOK.md); it walks an agent through the same steps, and tells it not to change the settings on its own.

## Credentials

The reviewer runs on OpenCode's hosted models. The study has two, run one after the other with everything else the same: **Qwen3.8 Flash** (`opencode/qwen3.8-flash`), which is done, and **GLM 5.3 Flash** (`opencode/glm-5.3-flash`), the current `MODEL` in `experiment.conf`. Both run at temperature 1.0 and top_p 0.95, set in the reviewer configs; why this second model is in [`rationale.md`](rationale.md#the-second-model-glm-53-flash). Using them requires **your own OpenCode Zen API key** with a balance on it:

1. Sign in at [opencode.ai](https://opencode.ai), open the console, create an API key and add a balance. The model is paid per token (pay-as-you-go).
2. Run `./exp.sh setup`. When OpenCode asks for a provider, choose **OpenCode** (Zen), then paste your key.

Your key is saved in **`env-setup/opencode-data/`**, the study's own OpenCode data folder. It also holds your review sessions. This folder:

- **contains your credentials.** It's in `.gitignore`; never commit it or share it. Each teammate logs in with their own key.
- **is kept separate from your normal OpenCode data** on purpose. The OpenCode desktop app (version 2) upgrades its database in a way the version-1 CLI can't read, and the CLI then fails with "Database is not empty and has no session table". A separate folder avoids that, and keeps study sessions apart from your own.

To log in again or switch keys, run this from `llm-gauze-experiments/`:

```bash
XDG_DATA_HOME="$PWD/env-setup/opencode-data" opencode auth login
```

**Why not DeepSeek V4.1 Flash.** The first pilot used it (free, then paid). None of its 6 reviews produced a clean answer: three were cut off mid-reasoning at OpenCode's default 32,000-token output cap (now raised with `OUTPUT_TOKEN_MAX`), one typed its tool calls out as text, one ended its turn with an empty reply, and one wrote 6 findings four times with `"..."` explanations before repeating itself until cut off.

If the model disappears or its terms change mid-study, stop and agree on a replacement as a team. A new model means a new `RUN_NAME`; never mix models within one set of results.

## How an experiment works

1. **A fixed version of llm-gauze.** Commit `f4ec37a1c2bb164c4d2eb8bdd4d3b26b628f5fdb`, so every review sees the same code.
2. **Injected bugs.** 14 by default (the suite's core group), one per file, across four types (a wrong condition, a wrong value, wrong order, a missing step), with the evidence in the same function, elsewhere in the file, or in another file. The suite has 25 bugs in all; the other 11 are used one per pull request. Some span several lines or remove a whole statement. Every bug passes linting and type checks, makes at least one test fail, and doesn't interfere with the others (all 14 together fail exactly the 25 tests they fail individually). Details: [`llm-gauze-bug-suite/README.md`](llm-gauze-bug-suite/README.md).
3. **A fake pull request (a "workspace")** for each pull-request size N.
   - A fresh git repository with a single commit, "Initial commit", containing everything except the pull request's files.
   - The bug-injected files, staged as new files.
   - *N − (number of bug files)* unchanged files, also staged as new files, as distractors. They're added in a fixed random order, so each larger pull request contains the smaller one's files plus more.

   Whole files are staged, so the diff never points at the changed lines. Tests, docs and agent instruction files are removed, so the reviewer can't look up the correct behavior.
4. **A review.** An OpenCode agent named `reviewer` gets the prompt in `opencode-review/review_prompt.txt` in a fresh session. It reads the staged changes, can open any file in its workspace, and ends with one JSON line per bug (file, line, explanation) followed by `DONE`. Every review starts from scratch, so nothing carries over between reviews. With `ORDER=shuffle` (the default), the files in its `git diff --cached` come in a new random order for every review, so no bug file is stuck at the same position in the diff ([why](rationale.md#file-order-in-the-pull-request)).
5. **Scoring.** Recall is scored in two automatic tiers. **Tier 1:** a finding names the right file **and** a line of an injected bug: its exact line, any line of a multi-line bug, or within 3 lines of where missing code should be. **Tier 2:** tier 1, or the enclosing function's signature or docstring. Every finding is also written to `findings.csv` for manual scoring ([below](#manual-scoring)).

With the default settings, N runs from 14 (only the bug files) to 34 (every non-test Python file in llm-gauze, about 7,800 lines or 74k tokens) in steps of 4, and each size is reviewed once per seed. **Clean controls** at N = 14 and 34 are the same pull requests without the bugs; they measure false positives.

Workspaces have readable names like `gauze_all_N20` (bug set and size, with `_clean` for controls; `custom` when you list bug IDs), but their folders on disk have neutral names like `run-43665f1c7f/pr-295dbc04db`. That's deliberate: **the reviewer sees its folder path in its system prompt**, and a name like `gauze_all_N34_clean` would tell it the size, or that there are no bugs. `./exp.sh where` lists which folder is which. To look inside one:

```bash
cd "$(./exp.sh where gauze_all_N20 | awk '{print $2}')"
git log --oneline                     # one commit: "Initial commit"
git diff --cached --name-status       # 20 lines, all starting with "A"
```

**How the reviewer sees a large pull request.** OpenCode caps one tool output at 2,000 lines or 51,200 bytes (checked in 1.19.4). Longer output is cut down, with `...output truncated...` at the top, and the full output is saved to a file the agent can open with its read tool. The full `git diff --cached` is 156,250 characters (3,930 lines) at N = 14 and 310,470 (7,996 lines) at N = 34, so the agent is shown at most about a third of it at N = 14 and about a sixth at N = 34. The visible part is the end of what OpenCode captured, but OpenCode sometimes stops capturing before the command finishes: in about half of large `git diff` outputs the end is lost at a random point, and the saved copy is cut at the same point. So the visible part is not always the end of the diff. The agent has to open the rest itself. This is how the reviewer genuinely behaves on a big pull request, so it's part of what the experiment measures. Every result records `diff_output_truncated` and, for each bug, whether its line was shown to the agent at all (`bug_lines_shown`).

## The three arms

The study compares three ways of putting the same bugs in front of the same reviewer. An arm is a combination of settings, and each arm (per seed, and per bug for arm 1) is its own experiment with its own `RUN_NAME`.

| Arm | Bugs per pull request | Mode | Sizes | What it is for |
|---|---|---|---|---|
| 1 | 1 (each of the 25 bugs, separately) | `fulldiff` | 1 and 34 for every bug (and 2 where the bug has context files, with its context file and again with its control file), then 4, 8 and 16 for the bugs that call for it | The effect of added code itself, from a single file upward |
| 2 | 14 | `fulldiff` | 14 to 34 | Stands between the other two: the mode of arm 1, the pull requests of arm 3 |
| 3 | 14 | `agentic` | 14 to 34 | The tool-using reviewer (the defaults) |

What each pair of arms can and can't separate:

- **Arms 1 and 2: one bug or fourteen, compared at N=34 only.** That is the one size both have. There both stage all 34 files in the same mode, and the comparison is between the same core bug reviewed alone and reviewed with the 13 others. It is not a comparison of whole curves: arm 1 has no sizes between 16 and 34, 11 of its 25 bugs are not in arm 2, and the two arms present the 34 files in different orders.
- **Arms 2 and 3: the mode, on the same pull requests.** With the same `SEED` they review identical pull requests in identical file orders (the order doesn't depend on `MODE`). But the mode is several things at once, and the comparison can't tell them apart: tools or none, access to files outside the pull request (every agentic workspace holds the whole repository), whole numbered files or a diff that OpenCode may cut, one model call or many turns, and a prompt that differs where it has to.

**The two modes** (`MODE` in `experiment.conf`):

- **`agentic`** is the reviewer described above. It runs `git diff --cached`, gets what OpenCode's tool limits let through, and opens files itself, including files that are *not* in the pull request: every workspace holds the whole repository. So N is the size of the pull request, not of what the reviewer reads.
- **`fulldiff`** is a single-shot review with no tools. Every staged file is put into the prompt, whole, with each line numbered (`N: text`, the format OpenCode's read tool shows the agentic reviewer), in the review's file order. Nothing is truncated and nothing else can be opened, so N files is exactly what is in the model's context. It is one model call per review. The files are shown in full, not as a unified diff: every staged file is new, so a diff would add nothing but `+` signs.

Each mode has its own reviewer config and prompt (`env-setup/opencode.fulldiff.json`, `opencode-review/review_prompt_fulldiff.txt`). The two configs differ only in permissions (the fulldiff reviewer is denied everything), and the two prompts ask for the same bugs in the same format; `opencode-review/tests` checks both.

**Running them.** Run `./exp.sh test` on one experiment of each arm first. Then:

```bash
# Arm 3: all 14 bugs, agentic (the defaults). One background batch per seed.
for s in 630 632 637; do SEED=$s ./exp.sh build && SEED=$s ./exp.sh run; done

# Arm 2: all 14 bugs, fulldiff.
for s in 630 632 637; do MODE=fulldiff SEED=$s ./exp.sh build && MODE=fulldiff SEED=$s ./exp.sh run; done

# Arm 1: one bug per pull request, fulldiff, in two steps (see below).
# The plan files carry the model's name, and every line in them names its MODEL.
python3 opencode-review/single_bug_plan.py step1 > step1-glm-5.3-flash.sh    # prints commands, runs nothing
tr '\n' '\0' < step1-glm-5.3-flash.sh | xargs -0 -n 1 -P 2 sh -c              # two experiments at a time
python3 opencode-review/single_bug_plan.py step2 results/*-glm-5.3-flash-* > step2-glm-5.3-flash.sh
tr '\n' '\0' < step2-glm-5.3-flash.sh | xargs -0 -n 1 -P 2 sh -c
```

Arms 2 and 3 are six batches, each reviewing one pull request at a time, so with `-P 2` there are eight reviews on the model at once. Raise `-P` only if no `api_error` results appear. The arm 1 lines stay in the foreground of your terminal; an agent session must start them detached (`opencode-review/RUNBOOK.md`, section 6).

**Arm 1 in two steps.** Six sizes for 25 bugs on three seeds is 450 reviews, most of them on bugs whose result does not change with size. So the sizes are run in two steps, and `single_bug_plan.py` prints the commands for each (one line per experiment: one bug, one seed).

- **Step 1: the two ends, for every bug.** N=1 (the bug file alone) and N=34 (every file), plus N=2 for the twelve bugs with context files. That is 62 reviews per seed, 186 on three seeds, plus 18 clean controls. Step 1 also reviews each of those twelve bugs at N=2 with its control file in place of its context file: 36 reviews. In all, 111 experiments and 240 reviews. This step answers the main question (is a bug found less often among 34 files than alone?) for all 25 bugs.
- **Step 2: the sizes in between (4, 8, 16), for some bugs.** 9 reviews per bug. `step2` reads the step-1 results and picks the bugs by a rule fixed in advance (don't change it once step 1 has run):
  - A bug's two ends are N=34 and the largest step-1 size below 4: N=2 if it has context files, N=1 if not.
  - A bug is left out if it was found in every run at both ends, or in no run at either end. Every other bug gets the middle sizes.
  - Low-severity bugs (B15, B20, B33) are never given step 2.
  - A bug without exactly three reviews at each end (one per seed) is not decided: with fewer, finish step 1 and run `step2` again; with more, something else is being counted.
  - Only step 1's own reviews count: single-bug fulldiff experiments on one of `--seeds`, made with the current bug suite and one reviewer setup (model, OpenCode version, reviewer config, prompt), as each results folder's `settings.txt` records. So `step2 results/*` stays right when `results/` also holds a trial on another seed or the other arms. Folders left out for their seed, suite or model are listed with the plan. If `results/` holds the single-bug arm for two models, `step2` stops and asks for `--model`.
  - "Found" means a finding on the bug's lines. A review can describe a bug and name a line just below it (where the wrong value is used), and that scores as a miss. If a bug's decision would differ depending on such a review, `step2` marks the bug `check`, names the review file and the finding's line, and prints no commands for it. Read the finding's explanation in that `r1.json`, then run `step2` again with `--credit <that r1.json>` if it describes the bug, or `--miss <that r1.json>` if it doesn't. The rulings are printed with the plan.

`step2` prints each bug's decision and the reason as `#` lines above the commands. Read `step1-glm-5.3-flash.sh` and `step2-glm-5.3-flash.sh` before running them. To run one experiment after another, use `sh step1-glm-5.3-flash.sh`. Either file can be run again after an interruption: workspaces that exist and reviews that finished are skipped. Commit `step2-glm-5.3-flash.sh` with the results: its `#` lines are the record of which bugs were picked and why.

A plan is one model's. Every line in it names its `MODEL`, so it runs the model it was made for whatever `experiment.conf` says by then, and a step-2 plan runs the model whose step 1 it was made from. `step1.sh` and `step2.sh`, with no model in their names, are the finished Qwen3.8 Flash plans; leave them as they are. The step-2 pull requests are the ones a single six-size experiment would have built: the files at each size and their order depend on the seed and the size, not on which sizes are built together.

The rule's reasoning and what it does to the analysis are in [`rationale.md`](rationale.md#the-single-bug-arm-in-two-steps). In short: compare N=1 (or 2) with N=34 over all bugs, and read the middle sizes per bug.

Pass the same settings to `status`, `stop`, `where` and `score` as to `run`, or they look at a different experiment: `MODE=fulldiff SEED=632 ./exp.sh status`.

**Things to know about arm 1:**

- **Context files come first.** Twelve bugs list `context_files` in the bug suite: the files that state the contract the bug breaks. For the cross-file ones (B01, B03, B22, B25, B26, B33) the bug can't be seen without that file; for the others it helps. In a single-bug experiment these files are the first ones added (`CONTEXT_FIRST`, on automatically for a single bug), ahead of the seeded order of the rest. So for every seed:
  - **N=1** is the bug file alone.
  - **N=2** adds the bug's context file (B03 has two: the second is in by N=4).
  - **Larger sizes** add unrelated files in the seed's order.

  For the bugs without context files, N=2 adds a random file, as before. So don't pool the N=1 to N=2 step across all bugs: it is "related file added" for twelve and "unrelated file added" for the rest. Each result records which context files were staged (`context_staged`); `bug_scores.csv` has the counts and a `context_first` column. That column is 1 only where a context or control file was actually put first: it is 0 at N=1, and 0 at every size for a bug without context files. To select every review of an experiment built this way, use the `first_files` column (`context`, `control`, or empty).
- **Related versus unrelated, on the same bug.** `CONTEXT_FIRST=control` builds the same ladder with the bug's control file (an unrelated file of similar size, named in the suite) added first in place of its context file. It gets its own `RUN_NAME` (`...-control-B26-n2-s630`). Step 1 runs it at N=2 for all twelve bugs with context files, so none is chosen after seeing results. For each such bug there are then three pull requests to compare: the bug file alone, with its context file, and with its control file. `./exp.sh score` prints the control-file reviews under their own heading, and `first_files` in `scores.csv` and `bug_scores.csv` says which kind a review was.
- **Bugs that share a file are not independent.** `proxy.py` hosts five of the 25 bugs. Group by file in the analysis.
- **Clean controls.** A clean N=1 pull request is the bug's file without the bug, so it is the same for every bug in that file and for every seed. Step 1 runs it once per distinct bug file (18 files), on the first seed. A clean control at N=34 is the same 34 files for every bug, and arm 2 already has it.
- **Near misses are listed, not credited.** `./exp.sh score` lists every unmatched finding within 10 lines of a bug the review missed, with the review's file. `bug_scores.csv` marks those bugs `check_by_hand`, `scores.csv` has `near_misses`, and `findings.csv` has `near_bug`. Until someone has read them they count as a miss and a false positive, so read them before quoting either number. Record each ruling in `hand_rulings.json` (see [Hand rulings](#hand-rulings)): `score` then applies it. A `--credit` given to `step2` changes only the step-2 decision, so put the same ruling in that file.
- **Low-severity bugs are scored apart.** `./exp.sh score` prints their summary under its own heading, and `scores.csv` has a `low_severity` column.
- **Scoring several experiments together.** `./exp.sh score results/*-<model>-*` (`results/*-glm-5.3-flash-*`, say) scores every experiment of one model in one call and keeps the arms apart. One model at a time: `score` refuses reviews by two models, because their recall would be averaged together. The tables carry a `model` column, so two models' tables can be joined afterwards. The tables go to `scores/`, not into any one experiment's folder. `scores/` is scratch: it is git-ignored and every such call overwrites it. To keep a set of tables, score with `--out <your folder>` and commit that. In the single-bug arm the middle sizes hold only the step-2 bugs, so the mean recall by N is not a curve there (the summary says so); use the per-bug table and `bug_scores.csv`.
- **Size is not N.** Bug files run from 62 to 1,544 lines, so two pull requests with the same N can differ many times over in size. Every result has `staged_tokens_est`; analyse against that.

**Running arms in parallel.** One clone is enough, and safer than several: the scripts, prompts, reviewer configs and bug suite stay identical across arms. A git worktree counts as a second clone: it has no `state/`, `results/`, llm-gauze clone or OpenCode login. The arm 1 lines above stay in the foreground of your terminal. To drive all three arms from one Claude Code session, with arm 1 started detached and commands for watching progress, follow [`opencode-review/RUNBOOK.md`](opencode-review/RUNBOOK.md), section 6. What keeps experiments apart:

- **`RUN_NAME`** names an experiment's `state/`, `results/` and workspaces folders. The default is built from the settings, `<you>-<model>[-fulldiff][-control][-<bug IDs>][-n<sizes>]-s<seed>`, so every arm, seed and bug gets its own without you choosing one. An `N_LIST` adds `-n<sizes>` before the seed (`...-fulldiff-B26-n1_2_34-s630`), so sizes added later are a new experiment beside the first. The `N_MIN`/`N_MAX`/`N_STEP` range is not in the name.
- **Locked settings.** If a `RUN_NAME` is reused with another bug set, sizes, mode, model or prompt, `exp.sh` shows the difference and refuses, as before.
- **One batch, one build.** `run` and `test` refuse while a batch for the same `RUN_NAME` is running, and two `build`s of one `RUN_NAME` can't overlap.
- **One owner per workspaces folder.** Workspaces live next to the repository, so two clones in the same parent folder share `llm-gauze-workspaces/`. Each `run-<id>` folder records the clone and `RUN_NAME` that built it (in `llm-gauze-workspaces/.owners/`, outside every workspace); `build`, `test` and `run` stop if the folder belongs to another clone. If you move or rename your clone, delete the record that the error message names.
- **Each review's OpenCode data** is a temporary folder of its own (as before), so parallel reviews share no database or saved output.

All batches share one API key. If several fail with `api_error`, you are being rate-limited: run fewer at once.

## Experiment settings

The control variables live in **`experiment.conf`**. It's commented; edit it, then confirm with `./exp.sh settings`.

| Setting | Default | Meaning |
|---|---|---|
| `MODE` | `agentic` | How the reviewer gets the pull request: `agentic` (it runs `git diff` and opens files itself) or `fulldiff` (single-shot, every staged file in the prompt, no tools). See [The three arms](#the-three-arms). |
| `RUN_NAME` | `<you>-<model>[-fulldiff][-control][-<bug IDs>][-n<sizes>]-s<SEED>` | Names this experiment. Its workspaces, state and results are kept apart from other experiments. The default is built from the settings, so each mode, bug set and seed is its own experiment; if you set one, include your name, so teammates never collide. Letters, digits, `.`, `_` and `-` only. |
| `BUG_SET` | `all` | Which bugs to inject: `all` (the 14 core bugs), or IDs such as `"B01 B03 B15"`. A single ID gives one-bug pull requests; the extra and low-severity bugs are only ever used that way. |
| `CONTEXT_FIRST` | `auto` | Whether a bug's context files are the first files added: `auto` (yes for a single-bug `BUG_SET`, no otherwise), `1`, `0`, or `control` (its control file first instead). See [The three arms](#the-three-arms). |
| `N_MIN`, `N_MAX`, `N_STEP` | `14`, `34`, `4` | Pull-request sizes, in files. `N_MIN` must be at least the number of bug files; `N_MAX` at most 34. |
| `N_LIST` | empty | An explicit list of sizes, used instead of `N_MIN`/`N_MAX`/`N_STEP` when set, e.g. `"1 2 34"`. Part of the default `RUN_NAME`. |
| `CLEAN_NS` | `"14 34"` | Sizes that also get a bug-free control. Each must be one of the pull-request sizes. `""` for none. |
| `SEED` | `630` | Order in which distractor files are added, and the base seed for `ORDER=shuffle`. |
| `ORDER` | `shuffle` | File order in the reviewer's `git diff --cached`. `shuffle`: a new random order per review, seeded by `SEED`, `ORDER_KEY`, workspace and repeat; retries see the same order. |
| `ORDER_KEY` | `<you>-s<SEED>` | Extra seed input for `shuffle`. Runs with the same key get the same orders: by default your runs of different models are paired, and teammates' runs differ. `alpha`: git's alphabetical order, which ties each bug file to a fixed position. |
| `OUTPUT_TOKEN_MAX` | `128000` | Most output tokens, reasoning included, the model may produce in one step. OpenCode's own default is 32,000, which cut reviews off mid-reasoning in the pilot. Fixed at the first review. |
| `REPEATS` | `1` | Reviews per workspace. |
| `TIMEOUT` | `3600` | Seconds before one review is killed (1 hour). |
| `RETRIES` | `2` | Extra attempts for a review that fails. |
| `PAUSE` | `5` | Seconds between reviews, for rate limits. |
| `WORKSPACES_ROOT` | next to the repo | Where workspaces are built. Must be outside every git repository. See [Folders](#folders). |

Two more things define an experiment, and live elsewhere:

- **The reviewer** (model, temperature, permissions): `env-setup/opencode.json`, or `env-setup/opencode.fulldiff.json` with `MODE=fulldiff`.
- **The prompt**: `opencode-review/review_prompt.txt`, or `opencode-review/review_prompt_fulldiff.txt` with `MODE=fulldiff`.

For a one-off change, set a variable on the command line, for example `REPEATS=3 ./exp.sh run`.

### One `RUN_NAME` = one set of settings

- **Fixed at build:** the design settings (`BUG_SET`, `CONTEXT_FIRST`, the N range or `N_LIST`, `CLEAN_NS`, `SEED`).
- **Fixed at the first review:** `MODE`, the reviewer config, the prompt, `ORDER` and `ORDER_KEY`. Experiments started before `ORDER` existed used alphabetical order; resume them with `ORDER=alpha`.
- **Free to change at any time:** `REPEATS`, `TIMEOUT`, `RETRIES` and `PAUSE`. Raising `REPEATS` and running again just adds reviews.

If anything fixed changes, `exp.sh` shows a was/now diff and refuses to continue, so results made under different settings never end up mixed. To try something new, pick a new `RUN_NAME`. `./exp.sh build --force` rebuilds an experiment's workspaces from scratch with new design settings, but only while it has no results yet. `build` and `run` also refuse if the experiment's index holds workspaces the settings don't build (left by an earlier version of the scripts, which named single-bug workspaces differently): `run` reviews every workspace in the index, so those would be reviewed too.

## Running a batch

- **Always start with `./exp.sh test`.** It reviews the smallest and largest workspace once, and checks that each review:
  - finished with status `ok`,
  - reported at least one finding,
  - read at least one file,
  - had no leaks,
  - saw its files in the order that was set (`order=ok`), checked within each `git diff` output the agent got. `order=not checked` means no output showed two or more files.

  These test reviews count as repeat 1 and aren't redone by `run`. Note how long the largest review took: if it's more than about an hour, raise `TIMEOUT`.
- **`./exp.sh run` starts the batch in the background** and returns immediately. With the defaults that's 8 workspaces (6 sizes plus 2 clean controls) × 1 review = 8 reviews per seed. A review can take from a few minutes to an hour, so expect the batch to run for hours, often overnight.
- **Keep the computer awake and online.** On macOS, `exp.sh` prevents idle sleep while the batch runs, but closing a laptop lid still suspends it. Plug it in and keep it open.
- **It's resumable.** If the batch stops for any reason, `./exp.sh run` continues where it left off and skips finished reviews.
- **It stops itself** if a review reached outside its workspace (`STOP: agent reached outside ...`), wasn't running in its workspace at all (`STOP: the reviewer was not running inside ...`), or changed its workspace (`STOP: agent modified ...`). Look at that review's result file before resuming.
- **Several `api_error` or `timeout` results in a row** usually mean the model is rate-limited or unavailable, or your Zen balance has run out. Run `./exp.sh stop`, check your balance in the console, wait, and try again later.

## Results and scoring

Each review writes `results/<RUN_NAME>/<workspace>/r<repeat>.json`. Its main fields:

| Field | Meaning |
|---|---|
| `status` | `ok` if the review finished and printed `DONE`. Otherwise `timeout`, `api_error`, `no_done`, `leaked`, `wrong_workspace`, `workspace_modified`, or `used_tools` (a fulldiff reviewer made a tool call). **Only `ok` reviews are scored.** Failed reviews are retried up to `RETRIES` times. |
| `mode` | `agentic` or `fulldiff`. Results made before modes existed have no `mode` and are agentic. |
| `prompt_chars`, `prompt_sha256` | Length and hash of the prompt sent. In fulldiff mode the prompt holds the whole pull request; it can be rebuilt from the workspace and `r<repeat>.order.txt`, and is in the session export. |
| `context_staged` | For each injected bug, which of its `context_files` were in the pull request. |
| `context_first` | How many of the pull request's leading added files were put there as context files (`CONTEXT_FIRST`), not by the seeded order. 0 when the setting is off. |
| `findings` | The bugs the reviewer reported: file, line, explanation. |
| `bug_lines_shown` | For each injected bug, whether its line was in anything the reviewer was shown. In fulldiff mode that is the prompt, so it is true for every bug. In agentic mode: a `git diff` output (the visible part), a `read` of a workspace file (exactly the lines returned), a `read` of OpenCode's saved copy of a truncated output, or a `grep` match. Exact, not per file. A line is not counted if the text cannot be placed exactly once in the staged diff, or if only part of the line was shown, so it can understate exposure but never overstate it. Empty for clean controls. |
| `bug_line_mismatch` | Bugs whose line in the suite does not match the workspace. Must be empty. |
| `files_read` | Files the reviewer opened with its read tool. Raw evidence only; it says nothing about which lines were shown. |
| `diff_output_truncated` | Whether OpenCode cut a `git diff` output short (see [How an experiment works](#how-an-experiment-works)). |
| `presented_order` | The order of the staged files in `git diff --cached` for this review (also saved as `r<repeat>.order.txt`). `order_mode` and `order_seed` record how it was made. |
| `diff_order_calls` | For each `git diff` call, the staged files in the order their headers appeared in its output. Each must follow `presented_order`. |
| `leak_evidence` | Tool calls that got data from outside the workspace. Must be empty. |
| `session_save_error` | Why the session or saved outputs couldn't be kept (see [Sharing results](#sharing-results)). Empty when they were. |
| `wrong_workspace_evidence` | Signs that OpenCode was working in another folder. Must be empty. |
| `blocked_outside_attempts` | Attempts to reach outside that OpenCode blocked. Harmless; recorded for transparency. |
| `model`, `opencode_version`, `duration_s`, `tokens` | Run details. |

Next to them, `settings.txt`, `experiment.conf.snapshot` and `config_snapshot/` record exactly what produced the results.

`./exp.sh score` prints:
- a table with one row per review (detected and false positives at tier 1 and tier 2);
- mean recall at each N (tier 1 and tier 2), which is the main curve;
- a grid of each bug's tier-1 detection rate at each N.

It also writes `scores.csv` (one row per review), `bug_scores.csv` (one row per review and bug: detected at each tier, whether its line was shown, and its file's position in the diff the reviewer was given, `presented_pos`) and `findings.csv` (every finding, for manual scoring). Use `bug_scores.csv` for per-bug and position analyses. In `scores.csv`, each missed bug is labelled **never shown** (its line was not in anything the reviewer was shown) or **shown** (the reviewer had the line and still missed the bug). That's the difference between a review that didn't cover the whole pull request and one that read the code without noticing the bug.

A finding that isn't an injected bug is a **false positive**, unless it's listed in `opencode-review/known_issues.json`. Each entry gives a `line`, or a `lines` range `[first, last]` covering the whole statement when it spans several lines, so a finding anywhere in that statement matches. Line numbers are for the clean files; `score.py` shifts an entry when an injected bug above it adds or removes lines. A `symptom` entry only counts when the bug it belongs to is injected. That file holds:
- real bugs already present in llm-gauze, which the reviewer found (`preexisting`);
- lines where an injected bug's effect shows up (`symptom`).

Add an entry only after checking it against the clean code in `llm-gauze-clean/`.

A symptom finding never credits its bug automatically. `score` lists the symptom findings of missed bugs (the `symptom_hits` column in `scores.csv`); check each one by hand, and credit the bug if the explanation names its root cause.

### Hand rulings

`hand_rulings.json`, next to `exp.sh`, holds the rulings a person made on the findings listed for a check by hand. `./exp.sh score` applies it whenever the file is there. Each entry is one ruling on one bug in one review:

```json
{"review": "results/<RUN_NAME>/<workspace>/r1.json", "bug": "B27", "ruling": "credit",
 "finding": "source/app/remediation/coast.py:119", "by": "your-name", "note": "why"}
```

A ruling is the last word on its bug in its review. It overwrites whatever the script decided:

- **`credit`**: the finding named describes the bug. The bug counts as found at both tiers, and that finding is no longer a false positive or a symptom finding. A credit must name its finding as `<file>:<line>`. It can be any finding of the review, not only one the script listed for a check.
- **`miss`**: no finding of the review describes the bug. The bug counts as missed, even where the script had matched a finding to it (the right line for the wrong reason); that finding then counts as a false positive. A bug ruled a miss is no longer listed for a check.

The script's own verdict is kept beside the ruled one, so both can be reported:

| Table | With the rulings | Without them | Where a person ruled |
|---|---|---|---|
| `bug_scores.csv` | `detected`, `detected_t2` | `detected_auto` | `hand_ruling` (`credit` or `miss`) |
| `scores.csv` | `detected`, `recall` | `detected_auto` | `hand_credited`, `hand_missed` (bug IDs) |
| `findings.csv` | | `tier1_bug` | `hand_ruling` (`credit:B27` or `miss:B27`) |

The printed summary lists every ruling applied, and marks the credits of findings the script had not listed and the misses that overruled a match.

**A ruling that cannot be applied stops the scoring** before anything is written, so a typing mistake cannot quietly leave a ruling out:

- its review does not exist (a ruling on a review that exists and is outside the folders being scored is passed over);
- its bug is not one that review holds;
- its credit names a `<file>:<line>` where the review has no finding.

Two things are reported and not refused: one finding counted for two bugs, and two scored reviews with the same name (`<RUN_NAME>/<workspace>/r1.json`, which is what a ruling is matched on), such as an archived copy scored together with the original.

`HAND_RULINGS=<file>` scores with another rulings file, and `HAND_RULINGS=none` with none. Only the person who read the finding adds a ruling; an agent never does on its own judgement.

### Manual scoring

`findings.csv` lists every finding (`file`, `line`, `explanation`) with its review and the automatic result. A finding written on one line in the prompt's format but not as valid JSON (unescaped double quotes in its explanation, or an explanation cut off at the end of the line) is still read, with its file and line as written, and marked `recovered` = 1. Placeholders such as `{"file": "x.py", "line": 3, ...}`, which reviewers draft in their reasoning, are not findings; they stay in `malformed_findings`. Judge each one against the bugs' `root_cause` in `llm-gauze-bug-suite/bug_suite.json`: it counts if the explanation names the root cause, at any line; the right line for the wrong reason, or only a symptom, doesn't.

### Review behaviour

Recall counts only what the reviewer reported. How it got there (bugs it noticed but didn't report, test awareness, reading strategy) is analysed afterwards from the raw results, not by `score.py`. [analysis.md](analysis.md) lists the recorded metrics and what to read from the sessions.

### Sharing results

Include your name in `RUN_NAME`, and each teammate's results stay in their own folder. Commit the whole `results/<RUN_NAME>/` folder: everything in it is needed for manual scoring and for studying the agent's behaviour. Besides the results and scores, it holds:

- `r<repeat>.a<attempt>.events.jsonl`: OpenCode's raw output, with every tool call (and its output exactly as the agent saw it) and the text the agent wrote.
- `session.r<repeat>.a<attempt>.json`: the whole OpenCode session (`opencode export`, which reads OpenCode's database on disk, with no model or network call).
- `tool-output.r<repeat>.a<attempt>/`: OpenCode's saved copies of outputs it cut short.
- `r<repeat>.a<attempt>.events.stderr.log` and `batch.log`.

None of these contain your OpenCode login, which stays in `env-setup/opencode-data/` and is never committed.

The workspaces stay in `WORKSPACES_ROOT`, outside the repo, one folder per `RUN_NAME`, so experiments never share or overwrite each other's. Once an experiment has results, `./exp.sh build` never deletes or rebuilds its workspaces, with or without `--force`. Copy them yourself when the experiments are done; each one keeps its `.git`, which holds the staged diff the reviewer saw.

To score several experiments together, for example teammates' repeats of the same settings, pass their folders:

```bash
./exp.sh score results/alice-qwen3.8-flash-s630 results/bob-qwen3.8-flash-s630
```

Only combine folders whose `settings.txt` files match, apart from `SEED` and, for single-bug experiments, `BUG_SET`: the single-bug arm's step 1 is 111 folders (25 bugs × 3 seeds, and 12 control-file runs × 3 seeds), scored together with a glob.

```bash
./exp.sh score results/alice-qwen3.8-flash-fulldiff-B*-s*
```

If the folders come from more than one arm, `score` keeps them apart: mean recall and the per-bug grid are printed once per arm (mode, and bugs per pull request), never averaged across arms. `scores.csv` and `bug_scores.csv` carry `mode`, the bug IDs or the number of bugs in the pull request, and `staged_tokens_est`.

## Folders

| Path | What it is | In git? |
|---|---|---|
| `exp.sh` | The one script you run. Each step is a separate command. | yes |
| `rationale.md` | Why the experiment is designed this way: bug taxonomy, difficulty, settings, file order, with paper references. | yes |
| `analysis.md` | How to analyse the reviewer's behaviour from the raw results: what is recorded and what to look for. | yes |
| `experiment.conf` | The control variables. | yes |
| `llm-gauze-bug-suite/` | The bugs and **the answer key** (details below). | yes |
| `env-setup/` | The reviewers' configurations, and your OpenCode login (details below). | `opencode.json`, `opencode.fulldiff.json` |
| `opencode-review/` | The experiment scripts, the review prompt and the runbook (details below). | yes |
| `.gitignore` | Keeps credentials, the clean clone and machine state out of git. **Commit it.** | yes |
| `llm-gauze-clean/` | A clean clone of llm-gauze at the pinned commit. Created by `./exp.sh setup`. Never edit it. | no |
| `state/<RUN_NAME>/` | Machine-specific state: the workspace index (which names the bug files), the design the workspaces were built with, and the batch process ID. | no |
| `results/<RUN_NAME>/` | One folder per experiment, including raw logs (see [Results and scoring](#results-and-scoring)). | yes |
| `hand_rulings.json` | Rulings a person made on findings listed for a check by hand. `./exp.sh score` applies them (see [Hand rulings](#hand-rulings)). | yes |
| `scores-qwen3.8-flash/` | The score tables and printed summary of the Qwen3.8 Flash run, all three arms, with the hand rulings applied. Made with `./exp.sh score results/shehsawarali-qwen3.8-flash-* --out scores-qwen3.8-flash`. | yes |
| `scores-glm-5.3-flash/` | The same for GLM 5.3 Flash. Made with `./exp.sh score results/shehsawarali-glm-5.3-flash-* --out scores-glm-5.3-flash`. | yes |
| `analyze.py` | Prints the paper's numbers, from the two score folders and the raw reviews. | yes |
| `analyze-output.txt` | What `analyze.py` prints from the committed tables; `verify.sh` checks a fresh run against it. | yes |
| `requirements-verify.txt` | The Python packages `verify.sh` and `analyze.py` need, at the versions the expected output was made with. | yes |
| `verify.sh` | Re-scores the committed reviews, checks the tables and summaries match, and checks `analyze.py`'s output against `analyze-output.txt` (see [Verifying the results](#verifying-the-results)). | yes |

**The workspaces are not in this repository.** They're built in a folder next to it, `<parent of your repo>/llm-gauze-workspaces/run-<id>/pr-<id>/`; `./exp.sh where` shows which is which. For example, if your repository is `~/code/bug-spotting-analysis/`, they go in `~/code/llm-gauze-workspaces/`. That keeps them outside every git repository, which is part of keeping the answers hidden (see the next section), and makes them easy to find. Change the location with `WORKSPACES_ROOT`; `exp.sh` refuses any location inside a git repository.

**Git repositories inside your repository** are expected:
- `llm-gauze-clean/` is a full git clone inside `llm-gauze-experiments/`. Because `.gitignore` lists it, your repository ignores it completely: it's never committed, and git doesn't warn about an embedded repository. If `.gitignore` is missing, `git add` will warn and try to record it as a submodule.
- Each workspace is also its own git repository, but those live outside your repository.

### `llm-gauze-bug-suite/`

| File | What it is |
|---|---|
| `bug_suite.json` | The answer key: for each bug, its file, line, labels, original and buggy code, root cause, and the tests it breaks. |
| `patches/B01.diff` … `B14.diff` | Each bug as a standalone diff. |
| `apply_bugs.py` | Injects bugs into a copy of llm-gauze. It refuses to run on the wrong commit or a modified checkout. `exp.sh build` does this for you; use it directly only to inspect the buggy code, in a throwaway copy. |
| `test_zz_repro.py` | Extra tests for the 5 bugs llm-gauze's own tests don't catch, proving those bugs change behavior. |
| `README.md` | Every bug, and how each was validated. |

### `env-setup/`

| File | What it is |
|---|---|
| `opencode.json` | Defines the `reviewer` agent: model, temperature (1.0), compaction off, and permissions. The reviewer can read and search files in its workspace, and run only `git diff --cached`, `git diff --staged` and `git status`. It can't edit files, browse the web, start subagents, or touch anything outside its workspace. |
| `opencode.fulldiff.json` | The same `reviewer` for `MODE=fulldiff`, with every permission denied, so OpenCode offers it no tools. Everything else must stay identical to `opencode.json`. |
| `opencode-data/` | Your OpenCode login and review sessions. **Contains credentials.** Created by `./exp.sh setup`; never committed. |

### `opencode-review/`

| File | What it is |
|---|---|
| `review_prompt.txt` | **The exact prompt given to the reviewer.** Changing it means a new `RUN_NAME`. |
| `review_prompt_fulldiff.txt` | The prompt for `MODE=fulldiff`. `{{PULL_REQUEST}}` is replaced by the staged files. Same reporting rules and answer format as `review_prompt.txt`. |
| `build_workspaces.py` | Builds the workspaces (called by `exp.sh build`). |
| `run_reviews.py` | Runs the reviews (called by `exp.sh test` and `exp.sh run`). It retries failed reviews and can be stopped and resumed. It checks the reviewer's permissions before starting, and every tool call afterwards. |
| `score.py` | Scores results against `bug_suite.json` (called by `exp.sh score`). |
| `known_issues.json` | Findings that aren't false positives even though they aren't injected bugs. |
| `workspace_owner.py` | Records which clone and `RUN_NAME` built a workspaces folder, and refuses a folder built by another. |
| `tests/` | Unit tests for the arms: `python3 -m unittest discover -s opencode-review/tests`. They need no OpenCode and make no model call. |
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

**If you edit `env-setup/opencode.json` or `opencode.fulldiff.json`,** `./exp.sh check` (and every `test` and `run`) re-verifies these rules, and refuses to run if a change would let the reviewer out.

## Status

Both models are done on this bug suite: all three arms, three seeds. Qwen3.8 Flash's results are `results/*-qwen3.8-flash-*` and its score tables `scores-qwen3.8-flash/`; GLM 5.3 Flash's are `results/*-glm-5.3-flash-*` and `scores-glm-5.3-flash/`. (The results under `results/qwen3.8-flash/` are older, from the first suite; see [`llm-gauze-bug-suite/README.md`](llm-gauze-bug-suite/README.md).)

## Caveats

- One small repository (at most ~74k tokens by the suite's estimate, about 102k as Qwen3.8 Flash counts them) and two models of one kind: low-cost reasoning models with a 1M-token window.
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
