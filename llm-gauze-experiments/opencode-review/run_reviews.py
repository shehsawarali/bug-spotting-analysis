#!/usr/bin/env python3
"""Run the OpenCode reviewer on every workspace, wait for it, store the results.

For each workspace listed in the workspace index and each repeat, this:
  1. starts a fresh `opencode run --format json` session with the fixed prompt,
  2. waits for it to finish (or kills it after --timeout seconds),
  3. saves the raw event log, extracts the final message, parses the JSON bug
     lines and the DONE marker, records which files the agent opened,
  4. checks the agent left the workspace untouched,
  5. writes one result JSON per run (the format score.py reads).

Runs that fail (no DONE, API error, timeout) are retried up to --retries times.
Finished runs are skipped on re-launch, so it is safe to stop and restart.

Normally run through ../exp.sh (`./exp.sh test`, `./exp.sh run`). Direct use:
  python3 run_reviews.py --workspaces ../../../llm-gauze-workspaces/my-run --index ../state/my-run/index.json \
      --results results/<you> --config ../env-setup/opencode.json \
      --data-dir ../env-setup/opencode-data --prompt review_prompt.txt --repeats 5

Isolation: before running, the reviewer's permissions are checked for the rules
that keep it inside its workspace, and every tool call it makes is checked
afterwards. A run whose agent successfully read anything outside its workspace is
marked "leaked" (never scored) and the batch stops; attempts that OpenCode
blocked are only recorded, under "blocked_outside_attempts".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def _load_jsonc(path: Path) -> dict:
    """Read opencode.json / .jsonc (strips // and /* */ comments and trailing commas)."""
    text = path.read_text()
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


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


def parse_final(text: str) -> tuple[list[dict], bool, int]:
    """Return (findings, saw_DONE, count of non-conforming lines)."""
    findings, done, junk = [], False, 0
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
                    continue
            except (json.JSONDecodeError, ValueError, TypeError):
                pass
        junk += 1
    return findings, done, junk


def files_read(tools: list[dict], ws: Path) -> list[str]:
    """Files the reviewer opened with the read tool, relative to the workspace."""
    seen = []
    for t in tools:
        if t["tool"] != "read" or t["status"] != "completed":
            continue
        inp = t["input"]
        p = next((v for k, v in inp.items() if "path" in k.lower() and isinstance(v, str)), None)
        if not p:
            continue
        path = Path(os.path.expanduser(p))
        path = path if path.is_absolute() else ws / path
        try:
            p = str(path.resolve().relative_to(ws.resolve()))
        except ValueError:
            pass
        if p not in seen:
            seen.append(p)
    return seen


DIFF_HEADER = re.compile(r"^diff --git a/(\S+) b/", re.M)


def files_in_diffs(tools: list[dict]) -> tuple[list[str], bool]:
    """Files whose diff the reviewer actually received from git diff, and whether
    OpenCode truncated any diff output.

    OpenCode caps one tool output at 2,000 lines or 51,200 bytes (checked in 1.19.4),
    saves the full output under <data dir>/opencode/tool-output/ and shows the model a
    truncated copy with `...output truncated...` at the top. At N=14 the visible part
    was the tail of the diff; at N=34 in one review it was a window from the middle, so
    do not assume it is always the tail. Files the agent then reads from the saved
    output are counted by files_in_saved_output()."""
    seen, truncated = [], False
    for t in tools:
        if t["tool"] != "bash" or t["status"] != "completed":
            continue
        if not str((t["input"] or {}).get("command", "")).startswith("git diff"):
            continue
        out = t.get("output", "")
        truncated |= "output truncated" in out
        for f in DIFF_HEADER.findall(out):
            if f not in seen:
                seen.append(f)
    return seen, truncated


SAVED_LINE = re.compile(r"^\s*(\d+): ?(.*)$")
SAVED_HEADER = re.compile(r"^diff --git a/(\S+) b/")


def files_in_saved_output(tools: list[dict]) -> list[str]:
    """Files whose diff the reviewer read from OpenCode's saved copy of a truncated output.

    When `git diff` output is truncated, the agent can open the full output with the read
    tool (a file under .../tool-output/). The read tool returns lines as `N: text`, about
    50 KB at a time. A file counts as seen once at least one real hunk line of it (a `+`,
    `-` or context line, not a header line) was shown. The file a line belongs to is the last
    `diff --git` header seen earlier in the same saved file, across reads, so a read that
    starts mid-file still counts if an earlier read showed that file's header. A read that
    starts mid-file with no earlier header cannot be attributed, so this is a lower bound.
    Grep results on the saved file show snippets, not whole files, and are not counted.
    """
    seen: list[str] = []
    current: dict[str, str] = {}  # saved file path -> file whose diff the last shown line was in
    for t in tools:
        if t["tool"] != "read" or t["status"] != "completed":
            continue
        inp = t["input"] or {}
        p = next((v for k, v in inp.items() if "path" in k.lower() and isinstance(v, str)), "")
        if "/tool-output/" not in p:
            continue
        for raw in str(t.get("output", "")).splitlines():
            m = SAVED_LINE.match(raw)
            if not m:
                continue
            text = m.group(2)
            h = SAVED_HEADER.match(text)
            if h:
                current[p] = h.group(1)
                continue
            f = current.get(p)
            if f and f not in seen and text[:1] in ("+", "-", " ") and not text.startswith(("+++", "---")):
                seen.append(f)
    return seen


LEAK_MARKERS = ("bug_suite", "bug-suite", "known_issues", "apply_bugs", "test_zz_repro",
                "index.json", "llm-gauze-experiments", "--no-index", "config_snapshot")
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


WHOLE_DIFF = re.compile(r"^git diff --(cached|staged)( --(stat|name-only|name-status))*\s*$")


def wrong_workspace(tools: list[dict]) -> list[str]:
    """Signs the reviewer was not running in its workspace.

    Every workspace has a non-empty staged diff, so a plain `git diff --cached`
    that comes back empty, or a `git status` showing a remote branch or unstaged
    changes, means OpenCode was pointed at some other repository.
    """
    hits = []
    for t in tools:
        if t["tool"] != "bash" or t["status"] != "completed":
            continue
        cmd = str((t["input"] or {}).get("command", "")).strip()
        out = t.get("output", "").strip()
        if WHOLE_DIFF.match(cmd) and out in ("", "(no output)"):
            hits.append(f"{cmd!r} returned nothing")
        if cmd.startswith("git status") and ("origin/" in out or "not staged for commit" in out):
            hits.append(f"{cmd!r} shows another repository: {out[:120]!r}")
    return hits


REQUIRED_BASH_DENIES = ("*--no-index*", "*--output*", "* /*", "*..*")


def isolation_problems(config_files: list[Path], agent: str) -> list[str]:
    """Rules the reviewer must have so it cannot read outside its workspace."""
    perm = {}
    for p in config_files:
        perm = (_load_jsonc(p).get("agent", {}).get(agent, {}) or {}).get("permission", perm) or perm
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
    if args.variant:
        cmd += ["--variant", args.variant]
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
    findings, done, junk = parse_final(parsed["final_text"])
    read = files_read(parsed["tools"], ws)
    in_diff, diff_truncated = files_in_diffs(parsed["tools"])
    in_saved = files_in_saved_output(parsed["tools"])
    seen = read + [f for f in in_diff + in_saved if f not in read]
    seen = list(dict.fromkeys(seen))
    staged = meta["staged"]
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
    wrong_ws = wrong_workspace(parsed["tools"])
    if wrong_ws:
        status = "wrong_workspace"
    if leaks:
        status = "leaked"
    if not unchanged:
        status = "workspace_modified"
    return {
        "leak_evidence": leaks, "blocked_outside_attempts": blocked,
        "wrong_workspace_evidence": wrong_ws,
        "status": status, "returncode": proc.returncode, "duration_s": duration,
        "findings": findings, "done": done, "nonconforming_lines": junk,
        "files_read": read,
        "files_in_diff_output": in_diff, "diff_output_truncated": diff_truncated,
        "files_in_saved_output": in_saved,
        "files_seen": seen,
        "staged_files_read": [f for f in staged if f in read],
        "bug_files_read": [f for f in meta["bug_files"] if f in read],
        "bug_files_seen": [f for f in meta["bug_files"] if f in seen],
        "ran_git_diff": any(t["tool"] == "bash" and "git diff" in str(t["input"].get("command", ""))
                            for t in parsed["tools"]),
        "tool_calls": len(parsed["tools"]),
        "denied_tool_calls": sum(1 for t in parsed["tools"] if t["status"] == "error"),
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
    ap.add_argument("--config", type=Path,
                    help="isolated study opencode.json; omit to use your own OpenCode setup "
                         "(~/.config/opencode) and its existing reviewer agent")
    ap.add_argument("--prompt", type=Path, required=True, help="review_prompt.txt")
    ap.add_argument("--data-dir", type=Path,
                    default=Path(__file__).resolve().parent.parent / "env-setup" / "opencode-data",
                    help="OpenCode data dir holding your login (the XDG_DATA_HOME you used for `opencode auth login`)")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--only", nargs="+", help="workspace names to run (default: all in index.json)")
    ap.add_argument("--agent", default="reviewer")
    ap.add_argument("--model", help="override the model in the config (provider/model)")
    ap.add_argument("--variant", help="pin a reasoning variant, if the model has them")
    ap.add_argument("--timeout", type=int, default=10800, help="seconds before a run is killed")
    ap.add_argument("--retries", type=int, default=2, help="extra attempts for a failed run")
    ap.add_argument("--pause", type=float, default=5.0, help="seconds between runs (rate limits)")
    ap.add_argument("--opencode-bin", default="opencode")
    args = ap.parse_args()

    ws_root = args.workspaces.expanduser().resolve()
    res_root = args.results.expanduser().resolve()
    data_dir = args.data_dir.expanduser().resolve()
    prompt = args.prompt.expanduser().read_text()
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
    if args.config:
        # Isolated mode: only the study config is loaded.
        config_dir = None
        config_files = [args.config.expanduser().resolve()]
        empty_cfg = res_root / ".xdg-config-empty"
        empty_cfg.mkdir(parents=True, exist_ok=True)
        env.update({"OPENCODE_CONFIG": str(config_files[0]), "XDG_CONFIG_HOME": str(empty_cfg)})
    else:
        # Own-setup mode: OpenCode loads your global config exactly as it does interactively.
        env.pop("OPENCODE_CONFIG", None)
        config_dir = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser() / "opencode"
        config_files = [p for p in (config_dir / "opencode.json", config_dir / "opencode.jsonc") if p.exists()]

    # Find the agent definition and snapshot every config file used, for the record.
    agent_files = [p for p in config_files if args.agent in _load_jsonc(p).get("agent", {})]
    if config_dir:
        agent_files += [p for sub in ("agent", "agents") for p in [config_dir / sub / f"{args.agent}.md"]
                        if p.exists()]
    if not agent_files:
        where = config_files or [config_dir]
        sys.exit(f"agent '{args.agent}' not found in {', '.join(map(str, where))}. "
                 "OpenCode would silently fall back to another agent, so stopping.")
    snap = res_root / "config_snapshot"
    snap.mkdir(exist_ok=True)
    for p in {*config_files, *agent_files}:
        (snap / p.name).write_text(p.read_text())
    model = args.model or next((_load_jsonc(p).get("model") for p in config_files
                                if _load_jsonc(p).get("model")), None)
    print(f"agent '{args.agent}' from {', '.join(map(str, agent_files))}; model {model or '(agent/default)'}")
    problems = isolation_problems(config_files, args.agent)
    if problems:
        sys.exit("STOP: the reviewer could read outside its workspace:\n  - " + "\n  - ".join(problems))
    inside_repo = subprocess.run(["git", "-C", str(ws_root), "rev-parse", "--show-toplevel"],
                                 capture_output=True, text=True)
    if inside_repo.returncode == 0:
        sys.exit(f"STOP: workspaces folder {ws_root} is inside the git repo {inside_repo.stdout.strip()}. "
                 "Keep workspaces outside every repository (exp.sh puts them next to your repository).")
    try:
        version = subprocess.run([args.opencode_bin, "--version"], env=env, capture_output=True,
                                 text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"cannot run {args.opencode_bin}: {exc}")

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
            for attempt in range(1, args.retries + 2):
                events_path = out_dir / f"r{r}.a{attempt}.events.jsonl"
                print(f"[{done_count}/{total}] {name} r{r} attempt {attempt} ...", flush=True)
                res = run_once(args, ws, meta, prompt, events_path, env)
                record = {
                    "model": model, "variant": args.variant, "opencode_version": version,
                    "workspace": name, "n": meta["N"], "K": meta["K"],
                    "distractor_count": meta["distractor_count"], "clean": meta["clean"],
                    "bug_ids": [] if meta["clean"] else meta["bug_ids"],
                    "staged_lines": meta["staged_lines"], "staged_tokens_est": meta["staged_tokens_est"],
                    "repeat": r, "attempt": attempt, "commit": meta["commit"],
                    "events_log": events_path.name,
                    "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    **res,
                }
                result_path.write_text(json.dumps(record, indent=2))
                print(f"    {res['status']}: {len(res['findings'])} findings, "
                      f"saw {len(res['bug_files_seen'])}/{meta['K']} bug files, {res['duration_s']}s")
                if res["status"] == "workspace_modified":
                    sys.exit(f"STOP: agent modified {ws}; rebuild it and check permissions")
                if res["status"] == "wrong_workspace":
                    sys.exit(f"STOP: the reviewer was not running inside {ws} "
                             f"(see wrong_workspace_evidence in {result_path})")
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
