"""Source contract tests guarding against O(full archive) work on checkbox clicks.

These tests can run without Qt; GUI-specific behavior still needs Windows/OpenCode
validation with the real portable application.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app" / "ui_main.py"


def _method_text(source: str, name: str) -> str:
    start = source.index(f"    def {name}(")
    next_method = source.find("\n    def ", start + 5)
    return source[start:] if next_method < 0 else source[start:next_method]


def test_populate_calls_actual_cached_selection_index_method():
    source = UI.read_text(encoding="utf-8")
    assert "selection_index = self._selection_index(arch, names if persist_state else None)" in source
    assert "def _ensure_selection_index(" not in source


def test_checkbox_refresh_does_not_collect_or_scan_archive_toc():
    source = UI.read_text(encoding="utf-8")
    method = _method_text(source, "_refresh_export_button")
    assert "self._collect(" not in method
    assert "self._pak_selected(" not in method
    assert "self._all_names(" not in method
    assert "for key in self._checked" not in method
    assert "self._checked_pak_count_by_archive" in method
    assert "_cached_mod_container_has_pak" not in method


def test_single_leaf_handler_uses_ancestor_only_sync():
    source = UI.read_text(encoding="utf-8")
    method = _method_text(source, "on_item_changed")
    assert "self._sync_ancestors(item, arch)" in method
    # Only archive-root toggles may synchronize the whole visible tree.
    assert "self._sync_parent_responsive(item, arch)" in method
    # The single-leaf branch must not call a full-tree sync.
    leaf_branch = method.split("else:\n            idx.set_file(rel, checked)", 1)[1]
    assert "_sync_parent" not in leaf_branch


def test_tree_does_not_autosort_on_item_changes():
    source = UI.read_text(encoding="utf-8")
    setup = source[:source.index("self.tree.itemChanged.connect")]
    assert "self.tree.setSortingEnabled(False)" in setup
    assert "self.tree.setSortingEnabled(True)" not in setup
    assert "self.tree.header().sectionClicked.connect(self._on_header_sort)" in source


def test_root_toggle_sync_is_chunked_for_huge_subtrees():
    source = UI.read_text(encoding="utf-8")
    assert "SYNC_CHUNK" in source
    method = _method_text(source, "_sync_subtree_budgeted")
    assert "QTimer.singleShot(0, step)" in method
    assert "self._item_check_state(node, arch, idx)" in method


def test_texture_link_never_touches_catalog_on_ui_thread():
    source = (ROOT / "app" / "texture_browser.py").read_text(encoding="utf-8")
    link = _method_text(source, "link_asset")
    asset = _method_text(source, "asset_changed")
    for method in (link, asset):
        assert "Job(work)" in method
        assert "with closing(Catalog(self.db))" not in method.split("def work", 1)[0]
    assert "def _link_done" in source
    assert "def _asset_done" in source


def test_autosave_does_not_walk_every_visible_leaf():
    # 2026-10-30 (review): the no-op _remember_checks stub and its call sites
    # were deleted; autosave stays incremental via on_item_changed, and the
    # whole-tree walker _iter_file_items has no autosave caller.
    source = UI.read_text(encoding="utf-8")
    assert "def _remember_checks(" not in source
    save_method = _method_text(source, "_save_state")
    assert "_iter_file_items" not in save_method
