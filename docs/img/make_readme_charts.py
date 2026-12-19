"""Draws the README charts docs/img/seat-order-bias.png, handwritten-hierarchy.png and leafrollout-levers.png.

Run from the repository root: python3 docs/img/make_readme_charts.py
Numbers are copied from docs/strategy-analysis.md (sections 0, 1/9.3, 10.8, 10.10); update both together.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, DARK, RED, GREY = "#2f6fb0", "#1b3f66", "#c0504d", "#8a8a8a"
COLORS = {"corn-shipper": "#d9a441", "corn-to-premium": "#7b5ea7", "harbor-rush": "#3a9d8f", "build-first": "#2f6fb0"}


def clean(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#eee", lw=0.8)
    ax.set_axisbelow(True)


# 1. Seat order bias (section 0): 4 players, 30,000 games each
orders = ["corn, premium,\nharbor, build\n(rotate)", "premium, corn,\nharbor, build\n(rotate)",
          "premium, harbor,\ncorn, build\n(rotate)", "any order, shuffled\neach game\n(random)"]
wins = {"corn-shipper": [23.8, 5.6, 2.3, 11.2], "corn-to-premium": [18.7, 26.2, 27.0, 20.1],
        "harbor-rush": [16.3, 14.3, 25.4, 28.5], "build-first": [41.2, 53.9, 45.3, 40.2]}
fig, ax = plt.subplots(figsize=(10, 4.6), dpi=160)
w = 0.2
for k, (name, vals) in enumerate(wins.items()):
    xs = [i + (k - 1.5) * w for i in range(4)]
    ax.bar(xs, vals, w, label=name, color=COLORS[name], edgecolor="white")
    for x, v in zip(xs, vals):
        ax.text(x, v + 0.8, f"{v:.0f}", ha="center", fontsize=8)
ax.axvspan(2.5, 3.5, color="#eef4fa", zorder=0)
ax.axhline(25, color="#999", ls="--", lw=1)
ax.set_xticks(range(4), orders, fontsize=8.5)
ax.set_ylabel("win rate (%)", fontsize=9)
ax.set_ylim(0, 62)
clean(ax)
ax.legend(ncol=4, fontsize=8.5, frameon=False, loc="upper center")
ax.set_title("Same four strategies, same game: only the seating order changes the ranking", fontsize=11.5, loc="left")
fig.text(0.01, 0.01, "4-player, 30,000 games per bar. Dashed line = 25% equal share. Shaded: the unbiased estimate used for all comparisons.",
         fontsize=8, color="#555")
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig("docs/img/seat-order-bias.png", facecolor="white")
plt.close(fig)

# 2. Hand-written hierarchy before / after tuning role-coin weight (sections 1, 9.3), 100,008 games
names = ["corn-to-premium", "harbor-rush", "build-first", "corn-shipper"]
before = {"corn-to-premium": 19.7, "harbor-rush": 28.0, "build-first": 41.1, "corn-shipper": 11.2}
after = {"corn-to-premium": 46.6, "harbor-rush": 20.5, "build-first": 18.9, "corn-shipper": 14.0}
fig, ax = plt.subplots(figsize=(8.5, 4.2), dpi=160)
for i, n in enumerate(names):
    ax.bar(i - 0.2, before[n], 0.38, color="#bcc8d6", edgecolor="#8a9bb0")
    ax.bar(i + 0.2, after[n], 0.38, color=COLORS[n], edgecolor="white")
    ax.text(i - 0.2, before[n] + 0.8, f"{before[n]:.1f}", ha="center", fontsize=9)
    ax.text(i + 0.2, after[n] + 0.8, f"{after[n]:.1f}", ha="center", fontsize=9, fontweight="bold")
ax.axhline(25, color="#999", ls="--", lw=1)
ax.set_xticks(range(4), names, fontsize=9.5)
ax.set_ylabel("win rate (%)", fontsize=9)
ax.set_ylim(0, 55)
clean(ax)
ax.legend([plt.Rectangle((0, 0), 1, 1, color="#bcc8d6"), plt.Rectangle((0, 0), 1, 1, color=BLUE)],
          ["before tuning role-card coin weight", "after tuning (current defaults)"], frameon=False, fontsize=8.5)
ax.set_title("Tuning one parameter reshuffles the strategy hierarchy", fontsize=11.5, loc="left")
fig.text(0.01, 0.01, "4-player, four strategies at one table, 100,008 games, seat-balanced.", fontsize=8, color="#555")
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig("docs/img/handwritten-hierarchy.png", facecolor="white")
plt.close(fig)

# 3. What makes MCTS stronger (10.8, 10.10): win-rate gap of the stronger setting over the baseline at the same table
fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), dpi=160, gridspec_kw={"width_ratios": [4, 5]})
ax = axes[0]
labels = ["2x simulations\n(300 vs 600)", "4x simulations\n(300 vs 1200)"]
gaps = [0.4, 5.0]
ax.bar(range(2), gaps, 0.55, color=GREY, edgecolor="#555", yerr=[9, 9], error_kw={"ecolor": "#222", "capsize": 3, "lw": 1})
for i, g in enumerate(gaps):
    ax.text(i, g + 10.2, f"+{g:.1f}", ha="center", fontsize=10, fontweight="bold")
ax.set_xticks(range(2), labels, fontsize=9)
ax.set_ylim(-10, 30)
ax.axhline(0, color="#333", lw=0.8)
ax.set_ylabel("win-rate gap over the baseline (points)", fontsize=9)
ax.set_title("More search: not significant", fontsize=11, loc="left")
clean(ax)
ax = axes[1]
lr = [20, 40, 80, 160]
gap = [13.9, 20.0, 21.0, 4.7]
ax.plot(lr, gap, marker="o", color=BLUE, lw=2, ms=7)
ax.fill_between(lr, [g - 6.4 for g in gap], [g + 6.4 for g in gap], color=BLUE, alpha=0.12, lw=0)
for x, y in zip(lr, gap):
    ax.annotate(f"+{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 10), ha="center", fontsize=10, fontweight="bold")
ax.axhline(0, color="#333", lw=0.8)
ax.set_xscale("log", base=2)
ax.set_xticks(lr, [str(v) for v in lr])
ax.set_ylim(-10, 30)
ax.set_xlabel("leafRollout (random decisions played before the model values the leaf)", fontsize=9)
ax.set_title("Look-ahead before evaluating: large, nearly free, peaks at 40-80", fontsize=11, loc="left")
clean(ax)
fig.suptitle("What makes MCTS + value model stronger? (4-player, same table, balanced seats)", fontsize=11.5, x=0.02, ha="left")
fig.text(0.01, 0.01, "Gap = win rate of the stronger setting minus baseline (300 simulations, leafRollout 0), 480-960 games per point; "
         "band / whiskers ~ 95% CI.", fontsize=8, color="#555")
fig.tight_layout(rect=(0, 0.04, 1, 0.94))
fig.savefig("docs/img/leafrollout-levers.png", facecolor="white")
