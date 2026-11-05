"""Read the game's own material parameters (names + values) from a PAK.

The community research on this format (nd_pak.bt template + the AI report of
2026-10-27) settled the question: the per-material parameter table is a list of
24-byte entries

    +0  u64  page-relative pointer to the parameter NAME string
    +8  u64  page-relative pointer to the VALUE data
    +16 u64  element count

Both pointers need the PAK fixup table (``PakView.ptr``), exactly like every
other pointer in the format. Reading them raw produced the "unknown hash" we
chased earlier; resolved, the name is plain ASCII (``g_baseColorTint01``).

This module returns the data unchanged — names, counts, raw words and a float32
interpretation. It never invents a meaning: a value that does not look like a
float is reported as ``suspicious`` instead of being silently reinterpreted.
"""
from __future__ import annotations

import struct
from contextlib import closing

_VIEW_CACHE = {}


def _view(archive_path, inner_path):
    """Open (and keep) a PakView for one PAK so a 100-material export is fast."""
    key = (str(archive_path), str(inner_path or ""))
    hit = _VIEW_CACHE.get(key)
    if hit is not None:
        return hit
    from archive_io import Archive
    from texture_format import PakView
    archive = Archive(archive_path)
    try:
        view = PakView(archive.entry(inner_path) if inner_path else archive)
    except Exception:
        archive.close()
        raise
    _VIEW_CACHE[key] = (view, archive)
    return _VIEW_CACHE[key]


def close_views():
    for view, archive in list(_VIEW_CACHE.values()):
        try:
            archive.close()
        except Exception:
            pass
    _VIEW_CACHE.clear()


def read_material_params(archive_path, inner_path, material_addr, limit=256, view=None):
    """Return the parameter list of one material, or [] when it cannot be read.

    ``view`` lets a caller that already holds a PakView (a survey over thousands
    of PAKs in one archive) reuse it instead of opening the archive again.
    """
    if view is None:
        try:
            view, _archive = _view(archive_path, inner_path)
        except Exception:
            return []
    try:
        count = int(view.unpack("I", material_addr + 272)[0])
    except Exception:
        return []
    if not 0 < count <= limit:
        return []
    try:
        table = view.ptr(material_addr + 24)
    except Exception:
        return []
    out = []
    for i in range(count):
        entry = table + 24 * i
        try:
            name_ptr, value_ptr, n = view.unpack("3Q", entry)
        except Exception:
            break
        if not name_ptr:
            break
        try:
            name = view.string(view.ptr(entry))
        except Exception:
            name = ""
        raw, values, suspicious = [], [], False
        if 0 < n <= 16:
            try:
                addr = view.ptr(entry + 8)
                blob = view.reader.read(addr, 4 * int(n))
                raw = list(struct.unpack("<%dI" % int(n), blob))
                values = [round(v, 6) for v in struct.unpack("<%df" % int(n), blob)]
                # A real material scalar is finite and small; anything else is
                # kept as raw words with the flag set.
                suspicious = any((v != v) or abs(v) > 1e6 for v in values)
            except Exception:
                suspicious = True
        out.append({"name": name, "count": int(n), "values": values,
                    "raw": raw, "suspicious": bool(suspicious)})
    return out


def params_for_binding(cat, binding):
    """Convenience: read params for the material a catalog binding points at.

    Dialogs call this for one material — the archive is opened, read and
    closed right here instead of living in _VIEW_CACHE until some job closes
    it (an open game PSARC blocks moving/deleting that file on Windows).
    """
    import json
    data = json.loads(binding["data"])
    addr = data.get("material_addr")
    if not addr:
        return []
    row = cat.db.execute("SELECT path, inner_path FROM sources WHERE id=?",
                         (binding["source"],)).fetchone()
    if not row:
        return []
    from archive_io import Archive
    from texture_format import PakView
    try:
        with closing(Archive(row["path"])) as archive:
            view = PakView(archive.entry(row["inner_path"]) if row["inner_path"]
                           else archive)
            return read_material_params(row["path"], row["inner_path"],
                                        int(addr), view=view)
    except Exception:
        return []
