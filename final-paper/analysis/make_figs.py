"""Figures 2 and 3 for the revised paper, built from the committed score tables.
Figures 1 and 4 are made by make_design.py.

Usage: python3 -I make_figs.py <llm-gauze-experiments dir> <output dir>
Uses analyze.py's own loaders and definitions, and checks every plotted count
against the numbers analyze.py prints (analyze-output.txt).
"""
import sys
from pathlib import Path

EXP = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
sys.path.insert(0, str(EXP))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.api as sm  # noqa: E402
import statsmodels.formula.api as smf  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

import analyze as A  # noqa: E402

for f in font_manager.findSystemFonts():
    if "/inter/" in f.lower():
        font_manager.fontManager.addfont(f)
plt.rcParams.update({
    "font.family": "Inter", "font.size": 7.5, "axes.titlesize": 8, "axes.labelsize": 7.5,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "axes.edgecolor": "#8a8a8a", "axes.linewidth": 0.6, "xtick.color": "#666666", "ytick.color": "#666666",
    "xtick.major.width": 0.6, "ytick.major.width": 0.6, "axes.labelcolor": "#191919", "text.color": "#191919",
    "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "svg.fonttype": "none",
})
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
COL = {"Qwen3.8 Flash": "#257de0", "GLM 5.3 Flash": "#f47230"}
MRK = {"Qwen3.8 Flash": "o", "GLM 5.3 Flash": "s"}
SHORT = {"Qwen3.8 Flash": "Qwen", "GLM 5.3 Flash": "GLM"}
BLUES = ["#f3f6fa", "#b6d5f8", "#6aabf1", "#1b64be"]  # found 0, 1, 2, 3 of 3

DATA = {name: A.load(folder) for name, folder in A.MODELS.items()}


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def ktok(v):
    if v < 9950 and abs(v / 1000 - round(v / 1000)) > 0.05:
        return f"{v / 1000:.1f}k"
    return f"{v / 1000:.0f}k"


def grid(ax, axis="y"):
    ax.grid(axis=axis, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def pct_axis(ax):
    ax.set_ylim(0, 1.04)
    ax.set_yticks([0, .25, .5, .75, 1])
    ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])


def tok_axis(ax, ticks):
    ax.set_xscale("log")
    ax.set_xticks(ticks)
    ax.set_xticklabels([ktok(t) for t in ticks])
    ax.minorticks_off()


# ---------------------------------------------------------------- Fig 2: detection against tokens
fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.15), gridspec_kw={"width_ratios": [1, 1, 1], "wspace": 0.32})
expect_ends = {"Qwen3.8 Flash": ((62, 66), (47, 65)), "GLM 5.3 Flash": ((63, 66), (47, 66))}
expect_mid = {"Qwen3.8 Flash": [.88, .88, .82, .64, .45], "GLM 5.3 Flash": [.92, .92, .94, .78, .47]}
expect_f4 = {"Qwen3.8 Flash": {2: (23, 22), 3: (23, 26)}, "GLM 5.3 Flash": {2: (34, 30), 3: (29, 27)}}
summary = {}
OFFSET = {"Qwen3.8 Flash": 0.88, "GLM 5.3 Flash": 1.12}
for name, (b, s) in DATA.items():
    a = A.single(b)
    lo, hi = A.low_end(a), a[a.n == 34]
    assert (int(lo.detected.sum()), len(lo)) == expect_ends[name][0]
    assert (int(hi.detected.sum()), len(hi)) == expect_ends[name][1]
    # (a) all 22 bugs at the two ends, with the GEE fit analyze.py reports
    ends = pd.concat([lo, hi]).assign(l2=lambda d: np.log2(d.staged_tokens_est)).sort_values("file")
    gee = smf.gee("detected ~ l2", "file", ends, family=sm.families.Binomial(),
                  cov_struct=sm.cov_struct.Exchangeable()).fit()
    xs = np.geomspace(700, 80000, 200)
    X = np.column_stack([np.ones_like(xs), np.log2(xs)])
    eta = X @ gee.params.values
    se = np.sqrt(np.einsum("ij,jk,ik->i", X, gee.cov_params().values, X))
    inv = lambda v: 1 / (1 + np.exp(-v))  # noqa: E731
    ax = axes[0]
    ax.fill_between(xs, inv(eta - 1.96 * se), inv(eta + 1.96 * se), color=COL[name], alpha=0.10, linewidth=0)
    ax.plot(xs, inv(eta), color=COL[name], linewidth=1.1)
    for part in (lo, hi):
        k, n = int(part.detected.sum()), len(part)
        x = part.staged_tokens_est.median() * OFFSET[name]
        l, u = wilson(k, n)
        ax.errorbar(x, k / n, yerr=[[k / n - l], [u - k / n]], fmt=MRK[name], ms=5.5, mfc=COL[name],
                    mec="white", mew=0.8, ecolor=COL[name], elinewidth=0.8, capsize=0, zorder=3)
        lo_end = x < 10000
        dy = (0.07 if name == "Qwen3.8 Flash" else -0.10) if lo_end else (0.15 if name == "Qwen3.8 Flash" else -0.15)
        ax.annotate(f"{k}/{n}", (x, k / n), xytext=(x * (1.15 if lo_end else 0.80), k / n + dy), fontsize=6.2,
                    color=COL[name], ha="left" if lo_end else "right", va="center", zorder=4)
    summary[name] = {"gee": gee.params["l2"], "lo_tok": lo.staged_tokens_est.median()}
    # (b) the middle-size bugs at all five sizes
    mid = sorted(a[a.n.isin([4, 8, 16])].bug.unique())
    m = a[a.bug.isin(mid) & ~((a.context_files > 0) & (a.n == 1))]
    parts = [A.low_end(m)] + [m[m.n == n] for n in (4, 8, 16, 34)]
    xs_b = [p.staged_tokens_est.median() for p in parts]
    ys_b = [p.detected.mean() for p in parts]
    assert [round(v, 2) for v in ys_b] == expect_mid[name], (name, ys_b)
    ax = axes[1]
    for x, p in zip(xs_b, parts):
        l, u = wilson(int(p.detected.sum()), len(p))
        ax.plot([x, x], [l, u], color=COL[name], linewidth=0.8, alpha=0.7)
    ax.plot(xs_b, ys_b, color=COL[name], linewidth=1.6, marker=MRK[name], ms=5, mec="white", mew=0.8)
    summary[name]["mid"] = (len(mid), xs_b)
    # (c) 14-bug pull requests, both modes
    ax = axes[2]
    for arm, ls, fill in ((2, "-", True), (3, (0, (3, 2)), False)):
        x = b[b.arm == arm]
        g = x.groupby("n").agg(tok=("staged_tokens_est", "median"), rec=("detected", "mean"))
        f14, f34 = int(x[x.n == 14].detected.sum()), int(x[x.n == 34].detected.sum())
        assert (f14, f34) == expect_f4[name][arm], (name, arm, f14, f34)
        ax.plot(g.tok, g.rec, color=COL[name], linestyle=ls, linewidth=1.4, marker=MRK[name], ms=4.5,
                mfc=COL[name] if fill else "white", mec=COL[name], mew=1.0)
    summary[name]["f4tok"] = (g.tok.min(), g.tok.max())

axes[0].set_title("a   One bug per pull request", loc="left", fontweight="semibold")
axes[1].set_title("b   Selected bugs only", loc="left", fontweight="semibold")
axes[2].set_title("c   Fourteen bugs per pull request", loc="left", fontweight="semibold")
for ax in axes[:2]:
    tok_axis(ax, [1000, 3000, 10000, 30000, 74000])
    ax.set_xlim(650, 90000)
tok_axis(axes[2], [37000, 50000, 74000])
axes[2].set_xlim(34000, 80000)
for ax in axes:
    pct_axis(ax)
    grid(ax)
    ax.set_xlabel("Diff size (estimated tokens, log scale)")
axes[0].set_ylabel("Bugs detected")
# legends: models once for the figure, modes in panel c
h_models = [plt.Line2D([], [], color=COL[n], marker=MRK[n], linewidth=1.6, ms=5, mec="white", label=n) for n in COL]
fig.legend(handles=h_models, loc="upper left", bbox_to_anchor=(0.06, 1.07), ncol=2, frameon=False,
           handlelength=2.2, columnspacing=1.6)
h_modes = [plt.Line2D([], [], color=INK2, linewidth=1.4, marker="o", ms=4, label="Full-PR prompt"),
           plt.Line2D([], [], color=INK2, linewidth=1.4, linestyle=(0, (3, 2)), marker="o", mfc="white", ms=4,
                      label="Agent")]
axes[2].legend(handles=h_modes, loc="upper left", frameon=False, handlelength=2.4, ncol=2, columnspacing=1.0,
               bbox_to_anchor=(0.0, 1.02))
axes[0].text(0.03, 0.05, "Markers are measured rates,\noffset slightly. Curves and\nbands are the GEE fit and\nits 95% interval.",
             transform=axes[0].transAxes, fontsize=7.0, color=INK2, va="bottom")
axes[1].text(0.03, 0.05, "Bugs evaluated at intermediate\nsizes, 33 reviews per point\nfor Qwen, 36 for GLM.", transform=axes[1].transAxes,
             fontsize=7.0, color=INK2, va="bottom")
axes[2].text(0.03, 0.05, "Measured rates, 42 bug\ninstances per point.", transform=axes[2].transAxes,
             fontsize=7.0, color=INK2, va="bottom", ha="left")
fig.savefig(OUT / "fig_size_tokens.pdf", bbox_inches="tight")
fig.savefig(OUT / "fig_size_tokens.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---------------------------------------------------------------- Fig 3: per bug, found of 3 by size
SUITE = A.SUITE
order_rows = None
tables, toks = {}, {}
for name, (b, s) in DATA.items():
    a = b[(b.arm == 1) & (b.first_files != "control") & (b.group != "low-severity")]
    t = a.groupby(["bug", "n"]).detected.agg(["sum", "count"]).reset_index()
    tables[name] = t
    toks[name] = a.groupby("n").staged_tokens_est.median()
both = []
for name, (b, s) in DATA.items():
    a = A.single(b)
    L = A.low_end(a).groupby("bug").detected.mean()
    H = a[a.n == 34].groupby("bug").detected.mean()
    both.append(L - H)
drop = (both[0] + both[1]).sort_values(ascending=False)
rows = list(drop.index)
sizes = [1, 2, 4, 8, 16, 34]
TYPE = {"condition": "condition", "value": "value", "order": "order", "missing-step": "missing step",
        "missing_step": "missing step"}
fig, axes = plt.subplots(1, 2, figsize=(7.0, 4.6), gridspec_kw={"wspace": 0.40})
for ax, (name, t) in zip(axes, tables.items()):
    for i, bug in enumerate(rows):
        for j, n in enumerate(sizes):
            r = t[(t.bug == bug) & (t.n == n)]
            y = len(rows) - 1 - i
            if r.empty:
                ax.add_patch(Rectangle((j + .06, y + .08), .88, .84, facecolor="white", edgecolor="#d0d0d0",
                                       hatch="////", linewidth=0.5))
                continue
            k, c = int(r["sum"].iloc[0]), int(r["count"].iloc[0])
            shade = BLUES[round(3 * k / c)] if c != 3 else BLUES[k]
            ax.add_patch(Rectangle((j + .06, y + .08), .88, .84, facecolor=shade, edgecolor="none"))
            if n == (2 if SUITE[bug]["context_files"] else 1):  # the smallest PR, the starting point
                ax.add_patch(Rectangle((j + .02, y + .04), .96, .92, facecolor="none", edgecolor=INK,
                                       linewidth=1.3))
            lab = str(k) if c == 3 else f"{k}/{c}"
            ax.text(j + .5, y + .5, lab, ha="center", va="center", fontsize=7.2,
                    color="white" if k >= 2 and c == 3 or (c != 3 and k / c > .6) else INK)
    ax.set_xlim(0, len(sizes))
    ax.set_ylim(0, len(rows))
    ax.set_xticks([j + .5 for j in range(len(sizes))])
    ax.set_xticklabels([f"{n}\n{ktok(toks[name][n])}" for n in sizes], fontsize=7.4)
    ax.set_yticks([len(rows) - 1 - i + .5 for i in range(len(rows))])
    labels = []
    for bug in rows:
        sb = SUITE[bug]
        star = "*" if sb["evidence_scope"] == "cross-file" else ""
        labels.append(f"{bug} {TYPE.get(sb['type'], sb['type'])}{star}")
    ax.set_yticklabels(labels, fontsize=7.4)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title(name, fontweight="semibold", fontsize=8.5)
    ax.set_xlabel("Files in the pull request, with median tokens", fontsize=7.6)
handles = [Rectangle((0, 0), 1, 1, facecolor=BLUES[k], edgecolor="none", label=f"detected {k} of 3") for k in range(4)]
handles.append(Rectangle((0, 0), 1, 1, facecolor="white", edgecolor="#d0d0d0", hatch="////", label="not run"))
handles.append(Rectangle((0, 0), 1, 1, facecolor="white", edgecolor=INK, linewidth=1.3, label="baseline PR"))
fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.09), ncol=6, frameon=False, fontsize=7.4)
fig.savefig(OUT / "fig_per_bug.pdf", bbox_inches="tight")
fig.savefig(OUT / "fig_per_bug.png", dpi=200, bbox_inches="tight")
plt.close(fig)

for name, v in summary.items():
    print(name, {k: v[k] for k in v})
print("all plotted counts match analyze-output.txt")
