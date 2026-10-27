"""Base interface for injecting synthetic bugs into pull-request test cases."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import subprocess
from tempfile import TemporaryDirectory

from case_generator.utils import TestCase
from inference.utils import BugReport


class BugInjector(ABC):
    """Inject a bug into a PR head and keep its worktree available for review.

    Implementations modify the supplied isolated worktree and return a
    ground-truth report locating the injected bug. The original cloned
    repository is not checked out or modified.
    """

    @contextmanager
    def inject_bug(self, test_case: TestCase) -> Generator[TestCase, None, None]:
        """Yield an injected case; its ``workspace_path`` lasts until context exit."""
        repository_path = test_case.get("repository_path")
        base_commit_sha = test_case.get("base_commit_sha")
        head_commit_sha = test_case.get("head_commit_sha")
        original_diff = test_case.get("diff")
        if not isinstance(repository_path, str) or not repository_path:
            raise ValueError("Test case must include a non-empty repository_path.")
        if not isinstance(base_commit_sha, str) or not base_commit_sha:
            raise ValueError("Test case must include a non-empty base_commit_sha.")
        if not isinstance(head_commit_sha, str) or not head_commit_sha:
            raise ValueError("Test case must include a non-empty head_commit_sha.")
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

        self._ensure_commit(repository, base_commit_sha)
        self._ensure_commit(repository, head_commit_sha)

        with TemporaryDirectory(prefix="bug-injection-worktree-") as temporary_dir:
            worktree = Path(temporary_dir) / "repository"
            self._run_git(
                repository,
                "worktree",
                "add",
                "--quiet",
                "--detach",
                str(worktree),
                head_commit_sha,
            )
            try:
                ground_truth = self._inject_bug(test_case, worktree)
                self._validate_ground_truth(ground_truth, worktree)

                self._run_git(worktree, "add", "--intent-to-add", "--all")
                injected_diff = self._run_git(
                    worktree,
                    "diff",
                    "--no-ext-diff",
                    "--no-color",
                    base_commit_sha,
                )
                injection_diff = self._run_git(
                    worktree,
                    "diff",
                    "--no-ext-diff",
                    "--no-color",
                    head_commit_sha,
                )
                if not injected_diff or not injection_diff:
                    raise RuntimeError(
                        "Bug injection must produce a change relative to the PR head."
                    )

                yield {
                    **test_case,
                    "original_pr_diff": original_diff,
                    "injection_diff": injection_diff,
                    "diff": injected_diff,
                    "workspace_path": str(worktree),
                    "ground_truth": ground_truth,
                }
            finally:
                self._run_git(
                    repository, "worktree", "remove", "--force", str(worktree)
                )

    def _ensure_commit(self, repository: Path, commit_sha: str) -> None:
        try:
            self._run_git(repository, "cat-file", "-e", f"{commit_sha}^{{commit}}")
        except RuntimeError:
            self._run_git(
                repository,
                "fetch",
                "--quiet",
                "--depth=1",
                "--filter=blob:none",
                "origin",
                commit_sha,
            )
            try:
                self._run_git(
                    repository, "cat-file", "-e", f"{commit_sha}^{{commit}}"
                )
            except RuntimeError as fetch_error:
                raise RuntimeError(
                    f"Commit {commit_sha} is not available in the repository "
                    "after fetching it."
                ) from fetch_error

    @abstractmethod
    def _inject_bug(
        self, test_case: TestCase, repository_path: Path
    ) -> BugReport:
        """Modify the PR-head worktree and report the injected bug location."""

    @staticmethod
    def _validate_ground_truth(ground_truth: BugReport, worktree: Path) -> None:
        if not isinstance(ground_truth, dict):
            raise TypeError("Bug injection must return a bug-report object.")
        file_path = ground_truth.get("file_path")
        lines = ground_truth.get("lines")
        explanation = ground_truth.get("explanation")
        if not isinstance(file_path, str) or not file_path.strip():
            raise ValueError("Ground-truth file_path must be a non-empty string.")

        relative_path = PurePosixPath(file_path)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError("Ground-truth file_path must be repository-relative.")
        target = (worktree / Path(*relative_path.parts)).resolve()
        if not target.is_relative_to(worktree.resolve()) or not target.is_file():
            raise ValueError(
                "Ground-truth file_path must identify a file inside the injected "
                "worktree."
            )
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
        line_count = len(target.read_text(encoding="utf-8").splitlines())
        if any(line > line_count for line in lines):
            raise ValueError(
                f"Ground-truth lines must not exceed the {line_count} lines in "
                f"{file_path}."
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
                timeout=600 if arguments and arguments[0] == "fetch" else 120,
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
