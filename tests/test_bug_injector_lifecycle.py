"""Verify bug injection, provider retrieval, and worktree cleanup together."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
import subprocess
import tempfile
import unittest
from typing import Any

from bug_injection import BugInjector
from case_generator.utils import TestCase
from inference.inference_provider import InferenceProvider
from inference.utils import BugReport


def run_git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout


class AppendBugInjector(BugInjector):
    def _inject_bug(self, test_case: TestCase, repository_path: Path) -> BugReport:
        source = repository_path / "module.py"
        source_text = source.read_text(encoding="utf-8")
        source.write_text(
            source_text.replace(
                "return 2",
                f"return 0  # injected regression for {test_case['case_id']}",
                1,
            ),
            encoding="utf-8",
        )
        return {
            "file_path": "module.py",
            "lines": [3],
            "explanation": "The injected implementation always returns zero.",
        }


class WorkspaceReadingProvider(InferenceProvider):
    def __init__(self) -> None:
        super().__init__(lambda: None)
        self.retrieved_context = ""
        self.review_prompt = ""

    def _augment_user_prompt(
        self, case: Mapping[str, Any], user_prompt: str
    ) -> str:
        workspace_path = case.get("workspace_path")
        if not isinstance(workspace_path, str):
            raise AssertionError("Inference case did not include workspace_path.")
        source = (Path(workspace_path) / "module.py").read_text(encoding="utf-8")
        self.retrieved_context = source
        self.review_prompt = user_prompt
        return f"{user_prompt}\n\nRetrieved source:\n{source}"

    def _request_completion(self, _system_prompt: str, _user_prompt: str) -> str:
        if not _system_prompt or not _user_prompt:
            raise AssertionError("Inference prompts should not be empty.")
        return json.dumps([])


class BugInjectorLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.repository = Path(self.temporary_directory.name) / "repository"
        self.repository.mkdir()

        run_git(self.repository, "init", "--quiet")
        run_git(self.repository, "config", "user.name", "Bug Injector Test")
        run_git(
            self.repository,
            "config",
            "user.email",
            "bug-injector-test@example.invalid",
        )
        (self.repository / "module.py").write_text(
            "def calculate():\n    return 1\n",
            encoding="utf-8",
        )
        run_git(self.repository, "add", "module.py")
        run_git(self.repository, "commit", "--quiet", "-m", "base")
        self.base_commit = run_git(
            self.repository, "rev-parse", "HEAD"
        ).strip()

        (self.repository / "module.py").write_text(
            "def calculate():\n    # Fix arithmetic\n    return 2\n",
            encoding="utf-8",
        )
        run_git(self.repository, "add", "module.py")
        run_git(self.repository, "commit", "--quiet", "-m", "PR change")
        self.head_commit = run_git(
            self.repository, "rev-parse", "HEAD"
        ).strip()

        self.case: TestCase = {
            "case_id": "example/project#1",
            "repository_path": str(self.repository),
            "base_commit_sha": self.base_commit,
            "head_commit_sha": self.head_commit,
            "title": "Fix arithmetic",
            "description": "Correct the result of calculate.",
            "diff": run_git(
                self.repository, "diff", f"{self.base_commit}..{self.head_commit}"
            ),
        }

    def test_inference_retrieves_injected_workspace_until_context_exits(self) -> None:
        provider = WorkspaceReadingProvider()
        injector = AppendBugInjector()

        with injector.inject_bug(self.case) as injected_case:
            workspace = Path(injected_case["workspace_path"])
            self.assertTrue(workspace.is_dir())
            self.assertEqual(
                run_git(workspace, "rev-parse", "HEAD").strip(), self.head_commit
            )
            self.assertIn("# Fix arithmetic", injected_case["diff"])
            self.assertIn("injected regression", injected_case["diff"])
            self.assertIn("return 2", injected_case["injection_diff"])

            predictions = provider.generate_response(injected_case)

            self.assertEqual(predictions, [])
            self.assertIn("injected regression", provider.retrieved_context)
            self.assertIn("# Fix arithmetic", provider.review_prompt)
            self.assertNotIn("ground_truth", provider.review_prompt)
            self.assertEqual(
                injected_case["ground_truth"]["file_path"], "module.py"
            )

        self.assertFalse(workspace.exists())
        self.assertEqual(
            run_git(self.repository, "rev-parse", "HEAD").strip(), self.head_commit
        )
        self.assertIn(
            "return 2",
            (self.repository / "module.py").read_text(encoding="utf-8"),
        )
        self.assertNotIn(
            "injected regression",
            (self.repository / "module.py").read_text(encoding="utf-8"),
        )

    def test_worktree_is_removed_when_provider_raises(self) -> None:
        class FailingProvider(WorkspaceReadingProvider):
            def _request_completion(
                self, _system_prompt: str, _user_prompt: str
            ) -> str:
                if not _system_prompt or not _user_prompt:
                    raise AssertionError("Inference prompts should not be empty.")
                raise RuntimeError("simulated inference failure")

        provider = FailingProvider()
        workspace: Path | None = None
        with self.assertRaisesRegex(RuntimeError, "simulated inference failure"):
            with AppendBugInjector().inject_bug(self.case) as injected_case:
                workspace = Path(injected_case["workspace_path"])
                provider.generate_response(injected_case)

        self.assertIsNotNone(workspace)
        assert workspace is not None
        self.assertFalse(workspace.exists())


if __name__ == "__main__":
    unittest.main()
