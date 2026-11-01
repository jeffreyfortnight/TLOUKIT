"""Build a lineup from assembled character GLBs and screenshot it.

Runs in a SEPARATE Blender instance (never the owner's session):

    blender.exe --factory-startup --python tools/lineup_scene.py -- \
        --out <folder> --item "Ellie — Default=<path>/Ellie_LOD0.glb" ...

The GLBs are the app's own assembled ``models/<Assembly>_LOD0.glb`` (one file per
character, materials embedded). Characters are lined up along X with name labels,
lit by three area lights, and captured as ``lineup_material.png`` (Material
Preview) and ``lineup_solid.png`` (Solid).

``--nodes <scene.blend>`` instead opens one exported character scene, shows the
Shader Editor and writes ``lineup_nodes.png`` — that is the rebuilt node graph,
which is what "are the nodes laid out well" refers to.
"""
import os
import sys

import bpy
from mathutils import Vector

OUT = None
ITEMS = []
NODES_BLEND = None
STATE = {"stage": 0}


def args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    out, items, nodes, i = None, [], None, 0
    while i < len(argv):
        if argv[i] == "--out":
            out = argv[i + 1]; i += 2; continue
        if argv[i] == "--item":
            raw = argv[i + 1]
            label, path = raw.split("=", 1)
            items.append((label, path)); i += 2; continue
        if argv[i] == "--nodes":
            nodes = argv[i + 1]; i += 2; continue
        i += 1
    return out, items, nodes


def build_lineup(out, items):
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    dx = 0.0
    for label, path in items:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=path)
        new = [o for o in bpy.data.objects if o not in before]
        for o in new:
            if o.parent is None:
                o.location.x += dx
        text = bpy.data.curves.new(type="FONT", name="label")
        text.body = label
        text.align_x = 'CENTER'
        text.size = 0.11
        tobj = bpy.data.objects.new("label_" + label, text)
        tobj.location = (dx, 0.0, 2.05)
        tobj.rotation_euler = (1.5708, 0.0, 0.0)
        scene.collection.objects.link(tobj)
        print(f"placed {label}: {len(new)} objects at x={dx:.2f}", flush=True)
        dx += 1.35

    cam_data = bpy.data.cameras.new("LineupCam")
    cam = bpy.data.objects.new("LineupCam", cam_data)
    scene.collection.objects.link(cam)
    centre = Vector(((dx - 1.35) / 2.0, 0.0, 0.95))
    cam.location = centre + Vector((0.0, -6.0, 0.05))
    cam.rotation_euler = (1.5708, 0.0, 0.0)
    cam_data.lens = 40
    scene.camera = cam

    for loc, energy, size in (((-3.0, -3.0, 3.2), 900, 3.0),
                              ((3.0, -2.0, 2.6), 500, 2.5),
                              ((0.0, 3.0, 3.0), 700, 3.0)):
        light = bpy.data.lights.new("Key", type='AREA')
        light.energy = energy
        light.size = size
        obj = bpy.data.objects.new("Key", light)
        obj.location = loc
        obj.rotation_euler = (centre - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        scene.collection.objects.link(obj)

    world = bpy.data.worlds.new("LineupWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.05, 0.05, 0.055, 1)
    bg.inputs[1].default_value = 1.0
    scene.world = world
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "lineup.blend"))
    print("saved lineup.blend", flush=True)


def shot(name):
    path = os.path.join(OUT, name)
    try:
        bpy.ops.screen.screenshot(filepath=path)
        print("shot", path, flush=True)
    except Exception as ex:
        print("screenshot failed", name, ex, flush=True)


def ui_lineup():
    win = bpy.context.window
    screen = win.screen
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None)
    if area is None:
        return None
    area.spaces.active.shading.type = 'MATERIAL'
    area.spaces.active.region_3d.view_perspective = 'CAMERA'
    bpy.context.view_layer.update()
    shot("lineup_material.png")
    area.spaces.active.shading.type = 'SOLID'
    bpy.context.view_layer.update()
    shot("lineup_solid.png")
    return None


def ui_nodes():
    win = bpy.context.window
    screen = win.screen
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None)
    if area:
        area.spaces.active.shading.type = 'MATERIAL'
        try:
            with bpy.context.temp_override(window=win, area=area, screen=screen):
                bpy.ops.screen.area_split(direction='VERTICAL', factor=0.55)
        except Exception as ex:
            print("split failed:", ex)
    nodes = next((a for a in screen.areas if a.type == 'NODE_EDITOR'), None)
    if nodes:
        nodes.type = 'NODE_EDITOR'
        ns = nodes.spaces.active
        ns.tree_type = 'ShaderNodeTree'
        ns.show_region_ui = True
    obj = next((o for o in bpy.data.objects if o.type == 'MESH' and o.material_slots), None)
    if obj:
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        print("active object for nodes:", obj.name, flush=True)
    bpy.context.view_layer.update()
    shot("lineup_nodes.png")
    bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath)
    return None


if __name__ == "__main__":
    OUT, ITEMS, NODES_BLEND = args()
    if NODES_BLEND:
        bpy.ops.wm.open_mainfile(filepath=NODES_BLEND)
        bpy.app.timers.register(ui_nodes, first_interval=2.0)
    else:
        build_lineup(OUT, ITEMS)
        bpy.app.timers.register(ui_lineup, first_interval=2.0)
