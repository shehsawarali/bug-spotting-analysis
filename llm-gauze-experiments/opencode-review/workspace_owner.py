#!/usr/bin/env python3
"""Keep two experiments from sharing one workspaces folder.

exp.sh derives an experiment's workspaces folder from RUN_NAME alone
(<WORKSPACES_ROOT>/run-<hash of RUN_NAME>). Inside one clone that is unique, because
state/ and results/ are per RUN_NAME too. But two clones that sit in the same parent
folder share WORKSPACES_ROOT, so the same RUN_NAME in both would build into, and review,
the same folders.

Each workspaces folder therefore records who built it: the clone (the absolute path of
llm-gauze-experiments/) and the RUN_NAME. build_workspaces.py and run_reviews.py call
claim() before touching the folder and stop if it belongs to someone else.

The record lives in <WORKSPACES_ROOT>/.owners/<folder name>.json: next to the workspaces
folders, never inside one, so no review workspace contains it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def owner_file(ws_root: Path) -> Path:
    """Where the owner of the workspaces folder ws_root is recorded."""
    ws_root = Path(ws_root)
    return ws_root.parent / ".owners" / f"{ws_root.name}.json"


def claim(ws_root: Path, clone: str, run_name: str) -> str | None:
    """Record (clone, run_name) as the owner of ws_root, or say why it can't be.

    Returns None when the folder is ours: unclaimed until now (including folders built
    before owners were recorded, which are adopted), or already claimed by the same clone
    and RUN_NAME. Returns a message when another clone or RUN_NAME owns it.
    """
    path = owner_file(ws_root)
    mine = {"clone": str(clone), "run_name": str(run_name)}
    if path.exists():
        try:
            theirs = json.loads(path.read_text())
        except ValueError:
            theirs = None
        if not isinstance(theirs, dict):
            return f"{path} is not a valid owner record; delete it if {ws_root} is yours"
        if theirs.get("clone") == mine["clone"] and theirs.get("run_name") == mine["run_name"]:
            return None
        return (f"{ws_root} belongs to RUN_NAME {theirs.get('run_name')!r} of the clone at "
                f"{theirs.get('clone')}, not to RUN_NAME {run_name!r} of {clone}. "
                "Use a different RUN_NAME or WORKSPACES_ROOT. "
                f"(If you moved or renamed this clone, delete {path}.)")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(mine, indent=2) + "\n")
    try:
        # os.link fails if another process claimed the folder first; a rename would not.
        os.link(tmp, path)
    except FileExistsError:
        return claim(ws_root, clone, run_name)
    finally:
        tmp.unlink()
    return None
