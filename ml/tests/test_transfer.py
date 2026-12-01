"""Export / import packages (ml/transfer.py): two isolated "computers" A and B, each with its own workspace and results folder."""
import io
import json
import os
import zipfile

import pytest

import favorites
import jobs
import modelmeta
import positions
import train_lgbm
import transfer


class Computer:
    """One machine: its own official models folder, local workspace and results folder (the modules read these at call time)."""

    def __init__(self, root, monkeypatch):
        self.root = root
        self.mp = monkeypatch
        (root / "official").mkdir(parents=True)
        self.official = str(root / "official")
        self.local = str(root / "local")
        self.results = str(root / "results")
        os.makedirs(os.path.join(self.results, "ml"))

    def use(self):
        self.mp.setattr(modelmeta, "OFFICIAL_MODELS", self.official)
        self.mp.setattr(modelmeta, "LOCAL_DIR", self.local)
        self.mp.setenv("PR_RESULTS_DIR", self.results)
        os.makedirs(modelmeta.local_models_dir(), exist_ok=True)
        return self

    def match_result(self, name="r1", win=0.6, model="m.txt"):
        path = os.path.join(self.results, "ml", name + ".json")
        result = {"status": "completed", "config": {"name": name, "players": 4, "games": 24, "seed": 7, "seatOrder": "Balanced", "seats": [
            {"id": "A", "strategy": "mcts", "params": {"simulations": 300, "valueModel": f"ml/local/models/{model}"}},
            {"id": "B", "strategy": "mcts", "params": {"simulations": 300}}]},
            "summary": [{"seatId": "A", "games": 24, "winShare": win, "avgScore": 45.0}, {"seatId": "B", "games": 24, "winShare": 1 - win, "avgScore": 40.0}]}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f)
        return path


@pytest.fixture
def pair(tmp_path, monkeypatch):
    a = Computer(tmp_path / "A", monkeypatch)
    b = Computer(tmp_path / "B", monkeypatch)
    return a, b


def make_model(computer, dump, name="m.txt"):
    computer.use()
    out = os.path.join(modelmeta.local_models_dir(), name)
    train_lgbm.train([dump], out, log=lambda *_: None, rounds=5, leaves=4, min_leaf=5, threads=1)
    return out


def export(computer, models, dumps=(), **opts):
    computer.use()
    plan = transfer.plan_export(models, dumps, **opts)
    path = os.path.join(computer.root, "pkg.zip")
    transfer.build_package(plan, path)
    return path, plan


def test_a_model_and_its_matches_move_to_another_computer(pair, dump):
    a, b = pair
    model = make_model(a, dump("a.bin", games=40))
    modelmeta.add_match(model, a.match_result())
    favorites.set_favorite("models", ["m.txt"], True)
    pkg_path, plan = export(a, [model])
    assert sorted(i["arc"] for i in plan["items"]) == ["models/m.txt", "models/m.txt.check.txt", "models/m.txt.meta.json", "results/r1.json"]
    assert not any(i["arc"].startswith("data/") for i in plan["items"])            # no training data unless asked for
    b.use()
    with transfer.Package(pkg_path) as pkg:
        assert {x["status"] for x in transfer.plan_import(pkg)} == {"new"}
        result = transfer.apply_import(pkg)
    assert not result["errors"] and not result["skipped"] and len(result["written"]) == 4
    imported = os.path.join(modelmeta.local_models_dir(), "m.txt")
    assert os.path.exists(imported) and os.path.exists(os.path.join(b.results, "ml", "r1.json"))
    assert modelmeta.read(imported)["matches"][0]["winShare"] == 0.6
    assert favorites.is_favorite("models", "m.txt")                                # the star came along
    with transfer.Package(pkg_path) as pkg:                                        # importing again: everything is already here
        again = transfer.apply_import(pkg)
    assert not again["written"] and len(again["same"]) == 4


def test_training_data_comes_along_only_when_asked_and_stays_compressed(pair, dump):
    a, b = pair
    a.use()
    raw = dump("d.bin", games=30)
    positions.compress(raw)
    model = make_model(a, raw)
    pkg_path, plan = export(a, [model], dumps=[raw])
    arcs = {i["arc"]: i for i in plan["items"]}
    assert "data/d.bin.gz" in arcs and "data/d.bin.json" in arcs
    with zipfile.ZipFile(pkg_path) as z:
        assert z.getinfo("data/d.bin.gz").compress_type == zipfile.ZIP_STORED     # already compressed: not compressed again
        assert z.getinfo("models/m.txt").compress_type == zipfile.ZIP_DEFLATED
    b.use()
    with transfer.Package(pkg_path) as pkg:
        transfer.apply_import(pkg)
    target = os.path.join(b.results, "ml", "d.bin")
    assert positions.exists(target) and positions.is_compressed(target)
    assert positions.load([target])[0].shape[0] == 30 * 5 * 4                      # readable by its logical name


def test_conflicts_are_never_overwritten_and_a_model_can_come_in_under_a_new_name(pair, dump):
    a, b = pair
    model_a = make_model(a, dump("a.bin", games=40))
    pkg_path, _ = export(a, [model_a])
    model_b = make_model(b, dump("b.bin", games=40, seed=3))                       # another model with the same name on B
    before = open(model_b, "rb").read()
    with transfer.Package(pkg_path) as pkg:
        assert {x["status"] for x in transfer.plan_import(pkg)} == {"conflict"}
        skipped = transfer.apply_import(pkg)
    assert len(skipped["skipped"]) == 3 and not skipped["written"] and open(model_b, "rb").read() == before
    with transfer.Package(pkg_path) as pkg:
        renamed = transfer.apply_import(pkg, rename_models=True)
    assert renamed["renamed"] == {"m.txt": "m-import.txt"} and not renamed["errors"]
    new = os.path.join(modelmeta.local_models_dir(), "m-import.txt")
    assert os.path.exists(new) and os.path.exists(new + ".meta.json") and open(model_b, "rb").read() == before
    assert modelmeta.read(new)["model"] == "m-import.txt"                          # the name inside the metadata follows


def test_matches_recorded_on_both_computers_are_merged_for_the_same_model(pair, dump):
    a, b = pair
    data = dump("a.bin", games=40)
    model_a = make_model(a, data)
    pkg0, _ = export(a, [model_a])                                                  # B gets the model first
    b.use()
    with transfer.Package(pkg0) as pkg:
        transfer.apply_import(pkg)
    a.use()
    modelmeta.add_match(model_a, a.match_result("on-a", 0.7))                       # then each computer plays one more match
    b.use()
    modelmeta.add_match(os.path.join(modelmeta.local_models_dir(), "m.txt"), b.match_result("on-b", 0.5))
    pkg1, _ = export(a, [model_a])
    b.use()
    with transfer.Package(pkg1) as pkg:
        assert "merge" in {x["status"] for x in transfer.plan_import(pkg)}
        result = transfer.apply_import(pkg)
    assert not result["errors"] and result["merged"]
    wins = sorted(m["winShare"] for m in modelmeta.read(os.path.join(modelmeta.local_models_dir(), "m.txt"))["matches"])
    assert wins == [0.5, 0.7]                                                       # both computers' matches are in the list now


def test_an_official_model_only_brings_its_match_records(pair, dump):
    a, b = pair
    a.use()
    official = os.path.join(a.official, "o.txt")
    train_lgbm.train([dump("a.bin", games=40)], official, log=lambda *_: None, rounds=5, leaves=4, min_leaf=5, threads=1)
    modelmeta.add_match(official, a.match_result("ro", 0.65, model="o.txt"))
    _, plan = export(a, [official])
    assert sorted(i["arc"] for i in plan["items"]) == ["records/o.txt.matches.json", "results/ro.json"]     # the model itself is in git
    _, with_files = export(a, [official], official_files=True)
    assert "models/o.txt" in {i["arc"] for i in with_files["items"]}
    # on B the official model exists too (pulled): the records are added to it, as local records
    b.use()
    train_lgbm.train([dump("b.bin", games=40)], os.path.join(b.official, "o.txt"), log=lambda *_: None, rounds=5, leaves=4, min_leaf=5, threads=1)
    with transfer.Package(os.path.join(a.root, "pkg.zip")) as pkg:
        result = transfer.apply_import(pkg)
    assert not result["errors"]
    assert modelmeta.read(os.path.join(b.official, "o.txt"))["matches"][0]["winShare"] == 0.65


def test_a_package_cannot_write_outside_the_known_folders(tmp_path, pair):
    a, _ = pair
    a.use()

    def package(files, extra=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            entries = []
            for arc, data in files.items():
                z.writestr(arc, data)
                import hashlib
                entries.append({"path": arc, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            z.writestr("manifest.json", json.dumps({"format": transfer.FORMAT, "formatVersion": transfer.FORMAT_VERSION, "files": entries, **(extra or {})}))
        buf.seek(0)
        return buf
    for bad in ("../evil.json", "models/../../evil.txt", "/abs/x.txt", "models/sub/x.txt", "other/x.txt", "models/x.exe", "models/.hidden.txt", "results/a\\b.json"):
        with pytest.raises(transfer.PackageError):
            transfer.Package(package({bad: b"x"}))
    with pytest.raises(transfer.PackageError, match="not an ML export package"):
        transfer.Package(io.BytesIO(b"this is not a zip"))
    with pytest.raises(transfer.PackageError, match="format version"):
        transfer.Package(package({}, {"formatVersion": 99}))


def test_a_damaged_file_in_the_package_is_not_imported(pair, dump):
    a, b = pair
    model = make_model(a, dump("a.bin", games=40))
    pkg_path, _ = export(a, [model])
    with zipfile.ZipFile(pkg_path) as z, zipfile.ZipFile(pkg_path + ".bad", "w") as bad:
        for info in z.infolist():
            data = z.read(info.filename)
            if info.filename == "models/m.txt.check.txt":
                data = data + b"tampered"                                           # the manifest still has the old size and hash
            bad.writestr(info.filename, data)
    b.use()
    with transfer.Package(pkg_path + ".bad") as pkg:
        result = transfer.apply_import(pkg)
    assert any("damaged" in e for e in result["errors"])
    folder = modelmeta.local_models_dir()
    assert not os.path.exists(os.path.join(folder, "m.txt.check.txt")) and not [n for n in os.listdir(folder) if n.endswith(".part")]


def test_version_differences_are_reported(pair, dump):
    a, _ = pair
    model = make_model(a, dump("a.bin", games=40))
    pkg_path, _ = export(a, [model])
    with transfer.Package(pkg_path) as pkg:
        assert transfer.describe_versions(pkg.manifest) == []
        pkg.manifest["rulesRevision"] = 1
        assert [k for k, _ in transfer.describe_versions(pkg.manifest)] == ["rules"]
