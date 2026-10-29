"""Pure regression tests for fast checkbox updates on large archive trees."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from selection_index import ArchiveSelectionIndex


def make_names(count=8004):
    names = []
    for i in range(count):
        if i % 3 == 0:
            names.append(f"actor97/characters/part_{i:05d}.pak")
        elif i % 3 == 1:
            names.append(f"actor98/textures/texture_{i:05d}.bin")
        else:
            names.append(f"misc/file_{i:05d}.bin")
    return names


def test_single_leaf_change_updates_incremental_counters_only():
    index = ArchiveSelectionIndex(make_names())
    index.set_whole(True)
    before_total = index.total_count
    # If set_file performs a full name-table traversal, this guard fails immediately.
    class NoIteration(list):
        def __iter__(self):
            raise AssertionError("single checkbox operation iterated the entire TOC")
    index.names = NoIteration(index.names)
    target = "actor97/characters/part_00000.pak"
    assert index.set_file(target, False)
    assert index.selected_count == before_total - 1
    assert index.directory_state("actor97")[1] < index.directory_state("actor97")[0]
    assert index.is_excluded(target)
    assert index.set_file(target, True)
    assert index.selected_count == before_total
    assert not index.is_excluded(target)


def test_whole_archive_exclusions_remain_compact_and_restore():
    names = make_names(600)
    index = ArchiveSelectionIndex(names)
    index.set_whole(True)
    excluded = [names[3], names[8], names[11]]
    for name in excluded:
        index.set_file(name, False)
    assert index.whole
    assert index.selected_count == len(names) - len(excluded)
    assert len(index.excluded) == len(excluded)
    restored = ArchiveSelectionIndex(names)
    restored.restore(whole=True, excluded=excluded)
    assert restored.selected_count == index.selected_count
    assert all(restored.is_excluded(name) for name in excluded)
    assert restored.root_state() == 1
    restored.assert_consistent()


def test_folder_select_and_unselect_tracks_ancestor_states():
    names = ["actor97/a.pak", "actor97/sub/b.pak", "actor97/sub/c.pak", "actor98/d.pak"]
    index = ArchiveSelectionIndex(names)
    changed = index.set_directory("actor97/sub", True)
    assert set(changed) == {"actor97/sub/b.pak", "actor97/sub/c.pak"}
    assert index.directory_state("actor97/sub") == (2, 2, 2)
    assert index.directory_state("actor97") == (3, 2, 1)
    assert index.root_state() == 1
    changed = index.set_directory("actor97", True)
    assert set(changed) == {"actor97/a.pak"}
    assert index.directory_state("actor97") == (3, 3, 2)
    assert index.root_state() == 1
    index.set_directory("actor97", False)
    assert index.directory_state("actor97") == (3, 0, 0)
    index.assert_consistent()


def test_source_paths_with_backslashes_resolve_without_changing_saved_path():
    names = [r"actor97\ellie-body.pak", "actor97/head.pak"]
    index = ArchiveSelectionIndex(names)
    index.set_file("actor97/ellie-body.pak", True)
    assert index.is_selected(r"actor97\ellie-body.pak")
    assert index.explicit == {r"actor97\ellie-body.pak"}
    assert list(index.iter_directory_files("actor97")) == [r"actor97\ellie-body.pak", "actor97/head.pak"]
    index.assert_consistent()


def test_duplicate_normalized_paths_are_not_double_counted():
    index = ArchiveSelectionIndex([r"actor97\a.pak", "actor97/a.pak", "actor97/b.pak"])
    assert index.total_count == 2
    index.set_whole(True)
    index.set_file("actor97/a.pak", False)
    assert index.selected_count == 1
    index.assert_consistent()


def test_invalid_paths_are_not_selectable():
    index = ArchiveSelectionIndex(["../escape.pak", "/absolute.pak", "actor97/good.pak"])
    assert index.total_count == 1
    assert not index.set_file("../escape.pak", True)
    assert index.set_file("actor97/good.pak", True)
    index.assert_consistent()
