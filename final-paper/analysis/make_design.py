"""Figure 1 (study design) and Figure 4 (related file, per bug) for the revised paper.

Usage: python3 -I make_design.py <llm-gauze-experiments dir> <output dir>
"""
import sys
from pathlib import Path

EXP = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
sys.path.insert(0, str(EXP))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle, FancyArrowPatch  # noqa: E402

import analyze as A  # noqa: E402

for f in font_manager.findSystemFonts():
    if "/inter/" in f.lower():
        font_manager.fontManager.addfont(f)
plt.rcParams.update({"font.family": "Inter", "pdf.fonttype": 42, "text.color": "#191919"})
INK, INK2, BOX, EDGE = "#191919", "#5c5c5c", "#f2f4f7", "#c9ced6"
ACC = ["#257de0", "#f47230", "#00b894", "#6a4ce2"]
KEY = "#c4561d"

# ---------------------------------------------------------------- Figure 1
H = 29.0
BOT = 1.9
fig = plt.figure(figsize=(7.0, (H - BOT) / 10))
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 70)
ax.set_ylim(BOT, H)
ax.axis("off")
LINE = 1.22


def text(x, y, s, size=6.5, weight="normal", color=INK, ha="left", va="top"):
    ax.text(x, y, s, fontsize=size, fontweight=weight, color=color, ha=ha, va=va, linespacing=1.3)


def card(x, top, w, head, lines, fill=BOX, headcolor=INK, edge="none", ls="-", tag=None):
    h = 0.9 + 1.35 + LINE * len(lines) + 0.6
    ax.add_patch(FancyBboxPatch((x, top - h), w, h, boxstyle="round,pad=0,rounding_size=0.6", facecolor=fill,
                                edgecolor=edge, linewidth=0.9, linestyle=ls))
    hx = x + 0.8
    if tag:
        ax.add_patch(FancyBboxPatch((x + 0.7, top - 2.05), 1.25, 1.25, boxstyle="round,pad=0,rounding_size=0.25",
                                    facecolor=INK, edgecolor="none"))
        text(x + 1.325, top - 1.42, tag, size=6.0, weight="bold", color="white", ha="center", va="center")
        hx = x + 2.4
    text(hx, top - 0.85, head, size=6.9, weight="semibold", color=headcolor)
    for i, ln in enumerate(lines):
        text(x + 0.8, top - 2.25 - LINE * i, ln, color=INK2 if headcolor == INK or fill != "#e9f6f1" else headcolor)
    return top - h


def arrow(x0, y0, x1, y1, color="#8c95a3", style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle=style, mutation_scale=7, color=color,
                                 linewidth=0.8, linestyle=ls, shrinkA=0, shrinkB=0))


cols = [(1.0, 15.0, "1", "Bug suite"), (18.5, 15.5, "2", "Pull requests"), (37.6, 14.4, "3", "Review"),
        (55.0, 14.0, "4", "Score")]
for (x, w, n, title), c in zip(cols, ACC):
    ax.add_patch(plt.Circle((x + 0.85, H - 1.4), 0.8, color=c))
    text(x + 0.85, H - 1.4, n, size=6.3, weight="bold", color="white", ha="center", va="center")
    text(x + 2.2, H - 1.35, title, size=8.0, weight="semibold", va="center")
    ax.plot([x, x + w], [H - 2.75, H - 2.75], color=c, linewidth=1.4, solid_capstyle="butt")
TOP, GAP = H - 3.6, 0.8

# column 1
y = card(1.0, TOP, 15.0, "llm-gauze", ["34 Python files, about 74k tokens", "pinned commit, tests hidden"])
y = card(1.0, y - GAP, 15.0, "25 LLM-drafted bugs", ["14 core, 8 extra, 3 low severity", "4 types, 3 evidence scopes"])
y1 = card(1.0, y - GAP, 15.0, "Bug acceptance criteria", ["passes Ruff and mypy checks", "causes a test failure",
                                                             "has visible evidence in the code"],
          fill="#e9f6f1", headcolor="#0b6b55")

# column 2
a1 = card(18.5, TOP, 15.5, "Arm 1, one bug", ["1 to 34 files, 0.6k to 74k tokens", "context or control file at 2 files"])
a2 = card(18.5, a1 - GAP, 15.5, "Arm 2, the 14 core bugs", ["14 to 34 files, 37k to 74k tokens"])
a3 = card(18.5, a2 - GAP, 15.5, "Arm 3, the same pull requests", ["reviewed by the agent"])
text(18.6, a3 - 0.7, "Whole files staged as new files\nfile order shuffled for every review\nbug-free controls in every arm",
     size=6.1, color=INK2)
arrow(16.4, (TOP + y1) / 2, 18.2, (TOP + y1) / 2)
ax.plot([34.4, 35.0, 35.0, 34.4], [TOP - 0.4, TOP - 0.4, a1 + 0.4, a1 + 0.4], color=INK2, linewidth=0.6)
text(35.3, (TOP + a1) / 2, "RQ1\nRQ2", size=5.9, weight="semibold", color=INK2, va="center")
ax.plot([34.4, 35.0, 35.0, 34.4], [a1 - GAP - 0.4, a1 - GAP - 0.4, a3 + 0.4, a3 + 0.4], color=INK2, linewidth=0.6)
text(35.3, (a1 - GAP + a3) / 2, "RQ3\n(RQ1)", size=5.9, weight="semibold", color=INK2, va="center")

# column 3
r1 = card(37.6, TOP, 14.4, "Full-PR prompt", ["every staged file in one call", "line numbers and no tools",
                                              "arms 1 and 2"], fill="#eaf2fd", headcolor="#1b64be")
r2 = card(37.6, r1 - GAP - 1.6, 14.4, "Agent in OpenCode", ["reads the diff, opens any file", "read-only workspace",
                                                             "arm 3"], fill="#ffffff", headcolor="#0b6b55",
          edge="#00b894", ls=(0, (3, 2)))
text(37.7, r2 - 0.7, "Qwen3.8 Flash and GLM 5.3 Flash\nthree seeds, temperature 1.0", size=6.1, color=INK2)

# column 4
s1 = card(55.0, TOP, 14.0, "Detection criteria", ["correct file and line", "for missing statements, within",
                                                    "three lines of the gap"],
          fill="#efecfc", headcolor="#5639c9")
s2 = card(55.0, s1 - GAP, 14.0, "Manual adjudication", ["near misses read by a person", "credited or rejected"],
          fill="#efecfc", headcolor="#5639c9")
s3 = card(55.0, s2 - GAP, 14.0, "False positive", ["matches no injected bug", "and no known issue"])
arrow(52.3, (TOP + s3) / 2, 54.7, (TOP + s3) / 2)

# answer key
yk = 2.7
ax.plot([8.5, 8.5], [y1 - 0.2, yk], color=KEY, linewidth=0.8, linestyle=(0, (3, 2)))
ax.plot([8.5, 67.6], [yk, yk], color=KEY, linewidth=0.8, linestyle=(0, (3, 2)))
arrow(67.6, yk, 67.6, s3 - 0.2, color=KEY, ls=(0, (3, 2)))
text(55.1, s3 - 0.55, "parser also reads\nmalformed lines", size=6.1, color=INK2)
ax.text(44.0, yk, "  answer key, never shown to the reviewer  ", fontsize=6.3, fontweight="semibold", color=KEY,
        ha="center", va="center", backgroundcolor="white")
print("lowest text", round(a3 - 0.7 - 3 * 1.1, 2), round(r2 - 0.7 - 2 * 1.1, 2), "key", yk)
fig.savefig(OUT / "fig_design.pdf")
fig.savefig(OUT / "fig_design.png", dpi=200)
plt.close(fig)

# ---------------------------------------------------------------- Figure 4: related file, per bug
BLUES = ["#f3f6fa", "#b6d5f8", "#6aabf1", "#1b64be"]
expect = {"Qwen3.8 Flash": {"B01": (1, 3, 1), "B22": (0, 3, 0), "B25": (3, 3, 3), "B26": (0, 3, 0), "B33": (0, 3, 0),
                            "B03": (0, 1, 0)},
          "GLM 5.3 Flash": {"B01": (0, 3, 0), "B22": (0, 2, 0), "B25": (3, 3, 3), "B26": (0, 3, 0), "B33": (0, 3, 0),
                            "B03": (0, 1, 0)}}
rows = ["B01", "B22", "B26", "B25", "B33", "B03"]
labels = {"B01": "B01", "B22": "B22", "B26": "B26", "B25": "B25", "B33": "B33, low severity",
          "B03": "B03, excluded\nfrom RQ2 totals"}
fig, axes = plt.subplots(1, 2, figsize=(3.75, 2.25), gridspec_kw={"wspace": 0.10})
for k, (ax, (name, folder)) in enumerate(zip(axes, A.MODELS.items())):
    b, s = A.load(folder)
    one = b[b.arm == 1]
    for i, bug in enumerate(rows):
        x = one[one.bug == bug]
        cnt = (int(x[x.n == 1].detected.sum()), int(x[(x.n == 2) & (x.first_files == "context")].detected.sum()),
               int(x[(x.n == 2) & (x.first_files == "control")].detected.sum()))
        assert cnt == expect[name][bug], (name, bug, cnt)
        y = len(rows) - 1 - i - (0.35 if bug == "B03" else 0)
        for j, v in enumerate(cnt):
            ax.add_patch(Rectangle((j + .06, y + .08), .88, .84, facecolor=BLUES[v], edgecolor="none"))
            ax.text(j + .5, y + .5, str(v), ha="center", va="center", fontsize=6.6,
                    color="white" if v >= 2 else INK)
    ax.set_xlim(0, 3)
    ax.set_ylim(-0.45, len(rows))
    ax.set_xticks([.5, 1.5, 2.5])
    ax.set_xticklabels(["alone", "+ context", "+ control"], fontsize=6.9)
    ax.xaxis.tick_top()
    ax.tick_params(length=0, pad=2)
    ax.set_yticks([len(rows) - 1 - i + .5 - (0.35 if r == "B03" else 0) for i, r in enumerate(rows)])
    ax.set_yticklabels([labels[r] for r in rows] if k == 0 else [], fontsize=7.4)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_title(name, fontsize=7.8, fontweight="semibold", pad=14)
    ax.axhline(len(rows) - 5 - 0.0, color="#d0d0d0", linewidth=0.6, xmin=0.02, xmax=0.98)
fig.savefig(OUT / "fig_related_file.pdf", bbox_inches="tight")
fig.savefig(OUT / "fig_related_file.png", dpi=220, bbox_inches="tight")
plt.close(fig)
print("design and related-file figures written; per-bug counts match analyze-output.txt")
