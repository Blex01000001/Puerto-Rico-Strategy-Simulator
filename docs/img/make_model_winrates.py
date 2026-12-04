"""Draws docs/img/model-winrates.png (the README win-rate chart).

Run: python3 docs/img/make_model_winrates.py
The numbers are the 2026-12 re-test of the 4-player models after the hand-written strategies' role-coin weights were tuned
(docs/strategy-analysis.md sections 9.3 and 9.4; docs/models.md): the same configs and seeds as before (mcts/value/*.json,
mcts/4p-mcts300-default-vs-hand.json), win share and 95% confidence half-width in percentage points. 'before' is the earlier
rules-revision-2 result (README table), shown as a diamond.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# name: (win %, 95% half-width, before %)
VS_MCTS = {  # 240 games, seed 9191, table: model MCTS, plain MCTS, cheap-engine, build-first
    "4p-v1": (38.1, 6.1, 56.2),
    "4p-v2": (60.4, 6.2, 65.4),
    "4p-v3": (61.7, 6.2, 71.7),
    "4p-mlp-v2": (62.5, 6.1, 68.3),
    "4p-v2 + leafRollout 40": (75.2, 5.5, 77.3),
}
VS_HAND = {  # 408 games, seed 5151, table: model MCTS, corn-shipper, corn-to-premium, build-first
    "plain MCTS (reference)": (62.5, 4.7, 80.9),
    "4p-v2": (68.6, 4.5, 92.0),
    "4p-v3": (69.7, 4.5, 90.7),
    "4p-v2 + leafRollout 40": (83.1, 3.6, 95.0),
}
BAR, EDGE, OLD, REF = "#2f6fb0", "#1b3f66", "#c0504d", "#8a8a8a"

fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), dpi=160, gridspec_kw={"width_ratios": [5, 4]})
for ax, title, data in ((axes[0], "vs plain MCTS (240 games)", VS_MCTS), (axes[1], "vs hand-written strategies (408 games)", VS_HAND)):
    names = list(data)[::-1]
    for i, n in enumerate(names):
        win, err, old = data[n]
        colour = REF if n.startswith("plain") else BAR
        ax.barh(i, win, xerr=err, color=colour, edgecolor=EDGE if colour == BAR else "#555", height=0.58,
                error_kw={"ecolor": "#222", "capsize": 3, "lw": 1})
        ax.text(1.5, i, f"{win:.1f}%", va="center", ha="left", fontsize=10, fontweight="bold", color="white")
        ax.plot(old, i, marker="D", ms=6, color=OLD, ls="none", zorder=5)
    ax.axvline(25, color="#999", ls="--", lw=1)
    ax.set_yticks(range(len(names)), names, fontsize=9)
    ax.set_xlim(0, 105)
    ax.set_xlabel("win rate (%)", fontsize=9)
    ax.set_title(title, fontsize=11, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="x", color="#eee", lw=0.8)
    ax.set_axisbelow(True)
handles = [plt.Rectangle((0, 0), 1, 1, color=BAR), plt.Line2D([], [], marker="D", color=OLD, ls="none", ms=6), plt.Line2D([], [], color="#999", ls="--")]
fig.legend(handles, ["now (bars: win rate, whiskers: 95% CI)", "before hand-written role-coin tuning", "25% = equal share at a 4-player table"],
           loc="lower center", ncol=3, fontsize=8.5, frameon=False)
fig.suptitle("4-player models: win rate of model-guided MCTS (300 simulations, seat-balanced)", fontsize=11.5, x=0.02, ha="left")
fig.tight_layout(rect=(0, 0.06, 1, 0.95))
fig.savefig("docs/img/model-winrates.png", facecolor="white")
