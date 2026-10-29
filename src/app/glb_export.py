"""GLB export on the PROVEN ASTRA converter (no rewritten geometry parser).
Reuses vendor/astra_convert.Pak / .Glb / skeleton rules / neutral preview materials.
Adds: per-PAK selection, LOD policy, assembly gating (complete sets only),
structured per-file results. Raises nothing for bad input: unsupported files are
reported, never silently reinterpreted, never an empty GLB passed as success.
"""
import hashlib
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "vendor"))
from vendor import astra_convert as AC  # noqa: E402  (needs numpy; bundled)

CONVERTER_REV = "astra_convert vendored 2026-10-10 (origin sha256 a84773…0192)"

def _pak_skeletons(staged: pathlib.Path, progress=None, cancel=None):
    """Parse JOINT_HIERARCHY of every staged PAK. Returns (skels, errors)."""
    skels, errors = {}, {}
    for p in sorted(staged.glob("*.pak")):
        if cancel and cancel():
            break
        try:
            sk = AC.Pak(p).skeleton()
        except Exception as ex:
            errors[p.name] = f"skeleton parse failed: {type(ex).__name__}: {ex}"
            continue
        if sk:
            skels[p.name] = sk
    return skels, errors

def _rig_signature(skel):
    """Structural identity of a parsed rig: names, parents and inverse binds.

    Two staged skeletons with the same signature *are* the same rig (the staging
    step may copy one game skeleton several times under different file names).
    Any real difference in bone order, hierarchy or bind matrices changes it.
    """
    import hashlib
    h = hashlib.sha256()
    for name in skel.get("names") or []:
        h.update(str(name).encode("utf-8", "replace"))
        h.update(b"\x00")
    parents = skel.get("parents")
    if parents is not None:
        h.update(bytes(",".join(str(int(p)) for p in parents), "ascii"))
    ibm = skel.get("ibm")
    if ibm is not None:
        try:
            h.update(ibm.astype("<f4").tobytes())
        except Exception:
            h.update(repr(ibm).encode("utf-8", "replace"))
    return h.hexdigest()


def _group_identical_rigs(names, skels):
    """[[names sharing one signature], ...] preserving input order."""
    groups, order = {}, []
    for name in names:
        sig = _rig_signature(skels.get(name) or {})
        if sig not in groups:
            groups[sig] = []
            order.append(sig)
        groups[sig].append(name)
    return [groups[sig] for sig in order]


def _preferred_rig_name(names):
    """The least-suffixed spelling of a duplicated rig ('ellie-skel.pak')."""
    return sorted(names, key=lambda n: (len(n), n.casefold()))[0]


def _resolve_skeleton(pak_name, bone_count, skels):
    """Resolve only explicit, name-related skeleton candidates with matching bone count.

    Order: embedded -> part-specific `<part>-skel.pak` -> sub-family
    `<family>-<sub>-skel.pak` -> shared character-family `<family>-skel.pak`
    (e.g. ellie-body.pak -> ellie-skel.pak) -> proven legacy Joel fallback.
    Candidate existence alone is not enough; bone count must match.
    2026-10-24 agent3: the sub-family rule covers separate character rigs such
    as ellie-14-skel.pak (833 bones), whose meshes must never pair with the
    adult ellie-skel.pak (1074 bones).
    """
    if pak_name in skels:
        return pak_name, "skeleton inside the same PAK"
    required = int(bone_count)
    mismatch = None
    stem = pathlib.Path(pak_name).stem + "-skel.pak"
    if stem in skels:
        actual = len(skels[stem].get("names", []))
        if actual == required:
            return stem, f"part-specific name rule {stem} (bone count verified)"
        mismatch = (f"part-specific skeleton {stem} has {actual} bones; mesh requires {required}")
    part_stem = pathlib.Path(pak_name).stem
    segments = part_stem.split("-")
    if len(segments) >= 2:
        sub_family = "-".join(segments[:2]) + "-skel.pak"
        if sub_family != stem and sub_family in skels:
            actual = len(skels[sub_family].get("names", []))
            if actual == required:
                return sub_family, f"sub-family name rule {sub_family} (bone count {required} verified)"
            mismatch = mismatch or (f"sub-family skeleton {sub_family} has {actual} bones; mesh requires {required}")
    family = part_stem.split("-", 1)[0]
    family_candidates = [family]
    # 2026-10-24 agent3: age-suffixed families such as ellie16/ellie14 share
    # the base character skeleton (ellie-skel.pak, 1074 bones).
    stripped = family.rstrip("0123456789")
    if stripped and stripped != family:
        family_candidates.append(stripped)
    for family_skel_name in family_candidates:
        family_skel = f"{family_skel_name}-skel.pak"
        if "-" not in part_stem or family_skel not in skels:
            continue
        actual = len(skels[family_skel].get("names", []))
        if actual == required:
            return family_skel, f"character-family name rule {family_skel} (bone count {required} verified)"
        mismatch = mismatch or (f"character-family skeleton {family_skel} has {actual} bones; mesh requires {required}")
    if (pak_name.startswith("joel-") and required == 893
            and "joel-skel.pak" in skels
            and len(skels["joel-skel.pak"].get("names", [])) == 893):
        return "joel-skel.pak", "verified Joel fallback (bone_count==893)"
    # 2026-10-27 last resort: bone count alone. A mod's "player" parts are
    # skinned to the player rig (dina-player-head.pak needs 1074 bones =
    # ellie-skel.pak) and no name rule can connect the two. Only a *unique*
    # count match is accepted; two genuinely different rigs with the same count
    # stay ambiguous and the mesh is reported instead of guessed.
    count_matches = [name for name, sk in (skels or {}).items()
                     if len(sk.get("names", [])) == required]
    if len(count_matches) == 1:
        return count_matches[0], (f"bone-count-only match {count_matches[0]} "
                                  f"({required} bones; no name rule applied)")
    if len(count_matches) > 1:
        # 2026-10-28 (user report): the staging step used to copy one game
        # skeleton once per mesh PAK (ellie-skel.pak … ellie-skel--13.pak). The
        # name rule then matched none of them and every count match looked like
        # a different rig, so the export was reported as ambiguous and skipped.
        # Duplicated *identical* rigs are not an ambiguity: same bone names,
        # same parents and same inverse-bind matrices prove one rig. Only
        # genuinely different rigs with the same bone count stay unresolved.
        unique = _group_identical_rigs(count_matches, skels)
        if len(unique) == 1:
            best = _preferred_rig_name(unique[0])
            return best, (f"bone-count match {best} ({required} bones); the stage held "
                          f"{len(unique[0])} byte-identical copies of the same rig "
                          f"({', '.join(sorted(unique[0])[:4])})")
        sample = " | ".join(", ".join(sorted(g)[:3]) for g in unique[:2])
        return None, (f"ambiguous skeleton by bone count: {len(unique)} different rigs "
                      f"with {required} bones each ({sample})")
    if mismatch:
        return None, mismatch
    cands = sorted(skels)
    return None, ("no verified skeleton association"
                  + (f"; candidates in stage: {', '.join(cands)}" if cands
                     else "; no skeleton PAK staged"))


def relevant_assemblies(staged_stems):
    """Known assembly recipes sharing at least one staged component.

    Avoid advertising unrelated character families (for example, Joel assembly
    recipes when the user exported only Ellie PAKs). Missing component reporting
    remains strict within each relevant recipe.
    """
    staged = {str(x).casefold() for x in (staged_stems or [])}
    return [(name, parts) for name, parts in AC.ASSEMBLIES.items()
            if any(str(part).casefold() in staged for part in parts)]

def export_paks_to_glb(staged_pak_dir, output_dir, *, selected_pak_names=None,
                       lod_policy="all", build_assemblies="auto",
                       preferred_assembly=None, progress=None, cancel=None):
    """Convert staged PAKs. Returns dict with glbs/skipped/assemblies/warnings.
    lod_policy: "all" (default, safe) or "lod0". build_assemblies: "auto"/"off"."""
    if lod_policy not in ("all", "lod0"):
        raise ValueError(f"unknown lod_policy: {lod_policy}")
    staged = pathlib.Path(staged_pak_dir)
    out = pathlib.Path(output_dir)
    (out / "parts").mkdir(parents=True, exist_ok=True)
    skels, skel_errors = _pak_skeletons(staged, progress, cancel)
    names = sorted(p.name for p in staged.glob("*.pak"))
    if selected_pak_names is not None:
        names = [n for n in names if n in set(selected_pak_names)]
    glbs, skipped, warnings = [], [], []
    for e in skel_errors.values():
        warnings.append(e)
    per_pak_meshes = {}  # name -> (meshes with skeleton assigned)
    total = len(names)
    for i, name in enumerate(names):
        if cancel and cancel():
            return {"glbs": glbs, "skipped": skipped, "assemblies_built": [],
                    "assemblies_skipped": [], "warnings": warnings + ["cancelled"],
                    "cancelled": True}
        if progress:
            progress(i, total, f"Parsing PAK: {name}")
        try:
            pak = AC.Pak(staged / name)
        except Exception as ex:
            skipped.append({"pak": name, "status": "Unsupported",
                            "reason": f"header parse failed: {type(ex).__name__}: {ex}"})
            continue
        try:
            meshes = pak.meshes()
        except Exception as ex:
            msg = str(ex)
            if isinstance(ex, AssertionError) and msg.strip() == "(1, 1)":
                reason = ("unsupported skin descriptor flags (version=1, unknown=1); the currently "
                          "validated ASTRA parser only accepts unknown=0. This PAK is deliberately "
                          "skipped rather than exporting potentially incorrect vertex weights.")
            else:
                reason = f"geometry decode failed: {type(ex).__name__}: {msg[:200]}"
            skipped.append({"pak": name, "status": "Unsupported", "reason": reason})
            continue
        # 2026-10-24: per-submesh decode failures no longer fail the whole PAK;
        # they surface here so partial exports stay honest about what is missing.
        for sub_name, sub_reason in getattr(pak, 'partial_skips', []):
            skipped.append({"pak": f"{name} :: {sub_name}", "status": "Unsupported submesh",
                            "reason": sub_reason})
        if not meshes and getattr(pak, 'partial_skips', None):
            # 2026-10-24 agent3: this PAK has geometry items but every submesh
            # failed to decode. A skeleton PAK in this state still exports its
            # skeleton (the old code hit an unconditional `continue` first, so
            # the skeleton branch below was dead and the PAK vanished silently).
            if name in skels:
                per_pak_meshes[name] = []
                continue
            skipped.append({"pak": name, "status": "Unsupported",
                            "reason": "no GEOMETRY_1 meshes and no skeleton; raw extract only"})
            continue
        if not meshes and name not in skels:
            # 2026-10-26 review, defect #1: a PAK with no GEOMETRY_1 *and* no
            # JOINT_HIERARCHY is a data/texture resource. The vendored ASTRA
            # export() guards its skeleton branch with `and a['skeleton']`
            # (vendor/astra_convert.py:524); this wrapper had lost that guard,
            # so the write loop called skels[name] for a key that cannot exist
            # and the whole batch died with KeyError. Report it, never crash.
            skipped.append({"pak": name, "status": "No geometry",
                            "reason": "no GEOMETRY_1 meshes and no JOINT_HIERARCHY skeleton "
                                      "in this PAK; data/texture resource, nothing to export"})
            continue
        ok, missing_skel = [], False
        for m in meshes:
            if m["weights"] is None:
                m["skeleton"] = None
                ok.append(m)
                continue
            src, why = _resolve_skeleton(name, m["bone_count"], skels)
            if src is None:
                missing_skel = why
                break
            try:
                assert len(skels[src]["names"]) == m["bone_count"]
            except AssertionError:
                missing_skel = (f"skeleton {src} has {len(skels[src]['names'])} bones, "
                                f"mesh needs {m['bone_count']}")
                break
            m["skeleton"] = src
            ok.append(m)
        if missing_skel:
            skipped.append({"pak": name, "status": "Needs skeleton", "reason": missing_skel,
                            "hint": "stage '<stem>-skel.pak' (or joel-skel.pak for Joel-893) next to the mesh PAK"})
            continue
        per_pak_meshes[name] = ok
    # write parts
    done = 0
    for name, meshes in per_pak_meshes.items():
        if cancel and cancel():
            return {"glbs": glbs, "skipped": skipped, "assemblies_built": [],
                    "assemblies_skipped": [], "warnings": warnings + ["cancelled"],
                    "cancelled": True}
        if progress:
            progress(done, len(per_pak_meshes), f"Exporting GLB: {name}")
        stem = pathlib.Path(name).stem
        if not meshes:
            # Defense in depth for the same defect: only a PAK whose skeleton
            # actually parsed may reach this branch.
            if name not in skels:
                skipped.append({"pak": name, "status": "No geometry",
                                "reason": "no GEOMETRY_1 meshes and no JOINT_HIERARCHY skeleton "
                                          "in this PAK; data/texture resource, nothing to export"})
                done += 1
                continue
            g = AC.Glb(stem)
            g.skin(name, skels[name])
            rel = f"skeletons/{stem}.glb"
            g.save(out / rel)
            glbs.append(_stat(out / rel, rel, [], name, skels))
            done += 1
            continue
        lods = sorted({m["lod"] for m in meshes})
        want = [lod for lod in ([0] if lod_policy == "lod0" else lods) if lod in lods]
        if not want:
            skipped.append({"pak": name, "status": "Unsupported",
                            "reason": f"no LOD0 in PAK (has LODs {lods}) under lod_policy=lod0"})
            done += 1
            continue
        for lod in want:
            part = [m for m in meshes if m["lod"] == lod]
            g = AC.Glb(stem)
            for m in part:
                g.mesh(m, skels)
            rel = f"parts/LOD{lod}/{stem}.glb"
            g.save(out / rel)
            glbs.append(_stat(out / rel, rel, part, name, skels, lod=lod, lods=lods))
        done += 1
    # assemblies: complete verified sets only
    built, askip = [], []
    if build_assemblies == "auto":
        staged_stems = {pathlib.Path(n).stem for n in per_pak_meshes}
        # 2026-10-28 (user report, screenshots 75/76): one preset (4 PAKs) matched
        # four recipes (Hospital, Hospital-NoBackpack, Swim, Swim-NoBackpack) and
        # every complete one was built, so the output looked like "a set of other
        # variants". When the selection came from a character preset, only that
        # preset's assembly is wanted; other complete recipes stay available for
        # a hand-picked selection.
        recipes = relevant_assemblies(staged_stems)
        if preferred_assembly:
            preferred = [(n, p) for n, p in recipes
                         if n.casefold() == str(preferred_assembly).casefold()]
            if preferred:
                recipes = preferred
        for aname, parts in recipes:
            missing = [s for s in parts if s not in staged_stems]
            if missing:
                askip.append({"assembly": aname, "status": "Skipped",
                              "reason": f"incomplete set; missing: {', '.join(missing)}"})
                continue
            meshes = [m for n in per_pak_meshes for m in per_pak_meshes[n]
                      if pathlib.Path(n).stem in parts and m.get("lod") == 0]
            if not meshes:
                askip.append({"assembly": aname, "status": "Skipped",
                              "reason": "no LOD0 meshes in complete set"})
                continue
            g = AC.Glb(aname)
            for m in meshes:
                g.mesh(m, skels)
            rel = f"models/{aname}.glb"
            g.save(out / rel)
            built.append({"file": rel, "assembly": aname, "meshes": len(meshes),
                          "vertices": sum(len(m["positions"]) for m in meshes),
                          "triangles": sum(len(m["triangles"]) for m in meshes),
                          "components": sorted(parts)})
    return {"glbs": glbs, "skipped": skipped, "assemblies_built": built,
            "assemblies_skipped": askip, "warnings": warnings, "cancelled": False}

def _stat(path, rel, meshes, source_pak, skels, lod=None, lods=None):
    import numpy as _np
    max_inf, uv_layers, bones = 0, [], 0
    for m in meshes:
        if m["weights"] is not None:
            max_inf = max(max_inf, int(m["weights"].shape[1]))
            bones = max(bones, len(skels[m["skeleton"]]["names"]))
        uv_layers = sorted(set(uv_layers) | set(m["uvs"]))
    return {"file": rel, "source_pak": source_pak,
            "meshes": len(meshes),
            "vertices": sum(len(m["positions"]) for m in meshes),
            "triangles": sum(len(m["triangles"]) for m in meshes),
            "uv_layers": uv_layers, "lod": lod, "lods": lods,
            "max_influences": max_inf, "bones": bones,
            "bytes": pathlib.Path(path).stat().st_size,
            "preview_material_note": "neutral preview material; game shaders/textures NOT converted (M4)"}
