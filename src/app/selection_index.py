"""Incremental checkbox state for large nested archive trees.

The index is built once per archive TOC. Single-leaf changes are O(path depth),
not O(all TOC entries + all visible tree items). Whole-archive selection can use
compact exclusions, so unchecking one file never expands an archive-wide choice
into thousands of explicit checked paths.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from typing import Iterable

from tree_paths import normalize_entry_path


class ArchiveSelectionIndex:
    """Cached selection counts for one archive's exact TOC paths."""

    def __init__(self, names: Iterable[str]):
        self.names: list[str] = []
        self.raw_by_norm: dict[str, str] = {}
        self.norm_by_raw: dict[str, str] = {}
        self.dir_totals: dict[str, int] = defaultdict(int)
        self.dir_selected: dict[str, int] = defaultdict(int)
        for value in names:
            raw = str(value)
            norm = normalize_entry_path(raw)
            if not norm or norm in self.raw_by_norm:
                continue
            self.names.append(raw)
            self.raw_by_norm[norm] = raw
            self.norm_by_raw[raw] = norm
            parts = norm.split("/")
            for end in range(1, len(parts)):
                self.dir_totals["/".join(parts[:end])] += 1
        self._sorted_norms = sorted(self.raw_by_norm)
        self.whole = False
        self.explicit: set[str] = set()
        self.excluded: set[str] = set()
        self.selected_count = 0

    @property
    def total_count(self) -> int:
        return len(self.names)

    def _canonical_raw(self, value: str) -> str | None:
        value = str(value)
        if value in self.norm_by_raw:
            return value
        norm = normalize_entry_path(value)
        return self.raw_by_norm.get(norm) if norm else None

    def _directories_for(self, raw: str):
        norm = self.norm_by_raw[raw]
        parts = norm.split("/")
        for end in range(1, len(parts)):
            yield "/".join(parts[:end])

    def restore(self, *, whole: bool = False,
                explicit: Iterable[str] = (), excluded: Iterable[str] = ()) -> None:
        """Restore compact persisted state and rebuild all ancestor counts once."""
        self.whole = bool(whole)
        self.explicit = set()
        self.excluded = set()
        for value in explicit:
            raw = self._canonical_raw(value)
            if raw:
                self.explicit.add(raw)
        for value in excluded:
            raw = self._canonical_raw(value)
            if raw:
                self.excluded.add(raw)
        if self.whole:
            self.explicit.clear()
            self.selected_count = self.total_count - len(self.excluded)
        else:
            self.excluded.clear()
            self.selected_count = len(self.explicit)
        self.dir_selected = defaultdict(int)
        if self.selected_count:
            for raw in self.names:
                if self.is_selected(raw):
                    for folder in self._directories_for(raw):
                        self.dir_selected[folder] += 1

    def set_whole(self, selected: bool) -> None:
        """Set/clear whole-archive selection and discard old exceptions."""
        self.whole = bool(selected)
        self.explicit.clear()
        self.excluded.clear()
        self.selected_count = self.total_count if self.whole else 0
        self.dir_selected = defaultdict(int)
        if self.whole:
            self.dir_selected.update(self.dir_totals)

    def is_selected(self, value: str) -> bool:
        raw = self._canonical_raw(value)
        if raw is None:
            return False
        if self.whole:
            return raw not in self.excluded
        return raw in self.explicit

    def is_explicit(self, value: str) -> bool:
        raw = self._canonical_raw(value)
        return raw in self.explicit if raw is not None else False

    def is_excluded(self, value: str) -> bool:
        raw = self._canonical_raw(value)
        return raw in self.excluded if raw is not None else False

    def set_file(self, value: str, selected: bool) -> bool:
        """Change one file and its ancestors; returns True when state changed."""
        raw = self._canonical_raw(value)
        if raw is None:
            return False
        selected = bool(selected)
        old = self.is_selected(raw)
        if old == selected:
            return False
        if self.whole:
            if selected:
                self.excluded.discard(raw)
            else:
                self.excluded.add(raw)
        else:
            if selected:
                self.explicit.add(raw)
            else:
                self.explicit.discard(raw)
        delta = 1 if selected else -1
        self.selected_count += delta
        for folder in self._directories_for(raw):
            value = self.dir_selected.get(folder, 0) + delta
            if value > 0:
                self.dir_selected[folder] = value
            else:
                self.dir_selected.pop(folder, None)
        return True

    def iter_directory_files(self, folder: str):
        """Yield exact TOC paths below a normalized folder via prefix range lookup."""
        norm = normalize_entry_path(folder) if folder else ""
        prefix = (norm.rstrip("/") + "/") if norm else ""
        start = bisect_left(self._sorted_norms, prefix)
        # A prefix is a contiguous interval in lexical sort order. Stop at the
        # first path that does not start with it; avoids an extra per-folder file index.
        for position in range(start, len(self._sorted_norms)):
            key = self._sorted_norms[position]
            if prefix and not key.startswith(prefix):
                break
            yield self.raw_by_norm[key]

    def set_directory(self, folder: str, selected: bool) -> list[str]:
        """Set all files below a folder. Returns exact paths whose state changed."""
        changed = []
        for raw in self.iter_directory_files(folder):
            if self.set_file(raw, selected):
                changed.append(raw)
        return changed

    def directory_state(self, folder: str) -> tuple[int, int, int]:
        norm = normalize_entry_path(folder) if folder else ""
        if not norm:
            return self.total_count, self.selected_count, self.state_code(self.total_count, self.selected_count)
        total = int(self.dir_totals.get(norm, 0))
        selected = int(self.dir_selected.get(norm, 0))
        return total, selected, self.state_code(total, selected)

    @staticmethod
    def state_code(total: int, selected: int) -> int:
        """Return Qt-compatible 0=unchecked, 1=partial, 2=checked without Qt import."""
        if total > 0 and selected >= total:
            return 2
        if selected > 0:
            return 1
        return 0

    def root_state(self) -> int:
        return self.state_code(self.total_count, self.selected_count)

    def assert_consistent(self) -> None:
        """Expensive invariant check intended for tests/diagnostics, not UI events."""
        actual = sum(1 for raw in self.names if self.is_selected(raw))
        if actual != self.selected_count:
            raise AssertionError(f"selected_count={self.selected_count}; actual={actual}")
        expected: dict[str, int] = defaultdict(int)
        for raw in self.names:
            if self.is_selected(raw):
                for folder in self._directories_for(raw):
                    expected[folder] += 1
        if dict(expected) != dict(self.dir_selected):
            raise AssertionError("directory selected counters are inconsistent")
