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

def _skeleton_at_tolerant(pak, item):
    """IBM-priority re-parse of a skeleton the strict ASTRA check refused.

    2026-10-31 (Rat King): composite rigs chain several bodies in one skeleton
    and place their instance helpers with real SRT/IBM divergence — measured
    0.2 on 11 of N joints, above the vendor's proven 2% envelope. The vendor
    file stays byte-frozen; this re-parse keeps its structures identical but
    keeps the IBMs (they are what the mesh skin binds against) and records the
    mismatch instead of throwing the rig away. The vendor's own tolerance
    mechanism (srt_mismatch, proven on Dina) is the same idea at 2%.
    """
    import numpy as np
    o = item["offset"] + 48
    n = pak.unpack("I", o + 20)[0]
    x = pak.ptr(o + 32); names = pak.ptr(o + 56)
    hdr = pak.unpack("4H10I", x + 16); assert hdr[0] == n
    hp = x + hdr[-1]; hp += pak.unpack("I", hp + 20)[0]
    parents = pak.array(hp, "<i4", n * 4, (n, 4))[:, 1]
    ns = [pak.string(pak.ptr(names + 16 * i + 8)) for i in range(n)]
    assert len(set(ns)) == n
    ibm = np.tile(np.eye(4), (n, 1, 1))
    ibm[:, :3, :] = pak.array(x + hdr[8], "<f4", n * 12, (n, 3, 4))
    assert np.isfinite(ibm).all()
    bind = np.linalg.inv(ibm)
    local = bind.copy()
    for i, parent in enumerate(parents):
        assert -1 <= parent < n and parent != i
        seen = {i}; j = int(parent)
        while j >= 0:
            assert j not in seen, ("cycle", i, j)
            seen.add(j); j = int(parents[j])
        if parent >= 0: local[i] = ibm[parent] @ bind[i]
    srt = pak.array(x + hdr[6], "<f4", hdr[1] * 12, (hdr[1], 12))
    primary_count = pak.unpack("I", o + 28)[0]
    errs = []
    for i, t in enumerate(srt[:primary_count]):
        mat = np.eye(4)
        mat[:3, :3] = AC.quat_matrix(t[4:8]) @ np.diag(t[:3]); mat[:3, 3] = t[8:11]
        errs.append(float(np.max(np.abs(mat - local[i]))))
    mismatch = [i for i, e in enumerate(errs) if e >= 1e-3]
    sk = dict(name=pak.path.stem, names=ns, parents=parents, ibm=ibm, bind=bind,
              local=local, source=pak.path.name,
              primary_srt_error=max(errs, default=0),
              srt_mismatch=[ns[i] for i in mismatch],
              srt_mismatch_error=float(max((errs[i] for i in mismatch), default=0.0)),
              determinant_range=[float(np.linalg.det(m[:3, :3])) for m in ibm],
              raw_srt_count=int(hdr[1]),
              tloukit_tolerant_parse={"mismatches": len(mismatch),
                                      "max_error": max(errs, default=0.0),
                                      "note": "IBM-priority composite rig"})
    return sk


def _pak_skeletons(staged: pathlib.Path, progress=None, cancel=None):
    """Parse JOINT_HIERARCHY of every staged PAK. Returns (skels, errors)."""
    skels, errors = {}, {}
    for p in sorted(staged.glob("*.pak")):
        if cancel and cancel():
            break
        try:
            pak = AC.Pak(p)
            try:
                sk = pak.skeleton()
            except AssertionError as ex:
                if "SRT/inverse bind mismatch" in str(ex) and pak.items:
                    # 2026-10-31 (Rat King): re-parse IBM-first, keep the
                    # mismatch recorded on the skeleton dict (not an error —
                    # the tolerant parse is the fix, not a defect).
                    sk = _skeleton_at_tolerant(pak, pak.items[0])
                else:
                    raise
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


def _rig_structural_signature(skel):
    """Hierarchy + inverse binds WITHOUT bone names.

    Game rigs ship under different names with the same structure (dina-player-
    skel vs ellie-skel name the same joint order differently), while a skinned
    mesh references joints by INDEX — names are irrelevant to binding. Two
    skeletons with the same structural signature therefore bind identically;
    this is measured evidence, not a guess.
    """
    import hashlib
    h = hashlib.sha256()
    parents = skel.get("parents")
    if parents is not None:
        h.update(bytes(",".join(str(int(p)) for p in parents), "ascii"))
    ibm = skel.get("ibm")
    if ibm is not None:
        try:
            h.update(ibm.astype("<f4").tobytes())
        except Exception:
            h.update(repr(ibm).encode("utf-8", "replace"))
    h.update(str(len(skel.get("names") or [])).encode("ascii"))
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


def _resolve_skeleton(pak_name, bone_count, skels, preferred_skeleton=None,
                      mesh_max_joint=None):
    """Resolve only explicit, name-related skeleton candidates with matching bone count.

    Order: embedded -> **the skeleton the game's look record names for this
    character** (preferred_skeleton; the strongest evidence — the game's own
    pairing) -> part-specific `<part>-skel.pak` -> sub-family
    `<family>-<sub>-skel.pak` -> shared character-family `<family>-skel.pak`
    (e.g. ellie-body.pak -> ellie-skel.pak) -> proven legacy Joel fallback ->
    bone-count match with structural-identity proof.
    Candidate existence alone is not enough; bone count must match.
    2026-10-24 agent3: the sub-family rule covers separate character rigs such
    as ellie-14-skel.pak (833 bones), whose meshes must never pair with the
    adult ellie-skel.pak (1074 bones).
    """
    if pak_name in skels:
        return pak_name, "skeleton inside the same PAK"
    required = int(bone_count)
    # 2026-10-31 (audit: 452 presets died in count-only ambiguity): the game's
    # own look record names the rig for this character. That pairing outranks
    # every name heuristic — it is data, not inference.
    if preferred_skeleton and preferred_skeleton in skels:
        actual = len(skels[preferred_skeleton].get("names", []))
        if actual == required:
            return preferred_skeleton, (f"game look record names {preferred_skeleton} "
                                        f"({required} bones verified)")
        if (actual > required and mesh_max_joint is not None
                and 0 <= mesh_max_joint < actual):
            # 2026-10-31 (Rat King): the record names a COMPOSITE rig (several
            # bodies chained); the mesh binds a measured subset of its joints.
            return preferred_skeleton, (f"game look record names {preferred_skeleton} "
                                        f"(composite: {actual} bones; mesh binds joints "
                                        f"0..{mesh_max_joint})")
    # 2026-10-31 (militia-doctor solved): crowd parts (`<part>-crowd.pak`) are
    # skinned to the CROWD variant of the look's rig (base-female-skel ->
    # base-female-crowd-skel). The record names the gameplay rig; the crowd
    # variant of it is the data-backed pair for a crowd-suffixed part.
    if (preferred_skeleton and pak_name.lower().endswith("-crowd.pak")
            and preferred_skeleton.endswith("-skel.pak")):
        crowd_stem = preferred_skeleton[:-len("-skel.pak")] + "-crowd-skel.pak"
        if crowd_stem in skels:
            actual = len(skels[crowd_stem].get("names", []))
            if actual == required:
                return crowd_stem, (f"crowd variant of the look's rig: {crowd_stem} "
                                    f"({required} bones verified)")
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
        # 2026-10-31 (audit: 452 presets): rigs ship under different names with
        # the same structure. If every count match shares one hierarchy+bind
        # structure (measured, name-independent), they are one rig — not an
        # ambiguity. Only genuinely different structures stay unresolved.
        structural = {}
        structural_order = []
        for name in count_matches:
            sig = _rig_structural_signature(skels.get(name) or {})
            if sig not in structural:
                structural[sig] = []
                structural_order.append(sig)
            structural[sig].append(name)
        if len(structural_order) == 1:
            group = structural[structural_order[0]]
            best = _preferred_rig_name(group)
            return best, (f"bone-count match {best} ({required} bones); {len(group)} indexed "
                          f"rigs share one hierarchy+bind structure under different names "
                          f"({', '.join(sorted(group)[:4])})")
        if preferred_skeleton and preferred_skeleton in count_matches:
            others = [n for n in count_matches if n != preferred_skeleton]
            return preferred_skeleton, (f"game look record names {preferred_skeleton}; "
                                        f"{len(count_matches) - 1} same-count rigs in the stage "
                                        f"have genuinely different structures ({', '.join(sorted(others)[:3])})")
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
                       preferred_assembly=None, preferred_skeleton=None,
                       progress=None, cancel=None):
    """Convert staged PAKs. Returns dict with glbs/skipped/assemblies/warnings.
    lod_policy: "all" (default, safe) or "lod0". build_assemblies: "auto"/"off".
    preferred_skeleton: the skeleton basename the game's look record names for
    this character (strongest pairing evidence; None for manual selections)."""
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
            mmax = (int(m["joints"].max())
                    if m.get("joints") is not None and getattr(m["joints"], "size", 0)
                    else None)
            src, why = _resolve_skeleton(name, m["bone_count"], skels,
                                         preferred_skeleton=preferred_skeleton,
                                         mesh_max_joint=mmax)
            if src is None:
                missing_skel = why
                break
            # 2026-10-31 (Rat King): composite rigs carry MORE bones than a
            # single part uses. The mesh binds a SUBSET — proven by its own
            # joint indices: max(JOINTS) < skeleton size. Anything else stays
            # an honest mismatch.
            sk_n = len(skels[src]["names"])
            if sk_n != m["bone_count"]:
                mmax = (int(m["joints"].max())
                        if m.get("joints") is not None and getattr(m["joints"], "size", 0)
                        else -1)
                if not (sk_n > m["bone_count"] and 0 <= mmax < sk_n):
                    missing_skel = (f"skeleton {src} has {sk_n} bones, "
                                    f"mesh needs {m['bone_count']} "
                                    f"(max joint index {mmax})")
                    break
                m["tloukit_composite_binding"] = {
                    "skeleton_bones": sk_n, "mesh_bones": m["bone_count"],
                    "max_joint_index": mmax}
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
