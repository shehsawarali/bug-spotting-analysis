# LLM Bug Detection in a Growing Pull Request

Does an LLM code reviewer miss more bugs as the pull request it reviews gets bigger? We inject known bugs into a real Python project, [llm-gauze](https://github.com/ggeorgovassilis/llm-gauze), stage them as a pull request with a growing number of unchanged files, and score how many bugs two models (Qwen3.8 Flash and GLM 5.3 Flash, in OpenCode) still find.

- **Everything for the experiments** (code, prompts, configs, bug suite, raw results, score tables, analysis) is in [`llm-gauze-experiments/`](llm-gauze-experiments/). Its [README](llm-gauze-experiments/README.md) is the full guide to setting up and rerunning the study.
- **To check the reported results** without an API key: `cd llm-gauze-experiments && ./verify.sh` (needs Python 3.11+ and the packages in `llm-gauze-experiments/requirements-verify.txt`). See [Verifying the results](llm-gauze-experiments/README.md#verifying-the-results).
- **Why the experiment is designed this way:** [`llm-gauze-experiments/rationale.md`](llm-gauze-experiments/rationale.md).
- **Project proposal:** [`proposal.pdf`](proposal.pdf).
