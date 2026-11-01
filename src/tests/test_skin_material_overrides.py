"""2026-10-29: crossover-skin material swaps (game alias -> export).

The game's `dc1/look2/characters.bin` names, for each crossover skin, one exact
part PAK and an ordered `default material -> skin material` list. These tests
pin the three things that can silently ship the base look instead of the skin:

1. `material_export._apply_material_overrides` replaces only the bindings of the
   *named* source PAK, keeps submesh/LOD context, and raises instead of falling
   back to the base material;
2. `ui_main.Main._resolve_material_overrides` hands a record to the GLB that
   actually came from that PAK (and to assemblies of the same archive set);
3. the real game table still resolves for every playable crossover alias.

The live-data class skips itself when the game is not installed.
"""
import json
import pathlib
import sys
import pytest
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))

import material_export as ME  # noqa: E402

DEFAULT = "objects/characters/ellie-t1x/parts/ellie-shirt-01/ellie-shirt-01:default"
SKIN = "objects/characters/ellie-t1x/parts/ellie-shirt-01/ellie-shirt-fantavision:default"


def _row(source, material, submesh, lod=0, slot="BaseColor01", role="BaseColor"):
    return {"source": source, "material": material, "key": "0x%016X" % (hash(submesh) & 0xFFFFFFFF),
            "slot": slot, "role": role,
            "data": json.dumps({"submesh": submesh, "submeshes": [submesh],
                                "source_path": submesh + "|x", "index": 3, "lod": lod,
                                "lods": [lod], "material": material})}


class _FakeCatalog:
    """Only the surface `_apply_material_overrides` uses."""

    def __init__(self, named):
        self.named = named
        self.calls = []

    def named_materials(self, sid, names):
        self.calls.append((sid, tuple(names)))
        wanted = {str(n).split(",", 1)[0] for n in names}
        return {k: v for k, v in self.named.items() if k in wanted}


class ApplyOverrideTests(unittest.TestCase):
    def test_replaces_only_the_named_source_pak(self):
        cat = _FakeCatalog({SKIN: [_row("sid-body", SKIN, "body_shirt", slot="BaseColor01")]})
        bindings = [_row("sid-body", DEFAULT, "body_shirt"),
                    _row("sid-hoodie", DEFAULT, "hoodie_shirt")]
        out = ME._apply_material_overrides(cat, bindings, [{
            "source_id": "sid-body", "defaults": (DEFAULT,), "skins": (SKIN,),
            "source": "test alias"}])
        # The hoodie PAK reuses the same default material and must stay intact.
        self.assertEqual([b["material"] for b in out if b["source"] == "sid-hoodie"], [DEFAULT])
        body = [b for b in out if b["source"] == "sid-body"]
        self.assertEqual([b["material"] for b in body], [SKIN])
        self.assertEqual(json.loads(body[0]["data"])["material_override"]["skin"], SKIN)

    def test_keeps_submesh_and_lod_context_in_order(self):
        cat = _FakeCatalog({SKIN: [_row("sid", SKIN, "unused", slot="BaseColor01"),
                                   _row("sid", SKIN, "unused", slot="Normal01",
                                        role="Normal")]})
        bindings = [_row("sid", DEFAULT, "shirt_lod0", lod=0),
                    _row("sid", DEFAULT, "shirt_lod1", lod=1)]
        out = ME._apply_material_overrides(cat, bindings, [{
            "source_id": "sid", "defaults": (DEFAULT,), "skins": (SKIN,), "source": "t"}])
        # Every skin texture row is duplicated for every submesh/LOD context the
        # replaced material covered: 2 contexts x 2 slots.
        self.assertEqual(len(out), 4)
        contexts = sorted((json.loads(b["data"])["submesh"], json.loads(b["data"])["lod"])
                          for b in out)
        self.assertEqual(contexts, [("shirt_lod0", 0), ("shirt_lod0", 0),
                                    ("shirt_lod1", 1), ("shirt_lod1", 1)])
        self.assertEqual(sorted(b["slot"] for b in out),
                         ["BaseColor01", "BaseColor01", "Normal01", "Normal01"])
        self.assertTrue(all(b["material"] == SKIN for b in out))

    def test_missing_default_material_keeps_the_base_and_reports_it(self):
        cat = _FakeCatalog({SKIN: [_row("sid", SKIN, "x")]})
        unresolved = []
        out = ME._apply_material_overrides(
            cat, [_row("sid", "some-other:default", "x")],
            [{"source_id": "sid", "defaults": (DEFAULT,), "skins": (SKIN,), "source": "t"}],
            unresolved=unresolved)
        self.assertEqual([b["material"] for b in out], ["some-other:default"])
        self.assertEqual(len(unresolved), 1)
        self.assertIn("not used by its source PAK", unresolved[0]["reason"])

    def test_missing_skin_material_keeps_the_base_and_reports_it(self):
        # Real case: ellie-seattle-yellow names seattle-jacket-yellow:default for
        # ellie-seattle-hoodie-nocloth.pak, which only contains the base jacket.
        cat = _FakeCatalog({})  # named_materials returns nothing
        unresolved = []
        out = ME._apply_material_overrides(
            cat, [_row("sid", DEFAULT, "x")],
            [{"source_id": "sid", "defaults": (DEFAULT,), "skins": (SKIN,), "source": "t"}],
            unresolved=unresolved)
        self.assertEqual([b["material"] for b in out], [DEFAULT])
        self.assertEqual(len(unresolved), 1)
        self.assertIn("absent from its source PAK", unresolved[0]["reason"])
        self.assertEqual(unresolved[0]["skin"], SKIN)

    def test_override_for_absent_source_is_ignored(self):
        cat = _FakeCatalog({SKIN: [_row("other", SKIN, "x")]})
        bindings = [_row("sid", DEFAULT, "x")]
        out = ME._apply_material_overrides(
            cat, bindings, [{"source_id": "not-in-this-export",
                             "defaults": (DEFAULT,), "skins": (SKIN,), "source": "t"}])
        self.assertEqual(out, bindings)
        self.assertEqual(cat.calls, [])

    def test_unbalanced_lists_are_rejected(self):
        cat = _FakeCatalog({SKIN: [_row("sid", SKIN, "x")]})
        with self.assertRaises(ValueError):
            ME._apply_material_overrides(
                cat, [_row("sid", DEFAULT, "x")],
                [{"source_id": "sid", "defaults": (DEFAULT,), "skins": (SKIN, SKIN),
                  "source": "t"}])


class ResolveOverrideRoutingTests(unittest.TestCase):
    """Which GLB may receive a record — decided before any texture work."""

    @staticmethod
    def _main():
        import ui_main
        return ui_main

    def setUp(self):
        self.overrides = {("sp-common.psarc", "actor97/ellie14-iconic-body.pak"):
                          {"defaults": (DEFAULT,), "skins": (SKIN,), "source": "t"}}
        self.sids = {
            ("C:/game/sp-common.psarc", "actor97/ellie14-iconic-body.pak"): "sid-body",
            ("C:/game/sp-common.psarc", "actor97/ellie-head.pak"): "sid-head",
        }
        self.stems = {"ellie14-iconic-body.pak":
                      ("C:/game/sp-common.psarc", "actor97/ellie14-iconic-body.pak"),
                      "ellie-head.pak":
                      ("C:/game/sp-common.psarc", "actor97/ellie-head.pak")}

    def _resolve(self, path, owners, sources):
        return self._main()._resolve_material_overrides(
            pathlib.Path(path), owners, self.overrides, self.sids, self.stems, sources)

    def test_part_glb_from_the_named_pak_gets_the_record(self):
        got = self._resolve("/out/GLB/ellie14-iconic-body.glb", {"C:/game/sp-common.psarc"},
                            {"/out/GLB/ellie14-iconic-body.glb": "ellie14-iconic-body.pak"})
        self.assertEqual([g["source_id"] for g in got], ["sid-body"])
        self.assertEqual(got[0]["skins"], (SKIN,))

    def test_sibling_pak_of_the_same_archive_is_untouched(self):
        got = self._resolve("/out/GLB/ellie-head.glb", {"C:/game/sp-common.psarc"},
                            {"/out/GLB/ellie-head.glb": "ellie-head.pak"})
        self.assertEqual(got, [])

    def test_assembly_of_the_archive_gets_the_record(self):
        got = self._resolve("/out/GLB/models/Ellie_LOD0.glb",
                            {"C:/game/sp-common.psarc"},
                            {"/out/GLB/models/Ellie_LOD0.glb": "*"})
        self.assertEqual([g["source_id"] for g in got], ["sid-body"])

    def test_cross_archive_character_assembly_gets_the_record(self):
        got = self._resolve("/out/characters/Look/assets/GLB/models/Look_LOD0.glb",
                            {"C:/game/sp-common.psarc", "C:/game/common.psarc"}, {})
        self.assertEqual([g["source_id"] for g in got], ["sid-body"])

    def test_untracked_part_copy_is_not_treated_as_an_assembly(self):
        got = self._resolve("/out/characters/Look/assets/GLB/ellie-head.glb",
                            {"C:/game/sp-common.psarc"}, {})
        self.assertEqual(got, [])


class UiPlumbingContractTests(unittest.TestCase):
    """The resolved list must actually reach `augment_glb`."""

    def test_augment_is_called_with_material_overrides(self):
        src = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
        self.assertIn("material_overrides=resolved", src)
        self.assertIn("part_sources=part_sources", src)

    def test_character_set_copy_keeps_its_source_pak(self):
        # The character folder holds a copy of the same part GLB; without the
        # source PAK only the archives/ copy got the skin material and the
        # complete set shipped the base look beside it.
        src = (ROOT / "app" / "ui_main.py").read_text(encoding="utf-8")
        self.assertIn('part_sources[d2] = g["source_pak"]', src)

    def test_augment_glb_accepts_the_argument(self):
        import inspect
        params = inspect.signature(ME.augment_glb).parameters
        self.assertIn("material_overrides", params)
        self.assertIsNone(params["material_overrides"].default)


@pytest.mark.game
class CrossoverAliasRealDataTests(unittest.TestCase):
    """The shipped table, read through the production parser."""

    @classmethod
    def setUpClass(cls):
        import game_locator as GL
        root, _how = GL.detect_root("")
        cls.db = None
        cls.playable = []
        cls.looks = {}
        if not root:
            return
        from archive_io import Archive
        import look_database as LD
        # detect_root() returns the game's `build/pc/main` folder; older call
        # sites pass the game root. Accept both, then fall back to a glob.
        bin_psarc = next((p for p in (pathlib.Path(root) / "bin.psarc",
                                      pathlib.Path(root) / "build/pc/main/bin.psarc",
                                      *sorted(pathlib.Path(root).glob("**/bin.psarc")))
                          if p.is_file()), None)
        if bin_psarc is None:
            return
        arc = Archive(bin_psarc)
        try:
            e = arc.entry("dc1/look2/characters.bin")
            cls.db = LD.LookDatabase(e.read(0, e.size))
            cls.looks = {l["name"] for l in cls.db.looks()}
            for name in ("dc1/level-sets/level-sets-menu.json",
                         "dc1/level-sets/level-sets-rogue.json"):
                try:
                    ent = arc.entry(name)
                    text = ent.read(0, ent.size).decode("utf-8", "replace")
                except Exception:
                    continue
                for line in text.splitlines():
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    for item in (obj if isinstance(obj, list) else [obj]):
                        if isinstance(item, dict) and \
                                item.get("name") == "t2r-lvl-rogue-playable-character-looks":
                            for look in item.get("looks") or []:
                                if look not in cls.playable:
                                    cls.playable.append(look)
        finally:
            arc.close()

    def setUp(self):
        if self.db is None:
            self.skipTest("game bin.psarc not available")

    def test_every_crossover_alias_resolves_without_raising(self):
        aliases = [n for n in self.playable if n not in self.looks]
        self.assertEqual(len(aliases), 26, aliases)
        for name in aliases:
            with self.subTest(alias=name):
                info = self.db.alias_details(name)
                self.assertIsNotNone(info, name)
                self.assertIn(info["base"], self.looks, name)
                for part in info["parts"]:
                    defaults, skins = part["default_materials"], part["skin_materials"]
                    if defaults and skins:
                        self.assertEqual(len(defaults), len(skins), part["name"])

    def test_no_default_binding_means_no_material_layout(self):
        # ellie-seattle-yellow alias, part 0xCA928 (ellie-seattle-hoodie-yellow-cloth):
        # +0x58 == 0 and +0x60 is an unrelated name pointer. It must read as
        # "no two-list layout" instead of a broken binding.
        info = self.db.alias_details("ellie-seattle-yellow")
        self.assertIsNotNone(info)
        for part in info["parts"] + info["cloth_parts"]:
            if part["offset"] == 0xCA928:
                self.assertIsNone(part["default_materials"])
                self.assertIsNone(part["skin_materials"])
                break
        else:
            self.skipTest("hoodie part offset moved in this game build")

    def test_renderable_and_cloth_arrays_are_different_kinds(self):
        # +0x10 = renderable parts, +0x20 = cloth-simulation attachments.
        # The shipped table separates them cleanly: every +0x20 name ends in
        # "-cloth", no +0x10 name does.
        checked = 0
        for name in (n for n in self.playable if n not in self.looks):
            info = self.db.alias_details(name)
            for part in info["cloth_parts"]:
                self.assertTrue(part["name"].endswith("-cloth"), (name, part["name"]))
            for part in info["parts"]:
                self.assertFalse(part["name"].endswith("-cloth"), (name, part["name"]))
            checked += 1
        self.assertEqual(checked, 26)

    def test_the_game_itself_lists_both_hood_states(self):
        # Not our invention: the regular `ellie-seattle` look carries hoodie-up
        # and hoodie-nocloth at the same time, so a static export showing both is
        # faithful to the table.
        look = next((l for l in self.db.looks() if l["name"] == "ellie-seattle"), None)
        self.assertIsNotNone(look)
        hoods = {p for p in look["parts"] if "hoodie" in p}
        self.assertIn("ellie-seattle-hoodie-up", hoods)
        self.assertIn("ellie-seattle-hoodie-nocloth", hoods)

    def test_playable_aliases_carry_50_ordered_replacements(self):
        total = 0
        with_overrides = 0
        for name in (n for n in self.playable if n not in self.looks):
            info = self.db.alias_details(name)
            n_pairs = sum(len(p["default_materials"])
                          for p in info["parts"]
                          if p["default_materials"] and p["skin_materials"])
            total += n_pairs
            with_overrides += bool(n_pairs)
        self.assertEqual(with_overrides, 26)
        self.assertEqual(total, 50)

    def test_fantavision_swaps_the_iconic_shirt(self):
        info = self.db.alias_details("ellie-iconic14-fantavision")
        self.assertEqual(info["base"], "ellie-iconic14-alt-skin")
        pairs = [(d, s) for p in info["parts"]
                 for d, s in zip(p["default_materials"] or [], p["skin_materials"] or [])]
        self.assertIn((DEFAULT, SKIN), pairs)
        self.assertEqual(len(pairs), 1)


if __name__ == "__main__":
    unittest.main()
