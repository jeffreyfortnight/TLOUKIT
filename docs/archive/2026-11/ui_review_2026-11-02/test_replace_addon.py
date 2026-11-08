"""Headless check of the TLOUKIT Bridge replace pipeline.

Runs on a real export: import the assembly GLB, import a foreign shoe GLB,
place it, join it, replace the game shoes, verify weights/identity/bones.
"""
import glob
import os
import sys

import bpy

sys.path.insert(0, r"C:\TLOUKIT_WINDOWS_PORTABLE\src\blender_addon")
import tloukit_bridge as T  # noqa: E402

T.register()
print("REGISTERED", len(T.classes))

bpy.ops.wm.read_factory_settings(use_empty=True)
glb = glob.glob(r"C:\TLOUKIT_WINDOWS_PORTABLE\TLOUKIT_Data\Output\Game\2026-11-02_204526_1793645094-d1d041\characters\*\assets\GLB\models\*.glb")[0]
bpy.ops.import_scene.gltf(filepath=glb)
print("IMPORTED_ASSEMBLY", len([o for o in bpy.context.scene.objects if o.type == 'MESH']))
bpy.ops.import_scene.gltf(filepath=r"C:\Users\ItcyP\Downloads\cybermods\video\source\raw\drcatherwood\feet\airjordan_euro\mesh\s1_drc_airjordan_euro_ma.glb")

donor = bpy.data.objects["intergalactic_jacket_shoes_lod0_LODShape0_shader0_merged_partition0"]
new = [o for o in bpy.context.scene.objects if o.name.startswith("submesh_0")]
print("NEW", [(o.name, len(o.data.vertices)) for o in new])

new[0].scale = (0.81,) * 3
new[0].location = (0.015, -0.079, 0.008)
new[1].scale = (0.81,) * 3
new[1].location = (-0.016, -0.088, 0.008)
bpy.context.view_layer.update()

bpy.ops.object.select_all(action='DESELECT')
for o in new:
    o.select_set(True)
bpy.context.view_layer.objects.active = new[0]
bpy.context.view_layer.update()
bpy.ops.object.join()
joined = bpy.context.active_object
print("JOINED", joined.name, len(joined.data.vertices), "mats", len(joined.data.materials))

from mathutils import Vector
def wbb(ob):
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return [round(min(v[i] for v in pts), 4) for i in range(3)], [round(max(v[i] for v in pts), 4) for i in range(3)]
BEFORE = wbb(joined)
print("BBOX_BEFORE", BEFORE)

# owner's case: the ACTIVE object is the user's mesh, not the game part
bpy.ops.object.select_all(action='DESELECT')
joined.select_set(True)
donor.select_set(True)
bpy.context.view_layer.objects.active = joined
bpy.context.view_layer.update()

mat = next((m for m in bpy.data.materials if m.use_nodes and any(n.type == "TEX_IMAGE" for n in m.node_tree.nodes)), None)
print("MATSTATUS", T._material_status(mat) if mat else "no material")
print("REPLACE", bpy.ops.tloukit.replace_part())
print("PROPS", {k: str(joined[k])[:60] for k in joined.keys() if k.startswith(('tloukit', 'source'))})
print("GROUPS", len(joined.vertex_groups), [g.name for g in joined.vertex_groups])
print("MODS", [(m.type, m.object.name if m.object else None) for m in joined.modifiers])
print("PARENT", joined.parent.name if joined.parent else None, "scale", tuple(round(x, 3) for x in joined.scale))
sums = [sum(g.weight for g in v.groups) for v in joined.data.vertices]
print("WEIGHT_SUM_BAD", sum(1 for s in sums if abs(s - 1) > 1e-3), "of", len(sums))
print("BBOX_AFTER", wbb(joined))
print("BBOX_SAME", wbb(joined) == BEFORE)
print("MATERIAL_KEPT", [s.material.name for s in joined.material_slots if s.material])
bpy.ops.object.select_all(action='DESELECT')
joined.select_set(True)
bpy.context.view_layer.objects.active = joined
print("PACK", bpy.ops.tloukit.pack_images())
print("PACKED_IMAGES", sum(1 for i in bpy.data.images if i.packed_file))
print("DONOR_HIDDEN", donor.hide_get(), "donor_part", donor.get("tloukit_part"))
print("REPORT", bpy.context.scene.get("tloukit_report", "")[:200].replace("\n", " | "))

bpy.ops.object.select_all(action='DESELECT')
joined.select_set(True)
bpy.context.view_layer.objects.active = joined
print("ISOLATE", bpy.ops.tloukit.isolate_bones())
arm = T._game_armature(bpy.context.scene)
print("VISIBLE_COLLECTIONS", [(c.name, c.is_visible, len(c.bones)) for c in arm.data.collections])

bpy.context.scene.tloukit_markers = True
mk = [pb for pb in arm.pose.bones if pb.custom_shape]
print("MARKER_BONES", len(mk), [pb.name for pb in mk][:5])
print("MARKER_SIZE", tuple(round(x, 3) for x in mk[0].custom_shape_scale_xyz) if mk else None)
bpy.context.scene.tloukit_marker_size = 0.07
print("MARKER_RESIZED", tuple(round(x, 3) for x in mk[0].custom_shape_scale_xyz) if mk else None)
bpy.context.scene.tloukit_markers = False
print("MARKERS_OFF", sum(1 for pb in arm.pose.bones if pb.custom_shape))
bpy.context.scene.tloukit_bone_display = 'STICK'
print("DISPLAY", arm.data.display_type, "in_front", arm.show_in_front)
print("SHOW_ALL", bpy.ops.tloukit.show_all_bones(), [c.name for c in arm.data.collections])

bpy.context.scene.tloukit_out_dir = r"C:\TLOUKIT_WINDOWS_PORTABLE\docs\analysis\ui_review\addon_out2"
print("EXPORT", bpy.ops.tloukit.export_selection())
print("FILES", sorted(os.listdir(r"C:\TLOUKIT_WINDOWS_PORTABLE\docs\analysis\ui_review\addon_out2")))
print("MARKER_IN_EXPORT", "TLOUKIT_joint_marker" in open(
    r"C:\TLOUKIT_WINDOWS_PORTABLE\docs\analysis\ui_review\addon_out2\tloukit_bridge_manifest.json",
    encoding="utf-8").read())
