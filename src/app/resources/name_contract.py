"""Naming contract for exported Blender scenes.

One rule, used by the scene builder and by the future build step:

    object name = "<part>.<Label>"      part  = the PAK stem (ellie-head)
                                        Label = readable submesh label (Caruncle)

The machine identity never lives in the name alone: every mesh carries

    tloukit_part   the PAK stem
    tloukit_mesh   the original submesh name from the game
    source_pak     written by the exporter (GLB extras)
    source_submesh written by the exporter (GLB extras)

so a rename can never lose track of which submesh an object came from.

Pure functions only: no bpy, no Qt — unit-testable outside Blender.
"""
import re

_LOD_MARKERS = ('_lod0', '_lod1', '_lod2', '_lod3', '_lodshape')
_DROP_TOKENS = ('_fma',)


def readable_mesh_name(mesh_name: str, fallback: str = 'mesh') -> str:
    """'seattle_tshirt_shirt_lod0_LODShape0_shader0_merged_partition0' -> 'Seattle Tshirt Shirt'.

    Cuts at the first LOD marker, drops the importer-only suffixes, turns
    underscores into spaces and title-cases the result. Anything unexpected
    falls back to the original string rather than inventing a name.
    """
    n = str(mesh_name or '')
    low = n.lower()
    for marker in _LOD_MARKERS:
        i = low.find(marker)
        if i > 0:
            n = n[:i]
            break
    for token in _DROP_TOKENS:
        n = n.replace(token, '')
    n = n.strip('_')
    n = ' '.join(w for w in n.split('_') if w)
    if not n:
        return fallback
    return n.title()


def object_name(part: str, mesh_name: str, used=(), fallback: str = 'mesh') -> str:
    """Unique '<part>.<Label>' name; collisions get ' 2', ' 3', …"""
    label = readable_mesh_name(mesh_name, fallback)
    base = f"{part}.{label}"
    name = base
    k = 2
    taken = set(used or ())
    while name in taken:
        name = f"{base} {k}"
        k += 1
    return name


def is_readable(name: str) -> bool:
    """True for names that already follow the contract (used by tests/tools)."""
    return bool(re.match(r'^[a-z0-9][\w.\-]*\.[A-Z0-9]', str(name or '')))
