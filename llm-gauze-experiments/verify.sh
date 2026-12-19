#!/usr/bin/env bash
# Closest practical check of the study's results, with no API key and no model calls:
# re-scores the committed raw reviews of both models, checks that the score tables and printed
# summaries match the committed ones, then runs analyze.py on the re-made tables and checks its
# output (the paper's numbers) against analyze-output.txt.
# Needs Python 3.11+ and the packages in requirements-verify.txt. Run from llm-gauze-experiments/.
set -euo pipefail
cd "$(dirname "$0")"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

for model in qwen3.8-flash glm-5.3-flash; do
  mkdir -p "$out/$model"
  ./exp.sh score results/shehsawarali-"$model"-* --out "$out/$model" 2>/dev/null \
    | grep -v '^wrote ' > "$out/$model/summary.txt"
  for f in scores.csv bug_scores.csv findings.csv summary.txt; do
    cmp "$out/$model/$f" "scores-$model/$f"
  done
  echo "ok: $model score tables and summary match the committed ones"
done

python3 analyze.py "$out/qwen3.8-flash" "$out/glm-5.3-flash" > "$out/analyze-output.txt"
if diff -u analyze-output.txt "$out/analyze-output.txt"; then
  echo "ok: analyze.py output matches analyze-output.txt"
else
  echo "analyze.py output differs from analyze-output.txt (see the diff above)." >&2
  echo "With other package versions than requirements-verify.txt, a last digit can change." >&2
  exit 1
fi
cat analyze-output.txt
