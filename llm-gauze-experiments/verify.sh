#!/usr/bin/env bash
# Closest practical check of the study's results, with no API key and no model calls:
# re-scores the committed raw reviews of both models, checks the tables match the committed
# ones, then prints every number the paper reports, from the re-made tables and the raw reviews.
# Needs Python 3.9+, pandas, scipy and statsmodels. Run from llm-gauze-experiments/.
set -euo pipefail
cd "$(dirname "$0")"
out="$(mktemp -d)"

for model in qwen3.8-flash glm-5.3-flash; do
  ./exp.sh score results/shehsawarali-"$model"-* --out "$out/$model" > /dev/null
  for f in scores.csv bug_scores.csv findings.csv; do
    cmp "$out/$model/$f" "scores-$model/$f"
  done
  echo "ok: $model score tables match the committed ones"
done

python3 analyze.py "$out/qwen3.8-flash" "$out/glm-5.3-flash"
