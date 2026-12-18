#!/usr/bin/env python3
"""Print the headline numbers of the poster and findings from the committed score tables.

Reads scores-qwen3.8-flash/ and scores-glm-5.3-flash/ (hand rulings already applied).
Needs pandas and scipy. Usage, from llm-gauze-experiments/:

    python3 analyze.py                      # the committed tables
    python3 analyze.py <qwen dir> <glm dir> # tables re-made by verify.sh
"""
import sys

import pandas as pd
from scipy import stats

MODELS = {"Qwen3.8 Flash": "scores-qwen3.8-flash", "GLM 5.3 Flash": "scores-glm-5.3-flash"}
LOW = {"B15", "B20", "B33"}  # low-severity bugs, left out of the size comparison


def frac(x):
    return f"{int(x.detected.sum())}/{len(x)}"


def load(folder):
    b = pd.read_csv(f"{folder}/bug_scores.csv", dtype={"first_files": str}).fillna({"first_files": ""})
    s = pd.read_csv(f"{folder}/scores.csv")
    return b, s


def report(name, b, s):
    print(f"\n=== {name} ===")
    one = b[(b.bugs_in_pr == 1) & (b["mode"] == "fulldiff")]
    main = one[one.first_files != "control"]
    ctx_bugs = set(main[main.context_files > 0].bug)
    # Smallest pull request: the bug file, plus its related file if it has one.
    low_n = main.bug.map(lambda x: 2 if x in ctx_bugs else 1)
    small, big = main[main.n == low_n], main[main.n == 34]

    # 1. Unrelated code hides bugs.
    S, B = small[~small.bug.isin(LOW)], big[~big.bug.isin(LOW)]
    rs, rb = S.groupby("bug").detected.mean(), B.groupby("bug").detected.mean()
    lower, higher = int((rb < rs).sum()), int((rb > rs).sum())
    p = stats.binomtest(lower, lower + higher, alternative="greater").pvalue
    print(f"Smallest PR -> 34 files: {frac(S)} -> {frac(B)}; {lower} of {len(rs)} bugs lower, "
          f"{higher} higher (one-sided sign test p = {p:.2g})")
    for sev in ["high", "medium"]:
        print(f"  {sev} severity: {frac(S[S.severity_proposed == sev])} -> {frac(B[B.severity_proposed == sev])}")

    # 2. A related file reveals cross-file bugs.
    def three(x):
        return (x[(x.n == 1) & (x.first_files != "control")],
                x[(x.n == 2) & (x.first_files == "context")],
                x[(x.n == 2) & (x.first_files == "control")])
    alone, rel, unr = three(one[one.evidence_scope == "cross-file"])
    p = stats.fisher_exact([[alone.detected.sum(), len(alone) - alone.detected.sum()],
                            [rel.detected.sum(), len(rel) - rel.detected.sum()]])[1]
    print(f"Cross-file bugs, alone -> + related -> + unrelated: {frac(alone)} -> {frac(rel)} -> {frac(unr)} "
          f"(Fisher, alone vs related, p = {p:.2g})")
    same = one[one.bug.isin(ctx_bugs) & one.evidence_scope.isin(["file", "function"])]
    print("Same-file bugs, same three:", " -> ".join(frac(x) for x in three(same)))

    # 3. Larger pull requests introduce inconsistency.
    def mixed(x):
        r = x.groupby("bug").detected.mean()
        return int(((r > 0) & (r < 1)).sum()), len(r)
    (ms, n_bugs), (mb, _) = mixed(small), mixed(big)
    print(f"Bugs found in some runs but not all: {ms} -> {mb} of {n_bugs}")

    # 4. High-severity bugs are found more often (14-bug pull requests).
    c = b[b.bugs_in_pr == 14]
    per_bug = c.groupby(["bug", "severity_proposed"]).detected.mean().reset_index()
    hi = per_bug[per_bug.severity_proposed == "high"].detected
    med = per_bug[per_bug.severity_proposed == "medium"].detected
    hr = c[c.severity_proposed == "high"].detected.mean()
    mr = c[c.severity_proposed == "medium"].detected.mean()
    print(f"14-bug PRs, high vs medium severity: {hr:.0%} vs {mr:.0%} "
          f"(Mann-Whitney over bugs, p = {stats.mannwhitneyu(hi, med).pvalue:.2g})")

    # Other findings on the poster.
    mid = main[main.n.isin([4, 8, 16])]
    print("Middle sizes (4, 8, 16 files):", ", ".join(frac(mid[mid.n == n]) for n in (4, 8, 16)),
          f"({mid.bug.nunique()} bugs)")
    s14 = s[s.workspace.str.startswith("gauze_all") & ~s.clean]
    fd, ag = s14[s14["mode"] == "fulldiff"], s14[s14["mode"] == "agentic"]
    union = c[c["mode"] == "fulldiff"].groupby(["n", "bug"]).detected.max().groupby("n").sum().mean()
    print(f"14-bug PRs: three single-prompt reviews together find {union:.1f} of 14 for "
          f"${3 * fd.cost_usd.mean():.3f}; one agent review {ag.detected.mean():.1f} for ${ag.cost_usd.mean():.3f}")
    print(f"  bugs found of {14 * len(ag)}: agent {int(ag.detected.sum())}, single prompt {int(fd.detected.sum())}")
    return c.groupby("bug").detected.mean()


def main():
    folders = dict(zip(MODELS, sys.argv[1:3])) if len(sys.argv) == 3 else MODELS
    rates = {name: report(name, *load(folder)) for name, folder in folders.items()}
    rho = stats.spearmanr(*[rates[n].sort_index() for n in MODELS]).statistic
    print(f"\nPer-bug detection in 14-bug PRs, Qwen vs GLM: Spearman rho = {rho:.2f}")


if __name__ == "__main__":
    main()
