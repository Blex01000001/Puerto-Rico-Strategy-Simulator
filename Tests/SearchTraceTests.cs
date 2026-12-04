using System.Text.Json;
using PuertoRico.Engine.Events;
using PuertoRico.Engine.Game;
using PuertoRico.Engine.Simulation;
using PuertoRico.Engine.Strategies;
using Xunit;

namespace PuertoRico.Tests;

/// <summary>Recording the simulations of one MCTS decision (replay "step by step" window): same search with and without it, early stop, tree rebuild.</summary>
public class SearchTraceTests
{
    private static SimulationConfig Config(int sims = 40)
    {
        var cfg = new SimulationConfig { Name = "trace", Players = 3, Games = 4, Seed = 4242, SeatOrder = SeatOrderMode.Fixed, Seats = new List<SeatConfig>() };
        var mcts = new SeatConfig { Id = "m", Strategy = "mcts" };
        mcts.Params["simulations"] = JsonSerializer.SerializeToElement((double)sims);
        cfg.Seats.Add(mcts);
        cfg.Seats.Add(new SeatConfig { Id = "r1", Strategy = "random" });
        cfg.Seats.Add(new SeatConfig { Id = "r2", Strategy = "random" });
        return cfg;
    }

    /// <summary>Replay sink: collects the searches of seat 0, optionally asks for a trace of one of them, optionally stops after it.</summary>
    private sealed class Sink : IGameEventSink
    {
        private readonly SearchTraceTarget? _target;
        private readonly bool _stop;
        public Sink(SearchTraceTarget? target = null, bool stop = false) { _target = target; _stop = stop; }
        public List<SearchSummary> Searches { get; } = new();
        public List<(int Seat, GameAction Action)> Decisions { get; } = new();
        public SearchTrace? Trace { get; private set; }
        public bool Enabled => true;
        public SearchTraceTarget? TraceTarget => _target;
        public bool StopRequested => _stop && Trace != null;
        public void OnSearch(SearchSummary search) => Searches.Add(search);
        public void OnSearchTrace(SearchTrace trace) => Trace = trace;
        public void OnDecision(GameState before, GameAction action) => Decisions.Add((before.Actor, action));
    }

    [Fact]
    public void Trace_rebuilds_the_search_summary_of_the_same_decision()
    {
        var cfg = Config();
        var plain = new Sink();
        GameRunner.Play(cfg, 1, plain);
        Assert.True(plain.Searches.Count > 3);
        int index = 3;
        var trace = SearchTraceCapture.Capture(cfg, 1, 0, index);
        Assert.NotNull(trace);
        var summary = plain.Searches[index];
        Assert.Equal(summary.Simulations, trace!.Simulations);
        Assert.Equal(summary.Exploration, trace.Exploration);
        var tree = SearchTraceTree.Build(trace, trace.Sims.Count);
        Assert.Equal(summary.Simulations, tree.Root.Visits);
        Assert.Equal(summary.Actions.Count(a => a.Visits > 0), tree.Root.Kids.Count);
        foreach (int k in tree.Root.Kids)
        {
            var kid = tree.Nodes[k];
            var entry = summary.Actions.Single(a => a.Action == kid.Info.Action);
            Assert.Equal(entry.Visits, kid.Visits);
            Assert.Equal(entry.MeanReward, kid.Mean(trace.Seat), 9);
        }
        Assert.Equal(summary.Actions.OrderByDescending(a => a.Visits).First().Visits, tree.Nodes[tree.RootChoice()].Visits);
    }

    [Fact]
    public void Recording_does_not_change_the_game()
    {
        var cfg = Config();
        var plain = new Sink();
        var traced = new Sink(new SearchTraceTarget(0, 2)); // records, but plays on to the end
        var a = GameRunner.Play(cfg, 2, plain);
        var b = GameRunner.Play(cfg, 2, traced);
        Assert.NotNull(traced.Trace);
        Assert.Equal(plain.Decisions, traced.Decisions);
        Assert.Equal(JsonSerializer.Serialize(a), JsonSerializer.Serialize(b));
    }

    [Fact]
    public void Early_stop_ends_the_game_after_the_traced_decision_and_leaves_mass_simulation_alone()
    {
        var cfg = Config();
        var full = new Sink();
        GameRunner.Play(cfg, 2, full);
        var stopped = new Sink(new SearchTraceTarget(0, 2), stop: true);
        GameRunner.Play(cfg, 2, stopped);
        Assert.NotNull(stopped.Trace);
        Assert.True(stopped.Decisions.Count < full.Decisions.Count);
        Assert.Equal(full.Decisions.Take(stopped.Decisions.Count), stopped.Decisions); // the decisions so far are the same ones
        // no sink (mass simulation): the game is played to the end, same record as before
        Assert.Equal(JsonSerializer.Serialize(GameRunner.Play(cfg, 2)), JsonSerializer.Serialize(GameRunner.Play(cfg, 2, new Sink())));
    }

    [Fact]
    public void A_search_that_does_not_exist_gives_no_trace()
    {
        Assert.Null(SearchTraceCapture.Capture(Config(), 0, 0, 100000));
        Assert.Null(SearchTraceCapture.Capture(Config(), 0, 1, 0)); // a random seat never searches
    }

    [Fact]
    public void Every_simulation_can_be_explained_and_the_rebuilt_tree_follows_uct()
    {
        var cfg = Config(60);
        var trace = SearchTraceCapture.Capture(cfg, 0, 0, 5)!;
        int uct = 0, notBest = 0;
        for (int i = 0; i < trace.Sims.Count; i++)
        {
            var tree = SearchTraceTree.Build(trace, i);
            Assert.Equal(i, tree.Root.Visits);
            var ex = tree.ExplainNext()!;
            var sim = trace.Sims[i];
            Assert.Equal(sim.Path.Length - (sim.Created >= 0 ? 1 : 0), ex.Steps.Count);
            Assert.Equal(sim.Path.Length, ex.Back.Count);
            Assert.All(ex.Back, b => Assert.Equal(b.VisitsBefore + 1, b.VisitsAfter));
            foreach (var s in ex.Steps.Where(s => s.Kind == StepKind.Uct)) { uct++; if (!s.ChosenIsBest) notBest++; }
            foreach (var s in ex.Steps.Where(s => s.Kind == StepKind.Expand)) Assert.NotEmpty(s.Untried);
            Assert.Equal(trace.Players, sim.Reward.Length);
            Assert.All(sim.Reward, r => Assert.InRange(r, 0, 1));
            if (sim.Leaf != TraceLeaf.Model) { Assert.NotNull(sim.Points); Assert.NotNull(sim.Rank); }
        }
        Assert.Null(SearchTraceTree.Build(trace, trace.Sims.Count).ExplainNext());
        Assert.True(uct > 0);
        Assert.True(notBest <= uct * 0.05, $"{notBest} of {uct} UCT steps did not pick the best-scoring child"); // only chance events may change the legal set
    }

    [Fact]
    public void The_first_simulations_expand_every_root_action_once()
    {
        var trace = SearchTraceCapture.Capture(Config(60), 0, 0, 4)!;
        int rootActions = trace.Nodes[0].Legal.Length;
        Assert.True(rootActions >= 2);
        for (int i = 0; i < rootActions; i++) Assert.Equal(0, trace.Nodes[trace.Sims[i].Created].Parent); // each new node hangs off the root
        Assert.Equal(rootActions, trace.Sims.Take(rootActions).Select(s => s.Created).Distinct().Count());
    }

    [Fact]
    public void With_a_value_model_the_leaves_are_model_estimates_and_the_tree_still_matches_the_summary()
    {
        var cfg = new SimulationConfig { Name = "trace-model", Players = 4, Games = 4, Seed = 77, SeatOrder = SeatOrderMode.Fixed, Seats = new List<SeatConfig>() };
        var mcts = new SeatConfig { Id = "m", Strategy = "mcts" };
        mcts.Params["simulations"] = JsonSerializer.SerializeToElement(30.0);
        mcts.Params["valueModel"] = JsonSerializer.SerializeToElement("ml/models/4p-v2.txt");
        cfg.Seats.Add(mcts);
        for (int i = 1; i < 4; i++) cfg.Seats.Add(new SeatConfig { Id = $"r{i}", Strategy = "random" });
        var plain = new Sink();
        GameRunner.Play(cfg, 0, plain);
        var trace = SearchTraceCapture.Capture(cfg, 0, 0, 2)!;
        Assert.True(trace.UsesModel);
        Assert.Equal(40, trace.LeafRollout);
        Assert.Contains(trace.Sims, s => s.Leaf == TraceLeaf.Model && s.Points == null && s.RolloutDecisions > 0);
        var tree = SearchTraceTree.Build(trace, trace.Sims.Count);
        foreach (int k in tree.Root.Kids)
        {
            var entry = plain.Searches[2].Actions.Single(a => a.Action == tree.Nodes[k].Info.Action);
            Assert.Equal(entry.Visits, tree.Nodes[k].Visits);
            Assert.Equal(entry.MeanReward, tree.Nodes[k].Mean(trace.Seat), 9);
        }
    }

    [Fact]
    public void Extra_simulations_keep_the_first_ones_identical_and_depth_matches_the_trace()
    {
        var cfg = Config(30);
        var plain = new Sink();
        GameRunner.Play(cfg, 1, plain);
        int index = 3;
        var baseTrace = SearchTraceCapture.Capture(cfg, 1, 0, index)!;
        var longer = SearchTraceCapture.Capture(cfg, 1, 0, index, 25)!;
        Assert.Equal(30, baseTrace.BaseSimulations);
        Assert.Equal(55, longer.Simulations);
        Assert.Equal(30, longer.BaseSimulations);
        Assert.Equal(55, longer.Sims.Count);
        for (int i = 0; i < 30; i++)
        {
            Assert.Equal(baseTrace.Sims[i].Path, longer.Sims[i].Path);
            Assert.Equal(baseTrace.Sims[i].Reward, longer.Sims[i].Reward);
        }
        // summary depth = what the log says
        var sink = new Sink(new SearchTraceTarget(0, index), stop: true);
        GameRunner.Play(cfg, 1, sink);
        var summary = sink.Searches[index];
        Assert.Equal(baseTrace.Sims.Average(x => x.Path.Length - 1), summary.AvgDepth, 9);
        Assert.Equal(baseTrace.Sims.Max(x => x.Path.Length - 1), summary.MaxDepth);
        Assert.Equal(plain.Searches[index].AvgDepth, summary.AvgDepth);
    }

    [Fact]
    public void Choice_trajectory_ends_at_the_root_choice()
    {
        var trace = SearchTraceCapture.Capture(Config(30), 1, 0, 3, 20)!;
        var traj = SearchTraceTree.ChoiceTrajectory(trace);
        Assert.Equal(trace.Sims.Count + 1, traj.Length);
        Assert.Equal(-1, traj[0]);
        var tree = SearchTraceTree.Build(trace, trace.Sims.Count);
        Assert.Equal(tree.RootChoice(), traj[^1]);
        var mid = SearchTraceTree.Build(trace, 17);
        Assert.Equal(mid.RootChoice(), traj[17]);
    }
}
