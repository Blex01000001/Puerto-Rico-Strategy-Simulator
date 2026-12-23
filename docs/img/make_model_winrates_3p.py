"""Draws docs/img/model-winrates-3p.png (the README 3-player win-rate chart).

Run: python3 docs/img/make_model_winrates_3p.py
Numbers: docs/strategy-analysis.md section 10.16 and docs/models.md (3-player): win share and 95% confidence half-width in
percentage points, 240 games each, 300 simulations. Configs: mcts/value/3p-*.json (seeds 9191 and 5252); the `3p-v4` runs
use the model in ml/models/3p-v4.txt. The 3p-v3 and plain MCTS reference numbers were measured under rules version 1.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# name: (win %, 95% half-width)
VS_MCTS = {  # table: model MCTS, plain MCTS, cheap-engine (seed 9191)
    "3p-v3 (leafRollout 0)": (53.5, 6.3),
    "3p-v3 + leafRollout 40": (74.8, 5.5),
    "3p-v4 + leafRollout 40": (80.2, 5.0),
}
VS_HAND = {  # table: model MCTS, corn-shipper, build-first (seed 5252)
    "plain MCTS (reference)": (67.5, 5.9),
    "3p-v3 (leafRollout 0)": (55.8, 6.3),
    "3p-v3 + leafRollout 40": (81.5, 4.9),
    "3p-v4 + leafRollout 40": (82.9, 4.8),
}
BAR, EDGE, REF = "#2f6fb0", "#1b3f66", "#8a8a8a"

fig, axes = plt.subplots(1, 2, figsize=(11, 3.9), dpi=160, gridspec_kw={"width_ratios": [1, 1]})
for ax, title, data in ((axes[0], "vs plain MCTS (240 games)", VS_MCTS), (axes[1], "vs hand-written strategies (240 games)", VS_HAND)):
    names = list(data)[::-1]
    for i, n in enumerate(names):
        win, err = data[n]
        colour = REF if n.startswith("plain") else BAR
        ax.barh(i, win, xerr=err, color=colour, edgecolor=EDGE if colour == BAR else "#555", height=0.58,
                error_kw={"ecolor": "#222", "capsize": 3, "lw": 1})
        ax.text(1.5, i, f"{win:.1f}%", va="center", ha="left", fontsize=10, fontweight="bold", color="white")
    ax.axvline(100 / 3, color="#999", ls="--", lw=1)
    ax.set_yticks(range(len(names)), names, fontsize=9)
    ax.set_xlim(0, 100)
    ax.set_xlabel("win rate (%)", fontsize=9)
    ax.set_title(title, fontsize=11, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="x", color="#eee", lw=0.8)
    ax.set_axisbelow(True)
handles = [plt.Rectangle((0, 0), 1, 1, color=BAR), plt.Line2D([], [], color="#999", ls="--")]
fig.legend(handles, ["bars: win rate, whiskers: 95% CI", "33.3% = equal share at a 3-player table"],
           loc="lower center", ncol=2, fontsize=8.5, frameon=False)
fig.suptitle("3-player models: win rate of model-guided MCTS (300 simulations, seat-balanced)", fontsize=11.5, x=0.02, ha="left")
fig.tight_layout(rect=(0, 0.07, 1, 0.94))
fig.savefig("docs/img/model-winrates-3p.png", facecolor="white")
