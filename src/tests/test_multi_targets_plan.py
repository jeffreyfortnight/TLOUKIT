"""The multi-target material plan: one table for every replaced submesh.

Owner's verdict (2026-11-06) shaped this: the per-slot table with plain words
and coloured rows is the design he wants, the role table with file paths is not.
So the plan is expressed as per-slot choices, and the submesh that must differ
gets its own copy of those choices instead of a separate dialog.
"""
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))

from mod_build_view import (BLANK, KEEP, REPLACE, default_choices,  # noqa: E402
                            plan_multi_targets, slot_union)

COLOR = "g_tNdFetchBaseColor01Map"
NORMAL = "g_tNdFetchNormal01Map"
LAYER = "g_tNdFetchMud01Map"
SHARED = "g_tNdFetchPack_RO_AO_01Map"


def _row(fetch, label, role=None, editable=True, recommend="replace",
         shared=(), slot=3):
    return dict(fetch=fetch, label=label, slot=slot, role=role,
                editable=editable, recommend=recommend,
                shared_with=list(shared), format="BC1", width=512, height=512,
                key="0x%016X" % (abs(hash(fetch)) % (1 << 60)))


def _rows(shared_owner=None):
    return [
        _row(COLOR, "Colour", role="color"),
        _row(NORMAL, "Surface relief (normal)", role="normal", slot=7),
        _row(LAYER, "Layer: mud", role=None, recommend="neutralise", slot=19),
        _row(SHARED, "Occlusion and roughness",
             editable=shared_owner is None,
             recommend="keep" if shared_owner else "replace",
             shared=[shared_owner] if shared_owner else [], slot=27),
    ]


def _materials(n=2, rows=None):
    rows = rows or _rows()
    out, targets = {}, []
    for i in range(n):
        pak = "ellie-hair-cloth.pak" if i == 0 else "ellie-strand-hair.pak"
        targets.append((pak, i))
        out["%s|%d" % (pak.casefold(), i)] = {"material": "hair:m,%d" % i,
                                              "rows": rows}
    return targets, out


def test_the_union_lists_a_slot_once_and_counts_which_submeshes_have_it():
    targets, materials = _materials(n=3)
    rows = slot_union(targets, materials)
    fetches = [r["fetch"] for r in rows]
    assert fetches == [COLOR, NORMAL, LAYER, SHARED]
    assert all(r["in_count"] == 3 for r in rows)
    assert [r["label"] for r in rows][0] == "Colour"


def test_the_default_plan_puts_export_maps_in_and_blanks_layers():
    rows = slot_union(*_materials())
    choices = default_choices(rows, {"color": "c.png", "normal": "n.png"})
    assert choices[COLOR] == {"action": REPLACE, "png": "c.png"}
    assert choices[NORMAL]["action"] == REPLACE
    assert choices[LAYER]["action"] == BLANK
    # No role, so no export map lands there by itself; the owner can still
    # choose a file for it (a role-less AO slot).
    assert choices[SHARED]["action"] == KEEP


def test_every_submesh_gets_the_maps_and_the_layers_are_blanked():
    targets, materials = _materials(n=3)
    choices = default_choices(slot_union(targets, materials),
                             {"color": "c.png", "normal": "n.png"})
    plan, lines = plan_multi_targets(targets, materials, choices)
    assert len(plan["targets"]) == 3
    for entry in plan["targets"].values():
        assert entry["replace"] == {COLOR: "c.png", NORMAL: "n.png"}
        assert entry["neutralise"] == [LAYER]
    assert "2 map(s), 1 layer(s) blanked" in lines[0]


def test_a_slot_missing_on_one_submesh_is_named_not_written():
    targets, materials = _materials(n=2)
    materials["ellie-strand-hair.pak|1"]["rows"] = [
        _row(COLOR, "Colour", role="color")]
    choices = default_choices(slot_union(targets, materials), {"color": "c.png"})
    plan, lines = plan_multi_targets(targets, materials, choices)
    assert plan["targets"]["ellie-hair-cloth.pak|0"]["replace"][COLOR] == "c.png"
    assert plan["targets"]["ellie-strand-hair.pak|1"]["replace"] == {COLOR: "c.png"}
    assert "no file chosen" not in lines[1]


def test_one_submesh_can_take_its_own_file():
    targets, materials = _materials(n=3)
    choices = default_choices(slot_union(targets, materials), {"color": "c.png"})
    plan, lines = plan_multi_targets(
        targets, materials, choices,
        per_target={"ellie-strand-hair.pak|1": {COLOR: {"action": REPLACE,
                                                        "png": "own.png"}}})
    assert plan["targets"]["ellie-strand-hair.pak|1"]["replace"][COLOR] == "own.png"
    assert plan["targets"]["ellie-hair-cloth.pak|0"]["replace"][COLOR] == "c.png"


def test_one_submesh_can_keep_everything():
    targets, materials = _materials(n=2)
    choices = default_choices(slot_union(targets, materials), {"color": "c.png"})
    plan, _lines = plan_multi_targets(
        targets, materials, choices,
        per_target={"ellie-strand-hair.pak|1": {
            COLOR: {"action": KEEP}, NORMAL: {"action": KEEP},
            LAYER: {"action": KEEP}}})
    assert "ellie-strand-hair.pak|1" not in plan["targets"], "kept as it is"
    assert "ellie-hair-cloth.pak|0" in plan["targets"]


def test_a_texture_shared_with_a_material_outside_the_set_is_kept():
    targets, materials = _materials(n=2, rows=_rows("ellie/body:other,b2"))
    choices = default_choices(slot_union(targets, materials), {"color": "c.png"})
    choices[SHARED] = {"action": REPLACE, "png": "ao.png"}
    plan, lines = plan_multi_targets(targets, materials, choices)
    assert SHARED not in (plan["targets"]["ellie-hair-cloth.pak|0"]["replace"])
    assert "shared with another material" in lines[0]


def test_a_submesh_can_keep_its_layer_maps():
    targets, materials = _materials(n=1)
    choices = default_choices(slot_union(targets, materials), {"color": "c.png"})
    plan, _lines = plan_multi_targets(targets, materials, choices,
                                      per_target={"ellie-hair-cloth.pak|0": {
                                          LAYER: {"action": KEEP}}})
    assert "neutralise" not in plan["targets"]["ellie-hair-cloth.pak|0"]


def test_nothing_chosen_means_nothing_written():
    targets, materials = _materials(n=2)
    choices = {row["fetch"]: {"action": KEEP}
               for row in slot_union(targets, materials)}
    plan, lines = plan_multi_targets(targets, materials, choices)
    assert plan["targets"] == {}
    assert "kept as it is" in lines[0]


def test_the_dialog_edits_one_submesh_without_touching_the_others(qtbot, qapp):
    """The 'Applies to' switch is the whole per-submesh story: same table."""
    from PySide6.QtWidgets import QWidget

    from mod_build_view import MultiTargetsDialog

    targets, materials = _materials(n=3)
    host = QWidget()
    qtbot.addWidget(host)
    dialog = MultiTargetsDialog(host, "scene.glb", targets, materials,
                                {"color": "c.png", "normal": "n.png"})
    qtbot.addWidget(dialog)
    assert dialog.scope.count() == 4, "all + 3 submeshes"
    assert dialog.plan()["targets"], "export maps are planned by default"

    dialog.scope.setCurrentIndex(1)             # one submesh
    index = [r["fetch"] for r in dialog.rows].index(COLOR)
    combo = dialog.table.cellWidget(index, 3)
    combo.setCurrentIndex(combo.findData(KEEP))
    plan = dialog.plan()
    assert COLOR not in plan["targets"]["ellie-hair-cloth.pak|0"]["replace"]
    assert NORMAL in plan["targets"]["ellie-hair-cloth.pak|0"]["replace"]
    assert COLOR in plan["targets"]["ellie-strand-hair.pak|1"]["replace"]

    dialog._reset()
    assert dialog.plan()["targets"]["ellie-hair-cloth.pak|0"]["replace"][COLOR] \
        == "c.png"


def test_the_dialog_says_when_nothing_would_change(qtbot, qapp, monkeypatch):
    from PySide6.QtWidgets import QMessageBox, QWidget

    from mod_build_view import MultiTargetsDialog

    targets, materials = _materials(n=1)
    host = QWidget()
    qtbot.addWidget(host)
    dialog = MultiTargetsDialog(host, "scene.glb", targets, materials, {})
    qtbot.addWidget(dialog)
    for row in dialog.rows:
        dialog._choices[row["fetch"]] = {"action": KEEP}
    dialog._refresh()
    seen = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda *a, **k: seen.append(a[1:]))
    dialog._accept()
    assert seen and "Nothing would change" in seen[0][1]


def test_a_submesh_with_its_own_export_material_starts_with_that_map(qtbot, qapp):
    """A hair export can carry one base colour per material; the plan uses it."""
    from PySide6.QtWidgets import QWidget

    from mod_build_view import MultiTargetsDialog

    targets, materials = _materials(n=2)
    host = QWidget()
    qtbot.addWidget(host)
    dialog = MultiTargetsDialog(
        host, "scene.glb", targets, materials, {"color": "common.png"},
        target_suggestions={"ellie-strand-hair.pak|1": {"color": "strand.png"}})
    qtbot.addWidget(dialog)
    plan = dialog.plan()
    assert plan["targets"]["ellie-hair-cloth.pak|0"]["replace"][COLOR] == "common.png"
    assert plan["targets"]["ellie-strand-hair.pak|1"]["replace"][COLOR] == "strand.png"
