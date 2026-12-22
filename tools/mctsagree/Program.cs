using System.Text.Json;
using PuertoRico.Engine.Game;
using PuertoRico.Engine.Simulation;
using PuertoRico.Engine.Strategies;

// Run: dotnet run -c Release --project tools/mctsagree -- mcts/value/4p-v2-leaf40-vs-default.json [games=120] [small=300] [big=1200] [exploration] [sample=0.1]
// Threshold experiment for TODO "dual-head network" (docs/TODO.md, deferred list): does a bigger search often change the chosen action?
// The table in the config is played as usual. At a sampled decision of an MCTS seat (>= 2 legal actions) four fresh searches look at the same
// position with the seat's own parameters: small A, small B (other seed), big C, big D (other seed). Agreement of the chosen actions:
//   A~B and C~D = noise floor (the same search size with different random draws), A~C and B~D = small against big.
// If small~big is about as high as big~big, a bigger search is no more "right" than a re-run and a policy prior has little left to fix.
// Reads the engine only; nothing is written.
if (args.Length < 1) { Console.Error.WriteLine("usage: mctsagree <config.json> [games] [small] [big] [exploration] [sample]"); return 1; }
var cfg = SimulationConfig.Load(args[0]);
int games = args.Length > 1 ? int.Parse(args[1]) : 120;
int small = args.Length > 2 ? int.Parse(args[2]) : 300;
int big = args.Length > 3 ? int.Parse(args[3]) : 1200;
double? expl = args.Length > 4 && args[4] != "-" ? double.Parse(args[4], System.Globalization.CultureInfo.InvariantCulture) : null;
double sample = args.Length > 5 ? double.Parse(args[5], System.Globalization.CultureInfo.InvariantCulture) : 0.1;
cfg.SeatOrder = SeatOrderMode.Balanced;

var total = new Dictionary<string, Stat>();
var gate = new object();
var started = DateTime.UtcNow;
Parallel.For(0, games, g =>
{
    ulong gameSeed = SeedDeriver.GameSeed(cfg.Seed, g);
    int[] seatToConfig = GameRunner.SeatAssignment(cfg, g, gameSeed);
    var strategies = GameRunner.CreateStrategies(cfg, seatToConfig, gameSeed);
    var state = Setup.NewGame(gameSeed, cfg.Limits.MaxRounds, cfg.Players);
    var legal = new List<GameAction>(32);
    ulong rng = Rng.Mix(gameSeed ^ 0x7A11CE0DDBA11ADUL);
    var local = new Dictionary<string, Stat>();
    int decisions = 0;
    while (!state.IsOver && decisions < cfg.Limits.MaxDecisionsPerGame)
    {
        Rules.GetLegalActions(state, legal);
        var sc = cfg.Seats[seatToConfig[state.Actor]];
        if (legal.Count >= 2 && sc.Strategy.Equals("mcts", StringComparison.OrdinalIgnoreCase) && Rng.NextInt(ref rng, 100000) < sample * 100000)
        {
            GameAction Pick(int sims, ulong tag)
            {
                var p = new Dictionary<string, JsonElement>(sc.Params) { ["simulations"] = JsonSerializer.SerializeToElement(sims) };
                if (expl != null) p["exploration"] = JsonSerializer.SerializeToElement(expl.Value);
                var st = StrategyRegistry.Create("mcts", p, Rng.Mix(gameSeed ^ (tag * 0x9E3779B97F4A7C15UL) ^ (ulong)decisions), state.Actor);
                return st.ChooseAction(state.Clone(), legal);
            }
            var a = Pick(small, 1); var b = Pick(small, 2); var c = Pick(big, 3); var d = Pick(big, 4);
            foreach (var key in new[] { "all", "phase " + state.Phase, legal.Count <= 3 ? "2-3 actions" : legal.Count <= 6 ? "4-6 actions" : "7+ actions" })
            {
                if (!local.TryGetValue(key, out var s)) local[key] = s = new Stat();
                s.N++;
                if (a.Equals(b)) s.SmallSmall++;
                if (c.Equals(d)) s.BigBig++;
                if (a.Equals(c)) s.SmallBig++;
                if (b.Equals(d)) s.SmallBig++;
                if (a.Equals(d)) s.SmallBig++;
                if (b.Equals(c)) s.SmallBig++;
                s.Legal += legal.Count;
            }
        }
        var action = legal.Count == 1 ? legal[0] : strategies[state.Actor].ChooseAction(state, legal);
        Rules.Apply(state, action);
        decisions++;
    }
    lock (gate)
        foreach (var kv in local)
        {
            if (!total.TryGetValue(kv.Key, out var t)) total[kv.Key] = t = new Stat();
            t.Merge(kv.Value);
        }
});

Console.WriteLine($"config {Path.GetFileName(args[0])}, {games} games, small {small}, big {big}, exploration {(expl?.ToString(System.Globalization.CultureInfo.InvariantCulture) ?? "seat's own")}, sample {sample}, took {(DateTime.UtcNow - started).TotalSeconds:0} s");
Console.WriteLine();
Console.WriteLine("| group | decisions | avg legal | small~small | big~big | small~big |");
Console.WriteLine("|---|---|---|---|---|---|");
foreach (var kv in total.OrderBy(k => k.Key == "all" ? "" : k.Key))
{
    var s = kv.Value; double n = s.N;
    Console.WriteLine($"| {kv.Key} | {s.N:N0} | {s.Legal / n:0.0} | {100 * s.SmallSmall / n:0.0} % | {100 * s.BigBig / n:0.0} % | {100 * s.SmallBig / (4 * n):0.0} % |");
}
return 0;

sealed class Stat
{
    public long N, SmallSmall, BigBig, SmallBig;
    public double Legal;
    public void Merge(Stat o) { N += o.N; SmallSmall += o.SmallSmall; BigBig += o.BigBig; SmallBig += o.SmallBig; Legal += o.Legal; }
}
