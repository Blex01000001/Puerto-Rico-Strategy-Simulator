using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json;
using PuertoRico.Engine.Simulation;
using PuertoRico.Engine.Strategies.Mcts;

namespace PuertoRico.Tests;

/// <summary>PositionDump with gzip: the records are compressed while they are written (Runner --dump-gzip).</summary>
public class PositionDumpGzipTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "pr-dumpgz-" + Guid.NewGuid().ToString("N"));

    public void Dispose()
    {
        if (Directory.Exists(_dir)) Directory.Delete(_dir, true);
    }

    private static byte[] Gunzip(string path)
    {
        using var f = File.OpenRead(path);
        using var g = new GZipStream(f, CompressionMode.Decompress);
        using var m = new MemoryStream();
        g.CopyTo(m);
        return m.ToArray();
    }

    private static SimulationConfig Cfg(int games = 70, int degree = 2) =>
        new() { Name = "dump", Players = 3, Games = games, Seed = 11, Parallelism = new ParallelismConfig { MaxDegree = degree } };

    [Fact]
    public void Gzip_dump_decompresses_to_exactly_the_raw_dump_and_never_writes_a_raw_file()
    {
        var raw = PositionDump.Run(Cfg(), Path.Combine(_dir, "raw.bin"), 0.05);
        var gz = PositionDump.Run(Cfg(), Path.Combine(_dir, "g.bin"), 0.05, gzip: true);
        Assert.Equal(raw with { File = null }, gz with { File = null });
        Assert.Equal(Path.Combine(_dir, "g.bin.gz"), gz.File);
        Assert.False(File.Exists(Path.Combine(_dir, "g.bin")));                       // no raw file of that size, at any time
        var expected = File.ReadAllBytes(Path.Combine(_dir, "raw.bin"));
        var actual = Gunzip(Path.Combine(_dir, "g.bin.gz"));
        Assert.Equal(expected, actual);                                                // the same records, byte for byte
        Assert.True(new FileInfo(Path.Combine(_dir, "g.bin.gz")).Length < expected.Length);
    }

    [Fact]
    public void Metadata_of_a_gzip_dump_says_so_and_carries_the_size_and_hash_of_the_raw_records()
    {
        var r = PositionDump.Run(Cfg(), Path.Combine(_dir, "g.bin"), 0.05, gzip: true);
        using var meta = JsonDocument.Parse(File.ReadAllText(Path.Combine(_dir, "g.bin.json")));
        var root = meta.RootElement;
        Assert.Equal("gzip", root.GetProperty("compression").GetString());
        Assert.Equal(r.Rows * PositionDump.RecordBytes(FeatureSets.Latest), root.GetProperty("rawBytes").GetInt64());
        string sha = Convert.ToHexString(SHA256.HashData(Gunzip(Path.Combine(_dir, "g.bin.gz")))).ToLowerInvariant();
        Assert.Equal(sha, root.GetProperty("rawSha256").GetString());
        Assert.Equal("completed", root.GetProperty("status").GetString());
        Assert.Equal(r.Rows, root.GetProperty("rows").GetInt64());
        // a raw dump has none of these fields (the layout of the metadata is unchanged for it)
        PositionDump.Run(Cfg(), Path.Combine(_dir, "raw.bin"), 0.05);
        using var rawMeta = JsonDocument.Parse(File.ReadAllText(Path.Combine(_dir, "raw.bin.json")));
        Assert.False(rawMeta.RootElement.TryGetProperty("compression", out _));
    }

    [Fact]
    public void Gzip_dump_is_independent_of_the_thread_count()
    {
        PositionDump.Run(Cfg(degree: 1), Path.Combine(_dir, "a.bin"), 0.05, gzip: true);
        PositionDump.Run(Cfg(degree: 4), Path.Combine(_dir, "b.bin"), 0.05, gzip: true);
        Assert.Equal(Gunzip(Path.Combine(_dir, "a.bin.gz")), Gunzip(Path.Combine(_dir, "b.bin.gz")));   // (the decompressed records: the gzip bytes are not promised)
    }

    private sealed class CancelAfterFirst : IProgress<int>
    {
        private readonly CancellationTokenSource _cts;
        public CancelAfterFirst(CancellationTokenSource cts) => _cts = cts;
        public void Report(int value) => _cts.Cancel();
    }

    [Fact]
    public void A_cancelled_gzip_dump_is_a_complete_gzip_file_with_the_finished_games()
    {
        using var cts = new CancellationTokenSource();
        var r = PositionDump.Run(Cfg(500), Path.Combine(_dir, "c.bin"), 0.05, new CancelAfterFirst(cts), cts.Token, gzip: true);
        Assert.True(r.Cancelled && r.Games > 0 && r.Games < 500);
        var bytes = Gunzip(Path.Combine(_dir, "c.bin.gz"));                           // the stream was finished properly: it can be read to the end
        Assert.Equal(r.Rows * PositionDump.RecordBytes(FeatureSets.Latest), bytes.Length);
        using var meta = JsonDocument.Parse(File.ReadAllText(Path.Combine(_dir, "c.bin.json")));
        Assert.Equal("cancelled", meta.RootElement.GetProperty("status").GetString());
        Assert.Equal(bytes.Length, meta.RootElement.GetProperty("rawBytes").GetInt64());
    }
}
