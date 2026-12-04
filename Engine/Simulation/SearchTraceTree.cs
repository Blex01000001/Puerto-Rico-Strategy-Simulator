using PuertoRico.Engine.Game;
using PuertoRico.Engine.Strategies;

namespace PuertoRico.Engine.Simulation;

/// <summary>A node of the tree rebuilt from a <see cref="SearchTrace"/> after some of its simulations.</summary>
public sealed class TraceTreeNode
{
    public TraceTreeNode(TraceNode info) { Info = info; }
    public TraceNode Info { get; }
    public int Id => Info.Id;
    public bool Exists { get; internal set; }
    public int Visits { get; internal set; }
    /// <summary>Sum of the rewards of every seat.</summary>
    public double[] Reward { get; } = new double[GameConstants.MaxPlayers];
    public List<int> Kids { get; } = new();
    /// <summary>Mean reward of <paramref name="seat"/> over the simulations that went through this node (0 without any).</summary>
    public double Mean(int seat) => Visits > 0 ? Reward[seat] / Visits : 0;
}

public enum StepKind
{
    /// <summary>Every legal action had a child: UCT chose one.</summary>
    Uct,
    /// <summary>Some action had no child yet: one of them was picked at random and became a new node.</summary>
    Expand,
    /// <summary>The walk ends here (end of the game, or a node nothing more can be added to).</summary>
    Leaf,
}

/// <summary>One child of a node in a UCT choice. <c>Mean</c> is the acting seat's mean reward, <c>Bonus</c> = c × √(ln(parent visits) ÷ visits).</summary>
public sealed record UctRow(int Node, double Mean, int Visits, double Bonus, double Uct);

/// <param name="Node">Node where the step happens.</param>
/// <param name="Actor">Seat that chooses at that node.</param>
/// <param name="ParentVisits">Visits of <paramref name="Node"/> before this simulation.</param>
/// <param name="LogN">ln(max(1, ParentVisits)), the numerator of the exploration bonus.</param>
/// <param name="Rows">Children that existed before this simulation (UCT steps only).</param>
/// <param name="Chosen">Node the walk goes on to (UCT: the child it chose; Expand: the new node; Leaf: -1).</param>
/// <param name="ChosenIsBest">UCT steps: the chosen child has the highest score among <paramref name="Rows"/> (false only when chance events changed the legal actions).</param>
/// <param name="Untried">Expand steps: the legal actions that had no child before this simulation.</param>
public sealed record SelectionStep(StepKind Kind, int Node, int Actor, int ParentVisits, double LogN, IReadOnlyList<UctRow> Rows, int Chosen, bool ChosenIsBest, IReadOnlyList<GameAction> Untried);

/// <summary>Back-up of one node: visits and the reward sums of every seat before and after the simulation.</summary>
public sealed record BackRow(int Node, int VisitsBefore, int VisitsAfter, double[] RewardBefore, double[] RewardAfter);

public sealed record SimExplanation(int Index, TraceSim Sim, IReadOnlyList<SelectionStep> Steps, IReadOnlyList<BackRow> Back);

/// <summary>
/// The search tree of a traced decision after its first <see cref="Done"/> simulations, plus an explanation of the next one (selection with the UCT
/// tables, how the leaf was valued, the back-up). Rebuilt from the log with the engine's own formulas, so going back a step is just building with a smaller number.
/// </summary>
public sealed class SearchTraceTree
{
    private SearchTraceTree(SearchTrace trace, int done)
    {
        Trace = trace;
        Done = done;
        Nodes = trace.Nodes.Select(n => new TraceTreeNode(n)).ToArray();
    }

    public SearchTrace Trace { get; }
    /// <summary>Simulations applied to the tree.</summary>
    public int Done { get; }
    public IReadOnlyList<TraceTreeNode> Nodes { get; }
    public TraceTreeNode Root => Nodes[0];
    public double Exploration => Trace.Exploration;

    /// <summary>The tree after the first <paramref name="done"/> simulations (clamped to the number recorded).</summary>
    public static SearchTraceTree Build(SearchTrace trace, int done)
    {
        done = Math.Clamp(done, 0, trace.Sims.Count);
        var tree = new SearchTraceTree(trace, done);
        tree.Root.Exists = true;
        for (int i = 0; i < done; i++) tree.Apply(trace.Sims[i]);
        return tree;
    }

    private void Apply(TraceSim sim)
    {
        if (sim.Created >= 0)
        {
            var created = Nodes[sim.Created];
            created.Exists = true;
            Nodes[created.Info.Parent].Kids.Add(created.Id);
        }
        foreach (int id in sim.Path)
        {
            var n = Nodes[id];
            n.Visits++;
            for (int seat = 0; seat < sim.Reward.Length; seat++) n.Reward[seat] += sim.Reward[seat];
        }
    }

    /// <summary>Same rule the search uses to pick its action: most visits, ties by the acting seat's mean reward. -1 while the root has no child.</summary>
    public int RootChoice()
    {
        int best = -1;
        foreach (int k in Root.Kids)
        {
            if (best < 0) { best = k; continue; }
            var a = Nodes[k]; var b = Nodes[best];
            if (a.Visits > b.Visits || (a.Visits == b.Visits && a.Mean(Trace.Seat) > b.Mean(Trace.Seat))) best = k;
        }
        return best;
    }

    /// <summary>
    /// The root action the search would pick after 0, 1, 2 … simulations (index = simulations done; node id of the root child, -1 before the first): most visits,
    /// ties by the acting seat's mean reward, as in <see cref="RootChoice"/>. One pass over the log.
    /// </summary>
    public static int[] ChoiceTrajectory(SearchTrace trace)
    {
        var visits = new int[trace.Nodes.Count];
        var reward = new double[trace.Nodes.Count];
        var kids = new List<int>();
        var result = new int[trace.Sims.Count + 1];
        result[0] = -1;
        for (int i = 0; i < trace.Sims.Count; i++)
        {
            var sim = trace.Sims[i];
            int kid = sim.Path[1];
            if (visits[kid] == 0) kids.Add(kid);
            visits[kid]++;
            reward[kid] += sim.Reward[trace.Seat];
            int best = kids[0];
            foreach (int k in kids)
                if (visits[k] > visits[best] || (visits[k] == visits[best] && reward[k] / visits[k] > reward[best] / visits[best])) best = k;
            result[i + 1] = best;
        }
        return result;
    }

    /// <summary>Explanation of simulation number <see cref="Done"/> (the next one to apply); null when all were applied.</summary>
    public SimExplanation? ExplainNext()
    {
        if (Done >= Trace.Sims.Count) return null;
        var sim = Trace.Sims[Done];
        var steps = new List<SelectionStep>();
        for (int i = 0; i < sim.Path.Length; i++)
        {
            var node = Nodes[sim.Path[i]];
            bool last = i == sim.Path.Length - 1;
            if (last && sim.Created >= 0) break; // the new node: the expansion step above already told how it came to be
            if (last) { steps.Add(new SelectionStep(StepKind.Leaf, node.Id, node.Info.Actor, node.Visits, 0, Array.Empty<UctRow>(), -1, true, Array.Empty<GameAction>())); break; }
            int next = sim.Path[i + 1];
            double logN = Math.Log(Math.Max(1, node.Visits));
            if (i == sim.Path.Length - 2 && sim.Created >= 0)
            {
                var have = node.Kids.Select(k => Nodes[k].Info.Action).ToHashSet();
                var untried = node.Info.Legal.Where(a => !have.Contains(a)).ToList();
                steps.Add(new SelectionStep(StepKind.Expand, node.Id, node.Info.Actor, node.Visits, logN, Array.Empty<UctRow>(), next, true, untried));
                continue;
            }
            int actor = node.Info.Actor;
            var rows = node.Kids.Select(k =>
            {
                var kid = Nodes[k];
                double mean = kid.Mean(actor);
                double bonus = Trace.Exploration * Math.Sqrt(logN / kid.Visits);
                return new UctRow(k, mean, kid.Visits, bonus, mean + bonus);
            }).ToList();
            double top = rows.Count == 0 ? 0 : rows.Max(r => r.Uct);
            bool isBest = rows.Any(r => r.Node == next && r.Uct >= top - 1e-12);
            steps.Add(new SelectionStep(StepKind.Uct, node.Id, actor, node.Visits, logN, rows, next, isBest, Array.Empty<GameAction>()));
        }
        var back = sim.Path.Select(id =>
        {
            var n = Nodes[id];
            var after = (double[])n.Reward.Clone();
            for (int seat = 0; seat < sim.Reward.Length; seat++) after[seat] += sim.Reward[seat];
            return new BackRow(id, n.Visits, n.Visits + 1, (double[])n.Reward.Clone(), after);
        }).ToList();
        return new SimExplanation(Done, sim, steps, back);
    }
}
