import json
import os

import numpy as np
import pytest

import positions


def test_load_round_trip(dump):
    a = dump("a.bin", games=10)
    b = dump("b.bin", games=6, seed=1)
    x, reward, win, groups, names, metas = positions.load([a, b])
    assert x.shape == (10 * 20 + 6 * 20, 6)
    assert x.dtype == np.int16
    assert names[1] == "round"
    assert len(np.unique(groups)) == 16  # games of different files never share a group
    assert [m["path"] for m in metas] == [a, b]
    assert np.all((reward >= 0) & (reward <= 1))


def test_wildcards_and_directories_are_expanded(dump, tmp_path):
    dump("a.bin")
    dump("b.bin")
    pattern = os.path.join(str(tmp_path), "*.bin")
    assert [os.path.basename(p) for p in positions.expand([pattern])] == ["a.bin", "b.bin"]
    assert positions.expand([str(tmp_path)]) == positions.expand([pattern])
    assert len(positions.expand([pattern, str(tmp_path)])) == 2  # duplicates removed
    with pytest.raises(ValueError, match="no position dump"):
        positions.expand([os.path.join(str(tmp_path), "*.nothing")])


def test_split_is_by_game(dump):
    _, _, _, groups, _, _ = positions.load([dump(games=50)])
    valid = positions.split(groups, 0.2, seed=3)
    assert not set(groups[valid]) & set(groups[~valid])
    assert len(np.unique(groups[valid])) == 10


def test_cancelled_dump_is_readable_and_old_dumps_count_as_completed(dump):
    a = dump("a.bin", status="cancelled")
    b = dump("b.bin")
    with open(b + ".json", encoding="utf-8") as f:
        meta = json.load(f)
    del meta["status"]
    with open(b + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f)
    *_, metas = positions.load([a, b])
    assert [m["status"] for m in metas] == ["cancelled", "completed"]


@pytest.mark.parametrize("override, message", [
    ({"formatVersion": 2}, "format version"),
    ({"format": "other"}, "not a position dump"),
    ({"rows": 999}, "size does not match"),
    ({"recordBytes": 4}, "record size"),
])
def test_bad_metadata_is_refused(dump, override, message):
    with pytest.raises(ValueError, match=message):
        positions.load([dump(**override)])


def test_missing_metadata_is_refused(dump):
    a = dump()
    os.remove(a + ".json")
    with pytest.raises(ValueError, match="metadata"):
        positions.load([a])


@pytest.mark.parametrize("override, message", [
    ({"featureVersion": 2}, "featureVersion"),
    ({"players": 3}, "players"),
])
def test_files_must_agree(dump, override, message):
    a = dump("a.bin")
    b = dump("b.bin", **override)
    with pytest.raises(ValueError, match=message):
        positions.load([a, b])


def test_feature_lists_must_agree(dump):
    a = dump("a.bin")
    b = dump("b.bin", names=["players", "round", "x", "y", "z", "w"])
    with pytest.raises(ValueError, match="feature list"):
        positions.load([a, b])


def _same_records(a, b):
    xa, ra, wa, ga, na, _ = positions.load([a])
    xb, rb, wb, gb, nb, _ = positions.load([b])
    return na == nb and all(np.array_equal(u, v) for u, v in ((xa, xb), (ra, rb), (wa, wb), (ga, gb)))


def test_compress_keeps_every_record_and_replaces_the_raw_file(dump, tmp_path):
    raw = dump("a.bin", games=30)
    twin = dump("t.bin", games=30)                        # an identical dump that stays raw, to compare against
    before = os.path.getsize(raw)
    done = []
    size, packed = positions.compress(raw, progress=done.append)
    assert size == before and 0 < packed < size            # (the synthetic data is random-ish, but small integers still shrink)
    assert not os.path.exists(raw) and os.path.exists(raw + ".gz") and not os.path.exists(raw + ".gz.tmp")
    assert positions.is_compressed(raw) and positions.physical(raw) == raw + ".gz" and positions.exists(raw)
    assert done and done[-1] >= 1 - 1e-9
    meta = positions.read_meta(raw)
    assert meta["compression"] == "gzip" and meta["rawBytes"] == size and len(meta["rawSha256"]) == 64
    assert _same_records(twin, raw)                        # reading by the logical .bin path gives the same arrays
    assert _same_records(twin, raw + ".gz")                # and so does the .gz path


def test_a_compressed_dump_is_found_by_expand_and_mixes_with_raw_ones(dump, tmp_path):
    a, b = dump("a.bin"), dump("b.bin", seed=1)
    positions.compress(a)
    assert [os.path.basename(p) for p in positions.expand([str(tmp_path)])] == ["a.bin", "b.bin"]
    assert [os.path.basename(p) for p in positions.expand([os.path.join(str(tmp_path), "*.bin")])] == ["a.bin", "b.bin"]
    x, *_ = positions.load([str(tmp_path)])
    assert x.shape[0] == 2 * 40 * 5 * 4


def test_compress_refuses_what_it_cannot_do_safely(dump):
    raw = dump("a.bin")
    positions.compress(raw)
    with pytest.raises(ValueError, match="not a raw dump"):
        positions.compress(raw)                            # already compressed
    short = dump("s.bin")
    with open(short, "r+b") as f:
        f.truncate(os.path.getsize(short) - 8)             # an incomplete dump
    with pytest.raises(ValueError, match="size does not match"):
        positions.compress(short)
    assert os.path.exists(short) and not os.path.exists(short + ".gz")


def test_a_damaged_compressed_file_is_reported_not_read_as_data(dump):
    raw = dump("a.bin", games=30)
    positions.compress(raw)
    data = bytearray(open(raw + ".gz", "rb").read())
    data[len(data) // 2] ^= 0xFF
    open(raw + ".gz", "wb").write(bytes(data))
    with pytest.raises(ValueError, match="damaged|size does not match"):
        positions.load([raw])


def test_the_original_is_kept_when_the_compressed_copy_does_not_match(dump, monkeypatch):
    raw = dump("a.bin")
    real = positions.gzip.open

    def corrupt(path, mode="rb", *a, **k):                 # the read-back sees different bytes
        f = real(path, mode, *a, **k)
        if "r" in mode:
            orig = f.read
            f.read = lambda n=-1: bytes(b ^ 1 for b in orig(n))
        return f
    monkeypatch.setattr(positions.gzip, "open", corrupt)
    with pytest.raises(ValueError, match="does not match the original"):
        positions.compress(raw)
    assert os.path.exists(raw) and not os.path.exists(raw + ".gz") and not os.path.exists(raw + ".gz.tmp")
    assert "compression" not in positions.read_meta(raw)


def test_command_line_compresses_raw_dumps_and_skips_compressed_ones(dump, tmp_path, capsys):
    a, b = dump("a.bin", games=20), dump("b.bin", games=20, seed=1)
    positions.compress(b)
    assert positions.main(["compress", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "b.bin: already compressed" in out and "a.bin:" in out and "%" in out
    assert not os.path.exists(a) and os.path.exists(a + ".gz")
    short = dump("s.bin", games=20)
    with open(short, "r+b") as f:
        f.truncate(os.path.getsize(short) - 8)
    assert positions.main(["compress", short]) == 1                        # a failure is reported (exit code 1) and the file is left alone
    assert os.path.exists(short) and "size does not match" in capsys.readouterr().out
