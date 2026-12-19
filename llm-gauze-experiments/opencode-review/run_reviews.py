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

File order (--order): `git diff --cached` lists files alphabetically, which ties
each bug file to a fixed position in the diff and moves it later as N grows.
With --order shuffle (the default), every review gets its own random order of
the staged files, seeded by (--order-seed, --order-key, workspace, repeat):
retries and resumed batches see the same order. exp.sh passes ORDER_KEY
(<you>-s<seed> by default, without the model), so one person's runs of different
models get the same orders and teammates get different ones. The
order reaches git as diff.orderFile through GIT_CONFIG_* environment variables,
so nothing is written into the workspace and the order file stays outside it.
Each result records the order presented and, per `git diff` call, the order of
the file headers in the agent's own output. See rationale.md, "File order in the pull request".

Mode (--mode): `agentic` (the default) is the tool-using reviewer described above: it
runs `git diff --cached` itself and opens what it wants, inside OpenCode's tool-output
limits. `fulldiff` is a single-shot review: every staged file is put into the prompt in
full, with line numbers, in the review's file order, and the reviewer has no tools. So in
fulldiff every line of the pull request is in the model's context, and nothing else is.
It needs a prompt with the {{PULL_REQUEST}} placeholder and an agent whose permissions
deny everything (exp.sh picks review_prompt_fulldiff.txt and opencode.fulldiff.json).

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspace_owner  # noqa: E402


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
    # Summed over steps, except peak_context: the largest context (tokens.total) of any
    # one step, a covariate for the size analysis. Almost all input arrives as cache
    # reads and writes, so those are kept apart from uncached input.
    tokens = {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0,
              "peak_context": 0}
    cost = 0.0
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
            t = part.get("tokens") or {}
            cache = t.get("cache") or {}
            for key in ("input", "output", "reasoning"):
                tokens[key] += int(t.get(key) or 0)
            tokens["cache_read"] += int(cache.get("read") or 0)
            tokens["cache_write"] += int(cache.get("write") or 0)
            tokens["peak_context"] = max(tokens["peak_context"], int(t.get("total") or 0))
            cost += float(part.get("cost") or 0)
        elif kind == "error":
            errors.append(ev.get("error"))
    final = next(("".join(s) for s in reversed(steps) if "".join(s).strip()), "")
    return {"final_text": final, "tools": tools, "errors": errors,
            "tokens": tokens, "cost_usd": round(cost, 6), "finish_reason": finish_reason}


# Where a finding object starts: "{" followed by one of the finding's keys.
FINDING_START = re.compile(r'\{\s*"(?:file|line|explanation)"')
# strict=False accepts literal newlines and tabs inside strings, which reviewers write
# into explanations (e.g. a quoted '<think>...\n</think>').
LENIENT_JSON = json.JSONDecoder(strict=False)
# A finding written in the prompt's one-line format whose explanation can't be decoded:
# the reviewer put unescaped double quotes in it (`body.get("messages")`), or it stops at
# the end of the line without its closing quote (text cut out of the reviewer's answer).
# File and line are taken as written and the explanation is the rest of that line. It needs
# a real explanation string, so placeholders such as {"file": "x.py", "line": 3, ...},
# which reviewers draft in their reasoning, stay malformed. The explanation also stops where
# another finding starts on the same line ("} {"file": ...), and its closing "} is consumed.
LINE_FINDING = re.compile(
    r'\{\s*"file"\s*:\s*"(?P<file>[^"\n]+)"\s*,\s*"line"\s*:\s*(?P<line>\d+)\s*,\s*'
    r'"explanation"\s*:\s*"(?P<explanation>(?:(?!"\s*\}\s*\{\s*")[^\n])*)(?:"\s*\})?')


def parse_final(text: str) -> tuple[list[dict], bool, int, list[str]]:
    """Return (findings, saw_DONE, count of non-conforming lines, malformed findings).

    Findings are JSON objects anywhere in the text, so one that spans several lines
    still parses. A one-line finding that isn't valid JSON but has a file, a line and an
    explanation (LINE_FINDING) is recovered and marked "recovered": True. Text that starts
    like a finding but can't be read as one is returned in malformed (first 300 characters
    each), apart from ordinary prose, so a lost finding is visible instead of only adding
    to the non-conforming count.
    """
    findings, malformed, spans = [], [], []
    pos = 0
    while (m := FINDING_START.search(text, pos)):
        try:
            obj, end = LENIENT_JSON.raw_decode(text, m.start())
        except json.JSONDecodeError:
            if (r := LINE_FINDING.match(text, m.start())):
                explanation = re.sub(r'"\s*\}\s*$', "", r["explanation"]).strip()  # closing "} at line end
                findings.append({"file": re.sub(r"^\./", "", r["file"]), "line": int(r["line"]),
                                 "explanation": explanation, "recovered": True})
                spans.append((m.start(), r.end()))
                pos = r.end()
                continue
            malformed.append(text[m.start():m.start() + 300])
            pos = m.end()
            continue
        pos = end
        try:
            if not (isinstance(obj, dict) and {"file", "line"} <= obj.keys()):
                raise ValueError("missing file or line")
            findings.append({"file": re.sub(r"^\./", "", str(obj["file"])), "line": int(obj["line"]),
                             "explanation": obj.get("explanation", "")})
            spans.append((m.start(), end))
        except (ValueError, TypeError):
            malformed.append(text[m.start():min(end, m.start() + 300)])
    # The rest of the text, with the parsed findings cut out, is DONE plus anything else.
    rest = "".join(text[a:b] for a, b in zip([0] + [e for _, e in spans],
                                             [s for s, _ in spans] + [len(text)]))
    done, junk = False, 0
    for line in rest.splitlines():
        line = line.strip().strip("`").strip()
        if not line or line.lower() in ("json", "jsonl"):
            continue
        if line == "DONE":
            done = True
            continue
        junk += 1
    return findings, done, junk, malformed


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
        self.content: dict[tuple[str, int], str] = {}     # (file, line number) -> line text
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
                self.content[(cur, new)] = line[1:]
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


# --- fulldiff mode: the whole pull request in the prompt -----------------------

PR_PLACEHOLDER = "{{PULL_REQUEST}}"


def staged_text(ws: Path, path: str, env: dict) -> str:
    """The staged content of one file (what `git diff --cached` shows as added)."""
    return subprocess.run(["git", "show", f":{path}"], cwd=ws, env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", check=True).stdout


def numbered_file(path: str, text: str) -> tuple[str, dict[tuple[str, int], str]]:
    """One staged file as the reviewer sees it in fulldiff mode, and the lines it shows.

    Lines are numbered `N: text`, the format OpenCode's read tool gives the agentic
    reviewer, so both arms report line numbers they were shown, not ones they counted.
    Lines are split on "\n" only, as git does, so the numbers match the staged diff.
    """
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()                                   # the file's final newline
    shown = {(path, n): line for n, line in enumerate(lines, 1)}
    body = "\n".join(f"{n}: {line}" for n, line in enumerate(lines, 1))
    return f'<file path="{path}" lines="{len(lines)}">\n{body}\n</file>', shown


def fulldiff_prompt(template: str, ws: Path, order: list[str],
                    env: dict) -> tuple[str, dict[tuple[str, int], str]]:
    """The fulldiff prompt for one review: the template with every staged file, whole and
    numbered, in the review's file order. Also returns {(file, line): text} for every line
    in it, so bug_lines_shown records what the prompt really held."""
    if template.count(PR_PLACEHOLDER) != 1:
        raise ValueError(f"the fulldiff prompt must contain {PR_PLACEHOLDER} exactly once")
    blocks, shown = [], {}
    for path in order:
        block, lines = numbered_file(path, staged_text(ws, path, env))
        blocks.append(block)
        shown.update(lines)
    return template.replace(PR_PLACEHOLDER, "\n\n".join(blocks)), shown


def fulldiff_problems(config_files: list[Path], agent: str) -> list[str]:
    """Why the agent is not a tool-less reviewer. In fulldiff mode the reviewer must not be
    able to fetch anything: a tool-using agent that is also handed the whole pull request
    is neither of the study's arms."""
    perm = {}
    for p in config_files:
        perm = (_load_jsonc(p).get("agent", {}).get(agent, {}) or {}).get("permission", perm) or perm
    if not isinstance(perm, dict) or perm.get("*") != "deny":
        return ['permission must start with "*": "deny" (fulldiff reviewers have no tools)']

    def not_denied(rule, prefix: str) -> list[str]:
        if isinstance(rule, dict):
            return [x for k, v in rule.items() for x in not_denied(v, f"{prefix}.{k}")]
        return [] if rule == "deny" else [f'{prefix} is "{rule}"; every permission must be "deny"']

    return not_denied(perm, "permission")


# --- file order -------------------------------------------------------------

def order_seed(base_seed: int, key: str, workspace: str, repeat: int) -> int:
    """Per-review seed: the same across retries and resumed batches, different per review.

    key (ORDER_KEY from exp.sh, <you>-s<seed> by default) keeps two people's runs of the
    same design from drawing identical orders, while one person's runs of different
    models share orders, so models are compared on the same file orders.
    """
    digest = hashlib.sha256(f"{base_seed}:{key}:{workspace}:{repeat}".encode()).hexdigest()
    return int(digest[:16], 16)


def presented_order(staged: list[str], mode: str, seed: int) -> list[str]:
    """The order the staged files appear in `git diff --cached` for one review."""
    files = sorted(staged)  # alphabetical is what git does by default
    if mode == "shuffle":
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


def diff_order_calls(tools: list[dict], staged: list[str]) -> list[list[str]]:
    """For each `git diff` call, the staged files in the order their `diff --git` headers
    appear in its output. Order can only be checked within one call: a later per-file
    diff may show a file that comes earlier in the order. Calls showing no header
    (--stat, --name-only, empty) are left out."""
    staged_set, calls = set(staged), []
    for t in tools:
        if not (t["tool"] == "bash" and t["status"] == "completed"
                and GIT_DIFF_CMD.search(str((t["input"] or {}).get("command", "")))):
            continue
        files = [f for f in re.findall(r"(?m)^diff --git a/(\S+) b/", str(t.get("output", "")))
                 if f in staged_set]
        if files:
            calls.append(files)
    return calls


def diff_output_truncated(tools: list[dict]) -> bool:
    """Whether OpenCode cut short the output of any `git diff` the reviewer ran."""
    return any(t["tool"] == "bash" and t["status"] == "completed"
               and GIT_DIFF_CMD.search(str((t["input"] or {}).get("command", "")))
               and "output truncated" in str(t.get("output", "")) for t in tools)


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


def save_session(args, ws: Path, env: dict, data_tmp: Path, events_path: Path) -> str | None:
    """Keep the review's OpenCode session and saved full outputs before the temp folder goes.

    Writes session.r<repeat>.a<attempt>.json (`opencode export`, which reads OpenCode's
    database on disk: no model or network call) and tool-output.r<repeat>.a<attempt>/
    next to the events log. The names don't start with "r", so nothing mistakes them
    for result files. The two are saved independently. Returns None, or why saving
    failed; it never fails the review.
    """
    tag = events_path.name.removesuffix(".events.jsonl")
    errors = []
    try:
        m = re.search(r'"sessionID"\s*:\s*"(ses_[^"]+)"', events_path.read_text(errors="replace"))
        if not m:
            raise RuntimeError("no session id in the events log")
        # Write straight to a file, not through a pipe: OpenCode 1.19.4 exits before
        # flushing a piped stdout, so a piped export is cut off at 163,840 bytes (with
        # exit code 0). Checked: the same session exported to a file is complete.
        dest = events_path.parent / f"session.{tag}.json"
        partial = dest.with_suffix(".json.partial")
        with partial.open("w") as fh:
            out = subprocess.run([args.opencode_bin, "export", m.group(1)], cwd=ws, env=env,
                                 stdout=fh, stderr=subprocess.PIPE, text=True, timeout=120)
        if out.returncode != 0:
            raise RuntimeError(f"opencode export failed: {out.stderr.strip()[-300:]}")
        try:
            json.loads(partial.read_text())
        except ValueError as exc:
            raise RuntimeError(f"export is not valid JSON (truncated?): {exc}; kept as {partial.name}")
        partial.replace(dest)
    except Exception as exc:  # saving is a convenience; a review must never fail over it
        errors.append(f"session: {exc}")
    try:
        saved = data_tmp / "opencode" / "tool-output"
        if saved.is_dir():
            shutil.copytree(saved, events_path.parent / f"tool-output.{tag}", dirs_exist_ok=True)
    except Exception as exc:
        errors.append(f"tool-output: {exc}")
    return "; ".join(errors) or None


def run_once(args, ws: Path, meta: dict, prompt: str, events_path: Path, env: dict,
             order: list[str]) -> dict:
    before = workspace_fingerprint(ws)
    fulldiff = args.mode == "fulldiff"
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
    prompt_shown: dict[tuple[str, int], str] = {}
    if fulldiff:
        # The prompt holds the whole pull request, which is too long for a command-line
        # argument (Linux caps one argument at 128 KB). `opencode run` with no message reads
        # it from stdin and sends it as the user message, unchanged (checked in 1.19.4 with
        # a 420 KB prompt). The file lives in the review's temp folder, outside the workspace.
        prompt, prompt_shown = fulldiff_prompt(prompt, ws, order, env)
        prompt_file = data_tmp / "prompt.txt"
        prompt_file.write_text(prompt, encoding="utf-8")
    else:
        cmd.append(prompt)
    started = time.time()
    timed_out = False
    with open(events_path, "w") as out, open(events_path.with_suffix(".stderr.log"), "w") as err, \
            (open(prompt_file, "rb") if fulldiff else open(os.devnull, "rb")) as stdin:
        proc = subprocess.Popen(cmd, cwd=ws, env=env, stdin=stdin, stdout=out, stderr=err)
        try:
            proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            timed_out = True
    duration = round(time.time() - started, 1)

    parsed = parse_events(events_path)
    findings, done, junk, malformed = parse_final(parsed["final_text"])
    read = files_read(parsed["tools"], ws)
    staged = meta["staged"]
    # Per bug: was its line in anything the reviewer was shown? Clean controls have no bugs.
    sd = staged_diff(ws, env)
    if fulldiff:
        # Shown = in the prompt, and identical to the staged line (so a builder bug that
        # dropped or renumbered a line would show up here as "not shown").
        shown = {k for k, text in prompt_shown.items() if sd.content.get(k) == text}
    else:
        shown = lines_shown(parsed["tools"], ws, sd)
    bug_shown, bug_mismatch = {}, []
    for bid in ([] if meta["clean"] else meta["bug_ids"]):
        if bid not in args.bug_lines:
            continue
        bug_file, needed = args.bug_lines[bid]
        # Shown only if every line the bug needs was shown: its buggy line(s), or for a
        # statement-level omission the lines either side of the gap.
        bug_shown[bid] = all((bug_file, n) in shown for n, _ in needed)
        if any(sd.content.get((bug_file, n), "").strip() != text.strip() for n, text in needed):
            bug_mismatch.append(bid)       # the suite's line numbers do not match the workspace
    unchanged = workspace_fingerprint(ws) == before
    status = "ok"
    if timed_out:
        status = "timeout"
    elif parsed["errors"]:
        status = "api_error"
    elif not done:
        status = "no_done"
    elif fulldiff and parsed["tools"]:
        status = "used_tools"          # a fulldiff reviewer has none; never scored
    leaks, blocked = leak_evidence(parsed["tools"], ws, (own_output,))
    save_error = save_session(args, ws, env, data_tmp, events_path)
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
        "wrong_workspace_evidence": wrong_ws, "session_save_error": save_error,
        "status": status, "returncode": proc.returncode, "duration_s": duration,
        "prompt_chars": len(prompt), "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "findings": findings, "done": done, "nonconforming_lines": junk,
        "malformed_findings": malformed,
        "files_read": read,
        "diff_output_truncated": diff_output_truncated(parsed["tools"]),
        "diff_order_calls": diff_order_calls(parsed["tools"], staged),
        "bug_lines_shown": bug_shown, "bug_line_mismatch": bug_mismatch,
        "staged_files_read": [f for f in staged if f in read],
        "bug_files_read": [f for f in meta["bug_files"] if f in read],
        "ran_git_diff": any(t["tool"] == "bash" and "git diff" in str(t["input"].get("command", ""))
                            for t in parsed["tools"]),
        "tool_calls": len(parsed["tools"]),
        "denied_tool_calls": sum(1 for t in parsed["tools"] if t["status"] == "error"),
        "tokens": parsed["tokens"], "cost_usd": parsed["cost_usd"],
        "finish_reason": parsed["finish_reason"],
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
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--only", nargs="+", help="workspace names to run (default: all in index.json)")
    ap.add_argument("--agent", default="reviewer")
    ap.add_argument("--model", help="override the model in the config (provider/model)")
    ap.add_argument("--variant", help="pin a reasoning variant, if the model has them")
    ap.add_argument("--timeout", type=int, default=3600, help="seconds before a run is killed")
    ap.add_argument("--retries", type=int, default=2, help="extra attempts for a failed run")
    ap.add_argument("--pause", type=float, default=5.0, help="seconds between runs (rate limits)")
    ap.add_argument("--opencode-bin", default="opencode")
    ap.add_argument("--opencode-version",
                    help="refuse to run unless `opencode --version` is exactly this (exp.sh pins it)")
    ap.add_argument("--order", choices=["shuffle", "alpha"], default="shuffle",
                    help="file order in `git diff --cached`: a new random order per review "
                         "(default), or git's alphabetical order")
    ap.add_argument("--order-seed", type=int, default=630,
                    help="base seed for --order shuffle; combined with --order-key, workspace and repeat")
    ap.add_argument("--order-key", default="",
                    help="extra seed input (exp.sh passes ORDER_KEY: <you>-s<seed>, no model)")
    ap.add_argument("--output-token-max", type=int,
                    help="most output tokens (reasoning included) per step; passed to OpenCode as "
                         "OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX (OpenCode's default is 32000)")
    ap.add_argument("--suite", type=Path,
                    help="bug_suite.json; needed to record, per bug, whether its line was shown")
    ap.add_argument("--mode", choices=["agentic", "fulldiff"], default="agentic",
                    help="agentic: the tool-using reviewer (default). fulldiff: single-shot, every "
                         "staged file in the prompt with line numbers, no tools")
    ap.add_argument("--owner-clone", help="absolute path of the llm-gauze-experiments folder running "
                    "this experiment; with --run-name, refuses workspaces another clone or RUN_NAME built")
    ap.add_argument("--run-name", help="RUN_NAME of this experiment")
    args = ap.parse_args()

    ws_root = args.workspaces.expanduser().resolve()
    res_root = args.results.expanduser().resolve()
    data_dir = args.data_dir.expanduser().resolve()
    prompt = args.prompt.expanduser().read_text()
    if args.mode == "fulldiff" and prompt.count(PR_PLACEHOLDER) != 1:
        sys.exit(f"STOP: --mode fulldiff needs a prompt with {PR_PLACEHOLDER} exactly once; "
                 f"{args.prompt} has it {prompt.count(PR_PLACEHOLDER)} times")
    if args.mode == "agentic" and PR_PLACEHOLDER in prompt:
        sys.exit(f"STOP: {args.prompt} is a fulldiff prompt (it contains {PR_PLACEHOLDER}); "
                 "use --mode fulldiff or the agentic prompt")
    if args.owner_clone and args.run_name:
        problem = workspace_owner.claim(args.workspaces.expanduser().resolve(),
                                        args.owner_clone, args.run_name)
        if problem:
            sys.exit(f"STOP: {problem}")
    args.bug_lines = {}
    if args.suite:
        args.bug_lines = {
            b["id"]: (b["file"], [(x["line"], x["text"]) for x in b.get("shown_lines")
                                  or [{"line": b["line"], "text": b["buggy"]}]])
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
    if args.output_token_max:
        # OpenCode caps output per step at min(model limit, this); unset, it uses 32000.
        env["OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"] = str(args.output_token_max)
    else:
        env.pop("OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX", None)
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
    if args.mode == "fulldiff":
        problems = fulldiff_problems(config_files, args.agent)
        if problems:
            sys.exit("STOP: --mode fulldiff needs a reviewer without tools:\n  - " + "\n  - ".join(problems))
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
            order = presented_order(meta["staged"], args.order, seed)
            order_file = out_dir / f"r{r}.order.txt"  # in results, outside the workspace
            order_file.write_text("\n".join(order) + "\n")
            run_env = order_env(env, order_file)
            if git_diff_order(ws, run_env) != order:
                sys.exit(f"STOP: git did not apply the file order for {name} r{r}; "
                         "needs git >= 2.31 (GIT_CONFIG_COUNT support)")
            for attempt in range(1, args.retries + 2):
                events_path = out_dir / f"r{r}.a{attempt}.events.jsonl"
                print(f"[{done_count}/{total}] {name} r{r} attempt {attempt} ...", flush=True)
                res = run_once(args, ws, meta, prompt, events_path, run_env, order)
                record = {
                    "mode": args.mode,
                    "model": model, "variant": args.variant, "opencode_version": version,
                    "output_token_max": args.output_token_max,
                    "workspace": name, "n": meta["N"], "K": meta["K"],
                    "distractor_count": meta["distractor_count"], "clean": meta["clean"],
                    "bug_ids": [] if meta["clean"] else meta["bug_ids"],
                    "staged_lines": meta["staged_lines"], "staged_tokens_est": meta["staged_tokens_est"],
                    "context_staged": {} if meta["clean"] else meta.get("context_staged", {}),
                    "context_first": meta.get("context_first", 0),
                    "first_files": meta.get("first_files", ""),
                    "repeat": r, "attempt": attempt, "commit": meta["commit"],
                    "order_mode": args.order, "order_seed": seed, "presented_order": order,
                    "events_log": events_path.name,
                    "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    **res,
                }
                result_path.write_text(json.dumps(record, indent=2))
                print(f"    {res['status']}: {len(res['findings'])} findings, "
                      f"{'bug lines shown ' + str(sum(res['bug_lines_shown'].values())) + '/' + str(len(res['bug_lines_shown'])) if res['bug_lines_shown'] else 'clean control'}, {res['duration_s']}s")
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
                if res["malformed_findings"]:
                    print(f"    note: {len(res['malformed_findings'])} finding(s) could not be parsed "
                          f"(see malformed_findings in {result_path})")
                if res["status"] == "ok":
                    break
                time.sleep(args.pause * 4)
            time.sleep(args.pause)
    print(f"results in {res_root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
