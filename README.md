# Puerto Rico Strategy Simulator

**English** | [繁體中文](README.zh-TW.md)

A research tool that uses large-scale Monte Carlo simulation, tree search and machine learning to look for the strongest strategies in the board game *Puerto Rico* (base game, 4-player focus). It runs hundreds of thousands of automated games between different strategy architectures, attributes wins to strategies, and trains stronger AI models through self-play iteration. It is not a playable game and has no player interface.

**Deterministic & reproducible**: with the same config, master seed and rules revision, multi-threaded simulation produces **exactly the same results game by game**, regardless of the thread count. The rules engine and the hand-written strategies are identical on Windows and Linux (every commit is checked on both with golden-sample tests). MCTS with a value model involves floating-point arithmetic: it reproduces exactly on the same platform and version, but across platforms the last floating-point digit may differ.

The full rules the engine implements are in [`rules.md`](rules.md) (Traditional Chinese only). Every interpretation the engine had to make where the rules are ambiguous has been checked against the official rulebook ([`docs/rules-interpretations.md`](docs/rules-interpretations.md)).


## Core AI decision architecture

The simulator implements two "search + learning" hybrids, to compare a tabular-feature model (GBDT) with a feed-forward neural network (MLP) in a multi-player resource-management game:

### 1. MCTS + GBDT position evaluation (value-only approximation)

This architecture uses **Monte Carlo Tree Search (MCTS with UCT selection)** as the look-ahead planner and a **gradient-boosted decision tree (GBDT)** as the static value function at leaf nodes, replacing random rollouts, which are expensive and high-variance. When the search reaches a leaf, the value model predicts the outcome (expected win and rank) from each seat's point of view directly.

* **Training**: offline, in Python, with Microsoft's open-source **LightGBM**.
* **Pure C#, zero-dependency inference**: no native DLLs. The engine parses the exported LightGBM model and turns all tree nodes into **flat numeric arrays** in contiguous memory for lock-free inference. Results match Python's native predictions **numerically** (unit tests check this within a tolerance).
* **Speed**: evaluating a full position for 4 seats (400 trees) takes about **20 µs** on a CPU, comparable to one lightweight 8-round random rollout.
* **Deterministic compute budget**: the search budget is a fixed **simulation count**, never wall-clock time, so results do not depend on hardware load or thread count, and reproduce exactly on the same platform and version (see the note above for cross-platform floating-point differences).

### 2. MCTS + MLP position evaluation (value-only approximation)

This architecture is equivalent to the GBDT one in search framework and role. It uses the same **MCTS with UCT selection (exploration constant $c$ defaults to `0.7`)** as the planner, and a **single-head value multi-layer perceptron (MLP)** as the static value function at leaf nodes, again replacing random rollouts. There is no policy head and no PUCT search, so no fixed action encoding, legal-action masking or softmax is needed: the network only predicts the outcome from each seat's point of view.

* **Network and training**: a plain feed-forward MLP backbone (two hidden layers of 256-128 by default, **ReLU** activations) with a single value output squashed to $(0, 1)$ by a **sigmoid**. It is trained offline in Python (PyTorch or a pure NumPy implementation) with a cross-entropy loss on soft labels in $[0, 1]$.
* **Pure C#, zero-dependency inference**: no ONNX Runtime and no native DLLs. The engine reads the JSON weight file exported from Python and runs fixed-order matrix multiply-accumulate on plain arrays. Results match Python's native predictions **numerically** (unit tests check this within a tolerance).
* **Light inference and deterministic budget**: the small fully connected network is cheap on a CPU (measured at roughly 1/1.5 to 1/3 of the GBDT's speed, see the model overview below). The search budget is again a fixed simulation count, so results do not depend on hardware load or thread count, and reproduce exactly on the same platform and version.

## Training pipeline and self-play iteration

An end-to-end loop of data generation, training and match evaluation. Every step can be run from the built-in **ML UI** (a job queue and model manager) without editing code:

1. **Data generation**: the Runner plays full games with hand-written (heuristic) strategies mixed with random players. At each decision point it samples a position with probability `1% ~ 5%` (as low as `0.1%` in local experiments) and records the board features (global resources, each player's board, current score and rank). When the game ends, each seat's final result (win and rank) is written back as the training label.
2. **Training**: a LightGBM regressor fits the labels (400 trees with 63 leaves each by default; a 10% validation set split strictly by game ID to prevent leakage; early stopping).
3. **Benchmark evaluation**: the trained value model is plugged into MCTS and played against the "plain MCTS" (300 simulations, random rollouts cut at 8 rounds) and several hand-written strategies, with a **seat-balanced** layout that removes first-seat bias. **Models are judged only by match win rate**; validation error (e.g. $R^2$) is just a sanity check that training behaved.
4. **Self-play iteration**: the strongest current model drives MCTS in self-play, collecting the positions that only occur in high-level games. The new data is merged with the old, a new model is trained, and the loop goes back to step 3.
5. **Artifact hashing**: every dataset, model and match report has a content hash covering the rules version, strategy versions, all hyper-parameters and seeds, so experiment versions can be compared exactly and stale artifacts are recognised automatically.

## Current machine-learning models
Unless a section says 3-player, all numbers are for the **4-player game**. Every model is evaluated with exactly the same benchmark setup and a seat-balanced layout:

* **Against plain MCTS**: model-guided MCTS (300 simulations) against plain MCTS (300 simulations, rollouts cut at 8 rounds), with the hand-written `cheap-engine` and `build-first` at the same table; **240 games** in total (random expectation in a 4-player game is 25%).
* **Against hand-written strategies**: `corn-shipper`, `corn-to-premium` and `build-first` at the same table, **408 games** in total; for reference, plain MCTS wins **84.9%** in this setup (62.5% against the tuned opponents, see the re-test below).
* **Significance**: the number after each win rate is the **95% confidence interval**; two win rates that fall inside each other's interval are treated as equally strong.

| Model | Training data (source and rows) | vs plain MCTS | vs hand-written | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `4p-v1` | Three hand-written strategies mixed with four random players, 20,000 games each (80,000 in total), 1% sampling; 2.08 M rows | 52.3% ± 6.3% | — | Hand-written data only: high average score, but in matches it only ties plain MCTS |
| `4p-v2` | `v1` data + **self-play 1** (four "MCTS + v1" players, 100 simulations, 4,000 games, 5% sampling; 0.49 M rows); 2.57 M rows | **68.1% ± 5.9%** | **94.6% ± 2.2%** | One round of self-play data lifts the win rate sharply; holds with a different seed (64.8%); in a roughly equal-time comparison (the model gets only 180 simulations) it still reaches 65.0% |
| `4p-v3` | `v2` data + **self-play 2** (generated by `v2`); 3.41 M rows | 66.9% ± 6.0% | 91.2% ± 2.8% | Head to head against `v2`: 49.0% vs 49.4%, no further significant gain |
| `4p-v4-hq` | `v3` data + **high-quality self-play** (`v2` against itself, 300 simulations, 20,000 games, 2% sampling) | 69.4% ± 5.8% | 90.7% ± 2.8% | Head to head against `v3` (1,440 games): 51.0% vs 47.7%, not significant; local experiment model (not in Git) |
| `4p-mlp-v2` (MLP) | Same as `v2` | 66.5% ± 6.0% | — | Neural-network baseline: as strong as LightGBM in matches, but about 1.5 to 3 times slower per CPU inference |

> Note: the numbers above were measured under rules revision 1 (see section 10 of [`docs/strategy-analysis.md`](docs/strategy-analysis.md)). The models were not retrained; re-running the same matches with the same seeds under rules revision 2 gives the following. All differences are within the confidence intervals, so the conclusions do not change:

| Model | vs plain MCTS (rules rev 1 → 2) | vs hand-written (rules rev 1 → 2) |
| :--- | :--- | :--- |
| `4p-v1` | 52.3% → 56.2% | — |
| `4p-v2` | 68.1% → 65.4% | 94.6% → 92.0% |
| `4p-v3` | 66.9% → 71.7% | 91.2% → 90.7% |
| `4p-mlp-v2` | 66.5% → 68.3% | — |
| Plain MCTS (300 sims) | — | 84.9% → 80.9% |
| `4p-v3` vs `4p-v2` head to head | 49.0% vs 49.4% → 52.3% vs 46.0% | — |


### Re-test after tuning the hand-written strategies (2026-12)

The hand-written strategies' weight on the coins lying on role cards was tuned with MCTS as a sparring partner (4-player, [`docs/strategy-analysis.md`](docs/strategy-analysis.md) sections 9.3 and 9.4), which made the hand-written opponents (`corn-to-premium`, `build-first`, `harbor-rush`, `cheap-engine`) much stronger. The models were not retrained; the same matches (same configs and seeds) were re-run against the new opponents. Absolute win rates fall, the ranking does not change:

![4-player models: win rate of model-guided MCTS against plain MCTS and against the hand-written strategies; diamonds mark the earlier results](docs/img/model-winrates.png)

| Model | vs plain MCTS (240 games) | vs hand-written (408 games) |
| :--- | :--- | :--- |
| `4p-v1` | 38.1% ± 6.1% | — |
| `4p-v2` | 60.4% ± 6.2% | 68.6% ± 4.5% |
| `4p-v3` | 61.7% ± 6.2% | 69.7% ± 4.5% |
| `4p-mlp-v2` | 62.5% ± 6.1% | — |
| `4p-v2` + `leafRollout` 40 (the recommended 4-player setting) | **75.2% ± 5.5%** | **83.1% ± 3.6%** |
| Plain MCTS (300 sims) | — | 62.5% ± 4.7% |
| `4p-v3` vs `4p-v2` head to head | 48.3% vs 42.7% | — |

The 4-player chart is drawn by `docs/img/make_model_winrates.py` (the 3-player one by `make_model_winrates_3p.py`) from the result files (`mcts/value/*.json` and `mcts/4p-mcts300-default-vs-hand.json`); the diamonds are the earlier numbers from the table above.

### Key findings and next steps

* **Coverage of the data distribution decides the result**: `v1`, trained on hand-written games only, merely ties plain MCTS; after one round of self-play data, `v2` leads by a wide margin. But training on self-play data **alone** (0.49 M rows) drops the win rate to `41.0%`. Early hand-written/random games provide broad coverage of the state space, while self-play data describes the state distribution of high-level play precisely; the combination works best.
* **Current features and model capacity are at diminishing returns**: 10× more hand-written data, a second self-play round (`v3`), deeper self-play search (`v4-hq`) and a bigger tree model (800 trees, 127 leaves; a tie with the original in a roughly equal-time comparison) all change the win rate only within the error margin. With the current feature set the 4-player model is close to its ceiling; **the next step is richer feature engineering** (for example predicting the opponents' intent: "which role will the next opponent most likely pick") and a larger search budget.
* **3-player models**: `3p-v4` (rules version 2 data, two self-play rounds) with `leafRollout` 40 beats plain MCTS 80.2% to 15.6% and the hand-written table 82.9% (240 games, 3 seats; `leafRollout` 40 is now the default for 3 players too; analysis section 10.16).
* **Offline metrics and match strength diverge**: validation $R^2$ does not rise monotonically with match win rate, so model iteration is judged strictly by **seat-balanced match win rate**.

For the full development log and parameters of every model see [`docs/models.md`](docs/models.md); for the experiment analysis see section 10 of [`docs/strategy-analysis.md`](docs/strategy-analysis.md).

### What moves the win rate: search budget versus look-ahead

![Win-rate gap of stronger MCTS settings over the baseline: doubling or quadrupling simulations is not significant, while leafRollout 20 to 80 adds 14 to 21 points](docs/img/leafrollout-levers.png)

Doubling the simulation count changes nothing measurable and quadrupling gives about +5 points (not significant) at four times the time. Playing a few random decisions ahead before the model values a leaf (`leafRollout`) gives +14 to +21 points at almost no extra cost, and collapses when the rollout runs so deep that the model is no longer used (160). That is why 40 is the default for 4 players ([`docs/strategy-analysis.md`](docs/strategy-analysis.md) 10.8 and 10.10). The chart is drawn by `docs/img/make_readme_charts.py`.

## Hand-written strategies

The hand-written strategies are also the baseline the models are measured against, so their own ranking has to be trustworthy. It is sensitive to two things, shown below: the seating order of the simulation, and a single tuned parameter.

![Win rate of four hand-written strategies under different seating orders: the ranking changes with the order, and only random seating is unbiased](docs/img/seat-order-bias.png)

This is why every comparison uses random or seat-balanced seating, never a fixed order ([`docs/strategy-analysis.md`](docs/strategy-analysis.md) section 0).

![Win rate of four hand-written strategies before and after tuning the role-card coin weight: corn-to-premium rises from 19.7% to 46.6%, build-first falls from 41.1% to 18.9%](docs/img/handwritten-hierarchy.png)

| Name | Style |
|---|---|
| `corn-shipper` | Corn shipping: plenty of corn, ship corn every time, buy only a few useful buildings |
| `corn-to-premium` | Corn early, then tobacco/coffee in mid-game, build the matching production buildings and sell to the trading house for coins |
| `harbor-rush` | Build the Harbor first (+1 VP per shipment), then score through many shipments of several kinds of goods |
| `build-first` | Turn coins into buildings as fast as possible, aiming at large buildings with end-game bonuses |
| `cheap-engine` | Distilled from MCTS play: cheap buildings early, few plantations, frequent small shipments |
| `wharf-rush` | Farm first, then buy the Wharf, and ship the biggest pile on the private ship every time (about 16–19% in 4-player, about 41% in 3-player; MCTS sparring shows the Wharf is not that strong, see section 7 of `docs/strategy-analysis.md`) |
| `wharf-premium` | Wharf variant: sell tobacco/coffee for money first, then buy the Wharf (no better than wharf-rush, analysis 7.5) |
| `corn-monopoly` | Spoiler: corners corn, hoards it and never ships, just takes part (a corn-shipper at the same table wins about 11–27 percentage points less) |
| `corn-monopoly-tiles`, `corn-monopoly-hoard` | Two variants of the monopoly style (only grab plantations / only hoard goods) that separate the two ways of spoiling (analysis 7.4) |
| `random`, `guided-random` | Random baseline / random weighted by action type |

### 3-player models

Same method with three seats (random expectation 33.3%), balanced, **240 games** per column, 300 simulations. "vs plain MCTS": plain MCTS (300 simulations) and `cheap-engine` at the table (seed 9191); "vs hand-written": `corn-shipper` and `build-first` (seed 5252). `3p-v3` and the plain MCTS reference come from rules version 1; `3p-v4` was trained on rules version 2 data (hand-written and random games plus two self-play rounds, `leafRollout` 40). Details: `docs/strategy-analysis.md` section 10.16.

![3-player models: win rate of model-guided MCTS against plain MCTS and against the hand-written strategies](docs/img/model-winrates-3p.png)

| Model | vs plain MCTS | vs hand-written |
| :--- | :--- | :--- |
| `3p-v3` (`leafRollout` 0) | 53.5% ± 6.3% | 55.8% ± 6.3% |
| `3p-v3` + `leafRollout` 40 | 74.8% ± 5.5% | 81.5% ± 4.9% |
| `3p-v4` + `leafRollout` 40 (the recommended 3-player setting) | **80.2% ± 5.0%** | **82.9% ± 4.8%** |
| Plain MCTS (300 sims) | — | 67.5% ± 5.9% |
| `3p-v3`: `leafRollout` 40 vs 0, same table (480 games) | 68.2% vs 28.6% | — |
| `3p-v4` vs `3p-v3`, both `leafRollout` 40 (480 games) | 52.0% vs 46.6% (not significant) | — |

In addition, `mcts` is a UCT tree search (simulation count only, no time limit) that can use the value models above (the `valueModel` parameter). With a model on 3 or 4 players the leaf is first played on for `leafRollout` decisions of a random rollout before the model values it; the default is 40 (at about the same cost it beat 0 by 20 points head to head in 4-player, `docs/strategy-analysis.md` 10.10, and by about 40 points in 3-player, 10.16). The 4-player win rates in the first model tables are for `leafRollout` 0.

## Quick start

Requires the .NET 8 SDK.

```bash
dotnet build -c Release
dotnet test -c Release
```

Run a simulation (the Runner can run for a long time; Ctrl+C writes the current result, and `--resume` continues):

```bash
dotnet run -c Release --project Runner -- --config config.strategies-compare.json --games 100000 --out result.json
```

Open the Dashboard (dark UI at http://localhost:5080, reads the `results/` folder; English by default, the language button at the bottom of the left menu switches to Traditional Chinese):

```bash
dotnet run -c Release --project Dashboard
```

> If the Dashboard looks unstyled, force-refresh with Ctrl+F5. The Dashboard and the ML UI can read any path on the server, so use them on localhost only.

Machine learning (the ML UI, which trains the position-value models for MCTS) needs Python 3. **On a new machine, run this once from the project root first:**

```bash
python -m pip install -r ml/requirements.txt
```

(Use `python -m pip` rather than plain `pip`: with several Pythons installed, e.g. Anaconda and python.org, `pip` may install into a different one.) Then start the ML UI from the "Machine learning" item in the Dashboard's left menu by clicking "ML UI not running ○" (on Windows a cmd window opens; once started it turns into a green "ML UI running ●"), or run `ml/start-ui.cmd` (Windows) / `ml/start-ui.sh` yourself. When a package is missing, both show which Python is used and the exact command to run. The ML UI is also English by default and can switch to Traditional Chinese. See `ml/README.md` for details and `docs/models.md` for the development log of each model.

### Dashboard features

| Page | Purpose |
|---|---|
| HOME | Introduction and descriptions of each strategy style |
| Simulate | Pick strategies, number of games and seed; run a normal match or a parameter sweep |
| Results | Full analysis of one result file: win rates with confidence intervals, score breakdown, buildings vs win rate, governors, end-game reasons; the "game list" at the bottom lets you browse and filter games (round, winner, margin, player score/buildings…) and jump to the replay |
| Overview | Aggregates several result files into each strategy's average win rate and a pairwise matrix |
| Compare | Two result files side by side, to see whether a win-rate difference is significant |
| Replay | Replays one game step by step with the board (player cards arranged around the supply in turn order) and an explanation of every action; for MCTS players it also lists visits and mean reward of every legal action |
| Parameter sweep | Vary one strategy parameter against fixed opponents to find better values |
| Config | Edit and validate simulation configs (JSON) |
| Version control | Rules version, engine version, each strategy's version and what each version changed |

### Configs and reproducing experiments

- Config examples: `config.example.json` (3 players), `config.4p.example.json`, `config.sweep.example.json`; the Runner and the Dashboard share one JSON format.
- Configs of each tournament and tuning round: `tournaments/` (re-run with `tournaments/run.sh`), `sweeps/`, `mcts/`; output goes to the git-ignored `results/`.
