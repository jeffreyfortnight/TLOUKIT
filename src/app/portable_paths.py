"""Portable storage for the paths kept in ``settings.json``.

Why this exists (owner report, 2026-11-07): the portable folder is meant to be
copied to another PC or another drive, but settings stored absolute paths. After
a move the app kept resolving the *old* location — during a sandboxed run that
meant a build almost wrote into the real ``TLOUKIT_Data`` instead of the copy,
and nothing in the UI said which folder was about to be touched.

Rules implemented here:

* a path inside the current data folder is stored as ``<DATA_ROOT>\\...``;
* a path outside it stays absolute — the game folder or a user-chosen output
  folder is not ours to rewrite;
* on load the marker is expanded against the *current* data folder, so a moved
  folder simply follows;
* a legacy absolute path that points into a data folder which is not the
  current one is re-rooted, but only when the same tail really exists under the
  current root. No guessing: an external path that is merely missing is left
  alone and reported by the caller.
"""
from __future__ import annotations

import pathlib
import re

#: Marker written into settings.json instead of an absolute data-folder path.
DATA_ROOT = "<DATA_ROOT>"

_SPLIT = re.compile(r"[\\/]+")


def _parts(tail: str) -> list[str]:
    return [part for part in _SPLIT.split(str(tail or "")) if part]


def encode(value, root) -> str:
    """Store ``value`` as ``<DATA_ROOT>\\...`` when it lives inside ``root``."""
    if not isinstance(value, str) or not value:
        return value
    try:
        relative = pathlib.Path(value).resolve().relative_to(pathlib.Path(root).resolve())
    except (OSError, ValueError):
        return value
    if not relative.parts:
        return value
    return DATA_ROOT + "\\" + "\\".join(relative.parts)


def decode(value, root) -> str:
    """Expand ``<DATA_ROOT>`` against the data folder currently in use."""
    if not isinstance(value, str) or not value:
        return value
    if not value.startswith(DATA_ROOT):
        return value
    tail = _parts(value[len(DATA_ROOT):])
    if not tail:
        return str(root)
    return str(pathlib.Path(root).joinpath(*tail))


def rebase_legacy(value, root):
    """Re-root a stored absolute path that belonged to another data folder.

    Returns ``(value, changed)``. Only a path that carries the data folder's own
    name (``TLOUKIT_Data`` by default) and whose tail exists under the current
    root is rewritten. Everything else is returned untouched — a game folder or
    an output folder the user picked outside the portable tree must survive a
    move exactly as it was.
    """
    if not isinstance(value, str) or not value or value.startswith(DATA_ROOT):
        return value, False
    try:
        path = pathlib.Path(value)
    except (OSError, ValueError):
        return value, False
    if not path.is_absolute():
        return value, False
    base = pathlib.Path(root)
    if path == base or base in path.parents:
        return value, False          # already inside the folder in use
    name = base.name
    parts = path.parts
    for index in range(len(parts) - 1, 0, -1):
        if parts[index].casefold() != name.casefold():
            continue
        tail = parts[index + 1:]
        if not tail:
            return value, False
        candidate = base.joinpath(*tail)
        if candidate.exists():
            return str(candidate), True
        return value, False
    return value, False
