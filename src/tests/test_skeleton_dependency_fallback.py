"""Focused safety tests for late skeleton-dependency resolution.

The tests use fake TOCs/PAK counts to exercise dependency selection without
requiring the game installation. The real PAK/GLB regression bundle remains an
external integration test executed on the user's Windows environment.
"""
import ast
import pathlib
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

import skeleton_candidates as SC  # noqa: E402


def _load_resolver_methods():
    """Compile the real resolver methods without importing the Qt window."""
    source = APP / "ui_main.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    main_class = next(node for node in tree.body
                      if isinstance(node, ast.ClassDef) and node.name == "Main")
    wanted = {"_resolve_mod_skeletons", "_resolve_game_skeleton_dependencies"}
    methods = [node for node in main_class.body
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and node.name in wanted]
    assert {node.name for node in methods} == wanted
    wrapper = ast.Module(body=[ast.ClassDef(name="_ResolverMethods", bases=[], keywords=[],
                                            body=methods, decorator_list=[])], type_ignores=[])
    ast.fix_missing_locations(wrapper)
    namespace = {"pathlib": pathlib, "SC": SC}
    exec(compile(wrapper, str(source), "exec"), namespace)
    return namespace["_ResolverMethods"]


ResolverMethods = _load_resolver_methods()

GAME = r"C:\Games\The Last of Us - Part II Remastered\build\pc\main\common.psarc"
OTHER = r"C:\Games\The Last of Us - Part II Remastered\build\pc\main\sp-common.psarc"
MESH = "actor97/militia-male-1hmelee-holster.pak"


class _ResolverHarness:
    def __init__(self, stage, counts, candidates, indexes=None):
        self._index_cache = indexes or {
            GAME: {"names": [MESH, "actor97/base-male-crowd-skel.pak"]},
            OTHER: {"names": [toc for _arch, toc in candidates]},
        }
        self._counts = dict(counts)
        self._candidates = list(candidates)
        self._skel_bones_cache = {}
        self.archives = []
        self._is_mods_arch = lambda _arch: False
        self._cached_stage_skeleton_bone_count = lambda path: self._counts.get(
            Path(path).name.casefold(), 0
        )

        def probe(arch, toc, _stage, _log):
            return self._counts.get(Path(toc).name.casefold())

        def fallback(_inner, _preferred_arches, exclude_arches=()):
            excluded = {str(a).casefold() for a in exclude_arches or ()}
            return [(a, t) for a, t in self._candidates if a.casefold() not in excluded]

        def stage_skeleton(arch, toc, stage_dir, used_names, staged_map, arch_info, _log):
            existing = staged_map.get((arch, toc))
            if existing and (stage_dir / existing).is_file():
                return existing
            base = Path(toc).name
            cand = base
            n = 2
            while cand.casefold() in used_names:
                cand = f"{Path(base).stem}--{n}{Path(base).suffix}"
                n += 1
            used_names.add(cand.casefold())
            (stage_dir / cand).write_bytes(b"fake-skeleton:" + toc.encode("utf-8"))
            staged_map[(arch, toc)] = cand
            arch_info.setdefault("tocs", []).append({"toc": toc, "staged": cand})
            return cand

        self._probe_game_skeleton_bones = probe
        self._game_skeleton_fallback = fallback
        self._stage_verified_skeleton = stage_skeleton
        self.stage = stage
        self._resolve_mod_skeletons = ResolverMethods._resolve_mod_skeletons.__get__(
            self, ResolverMethods
        )


def _setup_stage(tmp_path, skeleton_count=261):
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "militia-male-1hmelee-holster.pak").write_bytes(b"mesh")
    (stage / "base-male-crowd-skel.pak").write_bytes(b"wrong named skeleton")
    counts = {
        "militia-male-1hmelee-holster.pak": 0,
        "base-male-crowd-skel.pak": skeleton_count,
        "base-male-skel.pak": 857,
        "alt-male-skel.pak": 857,
    }
    return stage, counts


def test_count_fallback_stages_correct_skeleton_even_if_name_match_is_wrong(tmp_path):
    stage, counts = _setup_stage(tmp_path)
    # The staged crowd rig has the wrong count (261); its base-family sibling
    # is the verified 857-bone candidate and must beat unrelated count matches.
    candidates = [
        (OTHER, "actor97/base-male-skel.pak"),
        (GAME, "actor97/alt-male-skel.pak"),
    ]
    h = _ResolverHarness(stage, counts, candidates)
    inner = MESH
    staged_map = {(GAME, inner): Path(inner).name}
    staged_here = {inner: Path(inner).name}
    used_names = {p.name.casefold() for p in stage.glob("*.pak")}
    per_archive = {GAME: {"tocs": [], "kind": "Game"}}
    staged_names = [Path(inner).name, "base-male-crowd-skel.pak"]
    caps = {Path(inner).name: {"supported": True, "has_geometry": True,
                               "bone_counts": [857]}}

    evidence = ResolverMethods._resolve_mod_skeletons(
        h, GAME, [inner], staged_here,
        [inner, "actor97/base-male-crowd-skel.pak"], stage, used_names,
        staged_map, per_archive[GAME], lambda *_: None,
        capabilities=caps, per_archive=per_archive,
    )

    assert any(row.get("staged_skeletons") == ["base-male-skel.pak"] for row in evidence)
    assert (stage / "base-male-skel.pak").is_file()
    assert "base-male-skel.pak" in used_names
    assert not (stage / "alt-male-skel.pak").exists(), (
        "a verified same-base non-crowd candidate should outrank unrelated count-only candidates"
    )
    assert OTHER in per_archive, "cross-archive skeleton must be recorded under its source archive"


def test_count_only_fallback_preserves_ambiguity_instead_of_picking_first(tmp_path):
    stage, counts = _setup_stage(tmp_path)
    # This test intentionally has no crowd/base sibling relation.
    (stage / "base-male-crowd-skel.pak").unlink()
    (stage / "other-rig-skel.pak").write_bytes(b"unrelated skeleton")
    counts["other-rig-skel.pak"] = 261
    candidates = [
        (OTHER, "actor97/base-male-skel.pak"),
        (GAME, "actor97/alt-male-skel.pak"),
    ]
    h = _ResolverHarness(stage, counts, candidates)
    inner = MESH
    staged_map = {(None, inner): Path(inner).name}
    staged_here = {inner: Path(inner).name}
    used_names = {p.name.casefold() for p in stage.glob("*.pak")}
    per_archive = {"Mods:loose": {"tocs": [], "kind": "Mods-LOOSE"}}
    caps = {Path(inner).name: {"supported": True, "has_geometry": True,
                               "bone_counts": [857]}}

    evidence = ResolverMethods._resolve_mod_skeletons(
        h, None, [inner], staged_here, [inner], stage, used_names,
        staged_map, per_archive["Mods:loose"], lambda *_: None,
        capabilities=caps, per_archive=per_archive,
    )

    row = next(row for row in evidence if row.get("for") == inner)
    assert sorted(row["staged_skeletons"]) == ["alt-male-skel.pak", "base-male-skel.pak"]
    assert (stage / "alt-male-skel.pak").is_file()
    assert (stage / "base-male-skel.pak").is_file()


def test_game_dependency_search_does_not_exclude_the_source_game_archive(tmp_path):
    stage, counts = _setup_stage(tmp_path)
    # Force the un-named generic fallback path rather than the stronger
    # crowd/base sibling rule tested above.
    (stage / "base-male-crowd-skel.pak").unlink()
    (stage / "other-rig-skel.pak").write_bytes(b"unrelated skeleton")
    counts["other-rig-skel.pak"] = 261
    candidates = [(GAME, "actor97/base-male-skel.pak")]
    indexes = {GAME: {"names": [MESH, "actor97/base-male-crowd-skel.pak",
                                  "actor97/base-male-skel.pak"]}}
    h = _ResolverHarness(stage, counts, candidates, indexes=indexes)
    # Record what the generic fallback receives; Game mode must search the
    # selected archive too, whereas the Mods resolver excludes the mod PSARC.
    seen_excludes = []
    original_fallback = h._game_skeleton_fallback

    def capture(inner, preferred, exclude_arches=()):
        seen_excludes.append(tuple(exclude_arches or ()))
        return original_fallback(inner, preferred, exclude_arches)

    h._game_skeleton_fallback = capture
    inner = MESH
    staged_map = {(GAME, inner): Path(inner).name}
    used_names = {p.name.casefold() for p in stage.glob("*.pak")}
    staged_names = [Path(inner).name, "other-rig-skel.pak"]
    per_archive = {GAME: {"tocs": [], "kind": "Game"}}
    caps = {Path(inner).name: {"supported": True, "has_geometry": True,
                               "bone_counts": [857]}}

    ResolverMethods._resolve_game_skeleton_dependencies(
        h, {GAME: [inner]}, stage, used_names, staged_map, per_archive,
        staged_names, lambda *_: None, capabilities=caps,
    )

    assert seen_excludes and all(not excluded for excluded in seen_excludes)
    assert "base-male-skel.pak" in staged_names
