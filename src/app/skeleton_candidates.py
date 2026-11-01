"""Resolve plausible same-archive skeleton candidates without reading PAK payloads.

This module does not prove a rig association. The GLB converter must still confirm
that the candidate's bone count matches the mesh before using it.
"""
from pathlib import PurePosixPath


def find_skeleton_candidates(inner_path: str, available_paths) -> list[str]:
    """Return existing TOC paths in preference order for a mesh PAK.

    Examples:
      actor97/ellie-arms.pak -> actor97/ellie-arms-skel.pak, actor97/ellie-skel.pak
      actor97/joel-player-backpack.pak -> part-specific then actor97/joel-skel.pak

    Names are matched case-insensitively, but the original spelling from the TOC is
    returned so callers can extract the exact entry.
    """
    inner = str(inner_path).replace("\\", "/").lstrip("/")
    p = PurePosixPath(inner)
    if p.suffix.lower() != ".pak":
        return []
    stem = p.stem
    parent = p.parent.as_posix()
    if parent == ".":
        parent = ""

    def join(name: str) -> str:
        return f"{parent}/{name}" if parent else name

    candidates = []
    # Prefer a dedicated skeleton for one part if the archive contains it.
    candidates.append(join(f"{stem}-skel.pak"))
    # Most character parts share a family skeleton (e.g. ellie-head -> ellie-skel).
    # Community filenames sometimes prepend an author/build number to the
    # family (e.g. ellie821-intergalactic-jacket); keep the literal family first,
    # then also consider its trailing-digit-stripped base family.
    if "-" in stem:
        family = stem.split("-", 1)[0]
        if family:
            candidates.append(join(f"{family}-skel.pak"))
            stripped = family.rstrip("0123456789")
            if stripped and stripped != family:
                candidates.append(join(f"{stripped}-skel.pak"))
    # Keep the explicit, previously verified Joel fallback even if the mesh is in a
    # subfolder other than actor97.
    if stem.lower().startswith("joel-"):
        candidates.append("actor97/joel-skel.pak")

    available = {}
    for raw in available_paths or []:
        normalized = str(raw).replace("\\", "/").lstrip("/")
        available.setdefault(normalized.casefold(), str(raw))

    result, seen = [], set()
    for candidate in candidates:
        found = available.get(candidate.casefold())
        key = found.casefold() if found else ""
        if found and key not in seen and key != inner.casefold():
            seen.add(key)
            result.append(found)
    return result


def wanted_skeleton_basenames(inner_path: str) -> list[str]:
    """Ordered skeleton basenames a mesh PAK may legally bind to (name rule only).

    Order: part-specific ``<stem>-skel.pak`` first, then character-family
    ``<family>-skel.pak``, then the verified legacy Joel fallback. A name match
    alone is never enough: callers must verify bone count before binding.
    """
    stem = PurePosixPath(str(inner_path).replace("\\", "/").lstrip("/")).stem
    if not stem:
        return []
    ordered, seen = [], set()

    def add(name: str):
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            ordered.append(name)

    add(f"{stem}-skel.pak")
    if "-" in stem:
        family = stem.split("-", 1)[0]
        if family:
            add(f"{family}-skel.pak")
            # A community mod may use a decorated name such as
            # ``ellie821-intergalactic-jacket``. Treat trailing digits as a
            # possible author/build suffix, but keep the literal family first.
            stripped = family.rstrip("0123456789")
            if stripped and stripped != family:
                add(f"{stripped}-skel.pak")
    if stem.lower().startswith("joel-"):
        add("joel-skel.pak")
    return ordered


def _norm_inner(path: str) -> str:
    return str(path).replace("\\", "/").lstrip("/").casefold()


def _norm_archive(path: str) -> str:
    # Compare archive identities case-insensitively while preserving original
    # paths in results and manifests.
    return str(path).replace("\\", "/").casefold()


def find_replacement_targets(inner_path: str, game_index: dict,
                             exclude_arches=()) -> list[tuple[str, str]]:
    """Find game PSARCs containing the exact virtual path of a modded entry.

    An exact path match is evidence that the mod likely replaces an original
    resource at that path. It does NOT prove the game currently loads that mod,
    nor does it prove rig semantics. Returned pairs retain the actual archive
    and TOC spelling from the index: ``[(archive_path, toc_path), ...]``.
    """
    wanted = _norm_inner(inner_path)
    if not wanted:
        return []
    excluded = {_norm_archive(p) for p in (exclude_arches or [])}
    hits = []
    for arch in sorted((game_index or {}), key=lambda x: str(x).casefold()):
        if _norm_archive(arch) in excluded:
            continue
        item = (game_index.get(arch) or {})
        for toc in item.get("names", []) or []:
            if _norm_inner(toc) == wanted:
                hits.append((str(arch), str(toc)))
    # Avoid duplicate archive/TOC entries while keeping deterministic order.
    result, seen = [], set()
    for arch, toc in hits:
        key = (_norm_archive(arch), _norm_inner(toc))
        if key not in seen:
            seen.add(key)
            result.append((arch, toc))
    return result


def find_game_skeleton_hits(inner_path: str, game_index: dict,
                            exclude_arches=(), max_hits: int = 8,
                            preferred_arches=()) -> list[tuple]:
    """Locate name-compatible game skeletons, ranked by replacement evidence.

    If the mod's exact inner path is present in a vanilla/game PSARC, skeleton
    name specificity remains the primary rank (part-specific before family).
    Within a name rank, candidates in the archive containing the exact vanilla
    counterpart are preferred, followed by archive and TOC path. A path/name match is
    only a candidate: callers must still parse the rig and verify bone count,
    and equal bone counts alone do not prove identical bone semantics.
    """
    ordered = wanted_skeleton_basenames(inner_path)
    rank = {n.casefold(): i for i, n in enumerate(ordered)}
    if not rank:
        return []
    excluded = {_norm_archive(a) for a in (exclude_arches or [])}
    preferred = {_norm_archive(a): i for i, a in enumerate(preferred_arches or [])}
    hits, seen = [], set()
    for arch in (game_index or {}):
        if _norm_archive(arch) in excluded:
            continue
        names = (game_index.get(arch) or {}).get("names", []) or []
        for toc in names:
            base = str(toc).replace("\\", "/").rsplit("/", 1)[-1].casefold()
            if base not in rank:
                continue
            key = (_norm_archive(arch), _norm_inner(toc))
            if key in seen:
                continue
            seen.add(key)
            pref_rank = preferred.get(_norm_archive(arch), len(preferred) + 1)
            hits.append((rank[base], pref_rank, str(arch).casefold(),
                         str(toc).casefold(), str(arch), str(toc)))
    hits.sort(key=lambda row: row[:4])
    cap = max(1, int(max_hits))
    return [(row[4], row[5]) for row in hits[:cap]]
