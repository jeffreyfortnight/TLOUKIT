"""Skeleton Audit Engine (2026-10-31): export and verify EVERY game *-skel.pak.

For each `*-skel.pak` found in the indexed game archives:
  1. point-extract the PAK from its PSARC into a temp stage (real psarc_adapter);
  2. convert it with the real glb_export.export_paks_to_glb (ASTRA-parity path);
  3. verify the glTF bind contract world x IBM = I per joint (check_skin_bind core);
  4. record machine-readable evidence: bone count, joint roots, max/median bind
     error, rest bbox, sha256 of the staged PAK, status PASS/FAIL.

Output: JSONL, one line per skeleton. Resumable: keys already present in --out
are skipped (pass --force to redo). Designed to run for hours unattended.

Usage:
  python tools/audit_all_skeletons.py --out <file.jsonl> [--limit N] [--force]
"""
import argparse
import hashlib
import json
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]      # repo root
SRC = pathlib.Path(__file__).resolve().parents[1]       # src/
sys.path.insert(0, str(SRC / "app"))
sys.path.insert(0, str(SRC / "app" / "vendor"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import numpy as np  # noqa: E402  (after sys.path; vendored-free dep)

import psarc_adapter as PA       # noqa: E402
import glb_export as GX          # noqa: E402
import game_locator as GL        # noqa: E402
import check_skin_bind as CSB    # noqa: E402


def verify_glb(path):
    """Bind-contract stats for one skeleton GLB. Returns dict (no printing)."""
    g, blob = CSB.read_glb(path)
    parent = {}
    for i, node in enumerate(g.get("nodes") or []):
        for c in node.get("children") or []:
            parent[c] = i

    def world(i):
        m = CSB.trs_matrix(g["nodes"][i])
        while i in parent:
            i = parent[i]
            m = CSB.trs_matrix(g["nodes"][i]) @ m
        return m

    out = {"skins": 0, "bones": 0, "roots": 0,
           "bind_err_max": None, "bind_err_median": None,
           "rest_bbox": None, "orphan_joints": 0}
    worst, positions = [], []
    for skin in g.get("skins") or []:
        joints = skin["joints"]
        ibm = CSB.accessor(g, blob, skin["inverseBindMatrices"]).reshape(-1, 4, 4)
        ibm = np.transpose(ibm, (0, 2, 1))
        errs = []
        for k, j in enumerate(joints):
            w = world(j)
            errs.append(float(np.max(np.abs(w @ ibm[k] - np.eye(4)))))
            positions.append(w[:3, 3])
            worst.append(errs[-1])
        in_skin = set(joints)
        roots = sum(1 for j in joints if j not in parent or parent[j] not in in_skin)
        out["skins"] += 1
        out["bones"] += len(joints)
        out["roots"] += roots
        out["orphan_joints"] += sum(1 for j in joints
                                    if j in parent and parent[j] not in in_skin)
    if worst:
        out["bind_err_max"] = float(max(worst))
        out["bind_err_median"] = float(np.median(worst))
    if positions:
        p = np.array(positions)
        out["rest_bbox"] = [np.round(p.min(0), 3).tolist(),
                            np.round(p.max(0), 3).tolist()]
    out["pass"] = bool(out["bind_err_max"] is not None and out["bind_err_max"] < 1e-4)
    return out


def discover_skeletons():
    """All (archive_path, inner_name) pairs whose basename ends with -skel.pak."""
    root, _how = GL.detect_root("")
    if not root:
        raise SystemExit("game not found")
    archives, _mods = GL.scan_psarcs(root)
    pairs = []
    for entry in archives:
        arch = pathlib.Path(entry["path"])
        try:
            names = PA.list_names(arch)
        except Exception as ex:
            print(f"WARN: {arch.name}: {ex}")
            continue
        for n in names:
            base = str(n).replace("\\", "/").rsplit("/", 1)[-1].lower()
            if base.endswith("-skel.pak"):
                pairs.append((str(arch), n))
    return pairs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "evidence" /
                                          "audit_skeletons_full.jsonl"))
    ap.add_argument("--limit", type=int, default=0, help="0 = all")
    ap.add_argument("--force", action="store_true", help="redo already-audited keys")
    a = ap.parse_args(argv)

    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists() and not a.force:
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    done.add(json.loads(line)["key"])
                except Exception:
                    pass

    pairs = discover_skeletons()
    todo = [p for p in pairs if f"{p[0]}::{p[1]}" not in done]
    if a.limit:
        todo = todo[:a.limit]
    print(f"skeletons in game index: {len(pairs)}; "
          f"already audited: {len(done & {f'{a}::{b}' for a, b in pairs})}; to run: {len(todo)}")

    work = tempfile.mkdtemp(prefix="tloukit-skelaudit-")
    fails = 0
    try:
        for i, (arch, inner) in enumerate(todo, 1):
            key = f"{arch}::{inner}"
            base = str(inner).replace("\\", "/").rsplit("/", 1)[-1]
            row = {"key": key, "name": base, "archive": pathlib.Path(arch).name,
                   "inner": inner}
            try:
                stage = pathlib.Path(work) / "stage"
                outdir = pathlib.Path(work) / "glb"
                shutil.rmtree(stage, ignore_errors=True)
                shutil.rmtree(outdir, ignore_errors=True)
                stage.mkdir(parents=True)
                PA.extract_entries(pathlib.Path(arch), {inner}, stage / "raw")
                # extraction preserves the entry's relative folder (actor97/…)
                try:
                    rel = PA._safe_rel(inner)
                except Exception:
                    rel = base
                src = stage / "raw" / rel
                if not src.is_file():
                    hits = list((stage / "raw").rglob(base))
                    if not hits:
                        raise FileNotFoundError(f"staged file missing: {base}")
                    src = hits[0]
                row["sha256"] = hashlib.sha256(src.read_bytes()).hexdigest()
                # the converter scans the stage FLAT (like ui_main staging)
                shutil.copy2(src, stage / base)
                exp = GX.export_paks_to_glb(stage, outdir,
                                            selected_pak_names=[base],
                                            lod_policy="all")
                row["converter_skips"] = len(exp.get("skipped") or [])
                glbs = [outdir / g["file"] for g in exp.get("glbs", [])]
                skel_glbs = [g for g in glbs if "skeleton" in g.parent.name.lower()]
                if not skel_glbs:
                    raise FileNotFoundError(f"no skeleton GLB produced "
                                            f"({len(glbs)} other files)")
                stats = verify_glb(skel_glbs[0])
                row.update(stats)
                row["status"] = "PASS" if stats["pass"] else "FAIL"
            except Exception as ex:
                row["status"] = "FAIL"
                row["errors"] = [f"{type(ex).__name__}: {ex}"]
            if row["status"] == "FAIL":
                fails += 1
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            marker = "ok " if row["status"] == "PASS" else "FAIL"
            err_max = row.get("bind_err_max")
            err_txt = f"{err_max:.1e}" if isinstance(err_max, float) else "-"
            print(f"[{i}/{len(todo)}] {marker} {base:40} bones={row.get('bones', '-')} "
                  f"bind_max={err_txt}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"DONE: {len(todo)} run, {fails} FAIL, report: {out}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
