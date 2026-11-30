# Rationale for experiment settings

Why each setting in `experiment.conf` has the value it has. Settings are only listed here if we chose them on purpose.

## Step size 4 (`N_STEP=4`)

Pull-request sizes are 14, 18, 22, 26, 30, 34. The sizes are nested (each size contains the previous one's files), so adjacent sizes are strongly correlated. A step of 1 gave 21 sizes but not 21 independent observations; most of the cost bought redundancy. Step 4 keeps the shape of the recall-vs-size curve and cuts the buggy workspaces from 21 to 6.

Step 3 was considered and rejected: it gives 14, 17, ..., 32 and never reaches 34, the full-codebase size. Step 4 lands on both endpoints.

## Clean controls at 14 and 34 only (`CLEAN_NS="14 34"`)

Clean controls are the same pull request without the bugs, so any finding on them is a false positive. They exist to check whether the false-positive rate changes with size, not to trace a curve.

Both endpoints are on the size grid. The old values (14, 24, 34) were not, because 24 is not a multiple of 4 from 14. A third control at 26 was tried and dropped: with one review per control per seed, a middle point gives a very noisy rate and adds little. 34 is kept because it is the size where a false-positive check matters most.

## Timeout of 1 hour (`TIMEOUT=3600`)

The old cap was 3 hours, which lets one hung review stall a whole batch. The two test reviews we have took 254 s (N=14) and 403 s (N=34), so 1 hour leaves about 9× headroom over the largest.

The risk of a cap is bias: if large-N reviews are the ones that time out, the surviving results skew toward easy runs. Check `duration_s` in the first real batch and raise the cap if any review gets close to it.

## Three seeds, fixed in advance (630, 632, 637)

The seed only controls the order in which the 20 distractor files are added. One seed means one ordering, so a single unlucky file could produce a step in the curve that looks like a threshold effect. Multiple seeds turn the ordering into something we can average over.

Seeds are spent in preference to repeats because a new seed adds more independent information than re-sampling the model at the same ordering.

Three is a minimum. It gives 2 degrees of freedom, so the 95% t-multiplier is about 4.3 and confidence intervals will be wide. It is enough to see a large effect, not a small slope. Seeds 4 and 5 can be added later without invalidating anything, since each seed is its own `RUN_NAME`.

### How the values were picked

With step 4, each size adds the next block of 4 distractors. We reproduced the shuffle using `build_workspaces.py`'s own logic for seeds 621 to 640 and chose the trio whose blocks overlap least across seeds. That trio is 630, 632 and 637, with only 3 shared files across all five blocks combined. The consecutive seeds 621, 622 and 623 were worse: 621 and 622 add several of the same files early (for example `prompt_trim.py`, `cli.py`, `pipeline.py`).

The selection looked only at file order, never at results, so it does not bias the experiment. The seeds are fixed before any results exist, and should not be added to or swapped afterwards. Use the same seeds for every model so models are compared on identical workspaces.

The check was done on the llm-gauze file pool. A second codebase has a different pool, so the same check has to be repeated there.

## One experiment per seed, named from the seed (`RUN_NAME`)

`exp.sh` locks the design settings per `RUN_NAME` and refuses to mix results made under different settings. A different seed is a different design, so each seed needs its own `RUN_NAME`.

Hardcoding a seed into the name (`...-s630`) would drift out of sync with `SEED` as soon as someone overrode one and not the other. The name is therefore built from the values: `<you>-<model>-s<seed>`, e.g. `shehsawarali-deepseek-v4.1-flash-free-s630`. `SEED=632 ./exp.sh build` then automatically becomes a separate experiment. An explicit `RUN_NAME` still wins if you set one.

The new naming also avoids the existing results under `results/shehsawarali-deepseek-all14/`, which were made with seed 621 and the old design, and which `build` would otherwise refuse to rebuild over.

## `MODEL` as a setting

We plan two models, and the model has to be part of what is locked: results from different models must never be mixed under one `RUN_NAME`. `MODEL` is now a setting in `experiment.conf`, passed to OpenCode with `--model` (which overrides `opencode.json`), included in the locked settings, and included in the experiment name. `MODEL=opencode/<name> ./exp.sh ...` runs another model.

`opencode.json` still holds the reviewer's permissions and sampling settings, which should be the same for every model so that the model is the only thing that changes.

`small_model` in `opencode.json` is not overridden by `--model`. Check that it does not influence reviews before running the second model.

## One repeat per workspace (`REPEATS=1`)

Compute is limited. At one repeat a run is 8 reviews (6 buggy sizes plus 2 clean controls). Repeats re-sample the model at the same ordering, which is the least valuable use of compute (see seeds above). The setting can be raised later and `./exp.sh run` will add the missing reviews, since finished reviews are skipped and `REPEATS` is not a locked setting.

## Keep OpenCode's default output cap

OpenCode does not hand a long command output to the model in full: `git diff --cached` on a large pull request is cut down (the full diff is 143,266 characters at N=14 and 310,759 at N=34). The agent has to open the files it didn't get itself. We do not raise or work around this limit.

The reviewer here is an agent, and real agentic reviewers also decide what to open and run inside a tool harness with its own limits. Which files the agent chooses to look at, and what the harness shows it for free, is part of the system being measured, not noise to remove. Raising the cap would model a different kind of reviewer (one that gets the whole diff in its prompt).

What this means for the analysis:

- **Report it, don't correct for it.** Every result records `diff_output_truncated` and, per bug, `bug_lines_shown`. `./exp.sh score` prints them next to recall: per review (`shown` = bug lines the reviewer was shown, `trunc` = whether OpenCode cut a diff short) and per N (mean recall, mean share of bug lines shown, share of reviews with a truncated diff). It also labels each missed bug "never shown" or "shown", and writes the same columns to `scores.csv`. Always quote recall together with these.
- **The unit is the bug's line, not the file.** A file counts as seen if its header was shown, even when the hunk with the bug was cut off, and misses a file whose lines were shown with the header cut off. So we record, per bug, whether its exact line was in anything the agent was shown. `run_reviews.py` maps each tool output to (file, line) pairs: the visible part of a `git diff` is located inside the workspace's own staged diff; a `read` of a workspace file gives its exact `N:` lines; a `read` of OpenCode's saved copy of a truncated output is located the same way; `grep` gives `Line N:` matches. It never overstates: text that cannot be placed exactly once, or a line shown only in part, is not counted. "Shown" is exposure, not attention: a line inside a 51 KB window can be shown and skimmed.
- **Scope the claim.** The result is about an OpenCode-style agent with default tool limits. It says how reviewer performance changes with PR size for that kind of system. It does not, on its own, show that the model's attention degrades with context, because part of any drop may be coverage the harness never gave it.
- **Harness-specific.** How much of a PR is shown for free is a property of this harness. Other agentic reviewers may behave differently, so do not generalize the shape of the trend beyond that.
- **Optional later:** a condition where the full diff is delivered would separate the tooling effect from the model effect. It is not part of the core design, because compute is limited.

Truncation, as measured on the two existing reviews (OpenCode 1.19.4): the cap is 2,000 lines or 51,200 bytes. At N=14 the visible part was exactly the last 35.7% of the diff. At N=34 it was a window from about 47% to 63% of the diff, which ends mid-line; 63% of the diff is about 196,608 bytes (3 x 64 KiB), which hints that the harness may stop capturing output there. That is a guess from one review. Either way, the bug-line flag does not depend on the visible part being the tail.

## One pinned OpenCode version (1.19.4)

The reviewer's behaviour depends on the OpenCode release: the tool-output cap, how truncated output is shown and saved, and the permission rules that keep the answer key out of reach. Results from different releases are not comparable, so the study runs on one: **1.19.4** (`OPENCODE_VERSION` in `exp.sh`).

Why 1.19.4 and not 1.19.5: it is the version the existing results were made with, the one whose cap (2,000 lines or 51,200 bytes) and saved-output handling were checked against the binary, and the one installed on this machine. The README previously said 1.19.5, which came from an earlier session's isolation tests; those tests have not been re-run on 1.19.4.

It is enforced three ways: `./exp.sh check` fails on any other version, `run_reviews.py` stops before the first review, and the version is part of the locked results settings, so one `RUN_NAME` never mixes releases. To change it, edit `OPENCODE_VERSION`, re-run the isolation checks and the truncation measurements, and use a new `RUN_NAME`.
