"""Reads position dumps written by `Runner --dump-positions` (Engine/Simulation/PositionDump.cs).

The format is defined on the C# side; this module only follows it and refuses files it does not understand.
"""
import glob
import gzip
import hashlib
import json
import os
import zlib

import numpy as np

FORMAT = "pr-positions"
FORMAT_VERSION = 1
GZ = ".gz"
CHUNK = 1 << 24   # 16 MB read/write blocks while compressing and verifying


# A dump is identified by its LOGICAL path `<name>.bin` (what models, jobs, stars and the data list record). On disk it is either the
# raw `<name>.bin` the Runner wrote or, after compress(), `<name>.bin.gz` (same records, gzip; `<name>.bin.json` says "compression": "gzip").
# Every reader takes the logical path and finds the file that is really there.

def logical(path):
    """`x.bin.gz` -> `x.bin`; any other path unchanged."""
    return path[:-len(GZ)] if path.endswith(".bin" + GZ) else path


def physical(path):
    """The file that holds the records of the dump `path` (logical): the raw .bin when there is one, else the .bin.gz; `path` itself if neither."""
    path = logical(path)
    if os.path.exists(path):
        return path
    return path + GZ if os.path.exists(path + GZ) else path


def exists(path):
    return os.path.exists(physical(path))


def is_compressed(path):
    return physical(path).endswith(GZ)


def expand(paths):
    """Expands wildcards and directories (Windows shells pass `*.bin` through unexpanded).

    A directory stands for every `*.bin` (or compressed `*.bin.gz`) inside it. Returns a sorted, de-duplicated list of logical `.bin`
    paths; raises if a pattern matches nothing.
    """
    out = []
    for p in paths:
        if os.path.isdir(p):
            matches = sorted(glob.glob(os.path.join(p, "*.bin")) + glob.glob(os.path.join(p, "*.bin" + GZ)))
        elif any(c in p for c in "*?["):
            matches = sorted(glob.glob(p) + (glob.glob(p + GZ) if p.endswith(".bin") else []))
        else:
            matches = [p]
        if not matches:
            raise ValueError(f"no position dump matches '{p}'")
        out.extend(logical(m) for m in matches)
    seen = set()
    return [p for p in out if not (p in seen or seen.add(p))]


def read_meta(path):
    """Metadata of one dump (`<path>.json`), checked for format and version."""
    path = logical(path)
    meta_path = path + ".json"
    if not os.path.exists(meta_path):
        raise ValueError(f"{path}: metadata {meta_path} is missing (an interrupted dump from an old Runner cannot be read)")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    if meta.get("format") != FORMAT:
        raise ValueError(f"{path}: not a position dump (format {meta.get('format')!r})")
    if meta.get("formatVersion") != FORMAT_VERSION:
        raise ValueError(f"{path}: format version {meta.get('formatVersion')}, this reader understands {FORMAT_VERSION}")
    if len(meta["featureNames"]) != meta["featureCount"]:
        raise ValueError(f"{path}: featureNames and featureCount disagree")
    meta.setdefault("status", "completed")  # dumps written before the status field were always complete
    return meta


def record_dtype(n_features):
    return np.dtype([("reward", "<f4"), ("win", "<f4"), ("game", "<i4"), ("x", "<i2", (n_features,))])


def load(paths):
    """Returns (X int16 [rows, F], reward float32, win float32, group int64, feature_names, metas).

    All files must share the feature list, feature version and player count. group = (file index << 32) | game index,
    so a train/validation split by group never puts positions of the same game on both sides.
    """
    paths = expand(paths)
    xs, rs, ws, gs, metas = [], [], [], [], []
    first = None
    for fi, path in enumerate(paths):
        meta = read_meta(path)
        if first is None:
            first = meta
        else:
            for key in ("featureVersion", "players"):
                if meta[key] != first[key]:
                    raise ValueError(f"{path}: {key} {meta[key]} differs from {paths[0]} ({first[key]})")
            if meta["featureNames"] != first["featureNames"]:
                raise ValueError(f"{path}: feature list differs from {paths[0]}")
        dtype = record_dtype(meta["featureCount"])
        if dtype.itemsize != meta["recordBytes"]:
            raise ValueError(f"{path}: record size {meta['recordBytes']} does not match the layout ({dtype.itemsize})")
        data = read_records(path, meta, dtype)
        xs.append(data["x"])
        rs.append(data["reward"])
        ws.append(data["win"])
        gs.append((np.int64(fi) << 32) | data["game"].astype(np.int64))
        metas.append({"path": path, **meta})
    return np.concatenate(xs), np.concatenate(rs), np.concatenate(ws), np.concatenate(gs), first["featureNames"], metas


def read_records(path, meta, dtype):
    """All records of one dump as an array: np.fromfile for a raw .bin, a streamed gunzip into the array (no temporary file) for a .bin.gz."""
    file = physical(path)
    want = meta["rows"] * dtype.itemsize
    if not file.endswith(GZ):
        if os.path.getsize(file) != want:
            raise ValueError(f"{path}: size does not match {meta['rows']} rows")
        return np.fromfile(file, dtype=dtype)
    data = np.empty(meta["rows"], dtype=dtype)
    view = memoryview(data).cast("B")
    got = 0
    try:
        with gzip.open(file, "rb") as f:
            while got < want:
                n = f.readinto(view[got:got + CHUNK])
                if not n:
                    break
                got += n
            extra = f.read(1)
    except (OSError, EOFError, zlib.error) as e:   # a damaged gzip stream
        raise ValueError(f"{path}: the compressed file is damaged ({e})") from e
    if got != want or extra:
        raise ValueError(f"{path}: size does not match {meta['rows']} rows")
    return data


def _write_meta(meta_path, meta):
    tmp = meta_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    os.replace(tmp, meta_path)


def compress(path, progress=None):
    """Compresses a finished raw dump `<name>.bin` into `<name>.bin.gz` and removes the raw file, only after reading the compressed file
    back and comparing its length and SHA-256 with the original. Written to a temporary file first, so an interrupted run leaves the
    raw dump untouched. Records "compression" / "rawBytes" / "rawSha256" in `<name>.bin.json`. Returns (raw bytes, compressed bytes).
    progress(fraction 0..1) is called now and then. Raises ValueError for a dump that is not complete or not raw."""
    path = logical(path)
    meta = read_meta(path)
    if meta.get("compression") or not os.path.exists(path):
        raise ValueError(f"{path}: not a raw dump (already compressed or missing)")
    dtype = record_dtype(meta["featureCount"])
    size = os.path.getsize(path)
    if size != meta["rows"] * dtype.itemsize:
        raise ValueError(f"{path}: size does not match {meta['rows']} rows (is the dump complete?)")
    gz, tmp = path + GZ, path + GZ + ".tmp"
    sha = hashlib.sha256()
    done = 0
    try:
        with open(path, "rb") as src, open(tmp, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6, mtime=0) as dst:
            while True:
                block = src.read(CHUNK)
                if not block:
                    break
                sha.update(block)
                dst.write(block)
                done += len(block)
                if progress:
                    progress(done / size / 2 if size else 0)
        back, got = hashlib.sha256(), 0       # read it back: the raw file is only deleted when this matches
        with gzip.open(tmp, "rb") as f:
            while True:
                block = f.read(CHUNK)
                if not block:
                    break
                back.update(block)
                got += len(block)
                if progress:
                    progress(0.5 + got / size / 2 if size else 1)
        if got != size or back.hexdigest() != sha.hexdigest():
            raise ValueError(f"{path}: the compressed copy does not match the original (kept the original)")
        os.replace(tmp, gz)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    meta_path = path + ".json"
    with open(meta_path, encoding="utf-8") as f:
        stored = json.load(f)
    stored.update(compression="gzip", rawBytes=size, rawSha256=sha.hexdigest())
    _write_meta(meta_path, stored)
    os.remove(path)
    return size, os.path.getsize(gz)


def split(groups, valid_share, seed):
    """Boolean mask of validation rows, chosen by game."""
    uniq = np.unique(groups)
    rng = np.random.default_rng(seed)
    valid = rng.choice(uniq, size=max(1, int(len(uniq) * valid_share)), replace=False)
    return np.isin(groups, valid)


def main(argv=None):
    """python ml/positions.py compress <file, wildcard or folder> ...: compresses raw dumps (the same verified, safe procedure the ML UI used)."""
    import argparse
    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("command", choices=["compress"])
    ap.add_argument("paths", nargs="+", help="dumps (.bin with .bin.json), wildcards or folders")
    args = ap.parse_args(argv)
    failed = 0
    for p in expand(args.paths):
        if is_compressed(p):
            print(f"{p}: already compressed")
            continue
        try:
            raw, packed = compress(p)
            print(f"{p}: {raw / 1e6:,.0f} MB -> {packed / 1e6:,.1f} MB ({packed / max(1, raw):.1%})")
        except (ValueError, OSError) as e:
            failed += 1
            print(f"{p}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

