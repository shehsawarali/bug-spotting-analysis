#!/usr/bin/env bash
# One entry point for the llm-gauze review experiments. Settings: experiment.conf
#
#   ./exp.sh setup      clone llm-gauze at the pinned commit, log in to OpenCode
#   ./exp.sh settings   show the settings this experiment will use
#   ./exp.sh check      preflight: clone, login, reviewer isolation, paths
#   ./exp.sh build      build the review workspaces for the design settings
#   ./exp.sh test       one review each of the smallest and largest workspace
#   ./exp.sh run        all reviews, in the background (resumable); run --wait stays in the foreground
#   ./exp.sh status     progress of the background batch
#   ./exp.sh stop       stop the background batch
#   ./exp.sh score [--out dir] [results-dir ...]   score results (default: this experiment)
#   ./exp.sh where <workspace>         folder of a workspace, e.g. gauze_all_N20
#
# Override any setting for one command, e.g.  REPEATS=3 ./exp.sh run
# The three arms of the study (MODE, BUG_SET, N_LIST) are described in README.md, "The three arms".
set -euo pipefail

EXP="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMMIT="f4ec37a1c2bb164c4d2eb8bdd4d3b26b628f5fdb"
# The one OpenCode version this study runs on. The reviewer's tool-output cap, truncation and
# isolation behaviour were checked on this version; change it only on purpose, with a new RUN_NAME.
OPENCODE_VERSION="1.19.4"
UPSTREAM="https://github.com/ggeorgovassilis/llm-gauze"
CLEAN="$EXP/llm-gauze-clean"
SUITE="$EXP/llm-gauze-bug-suite/bug_suite.json"
DATA="$EXP/env-setup/opencode-data"
SCRIPTS="$EXP/opencode-review"
CONF="$EXP/experiment.conf"

# --- settings: experiment.conf, with environment variables taking precedence ---
KEYS="MODEL MODE RUN_NAME BUG_SET CONTEXT_FIRST N_MIN N_MAX N_STEP N_LIST CLEAN_NS SEED ORDER ORDER_KEY OUTPUT_TOKEN_MAX REPEATS TIMEOUT RETRIES PAUSE WORKSPACES_ROOT"
for k in $KEYS; do eval "if [ -n \"\${$k+x}\" ]; then __env_$k=\"\${$k}\"; fi"; done
# shellcheck disable=SC1090
[ -f "$CONF" ] && . "$CONF"
for k in $KEYS; do eval "if [ -n \"\${__env_$k+x}\" ]; then $k=\"\${__env_$k}\"; fi"; done

# Review mode. agentic: the tool-using reviewer. fulldiff: single-shot, the whole pull request
# in the prompt, no tools. Each mode has its own reviewer config and prompt.
MODE="${MODE:-agentic}"
case "$MODE" in
  agentic)  CONFIG="$EXP/env-setup/opencode.json";          PROMPT="$SCRIPTS/review_prompt.txt" ;;
  fulldiff) CONFIG="$EXP/env-setup/opencode.fulldiff.json"; PROMPT="$SCRIPTS/review_prompt_fulldiff.txt" ;;
  *) echo "error: MODE must be agentic or fulldiff" >&2; exit 1 ;;
esac
# Reviewer model (provider/model). If experiment.conf leaves it empty, use the one in opencode.json.
if [ -z "${MODEL:-}" ]; then
  MODEL="$(python3 -c 'import json,sys; c=json.load(open(sys.argv[1])); print(c.get("agent",{}).get("reviewer",{}).get("model") or c.get("model") or "")' "$CONFIG")"
fi
[ -n "$MODEL" ] || { echo "error: no MODEL set in experiment.conf and none in env-setup/opencode.json" >&2; exit 1; }
BUG_SET="${BUG_SET:-all}"; N_MIN="${N_MIN:-14}"; N_MAX="${N_MAX:-34}"; N_STEP="${N_STEP:-4}"
N_LIST="${N_LIST:-}"
CLEAN_NS="${CLEAN_NS-14 34}"; SEED="${SEED:-630}"; ORDER="${ORDER:-shuffle}"; ORDER_KEY="${ORDER_KEY:-${USER:-me}-s${SEED}}"
# shellcheck disable=SC2086,SC2116
BUG_SET="$(echo $BUG_SET)"; N_LIST="$(echo $N_LIST)"; CLEAN_NS="$(echo $CLEAN_NS)"   # single spaces
case "$BUG_SET" in *[!A-Za-z0-9\ ]*|"") echo "error: BUG_SET must be all, or bug IDs separated by spaces" >&2; exit 1 ;; esac
# Context files first among the distractors: auto = yes for a single-bug pull request, no otherwise.
# control = the bugs' control files first instead (the unrelated, size-matched comparison).
CONTEXT_FIRST="${CONTEXT_FIRST:-auto}"
case "$CONTEXT_FIRST" in
  auto) case "$BUG_SET" in all|*\ *) CONTEXT_FIRST=0 ;; *) CONTEXT_FIRST=1 ;; esac ;;
  0|1|control) ;;
  *) echo "error: CONTEXT_FIRST must be auto, 0, 1 or control" >&2; exit 1 ;;
esac
case "$N_LIST$CLEAN_NS" in *[!0-9\ ]*) echo "error: N_LIST and CLEAN_NS take numbers separated by spaces" >&2; exit 1 ;; esac

# Default RUN_NAME: <you>-<model>[-fulldiff][-control][-<bug IDs>][-n<sizes>]-s<seed>. Mode, bug
# set and an explicit size list are part of the name, so the study's arms never share workspaces,
# state or results, and sizes added later (N_LIST="4 8 16" after "1 2 34") are a new experiment
# beside the first one, not a change to it. The default arm (agentic, all bugs, N_MIN..N_MAX)
# keeps the name it had before the other arms existed.
if [ -z "${RUN_NAME:-}" ]; then
  model_tag="${MODEL##*/}"; model_tag="$(printf '%s' "$model_tag" | tr -c 'A-Za-z0-9._-' '-')"
  arm_tag=""; [ "$MODE" = agentic ] || arm_tag="-$MODE"
  [ "$CONTEXT_FIRST" != control ] || arm_tag="$arm_tag-control"
  if [ "$BUG_SET" != all ]; then
    n_ids=0; for _id in $BUG_SET; do n_ids=$((n_ids + 1)); done
    if [ "$n_ids" -le 3 ]; then arm_tag="$arm_tag-$(printf '%s' "$BUG_SET" | tr ' ' '_')"
    else arm_tag="$arm_tag-bugs$(printf '%s' "$BUG_SET" | python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest()[:8])')"
    fi
  fi
  [ -z "$N_LIST" ] || arm_tag="$arm_tag-n$(printf '%s' "$N_LIST" | tr ' ' '_')"
  RUN_NAME="${USER:-me}-${model_tag}${arm_tag}-s${SEED}"
fi
OUTPUT_TOKEN_MAX="${OUTPUT_TOKEN_MAX:-128000}"
REPEATS="${REPEATS:-1}"; TIMEOUT="${TIMEOUT:-3600}"; RETRIES="${RETRIES:-2}"; PAUSE="${PAUSE:-5}"

case "$RUN_NAME" in *[!A-Za-z0-9._-]*|"") echo "error: RUN_NAME may only use letters, digits, . _ -" >&2; exit 1 ;; esac
case "$ORDER" in shuffle|alpha) ;; *) echo "error: ORDER must be shuffle or alpha" >&2; exit 1 ;; esac

REPO_TOP="$(git -C "$EXP" rev-parse --show-toplevel 2>/dev/null || echo "$EXP")"
if [ -z "${WORKSPACES_ROOT:-}" ]; then
  WORKSPACES_ROOT="$(dirname "$REPO_TOP")/llm-gauze-workspaces"
fi
WORKSPACES_ROOT="$(cd "$EXP" && python3 -c 'import os,sys; print(os.path.abspath(os.path.expanduser(sys.argv[1])))' "$WORKSPACES_ROOT")"
# The reviewer sees its folder path, so the folder name must not reveal the experiment.
WORKSPACES="$WORKSPACES_ROOT/run-$(printf '%s' "$RUN_NAME" | python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest()[:10])')"
STATE="$EXP/state/$RUN_NAME"
INDEX="$STATE/index.json"
DESIGN_FILE="$STATE/design.txt"
PIDFILE="$STATE/run.pid"
RESULTS="$EXP/results/$RUN_NAME"
SETTINGS_FILE="$RESULTS/settings.txt"

say()  { printf '%s\n' "$*"; }
batch_running() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; }
ok()   { printf '  ok    %s\n' "$*"; }
bad()  { printf '  FAIL  %s\n' "$*"; FAILED=1; }
die()  { printf 'error: %s\n' "$*" >&2; exit 1; }
sha()  { python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest()[:16])' "$1"; }

# What the workspaces depend on. Changing any of it needs a new RUN_NAME (or build --force).
# With N_LIST the sizes are the list, so it replaces the N_MIN/N_MAX/N_STEP lines; without it
# the text is what it was before N_LIST existed, so earlier experiments still match.
# CONTEXT_FIRST adds a line only when it is on, for the same reason.
design() {
  printf 'BUG_SET=%s\n' "$BUG_SET"
  [ "$CONTEXT_FIRST" = 0 ] || printf 'CONTEXT_FIRST=%s\n' "$CONTEXT_FIRST"
  if [ -n "$N_LIST" ]; then printf 'N_LIST=%s\n' "$N_LIST"
  else printf 'N_MIN=%s\nN_MAX=%s\nN_STEP=%s\n' "$N_MIN" "$N_MAX" "$N_STEP"; fi
  printf 'CLEAN_NS=%s\nSEED=%s\nCOMMIT=%s\nBUG_SUITE=%s\n' "$CLEAN_NS" "$SEED" "$COMMIT" "$(sha "$SUITE")"
}
# The pull-request sizes to build, one per line.
sizes() {
  if [ -n "$N_LIST" ]; then printf '%s\n' $N_LIST; else seq "$N_MIN" "$N_STEP" "$N_MAX"; fi
}
# What the results depend on: the design plus the reviewer config, prompt and file order.
# ORDER=alpha (git's default order, used before ORDER existed) adds no line, so
# experiments started before ORDER existed can be resumed with ORDER=alpha.
# ORDER_KEY only matters for shuffle, so it is recorded with it.
# MODE=agentic adds no line for the same reason (it is the mode every earlier experiment used);
# OPENCODE_JSON and REVIEW_PROMPT are the hashes of the mode's own config and prompt.
settings() {
  design
  printf 'MODEL=%s\nOPENCODE_VERSION=%s\nOPENCODE_JSON=%s\nREVIEW_PROMPT=%s\n' "$MODEL" "$OPENCODE_VERSION" "$(sha "$CONFIG")" "$(sha "$PROMPT")"
  [ "$ORDER" = alpha ] || printf 'ORDER=%s\nORDER_KEY=%s\n' "$ORDER" "$ORDER_KEY"
  printf 'OUTPUT_TOKEN_MAX=%s\n' "$OUTPUT_TOKEN_MAX"
  [ "$MODE" = agentic ] || printf 'MODE=%s\n' "$MODE"
}

logged_in() {
  python3 - "$DATA/opencode/auth.json" <<'PY'
import json, sys
try:
    sys.exit(0 if "opencode" in json.load(open(sys.argv[1])) else 1)
except Exception:
    sys.exit(1)
PY
}

runner_args() {
  printf '%s\n' --workspaces "$WORKSPACES" --index "$INDEX" --results "$RESULTS" \
    --config "$CONFIG" --data-dir "$DATA" --prompt "$PROMPT" --model "$MODEL" --suite "$SUITE" \
    --opencode-version "$OPENCODE_VERSION" \
    --order "$ORDER" --order-seed "$SEED" --order-key "$ORDER_KEY" \
    --mode "$MODE" --owner-clone "$EXP" --run-name "$RUN_NAME" \
    --output-token-max "$OUTPUT_TOKEN_MAX" \
    --timeout "$TIMEOUT" --retries "$RETRIES" --pause "$PAUSE"
}

cmd_settings() {
  say "Experiment: $RUN_NAME   (settings from experiment.conf; environment variables override)"
  say ""
  say "  Design (fixed once workspaces are built)"
  say "    BUG_SET     $BUG_SET"
  case "$CONTEXT_FIRST" in
    1) say "    CONTEXT     the bugs' context files come first among the added files (CONTEXT_FIRST)" ;;
    control) say "    CONTEXT     the bugs' control files come first among the added files (CONTEXT_FIRST=control)" ;;
    *) say "    CONTEXT     context files are added wherever the seeded order puts them (CONTEXT_FIRST=0)" ;;
  esac
  if [ -n "$N_LIST" ]; then say "    N           $N_LIST  (N_LIST: files in the pull request)"
  else say "    N           $N_MIN to $N_MAX, step $N_STEP  (files in the pull request)"; fi
  say "    CLEAN_NS    ${CLEAN_NS:-none}"
  say "    SEED        $SEED"
  say "  Results (fixed at the first review)"
  if [ "$MODE" = fulldiff ]; then say "    MODE        fulldiff  (single-shot: the whole pull request in the prompt, no tools)"
  else say "    MODE        agentic  (the reviewer runs git diff and opens files itself)"; fi
  say "    ORDER       $ORDER  (file order in git diff: shuffle = new random order per review)"
  [ "$ORDER" = alpha ] || say "    ORDER_KEY   $ORDER_KEY  (same key = same orders, e.g. across models)"
  say "    OUTPUT_TOKEN_MAX  $OUTPUT_TOKEN_MAX  (most output tokens, reasoning included, per step)"
  say "  Running"
  say "    REPEATS     $REPEATS"
  say "    TIMEOUT     $TIMEOUT s"
  say "    RETRIES     $RETRIES"
  say "    PAUSE       $PAUSE s"
  say "  Reviewer (permissions and sampling: env-setup/${CONFIG##*/}; prompt: opencode-review/${PROMPT##*/})"
  say "    opencode    $OPENCODE_VERSION  (pinned)"
  say "    model       $MODEL"
  python3 - "$CONFIG" <<'PY'
import json, sys
c = json.load(open(sys.argv[1])); a = c.get("agent", {}).get("reviewer", {})
print(f"    temperature {a.get('temperature', 'model default')}")
PY
  say "  Folders"
  say "    workspaces  $WORKSPACES"
  say "    results     $RESULTS"
}

cmd_setup() {
  command -v python3 >/dev/null || die "python3 is required"
  command -v git >/dev/null || die "git is required"
  command -v opencode >/dev/null || die "OpenCode CLI not found. Install it with: curl -fsSL https://opencode.ai/install | bash -s -- --version $OPENCODE_VERSION"
  if [ ! -d "$CLEAN/.git" ]; then
    say "Cloning llm-gauze into llm-gauze-clean/ ..."
    git clone -q "$UPSTREAM" "$CLEAN"
  fi
  git -C "$CLEAN" checkout -q "$COMMIT"
  say "llm-gauze-clean is at $COMMIT"
  mkdir -p "$DATA"
  if logged_in; then
    say "OpenCode credentials found in env-setup/opencode-data."
  else
    say ""
    say "OpenCode needs your credentials. You need an OpenCode Zen API key:"
    say "  sign in at https://opencode.ai, open the console, and create an API key"
    say "  and add a balance: the model is paid per token."
    say "Choose 'OpenCode' (Zen) when asked for a provider, then paste the key."
    say ""
    if [ -t 0 ]; then
      XDG_DATA_HOME="$DATA" opencode auth login
    else
      say "Run this yourself:  XDG_DATA_HOME=\"$DATA\" opencode auth login"
      exit 1
    fi
  fi
  say ""
  say "Setup done. Next: check experiment.conf, then ./exp.sh check"
}

cmd_check() {
  FAILED=0
  say "Preflight for $RUN_NAME"
  if command -v opencode >/dev/null; then
    ver="$(opencode --version 2>/dev/null | tail -1)"
    [ "$ver" = "$OPENCODE_VERSION" ] && ok "opencode $ver (pinned version)" \
      || bad "opencode is $ver, but this study is pinned to $OPENCODE_VERSION (install it with: curl -fsSL https://opencode.ai/install | bash -s -- --version $OPENCODE_VERSION)"
  else
    bad "OpenCode CLI not installed (curl -fsSL https://opencode.ai/install | bash -s -- --version $OPENCODE_VERSION)"
  fi
  if [ -d "$CLEAN/.git" ]; then
    head="$(git -C "$CLEAN" rev-parse HEAD)"
    [ "$head" = "$COMMIT" ] && ok "llm-gauze-clean at pinned commit" \
      || bad "llm-gauze-clean is at $head, not $COMMIT (run ./exp.sh setup)"
    [ -z "$(git -C "$CLEAN" status --porcelain --untracked-files=no)" ] && ok "llm-gauze-clean unmodified" \
      || bad "llm-gauze-clean has local changes (git -C llm-gauze-clean checkout -- .)"
  else
    bad "llm-gauze-clean missing (run ./exp.sh setup)"
  fi
  [ -f "$SUITE" ] && ok "bug suite present" || bad "missing $SUITE"
  logged_in && ok "OpenCode credentials in env-setup/opencode-data" \
    || bad "not logged in (run ./exp.sh setup)"
  problems="$(cd "$SCRIPTS" && python3 -c '
import sys; from pathlib import Path; import run_reviews as rr
print("\n".join(rr.isolation_problems([Path(sys.argv[1])], "reviewer")))' "$CONFIG")"
  grep -q '"reviewer"' "$CONFIG" || problems="no reviewer agent in env-setup/${CONFIG##*/}"
  [ -z "$problems" ] && ok "reviewer is read-only and confined to its workspace" \
    || bad "reviewer isolation: $problems"
  if [ "$MODE" = fulldiff ]; then
    problems="$(cd "$SCRIPTS" && python3 -c '
import sys; from pathlib import Path; import run_reviews as rr
print("\n".join(rr.fulldiff_problems([Path(sys.argv[1])], "reviewer")))' "$CONFIG")"
    [ -z "$problems" ] && ok "fulldiff reviewer has no tools" || bad "fulldiff reviewer: $problems"
    grep -q '{{PULL_REQUEST}}' "$PROMPT" && ok "fulldiff prompt has the {{PULL_REQUEST}} placeholder" \
      || bad "opencode-review/${PROMPT##*/} has no {{PULL_REQUEST}} placeholder"
  fi
  owner="$(cd "$SCRIPTS" && python3 -c '
import json, sys; from pathlib import Path; import workspace_owner as wo
f = wo.owner_file(Path(sys.argv[1]))
if f.exists():
    o = json.loads(f.read_text())
    if (o.get("clone"), o.get("run_name")) != (sys.argv[2], sys.argv[3]):
        print("%s belongs to RUN_NAME %r of the clone at %s" % (sys.argv[1], o.get("run_name"), o.get("clone")))' "$WORKSPACES" "$EXP" "$RUN_NAME")"
  [ -z "$owner" ] && ok "workspaces folder for $RUN_NAME is not used by another clone or RUN_NAME" \
    || bad "$owner; use a different RUN_NAME or WORKSPACES_ROOT"
  probe="$WORKSPACES_ROOT"; while [ ! -e "$probe" ]; do probe="$(dirname "$probe")"; done
  if top="$(git -C "$probe" rev-parse --show-toplevel 2>/dev/null)"; then
    bad "workspaces folder $WORKSPACES_ROOT is inside the git repo $top; set WORKSPACES_ROOT outside every repo"
  else
    ok "workspaces folder $WORKSPACES_ROOT is outside every git repo"
  fi
  [ "$FAILED" = 0 ] && say "All checks passed." || { say "Fix the FAIL lines above first."; exit 1; }
}

cmd_build() {
  ( cmd_check ) >/dev/null || die "preflight failed; run ./exp.sh check"
  force=0; [ "${1:-}" = "--force" ] && force=1
  # Workspaces that have been reviewed are never deleted or rebuilt.
  [ "$force" = 1 ] && [ -n "$(ls -A "$RESULTS" 2>/dev/null)" ] && \
    die "$RUN_NAME already has results, so its workspaces stay as they are. Use a new RUN_NAME."
  batch_running && die "a batch for $RUN_NAME is running (pid $(cat "$PIDFILE")); stop it before building"
  mkdir -p "$STATE"
  # One build at a time per RUN_NAME: two would write the same workspaces and index.
  mkdir "$STATE/build.lock" 2>/dev/null || \
    die "another ./exp.sh build for $RUN_NAME is running (if not, delete $STATE/build.lock)"
  trap 'rmdir "$STATE/build.lock" 2>/dev/null || true' EXIT
  # Every clean-control size must also be a pull-request size, so each control has its buggy twin.
  for c in $CLEAN_NS; do
    sizes | grep -qx "$c" || die "CLEAN_NS has $c, which is not one of the pull-request sizes ($(sizes | tr '\n' ' '))"
  done
  if [ -f "$DESIGN_FILE" ] && [ "$(design)" != "$(cat "$DESIGN_FILE")" ]; then
    if [ "$force" = 0 ]; then
      say "The design settings differ from the ones $RUN_NAME was built with:"
      diff <(cat "$DESIGN_FILE") <(design) | sed -n 's/^</  was/p;s/^>/  now/p'
      die "use a new RUN_NAME in experiment.conf, or ./exp.sh build --force to rebuild $RUN_NAME from scratch"
    fi
    say "Rebuilding $RUN_NAME from scratch with the new design."
    rm -rf "${WORKSPACES:?}" "$INDEX"
  fi
  # Same design, but the index holds other workspaces (an earlier version of these scripts
  # named single-bug workspaces differently). Building beside them would leave both in the
  # index, and run would review both.
  stale="$(stale_workspaces)"
  if [ -n "$stale" ]; then
    [ "$force" = 1 ] || die "$RUN_NAME's index holds workspaces these settings do not build ($stale). Use a new RUN_NAME, or ./exp.sh build --force to rebuild $RUN_NAME from scratch"
    say "Rebuilding $RUN_NAME from scratch: its index held workspaces these settings do not build ($stale)."
    rm -rf "${WORKSPACES:?}" "$INDEX"
  fi
  case "$BUG_SET" in all) sel=(--set all) ;; *) sel=(--ids $BUG_SET) ;; esac
  extra=(); [ "$force" = 1 ] && extra=(--force)
  common=(--repo "$CLEAN" --suite "$SUITE" --out "$WORKSPACES" --index "$INDEX" --seed "$SEED" --tag gauze
          --owner-clone "$EXP" --run-name "$RUN_NAME" "${sel[@]}")
  case "$CONTEXT_FIRST" in 1) common+=(--context-first) ;; control) common+=(--control-first) ;; esac
  ns=(); for n in $(sizes); do ns+=("$n"); done
  python3 "$SCRIPTS/build_workspaces.py" "${common[@]}" --ns "${ns[@]}" ${extra[@]+"${extra[@]}"}
  if [ -n "$CLEAN_NS" ]; then
    python3 "$SCRIPTS/build_workspaces.py" "${common[@]}" --ns $CLEAN_NS --clean ${extra[@]+"${extra[@]}"}
  fi
  design > "$DESIGN_FILE"
  say "Workspaces for $RUN_NAME are in $WORKSPACES. Next: ./exp.sh test"
}

# Names in the index that the design settings do not build. run reviews every workspace in
# the index, so a leftover one would be reviewed along with the experiment's own.
stale_workspaces() {
  [ -f "$INDEX" ] || return 0
  python3 - "$SCRIPTS" "$INDEX" "$BUG_SET" "$CLEAN_NS" $(sizes) <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
from build_workspaces import stale_names
bug_set, clean_ns, ns = sys.argv[3], sys.argv[4].split(), sys.argv[5:]
ids = None if bug_set == "all" else bug_set.split()
index = json.load(open(sys.argv[2]))
print(" ".join(stale_names(index, "gauze", None if ids else "all", ids, list(map(int, ns)), list(map(int, clean_ns)))))
PY
}

# Refuse to add runs made with different settings to an experiment's results.
check_settings() {
  [ -f "$INDEX" ] || die "no workspaces for $RUN_NAME yet; run ./exp.sh build"
  stale="$(stale_workspaces)"
  [ -z "$stale" ] || die "$RUN_NAME's index holds workspaces these settings do not build ($stale), and they would be reviewed too. Use a new RUN_NAME, or ./exp.sh build --force if it has no results yet"
  [ "$(design)" = "$(cat "$DESIGN_FILE")" ] || \
    die "experiment.conf's design settings changed since $RUN_NAME was built; use a new RUN_NAME"
  mkdir -p "$RESULTS"
  if [ -f "$SETTINGS_FILE" ]; then
    if [ "$(settings)" != "$(cat "$SETTINGS_FILE")" ]; then
      say "These settings differ from the ones $RUN_NAME's existing results were made with:"
      diff <(cat "$SETTINGS_FILE") <(settings) | sed -n 's/^</  was/p;s/^>/  now/p'
      die "mixing them would make the results incomparable. Use a new RUN_NAME for the new settings."
    fi
  else
    settings > "$SETTINGS_FILE"
    cp "$CONF" "$RESULTS/experiment.conf.snapshot" 2>/dev/null || true
  fi
}

workspace_names() {  # $1 = all | ends
  python3 - "$INDEX" "$1" <<'PY'
import json, sys
idx = json.load(open(sys.argv[1]))
if sys.argv[2] == "ends":
    buggy = sorted((m["N"], name) for name, m in idx.items() if not m["clean"])
    names = [buggy[0][1], buggy[-1][1]] if len(buggy) > 1 else [b[1] for b in buggy]
else:
    names = sorted(idx)
print("\n".join(names))
PY
}

cmd_test() {
  batch_running && die "a batch for $RUN_NAME is running (pid $(cat "$PIDFILE")); test would write the same result files"
  check_settings
  args=(); while IFS= read -r a; do args+=("$a"); done < <(runner_args)
  names=(); while IFS= read -r a; do names+=("$a"); done < <(workspace_names ends)
  python3 "$SCRIPTS/run_reviews.py" "${args[@]}" --only "${names[@]}" --repeats 1
  say ""
  say "Test results:"
  python3 - "$RESULTS" "${names[@]}" <<'PY'
import json, sys
from pathlib import Path
good = True
for ws in sys.argv[2:]:
    f = Path(sys.argv[1]) / ws / "r1.json"
    if not f.exists():
        print(f"  FAIL  {ws}: no result"); good = False; continue
    r = json.loads(f.read_text())
    shown = r.get("bug_lines_shown") or {}
    # A pull request with a single bug can honestly get no findings; one with several can't.
    need_findings = len(r.get("bug_ids") or []) > 1
    checks = [r["status"] == "ok", bool(r["findings"]) or not need_findings,
              bool(r["files_read"]) or any(shown.values()),
              not r["leak_evidence"], not r.get("bug_line_mismatch")]
    if r.get("mode") == "fulldiff":
        # Single-shot: every bug line was in the prompt, and the reviewer used no tools.
        checks += [all(shown.values()), r.get("tool_calls") == 0]
    # Within each git diff call, the file headers must come in the order that was set.
    # (Across calls they needn't: a later per-file diff can show an earlier file.)
    want = r.get("presented_order") or []
    calls = [c for c in r.get("diff_order_calls") or [] if len(c) > 1]
    order = "not checked (no git diff output showed two or more files)"
    if r.get("mode") == "fulldiff":
        order = "in the prompt"
    if calls:
        order_ok = all(c == [f for f in want if f in c] for c in calls)
        checks.append(order_ok)
        order = "ok" if order_ok else "MISMATCH"
    good &= all(checks)
    print(f"  {'ok  ' if all(checks) else 'FAIL'}  {ws}: status={r['status']} findings={len(r['findings'])} "
          f"bug_lines_shown={sum(shown.values())}/{len(shown)} leaks={len(r['leak_evidence'])} "
          f"blocked={len(r.get('blocked_outside_attempts', []))} order={order} took {r['duration_s']:.0f}s")
print("Looks good. Next: ./exp.sh run" if good else "Something is off: look at the result files before a full run.")
PY
}

cmd_run() {
  wait_for=0; [ "${1:-}" = "--wait" ] && wait_for=1
  check_settings
  if batch_running; then
    die "a batch for $RUN_NAME is already running (pid $(cat "$PIDFILE")); see ./exp.sh status"
  fi
  args=(); while IFS= read -r a; do args+=("$a"); done < <(runner_args)
  keep_awake=(); command -v caffeinate >/dev/null && keep_awake=(caffeinate -i)
  nohup ${keep_awake[@]+"${keep_awake[@]}"} python3 "$SCRIPTS/run_reviews.py" "${args[@]}" \
    --repeats "$REPEATS" > "$RESULTS/batch.log" 2>&1 &
  pid=$!
  echo "$pid" > "$PIDFILE"
  say "Batch for $RUN_NAME started (pid $pid). Log: results/$RUN_NAME/batch.log"
  if [ "$wait_for" = 0 ]; then
    say "Check progress with ./exp.sh status. Keep the computer awake and online."
    return 0
  fi
  # --wait: stay in the foreground until the batch ends, so a loop can run batches one after
  # another (e.g. one bug at a time). Ctrl-C stops the batch; ./exp.sh run resumes it.
  trap 'kill "$pid" 2>/dev/null' INT TERM
  rc=0; wait "$pid" || rc=$?
  trap - INT TERM
  rm -f "$PIDFILE"
  tail -n 1 "$RESULTS/batch.log" 2>/dev/null || true
  [ "$rc" = 0 ] || die "the batch for $RUN_NAME ended with exit code $rc; see results/$RUN_NAME/batch.log"
}

cmd_status() {
  if batch_running; then
    say "Batch for $RUN_NAME running (pid $(cat "$PIDFILE"))."
  else
    say "No batch running for $RUN_NAME."
  fi
  if [ -f "$INDEX" ]; then
    total=$(( $(workspace_names all | wc -l) * REPEATS ))
    n_ok="$(grep -l '"status": "ok"' "$RESULTS"/*/r*.json 2>/dev/null | wc -l | tr -d ' ')"
    say "Finished reviews: $n_ok of $total"
  fi
  [ -f "$RESULTS/batch.log" ] && { say "--- last lines of batch.log ---"; tail -n 15 "$RESULTS/batch.log"; }
  return 0
}

cmd_stop() {
  if batch_running; then
    kill "$(cat "$PIDFILE")" && say "Stopped. Run ./exp.sh run to resume."
  else
    say "No batch running for $RUN_NAME."
  fi
  rm -f "$PIDFILE"
}

cmd_where() {
  [ -f "$INDEX" ] || die "no workspaces for $RUN_NAME yet; run ./exp.sh build"
  python3 - "$INDEX" "$WORKSPACES" "${1:-}" <<'PY'
import json, sys
idx, root, want = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3]
for name in sorted(idx):
    if not want or name == want:
        print(f"{name:24} {root}/{idx[name].get('dir', name)}")
if want and want not in idx:
    sys.exit(f"no workspace named {want}; run ./exp.sh where to list them")
PY
}

cmd_score() {
  out=""; dirs=()
  while [ $# -gt 0 ]; do   # --out may come before or after the folders
    case "$1" in
      --out) [ $# -ge 2 ] || die "--out needs a folder"; out="$2"; shift 2 ;;
      -*)    die "score: unknown option $1 (usage: ./exp.sh score [--out dir] [results-dir ...])" ;;
      *)     dirs+=("$1"); shift ;;
    esac
  done
  [ ${#dirs[@]} -eq 0 ] && dirs=("$RESULTS")
  for d in "${dirs[@]}"; do
    [ -e "$d" ] || die "score: no such results folder: $d"
  done
  # One experiment's tables go in its own results folder. Tables over several experiments go in
  # scores/ (or --out): written into the first folder named, they would replace that experiment's
  # own tables, and with results/* the first folder is whichever sorts first.
  if [ -z "$out" ]; then
    if [ ${#dirs[@]} -eq 1 ]; then out="${dirs[0]}"; else out="$EXP/scores"; fi
  fi
  mkdir -p "$out"
  # Rulings a person made on the findings listed for a check by hand (hand_rulings.json, if
  # there is one) are applied; the tables keep the script's own verdict in detected_auto.
  # HAND_RULINGS names another rulings file; HAND_RULINGS=none scores without any.
  rulings=()
  if [ "${HAND_RULINGS:-}" = none ]; then
    :
  elif [ -n "${HAND_RULINGS:-}" ]; then
    [ -f "$HAND_RULINGS" ] || die "HAND_RULINGS=$HAND_RULINGS: no such file (HAND_RULINGS=none scores without rulings)"
    rulings=(--rulings "$HAND_RULINGS")
  elif [ -f "$EXP/hand_rulings.json" ]; then
    rulings=(--rulings "$EXP/hand_rulings.json")
  fi
  python3 "$SCRIPTS/score.py" "$SUITE" "$SCRIPTS/known_issues.json" "${dirs[@]}" \
    --csv "$out/scores.csv" --bug-csv "$out/bug_scores.csv" \
    --findings-csv "$out/findings.csv" ${rulings[@]+"${rulings[@]}"}
}

case "${1:-help}" in
  setup)    cmd_setup ;;
  settings) cmd_settings ;;
  check)    cmd_check ;;
  build)    shift; cmd_build "$@" ;;
  test)     cmd_test ;;
  run)      shift; cmd_run "$@" ;;
  status)   cmd_status ;;
  stop)     cmd_stop ;;
  score)    shift; cmd_score "$@" ;;
  where)    shift; cmd_where "$@" ;;
  *)        sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
