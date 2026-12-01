"""Management page 匯入／匯出 (id transfer): pack models (and, when asked, their training data) into one zip, and import such a zip on another computer.

The logic is in ml/transfer.py (no Streamlit); this page only draws it."""

import os
import shutil
import tempfile

import streamlit as st
import pandas as pd

import favorites
import fingerprint
import positions
import transfer

from mlui.text import (  # noqa: F401
    t,
)
from mlui.common import (  # noqa: F401
    ROOT,
    absolute,
    best_vs_default,
    card,
    delete_gen,
    fav_dim,
    fav_names,
    filter_bar,
    grid,
    kind_text,
    list_dumps,
    model_files,
    model_meta,
    place_of,
)

DOWNLOAD_LIMIT = 500 * 1024 * 1024    # a package up to this size is offered as a browser download; a bigger one is saved to a folder (the download button holds the file in memory)


def mb(n):
    """A size for people: KB below 1 MB, MB below 1 GB, else GB."""
    return f"{n / 1e3:,.0f} KB" if n < 1e6 else f"{n / 1e6:,.1f} MB" if n < 1e9 else f"{n / 1e9:,.2f} GB"


# ---------------------------------------------------------------- export

def model_rows(paths):
    """The model list of the export card: name (★ in front of a favorite), place, kind, players, win rate vs the original MCTS."""
    rows = []
    for p in paths:
        meta = model_meta(p)
        best = best_vs_default(meta) if meta else None
        rows.append({t("mlist.col.model"): fav_names("models", [p])[0], t("mlist.col.place"): "git" if place_of(p) == "official" else "local",
                     t("mlist.col.kind"): kind_text().get((meta or {}).get("kind"), "—"), t("mlist.col.players"): str((meta or {}).get("players", "—")),
                     t("mlist.col.rules"): fingerprint.rules_name(meta.get("rulesRevision", 1)) if meta else "",
                     t("mlist.col.best"): f"{best['winShare']:.1%}" if best else "—"})
    return pd.DataFrame(rows)


def used_dumps(paths):
    """The training data files (logical paths, on this computer) that these models were trained on."""
    out = []
    for p in paths:
        for d in (model_meta(p) or {}).get("data", []):
            logical = d.get("path", "")
            full = logical if os.path.isabs(logical) else os.path.join(ROOT, logical)
            if positions.exists(full) and full not in out:
                out.append(full)
    return out


def drop_package():
    """Forgets the export package of this session and removes its temporary folder."""
    pkg = st.session_state.pop("tr-pkg", None)
    if pkg:
        shutil.rmtree(os.path.dirname(pkg["path"]), ignore_errors=True)


def export_card():
    paths = model_files()
    with card("tr-export", t("tr.exp.card"), t("tr.exp.sub")):
        if not paths:
            st.caption(t("mlist.none"))
            return
        favorites.prune("models", paths)
        table = model_rows(paths)
        col = lambda key: t(f"mlist.col.{key}")  # noqa: E731
        rules_opts = sorted({r for r in table[col("rules")] if r})
        places, kinds, players, rules, fav = filter_bar("tr-exp", [
            (t("mlist.place"), ["git", "local"], "tr-exp-place", None), (t("mlist.kind"), ["LightGBM", "MLP"], "tr-exp-kind", None),
            (t("mlist.players"), ["3", "4"], "tr-exp-players", lambda n: t("match.players_n", n=n)),
            (t("mlist.rules"), rules_opts, "tr-exp-rules", None), fav_dim("tr-exp-fav")])
        starred = favorites.names("models")
        keep = pd.Series(True, index=table.index)
        for dim, name in ((places, "place"), (kinds, "kind"), (players, "players")):
            if dim:
                keep &= table[col(name)].isin(dim)
        if rules:
            keep &= table[col("rules")].isin(rules)
        if fav:
            keep &= pd.Series([os.path.basename(p) in starred for p in paths], index=table.index)
        shown = [p for p, k in zip(paths, keep) if k]
        if not shown:
            st.caption(t("mlist.none"))
            return
        picked = grid(table[keep], hide_index=True, width="stretch", on_select="rerun", selection_mode="multi-row",
                      key=f"tr-exp-models-{delete_gen()}-{'.'.join(places + kinds + players + rules + fav)}")
        chosen = [shown[i] for i in picked.selection.rows]
        c1, c2, c3 = st.columns(3)
        results = c1.checkbox(t("tr.exp.results"), value=True, key="tr-opt-results", help=t("tr.exp.results_help"))
        configs = c2.checkbox(t("tr.exp.configs"), value=True, key="tr-opt-configs", help=t("tr.exp.configs_help"))
        star = c3.checkbox(t("tr.exp.star"), value=True, key="tr-opt-star")
        official = st.checkbox(t("tr.exp.official"), value=False, key="tr-opt-official", help=t("tr.exp.official_help"))
        dumps = []
        if st.checkbox(t("tr.exp.data"), value=False, key="tr-opt-data", help=t("tr.exp.data_help")):
            good = [d for d in list_dumps() if "error" not in d and not d.get("writing")]
            names = {os.path.basename(d["path"]): d for d in good}
            default = [os.path.basename(p) for p in used_dumps(chosen) if os.path.basename(p) in names]
            pick = st.multiselect(t("tr.exp.data_pick"), list(names), default=default, key=f"tr-opt-data-pick-{'.'.join(os.path.basename(c) for c in chosen)}",
                                  format_func=lambda n: f"{fav_names('dumps', [n])[0]}（{names[n]['大小 MB']:g} MB）")
            dumps = [absolute(names[n]["path"]) for n in pick]
        plan = transfer.plan_export(chosen, dumps, official_files=official, results=results, configs=configs, star=star) if (chosen or dumps) else None
        if plan:
            st.caption(t("tr.exp.plan", n=len(plan["items"]), size=mb(plan["bytes"])))
        problems = [] if chosen else [t("tr.exp.p.none")]
        if chosen and plan and not plan["items"]:
            problems.append(t("tr.exp.p.empty"))
        pkg = st.session_state.get("tr-pkg")
        if pkg and not os.path.exists(pkg["path"]):
            st.session_state.pop("tr-pkg", None)
            pkg = None
        top_l, top_r = st.columns([1, 1])
        build = top_l.button(t("tr.exp.build"), type="primary", key="tr-build", disabled=bool(problems), help=" ".join(problems) or None)
        if pkg and top_r.button(t("tr.exp.drop"), key="tr-drop"):
            drop_package()
            st.rerun()
        if build:
            drop_package()
            folder = tempfile.mkdtemp(prefix="pr-ml-export-")
            name = f"pr-ml-export-{pd.Timestamp.now().strftime('%Y%m%d-%H%M')}.zip"
            bar = st.progress(0.0, text=t("tr.exp.building"))
            path = os.path.join(folder, name)
            transfer.build_package(plan, path, progress=lambda f: bar.progress(f, text=t("tr.exp.building")))
            bar.empty()
            st.session_state["tr-pkg"] = {"path": path, "name": name, "size": os.path.getsize(path), "files": len(plan["items"])}
            st.rerun()                                      # redraw so the discard button (top right) appears
        if pkg:
            st.success(t("tr.exp.ready", name=pkg["name"], n=pkg["files"], size=mb(pkg["size"])))
            d1, d2 = st.columns(2)
            with d1.container(border=True, key="tr-box-download"):
                st.markdown(f"**{t('tr.exp.dl_title')}**")
                if pkg["size"] <= DOWNLOAD_LIMIT:
                    st.caption(t("tr.exp.dl_sub"))
                    with open(pkg["path"], "rb") as f:
                        st.download_button(t("tr.exp.download"), f, file_name=pkg["name"], mime="application/zip", key="tr-download", icon=":material/download:", width="stretch")
                else:
                    st.caption(t("tr.exp.too_big", limit=mb(DOWNLOAD_LIMIT)))
            with d2.container(border=True, key="tr-box-save"):
                st.markdown(f"**{t('tr.exp.save_to')}**")
                st.caption(t("tr.exp.save_sub"))
                c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
                save_to = c1.text_input(t("tr.exp.save_to"), key="tr-save-to", placeholder=t("tr.exp.save_ph"), label_visibility="collapsed")
                if c2.button(t("tr.exp.save"), key="tr-save", type="primary", disabled=not save_to.strip()):
                    target_dir = os.path.expanduser(save_to.strip().strip('"'))
                    target = os.path.join(target_dir, pkg["name"])
                    if not os.path.isdir(target_dir):
                        st.error(t("tr.exp.p.folder", folder=target_dir))
                    elif os.path.exists(target):
                        st.error(t("tr.exp.p.exists", name=pkg["name"]))
                    else:
                        shutil.copyfile(pkg["path"], target)
                        st.toast(t("tr.exp.saved", path=target))


# ---------------------------------------------------------------- import

STATUS = {"new": "tr.imp.s.new", "same": "tr.imp.s.same", "conflict": "tr.imp.s.conflict", "merge": "tr.imp.s.merge"}


def import_card():
    with card("tr-import", t("tr.imp.card"), t("tr.imp.sub")):
        left, right = st.columns(2)
        with left.container(border=True, key="tr-box-upload"):
            st.markdown(f"**{t('tr.imp.upload_title')}**")
            file = st.file_uploader(t("tr.imp.upload"), type=["zip"], key="tr-imp-upload", help=t("tr.imp.upload_help"), label_visibility="collapsed")
        with right.container(border=True, key="tr-box-path"):
            st.markdown(f"**{t('tr.imp.path_title')}**")
            st.caption(t("tr.imp.path"))
            c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
            typed = c1.text_input(t("tr.imp.path"), key="tr-imp-path", placeholder=t("tr.imp.path_ph"), label_visibility="collapsed").strip().strip('"')
            if c2.button(t("tr.imp.open"), key="tr-imp-open", type="primary", disabled=not typed):
                st.session_state["tr-imp-opened"] = typed
        path = None
        if file is None:
            path = st.session_state.get("tr-imp-opened")
            if not path:
                return
            path = os.path.expanduser(path)
            if not os.path.isfile(path):
                st.error(t("tr.imp.p.nofile", path=path))
                return
        try:
            pkg = transfer.Package(file if file is not None else path)
        except transfer.PackageError as e:
            st.error(t("tr.imp.p.bad", error=e))
            return
        with pkg:
            m = pkg.manifest
            st.caption(t("tr.imp.info", created=m.get("created", "—"), engine=m.get("engineVersion", "—"), rules=m.get("rulesRevision", "—"), n=len(pkg.files)))
            for kind, args in transfer.describe_versions(m):
                st.warning(t(f"tr.imp.v.{kind}", **args))
            actions = transfer.plan_import(pkg)
            frame = pd.DataFrame({t("tr.imp.col.file"): [a["arc"] for a in actions], t("tr.imp.col.status"): [t(STATUS[a["status"]]) for a in actions],
                                  t("tr.imp.col.size"): [mb(a["size"]) for a in actions]})
            grid(frame, hide_index=True, width="stretch")
            counts = {k: sum(1 for a in actions if a["status"] == k) for k in STATUS}
            st.caption(t("tr.imp.counts", **counts))
            conflicts = counts["conflict"]
            rename = False
            if conflicts:
                rename = st.checkbox(t("tr.imp.rename"), value=False, key="tr-imp-rename", help=t("tr.imp.rename_help"))
                st.caption(t("tr.imp.conflict_note"))
            delete_source = False
            if path:
                delete_source = st.checkbox(t("tr.imp.delete_source"), value=False, key="tr-imp-delete")
            nothing = counts["new"] + counts["merge"] == 0 and not (rename and conflicts)
            label = t("tr.imp.go_delete") if delete_source else t("tr.imp.go")
            if st.button(label, type="primary", key="tr-import-go", disabled=nothing, help=t("tr.imp.nothing") if nothing else None):
                bar = st.progress(0.0, text=t("tr.imp.running"))
                result = transfer.apply_import(pkg, rename_models=rename, progress=lambda f: bar.progress(f, text=t("tr.imp.running")))
                bar.empty()
                st.session_state["tr-imp-result"] = result
                st.cache_data.clear()
                st.session_state["del-gen"] = delete_gen() + 1
                pkg.close()
                if delete_source and not result["errors"]:
                    try:
                        os.remove(path)
                        result["deleted_source"] = path
                    except OSError as e:
                        result["delete_error"] = str(e)
                st.session_state.pop("tr-imp-path", None)
                st.session_state.pop("tr-imp-opened", None)
                st.session_state.pop("tr-imp-upload", None)
                st.rerun()


def result_notice():
    result = st.session_state.pop("tr-imp-result", None)
    if not result:
        return
    st.success(t("tr.imp.done", written=len(result["written"]), same=len(result["same"]), merged=len(result["merged"]), skipped=len(result["skipped"])))
    if result["renamed"]:
        st.info(t("tr.imp.renamed", list=t("common.list").join(f"`{a}` → `{b}`" for a, b in result["renamed"].items())))
    if result["skipped"]:
        st.warning(t("tr.imp.skipped", list=t("common.list").join(f"`{a}`" for a in result["skipped"][:10]) + ("…" if len(result["skipped"]) > 10 else "")))
    for e in result["errors"]:
        st.error(e)
    if result.get("deleted_source"):
        st.caption(t("tr.imp.deleted", path=result["deleted_source"]))
    if result.get("delete_error"):
        st.warning(t("tr.imp.delete_failed", error=result["delete_error"]))


def transfer_page():
    result_notice()
    export_card()
    import_card()
