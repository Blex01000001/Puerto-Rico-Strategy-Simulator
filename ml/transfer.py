"""Export and import of models and their data as one zip file (the ML UI's 匯入／匯出 page; no Streamlit here, tests call it directly).

An export package is a zip with a `manifest.json` (written last, with the size and SHA-256 of every file) and these folders:

    models/<name>[.meta.json|.check.txt]    -> ml/local/models/          (the model; an imported model is always a LOCAL model)
    records/<model>.matches.json            -> ml/local/match-records/   (match records kept beside an official model)
    results/<name>.json                     -> results/ml/               (match result files)
    data/<name>.bin.gz|.bin + .bin.json     -> results/ml/               (training data; only when the user asked for it)
    configs/matches|data-configs/<name>.json-> ml/local/matches|data-configs/
    favorites.json                          -> merged into ml/local/favorites.json

Rules of the import (the same as everywhere in the ML UI): nothing is ever overwritten (a file that exists with other content is a
conflict: skipped, or for a model optionally imported under a new name), every file is checked against the manifest, and only the folders
and file kinds above are accepted, so a crafted package cannot write anywhere else (names are plain file names, no paths).
Already compressed files (.gz) are stored as they are; everything else is deflated."""
import datetime
import hashlib
import json
import os
import tempfile
import zipfile

import favorites
import fingerprint
import jobs
import modelmeta
import positions

FORMAT = "pr-ml-package"
FORMAT_VERSION = 1
MANIFEST = "manifest.json"
CHUNK = 1 << 20

# folder in the package -> (where it goes on this computer, the file endings accepted there)
FOLDERS = {
    "models": (lambda: modelmeta.local_models_dir(), (".txt", ".json", ".meta.json", ".check.txt")),
    "records": (lambda: modelmeta.local_records_dir(), (".matches.json",)),
    "results": (lambda: os.path.join(jobs.results_dir(), "ml"), (".json",)),
    "data": (lambda: os.path.join(jobs.results_dir(), "ml"), (".bin", ".bin.gz", ".bin.json")),
    "configs/matches": (lambda: os.path.join(modelmeta.LOCAL_DIR, "matches"), (".json",)),
    "configs/data-configs": (lambda: os.path.join(modelmeta.LOCAL_DIR, "data-configs"), (".json",)),
}
FAVORITES = "favorites.json"


class PackageError(ValueError):
    """The package cannot be used (not a package of ours, damaged, or it names files it must not)."""


# ---------------------------------------------------------------- export

def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _result_file(result):
    """The file of a recorded match result (the entry stores a path relative to the project), or None when it is not on this computer."""
    for cand in (result if os.path.isabs(result) else os.path.join(jobs.ROOT, result),
                 os.path.join(jobs.results_dir(), "ml", os.path.basename(result))):
        if os.path.isfile(cand):
            return cand
    return None


def plan_export(models, dumps=(), *, official_files=False, results=True, configs=True, star=True):
    """What an export of `models` (full paths) and `dumps` (logical `.bin` paths) contains.

    Returns {"items": [{"arc", "src", "size"}], "favorites": {"models": [...], "dumps": [...]}, "bytes": total size}.
    An official model (it is in git: the other computer pulls it) only brings its match records unless `official_files`."""
    items, seen = [], set()

    def add(arc, src):
        if arc not in seen and os.path.isfile(src):
            seen.add(arc)
            items.append({"arc": arc, "src": src, "size": os.path.getsize(src)})

    for mp in models:
        name = os.path.basename(mp)
        if not modelmeta.is_official(mp) or official_files:
            for suffix in modelmeta.MODEL_FILES:
                add(f"models/{name}{suffix}", mp + suffix)
        add(f"records/{name}.matches.json", os.path.join(modelmeta.local_records_dir(), name + ".matches.json"))
        try:
            meta = modelmeta.read(mp)
        except (OSError, ValueError):
            meta = {}
        for m in meta.get("matches", []):
            if results and m.get("result"):
                src = _result_file(m["result"])
                if src:
                    add(f"results/{os.path.basename(src)}", src)
            if configs and m.get("config"):
                add(f"configs/matches/{m['config']}.json", os.path.join(modelmeta.LOCAL_DIR, "matches", m["config"] + ".json"))
    for dp in dumps:
        base = os.path.basename(positions.logical(dp))
        phys = positions.physical(dp)
        add(f"data/{os.path.basename(phys)}", phys)
        add(f"data/{base}.json", positions.logical(dp) + ".json")
        if configs:
            add(f"configs/data-configs/{base[:-4]}.json", os.path.join(modelmeta.LOCAL_DIR, "data-configs", base[:-4] + ".json"))
    stars = {"models": [], "dumps": []}
    if star:
        stars["models"] = [os.path.basename(m) for m in models if favorites.is_favorite("models", m)]
        stars["dumps"] = [os.path.basename(positions.logical(d)) for d in dumps if favorites.is_favorite("dumps", d)]
    return {"items": items, "favorites": stars, "bytes": sum(i["size"] for i in items)}


def build_package(plan, out_path, progress=None):
    """Writes the package of `plan` to `out_path` (zip). progress(fraction 0..1). Returns the manifest."""
    total = max(1, plan["bytes"])
    done = 0
    entries = []
    with zipfile.ZipFile(out_path, "w", allowZip64=True) as zf:
        for item in plan["items"]:
            ctype = zipfile.ZIP_STORED if item["arc"].endswith(".gz") else zipfile.ZIP_DEFLATED
            info = zipfile.ZipInfo(item["arc"], date_time=(1980, 1, 1, 0, 0, 0))   # (a fixed time: the package does not tell when files were made)
            info.compress_type = ctype
            h = hashlib.sha256()
            size = 0
            with open(item["src"], "rb") as src, zf.open(info, "w", force_zip64=True) as dst:
                for block in iter(lambda: src.read(CHUNK), b""):
                    h.update(block)
                    dst.write(block)
                    size += len(block)
                    done += len(block)
                    if progress:
                        progress(min(1.0, done / total))
            entries.append({"path": item["arc"], "size": size, "sha256": h.hexdigest()})
        manifest = {
            "format": FORMAT, "formatVersion": FORMAT_VERSION,
            "created": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "engineVersion": fingerprint.current_engine_version(), "rulesRevision": fingerprint.current_rules_revision(),
            "featureVersion": fingerprint.current_feature_version(),
            "files": entries, "favorites": plan["favorites"],
        }
        zf.writestr(MANIFEST, json.dumps(manifest, indent=2, ensure_ascii=False))
    if progress:
        progress(1.0)
    return manifest


# ---------------------------------------------------------------- import

def _split(arc):
    """("models", "x.txt") for "models/x.txt": the folder (one of FOLDERS) and a plain file name. PackageError for anything else."""
    folder, _, name = arc.rpartition("/")
    if folder not in FOLDERS:
        raise PackageError(f"not an accepted folder: {arc}")
    ok_name = (name and name not in (".", "..") and not name.startswith(".") and len(name) <= 200
               and not any(c in name for c in '\\/:\0*?"<>|') and not any(ord(c) < 32 for c in name))
    if not ok_name or not name.endswith(FOLDERS[folder][1]):
        raise PackageError(f"not an accepted file name: {arc}")
    return folder, name


class Package:
    """An opened package: the zip and its checked manifest. Use as a context manager (or call close())."""

    def __init__(self, source):
        try:
            self.zf = zipfile.ZipFile(source)
            manifest = json.loads(self.zf.read(MANIFEST).decode("utf-8"))
        except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
            raise PackageError(f"not an ML export package ({type(e).__name__}: {e})") from e
        if manifest.get("format") != FORMAT:
            raise PackageError(f"not an ML export package (format {manifest.get('format')!r})")
        if manifest.get("formatVersion") != FORMAT_VERSION:
            raise PackageError(f"package format version {manifest.get('formatVersion')}, this program understands {FORMAT_VERSION}")
        self.manifest = manifest
        names = set(self.zf.namelist())
        self.files = []
        for f in manifest.get("files", []):
            _split(f["path"])
            if f["path"] not in names:
                raise PackageError(f"listed but missing in the package: {f['path']}")
            self.files.append(f)

    def close(self):
        self.zf.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _target(arc):
    folder, name = _split(arc)
    return os.path.join(FOLDERS[folder][0](), name)


def _exists_as_model(name):
    return any(os.path.exists(os.path.join(d, name)) for d in (modelmeta.OFFICIAL_MODELS, modelmeta.local_models_dir()))


def _model_stem(name):
    """The model file a model file name belongs to: `x.txt.meta.json` -> `x.txt`."""
    for suffix in (".meta.json", ".check.txt"):
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


def _model_path_here(name):
    """The model file on this computer (the local one first, else the official one), or None."""
    for d in (modelmeta.local_models_dir(), modelmeta.OFFICIAL_MODELS):
        if os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    return None


def plan_import(pkg):
    """One action per file: {"arc", "target", "size", "status"}. status:
    "new" (not here), "same" (here with this content), "conflict" (here with other content: skipped, a model may be renamed),
    "merge" (match records and the match list of a model's metadata: the entries that are not here yet are added)."""
    sha = {f["path"]: f["sha256"] for f in pkg.files}
    out = []
    for f in pkg.files:
        arc = f["path"]
        folder, name = _split(arc)
        target = _target(arc)
        if folder == "models":
            stem = _model_stem(name)
            main_here = _model_path_here(stem)
            main_sha = sha.get(f"models/{stem}")
            if main_here is None:
                status = "conflict" if os.path.exists(target) else "new"
            elif main_sha is not None and _sha256(main_here) != main_sha:
                status = "conflict"                                   # another model under this name
            elif name == stem:
                status = "same"
            elif name.endswith(".meta.json") and os.path.exists(target) and _sha256(target) != f["sha256"]:
                status = "merge"                                      # the same model, matches recorded on both computers
            else:
                status = "same"
        elif folder == "records":
            status = "new" if not os.path.exists(target) else ("same" if _sha256(target) == f["sha256"] else "merge")
        else:
            status = "new" if not os.path.exists(target) else ("same" if _sha256(target) == f["sha256"] else "conflict")
        out.append({"arc": arc, "target": target, "size": f["size"], "status": status})
    return out


def _free_model_name(name):
    """`x.txt` -> `x-import.txt` (or -import2 ...): a model name that is free in ml/models and ml/local/models."""
    stem, ext = os.path.splitext(name)
    n, cand = 1, f"{stem}-import{ext}"
    while _exists_as_model(cand):
        n += 1
        cand = f"{stem}-import{n}{ext}"
    return cand


def _copy_verified(pkg, f, target):
    """Writes one file of the package next to its target and renames it into place only when the SHA-256 and size match the manifest."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".import-", suffix=".part")
    h, size = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "wb") as dst, pkg.zf.open(f["path"]) as src:
            for block in iter(lambda: src.read(CHUNK), b""):
                h.update(block)
                size += len(block)
                dst.write(block)
        if size != f["size"] or h.hexdigest() != f["sha256"]:
            raise PackageError(f"{f['path']}: damaged (size or SHA-256 differs from the manifest)")
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def apply_import(pkg, *, rename_models=False, progress=None):
    """Imports what is new. Returns {"written": [...], "same": [...], "merged": [...], "skipped": [...conflicts...], "renamed": {old: new}, "errors": [...]}.

    A conflict is skipped, except a model with `rename_models`: its files come in under a free name (`x-import.txt`; the name inside the
    metadata and its records file follow). Nothing existing is overwritten."""
    actions = plan_import(pkg)
    by_arc = {f["path"]: f for f in pkg.files}
    result = {"written": [], "same": [], "merged": [], "skipped": [], "renamed": {}, "errors": []}
    renames = {}   # model name -> new name
    if rename_models:
        for a in actions:
            folder, name = _split(a["arc"])
            if folder == "models" and a["status"] == "conflict" and not name.endswith((".meta.json", ".check.txt")):
                renames[name] = _free_model_name(name)
        result["renamed"] = dict(renames)
    total = max(1, sum(a["size"] for a in actions))
    done = 0
    for a in actions:
        arc, f = a["arc"], by_arc[a["arc"]]
        folder, name = _split(arc)
        target = a["target"]
        model = next((m for m in renames if folder in ("models", "records") and (name == m or name.startswith(m + "."))), None)
        if model:
            target = os.path.join(os.path.dirname(target), renames[model] + name[len(model):])
            if os.path.exists(target):
                result["skipped"].append(arc)
                continue
        elif a["status"] == "same":
            result["same"].append(arc)
            continue
        elif a["status"] == "merge":
            try:
                if _merge_matches(pkg, f, target, records=folder == "records"):
                    result["merged"].append(arc)
                else:
                    result["same"].append(arc)
            except (PackageError, OSError, ValueError) as e:
                result["errors"].append(f"{arc}: {e}")
            continue
        elif a["status"] == "conflict":
            result["skipped"].append(arc)
            continue
        try:
            _copy_verified(pkg, f, target)
            if model and name == model + ".meta.json":   # the name inside the metadata follows the file
                _rename_in_meta(target, model, renames[model])
            result["written"].append(os.path.relpath(target, jobs.ROOT).replace(os.sep, "/") if target.startswith(jobs.ROOT) else target)
        except (PackageError, OSError) as e:
            result["errors"].append(f"{arc}: {e}")
        done += a["size"]
        if progress:
            progress(min(1.0, done / total))
    star = pkg.manifest.get("favorites") or {}
    for kind in ("models", "dumps"):
        names = [renames.get(n, n) for n in star.get(kind, []) if isinstance(n, str)]
        names = [n for n in names if (_exists_as_model(n) if kind == "models" else positions.exists(os.path.join(FOLDERS["data"][0](), n)))]
        if names:
            favorites.set_favorite(kind, names, True)
    if progress:
        progress(1.0)
    return result


def _merge_matches(pkg, f, target, records):
    """Adds the match entries of the package's file that this computer does not have (judged by their result file) to the existing file.
    Returns True when something was added. Only the match list changes; everything else in an existing metadata file stays as it is."""
    theirs = json.loads(pkg.zf.read(f["path"]).decode("utf-8"))
    with open(target, encoding="utf-8") as fh:
        mine = json.load(fh)
    mine_list = mine if records else mine.get("matches", [])
    their_list = theirs if records else theirs.get("matches", [])
    have = {m.get("result") for m in mine_list}
    extra = [m for m in their_list if m.get("result") not in have]
    if not extra:
        return False
    merged = mine_list + extra
    if not records:
        mine["matches"] = merged
        merged = mine
    tmp = target + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, target)
    return True


def _rename_in_meta(meta_path, old, new):
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    if meta.get("model") == old:
        meta["model"] = new
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)


def describe_versions(manifest):
    """How the package's engine and rules compare with this checkout: [(text key, args)] for the page to word (empty when equal)."""
    notes = []
    now_rules = fingerprint.current_rules_revision()
    if manifest.get("rulesRevision") != now_rules:
        notes.append(("rules", {"theirs": manifest.get("rulesRevision"), "mine": now_rules}))
    if manifest.get("engineVersion") != fingerprint.current_engine_version():
        notes.append(("engine", {"theirs": manifest.get("engineVersion"), "mine": fingerprint.current_engine_version()}))
    return notes
