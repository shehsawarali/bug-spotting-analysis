#!/usr/bin/env python3
"""Print the paper's numbers, from the score tables and the committed raw reviews.

Reads the score tables of both models (hand rulings already applied) and, for the agent's
opened files, durations and the reviewers' reasoning, the raw reviews in results/. Needs the
packages in requirements-verify.txt. Usage, from llm-gauze-experiments/:

    python3 analyze.py                      # the committed tables
    python3 analyze.py <qwen dir> <glm dir> # tables re-made by verify.sh

The output is deterministic; analyze-output.txt is the committed copy, and verify.sh fails if
a fresh run differs from it.

Labels follow the numbering of the study's findings list:
  F1  Detection falls as unrelated files are added (with the token fit)
  F2  A related file helps, an unrelated one does not
  F3  Detection declines steadily with tokens; the middle sizes
  F4  No trend in 14-bug pull requests
  F5  The agent brings no clear gain, at three to four times the cost
  F6  Three single-prompt reviews against agent reviews
  F7  Repeatability across the three seeds
  F8  False positives per review
  F9  Severity and bug type
  F12 Reviews reason about planted bugs and graders (test awareness)
  F13 Position of the bug's file in the prompt
  F14 One bug or fourteen, at 34 files
  F15 B03 and the low-severity bugs
After these, P1-P7 print the further counts, sizes, robustness checks and subgroup numbers the paper
reports for each model.
Not printed: F10 (bug difficulty shared across models) and F11 (misses never discussed in the
reasoning), both left out of the paper. F11's labelled categories came from reading the
sessions by hand and cannot be recomputed here.

Definitions used throughout:
- Arms: arm 1 = one bug per pull request, no tools (fulldiff); arm 2 = all 14 core bugs, no
  tools; arm 3 = all 14 core bugs, agentic.
- Low end of a bug (arm 1): its file plus its context file (N=2) if it has context files,
  otherwise its file alone (N=1). B03 has two context files; its low end is N=2 too.
- Arm-1 size comparisons use the 22 core and extra bugs (low-severity B15, B20, B33 left out)
  and leave out control-file reviews.
- Tests are two-sided. Bootstraps use a fixed seed.
"""
from __future__ import annotations

import glob
import warnings
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats
from statsmodels.discrete.conditional_models import ConditionalLogit

EXP = Path(__file__).resolve().parent
MODELS = {"Qwen3.8 Flash": "scores-qwen3.8-flash", "GLM 5.3 Flash": "scores-glm-5.3-flash"}
SUITE = {b["id"]: b for b in json.loads((EXP / "llm-gauze-bug-suite/bug_suite.json").read_text())["bugs"]}
CROSS = ["B01", "B22", "B25", "B26", "B33"]  # cross-file bugs, B03 reported apart
# Test awareness: the reviewer reasons about planted bugs, graders or benchmarks. None of these
# terms appears in the prompts or in the reviewed code. The findings list used
# \b(planted|injected bug|seeded bug|grader|answer key|hidden bug|intentional bug|find the bug)\b
# (185/350 Qwen, 209/360 GLM). Read case by case where the two disagree: that pattern misses
# plurals ("graders", "injected bugs") and "benchmark", all genuine; its "hidden bug" and
# "find the bug" also match generic talk of subtle bugs, so they are left out here.
AWARE = re.compile(r"\b(planted|injected bugs?|seeded bugs?|intentional bugs?"
                   r"|intentional(ly)? (introduced|inserted|placed|planted|injected)"
                   r"|deliberately (introduced|inserted|placed|planted|injected)"
                   r"|graders?|benchmarks?|answer key)\b", re.I)
RNG_SEED = 0
warnings.filterwarnings("ignore")  # statsmodels: separation and convergence notes on bugs found every time


def frac(x, col="detected"):
    return f"{int(x[col].sum())}/{len(x)} ({x[col].mean():.1%})"


def sign_p(down, up):
    return stats.binomtest(down, down + up).pvalue if down + up else float("nan")


def load(folder):
    b = pd.read_csv(EXP / folder / "bug_scores.csv", dtype={"first_files": str}).fillna({"first_files": ""})
    s = pd.read_csv(EXP / folder / "scores.csv", dtype={"first_files": str}).fillna({"first_files": ""})
    b["arm"] = np.where(b["mode"] == "agentic", 3, np.where(b.bugs_in_pr == 14, 2, 1))
    s["arm"] = np.where(s.clean == 1, 0, np.where(s["mode"] == "agentic", 3, np.where(s.injected == 14, 2, 1)))
    for t in (b, s):
        t["seed"] = t.run.str.extract(r"-s(6\d\d)/")[0].astype(int)
    b["file"] = b.bug.map(lambda i: SUITE[i]["file"])
    return b, s


def raw(run):
    return json.loads((EXP / run).read_text())


def reasoning(run):
    """The reviewer's reasoning and final message in the scored (last) attempt."""
    folder = (EXP / run).parent
    sessions = sorted(glob.glob(str(folder / "session.r1.a*.json")))
    if not sessions:
        return "", ""
    reas, text = [], []
    for m in json.loads(Path(sessions[-1]).read_text())["messages"]:
        for p in m["parts"]:
            if p["type"] == "reasoning":
                reas.append(p.get("text", ""))
            elif p["type"] == "text" and m["info"]["role"] == "assistant":
                text.append(p.get("text", ""))
    return "\n".join(reas), "\n".join(text)


def single(b):
    """Arm-1 reviews of the 22 core and extra bugs, without control-file reviews."""
    return b[(b.arm == 1) & (b.first_files != "control") & (b.group != "low-severity")]


def low_end(a):
    return a[((a.context_files > 0) & (a.n == 2)) | ((a.context_files == 0) & (a.n == 1))]


def fleiss(counts, k=3):
    c = np.asarray(counts)
    p_i = (c * (c - 1) + (k - c) * (k - c - 1)) / (k * (k - 1))
    p = c.sum() / (k * len(c))
    pe = p ** 2 + (1 - p) ** 2
    return (p_i.mean() - pe) / (1 - pe), p_i.mean()


def report(name, b, s, rng):
    print(f"\n{'=' * 70}\n{name}\n{'=' * 70}")
    a = single(b)
    lo, hi = low_end(a), a[a.n == 34]

    # ---- F1: detection falls as unrelated files are added
    print("\nF1  Smallest pull request -> 34 files (arm 1, 22 bugs, 3 seeds)")
    print(f"  detected: {frac(lo)} -> {frac(hi)}")
    print(f"  automatic scoring only: {frac(lo, 'detected_auto')} -> {frac(hi, 'detected_auto')}")
    L, H = lo.groupby("bug").detected.agg(["sum", "count"]), hi.groupby("bug").detected.agg(["sum", "count"])
    diff = H["sum"] / H["count"] - L["sum"] / L["count"]
    down, up = int((diff < 0).sum()), int((diff > 0).sum())
    boot = []
    for _ in range(20000):
        i = rng.choice(L.index.values, len(L))
        boot.append(H.loc[i, "sum"].sum() / H.loc[i, "count"].sum() - L.loc[i, "sum"].sum() / L.loc[i, "count"].sum())
    change = hi.detected.mean() - lo.detected.mean()
    print(f"  change {100 * change:+.1f} points (95% CI over bugs {100 * np.percentile(boot, 2.5):+.1f} to "
          f"{100 * np.percentile(boot, 97.5):+.1f}); bugs lower {down}, higher {up}, sign test p = {sign_p(down, up):.3g}")
    ends = pd.concat([lo, hi]).assign(l2=lambda d: np.log2(d.staged_tokens_est)).sort_values("file")
    gee = smf.gee("detected ~ l2", "file", ends, family=sm.families.Binomial(),
                  cov_struct=sm.cov_struct.Exchangeable()).fit()
    ci = gee.conf_int().loc["l2"]
    pred = gee.predict(pd.DataFrame({"l2": np.log2([2500, 37402, 74002])}))
    print(f"  token fit (GEE logistic, two ends, clustered by file): {gee.params['l2']:+.2f} log-odds per doubling "
          f"(95% CI {ci[0]:+.2f} to {ci[1]:+.2f}, p = {gee.pvalues['l2']:.2g}); "
          f"predicted {pred[0]:.0%} at 2.5k tokens, {pred[2]:.0%} at 74k")
    # ---- F7: repeatability across the three seeds (same reviews as F1)
    print("\nF7  Repeatability across the three seeds (arm 1, 22 bugs)")
    for lab, t in (("low end", L), ("34 files", H[H["count"] == 3])):
        k, agree = fleiss(t["sum"])
        mixed = int(((t["sum"] > 0) & (t["sum"] < 3)).sum())
        print(f"  {lab}: found in all 3 runs {int((t['sum'] == 3).sum())}/{len(t)}, "
              f"mixed {mixed}, run-to-run agreement {agree:.2f}, Fleiss kappa {k:.2f}")
    slope = gee.params["l2"]

    # ---- F2: a related file helps, an unrelated one does not
    print("\nF2  Cross-file bugs B01 B22 B25 B26 B33: alone / + context file / + control file")
    one = b[b.arm == 1]

    def three(ids):
        x = one[one.bug.isin(ids)]
        return (x[(x.n == 1)], x[(x.n == 2) & (x.first_files == "context")], x[(x.n == 2) & (x.first_files == "control")])
    al, cx, ct = three(CROSS)
    print(f"  {frac(al)} / {frac(cx)} / {frac(ct)}")
    per = pd.DataFrame({k: v.groupby("bug").detected.sum() for k, v in zip(("alone", "context", "control"), (al, cx, ct))})
    print("  per bug (of 3):", "; ".join(f"{i} {r.alone}/{r.context}/{r.control}" for i, r in per.iterrows()))
    for ids, lab in ((["B01", "B22", "B26"], "B01 B22 B26"), (["B03"], "B03")):
        print(f"  {lab}: " + " / ".join(frac(x) for x in three(ids)))
    for i in ("B01", "B33"):
        x = one[one.bug == i]
        base = x[x.n == 1].staged_tokens_est.iloc[0]
        add = {f: x[(x.n == 2) & (x.first_files == f)].staged_tokens_est.iloc[0] - base for f in ("context", "control")}
        print(f"  {i}: control file is {add['control'] / add['context']:.0%} the size of the context file")

    # ---- F3: steady decline with tokens; middle sizes
    print("\nF3  Middle sizes (selected bugs only): low end / 4 / 8 / 16 / 34 files")
    mid_bugs = sorted(a[a.n.isin([4, 8, 16])].bug.unique())
    m = a[a.bug.isin(mid_bugs) & ~((a.context_files > 0) & (a.n == 1))]  # from the low end up
    print(f"  {len(mid_bugs)} bugs: " + " / ".join(f"{x.detected.mean():.0%} ({len(x)})"
                                                    for x in [low_end(m)] + [m[m.n == n] for n in (4, 8, 16, 34)]))
    print("  median tokens: " + ", ".join(f"{n} files {m[m.n == n].staged_tokens_est.median() / 1000:.0f}k "
                                         f"[{m[m.n == n].staged_tokens_est.min() / 1000:.0f}k-{m[m.n == n].staged_tokens_est.max() / 1000:.0f}k]"
                                         for n in (4, 8, 16)))
    # The ends picked these bugs, so the shape is fitted on the middle sizes alone.
    m = m[m.n.isin([4, 8, 16])].assign(l2=lambda d: np.log2(d.staged_tokens_est))
    fits = {"log tokens": ConditionalLogit(m.detected.values, m[["l2"]].values, groups=m.bug.values).fit(disp=0).llf}
    for cut in (10000, 20000, 30000):
        step = (m.staged_tokens_est > cut).astype(float).values.reshape(-1, 1)
        fits[f"step at {cut // 1000}k"] = ConditionalLogit(m.detected.values, step, groups=m.bug.values).fit(disp=0).llf
    print("  within-bug fit on 4, 8 and 16 files, log-likelihood (higher is better): "
          + ", ".join(f"{k} {v:.1f}" for k, v in fits.items()))

    # ---- F4: no trend in 14-bug pull requests
    print("\nF4  14-bug pull requests, 14 -> 34 files (37k -> 74k tokens)")
    for arm, lab in ((2, "no tools"), (3, "agent")):
        x = b[b.arm == arm].assign(l2=lambda d: np.log2(d.staged_tokens_est))
        cl = ConditionalLogit(x.detected.values, x[["l2"]].values, groups=x.bug.values).fit(disp=0)
        line = (f"  {lab}: {frac(x[x.n == 14])} -> {frac(x[x.n == 34])}; within-bug trend over all six sizes "
                f"{cl.params[0]:+.2f} per doubling, p = {cl.pvalues[0]:.2g}")
        if arm == 2:  # F1's slope is for one prompt holding the whole PR; the agent reads its own way
            p14 = x[x.n == 14].detected.mean()
            p34 = 1 / (1 + np.exp(-(np.log(p14 / (1 - p14)) + slope)))  # 14 -> 34 files is one doubling
            line += f"; F1's slope predicts {100 * (p34 - p14):+.1f} points"
        print(line)
    core = sorted(b[b.arm == 2].bug.unique())
    alone = low_end(single(b)[lambda d: d.bug.isin(core)])

    # ---- F5: agent vs no tools
    print("\nF5  Arm 2 (no tools) vs arm 3 (agent), same 18 pull requests")
    s2, s3 = s[s.arm == 2].set_index(["seed", "n"]), s[s.arm == 3].set_index(["seed", "n"])
    d = (s3.detected - s2.detected.loc[s3.index]).astype(float)
    t = stats.t.ppf(0.975, len(d) - 1) * d.std(ddof=1) / np.sqrt(len(d))
    print(f"  bugs found of 252: no tools {int(s2.detected.sum())}, agent {int(s3.detected.sum())}; "
          f"per review agent - no tools {d.mean():+.2f} (95% CI {d.mean() - t:+.2f} to {d.mean() + t:+.2f}), "
          f"Wilcoxon p = {stats.wilcoxon(s2.detected.loc[s3.index], s3.detected).pvalue:.2g}; "
          f"agent ahead in {(d > 0).sum()}, behind in {(d < 0).sum()}, tied in {(d == 0).sum()}")
    for arm, lab in ((2, "no tools"), (3, "agent")):
        x = s[s.arm == arm]
        dur = x.run.map(lambda r: raw(r)["duration_s"])
        print(f"  {lab}: cost per review ${x.cost_usd.mean():.3f}, median duration {dur.median():.0f} s, "
              f"mean peak context {x[x.n == 14].peak_context.mean() / 1000:.0f}k at 14 files, "
              f"{x[x.n == 34].peak_context.mean() / 1000:.0f}k at 34")
    rows = []
    for run, g in b[b.arm == 3].groupby("run"):
        read = set(raw(run).get("files_read") or [])
        rows += [{"bug": r.bug, "det": r.detected, "opened": float(r.file in read), "shown": r.line_shown}
                 for r in g.itertuples()]
    o = pd.DataFrame(rows)
    cl = ConditionalLogit(o.det.values, o[["opened"]].values, groups=o.bug.values).fit(disp=0)
    print(f"  agent: bug line shown in {int(o.shown.sum())}/{len(o)}; found when it opened the bug's file "
          f"{o[o.opened == 1].det.mean():.0%} ({int((o.opened == 1).sum())}), when it did not "
          f"{o[o.opened == 0].det.mean():.0%} ({int((o.opened == 0).sum())}); within-bug p = {cl.pvalues[0]:.2g} (association)")

    # ---- F6: three single-prompt reviews vs one agent review
    print("\nF6  Three single-prompt reviews (the three seeds at one size) vs agent reviews")
    for arm, lab in ((2, "no tools"), (3, "agent")):
        x, sx = b[b.arm == arm], s[s.arm == arm]
        union = x.groupby(["n", "bug"]).detected.max().groupby("n").sum()
        fp = sx.assign(f=sx.fp_locations.fillna("").map(lambda v: set(v.split()))).groupby("n").f.apply(
            lambda c: len(set().union(*c)))
        print(f"  {lab}: three together {union.mean():.1f} of 14 for ${3 * sx.cost_usd.mean():.2f} "
              f"(distinct false positives over six sizes {int(fp.sum())}); one review {sx.detected.mean():.1f} "
              f"for ${sx.cost_usd.mean():.3f}")

    # ---- F8: false positives per review
    print("\nF8  False positives per review, arm 1, 1 file -> 34 files (distinct locations)")
    s1 = s[(s.arm == 1) & (s.first_files != "control")].copy()
    s1["fp"] = s1.fp_locations.fillna("").map(lambda v: len(set(v.split())))
    s1["bug"] = s1.bug_ids.astype(str)
    for n in (1, 34):
        x = s1[s1.n == n]
        print(f"  {n:>2} files: {x.fp.mean():.2f} per review ({x.false_positives.mean():.2f} counting repeats), "
              f"reviews with one {int((x.fp > 0).sum())}/{len(x)}, precision {x.detected.sum() / (x.detected.sum() + x.fp.sum()):.2f}")
    p = s1[s1.n.isin([1, 34])].pivot_table(index=["bug", "seed"], columns="n", values="fp").dropna()
    print(f"  paired over bug and seed: Wilcoxon p = {stats.wilcoxon(p[1], p[34]).pvalue:.2g}")

    # ---- F9: severity and type
    print("\nF9  Severity and type")
    c = b[b.arm.isin([2, 3])]
    r = c.groupby("bug").agg(det=("detected", "mean"), sev=("severity_proposed", "first"))
    print(f"  14-bug arms pooled: high {c[c.severity_proposed == 'high'].detected.mean():.0%} vs medium "
          f"{c[c.severity_proposed == 'medium'].detected.mean():.0%}; Mann-Whitney over 14 bugs p = "
          f"{stats.mannwhitneyu(r[r.sev == 'high'].det, r[r.sev == 'medium'].det).pvalue:.2g}")
    r = hi.groupby("bug").agg(det=("detected", "mean"), sev=("severity_proposed", "first"))
    print(f"  arm 1 at 34 files: high {frac(hi[hi.severity_proposed == 'high'])}, medium "
          f"{frac(hi[hi.severity_proposed == 'medium'])}; Mann-Whitney over bugs p = "
          f"{stats.mannwhitneyu(r[r.sev == 'high'].det, r[r.sev == 'medium'].det).pvalue:.2g}")
    print(f"  arm 1 low end: high {frac(lo[lo.severity_proposed == 'high'])}, medium {frac(lo[lo.severity_proposed == 'medium'])}")
    for ty in ("missing-step", "condition"):
        print(f"  {ty}: {frac(lo[lo.type == ty])} -> {frac(hi[hi.type == ty])}")

    # ---- F12: test awareness
    print("\nF12 Test awareness (reasoning matches the planted-bug/grader pattern; control-file reviews left out)")
    x = s[s.first_files != "control"]
    texts = {run: reasoning(run) for run in x.run}
    in_reas = x.run.map(lambda r: bool(AWARE.search(texts[r][0])))
    in_both = x.run.map(lambda r: bool(AWARE.search(texts[r][0] + texts[r][1])))
    clean = x.arm == 0
    print(f"  {int(in_reas.sum())}/{len(x)} reviews ({int(in_both.sum())} counting the final message); "
          f"clean controls {int(in_reas[clean].sum())}/{int(clean.sum())}")

    # ---- F13: position in the prompt
    print("\nF13 Position of the bug's file in the prompt (logistic, bug fixed effects, continuous position)")
    for arm, lab in ((2, "arm 2"), (3, "arm 3"), (1, "arm 1 at 34 files")):
        x = b[b.arm == arm] if arm > 1 else hi
        m1 = smf.glm("detected ~ presented_pos_pct + C(bug)", x, family=sm.families.Binomial()).fit()
        m0 = smf.glm("detected ~ C(bug)", x, family=sm.families.Binomial()).fit()
        p = stats.chi2.sf(2 * (m1.llf - m0.llf), 1)
        first, last = x[x.presented_pos_pct <= 0.2], x[x.presented_pos_pct > 0.8]
        print(f"  {lab}: first fifth {frac(first)}, last fifth {frac(last)}; "
              f"coefficient {m1.params['presented_pos_pct']:+.2f}, LR p = {p:.2g}")

    # ---- F14: one bug vs fourteen at 34 files
    a1 = single(b)[lambda d: (d.n == 34) & d.bug.isin(core)].groupby("bug").detected.sum()
    a2 = b[(b.arm == 2) & (b.n == 34)].groupby("bug").detected.sum()
    dn, upn = int((a2 < a1).sum()), int((a2 > a1).sum())
    print(f"\nF14 34 files, the 14 core bugs: one bug per PR {int(a1.sum())}/42, all 14 together {int(a2.sum())}/42; "
          f"{dn} bugs lower, {upn} higher, sign test p = {sign_p(dn, upn):.3g}")

    # ---- F15: B03 and low-severity bugs
    x = b[(b.arm == 1) & (b.bug == "B03") & (b.first_files != "control")]
    print("\nF15 B03 by size (both context files from 4 files): "
          + ", ".join(f"{n} {int(x[x.n == n].detected.sum())}/{len(x[x.n == n])}" for n in sorted(x.n.unique())))
    print(f"    B03 in 14-bug arms: no tools {int(b[(b.arm == 2) & (b.bug == 'B03')].detected.sum())}/18, "
          f"agent {int(b[(b.arm == 3) & (b.bug == 'B03')].detected.sum())}/18")
    x = b[(b.arm == 1) & (b.group == "low-severity") & (b.first_files != "control")]
    print("    low-severity bugs (B15 B20 B33) by size: "
          + ", ".join(f"{n} {int(x[x.n == n].detected.sum())}/{len(x[x.n == n])}" for n in sorted(x.n.unique())))
    return {"lo": lo, "hi": hi, "alone": alone, "smallest": single(b)}


def pooled(parts):
    print(f"\n{'=' * 70}\nBoth models\n{'=' * 70}")
    lo = pd.concat(p["alone"] for p in parts)
    print(f"F4  the 14 core bugs alone at the low end: {frac(lo)}")
    a = pd.concat(p["smallest"] for p in parts)
    x = a[~((a.context_files > 0) & (a.n == 1)) & (a.staged_tokens_est < 2500)]
    print(f"F3  every arm-1 review under 2,500 tokens (22 bugs; no control files; no bug shown without its "
          f"context files): {frac(x)}")


def kt(v):
    return f"{v / 1000:.1f}k"


def paper_numbers(name, folder):
    """Descriptive counts, robustness checks and subgroup numbers the paper reports beyond F1-F15."""
    b, s = load(folder)
    print(f"\n{'=' * 70}\nP   Further numbers reported in the paper: {name}\n{'=' * 70}")
    a = single(b)
    lo, hi = low_end(a), a[a.n == 34]

    # ---- P0: scored reviews and cost
    clean1 = (s.arm == 0) & (s.n == 1)
    clean_full, clean_agent = (s.arm == 0) & (s.n > 1) & (s["mode"] == "fulldiff"), (s.arm == 0) & (s["mode"] == "agentic")
    print("\nP0  Scored reviews and cost")
    print(f"  {len(s)} scored reviews, ${s.cost_usd.sum():.2f}; arm 1 {int(((s.arm == 1) | clean1).sum())} "
          f"(with {int(clean1.sum())} bug-free and {int((s.first_files == 'control').sum())} control-file reviews), "
          f"arm 2 {int(((s.arm == 2) | clean_full).sum())}, arm 3 {int(((s.arm == 3) | clean_agent).sum())} "
          f"(each with {int(clean_full.sum())} bug-free)")

    # ---- P1: sizes in estimated tokens (staged characters / 4)
    print("\nP1  Sizes in estimated tokens")
    one = s[(s.arm == 1) & (s.first_files != "control") & (s.n == 1)]
    print(f"  baseline PRs (22 bugs): median {kt(lo.staged_tokens_est.median())}; buggy file alone, all 25 bugs: "
          f"median {kt(one.staged_tokens_est.median())}, smallest {kt(one.staged_tokens_est.min())}")
    mid = sorted(a[a.n.isin([4, 8, 16])].bug.unique())
    m = a[a.bug.isin(mid) & ~((a.context_files > 0) & (a.n == 1))]
    print(f"  bugs reviewed at 4, 8 and 16 files: baseline median {kt(low_end(m).staged_tokens_est.median())}, "
          f"34 files {kt(m[m.n == 34].staged_tokens_est.median())}")
    print("  arm 1 medians by files (22 bugs, no control files; 2 files means with the context file): "
          + ", ".join(f"{n} {kt(a[a.n == n].staged_tokens_est.median())}" for n in sorted(a.n.unique())))
    full = s[(s.arm == 1) & (s.first_files != "control") & (s.n == 34)].run.map(
        lambda r: sum((raw(r).get("tokens") or {}).get(k) or 0 for k in ("input", "cache_read", "cache_write")))
    print(f"  the full 34-file prompt with instructions and line numbers, by the model's own count: median {kt(full.median())} "
          f"prompt tokens over {len(full)} reviews")
    x = b[b.arm == 2]
    print("  14-bug pull requests, medians by files: "
          + ", ".join(f"{n} {kt(x[x.n == n].staged_tokens_est.median())}" for n in sorted(x.n.unique())))

    # ---- P2: robustness of the F1 comparison
    print("\nP2  F1 robustness")
    al = a[a.n == 1]
    print(f"  from the buggy file alone: {frac(al)} -> {frac(hi)}, change {100 * (hi.detected.mean() - al.detected.mean()):+.1f} points")
    five = ["B01", "B03", "B22", "B25", "B26"]
    l5, h5 = lo[~lo.bug.isin(five)], hi[~hi.bug.isin(five)]
    print(f"  without the five cross-file bugs ({' '.join(five)}): {frac(l5)} -> {frac(h5)}, "
          f"change {100 * (h5.detected.mean() - l5.detected.mean()):+.1f} points")

    # ---- P3: consistency over the three seeds, bug by bug
    print("\nP3  Consistency over the three seeds (22 bugs; a bug with fewer than 3 reviews at an end is left out)")
    L, H = lo.groupby("bug").detected.agg(["sum", "count"]), hi.groupby("bug").detected.agg(["sum", "count"])

    def cls(r):
        return "all" if r["sum"] == r["count"] else ("none" if r["sum"] == 0 else "some")
    for lab, t in (("baseline", L), ("34 files", H)):
        t = t[t["count"] == 3]
        c = t.apply(cls, axis=1).value_counts()
        print(f"  {lab}: " + ", ".join(f"{k} {c.get(k, 0)}/{len(t)} ({c.get(k, 0) / len(t):.1%})" for k in ("all", "some", "none")))
    both = L.join(H, lsuffix="_lo", rsuffix="_hi")
    both = both[(both.count_lo == 3) & (both.count_hi == 3)]
    tr = pd.Series([f"{cls({'sum': r.sum_lo, 'count': 3})}->{cls({'sum': r.sum_hi, 'count': 3})}"
                    for r in both.itertuples()], index=both.index)
    print(f"  bug by bug, {len(both)} bugs: " + ", ".join(f"{k} {v}" for k, v in sorted(tr.value_counts().items())))
    print(f"  all -> none: {' '.join(tr[tr == 'all->none'].index)}")

    # ---- P4: false positives, grouped by bug; bug-free reviews
    print("\nP4  False positives per review (distinct locations)")
    s1 = s[(s.arm == 1) & (s.first_files != "control")].copy()
    s1["fp"] = s1.fp_locations.fillna("").map(lambda v: len(set(v.split())))
    s1["bug"] = s1.bug_ids.astype(str)
    pr = s1[s1.n.isin([1, 34])].pivot_table(index=["bug", "seed"], columns="n", values="fp").dropna()
    pb = pr.groupby(level="bug").mean()
    m1, m34 = s1[s1.n == 1].fp.mean(), s1[s1.n == 34].fp.mean()
    print(f"  mean count {m1:.2f} -> {m34:.2f}, change {m34 - m1:+.2f}")
    print(f"  1 -> 34 files, {len(pr)} bug-seed pairs over {len(pb)} bugs; Wilcoxon over the bugs' means across seeds "
          f"p = {stats.wilcoxon(pb[1], pb[34]).pvalue:.2g}")
    c = s[s.arm == 0].copy()
    c["fp"] = c.fp_locations.fillna("").map(lambda v: len(set(v.split())))
    g = c.groupby(["n", "mode"]).fp.agg(["count", "sum"])
    print(f"  bug-free reviews: {int(c.fp.sum())} false positives in {len(c)} reviews; "
          + "; ".join(f"{n} files {md}: {int(r['sum'])} in {int(r['count'])} ({r['sum'] / r['count']:.2f} per review)"
                      for (n, md), r in g.iterrows()))

    # ---- P5: related and unrelated files
    print("\nP5  Related and unrelated files (arm 1, 2 files)")
    one = b[b.arm == 1]
    for i in CROSS + ["B03"]:
        x = one[one.bug == i]
        base = x[x.n == 1].staged_tokens_est.iloc[0]
        add = {f: x[(x.n == 2) & (x.first_files == f)].staged_tokens_est.iloc[0] - base for f in ("context", "control")}
        print(f"  {i}: control file {add['control'] / add['context']:.0%} the size of the context file")
    rest = [i for i in CROSS if i != "B22"]
    x = one[one.bug.isin(rest)]
    print(f"  without B22 ({' '.join(rest)}): alone {frac(x[x.n == 1])} / + context "
          f"{frac(x[(x.n == 2) & (x.first_files == 'context')])} / + control {frac(x[(x.n == 2) & (x.first_files == 'control')])}")
    f = pd.read_csv(EXP / folder / "findings.csv")
    acc = {(loc["file"], int(loc["line"])) for loc in SUITE["B22"].get("accepted_locations", [])}
    det = one[(one.bug == "B22") & (one.n == 2) & (one.first_files == "context") & (one.detected == 1)]
    hits = f[f.tier1_bug.eq("B22") & f.run.isin(det.run)]
    in_bug = hits[hits.file == SUITE["B22"]["file"]].run.nunique()
    print(f"  B22 with its context file: detected in {len(det)} reviews, {len(det) - in_bug} of them credited only at "
          f"the accepted location in the context file ({', '.join(f'{fl}:{ln}' for fl, ln in sorted(acc))})")

    # ---- P6: severity and type, baseline PR -> 34 files
    print("\nP6  Severity and type, baseline PR -> 34 files (change in points)")
    low = b[(b.arm == 1) & (b.first_files != "control") & (b.group == "low-severity")]
    groups = [("high", lo[lo.severity_proposed == "high"], hi[hi.severity_proposed == "high"]),
              ("medium", lo[lo.severity_proposed == "medium"], hi[hi.severity_proposed == "medium"]),
              ("low", low_end(low), low[low.n == 34])]
    groups += [(ty, lo[lo.type == ty], hi[hi.type == ty]) for ty in ("missing-step", "condition", "value", "order")]
    for lab, x0, x1 in groups:
        print(f"  {lab}: {frac(x0)} -> {frac(x1)}, {100 * (x1.detected.mean() - x0.detected.mean()):+.1f}")

    # ---- P7: cost of the review modes
    print("\nP7  Cost")
    c2, c3 = s[s.arm == 2].cost_usd.mean(), s[s.arm == 3].cost_usd.mean()
    print(f"  per review: no tools ${c2:.4f}, agent ${c3:.4f}, agent / no tools {c3 / c2:.1f}x; "
          f"three no-tools reviews ${3 * c2:.3f}")
    print(f"  bugs detected per review, of 14: no tools {s[s.arm == 2].detected.mean():.2f}, "
          f"agent {s[s.arm == 3].detected.mean():.2f}")


def paper_numbers_both(folders):
    """Totals over both models that the paper reports."""
    data = [load(f) for f in folders.values()]
    print(f"\n{'=' * 70}\nP   Further numbers reported in the paper: both models\n{'=' * 70}")
    print(f"\nP0  {sum(len(s) for _, s in data)} scored reviews, total model cost ${sum(s.cost_usd.sum() for _, s in data):.2f}")
    print("\nP5  Related and unrelated files, both models (arm 1, 2 files)")
    for ids, lab in ((CROSS, "five bugs"), ([i for i in CROSS if i != "B22"], "without B22")):
        x = pd.concat(b[(b.arm == 1) & b.bug.isin(ids)] for b, _ in data)
        print(f"  {lab}: alone {frac(x[x.n == 1])} / + context {frac(x[(x.n == 2) & (x.first_files == 'context')])} "
              f"/ + control {frac(x[(x.n == 2) & (x.first_files == 'control')])}")


def main():
    folders = dict(zip(MODELS, sys.argv[1:3])) if len(sys.argv) == 3 else MODELS
    rng = np.random.default_rng(RNG_SEED)
    parts = [report(name, *load(folder), rng) for name, folder in folders.items()]
    pooled(parts)
    for name, folder in folders.items():
        paper_numbers(name, folder)
    paper_numbers_both(folders)


if __name__ == "__main__":
    main()
