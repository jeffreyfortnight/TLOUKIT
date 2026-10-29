"""Slot -> glTF channel rules (material_map) and the evidence behind them."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import material_map as MM  # noqa: E402


class PackTokenTests(unittest.TestCase):
    def test_tokens(self):
        self.assertEqual(MM.pack_tokens("g_tNdFetchPack_RO_AO_ME_01Map"), ("RO", "AO", "ME"))
        self.assertEqual(MM.pack_tokens("g_tNdFetchPack_AO_GN_01Map"), ("AO", "GN"))
        self.assertEqual(MM.pack_tokens("g_tNdFetchPack_RO_AO_ME_GN_HT_01Map"),
                         ("RO", "AO", "ME", "GN", "HT"))
        self.assertEqual(MM.pack_tokens("g_tNdFetchBaseColor01Map"), ())

    def test_ro_ao_me_channels(self):
        plan = {role: ch for role, ch, _ in MM.slot_plan("g_tNdFetchPack_RO_AO_ME_01Map")}
        # Measured on shipped data: R correlates 1.000 with the standalone
        # -roughness.tga, G is the smooth bright AO channel, B is bimodal on
        # the hunting knife (metalness).
        self.assertEqual(plan, {MM.ROUGHNESS: "r", MM.AO: "g", MM.METALNESS: "b"})

    def test_ao_only_pack_uses_red(self):
        plan = {role: ch for role, ch, _ in MM.slot_plan("g_tNdFetchPack_AO_GN_01Map")}
        self.assertEqual(plan, {MM.AO: "r"})

    def test_ro_without_me_has_no_metalness(self):
        plan = {role: ch for role, ch, _ in MM.slot_plan("g_tNdFetchPack_RO_AO_01Map")}
        self.assertEqual(plan, {MM.ROUGHNESS: "r", MM.AO: "g"})


class SlotRuleTests(unittest.TestCase):
    def test_skin_roughness_is_roughness(self):
        for slot in ("g_tNdFetchSkinRoughness01Map", "g_tNdFetchSkinRoughness02Map"):
            plan = MM.slot_plan(slot)
            self.assertEqual([(r, c) for r, c, _ in plan], [(MM.ROUGHNESS, "r")], slot)

    def test_head_slots(self):
        expect = {
            "g_tNdFetchBaseColor01Map": MM.BASE_COLOR,
            "g_tNdFetchNormal01Map": MM.NORMAL,
            "g_tNdFetchAo01Map": MM.AO,
            "g_tNdFetchTransparency01Map": MM.TRANSPARENCY,
        }
        for slot, role in expect.items():
            self.assertEqual(MM.slot_plan(slot)[0][0], role, slot)

    def test_eye_slots(self):
        self.assertEqual(MM.slot_plan("g_tNdFetchScleraColorMap")[0][0], MM.BASE_COLOR)
        self.assertEqual(MM.slot_plan("g_tNdFetchIrisColor01Map")[0][0], MM.IRIS)

    def test_layer_slots_are_not_primary(self):
        # 02..06 are blended layers (blood/dirt), not the base of the material.
        for slot in ("g_tNdFetchBaseColor02Map", "g_tNdFetchNormal03Map",
                     "g_tNdFetchLinearBlend02Map", "g_tLmBaseColor",
                     "g_tNdFetchThreshold02Map"):
            self.assertEqual(MM.slot_plan(slot), (), slot)
            self.assertFalse(MM.is_primary_slot(slot), slot)

    def test_unknown_pack_channels_are_reported(self):
        self.assertEqual(MM.unknown_pack_channels("g_tNdFetchPack_RO_AO_ME_GN_01Map"), ("GN",))
        self.assertEqual(MM.unknown_pack_channels("g_tNdFetchPack_RO_AO_ME_01Map"), ())


if __name__ == "__main__":
    unittest.main(verbosity=2)
