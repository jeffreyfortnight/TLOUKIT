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

from mod_build_view import (BLANK, KEEP, REPLACE, ModBuildView,  # noqa: E402
                            auto_material_plan, build_summary, default_choices,
                            default_plan, pak_summary_lines,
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


def test_a_texture_shared_with_another_target_is_written():
    """The owner's hair: two target materials bind one normal map.

    Both are being repainted with the same image, so the plan must write it.
    The old gate read material_report's per-pak `editable` and refused, which
    left hair-thin and hair-thin-alpha with none of the three maps.
    """
    rows = _rows("hair:m,0")            # the sharer is the target material
    targets, materials = _materials(n=2, rows=rows)
    union = slot_union(targets, materials)
    assert all(r["editable_count"] == 2 for r in union), "both targets may write"
    choices = default_choices(union, {"color": "c.png"})
    choices[SHARED] = {"action": REPLACE, "png": "ao.png"}
    plan, _lines = plan_multi_targets(targets, materials, choices)
    for entry in plan["targets"].values():
        assert entry["replace"][SHARED] == "ao.png"


def test_a_material_of_another_pak_does_not_authorise_a_write():
    """Sharing is per file: the same material name in another pak is no licence."""
    rows = _rows("hair:m,0")
    targets, materials = _materials(n=2, rows=rows)
    materials["ellie-strand-hair.pak|1"]["material"] = "other:m,9"
    union = slot_union(targets, materials)
    row = next(r for r in union if r["fetch"] == SHARED)
    assert row["editable_count"] == 1, "only the pak that owns the sharer may write"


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


def test_the_scope_switch_disables_slots_the_submesh_does_not_have(qtbot, qapp):
    """Narrowing "Applies to" must show what that submesh can take."""
    from PySide6.QtWidgets import QWidget

    from mod_build_view import MultiTargetsDialog

    targets, materials = _materials(n=2)
    materials["ellie-strand-hair.pak|1"]["rows"] = [_row(COLOR, "Colour", role="color")]
    host = QWidget()
    qtbot.addWidget(host)
    dialog = MultiTargetsDialog(host, "scene.glb", targets, materials,
                                {"color": "c.png", "normal": "n.png"})
    qtbot.addWidget(dialog)
    fetches = [r["fetch"] for r in dialog.rows]
    dialog.scope.setCurrentIndex(2)          # the submesh with the colour slot only
    assert dialog.table.cellWidget(fetches.index(COLOR), 3).isEnabled()
    assert not dialog.table.cellWidget(fetches.index(NORMAL), 3).isEnabled()
    assert "not on this submesh" in dialog.table.item(fetches.index(NORMAL), 1).text()
    assert "sub 1" in dialog.summary.text() or "sub 0" in dialog.summary.text()


def test_the_pak_view_lists_one_row_per_slot_name():
    """83 per-material rows vs 29 unique ones: the union is what the plan uses."""
    from mod_build_view import union_rows

    rows = [_row(COLOR, "Colour", role="color"), _row(COLOR, "Colour", role="color")]
    rows[0]["material"], rows[1]["material"] = "a:m", "b:m"
    rows[0]["slot"], rows[1]["slot"] = 1, 9
    union = union_rows(rows)
    assert len(union) == 1
    assert union[0]["materials"] == ["a:m", "b:m"]
    assert union[0]["repaints"] == ["a:m", "b:m"]
    assert union[0]["slot"] == "1, 9"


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


# ----------------------------------------------------- coverage and layer slots
def test_the_transparency_slot_takes_the_alpha_of_the_colour_map(tmp_path):
    """A hair card's mask is the colour PNG's alpha, not a separate file."""
    import numpy as np
    from PIL import Image

    from mod_build_view import alpha_source

    png = tmp_path / "hair.png"
    image = np.zeros((8, 8, 4), np.uint8)
    image[..., :3] = 255
    image[:4, :, 3] = 255
    Image.fromarray(image).save(png)
    assert alpha_source({"color": str(png)}) == str(png)

    alpha_row = _row("g_tNdFetchTransparency01Map", "Transparency (strand mask)",
                     role="alpha", recommend="neutralise")
    rows = [_row(COLOR, "Colour", role="color"), alpha_row]
    for row in rows:                       # slot_union adds this; keep it here
        row["editable_count"] = 1
    choices = default_choices(rows, {"color": str(png)})
    assert choices["g_tNdFetchTransparency01Map"]["action"] == REPLACE
    assert choices["g_tNdFetchTransparency01Map"]["png"] == str(png)

    flat = tmp_path / "flat.png"
    Image.fromarray(np.dstack([np.full((8, 8), 255, np.uint8)] * 4)).save(flat)
    assert alpha_source({"color": str(flat)}) is None
    choices = default_choices(rows, {"color": str(flat)})
    assert choices["g_tNdFetchTransparency01Map"]["action"] == BLANK


def test_a_map_never_pours_into_a_layer_slot_of_the_same_material():
    """Normal03 next to Normal01 is a layer: one map must not fill both."""
    layer = "g_tNdFetchNormal03Map"
    rows = [_row(COLOR, "Colour", role="color"),
            _row(NORMAL, "Surface relief (normal)", role="normal"),
            _row(layer, "Surface relief, layer 3", role="normal")]
    targets, materials = _materials(n=1, rows=rows)
    choices = {COLOR: {"action": REPLACE, "png": "c.png"},
               NORMAL: {"action": REPLACE, "png": "n.png"},
               layer: {"action": REPLACE, "png": "n.png"}}
    plan, lines = plan_multi_targets(targets, materials, choices)
    entry = plan["targets"]["ellie-hair-cloth.pak|0"]
    assert NORMAL in entry["replace"]
    assert layer not in entry["replace"]
    assert any("layer slot" in line for line in lines)


def test_a_material_whose_only_normal_is_normal03_still_gets_it():
    """The preference is per material, not a global ban on layer names."""
    layer = "g_tNdFetchNormal03Map"
    targets = [("ellie-hair-cloth.pak", 0), ("ellie-strand-hair.pak", 1)]
    rich = [_row(COLOR, "Colour", role="color"),
            _row(NORMAL, "Surface relief (normal)", role="normal")]
    poor = [_row(COLOR, "Colour", role="color"),
            _row(layer, "Surface relief, layer 3", role="normal")]
    materials = {"ellie-hair-cloth.pak|0": {"material": "a:m", "rows": rich},
                 "ellie-strand-hair.pak|1": {"material": "b:m", "rows": poor}}
    choices = {COLOR: {"action": REPLACE, "png": "c.png"},
               NORMAL: {"action": REPLACE, "png": "n.png"},
               layer: {"action": REPLACE, "png": "n.png"}}
    plan, _lines = plan_multi_targets(targets, materials, choices)
    assert plan["targets"]["ellie-strand-hair.pak|1"]["replace"][layer] == "n.png"
    assert NORMAL not in plan["targets"]["ellie-strand-hair.pak|1"]["replace"]


def test_the_third_export_map_is_the_surface_roughness_source():
    """Grace's hair exports colour, normal and metallic/roughness.

    The third PNG used to be ignored (only "Occlusion" mapped to role ao), so
    a one-click build shipped two of the owner's three maps and the hair kept
    the vanilla roughness.
    """
    assert ModBuildView._ROLE_OF_GLTF["Base colour"] == "color"
    assert ModBuildView._ROLE_OF_GLTF["Normal"] == "normal"
    assert ModBuildView._ROLE_OF_GLTF["Metallic / roughness"] == "ao"
    assert "Occlusion" not in ModBuildView._ROLE_OF_GLTF

    rows = [_row(COLOR, "Colour", role="color"),
            _row(NORMAL, "Surface relief (normal)", role="normal"),
            _row(SHARED, "Occlusion and roughness", role="ao"),
            _row(LAYER, "Layer: mud", role=None, recommend="neutralise")]
    targets, materials = _materials(n=1, rows=rows)
    union = slot_union(targets, materials)
    choices = default_choices(union, {"color": "c.png", "normal": "n.png",
                                      "ao": "mr.png"})
    assert choices[SHARED] == {"action": REPLACE, "png": "mr.png"}
    assert choices[COLOR]["png"] == "c.png"
    assert choices[NORMAL]["png"] == "n.png"


def test_the_automatic_plan_starts_from_the_same_defaults_as_the_dialog():
    targets, materials = _materials(n=2)
    roles = {"color": "c.png", "normal": "n.png", "ao": "mr.png"}
    auto = auto_material_plan(targets, materials, roles)
    rows, choices, per_target = default_plan(targets, materials, roles)
    plan, lines = plan_multi_targets(targets, materials, choices, per_target)
    assert auto["rows"] == rows
    assert auto["choices"] == choices
    assert auto["plan"] == plan
    assert auto["lines"] == lines
    assert len(plan["targets"]) == 2


def test_build_summary_labels_parts_paks_and_distinct_meshes():
    """17 parts / 5 PAK files / 9 distinct meshes are three different counts."""
    paks = ["ellie-hair-cloth.pak", "ellie-head.pak",
            "ellie-strand-hair-cloth.pak", "ellie-strand-hair-nocloth.pak",
            "ellie-strand-hair-tucked.pak"]
    subs = [7, 1, 3, 3, 3]
    targets = [(pak, i) for pak, n in zip(paks, subs) for i in range(n)]
    unique = []
    for pak, n in zip(paks, subs):
        for count in range(2 if n > 1 else 1):
            unique.append(({"extras": {"source_pak": pak}}, []))
    summary = build_summary(targets, unique)
    assert summary["parts"] == 17
    assert summary["paks"] == 5
    assert summary["distinct"] == 9
    assert summary["hidden"] == 8
    assert summary["by_pak"]["ellie-hair-cloth.pak"] == list(range(7))
    lines = pak_summary_lines(summary)
    assert len(lines) == 5
    assert any("ellie-head.pak — 1 part(s)" in line and "1 distinct" in line
               for line in lines)
    assert any("2 distinct mesh(es)" in line for line in lines)
