"""Generate inference TestCases from pull requests on GitHub."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Any, TypedDict
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


class TestCase(TypedDict, total=False):
    """Case data consumed by the inference prompt builder."""

    case_id: str
    metadata: dict[str, Any]
    pull_request: dict[str, Any]
    ground_truth: Any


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


def generate_test_cases(
    repository_url: str,
    number_of_pull_requests: int,
    max_files_changed_per_pull_request: int,
    number_of_test_cases: int,
) -> list[TestCase]:
    """Fetch recent GitHub PR diffs and convert eligible PRs into TestCases.

    At most ``number_of_pull_requests`` recent PRs are examined. PRs affecting
    more than ``max_files_changed_per_pull_request`` files are skipped, and at
    most ``number_of_test_cases`` eligible PRs are returned. Ground truth is
    intentionally omitted because it cannot be inferred reliably from a PR diff.
    """
    if number_of_pull_requests <= 0:
        raise ValueError("number_of_pull_requests must be greater than zero.")
    if max_files_changed_per_pull_request <= 0:
        raise ValueError("max_files_changed_per_pull_request must be greater than zero.")
    if number_of_test_cases < 0:
        raise ValueError("number_of_test_cases must not be negative.")
    if number_of_test_cases == 0:
        return []

    owner, repository = _parse_github_repository_url(repository_url)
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
        cases.append(
            {
                "case_id": f"{owner}/{repository}#{pr_number}",
                "metadata": {
                    "repository": f"{owner}/{repository}",
                    "pull_request_number": pr_number,
                    "pull_request_url": html_url if isinstance(html_url, str) else "",
                    "changed_file_count": len(files),
                },
                "pull_request": {
                    "title": title if isinstance(title, str) else "",
                    "description": body if isinstance(body, str) else "",
                    "diff": "\n\n".join(diff_parts),
                },
            }
        )
        if len(cases) >= number_of_test_cases:
            break

    return cases

if __name__ == "__main__":
    cases = generate_test_cases("https://github.com/numpy/numpy", 20, 10, 5)
    print(cases)