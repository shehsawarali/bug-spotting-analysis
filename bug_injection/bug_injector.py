"""Base interface for injecting synthetic bugs into pull-request test cases."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from case_generator.utils import TestCase
from inference.utils import BugReport


class BugInjector(ABC):
    """Inject a bug into a case's base commit and add it to the case diff.

    Implementations modify the supplied isolated repository worktree and return
    a ground-truth report locating the injected bug. The original cloned
    repository is not checked out or modified.
    """

    def inject_bug(self, test_case: TestCase) -> TestCase:
        """Return a copy of ``test_case`` with the injected diff and ground truth."""
        repository_path = test_case.get("repository_path")
        base_commit_sha = test_case.get("base_commit_sha")
        original_diff = test_case.get("diff")
        if not isinstance(repository_path, str) or not repository_path:
            raise ValueError("Test case must include a non-empty repository_path.")
        if not isinstance(base_commit_sha, str) or not base_commit_sha:
            raise ValueError("Test case must include a non-empty base_commit_sha.")
        if not isinstance(original_diff, str):
            raise ValueError("Test case must include diff text.")

        repository = Path(repository_path).resolve()
        if not repository.is_dir():
            raise FileNotFoundError(
                f"Test-case repository checkout does not exist: {repository}"
            )
        repository_root = self._run_git(repository, "rev-parse", "--show-toplevel")
        if Path(repository_root.strip()).resolve() != repository:
            raise ValueError(
                f"Test-case repository_path is not a Git repository root: {repository}"
            )

        with TemporaryDirectory(prefix="bug-injection-worktree-") as temporary_dir:
            worktree = Path(temporary_dir) / "repository"
            self._run_git(
                repository,
                "worktree",
                "add",
                "--quiet",
                "--detach",
                str(worktree),
                base_commit_sha,
            )
            try:
                ground_truth = self._inject_bug(test_case, worktree)
                self._validate_ground_truth(ground_truth)

                # Include newly created files in the patch; this index is only
                # part of the disposable worktree.
                self._run_git(worktree, "add", "--intent-to-add", "--all")
                injected_diff = self._run_git(
                    worktree,
                    "diff",
                    "--no-ext-diff",
                    "--no-color",
                    "--binary",
                    base_commit_sha,
                )
                if not injected_diff:
                    raise RuntimeError(
                        "Bug injection did not produce a diff from the base commit."
                    )

                combined_diff = "\n\n".join(
                    part for part in (original_diff, injected_diff) if part
                )
                return {
                    **test_case,
                    "diff": combined_diff,
                    "ground_truth": ground_truth,
                }
            finally:
                self._run_git(
                    repository, "worktree", "remove", "--force", str(worktree)
                )

    @abstractmethod
    def _inject_bug(
        self, test_case: TestCase, repository_path: Path
    ) -> BugReport:
        """Modify the worktree and report the injected bug's location."""

    @staticmethod
    def _validate_ground_truth(ground_truth: BugReport) -> None:
        if not isinstance(ground_truth, dict):
            raise TypeError("Bug injection must return a bug-report object.")
        file_path = ground_truth.get("file_path")
        lines = ground_truth.get("lines")
        explanation = ground_truth.get("explanation")
        if not isinstance(file_path, str) or not file_path.strip():
            raise ValueError("Ground-truth file_path must be a non-empty string.")
        if (
            not isinstance(lines, list)
            or not lines
            or any(
                isinstance(line, bool) or not isinstance(line, int) or line < 1
                for line in lines
            )
        ):
            raise ValueError(
                "Ground-truth lines must be a non-empty list of positive integers."
            )
        if not isinstance(explanation, str) or not explanation.strip():
            raise ValueError("Ground-truth explanation must be a non-empty string.")

    @staticmethod
    def _run_git(repository: Path, *arguments: str) -> str:
        try:
            result = subprocess.run(
                ["git", "-C", str(repository), *arguments],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
        except FileNotFoundError as error:
            raise RuntimeError("Git must be installed to inject bugs.") from error
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Git command timed out during bug injection.") from error
        except subprocess.CalledProcessError as error:
            raise RuntimeError(
                f"Git command failed during bug injection: {error.stderr.strip()}"
            ) from error
        return result.stdout
