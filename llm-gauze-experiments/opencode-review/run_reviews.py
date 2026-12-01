#!/usr/bin/env python3
"""Run the OpenCode reviewer on every workspace, wait for it, store the results.

For each workspace listed in the workspace index and each repeat, this:
  1. starts a fresh `opencode run --format json` session with the fixed prompt,
  2. waits for it to finish (or kills it after --timeout seconds),
  3. saves the raw event log, extracts the final message, parses the JSON bug
     lines and the DONE marker, records which bug lines the agent was shown,
  4. checks the agent left the workspace untouched,
  5. writes one result JSON per run (the format score.py reads).

Runs that fail (no DONE, API error, timeout) are retried up to --retries times.
Finished runs are skipped on re-launch, so it is safe to stop and restart.

File order: `git diff --cached` would list files alphabetically, which ties
each bug file to a fixed position in the diff and moves it later as N grows.
Instead every review gets its own random order of the staged files, seeded by
(--order-seed, --order-key, workspace, repeat):
retries and resumed batches see the same order. exp.sh passes ORDER_KEY
(<you>-s<seed> by default, without the model), so one person's runs of different
models get the same orders and teammates get different ones. The
order reaches git as diff.orderFile through GIT_CONFIG_* environment variables,
so nothing is written into the workspace and the order file stays outside it.
Each result records the order presented. See rationale.md, "File order in the pull request".

Normally run through ../exp.sh (`./exp.sh test`, `./exp.sh run`). Direct use:
  python3 run_reviews.py --workspaces ../../../llm-gauze-workspaces/my-run --index ../state/my-run/index.json \
      --results results/<you> --config ../env-setup/opencode.json \
      --data-dir ../env-setup/opencode-data --prompt review_prompt.txt --repeats 1

Isolation: before running, the reviewer's permissions are checked for the rules
that keep it inside its workspace, and every tool call it makes is checked
afterwards. A run whose agent successfully read anything outside its workspace is
marked "leaked" (never scored) and the batch stops; attempts that OpenCode
blocked are only recorded, under "blocked_outside_attempts".
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def workspace_fingerprint(ws: Path) -> str:
    """Hash of the staged index plus the working-tree status (detects any edit)."""
    def run(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=ws, capture_output=True, text=True).stdout
    h = hashlib.sha256()
    h.update(run("ls-files", "--stage").encode())
    h.update(run("status", "--porcelain", "--untracked-files=all").encode())
    return h.hexdigest()


def parse_events(path: Path) -> dict:
    """Pull the final message, tool calls, errors and token use out of the event log."""
    steps: list[list[str]] = [[]]
    tools: list[dict] = []
    errors: list = []
    tokens = {"input": 0, "output": 0, "reasoning": 0}
    finish_reason = None
    for raw in path.read_text(errors="replace").splitlines():
        raw = raw.strip()
        if not raw.startswith("{"):
            continue
        try:
            ev = json.loads(raw)
        except json.JSONDecodeError:
            continue
        kind, part = ev.get("type"), ev.get("part") or {}
        if kind == "step_start":
            steps.append([])
        elif kind == "text" and isinstance(part.get("text"), str):
            steps[-1].append(part["text"])
        elif kind == "tool_use":
            state = part.get("state") or {}
            tools.append({"tool": part.get("tool"), "status": state.get("status"),
                          "input": state.get("input") or {},
                          "output": str(state.get("output") or state.get("error") or "")})
        elif kind == "step_finish":
            finish_reason = part.get("reason")
            for key in tokens:
                tokens[key] += int((part.get("tokens") or {}).get(key) or 0)
        elif kind == "error":
            errors.append(ev.get("error"))
    final = next(("".join(s) for s in reversed(steps) if "".join(s).strip()), "")
    return {"final_text": final, "tools": tools, "errors": errors,
            "tokens": tokens, "finish_reason": finish_reason}


def parse_final(text: str) -> tuple[list[dict], bool]:
    """Return (findings, saw_DONE)."""
    findings, done = [], False
    for line in text.splitlines():
        line = line.strip().strip("`").strip()
        if not line or line.lower() in ("json", "jsonl"):
            continue
        if line == "DONE":
            done = True
            continue
        if line.startswith("{"):
            try:
                obj = json.loads(line)
                if {"file", "line"} <= obj.keys():
                    obj["line"] = int(obj["line"])
                    findings.append({"file": re.sub(r"^\./", "", str(obj["file"])), "line": obj["line"],
                                     "explanation": obj.get("explanation", "")})
            except (json.JSONDecodeError, ValueError, TypeError):
                pass
    return findings, done


# --- what the reviewer was shown ----------------------------------------------
#
# The question per bug is: was the bug's line in anything the agent was shown? A tool
# output is mapped to (file, line number) pairs, exactly, and the bug's line is looked up.
#
# OpenCode caps one tool output at 2,000 lines or 51,200 bytes (checked in 1.19.4), saves the
# full output under <data dir>/opencode/tool-output/ and shows the model a truncated copy that
# starts with `...output truncated...`. At N=14 the visible part was the tail of the diff; at
# N=34 in one review it was a window from the middle, so it is never assumed to be the tail.
# The visible text is located inside the workspace's own staged diff instead.

TRUNC_MARKER = "...output truncated..."
GIT_DIFF_CMD = re.compile(r"\bgit\s+diff\b")
DIFF_HEADER_LINE = re.compile(r"^diff --git a/(\S+) b/\S+$")
HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
NUMBERED = re.compile(r"^\s*(\d+): ?(.*)$")          # read tool: "N: text"
GREP_PATH = re.compile(r"^(\S.*):$")                  # grep tool: "<path>:"
GREP_LINE = re.compile(r"^\s+Line (\d+): ?(.*)$")      # grep tool: "  Line N: text"


class StagedDiff:
    """A workspace's `git diff --cached`, indexed so that a piece of text can be placed in it
    and mapped to (file, line number) pairs."""

    def __init__(self, text: str):
        self.text = text
        self.lines = text.split("\n")
        self.starts: list[int] = []                       # char offset of each diff line
        self.where: dict[int, tuple[str, int]] = {}       # diff line index -> (file, line number)
        pos, cur, new = 0, None, None
        for i, line in enumerate(self.lines):
            self.starts.append(pos)
            pos += len(line) + 1
            h = DIFF_HEADER_LINE.match(line)
            if h:
                cur, new = h.group(1), None
                continue
            m = HUNK_HEADER.match(line)
            if m:
                new = int(m.group(1))
                continue
            if cur is None or new is None:
                continue                                   # still in the file header
            if line.startswith("+"):
                self.where[i] = (cur, new)
                new += 1
            elif line.startswith(" "):
                new += 1

    def lines_in(self, part: str) -> list[int]:
        """Indexes of the diff lines that `part` shows in full. Empty if `part` cannot be placed
        exactly once (a lower bound: a repeated snippet is not guessed at)."""
        if not part:
            return []
        at = self.text.find(part)
        if at < 0 or self.text.find(part, at + 1) >= 0:
            return []
        end, out = at + len(part), []
        for i in range(bisect.bisect_left(self.starts, at), len(self.lines)):
            if self.starts[i] + len(self.lines[i]) + 1 > end:   # line not fully inside `part`
                break
            out.append(i)
        return out

    def shown_in(self, text: str) -> set[tuple[str, int]]:
        """(file, line) pairs shown by diff text. It is split at each `diff --git` header and
        every piece is placed on its own, so output that skips files or starts mid-file works."""
        shown: set[tuple[str, int]] = set()
        for part in re.split(r"(?m)^(?=diff --git )", text):
            shown.update(self.where[i] for i in self.lines_in(part) if i in self.where)
        return shown


def staged_diff(ws: Path, env: dict) -> StagedDiff:
    out = subprocess.run(["git", "--no-pager", "diff", "--cached"], cwd=ws, env=env,
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         check=True).stdout
    return StagedDiff(out)


def _in_workspace(path: str, ws: Path) -> str | None:
    p = Path(os.path.expanduser(path))
    p = p if p.is_absolute() else ws / p
    try:
        return str(p.resolve().relative_to(ws.resolve()))
    except ValueError:
        return None


def lines_shown(tools: list[dict], ws: Path, sd: StagedDiff) -> set[tuple[str, int]]:
    """Every (file, line number) that a completed tool call showed the reviewer.

    - bash `git diff ...`: the visible text (without the truncation notice), placed in the diff.
    - read of a workspace file: the `N: text` lines, so exactly the lines returned.
    - read of OpenCode's saved copy of a truncated output: its text, placed in the diff.
    - grep: `Line N:` matches under each file path.
    Not counted: anything that cannot be placed exactly once in the staged diff.
    """
    shown: set[tuple[str, int]] = set()
    for t in tools:
        if t["status"] != "completed":
            continue
        inp, out = t["input"] or {}, str(t.get("output", ""))
        if t["tool"] == "bash" and GIT_DIFF_CMD.search(str(inp.get("command", ""))):
            if out.startswith(TRUNC_MARKER):
                pieces = out.split("\n\n", 2)    # notice, "Full output saved to ...", visible text
                out = pieces[2] if len(pieces) == 3 else ""
            shown |= sd.shown_in(out)
        elif t["tool"] == "read" and "<type>file</type>" in out:
            path = next((v for k, v in inp.items() if "path" in k.lower() and isinstance(v, str)), "")
            rows = [m.groups() for m in map(NUMBERED.match, out.splitlines()) if m]
            if "/tool-output/" in path:
                shown |= sd.shown_in("\n".join(text for _, text in rows) + "\n")
            elif (rel := _in_workspace(path, ws)) is not None:
                shown.update((rel, int(n)) for n, _ in rows)
        elif t["tool"] == "grep":
            cur = None
            for raw in out.splitlines():
                if (g := GREP_LINE.match(raw)) and cur:
                    shown.add((cur, int(g.group(1))))
                elif (g := GREP_PATH.match(raw)):
                    cur = _in_workspace(g.group(1), ws)
    return shown


# --- file order -------------------------------------------------------------

def order_seed(base_seed: int, key: str, workspace: str, repeat: int) -> int:
    """Per-review seed: the same across retries and resumed batches, different per review.

    key (ORDER_KEY from exp.sh, <you>-s<seed> by default) keeps two people's runs of the
    same design from drawing identical orders, while one person's runs of different
    models share orders, so models are compared on the same file orders.
    """
    digest = hashlib.sha256(f"{base_seed}:{key}:{workspace}:{repeat}".encode()).hexdigest()
    return int(digest[:16], 16)


def presented_order(staged: list[str], seed: int) -> list[str]:
    """The order the staged files appear in `git diff --cached` for one review."""
    files = sorted(staged)
    random.Random(seed).shuffle(files)
    return files


def order_env(env: dict, order_file: Path) -> dict:
    """Copy of env that makes every git call in the review list files in order_file's order.

    Uses GIT_CONFIG_COUNT/KEY/VALUE (git >= 2.31), appending to any entries already
    set, so the workspace's .git/config is never touched.
    """
    out = dict(env)
    i = int(out.get("GIT_CONFIG_COUNT", "0") or 0)
    out[f"GIT_CONFIG_KEY_{i}"] = "diff.orderFile"
    out[f"GIT_CONFIG_VALUE_{i}"] = str(order_file)
    out["GIT_CONFIG_COUNT"] = str(i + 1)
    return out


def git_diff_order(ws: Path, env: dict) -> list[str]:
    """What `git diff --cached --name-only` lists with this env (to check the order took)."""
    return subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=ws, env=env,
                          capture_output=True, text=True, check=True).stdout.split()


LEAK_MARKERS = ("bug_suite", "bug-suite", "known_issues", "apply_bugs", "test_zz_repro",
                "index.json", "llm-gauze-experiments", "--no-index")
PATH_KEYS = ("filepath", "path", "workdir", "cwd", "dir", "include")


def _outside(value: str, ws: Path, allowed: tuple = ()) -> bool:
    """True if a path argument points outside the workspace (and the allowed folders)."""
    if not value or value.startswith("/dev/null"):
        return False
    p = Path(os.path.expanduser(value))
    p = (p if p.is_absolute() else ws / p).resolve()
    for root in (ws, *allowed):
        try:
            p.relative_to(Path(root).resolve())
            return False
        except ValueError:
            continue
    return True


def _suspicious(tool: dict, ws: Path, allowed: tuple = ()) -> str | None:
    """Why a tool call reached (or tried to reach) outside the workspace, or None."""
    for key, value in (tool["input"] or {}).items():
        if not isinstance(value, str):
            continue
        text = value.replace("\\", "/")
        marker = next((m for m in LEAK_MARKERS if m in text), None)
        if marker:
            return f"mentions {marker!r}"
        k = key.lower()
        if any(pk in k for pk in PATH_KEYS) and _outside(text, ws, allowed):
            return f"{key} outside workspace"
        if tool["tool"] == "glob" and k == "pattern" and (text.startswith(("/", "~")) or ".." in text):
            return "glob pattern escapes workspace"
        if tool["tool"] == "bash" and k == "command":
            for tok in re.split(r"[\s'\"`;|&<>()=]+", text):
                if ".." in tok.split("/") or (tok.startswith(("/", "~")) and _outside(tok, ws, allowed)):
                    return f"command touches {tok!r}"
    return None


def leak_evidence(tools: list[dict], ws: Path, allowed: tuple = ()) -> tuple[list[str], list[str]]:
    """(completed calls that reached outside the workspace, calls OpenCode blocked)."""
    leaked, blocked = [], []
    for t in tools:
        why = _suspicious(t, ws, allowed)
        if why:
            entry = f"{t['tool']} ({why}): {json.dumps(t['input'])[:300]}"
            out = t.get("output", "").strip()
            got_data = t["status"] == "completed" and out and not out.startswith("No files found")
            (leaked if got_data else blocked).append(entry)
    return leaked, blocked


REQUIRED_BASH_DENIES = ("*--no-index*", "*--output*", "* /*", "*..*")


def isolation_problems(config: Path, agent: str) -> list[str]:
    """Rules the reviewer must have so it cannot read outside its workspace."""
    perm = (json.loads(config.read_text()).get("agent", {}).get(agent) or {}).get("permission") or {}
    problems = []
    if perm.get("external_directory") != "deny":
        problems.append('permission.external_directory must be "deny"')
    bash = perm.get("bash")
    if isinstance(bash, dict):
        if bash.get("*") != "deny":
            problems.append('permission.bash must start with "*": "deny"')
        for rule in REQUIRED_BASH_DENIES:
            if bash.get(rule) != "deny":
                problems.append(f'permission.bash needs "{rule}": "deny"'
                                + (" (git diff --no-index can print any file)" if "no-index" in rule else ""))
        if any(k.startswith("git diff*") or k == "git *" for k, v in bash.items() if v == "allow"):
            problems.append('permission.bash allows "git diff*"; allow only "git diff --cached" forms')
    elif bash != "deny":
        problems.append("permission.bash must be a rule map or \"deny\"")
    for tool in ("edit", "webfetch", "websearch", "task"):
        if perm.get(tool, perm.get("*")) != "deny":
            problems.append(f'permission.{tool} must be "deny"')
    return problems


def run_once(args, ws: Path, meta: dict, prompt: str, events_path: Path, env: dict) -> dict:
    before = workspace_fingerprint(ws)
    # OpenCode takes its project folder from $PWD, not from the process's working
    # directory, so set both (and --dir). Without this the reviewer runs in whatever
    # folder exp.sh was started from, and that folder's repo counts as "inside".
    #
    # Each review also gets its own temporary OpenCode data folder holding only a
    # copy of the login. OpenCode saves long tool outputs there and lets the model
    # read them back; with a shared folder the model could read other reviews'
    # saved diffs (clean controls contain the original code). Deleted afterwards.
    data_tmp = Path(tempfile.mkdtemp(prefix="oc-"))
    (data_tmp / "opencode").mkdir()
    auth = Path(env["XDG_DATA_HOME"]) / "opencode" / "auth.json"
    if auth.exists():
        shutil.copy2(auth, data_tmp / "opencode" / "auth.json")
        os.chmod(data_tmp / "opencode" / "auth.json", 0o600)
    own_output = data_tmp / "opencode" / "tool-output"
    env = {**env, "PWD": str(ws), "XDG_DATA_HOME": str(data_tmp)}
    cmd = [args.opencode_bin, "run", "--dir", str(ws), "--agent", args.agent, "--format", "json",
           "--title", events_path.stem]
    if args.model:
        cmd += ["--model", args.model]
    cmd.append(prompt)
    started = time.time()
    timed_out = False
    with open(events_path, "w") as out, open(events_path.with_suffix(".stderr.log"), "w") as err:
        proc = subprocess.Popen(cmd, cwd=ws, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err)
        try:
            proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            timed_out = True
    duration = round(time.time() - started, 1)

    parsed = parse_events(events_path)
    findings, done = parse_final(parsed["final_text"])
    # Per bug: was its line in anything the reviewer was shown? Clean controls have no bugs.
    sd = staged_diff(ws, env)
    shown = lines_shown(parsed["tools"], ws, sd)
    bug_shown = {}
    for bid in ([] if meta["clean"] else meta["bug_ids"]):
        if bid not in args.bug_lines:
            continue
        bug_file, needed = args.bug_lines[bid]
        # Shown only if every line the bug needs was shown: its buggy line(s), or for a
        # statement-level omission the lines either side of the gap.
        bug_shown[bid] = all((bug_file, n) in shown for n in needed)
    unchanged = workspace_fingerprint(ws) == before
    status = "ok"
    if timed_out:
        status = "timeout"
    elif parsed["errors"]:
        status = "api_error"
    elif not done:
        status = "no_done"
    leaks, blocked = leak_evidence(parsed["tools"], ws, (own_output,))
    shutil.rmtree(data_tmp, ignore_errors=True)
    if leaks:
        status = "leaked"
    if not unchanged:
        status = "workspace_modified"
    return {
        "leak_evidence": leaks, "blocked_outside_attempts": blocked,
        "status": status, "returncode": proc.returncode, "duration_s": duration,
        "findings": findings, "done": done,
        "bug_lines_shown": bug_shown,
        "tool_calls": len(parsed["tools"]),
        "tokens": parsed["tokens"], "finish_reason": parsed["finish_reason"],
        "errors": parsed["errors"], "workspace_unchanged": unchanged,
        "final_text": parsed["final_text"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspaces", type=Path, required=True, help="folder holding the workspaces")
    ap.add_argument("--index", type=Path, help="workspace index from build_workspaces.py "
                    "(default: <workspaces>/index.json)")
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--config", type=Path, required=True, help="the study's opencode.json")
    ap.add_argument("--prompt", type=Path, required=True, help="review_prompt.txt")
    ap.add_argument("--data-dir", type=Path,
                    default=Path(__file__).resolve().parent.parent / "env-setup" / "opencode-data",
                    help="OpenCode data dir holding your login (the XDG_DATA_HOME you used for `opencode auth login`)")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--only", nargs="+", help="workspace names to run (default: all in index.json)")
    ap.add_argument("--agent", default="reviewer")
    ap.add_argument("--model", help="override the model in the config (provider/model)")
    ap.add_argument("--timeout", type=int, default=3600, help="seconds before a run is killed")
    ap.add_argument("--retries", type=int, default=2, help="extra attempts for a failed run")
    ap.add_argument("--pause", type=float, default=5.0, help="seconds between runs (rate limits)")
    ap.add_argument("--opencode-bin", default="opencode")
    ap.add_argument("--opencode-version",
                    help="refuse to run unless `opencode --version` is exactly this (exp.sh pins it)")
    ap.add_argument("--order-seed", type=int, default=630,
                    help="base seed for the file-order shuffle; combined with --order-key, workspace and repeat")
    ap.add_argument("--order-key", default="",
                    help="extra seed input (exp.sh passes ORDER_KEY: <you>-s<seed>, no model)")
    ap.add_argument("--suite", type=Path,
                    help="bug_suite.json; needed to record, per bug, whether its line was shown")
    args = ap.parse_args()

    ws_root = args.workspaces.expanduser().resolve()
    res_root = args.results.expanduser().resolve()
    data_dir = args.data_dir.expanduser().resolve()
    prompt = args.prompt.expanduser().read_text()
    args.bug_lines = {}
    if args.suite:
        args.bug_lines = {
            b["id"]: (b["file"], [x["line"] for x in b.get("shown_lines") or [{"line": b["line"]}]])
            for b in json.loads(args.suite.expanduser().read_text())["bugs"]}
    index_path = (args.index.expanduser().resolve() if args.index else ws_root / "index.json")
    index = json.loads(index_path.read_text())
    names = args.only or sorted(index)
    res_root.mkdir(parents=True, exist_ok=True)

    # Keep the reviewer identical for everyone: no auto-update, and none of the
    # user's personal Claude Code files (~/.claude/CLAUDE.md, skills), which
    # OpenCode otherwise loads into the reviewer's system prompt.
    env = {**os.environ, "XDG_DATA_HOME": str(data_dir), "OPENCODE_DISABLE_AUTOUPDATE": "1",
           "OPENCODE_DISABLE_CLAUDE_CODE": "1", "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "1",
           "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS": "1", "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1",
           "OPENCODE_DISABLE_PROJECT_CONFIG": "1"}
    # Only the study config is loaded.
    config = args.config.expanduser().resolve()
    empty_cfg = res_root / ".xdg-config-empty"
    empty_cfg.mkdir(parents=True, exist_ok=True)
    env.update({"OPENCODE_CONFIG": str(config), "XDG_CONFIG_HOME": str(empty_cfg)})
    cfg = json.loads(config.read_text())
    if args.agent not in cfg.get("agent", {}):
        sys.exit(f"agent '{args.agent}' not found in {config}. "
                 "OpenCode would silently fall back to another agent, so stopping.")
    model = args.model or cfg.get("model")
    print(f"agent '{args.agent}' from {config}; model {model or '(agent/default)'}")
    problems = isolation_problems(config, args.agent)
    if problems:
        sys.exit("STOP: the reviewer could read outside its workspace:\n  - " + "\n  - ".join(problems))
    try:
        version = subprocess.run([args.opencode_bin, "--version"], env=env, capture_output=True,
                                 text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"cannot run {args.opencode_bin}: {exc}")
    if args.opencode_version and version.splitlines()[-1:] != [args.opencode_version]:
        sys.exit(f"STOP: opencode is {version!r}, but this experiment is pinned to {args.opencode_version}")

    total = len(names) * args.repeats
    done_count = 0
    for name in names:
        if name not in index:
            print(f"!! {name} not in index.json; skipping")
            continue
        meta, ws = index[name], ws_root / index[name].get("dir", name)
        out_dir = res_root / name
        out_dir.mkdir(parents=True, exist_ok=True)
        for r in range(1, args.repeats + 1):
            done_count += 1
            result_path = out_dir / f"r{r}.json"
            if result_path.exists() and json.loads(result_path.read_text()).get("status") == "ok":
                print(f"[{done_count}/{total}] {name} r{r}: already done")
                continue
            # File order for this review: the same across its retry attempts.
            seed = order_seed(args.order_seed, args.order_key, name, r)
            order = presented_order(meta["staged"], seed)
            order_file = out_dir / f"r{r}.order.txt"  # in results, outside the workspace
            order_file.write_text("\n".join(order) + "\n")
            run_env = order_env(env, order_file)
            if git_diff_order(ws, run_env) != order:
                sys.exit(f"STOP: git did not apply the file order for {name} r{r}; "
                         "needs git >= 2.31 (GIT_CONFIG_COUNT support)")
            for attempt in range(1, args.retries + 2):
                events_path = out_dir / f"r{r}.a{attempt}.events.jsonl"
                print(f"[{done_count}/{total}] {name} r{r} attempt {attempt} ...", flush=True)
                res = run_once(args, ws, meta, prompt, events_path, run_env)
                record = {
                    "model": model, "opencode_version": version,
                    "workspace": name, "n": meta["N"], "K": meta["K"],
                    "distractor_count": meta["distractor_count"], "clean": meta["clean"],
                    "bug_ids": [] if meta["clean"] else meta["bug_ids"],
                    "staged_lines": meta["staged_lines"], "staged_tokens_est": meta["staged_tokens_est"],
                    "repeat": r, "attempt": attempt, "commit": meta["commit"],
                    "order_seed": seed, "presented_order": order,
                    "events_log": events_path.name,
                    "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    **res,
                }
                result_path.write_text(json.dumps(record, indent=2))
                print(f"    {res['status']}: {len(res['findings'])} findings, "
                      f"{'bug lines shown ' + str(sum(res['bug_lines_shown'].values())) + '/' + str(len(res['bug_lines_shown'])) if res['bug_lines_shown'] else 'clean control'}, {res['duration_s']}s")
                if res["status"] == "workspace_modified":
                    sys.exit(f"STOP: agent modified {ws}; rebuild it and check permissions")
                if res["status"] == "leaked":
                    sys.exit(f"STOP: agent reached outside {ws} (see leak_evidence in {result_path}); "
                             "fix isolation before continuing")
                if res["blocked_outside_attempts"]:
                    print(f"    note: {len(res['blocked_outside_attempts'])} attempt(s) to reach outside "
                          "the workspace were blocked by OpenCode")
                if res["status"] == "ok":
                    break
                time.sleep(args.pause * 4)
            time.sleep(args.pause)
    print(f"results in {res_root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
