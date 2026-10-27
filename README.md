# bug-spotting-analysis

## Run the NumPy evaluation

Run `python eval.py` from the repository root to evaluate the five NumPy pull
requests in `data/cases.json`. Generate that file by running
`python case_generator/git.py`; the generator can also prepare a local
repository checkout under `data/repositories/` when called with
`clone_repository=True`. The evaluation uses the configured Ollama model
(`OLLAMA_BASE_URL` and `OLLAMA_MODEL`, defaulting to the local Ollama server and
`llama3.1`) and writes line- and AST-distance precision/recall metrics with
`delta=2` to `results.json`. AST matching loads the relevant source files from
each case's recorded GitHub commit.

Generated cases use a flat JSON object: case identifiers and repository/commit
fields are at the top level alongside the pull-request `title`, `description`,
and `diff`.

`bug_injection.BugInjector` is the base class for adding synthetic bugs to a
test case. Implementations override `_inject_bug(test_case, repository_path)` to
modify the supplied isolated worktree and return a ground-truth bug report.
`inject_bug(test_case)` is a context manager: it creates a worktree at the PR's
`head_commit_sha`, yields a case whose diff covers the base-to-injected state
and whose `workspace_path` remains available for provider retrieval, then
removes the worktree on context exit. Run inference and scoring inside the
context. The original cloned repository remains unchanged.

Run `python -m unittest discover -s tests -p test_bug_injector_lifecycle.py`
to verify injected diff creation, provider retrieval while the worktree exists,
and cleanup after normal completion or inference failure.

The live NumPy/GitHub integration test exercises `generate_test_cases()` and
bug injection against recent NumPy pull requests. It is opt-in because it
accesses GitHub and clones a repository into a temporary directory:
`$env:RUN_NUMPY_GITHUB_INTEGRATION = "1"; python -m unittest discover -s tests -p test_numpy_bug_injection_integration.py -v`
(PowerShell).
