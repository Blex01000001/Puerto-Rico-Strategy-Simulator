using System.Text.Json;
using PuertoRico.Engine.Game;

namespace PuertoRico.Engine.Strategies.RuleBased;

/// <summary>
/// "Cheap engine": copied from what MCTS plays (analysis in docs/strategy-analysis.md section 5). It buys the cheap 1-VP
/// buildings very early (Small Indigo Plant, Small Market, Small Sugar Mill, Hospice), keeps a small balanced set of
/// corn / indigo / sugar plantations instead of a big one, never pays for a Hacienda, and ships often (many small shipments)
/// rather than waiting for big loads.
/// Parameters: <c>buildThreshold</c> (default 2.0: cheap buildings clear it), <c>tileCap</c> (default 4: stop choosing Settler once it owns that many tiles;
/// 4-player sweeps: 8 gave 15%, 4 gave 29%), <c>smallValue</c> (default 8: value of the cheap early buildings; 8 or more behave the same),
/// <c>roleCoinWeight</c> (default 1 for 3 players, 2 for 4 players (analysis section 9): value of one coin on a role card, and of the Prospector's coin, when choosing a role).
/// Round 14 (analysis section 9, remaining weaknesses; 3 players unchanged): <c>marketValue</c> (default 4 players 5, 3 players = smallValue), <c>warehouseBonus</c> (0, added to both warehouses),
/// <c>premiumValue</c> (4 players 5, 3 players 1.5: Tobacco Storage / Coffee Roaster once it owns that plantation), <c>highBuildBonus</c> (0, added to buildings of tier 3 and above),
/// <c>indigoProd</c> (1.2: weight of an indigo barrel when judging Craftsman), <c>keepCornPerBarrel</c> (4 players 1, 3 players 0 = the old fixed 100: value per corn barrel when choosing which good to protect from spoiling), <c>stockPenalty</c> / <c>slotStockPenalty</c> (0: lower Craftsman and Mayor values of goods already in stock), <c>earlyCraftsman</c> (0) / <c>earlyMayor</c> (4 players 6, 3 players 0; bonus for that role in rounds up to <c>earlyRounds</c>, 4).
/// </summary>
public sealed class CheapEngineStrategy : HeuristicStrategy
{
    private const int Indigo = (int)Good.Indigo;
    private const int Sugar = (int)Good.Sugar;

    private int _tileCap;
    private double _smallValue;
    private double _roleCoinWeight;
    private double _marketValue, _warehouseBonus, _premiumValue, _highBuildBonus, _indigoProd, _earlyCraftsman, _earlyMayor;
    private int _earlyRounds;
    private double _stockPenalty, _slotStockPenalty, _keepCornPerBarrel;

    public CheapEngineStrategy(IReadOnlyDictionary<string, JsonElement> parameters) : base(parameters, 2.0) { }

    protected override void Configure(int players)
    {
        _tileCap = (int)Param("tileCap", players, 4, 4);
        _smallValue = Param("smallValue", players, 8, 8);
        _roleCoinWeight = Param("roleCoinWeight", players, 1, 2);
        // experimental (analysis section 9, the remaining weaknesses); every default reproduces the behaviour before they existed
        _marketValue = Param("marketValue", players, _smallValue, 5);
        _warehouseBonus = Param("warehouseBonus", players, 0, 0);
        _premiumValue = Param("premiumValue", players, 1.5, 5);
        _highBuildBonus = Param("highBuildBonus", players, 0, 0);
        _indigoProd = Param("indigoProd", players, 1.2, 1.2);
        _earlyCraftsman = Param("earlyCraftsman", players, 0, 0);
        _earlyMayor = Param("earlyMayor", players, 0, 6);
        _earlyRounds = (int)Param("earlyRounds", players, 4, 4);
        // experimental (analysis section 9.2, spoiled goods); the defaults change nothing
        _stockPenalty = Param("stockPenalty", players, 0, 0);
        _slotStockPenalty = Param("slotStockPenalty", players, 0, 0);
        _keepCornPerBarrel = Param("keepCornPerBarrel", players, 0, 1);
    }

    private static bool Owns(GameState s, int me, int b) => s.BuildingOwned[me * B + b] != 0;

    protected override double TileValue(GameState s, int me, int good)
    {
        if (good > Sugar) return 2.5;
        // balance corn / indigo / sugar: prefer the one we hold least of
        double have = s.Tiles[me * T + good];
        return 7 - have * 0.8 + (good == Indigo ? 0.3 : 0);
    }

    /// <summary>Experimental (analysis section 9): MCTS collects about twice the coins from role cards and the Prospector.</summary>
    protected override double RoleCoinWeight(GameState s, int me) => _roleCoinWeight;

    /// <summary>Experimental: MCTS picks Craftsman and Mayor more often in the first rounds (analysis section 9, weakness 5).</summary>
    protected override double RoleValue(GameState s, int me, Role role)
    {
        double v = base.RoleValue(s, me, role);
        if (s.Round <= _earlyRounds)
        {
            if (role == Role.Craftsman) v += _earlyCraftsman;
            else if (role == Role.Mayor) v += _earlyMayor;
        }
        return v;
    }

    protected override double QuarryValue(GameState s, int me) => QuarriesOwned(s, me) >= 1 ? 2 : 4;

    protected override double BuildingWanted(GameState s, int me, int building)
    {
        switch ((BuildingId)building)
        {
            case BuildingId.SmallIndigoPlant:
            case BuildingId.SmallSugarMill:
                return _smallValue;
            case BuildingId.SmallMarket:
                return _marketValue;
            case BuildingId.SmallWarehouse:
            case BuildingId.LargeWarehouse:
                return BaseBuildingValue[building] + _warehouseBonus;
            case BuildingId.TobaccoStorage:
            case BuildingId.CoffeeRoaster:
                return s.Tiles[me * T + Buildings.Produces[building]] > 0 ? _premiumValue : BaseBuildingValue[building];
            case BuildingId.Hospice: return 7;
            case BuildingId.LargeIndigoPlant: return Owns(s, me, (int)BuildingId.SmallIndigoPlant) || s.Tiles[me * T + Indigo] >= 2 ? 7.5 : 5;
            case BuildingId.LargeSugarMill: return Owns(s, me, (int)BuildingId.SmallSugarMill) || s.Tiles[me * T + Sugar] >= 2 ? 7 : 4.5;
            case BuildingId.Hacienda: return 3;
            default: return BaseBuildingValue[building] + (Buildings.Tier[building] >= 3 ? _highBuildBonus : 0);
        }
    }

    protected override double SlotValue(GameState s, int me, int slot)
    {
        if (slot < T)
        {
            if (slot == Quarry) return 3;
            if (slot <= Sugar) return Math.Max(0, 8 - _slotStockPenalty * s.Goods[me * G + slot]);
            return 2;
        }
        int building = slot - T;
        if (building == (int)BuildingId.SmallMarket) return 5;
        if (Buildings.All[building].IsProduction)
        {
            int good = Buildings.Produces[building];
            return s.Tiles[me * T + good] > 0 ? Math.Max(0, 7 - _slotStockPenalty * s.Goods[me * G + good]) : 0.5;
        }
        return base.SlotValue(s, me, slot);
    }

    protected override double ProductionWeight(GameState s, int me, int good)
    {
        double w = good == Indigo ? _indigoProd : good <= Sugar ? 1.2 : 0.4;
        return _stockPenalty == 0 ? w : w * Math.Max(0.1, 1 - _stockPenalty * s.Goods[me * G + good]);
    }

    protected override double KeepValue(GameState s, int me, int good, int count) =>
        good == Corn && _keepCornPerBarrel > 0 ? count * _keepCornPerBarrel : base.KeepValue(s, me, good, count);

    protected override double BonusGoodValue(GameState s, int me, int good) =>
        good <= Sugar ? 6 - s.Goods[me * G + good] * 0.5 + good * 0.3 : 1;

    protected override double SettlerRoleValue(GameState s, int me)
    {
        int tiles = s.TileCount(me);
        return tiles >= _tileCap ? 0.5 : 6 - tiles * 0.2;
    }

    /// <summary>Ship whenever anything can be shipped: value grows with the barrels that fit on ships.</summary>
    protected override double CaptainRoleValue(GameState s, int me)
    {
        double gain = 0;
        for (int g = 0; g < G; g++)
        {
            int have = s.Goods[me * G + g];
            if (have == 0) continue;
            gain += Math.Min(have, ShipRoom(s, g));
        }
        if (s.HasOccupied(me, BuildingId.Wharf)) gain += 1;
        return gain == 0 ? 0 : 2.5 + 1.2 * gain + (s.HasOccupied(me, BuildingId.Harbor) ? 2 : 0);
    }

    protected override double TraderRoleValue(GameState s, int me)
    {
        double v = 0.3;
        for (int g = 1; g < G; g++)
            if (s.Goods[me * G + g] > 0) v += 0.9 + 0.5 * GameConstants.BasePrice[g] + (Owns(s, me, (int)BuildingId.SmallMarket) ? 0.8 : 0);
        return v;
    }
}
