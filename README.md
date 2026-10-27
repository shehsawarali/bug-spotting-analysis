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
modify the supplied isolated worktree and return a ground-truth bug report. The
base class checks out the case's `base_commit_sha`, captures the resulting patch,
appends it to the case's `diff`, and returns the case with its `ground_truth`
report. The original cloned repository remains unchanged.
