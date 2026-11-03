"""Collapse identical files inside one export into hard links.

An export writes the same PNG three times: beside the per-PAK GLBs, again in the
character set, and once more as `BlenderTextures` for the .blend. The bytes are
identical, the paths are not, so the export costs three times the disk.

Hard links keep every path working while storing the data once. Anything that
cannot be linked (another volume, a filesystem without links, a permission
problem) is left exactly as it was — this is an optimisation, never a rewrite.

Rule for writers: a file that is hard-linked must be **replaced**, not
overwritten in place (unlink first, then copy), otherwise every link changes.
`outfits_view._replace` already does that.
"""
import hashlib
import os
from pathlib import Path

SKIP_SUFFIXES = {".blend", ".blend1", ".json", ".txt", ".log"}


def _hash(path, chunk=1 << 20):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def hardlink_duplicates(root, min_size=4096, cancel=None):
    """Replace duplicate files under `root` with hard links to the first copy.

    Returns {'checked': n, 'linked': n, 'saved': bytes, 'errors': [...]}.
    """
    root = Path(root)
    result = {"checked": 0, "linked": 0, "saved": 0, "errors": []}
    if not root.is_dir():
        return result
    by_size = {}
    for path in root.rglob("*"):
        if cancel and cancel():
            break
        try:
            if not path.is_file() or path.suffix.lower() in SKIP_SUFFIXES:
                continue
            st = path.stat()
            if st.st_size < min_size or st.st_nlink > 1:
                # already linked somewhere — nothing to win, and re-linking a
                # partially linked tree can pick a different "first" file.
                continue
        except OSError:
            continue
        by_size.setdefault(st.st_size, []).append(path)
    first_by_hash = {}
    for size, paths in by_size.items():
        if len(paths) < 2:
            result["checked"] += len(paths)
            continue
        for path in paths:
            if cancel and cancel():
                break
            result["checked"] += 1
            try:
                digest = _hash(path)
            except OSError as ex:
                result["errors"].append(f"{path.name}: {ex}")
                continue
            keeper = first_by_hash.get((size, digest))
            if keeper is None:
                first_by_hash[(size, digest)] = path
                continue
            try:
                tmp = path.with_name(path.name + ".dedupe-tmp")
                if tmp.exists():
                    tmp.unlink()
                os.link(keeper, tmp)
                os.replace(tmp, path)
                result["linked"] += 1
                result["saved"] += size
            except OSError as ex:
                result["errors"].append(f"{path.name}: {ex}")
    return result
