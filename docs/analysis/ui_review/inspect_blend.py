import bpy, sys, os
path = sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=path)
print("OBJECTS", len(bpy.data.objects))
print("COLLECTIONS", len(bpy.data.collections))
print("MATERIALS", len(bpy.data.materials))
print("IMAGES", len(bpy.data.images))
missing = []
for im in bpy.data.images:
    if im.name == "Render Result":
        continue
    p = bpy.path.abspath(im.filepath) if im.filepath else ""
    ok = bool(p) and os.path.isfile(p)
    if not ok and not im.packed_file:
        missing.append((im.name, im.filepath, tuple(im.size)))
print("MISSING_UNPACKED", len(missing))
for m in missing[:20]:
    print("  MISS", m)
# material node summary
noimg = []
for mat in bpy.data.materials:
    if not mat.use_nodes:
        continue
    imgs = [n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
    if not imgs:
        noimg.append(mat.name)
print("MATERIALS_WITHOUT_IMAGE", len(noimg))
for n in noimg[:20]:
    print("  NOIMG", n)
