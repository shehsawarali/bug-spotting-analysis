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
H = 31.7
BOT = 1.9
fig = plt.figure(figsize=(7.0, (H - BOT) / 10))
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 70)
ax.set_ylim(BOT, H)
ax.axis("off")
LINE = 1.22
HEAD, BODY, NOTE = 6.9, 6.3, 6.1   # font sizes of card headings, card bullets and notes under the cards
LEFT, BUL, RIGHT = 0.75, 0.9, 0.3  # card padding, bullet indent, minimum space after the longest line
CONT = 1.02                        # line step inside a wrapped bullet ("\n" in its text)
checks = []                        # (text artist, right limit) pairs, checked after drawing
renderer = fig.canvas.get_renderer()
inv = ax.transData.inverted()


def text(x, y, s, size=6.5, weight="normal", color=INK, ha="left", va="top"):
    return ax.text(x, y, s, fontsize=size, fontweight=weight, color=color, ha=ha, va=va, linespacing=1.3)


def width(s, size, weight="normal"):
    t = text(0, 10, s, size=size, weight=weight)
    bb = inv.transform(t.get_window_extent(renderer))
    t.remove()
    return bb[1][0] - bb[0][0]


def card_width(items):
    """Narrowest card that fits every (heading, bullet lines) item in a column."""
    need = 0.0
    for head, lines in items:
        need = max(need, LEFT + width(head, HEAD, "semibold") + RIGHT,
                   *[LEFT + BUL + width(part, BODY) + RIGHT for ln in lines for part in ln.split("\n")])
    return round(need + 0.05, 2)


def block(lines, step=LINE):
    """Height taken by a list of bullets, counting wrapped continuation lines."""
    return sum(step + CONT * ln.count("\n") for ln in lines)


def bullets(x, y, lines, color=INK2, size=BODY, step=LINE, right=None):
    for ln in lines:
        text(x, y, "\u2022", size=size, color=color)
        for k, part in enumerate(ln.split("\n")):
            t = text(x + BUL, y - CONT * k, part, size=size, color=color)
            if right is not None:
                checks.append((t, right))
        y -= step + CONT * ln.count("\n")


def card(x, top, w, head, lines, fill=BOX, headcolor=INK, edge="none", ls="-", h=None):
    """A rounded card; with h larger than its content needs, the content is centred vertically."""
    need = 0.9 + 1.35 + block(lines) + 0.6 if lines else 2.6
    h = need if h is None else h
    assert h >= need - 1e-9, (head, h, need)
    ax.add_patch(FancyBboxPatch((x, top - h), w, h, boxstyle="round,pad=0,rounding_size=0.6", facecolor=fill,
                                edgecolor=edge, linewidth=0.9, linestyle=ls))
    off = (h - need) / 2
    if lines:
        t = text(x + LEFT, top - off - 0.85, head, size=HEAD, weight="semibold", color=headcolor)
    else:
        t = text(x + LEFT, top - h / 2, head, size=HEAD, weight="semibold", color=headcolor, va="center")
    checks.append((t, x + w - RIGHT + 0.01))
    bullets(x + LEFT, top - off - 2.25, lines, right=x + w - RIGHT + 0.01)
    return top - h


def arrow(x0, y0, x1, y1, color="#8c95a3", style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle=style, mutation_scale=7, color=color,
                                 linewidth=0.8, linestyle=ls, shrinkA=0, shrinkB=0, zorder=3))


PROMPT = dict(fill="#eaf2fd", headcolor="#1b64be")                                 # full-PR prompt, blue
AGENT = dict(fill="#ffffff", headcolor="#0b6b55", edge="#00b894", ls=(0, (3, 2)))  # agentic review, green
SCORE = dict(fill="#efecfc", headcolor="#5639c9")

C1 = [("34-file Python repository", []), ("25 test-validated bugs", [])]
C2 = [("Arm 1 \u00b7 Full-PR prompt", ["One bug per PR", "PR size varies from 1 to 34 files",
                                    "Related vs. unrelated second file"]),
      ("Arm 2 \u00b7 Full-PR prompt", ["14 bugs per PR", "PR size varies from 14 to 34 files"]),
      ("Arm 3 \u00b7 Agentic review", ["14 bugs per PR", "Same PRs and file orders\nas Arm 2"])]
C3 = [("Full-PR prompt", ["Entire PR in a single prompt", "All files shown with numbered lines", "No tools"]),
      ("Tool-using agent", ["Reads and searches repository files", "Read-only access"])]
C4 = [("Automatic detection", ["Correct file and line within\nscoring tolerance",
                               "Missing statements within \u00b13 lines"]),
      ("Manual adjudication", ["Unmatched findings within 10 lines\nof a missed bug",
                               "Correct root cause required for credit"]),
      ("False positive", ["Matches no injected bug", "Matches no known issue"])]
NOTES2 = ["Whole files staged as additions", "File order shuffled per review", "Bug-free PRs as controls"]
NOTES3 = ["Qwen3.8 Flash and GLM 5.3 Flash", "Three runs per condition"]

# column widths from their longest labels, leftover width split between the two arrow gaps
W1, W2, W3, W4 = (card_width(c) for c in (C1, C2, C3, C4))
W3 = max(W3, 0.1 + BUL + max(width(n, NOTE) for n in NOTES3) + 0.1)
RQW, RQGAP, MARGIN = 3.15, 0.55, 0.3
ARROWGAP = (70 - 2 * MARGIN - (W1 + W2 + RQW + RQGAP + W3 + W4)) / 2
assert ARROWGAP >= 1.4, ARROWGAP
X1 = MARGIN
X2 = X1 + W1 + ARROWGAP
X3 = X2 + W2 + RQW + RQGAP
X4 = X3 + W3 + ARROWGAP
print("figure 1 column widths", W1, W2, W3, W4, "arrow gap", round(ARROWGAP, 2))

for (x, w, n, title), c in zip([(X1, W1, "1", "Codebase"), (X2, W2, "2", "Experimental Arms"),
                                (X3, W3, "3", "Review Modes"), (X4, W4, "4", "Scoring")], ACC):
    ax.add_patch(plt.Circle((x + 0.85, H - 1.4), 0.8, color=c))
    text(x + 0.85, H - 1.4, n, size=6.3, weight="bold", color="white", ha="center", va="center")
    text(x + 2.2, H - 1.35, title, size=8.0, weight="semibold", va="center")
    ax.plot([x, x + w], [H - 2.75, H - 2.75], color=c, linewidth=1.4, solid_capstyle="butt")
TOP, GAP = H - 3.6, 0.8

# column 1
y = card(X1, TOP, W1, *C1[0])
y1 = card(X1, y - GAP, W1, *C1[1])

# column 2, arm headings coloured by review mode
a1 = card(X2, TOP, W2, *C2[0], headcolor=PROMPT["headcolor"])
a2 = card(X2, a1 - GAP, W2, *C2[1], headcolor=PROMPT["headcolor"])
a3 = card(X2, a2 - GAP, W2, *C2[2], headcolor=AGENT["headcolor"])
bullets(X2 + 0.1, a3 - 0.7, NOTES2, size=NOTE, step=1.1, right=X2 + W2 + RQW)
arrow(X1 + W1 + 0.35, (TOP + y1) / 2, X2 - 0.35, (TOP + y1) / 2)
bx = X2 + W2
ax.plot([bx + 0.4, bx + 1.0, bx + 1.0, bx + 0.4], [TOP - 0.4, TOP - 0.4, a1 + 0.4, a1 + 0.4], color=INK2, linewidth=0.6)
checks.append((text(bx + 1.3, (TOP + a1) / 2, "RQ1\nRQ2", size=5.9, weight="semibold", color=INK2, va="center"),
               bx + RQW))
ax.plot([bx + 0.4, bx + 1.0, bx + 1.0, bx + 0.4], [a1 - GAP - 0.4, a1 - GAP - 0.4, a3 + 0.4, a3 + 0.4], color=INK2,
        linewidth=0.6)
text(bx + 1.3, (a1 - GAP + a3) / 2, "RQ3", size=5.9, weight="semibold", color=INK2, va="center")

# column 3, each mode box spans the arms that use it
r1 = card(X3, TOP, W3, *C3[0], h=TOP - a2, **PROMPT)
r2 = card(X3, a2 - GAP, W3, *C3[1], h=a2 - GAP - a3, **AGENT)
assert abs(r1 - a2) < 1e-9 and abs(r2 - a3) < 1e-9
bullets(X3 + 0.1, r2 - 0.7, NOTES3, size=NOTE, step=1.1, right=X3 + W3)

# column 4
s1 = card(X4, TOP, W4, *C4[0], **SCORE)
s2 = card(X4, s1 - GAP, W4, *C4[1], **SCORE)
s3 = card(X4, s2 - GAP, W4, *C4[2])
arrow(X3 + W3 + 0.35, (TOP + s3) / 2, X4 - 0.35, (TOP + s3) / 2)

# answer key
yk = 2.7
kx0, kx1 = X1 + W1 / 2, X4 + W4 - 0.6
ax.plot([kx0, kx0], [y1 - 0.2, yk], color=KEY, linewidth=0.8, linestyle=(0, (3, 2)))
ax.plot([kx0, kx1], [yk, yk], color=KEY, linewidth=0.8, linestyle=(0, (3, 2)))
arrow(kx1, yk, kx1, s3 - 0.2, color=KEY, ls=(0, (3, 2)))
ax.text((kx0 + kx1) / 2, yk, "  Hidden answer key with ground-truth bug locations  ", fontsize=6.3,
        fontweight="semibold", color=KEY, ha="center", va="center", backgroundcolor="white")

# every label must end inside its box, and the lowest notes must clear the answer-key line
fig.canvas.draw()
lows = []
for t, right in checks:
    bb = inv.transform(t.get_window_extent())
    assert bb[1][0] <= right, (t.get_text(), round(bb[1][0], 2), right)
    lows.append(bb[0][1])
assert min(lows) > yk + 1.0, min(lows)
assert X4 + W4 <= 70 - MARGIN + 1e-9
print("figure 1 labels fit; lowest text", round(min(lows), 2), "answer key at", yk)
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
