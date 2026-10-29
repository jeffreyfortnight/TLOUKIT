"""Pure-Python tests for safe nested PSARC path presentation (no Qt required)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from tree_paths import build_entry_hierarchy, normalize_entry_path


def test_normalize_windows_separators():
    assert normalize_entry_path(r"actor97\\ellie-body.pak") == "actor97/ellie-body.pak"


def test_nested_hierarchy_preserves_full_paths():
    model = build_entry_hierarchy([
        "actor97/ellie-body.pak",
        "actor97/ellie-head.pak",
        "actor97/materials/head.bin",
        "common/file.dat",
    ])
    actor97 = model["root"]["dirs"]["actor97"]
    assert {x["path"] for x in actor97["files"]} == {
        "actor97/ellie-body.pak", "actor97/ellie-head.pak"
    }
    assert actor97["dirs"]["materials"]["files"][0]["path"] == "actor97/materials/head.bin"
    assert actor97["dirs"]["materials"]["files"][0]["source_path"] == "actor97/materials/head.bin"


def test_duplicates_unsafe_paths_and_cap():
    model = build_entry_hierarchy([
        "actor97/a.pak", "actor97/a.pak", "../escape.bin", "/absolute.bin",
        r"C:\\outside.bin", "actor97/b.pak", "actor97/c.pak",
    ], max_files=2)
    assert model["files"] == ["actor97/a.pak", "actor97/b.pak"]
    assert model["rejected"] == 3
    assert model["truncated"] == 1
    # The helper preserves the exact TOC string separately from the display path.
    win_paths = build_entry_hierarchy([r"actor97\nested\x.pak"])
    assert win_paths["root"]["dirs"]["actor97"]["dirs"]["nested"]["files"][0]["source_path"] == r"actor97\nested\x.pak"


if __name__ == "__main__":
    test_normalize_windows_separators()
    test_nested_hierarchy_preserves_full_paths()
    test_duplicates_unsafe_paths_and_cap()
    print("tree_paths: 3 tests PASS")
