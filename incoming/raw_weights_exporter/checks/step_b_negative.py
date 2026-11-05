"""Negative check: a weighted group whose bone has no source_bone_index must
stop the export (and write nothing)."""
import pathlib
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
out_dir, addon_dir = args[0], args[1]
sys.path.insert(0, addon_dir)
import tloukit_bridge as TB          # noqa: E402

bpy.ops.wm.read_factory_settings(use_empty=True)
TB.register()

arm_data = bpy.data.armatures.new("rig")
arm_ob = bpy.data.objects.new("rig", arm_data)
bpy.context.scene.collection.objects.link(arm_ob)
bpy.context.view_layer.objects.active = arm_ob
bpy.ops.object.mode_set(mode="EDIT")
for i in range(2):
    bone = arm_data.edit_bones.new("bone_%d" % i)
    bone.head = (0.0, 0.0, 0.1 * i)
    bone.tail = (0.0, 0.0, 0.1 * i + 0.05)
    if i == 0:                      # bone_1 deliberately has no game index
        bone["source_bone_index"] = 70
bpy.ops.object.mode_set(mode="OBJECT")

me = bpy.data.meshes.new("mesh")
me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
me.update()
me.uv_layers.new(name="UVMap")
ob = bpy.data.objects.new("mesh", me)
bpy.context.scene.collection.objects.link(ob)
ob["tloukit_part"] = "mesh"
ob["source_pak"] = "ellie-body.pak"
ob["source_submesh"] = 0
for name, weight in (("bone_0", 0.5), ("bone_1", 0.5)):
    ob.vertex_groups.new(name=name).add([0, 1, 2], weight, "REPLACE")
ob.modifiers.new("Armature", "ARMATURE").object = arm_ob

scene = bpy.context.scene
scene.tloukit_out_dir = out_dir
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
print("[negative] export_raw ->", bpy.ops.tloukit.export_raw())
print("[negative] report:", scene.get("tloukit_report", ""))
print("[negative] file exists:", pathlib.Path(out_dir, "selection.tloumesh").exists())
