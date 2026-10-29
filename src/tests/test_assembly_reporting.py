"""Do not list irrelevant character assemblies as skipped for another character."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import glb_export as GX


def test_ellie_only_selection_does_not_report_joel_assemblies():
    found = GX.relevant_assemblies({"ellie-arms", "ellie-body", "ellie-head"})
    names = {name for name, _parts in found}
    # Joel recipes must stay irrelevant for an Ellie-only selection…
    assert not any(name.startswith("Joel_") for name in names)
    # …but the Ellie recipe is relevant and incomplete (missing ellie-hair-cloth).
    assert "Ellie_Default_LOD0" in names


def test_partial_joel_selection_reports_only_assemblies_that_use_selected_parts():
    found = GX.relevant_assemblies({"joel-body", "joel-head", "joel-hair-cloth"})
    names = {name for name, _parts in found}
    assert "Joel_Default_LOD0" in names
    assert "Joel_Backpack_LOD0" in names
    assert "Joel_Tracking_LOD0" in names
    assert all(set(parts) & {"joel-body", "joel-head", "joel-hair-cloth"} for _, parts in found)


def test_full_character_assembly_requires_all_declared_components():
    full = {"joel-body", "joel-pants", "joel-head", "joel-jacket-nocloth", "joel-hair-cloth"}
    recipe = dict(GX.relevant_assemblies(full))["Joel_Default_LOD0"]
    assert set(recipe).issubset(full)
