"""Generate inference TestCases from pull requests on GitHub."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
import subprocess
from typing import Any, TypedDict
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


DATA_DIRECTORY = Path(__file__).resolve().parent.parent / "data"


class TestCase(TypedDict, total=False):
    """Flat case data consumed by inference and evaluation."""

    case_id: str
    repository: str
    repository_url: str
    pull_request_number: int
    pull_request_url: str
    changed_file_count: int
    base_commit_sha: str
    head_commit_sha: str
    repository_path: str
    title: str
    description: str
    diff: str
    ground_truth: Any


def load_test_cases(
    dataset_path: Path | str = DATA_DIRECTORY / "cases.json",
) -> list[TestCase]:
    """Load and validate a JSON dataset of test cases."""
    path = Path(dataset_path)
    with path.open(encoding="utf-8") as dataset_file:
        dataset = json.load(dataset_file)

    if not isinstance(dataset, list):
        raise ValueError(f"Test-case dataset must be a JSON array: {path}")

    cases: list[TestCase] = []
    for index, case in enumerate(dataset, start=1):
        if not isinstance(case, dict):
            raise ValueError(f"Test case {index} must be a JSON object.")
        flat_case = {
            key: value
            for key, value in case.items()
            if key not in {"metadata", "pull_request"}
        }
        metadata = case.get("metadata")
        pull_request = case.get("pull_request")
        if metadata is not None:
            if not isinstance(metadata, dict):
                raise ValueError(f"Test case {index} metadata must be an object.")
            flat_case.update(metadata)
        if pull_request is not None:
            if not isinstance(pull_request, dict):
                raise ValueError(
                    f"Test case {index} pull_request must be an object."
                )
            flat_case.update(pull_request)

        for field in (
            "case_id",
            "repository",
            "repository_url",
            "base_commit_sha",
            "head_commit_sha",
            "title",
            "description",
            "diff",
        ):
            if not isinstance(flat_case.get(field), str) or not flat_case[field]:
                raise ValueError(
                    f"Test case {index} must include a non-empty {field}."
                )
        cases.append(flat_case)

    return cases


def _parse_github_repository_url(repository_url: str) -> tuple[str, str]:
    value = repository_url.strip()
    if value.startswith("git@github.com:"):
        path = value.removeprefix("git@github.com:")
    else:
        parsed_url = urlsplit(value)
        if parsed_url.hostname not in {"github.com", "www.github.com"}:
            raise ValueError("repository_url must point to github.com.")
        path = parsed_url.path.lstrip("/")

    parts = path.removesuffix(".git").strip("/").split("/")
    if len(parts) != 2 or not all(parts):
        raise ValueError(
            "repository_url must identify a GitHub repository as owner/repository."
        )
    return parts[0], parts[1]


def _github_get_json(url: str) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "bug-spotting-analysis-case-generator",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise RuntimeError(
            f"GitHub API request failed with HTTP {error.code} for {url}."
        ) from error
    except URLError as error:
        raise RuntimeError(f"Could not reach the GitHub API at {url}: {error.reason}") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"GitHub returned an invalid JSON response for {url}.") from error


def _clone_repository(
    repository_url: str, owner: str, repository: str, data_directory: Path
) -> Path:
    """Create or reuse a shallow repository checkout within the data directory."""
    checkout = data_directory / "repositories" / owner / repository
    checkout.parent.mkdir(parents=True, exist_ok=True)

    if checkout.exists():
        try:
            result = subprocess.run(
                ["git", "-C", str(checkout), "rev-parse", "--show-toplevel"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
        except FileNotFoundError as error:
            raise RuntimeError("Git must be installed to clone repositories.") from error
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Checking the existing repository timed out.") from error
        except subprocess.CalledProcessError as error:
            raise FileExistsError(
                f"Cannot clone repository because {checkout} already exists "
                "and is not a Git checkout."
            ) from error

        repository_root = Path(result.stdout.strip()).resolve()
        if repository_root != checkout.resolve():
            raise FileExistsError(
                f"Cannot use {checkout}: it resolves to a different Git checkout."
            )
        try:
            remote_result = subprocess.run(
                ["git", "-C", str(checkout), "remote", "get-url", "origin"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as error:
            raise RuntimeError("Could not verify the existing Git checkout.") from error
        except subprocess.CalledProcessError as error:
            raise FileExistsError(
                f"Cannot use {checkout}: it has no origin remote."
            ) from error
        try:
            existing_owner, existing_repository = _parse_github_repository_url(
                remote_result.stdout
            )
        except ValueError as error:
            raise FileExistsError(
                f"Cannot use {checkout}: its origin is not the requested GitHub "
                "repository."
            ) from error
        if (
            existing_owner.lower() != owner.lower()
            or existing_repository.lower() != repository.lower()
        ):
            raise FileExistsError(
                f"Cannot use {checkout}: its origin does not match "
                f"{owner}/{repository}."
            )
        return checkout

    try:
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--filter=blob:none",
                "--depth=1",
                "--no-checkout",
                repository_url,
                str(checkout),
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
        )
    except FileNotFoundError as error:
        raise RuntimeError("Git must be installed to clone repositories.") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"Cloning {repository_url} timed out.") from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"Could not clone {repository_url}: {error.stderr.strip()}"
        ) from error

    return checkout


def generate_test_cases(
    repository_url: str,
    number_of_pull_requests: int,
    max_files_changed_per_pull_request: int,
    number_of_test_cases: int,
    clone_repository: bool = False,
    data_directory: Path | str = DATA_DIRECTORY,
) -> list[TestCase]:
    """Fetch recent GitHub PR diffs and convert eligible PRs into TestCases.

    At most ``number_of_pull_requests`` recent PRs are examined. PRs affecting
    more than ``max_files_changed_per_pull_request`` files are skipped, and at
    most ``number_of_test_cases`` eligible PRs are returned. Ground truth is
    intentionally omitted because it cannot be inferred reliably from a PR diff.
    Cases are saved to ``data_directory/cases.json``. If ``clone_repository``
    is true, a shallow checkout is also created in
    ``data_directory/repositories/<owner>/<repository>``.
    """
    if number_of_pull_requests <= 0:
        raise ValueError("number_of_pull_requests must be greater than zero.")
    if max_files_changed_per_pull_request <= 0:
        raise ValueError("max_files_changed_per_pull_request must be greater than zero.")
    if number_of_test_cases < 0:
        raise ValueError("number_of_test_cases must not be negative.")

    owner, repository = _parse_github_repository_url(repository_url)
    output_directory = Path(data_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    if number_of_test_cases == 0:
        _save_cases([], output_directory)
        return []

    repository_path = f"{quote(owner, safe='')}/{quote(repository, safe='')}"
    api_base = f"https://api.github.com/repos/{repository_path}"
    pull_requests: list[Mapping[str, Any]] = []
    page = 1

    while len(pull_requests) < number_of_pull_requests:
        per_page = min(100, number_of_pull_requests - len(pull_requests))
        page_url = (
            f"{api_base}/pulls?state=all&sort=updated&direction=desc"
            f"&per_page={per_page}&page={page}"
        )
        page_data = _github_get_json(page_url)
        if not isinstance(page_data, list):
            raise RuntimeError("GitHub pull-request listing response was not a JSON array.")
        pull_requests.extend(
            item for item in page_data if isinstance(item, Mapping)
        )
        if not page_data:
            break
        page += 1

    cases: list[TestCase] = []
    for pull_request in pull_requests[:number_of_pull_requests]:
        pr_number = pull_request.get("number")
        if isinstance(pr_number, bool) or not isinstance(pr_number, int):
            raise RuntimeError("GitHub pull-request response is missing a valid number.")

        changed_file_count = pull_request.get("changed_files")
        if (
            isinstance(changed_file_count, int)
            and changed_file_count > max_files_changed_per_pull_request
        ):
            continue

        files: list[Mapping[str, Any]] = []
        files_page = 1
        while True:
            files_url = (
                f"{api_base}/pulls/{pr_number}/files"
                f"?per_page=100&page={files_page}"
            )
            files_data = _github_get_json(files_url)
            if not isinstance(files_data, list):
                raise RuntimeError(
                    f"GitHub files response for PR #{pr_number} was not a JSON array."
                )
            files.extend(item for item in files_data if isinstance(item, Mapping))
            if len(files_data) < 100:
                break
            files_page += 1

        if len(files) > max_files_changed_per_pull_request:
            continue

        diff_parts: list[str] = []
        for file_info in files:
            file_path = file_info.get("filename")
            if not isinstance(file_path, str):
                raise RuntimeError(f"GitHub returned a file without a path for PR #{pr_number}.")
            patch = file_info.get("patch")
            if isinstance(patch, str):
                status = file_info.get("status")
                previous_path = file_info.get("previous_filename", file_path)
                old_path = "/dev/null" if status == "added" else f"a/{previous_path}"
                new_path = "/dev/null" if status == "removed" else f"b/{file_path}"
                diff_parts.append(
                    f"diff --git a/{previous_path} b/{file_path}\n"
                    f"--- {old_path}\n+++ {new_path}\n{patch}"
                )
            else:
                diff_parts.append(
                    f"--- {file_path}\n[Diff unavailable for this file.]"
                )

        title = pull_request.get("title")
        body = pull_request.get("body")
        html_url = pull_request.get("html_url")
        base = pull_request.get("base")
        base_commit_sha = base.get("sha") if isinstance(base, Mapping) else None
        if not isinstance(base_commit_sha, str) or not base_commit_sha:
            raise RuntimeError(
                f"GitHub response for PR #{pr_number} is missing base commit SHA."
            )
        head = pull_request.get("head")
        head_commit_sha = head.get("sha") if isinstance(head, Mapping) else None
        if not isinstance(head_commit_sha, str) or not head_commit_sha:
            raise RuntimeError(
                f"GitHub response for PR #{pr_number} is missing head commit SHA."
            )
        case: TestCase = {
            "case_id": f"{owner}/{repository}#{pr_number}",
            "repository": f"{owner}/{repository}",
            "repository_url": f"https://github.com/{owner}/{repository}.git",
            "pull_request_number": pr_number,
            "pull_request_url": html_url if isinstance(html_url, str) else "",
            "changed_file_count": len(files),
            "base_commit_sha": base_commit_sha,
            "head_commit_sha": head_commit_sha,
            "title": title if isinstance(title, str) else "",
            "description": body if isinstance(body, str) else "",
            "diff": "\n\n".join(diff_parts),
        }
        if clone_repository:
            case["repository_path"] = str(
                _clone_repository(
                    case["repository_url"],
                    owner,
                    repository,
                    output_directory,
                )
            )
        cases.append(case)
        if len(cases) >= number_of_test_cases:
            break

    _save_cases(cases, output_directory)
    return cases


def _save_cases(cases: list[TestCase], data_directory: Path) -> None:
    cases_path = data_directory / "cases.json"
    with cases_path.open("w", encoding="utf-8") as cases_file:
        json.dump(cases, cases_file, indent=4)
        cases_file.write("\n")


if __name__ == "__main__":
    generate_test_cases(
        "https://github.com/numpy/numpy",
        20,
        10,
        5,
        clone_repository=True
    )