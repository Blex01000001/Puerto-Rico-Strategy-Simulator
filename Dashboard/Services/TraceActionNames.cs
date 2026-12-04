using PuertoRico.Engine.Game;
using PuertoRico.Engine.Strategies;

namespace Dashboard.Services;

/// <summary>
/// Readable names for the nodes of a traced search. A node's text needs the board as it was before its action, so the actions are applied one by one
/// to a copy of the board before the decision. The search is "open loop" (chance events such as plantation draws differ between simulations), so an action
/// can be illegal on that copy; its text then falls back to the raw action.
/// </summary>
public sealed class TraceActionNames
{
    private readonly Loc _l;
    private readonly SearchTrace _trace;
    private readonly GameState?[] _after;
    private readonly bool[] _afterKnown;
    private readonly string?[] _names;
    private readonly List<GameAction> _legal = new(32);

    public TraceActionNames(Loc l, SearchTrace trace, GameState before)
    {
        _l = l;
        _trace = trace;
        _after = new GameState?[trace.Nodes.Count];
        _afterKnown = new bool[trace.Nodes.Count];
        _names = new string?[trace.Nodes.Count];
        _after[0] = before.Clone();
        _afterKnown[0] = true;
    }

    /// <summary>Text of the action that leads to the node (the root has its own label).</summary>
    public string Name(int id)
    {
        if (id == 0) return _l.T("tw.root_name");
        if (_names[id] is { } cached) return cached;
        var node = _trace.Nodes[id];
        var parent = StateAfter(node.Parent);
        string text = parent != null && IsLegal(parent, node.Action) ? ActionText.Describe(_l, parent, node.Action) : node.Action.ToString();
        return _names[id] = text;
    }

    /// <summary>The chain of actions from the root to the node, e.g. "A takes Builder → A builds Small Market".</summary>
    public string Path(int id)
    {
        if (id == 0) return Name(0);
        var parts = new List<string>();
        for (int n = id; n > 0; n = _trace.Nodes[n].Parent) parts.Add(Name(n));
        parts.Reverse();
        return string.Join(" → ", parts);
    }

    /// <summary>Text of <paramref name="action"/> as it would be chosen at the node (used for actions that have no child there).</summary>
    public string Describe(int nodeId, GameAction action)
    {
        var state = StateAfter(nodeId);
        return state != null && IsLegal(state, action) ? ActionText.Describe(_l, state, action) : action.ToString();
    }

    private bool IsLegal(GameState s, GameAction a)
    {
        Rules.GetLegalActions(s, _legal);
        return _legal.Contains(a);
    }

    private GameState? StateAfter(int id)
    {
        if (_afterKnown[id]) return _after[id];
        var node = _trace.Nodes[id];
        var parent = StateAfter(node.Parent);
        GameState? result = null;
        if (parent != null && IsLegal(parent, node.Action))
        {
            result = parent.Clone();
            Rules.Apply(result, node.Action);
        }
        _after[id] = result;
        _afterKnown[id] = true;
        return result;
    }
}
