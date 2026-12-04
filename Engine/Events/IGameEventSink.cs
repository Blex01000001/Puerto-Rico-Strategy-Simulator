using PuertoRico.Engine.Game;
using PuertoRico.Engine.Strategies;

namespace PuertoRico.Engine.Events;

/// <summary>Receives every decision of a game. Mass simulations use <see cref="NullEventSink"/>; single-game replay uses <see cref="ListEventSink"/>.</summary>
public interface IGameEventSink
{
    bool Enabled { get; }
    void OnDecision(GameState before, GameAction action);
    /// <summary>Called right before <see cref="OnDecision"/> when the acting strategy reports a search (MCTS). Default: ignore.</summary>
    void OnSearch(SearchSummary search) { }
    /// <summary>Called right before <see cref="OnDecision"/> when the acting strategy reports action scores (hand-written strategies). Default: ignore.</summary>
    void OnScores(IReadOnlyList<ScoredAction> scores) { }
    /// <summary>The MCTS search to record step by step (replay only; see <see cref="ISearchTracer"/>). Default: none.</summary>
    SearchTraceTarget? TraceTarget => null;
    /// <summary>Called right before <see cref="OnDecision"/> with the simulations of the search <see cref="TraceTarget"/> asked for. Default: ignore.</summary>
    void OnSearchTrace(SearchTrace trace) { }
    /// <summary>When true the game ends after the decision just reported (only honoured for an <see cref="Enabled"/> sink, so mass simulations never look at it). Default: play on.</summary>
    bool StopRequested => false;
}

public sealed class NullEventSink : IGameEventSink
{
    public static readonly NullEventSink Instance = new();
    public bool Enabled => false;
    public void OnDecision(GameState before, GameAction action) { }
}

public sealed record GameEvent(int Round, Phase Phase, int Seat, string Action);

public sealed class ListEventSink : IGameEventSink
{
    public List<GameEvent> Events { get; } = new();
    public bool Enabled => true;
    public void OnDecision(GameState before, GameAction action) =>
        Events.Add(new GameEvent(before.Round, before.Phase, before.Actor, action.ToString()));
}
