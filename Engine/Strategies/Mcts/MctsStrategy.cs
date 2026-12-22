using System.Text.Json;
using PuertoRico.Engine.Game;

namespace PuertoRico.Engine.Strategies.Mcts;

/// <summary>
/// Monte-Carlo tree search (UCT, "open loop"): every simulation clones the real state, re-seeds its random
/// generator (so chance events such as plantation draws differ per simulation) and walks the tree by applying
/// actions. Nodes are keyed by the action path only, never by a stored state.
/// Each simulation: select by UCT using the reward of the seat acting at that node, expand one untried action,
/// finish the game with the rollout policy (every seat plays <c>rolloutStrategy</c>), back up the final result
/// for every seat. Only the simulation count limits the work, never time, so results are reproducible.
/// Parameters: <c>simulations</c> (default 200 per decision), <c>exploration</c> (UCT constant, default 0.7, rewards are in [0,1]),
/// <c>rolloutStrategy</c> (any registered strategy name except mcts, default <c>random</c>: with 300 simulations random rollouts won 90% against three hand-written strategies, build-first rollouts only 57%, see docs/strategy-analysis.md), <c>rolloutMaxDecisions</c> (default 3000), <c>rolloutRounds</c> (default 8; 0 = play to the end; N = stop N rounds after the leaf and
/// rank the players by their current points: as strong as full rollouts at about half the cost, see docs/strategy-analysis.md).
/// <c>valueModel</c> (default empty = rollouts as above): path of a learned value function (LightGBM text model or MLP JSON, see
/// <see cref="IValueModel"/> and ml/README.md). With a model the leaf is not rolled out to the end: after <c>leafRollout</c> decisions
/// of the rollout policy the model estimates every seat's reward; <c>rolloutRounds</c> is then ignored. <c>leafRollout</c> defaults to
/// <see cref="DefaultLeafRollout"/> with a model and 3 or 4 players (4p-v2: +20 points against 0 at about the same cost, docs/strategy-analysis.md 10.10; 3p-v3: 68.2% against 28.6%, 10.14)
/// and to 0 otherwise.
/// Selection, expansion and back-up are unchanged. Terminal leaves always use the real score.
/// The tree search sees the full state (opponents' VP chips included) as the architecture notes allow for MCTS.
/// </summary>
public sealed class MctsStrategy : IStrategy, IDecisionExplainer, ISearchTracer, IResolvesParameters
{
    /// <summary>leafRollout used when a value model is given and the table has 4 players and the config does not say (otherwise 0).</summary>
    public const int DefaultLeafRollout = 40;

    private const double WinWeight = 0.6;
    private static readonly IReadOnlyDictionary<string, JsonElement> NoParams = new Dictionary<string, JsonElement>();

    private readonly int _simulations;
    private readonly double _exploration;
    private readonly string _rolloutName;
    private readonly int _rolloutMaxDecisions;
    private readonly int _rolloutRounds;
    private readonly IValueModel? _value;
    private readonly IReadOnlyDictionary<string, JsonElement> _parameters;
    private int _leafRollout = -1; // read once the player count is known (the default depends on it)
    private readonly string _valueName = "";
    private float[][]? _featRows;
    private float[]? _featScratch;
    private ulong _rng;
    private IStrategy[]? _rollout;
    private readonly List<GameAction> _legal = new(32);
    private int _searchCount;
    private long _depthSum;
    private int _depthMax;
    private TraceBuilder? _tb;

    private sealed class Node
    {
        public readonly List<GameAction> Actions = new(4);
        public readonly List<Node> Kids = new(4);
        public int Visits;
        public int Actor = -1; // seat acting at this node (set once children exist)
        public readonly double[] Reward = new double[GameConstants.MaxPlayers];
        /// <summary>Win share per seat (1 for a sole winner, split on ties): display only, never used by the search.</summary>
        public readonly double[] Wins = new double[GameConstants.MaxPlayers];
        /// <summary>Sum of squared rewards per seat: display only (standard error of the mean).</summary>
        public readonly double[] RewardSq = new double[GameConstants.MaxPlayers];
    }

    /// <summary>Collects the simulations of one traced search (replay only; null otherwise, so a normal search does no extra work).</summary>
    private sealed class TraceBuilder
    {
        public readonly List<TraceNode> Nodes = new();
        public readonly List<TraceSim> Sims = new();
        private readonly Dictionary<Node, int> _ids = new();

        public TraceBuilder(Node root) => Add(root, -1, default);

        public int Add(Node n, int parent, GameAction action)
        {
            int id = Nodes.Count;
            _ids[n] = id;
            Nodes.Add(new TraceNode { Id = id, Parent = parent, Action = action });
            return id;
        }

        public int IdOf(Node n) => _ids[n];

        public void Visit(Node n, int actor, List<GameAction> legal)
        {
            var tn = Nodes[_ids[n]];
            if (tn.Actor >= 0) return;
            tn.Actor = actor;
            tn.Legal = legal.ToArray();
        }
    }

    public int TraceSearchIndex { get; set; } = -1;
    public int TraceExtraSimulations { get; set; }
    public SearchTrace? LastTrace { get; private set; }

    public MctsStrategy(IReadOnlyDictionary<string, JsonElement> parameters, ulong seed)
    {
        _simulations = Math.Max(1, (int)StrategyRegistry.GetDouble(parameters, "simulations", 200));
        _exploration = StrategyRegistry.GetDouble(parameters, "exploration", 0.7);
        _rolloutName = StrategyRegistry.GetString(parameters, "rolloutStrategy", "random");
        _rolloutMaxDecisions = Math.Max(1, (int)StrategyRegistry.GetDouble(parameters, "rolloutMaxDecisions", 3000));
        _rolloutRounds = Math.Max(0, (int)StrategyRegistry.GetDouble(parameters, "rolloutRounds", 8));
        if (!StrategyRegistry.IsKnown(_rolloutName) || _rolloutName.Equals("mcts", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException($"Unknown or recursive rolloutStrategy '{_rolloutName}'.");
        string model = StrategyRegistry.GetString(parameters, "valueModel", "");
        _value = model.Length > 0 ? ValueModels.Load(model) : null;
        if (_value != null) _valueName = Path.GetFileName(model);
        _parameters = parameters;
        _rng = seed;
    }

    /// <summary>Reads <c>leafRollout</c> for the table's player count (once; <see cref="StrategyRegistry.Resolve"/> calls it too, so the resolved parameters show the value used).</summary>
    public void ResolveParameters(int players)
    {
        if (_leafRollout >= 0) return;
        int fallback = _value != null && players is 3 or 4 ? DefaultLeafRollout : 0;
        _leafRollout = Math.Max(0, (int)StrategyRegistry.GetDouble(_parameters, "leafRollout", fallback));
    }

    public SearchSummary? LastSearch { get; private set; }

    /// <summary>Strategy that plays the rollouts (its revision is part of this seat's, see <see cref="StrategyRegistry.Resolve"/>).</summary>
    public string RolloutStrategy => _rolloutName;

    public GameAction ChooseAction(GameState state, IReadOnlyList<GameAction> legalActions)
    {
        LastSearch = null;
        LastTrace = null;
        ResolveParameters(state.PlayerCount);
        if (legalActions.Count == 1) return legalActions[0];
        _rollout ??= CreateRollout(state.PlayerCount);

        var root = new Node();
        _tb = TraceSearchIndex == _searchCount++ ? new TraceBuilder(root) : null;
        int sims = _tb != null ? _simulations + Math.Max(0, TraceExtraSimulations) : _simulations;
        _depthSum = 0;
        _depthMax = 0;
        for (int i = 0; i < sims; i++)
        {
            var s = state.Clone();
            s.ReseedRng(Rng.Next(ref _rng));
            Simulate(root, s);
        }

        if (_tb != null)
        {
            LastTrace = new SearchTrace(state.Actor, state.PlayerCount, sims, _simulations, _exploration, _value != null, _leafRollout, _rolloutRounds, _tb.Nodes, _tb.Sims);
            _tb = null;
        }

        // Most visited legal action; ties by mean reward of the acting seat.
        int me = state.Actor;
        GameAction best = legalActions[0];
        double bestVisits = -1, bestMean = -1;
        var entries = new List<SearchSummary.Entry>(legalActions.Count);
        foreach (var a in legalActions)
        {
            int k = root.Actions.IndexOf(a);
            double visits = k < 0 ? 0 : root.Kids[k].Visits;
            double mean = visits > 0 ? root.Kids[k].Reward[me] / visits : 0;
            double winRate = visits > 0 ? root.Kids[k].Wins[me] / visits : 0;
            double stdError = 0;
            if (visits > 1)
            {
                double variance = Math.Max(0, (root.Kids[k].RewardSq[me] - visits * mean * mean) / (visits - 1));
                stdError = Math.Sqrt(variance / visits);
            }
            entries.Add(new SearchSummary.Entry(a, (int)visits, mean, k < 0 ? null : PrincipalLine(root.Kids[k]), winRate, stdError));
            if (visits > bestVisits || (visits == bestVisits && mean > bestMean)) { best = a; bestVisits = visits; bestMean = mean; }
        }
        LastSearch = new SearchSummary(sims, entries, _exploration, _rolloutName, _rolloutRounds, _valueName, _leafRollout, (double)_depthSum / sims, _depthMax);
        return best;
    }

    private const int MaxLineSteps = 8;

    /// <summary>Most visited reply chain below a node (display only).</summary>
    private static List<SearchSummary.LineStep> PrincipalLine(Node node)
    {
        var line = new List<SearchSummary.LineStep>();
        while (line.Count < MaxLineSteps && node.Kids.Count > 0)
        {
            int best = 0;
            for (int i = 1; i < node.Kids.Count; i++) if (node.Kids[i].Visits > node.Kids[best].Visits) best = i;
            line.Add(new SearchSummary.LineStep(node.Actor, node.Actions[best], node.Kids[best].Visits));
            node = node.Kids[best];
        }
        return line;
    }

    private IStrategy[] CreateRollout(int players)
    {
        var list = new IStrategy[players];
        for (int seat = 0; seat < players; seat++)
            list[seat] = StrategyRegistry.Create(_rolloutName, NoParams, Rng.Next(ref _rng), seat);
        return list;
    }

    private void Simulate(Node root, GameState s)
    {
        var path = new List<Node>(64) { root };
        var node = root;
        int created = -1;
        while (!s.IsOver)
        {
            var legal = _legal;
            Rules.GetLegalActions(s, legal);
            int actor = s.Actor;
            node.Actor = actor;
            _tb?.Visit(node, actor, legal);

            // untried actions at this node (the legal set can differ between simulations because of chance events)
            int untried = 0;
            foreach (var a in legal) if (node.Actions.IndexOf(a) < 0) untried++;
            if (untried > 0)
            {
                int pick = Rng.NextInt(ref _rng, untried);
                GameAction chosen = legal[0];
                foreach (var a in legal)
                    if (node.Actions.IndexOf(a) < 0 && pick-- == 0) { chosen = a; break; }
                var kid = new Node();
                node.Actions.Add(chosen);
                node.Kids.Add(kid);
                if (_tb != null) created = _tb.Add(kid, _tb.IdOf(node), chosen);
                Rules.Apply(s, chosen);
                path.Add(kid);
                break;
            }

            // all legal actions have children: UCT from the point of view of the acting seat
            double logN = Math.Log(Math.Max(1, node.Visits));
            int bestIndex = -1;
            double bestUct = double.NegativeInfinity;
            GameAction bestAction = legal[0];
            foreach (var a in legal)
            {
                int k = node.Actions.IndexOf(a);
                var kid = node.Kids[k];
                double uct = kid.Reward[actor] / kid.Visits + _exploration * Math.Sqrt(logN / kid.Visits);
                if (uct > bestUct) { bestUct = uct; bestIndex = k; bestAction = a; }
            }
            Rules.Apply(s, bestAction);
            node = node.Kids[bestIndex];
            path.Add(node);
        }

        bool terminalInTree = s.IsOver;
        _depthSum += path.Count - 1;
        if (path.Count - 1 > _depthMax) _depthMax = path.Count - 1;

        // rollout (with a value model: only leafRollout decisions, then the model values the leaf)
        var buf = new List<GameAction>(32);
        int decisions = 0;
        int stopRound = _value == null && _rolloutRounds > 0 ? s.Round + _rolloutRounds : int.MaxValue;
        int maxDecisions = _value != null ? _leafRollout : int.MaxValue;
        while (!s.IsOver && s.Round < stopRound && decisions < maxDecisions)
        {
            Rules.GetLegalActions(s, buf);
            var action = buf.Count == 1 ? buf[0] : _rollout![s.Actor].ChooseAction(s, buf);
            Rules.Apply(s, action);
            if (++decisions >= _rolloutMaxDecisions && !s.IsOver) Rules.ForceEnd(s, EndFlags.DecisionLimit);
        }

        int players = s.PlayerCount;
        Span<double> reward = stackalloc double[GameConstants.MaxPlayers];
        Span<double> wins = stackalloc double[GameConstants.MaxPlayers];
        if (_value != null && !s.IsOver) ValueLeaf(s, reward, wins);
        else ScoreLeaf(s, reward, wins);
        if (_tb != null) _tb.Sims.Add(RecordSim(_tb, path, created, s, terminalInTree, decisions, reward, wins));
        foreach (var n in path)
        {
            n.Visits++;
            for (int seat = 0; seat < players; seat++) { n.Reward[seat] += reward[seat]; n.Wins[seat] += wins[seat]; n.RewardSq[seat] += reward[seat] * reward[seat]; }
        }
    }

    private TraceSim RecordSim(TraceBuilder tb, List<Node> path, int created, GameState s, bool terminalInTree, int decisions, ReadOnlySpan<double> reward, ReadOnlySpan<double> wins)
    {
        int players = s.PlayerCount;
        bool model = _value != null && !s.IsOver;
        int[]? points = null, rank = null;
        if (!model)
        {
            // the same score the leaf was valued with (no random numbers, so recording cannot change the search)
            var score = Scoring.Score(s);
            points = new int[players];
            rank = new int[players];
            for (int seat = 0; seat < players; seat++) { points[seat] = score.Players[seat].Total; rank[seat] = score.Players[seat].Rank; }
        }
        return new TraceSim
        {
            Path = path.Select(tb.IdOf).ToArray(),
            Created = created,
            Leaf = model ? TraceLeaf.Model : terminalInTree ? TraceLeaf.Terminal : TraceLeaf.Rollout,
            RolloutDecisions = decisions,
            Reward = reward[..players].ToArray(),
            Wins = wins[..players].ToArray(),
            Points = points,
            Rank = rank,
        };
    }

    /// <summary>Model estimate of every seat's reward. The display-only win share is estimated as reward too (no separate win model).</summary>
    private void ValueLeaf(GameState s, Span<double> reward, Span<double> wins)
    {
        if (_featRows == null)
        {
            _featRows = new float[GameConstants.MaxPlayers][];
            for (int i = 0; i < _featRows.Length; i++) _featRows[i] = new float[_value!.Features.Count];
            _featScratch = new float[_value!.Features.ScratchLength];
        }
        _value!.Features.ExtractAll(s, _featRows, _featScratch!);
        for (int seat = 0; seat < s.PlayerCount; seat++)
        {
            double v = Math.Clamp(_value!.Predict(_featRows[seat]), 0, 1);
            reward[seat] = v;
            wins[seat] = v;
        }
    }

    private static void ScoreLeaf(GameState s, Span<double> reward, Span<double> wins)
    {
        var score = Scoring.Score(s);
        int players = s.PlayerCount;
        for (int seat = 0; seat < players; seat++)
        {
            double win = Array.IndexOf(score.Winners, seat) >= 0 ? 1.0 / score.Winners.Length : 0.0;
            double rankScore = (players - score.Players[seat].Rank) / (double)(players - 1);
            reward[seat] = WinWeight * win + (1 - WinWeight) * rankScore;
            wins[seat] = win;
        }
    }

    /// <summary>Reward of every seat at a finished game (the training label of the value model, see <see cref="FeatureSet"/>).</summary>
    public static void TerminalReward(GameState s, Span<double> reward, Span<double> wins) => ScoreLeaf(s, reward, wins);
}
