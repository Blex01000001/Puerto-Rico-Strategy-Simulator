using PuertoRico.Engine.Game;

namespace PuertoRico.Engine.Strategies;

/// <summary>How the leaf of one simulation was valued.</summary>
public enum TraceLeaf
{
    /// <summary>The tree walk reached the end of the game: the real final score.</summary>
    Terminal,
    /// <summary>The rollout policy played on (to the end, or a number of rounds) and the points then decided the reward.</summary>
    Rollout,
    /// <summary>The rollout policy played <c>leafRollout</c> decisions, then the value model estimated every seat's reward.</summary>
    Model,
}

/// <summary>One node of the search tree of a traced decision. Node 0 is the root; <see cref="Parent"/> is -1 there.</summary>
public sealed class TraceNode
{
    public int Id { get; init; }
    public int Parent { get; init; }
    /// <summary>The action that leads from the parent to this node (default for the root).</summary>
    public GameAction Action { get; init; }
    /// <summary>Seat that acts at this node (it chooses among the children); -1 when the node was never expanded.</summary>
    public int Actor { get; set; } = -1;
    /// <summary>Legal actions the first time a simulation reached this node (the set can differ later because of chance events).</summary>
    public GameAction[] Legal { get; set; } = Array.Empty<GameAction>();
}

/// <summary>One simulation of a traced decision, in the order it ran.</summary>
public sealed class TraceSim
{
    /// <summary>Node ids from the root to the leaf the simulation valued.</summary>
    public int[] Path { get; init; } = Array.Empty<int>();
    /// <summary>Id of the node this simulation added (always the last of <see cref="Path"/>), or -1 when it added none.</summary>
    public int Created { get; init; } = -1;
    public TraceLeaf Leaf { get; init; }
    /// <summary>Decisions the rollout policy played after the tree (0 when the tree reached the end of the game).</summary>
    public int RolloutDecisions { get; init; }
    /// <summary>Reward of every seat (0..1) that was added to the path.</summary>
    public double[] Reward { get; init; } = Array.Empty<double>();
    /// <summary>Win share of every seat (display only).</summary>
    public double[] Wins { get; init; } = Array.Empty<double>();
    /// <summary>Points and rank of every seat when the simulation stopped; null for a <see cref="TraceLeaf.Model"/> leaf.</summary>
    public int[]? Points { get; init; }
    public int[]? Rank { get; init; }
}

/// <summary>
/// Every simulation of one MCTS decision, enough to rebuild the tree and to show each simulation step by step (display only, never read by
/// strategies). Recording is off unless a replay asks for it (<see cref="ISearchTracer"/>); it uses no random numbers, so the search
/// is the same with and without it. <c>Simulations</c> is how many were run; <c>BaseSimulations</c> is what the strategy is set to (more only with
/// <see cref="SearchTraceTarget.ExtraSimulations"/>; the first <c>BaseSimulations</c> are exactly the real decision's).
/// </summary>
public sealed record SearchTrace(
    int Seat, int Players, int Simulations, int BaseSimulations, double Exploration, bool UsesModel, int LeafRollout, int RolloutRounds,
    IReadOnlyList<TraceNode> Nodes, IReadOnlyList<TraceSim> Sims);

/// <summary>Which search to record: the <see cref="Index"/>-th search (counted from 0) of the strategy at table seat <see cref="Seat"/>, run <see cref="ExtraSimulations"/> simulations longer than set (what-if; the game is stopped right after).</summary>
public readonly record struct SearchTraceTarget(int Seat, int Index, int ExtraSimulations = 0);

/// <summary>Optional: a strategy that can record the simulations of one chosen search (replay only).</summary>
public interface ISearchTracer
{
    /// <summary>Index of the search to record, counting only searches that really ran (a decision with a single legal action is not one); -1 = none.</summary>
    int TraceSearchIndex { get; set; }
    /// <summary>Simulations added to the traced search only (the first ones are the same as without).</summary>
    int TraceExtraSimulations { get; set; }
    /// <summary>Trace of the latest <c>ChooseAction</c> call; null unless that call was the one asked for.</summary>
    SearchTrace? LastTrace { get; }
}
