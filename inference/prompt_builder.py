"""Prompt construction for pull-request bug review."""

import json
from collections.abc import Mapping
from typing import Any


SYSTEM_PROMPT = """\
You are an experienced code reviewer. Review the supplied pull request information
for bugs introduced or left unaddressed by the change.

Return only valid JSON in this exact shape:
[
  {
    "file_path": "string",
    "lines": [1],
    "explanation": "string"
  }
]

Use repository-relative file paths and 1-based line numbers. If no actionable bug
is found, return an empty array. Do not include markdown fences or extra text.
"""


def build_system_prompt() -> str:
    return SYSTEM_PROMPT


def build_user_prompt(case: Mapping[str, Any]) -> str:
    pull_request_json = json.dumps(
        {
            key: case[key]
            for key in ("title", "description", "diff")
            if key in case
        },
        indent=2,
        ensure_ascii=False,
    )
    return (
        "Review this pull request and report any actionable bugs.\n\n"
        f"Pull request information:\n{pull_request_json}"
    )
