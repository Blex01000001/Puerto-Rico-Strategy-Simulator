using PuertoRico.Engine.Events;
using PuertoRico.Engine.Game;
using PuertoRico.Engine.Strategies;

namespace PuertoRico.Engine.Simulation;

/// <summary>
/// Records the simulations of one MCTS decision of a game by playing that game again (same config and game index, so the same decisions)
/// with recording switched on for that one search, and ending the game right after it. A search cannot be redone in isolation: the
/// strategy's random state (and its rollout players') carries over from the earlier decisions, so replaying the game is how the same search is reproduced.
/// </summary>
public static class SearchTraceCapture
{
    /// <summary>
    /// The trace of the <paramref name="searchIndex"/>-th search (from 0, only searches that ran) of table seat <paramref name="seat"/> in game
    /// <paramref name="gameIndex"/>; null when the game has no such search.
    /// <paramref name="extraSimulations"/> runs the search that many simulations longer than set (the first ones are the real ones).
    /// </summary>
    public static SearchTrace? Capture(SimulationConfig cfg, int gameIndex, int seat, int searchIndex, int extraSimulations = 0)
    {
        var sink = new CaptureSink(new SearchTraceTarget(seat, searchIndex, extraSimulations));
        GameRunner.Play(cfg, gameIndex, sink);
        return sink.Trace;
    }

    private sealed class CaptureSink : IGameEventSink
    {
        private readonly SearchTraceTarget _target;
        public CaptureSink(SearchTraceTarget target) => _target = target;
        public SearchTrace? Trace { get; private set; }
        public bool Enabled => true;
        public SearchTraceTarget? TraceTarget => _target;
        public bool StopRequested => Trace != null;
        public void OnDecision(GameState before, GameAction action) { }
        public void OnSearchTrace(SearchTrace trace) => Trace = trace;
    }
}
