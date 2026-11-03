import bpy, sys
bpy.ops.wm.open_mainfile(filepath=sys.argv[-1])
def walk(c, d=0):
    print("  " * d + f"[C] {c.name}  objs={len(c.objects)}")
    for ch in c.children:
        walk(ch, d + 1)
print("SCENE:", bpy.context.scene.name)
for c in bpy.context.scene.collection.children:
    walk(c)
print("--- objects ---")
for o in bpy.data.objects[:40]:
    cols = [c.name for c in o.users_collection]
    print(f"{o.type:8s} {o.name[:60]:60s} verts={len(o.data.vertices) if o.type=='MESH' else '-'} cols={cols}")
print("--- armatures ---")
for a in bpy.data.armatures:
    print(a.name, "bones", len(a.bones))
