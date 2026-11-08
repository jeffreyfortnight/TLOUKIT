import bpy, sys, os
bpy.ops.wm.open_mainfile(filepath=sys.argv[-1])
for mat in sorted(bpy.data.materials, key=lambda m: m.name):
    if not mat.use_nodes:
        continue
    imgs = [n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
    sizes = sorted({tuple(i.size) for i in imgs})
    bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    bc = tuple(round(v, 3) for v in bsdf.inputs['Base Color'].default_value) if bsdf else None
    alpha_in = None
    if bsdf:
        alpha_in = bsdf.inputs['Alpha'].default_value
        linked = bsdf.inputs['Alpha'].is_linked
    else:
        linked = False
    print(f"{mat.name[:58]:58s} imgs={len(imgs):2d} sizes={sizes} alpha_linked={linked} blend={getattr(mat,'blend_method','-')} bc={bc}")
