"""Headless check of the Bridge add-on pairing and bone binding.

Run: blender --background --python test_addon_pairs.py
Prints PASS/FAIL lines and exits non-zero on failure.
"""
import json
import pathlib
import sys
import tempfile

import bpy
from mathutils import Vector

ADDON = pathlib.Path(r"C:\TLOUKIT_WINDOWS_PORTABLE\src\blender_addon")
sys.path.insert(0, str(ADDON))
import tloukit_bridge as TB  # noqa: E402

TB.register()

FAILS = []


def check(name, ok, detail=""):
    print("%-4s %s%s" % ("PASS" if ok else "FAIL", name,
                         ("  — " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def cube(name, location, size=0.2):
    bpy.ops.mesh.primitive_cube_add(size=size, location=location)
    ob = bpy.context.active_object
    ob.name = name
    return ob


def game_part(name, location, pak, submesh):
    ob = cube(name, location)
    ob["source_pak"] = pak
    ob["source_submesh"] = submesh
    ob["source_lod"] = 0
    return ob


def make_rig():
    arm_data = bpy.data.armatures.new("rig")
    arm = bpy.data.objects.new("rig", arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in enumerate(("root", "hand.L", "hand.R")):
        bone = arm_data.edit_bones.new(name)
        bone.head = Vector((i * 0.5, 0, 0))
        bone.tail = Vector((i * 0.5, 0, 0.3))
    bpy.ops.object.mode_set(mode="OBJECT")
    return arm


def select(objs, active=None):
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = active or objs[0]


def run_replace():
    bpy.ops.tloukit.replace_part()


# ---------------------------------------------------------------- scenario 1
reset()
rig = make_rig()
parts = [game_part("part_%d" % i, (i * 1.0, 0, 1), "ellie-arms.pak", i)
         for i in range(3)]
users = [cube("jordan_%d" % i, (i * 1.0, 0, 1)) for i in range(4)]
select(users + parts, users[0])
bpy.ops.tloukit.auto_pair()
remembered = [u.get("tloukit_target") for u in users]
check("auto-pair remembers three targets",
      sum(1 for r in remembered if r) == 3, str(remembered))
check("the fourth mesh stays unpaired", remembered.count(None) == 1)

select(users + parts, users[0])
run_replace()
replaced = [u for u in users if u.get("source_pak")]
check("four meshes against three parts replaces three",
      len(replaced) == 3, "%d replaced" % len(replaced))
check("each replaced mesh carries its own submesh",
      sorted(int(u["source_submesh"]) for u in replaced) == [0, 1, 2],
      str(sorted(int(u["source_submesh"]) for u in replaced)))
check("the donor is hidden", all(p.hide_get() for p in parts))
check("the unpaired mesh is untouched",
      users[remembered.index(None)].get("source_pak") is None)

# ---------------------------------------------------------------- scenario 2
reset()
rig = make_rig()
parts = [game_part("part_%d" % i, (i * 1.0, 0, 1), "ellie-body.pak", i)
         for i in range(2)]
a = cube("a", (5.0, 0, 1))      # far from every part on purpose
b = cube("b", (0.05, 0, 1))
select([a, parts[1]], a)
bpy.ops.tloukit.pair_target()
check("hand pairing is stored", a.get("tloukit_target") == parts[1].name,
      str(a.get("tloukit_target")))
select([a, b] + parts, a)
run_replace()
check("hand pairing wins over distance", int(a.get("source_submesh", -1)) == 1,
      "submesh %s" % a.get("source_submesh"))
check("the second mesh takes the remaining part",
      int(b.get("source_submesh", -1)) == 0, "submesh %s" % b.get("source_submesh"))

# ---------------------------------------------------------------- scenario 3
reset()
rig = make_rig()
prop = cube("backpack", (0, 0, 1.2), size=0.4)
bpy.context.scene.tloukit_bone = "hand.R"
select([prop], prop)
bpy.ops.tloukit.bind_to_bone()
groups = [g.name for g in prop.vertex_groups]
check("bind to bone creates exactly one group", groups == ["hand.R"], str(groups))
weights = [g.weight for v in prop.data.vertices for g in v.groups]
check("every vertex weighs 1.0", weights and all(abs(w - 1.0) < 1e-6 for w in weights),
      "%d vertices" % len(weights))
mods = [m for m in prop.modifiers if m.type == "ARMATURE" and m.object is rig]
check("armature modifier points at the rig", bool(mods))
check("the bone name is remembered on the object", prop.get("tloukit_bone") == "hand.R")

# a prop bound to a bone can still be exported as a replacement target
part = game_part("part_x", (0, 0, 1.2), "ellie-body.pak", 7)
select([prop, part], prop)
bpy.ops.tloukit.pair_target()
select([prop, part], prop)
run_replace()
check("a bone-bound prop replaces its target",
      int(prop.get("source_submesh", -1)) == 7, "submesh %s" % prop.get("source_submesh"))

# ---------------------------------------------------------------- scenario 5
# An edited original part (sculpted pants) is exported as-is: no Replace.
reset()
rig = make_rig()
pants = game_part("pants", (0, 0, 1), "ellie-body.pak", 2)
select([pants], pants)
bpy.ops.tloukit.mark_for_export()
out5 = pathlib.Path(tempfile.mkdtemp()) / "edited"
out5.mkdir()
bpy.context.scene.tloukit_out_dir = str(out5)
bpy.ops.tloukit.export_selection()
glb5 = out5 / "selection.glb"
check("an edited original exports without Replace", glb5.is_file())
if glb5.is_file():
    import struct as _struct
    raw = glb5.read_bytes()
    length = _struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + length])
    extras = [(n.get("extras") or {}) for n in doc.get("nodes", []) if n.get("mesh") is not None]
    check("it keeps the part identity",
          any(e.get("source_pak") == "ellie-body.pak" and e.get("source_submesh") == 2
              for e in extras), str(extras))

# ---------------------------------------------------------------- scenario 4
reset()
rig = make_rig()
parts = [game_part("part_%d" % i, (i * 1.0, 0, 1), "ellie-body.pak", 10 + i)
         for i in range(3)]
one = cube("leggings", (0.05, 0, 1))
select([one] + parts, one)
bpy.ops.tloukit.replace_many()
replaced = [o for o in bpy.data.objects if o.type == "MESH" and o.get("tloukit_replaces")]
check("one mesh covers three parts", len(replaced) == 3, "%d meshes" % len(replaced))
check("every copy has its own submesh",
      sorted(int(o["source_submesh"]) for o in replaced) == [10, 11, 12],
      str(sorted(int(o["source_submesh"]) for o in replaced)))
check("every copy is marked for export",
      all(o.get("tloukit_part") for o in replaced))
check("the donors are hidden", all(p.hide_get() for p in parts))

# ---------------------------------------------------------------- export
out = pathlib.Path(tempfile.mkdtemp()) / "export"
out.mkdir()
bpy.context.scene.tloukit_out_dir = str(out)
select([prop], prop)
bpy.ops.tloukit.mark_for_export()
bpy.ops.tloukit.export_selection()
glb = out / "selection.glb"
check("the export writes a GLB", glb.is_file())
if glb.is_file():
    import struct
    raw = glb.read_bytes()
    length = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + length])
    nodes = [n for n in doc.get("nodes", []) if n.get("mesh") is not None]
    extras = [n.get("extras") or {} for n in nodes]
    check("the GLB carries the target identity",
          any(e.get("source_pak") == "ellie-body.pak" and e.get("source_submesh") == 7
              for e in extras), str(extras))
    prims = [p for m in doc.get("meshes", []) for p in m.get("primitives", [])]
    check("the GLB carries skin weights",
          bool(prims) and all("JOINTS_0" in p.get("attributes", {})
                              and "WEIGHTS_0" in p.get("attributes", {})
                              for p in prims),
          str([sorted(p.get("attributes", {})) for p in prims]))

print("\n%d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
