"""The multi-target material plan: every replaced submesh gets the maps, and the
old part's layer slots are blanked unless the modder says otherwise.

Owner report (2026-11-06): with 17 replaced submeshes the materials dialog only
covered one of them and the rest kept the original textures. The fan-out itself
already existed; what it lost was the layer-blank step that the single-target
dialog had, so the new geometry still showed the old part's mud/stitching/panels.
"""
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC / "app"))

from mod_build_view import plan_multi_targets  # noqa: E402

COLOR = "g_tNdFetchBaseColor01Map"
NORMAL = "g_tNdFetchNormal01Map"
LAYER = "g_tNdFetchMud01Map"
SHARED = "g_tNdFetchBaseColor02Map"


def _rows(shared_owner=None):
    return [
        dict(fetch=COLOR, role="color", editable=True, recommend="replace",
             shared_with=[], slot=3, label="Base colour"),
        dict(fetch=NORMAL, role="normal", editable=True, recommend="replace",
             shared_with=[], slot=7, label="Normal"),
        dict(fetch=LAYER, role=None, editable=True, recommend="neutralise",
             shared_with=[], slot=19, label="Mud layer"),
        dict(fetch=SHARED, role="color", editable=shared_owner is None,
             recommend="keep" if shared_owner else "replace",
             shared_with=[shared_owner] if shared_owner else [], slot=4,
             label="Base colour 2"),
    ]


def test_maps_land_on_every_target_and_layers_are_blanked():
    materials = {"a.pak|0": {"material": "ellie/hair:mat,a1", "rows": _rows()}}
    targets = [("a.pak", 0), ("missing.pak", 3)]
    plan, lines = plan_multi_targets(targets, materials,
                                     {"color": "c.png", "normal": "n.png"})
    entry = plan["targets"]["a.pak|0"]
    assert entry["replace"] == {COLOR: "c.png", NORMAL: "n.png"}
    assert entry["neutralise"] == [LAYER], "the old part's layer map must be blanked"
    assert "2 map(s)" in lines[0] and "1 layer(s) blanked" in lines[0]
    # A target whose material could not be read contributes nothing, and says so.
    assert "missing.pak|3" not in plan["targets"]
    assert "nothing applied" in lines[1]


def test_blanking_can_be_switched_off():
    materials = {"a.pak|0": {"material": "ellie/hair:mat,a1", "rows": _rows()}}
    plan, _lines = plan_multi_targets([("a.pak", 0)], materials,
                                      {"color": "c.png"}, blank_layers=False)
    assert "neutralise" not in plan["targets"]["a.pak|0"]


def test_a_slot_shared_with_a_material_outside_the_set_is_skipped():
    """Writing a shared key would repaint the other material; the plan names
    the miss instead of doing that."""
    materials = {"a.pak|0": {"material": "ellie/hair:mat,a1",
                             "rows": _rows(shared_owner="ellie/body:other,b2")}}
    plan, lines = plan_multi_targets([("a.pak", 0)], materials, {"color": "c.png"})
    # resolve_slot prefers BaseColor01Map, so ask only for the shared slot:
    plan2, lines2 = plan_multi_targets(
        [("a.pak", 0)],
        {"a.pak|0": {"material": "ellie/hair:mat,a1",
                     "rows": [dict(fetch=SHARED, role="color", editable=False,
                                   recommend="keep",
                                   shared_with=["ellie/body:other,b2"],
                                   slot=4, label="Base colour 2")]}},
        {"color": "c.png"})
    assert plan2["targets"] == {}, "a slot shared outside the set must be skipped"
    assert "skipped" in lines2[0]
    # Without the conflict the same role is applied.
    assert plan["targets"]["a.pak|0"]["replace"] == {COLOR: "c.png"}


def test_the_dialog_switch_controls_the_blank_step(qtbot, qapp):
    """Every visible control has to do something: the checkbox, the plan."""
    from PySide6.QtWidgets import QWidget

    from mod_build_view import MultiTargetsDialog

    host = QWidget()
    qtbot.addWidget(host)
    rows = [dict(fetch=COLOR, role="color", editable=True, recommend="replace",
                 shared_with=[], slot=3, label="Base colour"),
            dict(fetch=LAYER, role=None, editable=True, recommend="neutralise",
                 shared_with=[], slot=19, label="Mud layer")]
    dialog = MultiTargetsDialog(host, "scene.glb", [("a.pak", 0)],
                                {"a.pak|0": {"material": "m", "rows": rows}},
                                {"color": "c.png"})
    qtbot.addWidget(dialog)
    assert dialog.chk_blank.isChecked()
    assert dialog.plan()["targets"]["a.pak|0"]["neutralise"] == [LAYER]
    dialog.chk_blank.setChecked(False)
    assert "neutralise" not in dialog.plan()["targets"]["a.pak|0"]
