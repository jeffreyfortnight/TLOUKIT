import glob
import os
import sys

sys.path.insert(0, r"C:\TLOUKIT_WINDOWS_PORTABLE\src\blender_addon")
import bpy
import tloukit_bridge as T

T.register()
print("REGISTERED", len(T.classes), "classes")

cands = glob.glob(r"C:\Users\ItcyP\AppData\Local\Temp\tloukit-audit-*\Output\Game\*\characters\*\assets\scene.blend")
print("scenes:", len(cands))
bpy.ops.wm.open_mainfile(filepath=cands[-1])

parts = T._part_collections(bpy.context.scene)
print("PARTS", [c.name for c in parts])

mesh = next(o for o in bpy.context.scene.objects if o.type == "MESH")
bpy.ops.object.select_all(action="DESELECT")
mesh.select_set(True)
bpy.context.view_layer.objects.active = mesh
print("MESH", mesh.name, len(mesh.data.vertices))

r = bpy.ops.tloukit.check_weights()
print("CHECK", r, "|", bpy.context.scene.get("tloukit_report", "")[:300].replace("\n", " || "))

mats = [s.material for s in mesh.material_slots if s.material]
print("MATSTATUS", [(m.name[-24:], T._material_status(m)) for m in mats][:5])

if parts:
    r = bpy.ops.tloukit.isolate_part(collection=parts[0].name)
    print("ISOLATE", r, "hidden:", sum(1 for o in bpy.context.scene.objects if o.hide_get()))
    bpy.ops.tloukit.show_all()

bpy.ops.object.select_all(action="DESELECT")
first = next(o for o in bpy.context.scene.objects if o.type == "MESH")
first.select_set(True)
bpy.context.view_layer.objects.active = first
bpy.context.view_layer.update()
print("MARK", bpy.ops.tloukit.mark_for_export())

out = r"C:\TLOUKIT_WINDOWS_PORTABLE\docs\analysis\ui_review\addon_out"
bpy.context.scene.tloukit_out_dir = out
print("EXPORT", bpy.ops.tloukit.export_selection())
print("FILES", os.listdir(out) if os.path.isdir(out) else "none")
