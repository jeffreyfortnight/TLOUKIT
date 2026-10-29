"""2026-10-24 agent3: behavioral contract for the Character / Variant picker.

Drives the real Main methods (apply_character_variant / on_variant_selected /
_set_selection_keys) against a lightweight harness with REAL
ArchiveSelectionIndex objects and the REAL persistent selection sets, so the
compact-structure path (collapsed PSARC support) is exercised without Qt
widgets: the tree-sync callbacks are recorded instead of executed.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))

import character_variants as CV  # noqa: E402
from selection_index import ArchiveSelectionIndex  # noqa: E402
import ui_main  # noqa: E402

GAME = r"C:\fake\game\main"
SP_COMMON = GAME + r"\sp-common.psarc"
COMMON = GAME + r"\common.psarc"


class _SaveTimer:
    def __init__(self):
        self.started = 0

    def start(self):
        self.started += 1


class Harness:
    """Duck-typed Main: real selection logic, no Qt tree."""

    def __init__(self, *, with_common=True, with_names=True):
        self.mode = "Game"
        self.cfg = {}
        self.archives = [{"path": SP_COMMON, "bytes": 1}]
        if with_common:
            self.archives.append({"path": COMMON, "bytes": 1})
        self.mods_files = []
        self._checked = set()
        self._unchecked = set()
        self._checked_archives = set()
        self._checked_paks = set()
        self._checked_pak_count_by_archive = {}
        self._selection_indexes = {}
        self._index_cache = {}
        self._mods_index = {}
        self._tree_state = {}
        if with_names:
            names = []
            for v in CV.variants(only_verified=False):
                for p in v.paks:
                    if p.path not in names:
                        names.append(p.path)
            # A PAK that belongs to no catalog variant, for the "manual pick
            # survives a preset" contract (2026-10-28).
            names.append("actor97/joel-body.pak")
            self._tree_state[SP_COMMON] = {"state": "loaded", "names": list(names)}
            self._tree_state[COMMON] = {"state": "loaded", "names": list(names)}
        self.logs = []
        self.sync_calls = []
        self._save_timer = _SaveTimer()
        self._variant_applied = None
        self._variant_added_keys = set()

    def log_msg(self, level, msg):
        self.logs.append((level, msg))

    def _find_top(self, arch):
        return None

    def _refresh_export_button(self):
        pass

    def _sync_variant_tree_items(self, arch, rawset, selected):
        self.sync_calls.append((arch, sorted(rawset), selected))


def _bind(harness):
    """Attach the real Main methods under test to the harness."""
    for name in ("_all_names", "_selection_index", "_store_index_file_state",
                 "_set_explicit_file_check", "_set_selection_keys",
                 "_variant_resolver", "_uncheck_previous_variant",
                 "_set_archive_whole_selection", "_clear_archive_selection_keys",
                 "_clear_other_variant_paks",
                 "apply_character_variant", "on_variant_selected"):
        setattr(harness, name, getattr(ui_main.Main, name).__get__(harness))


class VariantSelectionTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        _bind(self.h)

    def test_variant_checks_all_its_paks_through_compact_structures(self):
        self.h.apply_character_variant("Lev — Default")
        idx = self.h._selection_indexes[SP_COMMON]
        for _arch, toc, _role in CV.paks_for("lev_default"):
            self.assertTrue(idx.is_selected(toc), toc)
            self.assertIn(f"{SP_COMMON}\n{toc}", self.h._checked)
        self.assertEqual(len(self.h._variant_added_keys), len(CV.paks_for("lev_default")))

    def test_cross_archive_variant_checks_both_psarcs(self):
        self.h.apply_character_variant("Ellie — Default")
        n_common = len([p for p in CV.variant_by_id("ellie_default").paks
                        if p.archive == "common"])
        # every Default PAK lives in common.psarc; all are checked + indexed
        self.assertEqual(len([k for k in self.h._checked if k.split("\n")[0] == COMMON]),
                         n_common)
        idx = self.h._selection_indexes[COMMON]
        for _arch, toc, _role in CV.paks_for("ellie_default"):
            self.assertTrue(idx.is_selected(toc), toc)

    def test_new_variant_replaces_previous_but_keeps_unrelated_checks(self):
        # 2026-10-28 semantics (user report): picking a preset means "this
        # character" — PAKs of every other catalog variant are cleared, while a
        # PAK that belongs to no variant (hand-picked prop) survives.
        manual_in_prev = f"{SP_COMMON}\nactor97/lev-hair.pak"  # part of lev_default
        self.h._set_selection_keys({manual_in_prev}, True)
        unrelated = f"{SP_COMMON}\nactor97/joel-body.pak"      # not in the catalog
        self.h._set_selection_keys({unrelated}, True)
        self.h.apply_character_variant("Lev — Default")
        lev_keys = set(self.h._variant_added_keys)
        self.h.apply_character_variant("Ellie — Default")
        for _arch, toc, _role in CV.paks_for("lev_default"):
            self.assertNotIn(f"{SP_COMMON}\n{toc}", self.h._checked, toc)
        # unrelated manual selection survives every replacement
        self.assertIn(unrelated, self.h._checked)
        for _arch, toc, _role in CV.paks_for("ellie_default"):
            self.assertIn(f"{COMMON}\n{toc}", self.h._checked)
        self.assertTrue(lev_keys)

    def test_none_unchecks_the_applied_variant(self):
        # 2026-10-27 (user report): '(none)' used to keep the checkboxes, so the
        # next variant added its own on top and two variants stayed selected.
        # It now means "no variant": only that variant's own PAKs are cleared.
        unrelated = f"{SP_COMMON}\nactor97/joel-body.pak"
        self.h._set_selection_keys({unrelated}, True)
        self.h.apply_character_variant("Lev — Default")
        self.h.on_variant_selected("(none)")
        for _arch, toc, _role in CV.paks_for("lev_default"):
            self.assertNotIn(f"{SP_COMMON}\n{toc}", self.h._checked, toc)
        self.assertIn(unrelated, self.h._checked)  # unrelated manual pick survives
        self.assertEqual(self.h._variant_added_keys, set())
        self.assertIsNone(self.h._variant_applied)
        # a variant applied afterwards does not resurrect the previous one
        self.h.apply_character_variant("Ellie — Default")
        for _arch, toc, _role in CV.paks_for("lev_default"):
            self.assertNotIn(f"{SP_COMMON}\n{toc}", self.h._checked, toc)
        for _arch, toc, _role in CV.paks_for("ellie_default"):
            self.assertIn(f"{COMMON}\n{toc}", self.h._checked)

    def test_missing_archive_reports_exact_warning(self):
        h = Harness(with_common=False)
        _bind(h)
        h.apply_character_variant("Ellie — Default")
        warns = [m for lvl, m in h.logs if lvl == "WARNING"]
        self.assertEqual(len(warns), 1)
        self.assertIn("common.psarc", warns[0])
        n_common = len([p for p in CV.variant_by_id("ellie_default").paks
                        if p.archive == "common"])
        self.assertIn(f"{n_common} PAK not found", warns[0])

    def test_collapsed_unindexed_archive_uses_explicit_keys(self):
        h = Harness(with_names=False)  # no TOC known anywhere
        _bind(h)
        h.apply_character_variant("Lev — Default")
        self.assertEqual(len(h._selection_indexes), 0)  # nothing indexable
        for _arch, toc, _role in CV.paks_for("lev_default"):
            self.assertIn(f"{SP_COMMON}\n{toc}", h._checked)

    def test_selection_survives_index_rebuild_like_restart(self):
        self.h.apply_character_variant("Ellie — Seattle (t-shirt)")
        # simulate restart: indexes dropped, sets persisted. Rebuild the
        # sp-common index from the persisted explicit keys and verify the
        # variant's sp-common PAKs restore as selected.
        self.h._selection_indexes.clear()
        idx = ArchiveSelectionIndex(self.h._tree_state[SP_COMMON]["names"])
        prefix = SP_COMMON + "\n"
        explicit = [k[len(prefix):] for k in self.h._checked if k.startswith(prefix)]
        idx.restore(whole=False, explicit=explicit, excluded=[])
        sp_tocs = [toc for arch, toc, _ in CV.paks_for("ellie_seattle_tshirt")
                   if arch == "sp-common"]
        self.assertTrue(sp_tocs)
        for toc in sp_tocs:
            self.assertTrue(idx.is_selected(toc), toc)


if __name__ == "__main__":
    unittest.main()
