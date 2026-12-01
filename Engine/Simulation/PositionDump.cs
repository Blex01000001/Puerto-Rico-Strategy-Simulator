using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;
using PuertoRico.Engine.Events;
using PuertoRico.Engine.Game;
using PuertoRico.Engine.Strategies.Mcts;
using PuertoRico.Engine.Strategies;

namespace PuertoRico.Engine.Simulation;

/// <summary>
/// Training data for the learned value function (ml/): plays the configured games and samples decision points;
/// every sampled position gives one row per seat (features from that seat's view, a <see cref="FeatureSet"/>: the newest unless a version is asked for)
/// labelled with that seat's final MCTS reward (0.6 × win + 0.4 × rank score) and win share.
/// Output: <c>&lt;out&gt;</c> = fixed-size little-endian records (float32 reward, float32 win, int32 game, int16 × feature count),
/// <c>&lt;out&gt;.json</c> = metadata (feature names, layout, config, rulesRevision, requestedGames, limits, options; ml/fingerprint.py hashes these). Deterministic in (config, game index, rate) and
/// independent of the thread count: games run in parallel in chunks and are written in game order.
/// Cancelling stops after the current chunk is dropped; the metadata is still written for the games completed so far
/// (<c>status</c> = "cancelled"), so a partial dump stays readable.
/// With <c>gzip</c> the records are compressed while they are written: the file is <c>&lt;out&gt;.gz</c> (the same bytes, gzip), no raw file of that size
/// ever exists, and the metadata (still <c>&lt;out&gt;.json</c>) says <c>compression</c> = "gzip", <c>rawBytes</c> and <c>rawSha256</c> (of the
/// uncompressed records; ml/positions.py writes the same fields when it compresses a raw dump). The gzip bytes themselves are not promised to be
/// identical across platforms or .NET versions: compare the decompressed records.
/// </summary>
public static class PositionDump
{
    public const string Format = "pr-positions";
    public const int FormatVersion = 1;
    private const int Chunk = 64;

    /// <param name="File">The file the records were written to (<c>&lt;out&gt;</c>, or <c>&lt;out&gt;.gz</c> when compressed).</param>
    public sealed record Summary(long Rows, int Games, long Positions, bool Cancelled = false, string? File = null);

    /// <summary>A write-only pass-through that hashes everything written (SHA-256 of the uncompressed records while they go into the gzip stream).</summary>
    private sealed class HashingStream : Stream
    {
        private readonly Stream _inner;
        public readonly IncrementalHash Hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        public long Length_ { get; private set; }
        public HashingStream(Stream inner) => _inner = inner;
        public override bool CanRead => false;
        public override bool CanSeek => false;
        public override bool CanWrite => true;
        public override long Length => throw new NotSupportedException();
        public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
        public override void Flush() => _inner.Flush();
        public override int Read(byte[] buffer, int offset, int count) => throw new NotSupportedException();
        public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
        public override void SetLength(long value) => throw new NotSupportedException();
        public override void Write(byte[] buffer, int offset, int count)
        {
            Hash.AppendData(buffer, offset, count);
            Length_ += count;
            _inner.Write(buffer, offset, count);
        }
        protected override void Dispose(bool disposing)
        {
            if (disposing) _inner.Dispose();
            base.Dispose(disposing);
        }
    }

    public static int RecordBytes(FeatureSet features) => 4 + 4 + 4 + 2 * features.Count;

    private sealed class SampleSink : IGameEventSink
    {
        private ulong _rng;
        private readonly double _rate;
        public readonly List<float[][]> Positions = new();
        private readonly FeatureSet _features;
        private readonly float[] _scratch;
        public SampleSink(ulong seed, double rate, FeatureSet features) { _rng = seed; _rate = rate; _features = features; _scratch = new float[features.ScratchLength]; }
        public bool Enabled => true;
        public void OnDecision(GameState before, GameAction action)
        {
            if ((Rng.Next(ref _rng) >> 11) * (1.0 / (1UL << 53)) >= _rate) return;
            var rows = new float[before.PlayerCount][];
            for (int i = 0; i < rows.Length; i++) rows[i] = new float[_features.Count];
            _features.ExtractAll(before, rows, _scratch);
            Positions.Add(rows);
        }
    }

    public static Summary Run(SimulationConfig cfg, string outPath, double rate, IProgress<int>? progress = null, CancellationToken cancel = default,
        FeatureSet? features = null, bool gzip = false)
    {
        features ??= FeatureSets.Latest;
        if (rate <= 0 || rate > 1) throw new ArgumentException("--dump-rate must be in (0, 1]");
        string? dir = Path.GetDirectoryName(Path.GetFullPath(outPath));
        if (dir != null) Directory.CreateDirectory(dir);
        int f = features.Count;
        long rows = 0, positions = 0;
        int done = 0;
        bool cancelled = false;
        var po = cfg.Parallelism.ToOptions(cancel);
        string file = gzip ? outPath + ".gz" : outPath;
        HashingStream? hashing = null;
        using (var fs = new FileStream(file, FileMode.Create, FileAccess.Write))
        {
            // raw: BinaryWriter -> FileStream. gzip: BinaryWriter -> 64 KB buffer -> hash of the raw bytes -> GZipStream -> FileStream
            // (the buffer makes the hash and the compressor see big blocks instead of the 2-byte writes of the feature values)
            Stream target = fs;
            if (gzip)
            {
                hashing = new HashingStream(new GZipStream(fs, CompressionLevel.Fastest));
                target = new BufferedStream(hashing, 1 << 16);
            }
            using var w = new BinaryWriter(target);

            for (int start = 0; start < cfg.Games; start += Chunk)
            {
                int n = Math.Min(Chunk, cfg.Games - start);
                var per = new (List<float[][]> Pos, double[] Reward, double[] Win)[n];
                if (cancel.IsCancellationRequested) { cancelled = true; break; }
                try
                {
                    Parallel.For(0, n, po, k =>
                    {
                        int game = start + k;
                        var sink = new SampleSink(Rng.Mix(SeedDeriver.GameSeed(cfg.Seed, game) ^ 0x5D0F_3A11_7C2B_9E41UL), rate, features);
                        GameRunner.Play(cfg, game, sink, out var final);
                        var reward = new double[GameConstants.MaxPlayers];
                        var win = new double[GameConstants.MaxPlayers];
                        MctsStrategy.TerminalReward(final, reward, win);
                        per[k] = (sink.Positions, reward, win);
                    });
                }
                catch (OperationCanceledException)
                {
                    cancelled = true; // the unfinished chunk is dropped
                    break;
                }
                for (int k = 0; k < n; k++)
                {
                    var (pos, reward, win) = per[k];
                    foreach (var p in pos)
                    {
                        positions++;
                        for (int seat = 0; seat < p.Length; seat++)
                        {
                            w.Write((float)reward[seat]);
                            w.Write((float)win[seat]);
                            w.Write(start + k);
                            var row = p[seat];
                            for (int i = 0; i < f; i++) w.Write(checked((short)row[i]));
                            rows++;
                        }
                    }
                }
                done += n;
                progress?.Report(done);
            }
        }

        var meta = new
        {
            format = Format,
            formatVersion = FormatVersion,
            status = cancelled ? "cancelled" : "completed",
            featureVersion = features.Version,
            rulesVersion = EngineInfo.RulesVersion,
            rulesRevision = EngineInfo.RulesRevision,
            engineVersion = EngineInfo.Version,
            engineCommit = EngineInfo.Commit,
            requestedGames = cfg.Games,
            recordBytes = RecordBytes(features),
            layout = "float32 reward, float32 win, int32 game, int16[featureCount] features (little-endian)",
            featureCount = f,
            featureNames = features.Names,
            rows,
            positions,
            games = done,
            rate,
            name = cfg.Name,
            players = cfg.Players,
            seed = cfg.Seed,
            seatOrder = cfg.SeatOrder.ToString(),
            seats = cfg.Seats.Select(s => new { s.Id, s.Strategy, s.Params }).ToList(),
            resolvedSeats = StrategyRegistry.ResolveSeats(cfg),
            limits = cfg.Limits,
            options = new { cfg.Options.AutoAdvanceForced },
        };
        var json = JsonSerializer.SerializeToNode(meta, SimulationConfig.JsonOptions)!.AsObject();
        if (hashing != null)   // the writer is disposed: the compressed file is complete, the hash covers every record byte
        {
            json["compression"] = "gzip";
            json["rawBytes"] = hashing.Length_;
            json["rawSha256"] = Convert.ToHexString(hashing.Hash.GetHashAndReset()).ToLowerInvariant();
        }
        File.WriteAllText(outPath + ".json", json.ToJsonString(SimulationConfig.JsonOptions));
        return new Summary(rows, done, positions, cancelled, file);
    }
}
