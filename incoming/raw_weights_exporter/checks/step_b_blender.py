"""Step B: run inside Blender (headless) — build a skinned test mesh and export.

    blender.exe --background --factory-startup --python step_b_blender.py -- \
        points.json <out_dir> <addon_dir>

Writes selection.tloumesh (the new operator) and selection.glb (the existing
one) from the same mesh, so the two exports can be compared byte for byte.
"""
import json
import pathlib
import sys

import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
points_path, out_dir, addon_dir = args[0], args[1], args[2]
sys.path.insert(0, addon_dir)
import tloukit_bridge as TB          # noqa: E402

bpy.ops.wm.read_factory_settings(use_empty=True)
TB.register()

data = json.loads(pathlib.Path(points_path).read_text())
pos_game = np.asarray(data["positions"], dtype=np.float64)
indices = np.asarray(data["indices"], dtype=np.int64)
# game (Y-up) -> Blender (Z-up): the inverse of the export swizzle (x, z, -y)
verts = [(float(p[0]), float(-p[2]), float(p[1])) for p in pos_game]

arm_data = bpy.data.armatures.new("rig")
arm_ob = bpy.data.objects.new("rig", arm_data)
bpy.context.scene.collection.objects.link(arm_ob)
bpy.context.view_layer.objects.active = arm_ob
bpy.ops.object.mode_set(mode="EDIT")
for i in range(8):
    bone = arm_data.edit_bones.new("bone_%d" % i)
    bone.head = (0.0, 0.0, 0.1 * i)
    bone.tail = (0.0, 0.0, 0.1 * i + 0.05)
    # exactly what the glTF importer does with a joint node's extras
    bone["source_bone_index"] = 70 + i
bpy.ops.object.mode_set(mode="OBJECT")

me = bpy.data.meshes.new("test_mesh")
me.from_pydata(verts, [], [tuple(int(x) for x in indices[i:i + 3])
                           for i in range(0, len(indices), 3)])
me.update()
# a loose vertex: no face, no group — it never reaches the file, so it must not
# be able to fail the export
me.vertices.add(1)
me.vertices[-1].co = (0.0, 0.0, 0.0)
uv = me.uv_layers.new(name="UVMap")
# a UV that differs between the loops of one vertex: forces the exporter to
# split that vertex, which is what the raw export has to reproduce
for loop in me.loops:
    uv.data[loop.index].uv = ((loop.index % 5) / 5.0, loop.vertex_index / 100.0)

ob = bpy.data.objects.new("test_mesh", me)
bpy.context.scene.collection.objects.link(ob)
ob["tloukit_part"] = "test_mesh"
ob["source_pak"] = "ellie-body.pak"
ob["source_submesh"] = int(data["submesh"])
ob["source_lod"] = 0

rng = np.random.default_rng(11)
for i in range(8):
    ob.vertex_groups.new(name="bone_%d" % i)
for vi in range(len(verts)):
    count = 6 if vi % 2 == 0 else 8
    w = rng.random(count) + 0.05
    w /= w.sum()
    for k in range(count):
        ob.vertex_groups["bone_%d" % k].add([vi], float(w[k]), "REPLACE")

mod = ob.modifiers.new("Armature", "ARMATURE")
mod.object = arm_ob
ob.parent = arm_ob

scene = bpy.context.scene
scene.tloukit_out_dir = out_dir
scene.tloukit_apply_modifiers = False
bpy.context.view_layer.objects.active = ob
ob.select_set(True)

print("[step-b] export_raw ->", bpy.ops.tloukit.export_raw())
print("[step-b] export_selection ->", bpy.ops.tloukit.export_selection())
print("[step-b] report:", scene.get("tloukit_report", ""))
print("[step-b] verts %d, loops %d" % (len(me.vertices), len(me.loops)))
