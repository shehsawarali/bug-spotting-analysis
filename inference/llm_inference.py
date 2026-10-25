"""LLM inference interface, to be implemented when the provider is selected."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from .inference_provider import InferenceProvider


class BugReport(TypedDict):
    file_path: str
    lines: list[int]
    explanation: str


def validate_llm_response(response: str) -> list[BugReport]:
    """Parse and validate the JSON bug report specified by the system prompt."""
    try:
        report = json.loads(response)
    except json.JSONDecodeError as error:
        raise ValueError(
            "LLM response must be valid JSON without markdown fences."
        ) from error

    if not isinstance(report, list):
        raise ValueError("LLM response must be a JSON array.")

    validated_report: list[BugReport] = []
    expected_fields = {"file_path", "lines", "explanation"}

    for index, finding in enumerate(report, start=1):
        if not isinstance(finding, dict):
            raise ValueError(f"Finding {index} must be a JSON object.")
        if set(finding) != expected_fields:
            raise ValueError(
                f"Finding {index} must contain exactly: "
                "file_path, lines, explanation."
            )

        file_path = finding["file_path"]
        if not isinstance(file_path, str) or not file_path.strip():
            raise ValueError(f"Finding {index} file_path must be a non-empty string.")

        lines = finding["lines"]
        if not isinstance(lines, list) or not lines or any(
            isinstance(line, bool) or not isinstance(line, int) or line < 1
            for line in lines
        ):
            raise ValueError(
                f"Finding {index} lines must be an array of positive integers."
            )

        explanation = finding["explanation"]
        if not isinstance(explanation, str) or not explanation.strip():
            raise ValueError(
                f"Finding {index} explanation must be a non-empty string."
            )

        validated_report.append(
            {
                "file_path": file_path,
                "lines": lines,
                "explanation": explanation,
            }
        )

    return validated_report


def run_llm_inference(provider: InferenceProvider, system_prompt: str, user_prompt: str) -> str:
    """Send prompts to an LLM and return its response text."""
    raise NotImplementedError("LLM inference has not been implemented yet.")
