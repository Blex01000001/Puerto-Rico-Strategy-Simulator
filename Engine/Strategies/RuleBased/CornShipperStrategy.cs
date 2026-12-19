using System.Text.Json;
using PuertoRico.Engine.Game;

namespace PuertoRico.Engine.Strategies.RuleBased;

/// <summary>
/// "Corn shipper": grow many corn plantations (they need no building), keep them manned, ship corn for VP every
/// Captain phase, and spend coins only on a short list of useful buildings (Hacienda, Harbor, Wharf, Hospice,
/// warehouses ...). All behaviour is the <see cref="HeuristicStrategy"/> default except the Settler role value:
/// <c>settlerCornOffer</c> (default 3 for 4 players, 0 for 3) is added to it while a corn plantation is face up,
/// so the player takes Settler before the others take the corn (docs/strategy-analysis.md 9.5).
/// <c>buildThreshold</c> defaults to 4.0 for 4 players and 5.0 for 3 (tuned by sweeps, see sweeps/).
/// </summary>
public sealed class CornShipperStrategy : HeuristicStrategy
{
    private double _settlerCornOffer;

    public CornShipperStrategy(IReadOnlyDictionary<string, JsonElement> parameters) : base(parameters, 4.0, 5.0) { }

    protected override void Configure(int players) =>
        _settlerCornOffer = Param("settlerCornOffer", players, 0, 3);

    protected override double SettlerRoleValue(GameState s, int me)
    {
        double v = base.SettlerRoleValue(s, me);
        return v > 0 && s.FaceUp[Corn] > 0 ? v + _settlerCornOffer : v;
    }
}
