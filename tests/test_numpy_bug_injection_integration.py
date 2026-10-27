"""Opt-in live GitHub integration test for NumPy case generation and injection.

Run with ``RUN_NUMPY_GITHUB_INTEGRATION=1 python -m unittest
tests.test_numpy_bug_injection_integration -v``. This contacts GitHub and
creates a shallow local checkout in a temporary directory.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path, PurePosixPath
import re
import os
import subprocess
import tempfile
import unittest
from typing import Any

from bug_injection import BugInjector
from case_generator.utils import TestCase, generate_test_cases
from inference.inference_provider import InferenceProvider
from inference.utils import BugReport


INTEGRATION_ENABLED = os.environ.get("RUN_NUMPY_GITHUB_INTEGRATION") == "1"
MAX_PULL_REQUESTS_TO_EXAMINE = 20
MAX_FILES_PER_PULL_REQUEST = 10
MAX_CASES_TO_FETCH = 20
CASES_TO_INJECT = 2
INJECTED_FAILURE = 'raise RuntimeError("synthetic injected regression")'


class NumpyFailureInjector(BugInjector):
    """Append a deterministic import-time failure to a PR-modified Python file."""

    def _inject_bug(self, test_case: TestCase, repository_path: Path) -> BugReport:
        diff = test_case.get("diff")
        if not isinstance(diff, str):
            raise ValueError("Generated test case must include a diff.")

        candidates: list[str] = []
        for match in re.finditer(r"^\+\+\+ b/(.+)$", diff, flags=re.MULTILINE):
            relative_path = PurePosixPath(match.group(1))
            if (
                relative_path.suffix == ".py"
                and not relative_path.is_absolute()
                and ".." not in relative_path.parts
            ):
                path = (repository_path / Path(*relative_path.parts)).resolve()
                if path.is_relative_to(repository_path.resolve()) and path.is_file():
                    candidates.append(match.group(1))

        if not candidates:
            raise ValueError(
                f"{test_case.get('case_id')} has no changed Python source file "
                "available at its head commit."
            )

        relative_file = candidates[0]
        source_path = repository_path / Path(*PurePosixPath(relative_file).parts)
        source = source_path.read_text(encoding="utf-8")
        normalized_source = source if not source or source.endswith("\n") else source + "\n"
        line_number = len(normalized_source.splitlines()) + 1
        source_path.write_text(
            f"{normalized_source}{INJECTED_FAILURE}\n",
            encoding="utf-8",
        )
        return {
            "file_path": relative_file,
            "lines": [line_number],
            "explanation": "The injected module-level exception breaks imports.",
        }


class LocalWorkspaceRetrievalProvider(InferenceProvider):
    """Exercise provider retrieval without making an LLM request."""

    def __init__(self) -> None:
        super().__init__(lambda: None)
        self.retrieved_source = ""
        self.review_prompt = ""

    def _augment_user_prompt(
        self, case: Mapping[str, Any], user_prompt: str
    ) -> str:
        workspace_path = case.get("workspace_path")
        ground_truth = case.get("ground_truth")
        if not isinstance(workspace_path, str) or not isinstance(ground_truth, dict):
            raise ValueError("Injected case is missing its workspace or ground truth.")

        relative_path = ground_truth.get("file_path")
        if not isinstance(relative_path, str):
            raise ValueError("Ground truth is missing file_path.")
        source_path = Path(workspace_path) / Path(*PurePosixPath(relative_path).parts)
        self.retrieved_source = source_path.read_text(encoding="utf-8")
        self.review_prompt = user_prompt
        return f"{user_prompt}\n\nRetrieved source:\n{self.retrieved_source}"

    def _request_completion(self, system_prompt: str, user_prompt: str) -> str:
        if not system_prompt or not user_prompt:
            raise AssertionError("Inference prompts should not be empty.")
        return "[]"


@unittest.skipUnless(
    INTEGRATION_ENABLED,
    "Set RUN_NUMPY_GITHUB_INTEGRATION=1 to run the live NumPy/GitHub integration.",
)
class NumpyBugInjectionIntegrationTests(unittest.TestCase):
    def test_generate_numpy_cases_inject_bug_and_retrieve_modified_source(self) -> None:
        with tempfile.TemporaryDirectory(
            prefix="numpy-injection-integration-"
        ) as temporary_directory:
            data_directory = Path(temporary_directory)
            cases = generate_test_cases(
                "https://github.com/numpy/numpy",
                number_of_pull_requests=MAX_PULL_REQUESTS_TO_EXAMINE,
                max_files_changed_per_pull_request=MAX_FILES_PER_PULL_REQUEST,
                number_of_test_cases=MAX_CASES_TO_FETCH,
                clone_repository=True,
                data_directory=data_directory,
            )

            self.assertTrue(cases, "GitHub case generation returned no eligible PRs.")
            python_cases = [
                case
                for case in cases
                if re.search(r"^\+\+\+ b/.+\.py$", case["diff"], flags=re.MULTILINE)
            ][:CASES_TO_INJECT]
            if len(python_cases) < CASES_TO_INJECT:
                self.skipTest(
                    f"Found only {len(python_cases)} PRs with changed Python files "
                    f"among {len(cases)} generated cases."
                )

            injector = NumpyFailureInjector()
            provider = LocalWorkspaceRetrievalProvider()
            checkout_status = {
                case["repository_path"]: run_git(
                    Path(case["repository_path"]), "status", "--porcelain"
                )
                for case in python_cases
            }
            for case in python_cases:
                with self.subTest(case_id=case["case_id"]):
                    repository = Path(case["repository_path"])
                    with injector.inject_bug(case) as injected_case:
                        workspace = Path(injected_case["workspace_path"])
                        self.assertTrue(workspace.is_dir())
                        self.assertIn(INJECTED_FAILURE, injected_case["diff"])

                        self.assertEqual(
                            provider.generate_response(injected_case), []
                        )
                        self.assertIn(INJECTED_FAILURE, provider.retrieved_source)
                        self.assertNotIn("ground_truth", provider.review_prompt)
                        injection_file = re.search(
                            r"^\+\+\+ b/(.+\.py)$",
                            injected_case["injection_diff"],
                            flags=re.MULTILINE,
                        )
                        self.assertIsNotNone(injection_file)
                        assert injection_file is not None
                        self.assertEqual(
                            injected_case["ground_truth"]["file_path"],
                            injection_file.group(1),
                        )

                    self.assertFalse(workspace.exists())
                    self.assertTrue(
                        run_git(repository, "status", "--porcelain")
                        == checkout_status[case["repository_path"]],
                        "Injection changed the generator's shared checkout status.",
                    )


def run_git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout


if __name__ == "__main__":
    unittest.main()
