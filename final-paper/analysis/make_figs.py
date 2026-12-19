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
    ax.set_ylim(0, 1.1)
    ax.set_yticks([0, .25, .5, .75, 1])
    ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])


def tok_axis(ax, ticks):
    ax.set_xscale("log")
    ax.set_xticks(ticks)
    ax.set_xticklabels([ktok(t) for t in ticks])
    ax.minorticks_off()


# ---------------------------------------------------------------- Fig 2: detection as the PR grows
expect_ends = {"Qwen3.8 Flash": ((62, 66), (47, 65)), "GLM 5.3 Flash": ((63, 66), (47, 66))}
expect_mid = {"Qwen3.8 Flash": [.88, .88, .82, .64, .45], "GLM 5.3 Flash": [.92, .92, .94, .78, .47]}
expect_f4 = {"Qwen3.8 Flash": {2: (23, 22), 3: (23, 26)}, "GLM 5.3 Flash": {2: (34, 30), 3: (29, 27)}}
summary = {}
SHIFT = {"Qwen3.8 Flash": -0.07, "GLM 5.3 Flash": 0.07}
fig = plt.figure(figsize=(7.0, 3.75))
outer = fig.add_gridspec(2, 1, hspace=0.85)
top = outer[0].subgridspec(1, 2, width_ratios=[0.75, 1.6], wspace=0.14)
bot = outer[1].subgridspec(1, 2, wspace=0.14)
axes = [fig.add_subplot(top[0]), fig.add_subplot(top[1]), fig.add_subplot(bot[0]), fig.add_subplot(bot[1])]
mid_tok, f4_tok = {}, {}


def tok_range(vals):
    lo, hi = ktok(min(vals)), ktok(max(vals))
    return lo if lo == hi else f"{lo}\u2013{hi}"


for name, (b, s) in DATA.items():
    a = A.single(b)
    lo, hi = A.low_end(a), a[a.n == 34]
    assert (int(lo.detected.sum()), len(lo)) == expect_ends[name][0]
    assert (int(hi.detected.sum()), len(hi)) == expect_ends[name][1]
    # (a) all 22 bugs, baseline PR against all 34 files
    ax = axes[0]
    pts = []
    for j, part in enumerate((lo, hi)):
        k, n = int(part.detected.sum()), len(part)
        l, u = wilson(k, n)
        x = j + SHIFT[name]
        pts.append((x, k / n))
        ax.plot([x, x], [l, u], color=COL[name], linewidth=0.9)
        dy = -0.07 if (name == "Qwen3.8 Flash" and j == 1) else 0
        ax.text(x + (-0.1 if name == "Qwen3.8 Flash" else 0.1), k / n + dy, f"{k}/{n}", fontsize=7, color=COL[name],
                ha="right" if name == "Qwen3.8 Flash" else "left", va="center")
    ax.plot(*zip(*pts), color=COL[name], linestyle="none", marker=MRK[name], ms=5.5, mec="white", mew=0.8, zorder=3)
    summary[name] = {"lo_tok": lo.staged_tokens_est.median()}
    # (b) bugs also reviewed at 4, 8, and 16 files
    mid = sorted(a[a.n.isin([4, 8, 16])].bug.unique())
    m = a[a.bug.isin(mid) & ~((a.context_files > 0) & (a.n == 1))]
    parts = [A.low_end(m)] + [m[m.n == n] for n in (4, 8, 16, 34)]
    ys_b = [p.detected.mean() for p in parts]
    assert [round(v, 2) for v in ys_b] == expect_mid[name], (name, ys_b)
    mid_tok[name] = [p.staged_tokens_est.median() for p in parts]
    ax = axes[1]
    for j, p in enumerate(parts):
        l, u = wilson(int(p.detected.sum()), len(p))
        ax.plot([j + SHIFT[name]] * 2, [l, u], color=COL[name], linewidth=0.9)
    ax.plot([j + SHIFT[name] for j in range(5)], ys_b, color=COL[name], linewidth=1.6, marker=MRK[name], ms=5,
            mec="white", mew=0.8, zorder=3)
    summary[name]["mid"] = (len(mid), mid_tok[name])
    # (c, d) 14-bug pull requests, full-PR prompt and agent
    ax = axes[2] if name == "Qwen3.8 Flash" else axes[3]
    for arm, ls, fill in ((2, "-", True), (3, (0, (3, 2)), False)):
        x = b[b.arm == arm]
        g = x.groupby("n").agg(tok=("staged_tokens_est", "median"), rec=("detected", "mean"))
        f14, f34 = int(x[x.n == 14].detected.sum()), int(x[x.n == 34].detected.sum())
        assert (f14, f34) == expect_f4[name][arm], (name, arm, f14, f34)
        ax.plot(range(len(g)), g.rec, color=COL[name], linestyle=ls, linewidth=1.4, marker=MRK[name], ms=4.8,
                mfc=COL[name] if fill else "white", mec=COL[name], mew=1.0)
        f4_tok.setdefault("n", list(g.index))
        f4_tok.setdefault(arm, []).append(list(g.tok))

n_mid = {SHORT[n]: summary[n]["mid"][0] for n in summary}
assert n_mid == {"Qwen": 11, "GLM": 12}, n_mid
titles = [("a   All 22 primary bugs", "Baseline vs. 34 files, one bug per PR"),
          ("b   Bugs evaluated at intermediate sizes",
           f"Selected by endpoint detection ({n_mid['Qwen']} Qwen, {n_mid['GLM']} GLM), one bug per PR"),
          ("c   Qwen \u00b7 14 bugs per PR", "Full-PR prompt vs. agent"),
          ("d   GLM \u00b7 14 bugs per PR", "Full-PR prompt vs. agent")]
for ax, (t, sub) in zip(axes, titles):
    ax.set_title(t, loc="left", fontweight="semibold", pad=15, fontsize=8)
    ax.text(0, 1.04, sub, transform=ax.transAxes, fontsize=6.9, color=INK2, va="bottom")
axes[0].set_xticks([0, 1])
axes[0].set_xticklabels([f"Baseline\n{ktok(np.median([summary[n]['lo_tok'] for n in summary]))}", "34 files\n74k"])
axes[0].set_xlim(-0.55, 1.55)
axes[1].set_xticks(range(5))
axes[1].set_xticklabels([f"{lab}\n{tok_range([mid_tok[n][j] for n in mid_tok])}" for j, lab in
                         enumerate(["Baseline", "4 files", "8 files", "16 files", "34 files"])], fontsize=7)
axes[1].set_xlim(-0.45, 4.45)
toks14 = np.median(np.array([t for arm in (2, 3) for t in f4_tok[arm]]), axis=0)
for ax in axes[2:]:
    ax.set_xticks(range(6))
    ax.set_xticklabels([f"{n} files\n{ktok(t)}" for n, t in zip(f4_tok["n"], toks14)], fontsize=7)
    ax.set_xlim(-0.4, 5.4)
for ax in axes:
    pct_axis(ax)
    grid(ax)
    ax.tick_params(axis="x", length=0)
axes[0].set_xticklabels(axes[0].get_xticklabels(), fontsize=7)
axes[0].set_ylabel("Reviews that detected the bug")
axes[2].set_ylabel("Percentage of bugs detected")
for ax in axes[1:2] + axes[3:]:
    ax.tick_params(axis="y", labelleft=False)
for ax in axes:
    ax.set_xlabel("PR size in files, with median estimated tokens", fontsize=7)
hm = [plt.Line2D([], [], color=COL[n], marker=MRK[n], linestyle="none", ms=5.5, mec="white", label=n) for n in COL]
hr = [plt.Line2D([], [], color=INK2, linewidth=1.4, label="Full-PR prompt, filled markers"),
      plt.Line2D([], [], color=INK2, linewidth=1.4, linestyle=(0, (3, 2)), label="Agent, open markers")]
common = dict(loc="lower center", frameon=False, ncol=2, fontsize=7.4, title_fontsize=7.4, columnspacing=1.6,
              handlelength=2.4, borderpad=0.2)
leg1 = fig.legend(handles=hm, title="Model", bbox_to_anchor=(0.27, 0.955), handletextpad=0.4, **common)
leg2 = fig.legend(handles=hr, title="Review mode, panels c and d", bbox_to_anchor=(0.69, 0.955), **common)
for leg in (leg1, leg2):
    leg.get_title().set_fontweight("semibold")
    leg.get_title().set_color(INK2)
fig.savefig(OUT / "fig_size_tokens.pdf", bbox_inches="tight")
fig.savefig(OUT / "fig_size_tokens.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---------------------------------------------------------------- Fig 3: per bug, found of 3 by size
SUITE = A.SUITE
order_rows = None
BLUES = ["#e3e9f0"] + BLUES[1:]  # zero-detection cells a touch darker, since the cells carry no numbers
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
drop = (both[0] + both[1]).sort_values(ascending=False, kind="stable")
GROUPS = [("condition", "Wrong condition"), ("value", "Wrong value"), ("order", "Wrong order"),
          ("missing-step", "Missing step")]
rows, ypos, spans = [], {}, []
GAPR = 0.7
n_rows = len(drop)
y_top = n_rows + GAPR * (len(GROUPS) - 1)
cur = y_top
for key, gname in GROUPS:
    members = [bug for bug in drop.index if SUITE[bug]["type"] == key]
    start = cur
    for bug in members:
        cur -= 1
        ypos[bug] = cur
        rows.append(bug)
    spans.append((gname, cur, start))
    cur -= GAPR
assert sorted(rows) == sorted(drop.index), "every bug belongs to one type group"
sizes = [1, 2, 4, 8, 16, 34]
TYPE = {"condition": "condition", "value": "value", "order": "order", "missing-step": "missing step",
        "missing_step": "missing step"}
HATCH = "#e3e3e3"  # light hatching, so untested cells recede behind the observations
plt.rcParams["hatch.linewidth"] = 0.6
fig, axes = plt.subplots(1, 2, figsize=(7.0, 4.9), gridspec_kw={"wspace": 0.16})
for ax, (name, t) in zip(axes, tables.items()):
    for i, bug in enumerate(rows):
        for j, n in enumerate(sizes):
            r = t[(t.bug == bug) & (t.n == n)]
            y = ypos[bug]
            if r.empty:
                ax.add_patch(Rectangle((j + .06, y + .08), .88, .84, facecolor="white", edgecolor=HATCH,
                                       hatch="///", linewidth=0.5))
                continue
            k, c = int(r["sum"].iloc[0]), int(r["count"].iloc[0])
            shade = BLUES[round(3 * k / c)] if c != 3 else BLUES[k]
            ax.add_patch(Rectangle((j + .06, y + .08), .88, .84, facecolor=shade, edgecolor="none"))
            if n == (2 if SUITE[bug]["context_files"] else 1):  # the smallest PR, the starting point
                ax.add_patch(Rectangle((j + .02, y + .04), .96, .92, facecolor="none", edgecolor=INK,
                                       linewidth=1.3))
            if c != 3:  # incomplete cell, explained in the caption
                ax.text(j + .5, y + .5, "\u2020", ha="center", va="center", fontsize=8.5, fontweight="bold",
                        color="white" if k / c > .6 else INK)
    ax.set_xlim(0, len(sizes))
    ax.set_ylim(0, y_top)
    ax.set_xticks([j + .5 for j in range(len(sizes))])
    ax.set_xticklabels([f"{n}\n{ktok(toks[name][n])}" for n in sizes], fontsize=7.4)
    ax.set_yticks([ypos[bug] + .5 for bug in rows])
    labels = []
    for bug in rows:
        sb = SUITE[bug]
        star = "*" if sb["evidence_scope"] == "cross-file" else ""
        labels.append(f"{bug}{star}")
    ax.set_yticklabels(labels, fontsize=7.4)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title(name, fontweight="semibold", fontsize=8.5)
    if ax is axes[0]:  # type groups, drawn like the RQ brackets in Figure 1
        for gname, lo, hi in spans:
            xb = -0.95
            ax.plot([xb + 0.12, xb, xb, xb + 0.12], [hi - 0.12, hi - 0.12, lo + 0.12, lo + 0.12], color=INK2,
                    linewidth=0.7, clip_on=False)
            ax.text(xb - 0.15, (lo + hi) / 2, gname.replace(" ", "\n"), ha="right", va="center", fontsize=7.4,
                    fontweight="semibold", color=INK2, clip_on=False, linespacing=1.15)
    ax.set_xlabel("PR size in files, with median estimated tokens", fontsize=7.6)
handles = [Rectangle((0, 0), 1, 1, facecolor=BLUES[k], edgecolor="none", label=f"{k} of 3") for k in range(4)]
handles.append(Rectangle((0, 0), 1, 1, facecolor="white", edgecolor=HATCH, hatch="///", label="Not run"))
handles.append(Rectangle((0, 0), 1, 1, facecolor="white", edgecolor=INK, linewidth=1.3, label="Baseline PR, the buggy file plus its related file if it has one"))
leg = fig.legend(handles=handles[:4], loc="lower center", bbox_to_anchor=(0.5, -0.095), ncol=4, frameon=False,
                 fontsize=7.4, columnspacing=2.4, title="Detections across three reviews", title_fontsize=7.4)
leg.get_title().set_fontweight("semibold")
leg.get_title().set_color(INK2)
fig.add_artist(leg)
fig.legend(handles=handles[4:], loc="lower center", bbox_to_anchor=(0.5, -0.145), ncol=2, frameon=False, fontsize=7.4,
           columnspacing=2.0)
fig.savefig(OUT / "fig_per_bug.pdf", bbox_inches="tight")
fig.savefig(OUT / "fig_per_bug.png", dpi=200, bbox_inches="tight")
plt.close(fig)

for name, v in summary.items():
    print(name, {k: v[k] for k in v})
print("all plotted counts match analyze-output.txt")
