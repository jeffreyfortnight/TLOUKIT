"""TLOUKIT Bridge — Blender side of the TLOUKIT pipeline.

What it is for: after TLOUKIT exports a character (as .blend scene or as a
plain GLB), this addon keeps the scene readable and answers the questions a
modder actually has — which part is which, is the material textured, are the
weights sane, how do I put my own mesh in place of a game one, and how do I get
it back out.

Panels
    Outfit    parts (LOD collections or GLB source_pak), isolate, variants
    Materials status per material (textured / constant / no image)
    Weights   check, limit influences, transfer from a reference, bind
    Replace   one-click swap: weights + bind + part identity + hide donor
    Bones     display type, in front, names, only the bones of this mesh,
              joint markers with adjustable size
    Build     mark objects, write a manifest, export GLB (4 influences per
              vertex, the glTF limit) or .tloumesh (up to 8, the game's own
              skinning)

Nothing here invents data: every number comes from the scene itself.
"""
import json
import os
import pathlib

import bpy
import numpy as np
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty,
                       StringProperty)
from bpy.types import Operator, Panel

from . import raw_mesh

bl_info = {
    "name": "TLOUKIT Bridge",
    "author": "TLOUKIT",
    "version": (0, 2, 6),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar > TLOUKIT",
    "description": "Parts, materials, weights and part replacement for TLOUKIT scenes",
    "category": "Object",
}

PART_PREFIX = "LOD"
HELPER_COLLECTION = "TLOUKIT helpers"
MARKER_NAME = "TLOUKIT_joint_marker"
USED_COLLECTION = "TLOUKIT · used"
REST_COLLECTION = "TLOUKIT · rest"


# --------------------------------------------------------------------- utils
def _part_collections(scene):
    """Collections shaped like 'LOD0 / ellie-head' (as TLOUKIT writes them)."""
    out = []
    for coll in bpy.data.collections:
        name = coll.name
        if " / " in name and name.split(" / ", 1)[0].startswith(PART_PREFIX):
            out.append(coll)
    return sorted(out, key=lambda c: c.name.casefold())


def _part_of(ob):
    """Part (= PAK stem) of a mesh, from whatever the file carries.

    A .blend scene from TLOUKIT names the collection 'LOD0 / ellie-head'.
    A GLB import carries the same information in the node extras, which the
    importer turns into the `source_pak` custom property. Both are real data
    from the game, so nothing is guessed here.
    """
    part = str(ob.get("tloukit_part") or "")
    if part:
        return part
    pak = str(ob.get("source_pak") or "")
    if pak:
        return pak[:-4] if pak.lower().endswith(".pak") else pak
    for coll in ob.users_collection:
        if " / " in coll.name:
            return coll.name.split(" / ", 1)[1]
    return ""


def _parts_in_scene(scene):
    """{part: [objects]} — collections first, GLB properties as fallback."""
    found = {}
    for ob in scene.objects:
        if ob.type != "MESH":
            continue
        part = _part_of(ob)
        if part:
            found.setdefault(part, []).append(ob)
    return found


def _game_armature(scene):
    arms = [o for o in scene.objects if o.type == "ARMATURE"]
    if not arms:
        return None
    return max(arms, key=lambda a: len(a.data.bones))


def _used_bone_names(ob, limit=1e-5):
    """Names of the bones that actually move this mesh."""
    idx = {g.index: g.name for g in ob.vertex_groups}
    used = set()
    for v in ob.data.vertices:
        for g in v.groups:
            if g.weight > limit:
                name = idx.get(g.group)
                if name:
                    used.add(name)
    return used


def _prune_groups(ob, limit=1e-5):
    """Drop vertex groups that carry no weight; returns how many were removed.

    Keeps names, not indices: removing a group shifts the index of every group
    after it, so comparing stale indices deletes groups that are still in use.
    """
    used = set()
    for v in ob.data.vertices:
        for g in v.groups:
            if g.weight > limit:
                used.add(g.group)
    keep = {ob.vertex_groups[i].name for i in used if i < len(ob.vertex_groups)}
    removed = 0
    for vg in list(ob.vertex_groups):
        if vg.name not in keep:
            ob.vertex_groups.remove(vg)
            removed += 1
    return removed


def _armature_of(ob):
    for mod in ob.modifiers:
        if mod.type == "ARMATURE" and mod.object:
            return mod.object
    return None


def _is_game_part(ob):
    """A vanilla game submesh: carries source_pak, never a replacement mark.

    A mesh that went through Replace with active inherits source_pak — and also
    carries `tloukit_replaces`, which is what keeps it on the user's side of
    the line. Without that check, re-replacing an already replaced mesh would
    make it the donor and run the weight transfer backwards.
    """
    return bool(ob.get("source_pak")) and not ob.get("tloukit_replaces")


def _project_dir():
    """The TLOUKIT project this .blend belongs to, if any.

    TLOUKIT writes `tloukit_project.json` into the export folder and
    `project.json` into the project itself. Walking up from the open .blend
    finds either, so the add-on can offer `<project>/blender` as the export
    folder without the user hunting for it.
    """
    raw = bpy.data.filepath or ""
    if not raw:
        return None
    path = pathlib.Path(raw)
    for parent in list(path.parents)[:8]:
        for name in ("tloukit_project.json", "project.json"):
            marker = parent / name
            if not marker.is_file():
                continue
            try:
                data = json.loads(marker.read_text(encoding="utf-8"))
            except Exception:
                continue
            target = pathlib.Path(str(data.get("project") or parent))
            if target.is_dir():
                return target
    return None


def _project_blender_dir():
    project = _project_dir()
    if project is None:
        return None
    folder = project / "blender"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return folder


def _material_status(mat):
    if mat is None:
        return "no material"
    if not mat.use_nodes:
        return "no nodes"
    nodes = [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
    if not nodes:
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf and bsdf.inputs["Base Color"].default_value[:3] != (0.8, 0.8, 0.8):
            return "constant"
        return "no image"
    missing = 0
    for node in nodes:
        img = node.image
        if img.packed_file or not img.filepath:
            continue
        if not os.path.isfile(bpy.path.abspath(img.filepath)):
            missing += 1
    if missing:
        return "%d missing file(s)" % missing
    return "ok"


def _scene_report(scene):
    return scene.get("tloukit_report", "") or ""


def _export_file_name(scene):
    """User-named export file (no extension); sanitized, 'selection' fallback."""
    import re
    name = str(getattr(scene, "tloukit_export_name", "") or "").strip()
    name = re.sub(r'[<>:"/\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "selection"


def _set_report(scene, text):
    scene["tloukit_report"] = text
    print("[TLOUKIT] " + text.replace("\n", " | "))


def _transfer_weights(context, src, targets, replace_existing=True):
    """Copy vertex weights from `src` onto every object in `targets`.

    Returns (done, failed) — a failed transfer must not leave the DATA_TRANSFER
    modifier behind (it would keep shouting in the export checks while the mesh
    ships with no weights at all), and the caller has to say so honestly.
    """
    done = 0
    failed = []
    for ob in targets:
        if replace_existing:
            for vg in list(ob.vertex_groups):
                ob.vertex_groups.remove(vg)
        mod = ob.modifiers.new("TLOUKIT transfer", "DATA_TRANSFER")
        mod.object = src
        mod.use_vert_data = True
        mod.data_types_verts = {"VGROUP_WEIGHTS"}
        mod.vert_mapping = "POLYINTERP_NEAREST"
        mod.layers_vgroup_select_src = "ALL"
        mod.layers_vgroup_select_dst = "NAME"
        with context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
            try:
                bpy.ops.object.datalayout_transfer(modifier=mod.name)
                bpy.ops.object.modifier_apply(modifier=mod.name)
                done += 1
            except Exception as ex:
                # remove the orphaned modifier, record the failure
                try:
                    ob.modifiers.remove(mod)
                except Exception:
                    pass
                print("[TLOUKIT] transfer failed on %s: %s" % (ob.name, ex))
                failed.append(ob.name)
    for ob in targets:
        _prune_groups(ob)
        context.view_layer.objects.active = ob
        for v in ob.data.vertices:
            v.select = True
        try:
            bpy.ops.object.vertex_group_normalize_all(lock_active=False)
        except Exception:
            pass
    return done, failed


def _bind(context, ob, arm):
    """Point a mesh at the game armature without moving it."""
    world = ob.matrix_world.copy()
    mods = [m for m in ob.modifiers if m.type == "ARMATURE"]
    if mods:
        for mod in mods:
            mod.object = arm
    else:
        mod = ob.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
    # glTF writes skinning only for a mesh that is a CHILD of the armature: with
    # the modifier alone the exporter drops JOINTS/WEIGHTS and the prop ships
    # rigid. An imported game mesh is already parented to its rig; a prop the
    # user just made is not, and a mesh parented to an empty or curve loses its
    # skin just the same — every non-armature parent must be replaced.
    if ob.parent is None or ob.parent.type != "ARMATURE" or ob.parent is not arm:
        ob.parent = arm
        ob.matrix_parent_inverse = arm.matrix_world.inverted()
        ob.matrix_world = world
    return True


def _apply_object_transform(context, ob):
    """Bake rotation and scale into the mesh so the data is in skeleton space."""
    try:
        with context.temp_override(object=ob, active_object=ob,
                                   selected_objects=[ob],
                                   selected_editable_objects=[ob]):
            bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    except Exception as ex:
        print("[TLOUKIT] transform_apply skipped on %s: %s" % (ob.name, ex))


def _export_meshes(context):
    """The meshes both export operators write: marked first, then the selection.

    Shared by the GLB export and the raw-weight export so the two files always
    carry the same set of objects.
    """
    scene = context.scene
    meshes = [o for o in scene.objects if o.type == "MESH" and o.get("tloukit_part")]
    if not meshes:
        meshes = [o for o in context.selected_objects if o.type == "MESH"]
    if not meshes and context.active_object and context.active_object.type == "MESH":
        meshes = [context.active_object]
    return meshes


# ------------------------------------------------------------- bone display
def _armatures(scene):
    return [o for o in scene.objects if o.type == "ARMATURE"]


def _apply_bone_display(scene):
    for arm in _armatures(scene):
        try:
            arm.data.display_type = scene.tloukit_bone_display
            arm.show_in_front = bool(scene.tloukit_bone_in_front)
            arm.data.show_names = bool(scene.tloukit_bone_names)
        except Exception as ex:
            print("[TLOUKIT] bone display: %s" % ex)


def _marker_object():
    """A tiny octahedron used as a custom bone shape (gives a real size knob)."""
    ob = bpy.data.objects.get(MARKER_NAME)
    if ob is not None:
        return ob
    me = bpy.data.meshes.new(MARKER_NAME)
    verts = [(0, -1, 0), (0, 1, 0), (-1, 0, 0), (1, 0, 0), (0, 0, -1), (0, 0, 1)]
    faces = [(0, 2, 5), (2, 1, 5), (1, 3, 5), (3, 0, 5),
             (2, 0, 4), (1, 2, 4), (3, 1, 4), (0, 3, 4)]
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(MARKER_NAME, me)
    coll = bpy.data.collections.get(HELPER_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(HELPER_COLLECTION)
        bpy.context.scene.collection.children.link(coll)
        coll.hide_viewport = True
    coll.objects.link(ob)
    ob.hide_render = True
    ob["tloukit_helper"] = True
    return ob


def _marker_names(scene, arm):
    """Bones that should carry a marker: the ones moving the selected meshes.

    Falling back to "every bone" would put 1074 markers on the screen and make
    the viewport useless, so an empty selection means "nothing to mark".
    """
    names = set()
    for ob in scene.objects:
        if ob.type != "MESH" or not ob.select_get():
            continue
        if _armature_of(ob) is arm:
            names |= _used_bone_names(ob)
    if names:
        return names
    used = arm.data.collections.get(USED_COLLECTION)
    return {b.name for b in used.bones} if used else set()


def _apply_markers(scene):
    """Turn markers on/off for the selected meshes."""
    on = bool(scene.tloukit_markers)
    size = float(scene.tloukit_marker_size)
    marker = _marker_object() if on else None
    for arm in _armatures(scene):
        names = _marker_names(scene, arm) if on else set()
        for pose_bone in arm.pose.bones:
            if on and pose_bone.name in names:
                pose_bone.custom_shape = marker
                pose_bone.use_custom_shape_bone_size = False
                pose_bone.custom_shape_scale_xyz = (size, size, size)
            elif pose_bone.custom_shape is not None:
                pose_bone.custom_shape = None


def _resize_markers(scene):
    """Only the size changed — touch the bones that already have a marker."""
    size = float(scene.tloukit_marker_size)
    for arm in _armatures(scene):
        for pose_bone in arm.pose.bones:
            if pose_bone.custom_shape is not None:
                pose_bone.custom_shape_scale_xyz = (size, size, size)


def _isolate_bones(arm, names):
    """Show only `names` on this armature (everything else goes to a hidden set)."""
    used = arm.data.collections.get(USED_COLLECTION) or arm.data.collections.new(USED_COLLECTION)
    rest = arm.data.collections.get(REST_COLLECTION) or arm.data.collections.new(REST_COLLECTION)
    for coll in (used, rest):
        for bone in list(coll.bones):
            coll.unassign(bone)
    for bone in arm.data.bones:
        if bone.name in names:
            used.assign(bone)
        else:
            rest.assign(bone)
    used.is_visible = True
    rest.is_visible = False
    return len(names)


def _show_all_bones(arm):
    for name in (USED_COLLECTION, REST_COLLECTION):
        coll = arm.data.collections.get(name)
        if coll:
            for bone in list(coll.bones):
                coll.unassign(bone)
            arm.data.collections.remove(coll)


# ------------------------------------------------------------------ operators
class TLOUKIT_OT_isolate_part(Operator):
    bl_idname = "tloukit.isolate_part"
    bl_label = "Isolate part"
    bl_description = "Show only the objects of this part"
    bl_options = {"REGISTER", "UNDO"}

    collection: StringProperty()
    part: StringProperty()

    def execute(self, context):
        keep = set()
        if self.collection:
            target = bpy.data.collections.get(self.collection)
            if target is None:
                self.report({"WARNING"}, "collection not found")
                return {"CANCELLED"}
            keep = {o.name for o in target.all_objects}
        else:
            for ob in context.scene.objects:
                if ob.type == "MESH" and _part_of(ob) == self.part:
                    keep.add(ob.name)
            keep |= {o.name for o in context.scene.objects if o.type == "ARMATURE"}
        for ob in context.scene.objects:
            if ob.type in {"MESH", "ARMATURE"}:
                ob.hide_set(ob.name not in keep)
        self.report({"INFO"}, "isolated %s" % (self.collection or self.part))
        return {"FINISHED"}


class TLOUKIT_OT_show_all(Operator):
    bl_idname = "tloukit.show_all"
    bl_label = "Show all"
    bl_description = "Unhide every object of the scene"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        for ob in context.scene.objects:
            ob.hide_set(False)
        return {"FINISHED"}


class TLOUKIT_OT_toggle_variants(Operator):
    bl_idname = "tloukit.toggle_variants"
    bl_label = "Toggle damage variants"
    bl_description = "Show or hide the '[damage variants]' collection"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        coll = bpy.data.collections.get("[damage variants]")
        if coll is None:
            self.report({"INFO"}, "no damage variants in this scene")
            return {"CANCELLED"}
        visible = not coll.hide_viewport
        coll.hide_viewport = visible
        for ob in coll.all_objects:
            ob.hide_set(visible)
        self.report({"INFO"}, "hidden" if visible else "shown")
        return {"FINISHED"}


class TLOUKIT_OT_select_material_users(Operator):
    bl_idname = "tloukit.select_material_users"
    bl_label = "Select users"
    bl_description = "Select every object using this material"
    bl_options = {"REGISTER", "UNDO"}

    material: StringProperty()

    def execute(self, context):
        mat = bpy.data.materials.get(self.material)
        if mat is None:
            return {"CANCELLED"}
        bpy.ops.object.select_all(action="DESELECT")
        n = 0
        for ob in context.scene.objects:
            if ob.type == "MESH" and mat.name in [s.material.name for s in ob.material_slots if s.material]:
                ob.select_set(True)
                context.view_layer.objects.active = ob
                n += 1
        self.report({"INFO"}, "%d object(s)" % n)
        return {"FINISHED"}


class TLOUKIT_OT_check_weights(Operator):
    bl_idname = "tloukit.check_weights"
    bl_label = "Check weights"
    bl_description = "Normalisation, influence count, unknown bones, unweighted vertices"
    bl_options = {"REGISTER"}

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            objs = [o for o in context.scene.objects if o.type == "MESH"]
        if not objs:
            self.report({"WARNING"}, "no meshes")
            return {"CANCELLED"}
        lines = []
        worst = 0
        for ob in objs:
            arm = _armature_of(ob)
            bones = {b.name for b in arm.data.bones} if arm else set()
            groups = {g.index: g.name for g in ob.vertex_groups}
            bad_sum = unweighted = unknown = over4 = 0
            max_inf = 0
            for v in ob.data.vertices:
                if not v.groups:
                    unweighted += 1
                    continue
                total = sum(g.weight for g in v.groups)
                if abs(total - 1.0) > 1e-3:
                    bad_sum += 1
                max_inf = max(max_inf, len(v.groups))
                if len(v.groups) > 4:
                    # the glTF export keeps the 4 strongest — the game's own
                    # cloth sometimes carries more, a foreign mesh does not need it
                    over4 += 1
                if bones and any(groups.get(g.group) not in bones for g in v.groups):
                    unknown += 1
            worst = max(worst, bad_sum, unweighted, unknown)
            lines.append("%s: verts %d, max %d inf, sum!=1 %d, unweighted %d, "
                         "unknown bone %d, >4 inf %d"
                         % (ob.name[:42], len(ob.data.vertices), max_inf, bad_sum,
                            unweighted, unknown, over4))
        _set_report(context.scene, "\n".join(lines))
        self.report({"WARNING"} if worst else {"INFO"},
                    "checked %d mesh(es)%s" % (len(objs), " — issues found" if worst else " — clean"))
        return {"FINISHED"}


class TLOUKIT_OT_limit_influences(Operator):
    bl_idname = "tloukit.limit_influences"
    bl_label = "Limit influences"
    bl_description = "Keep at most N bones per vertex and normalise the weights"
    bl_options = {"REGISTER", "UNDO"}

    limit: IntProperty(default=4, min=1, max=8)

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            self.report({"WARNING"}, "select a mesh first")
            return {"CANCELLED"}
        # vertex_group ops need OBJECT mode: in Edit mode the ops silently hit
        # the edited mesh only, and v.select writes into the wrong state
        start_mode = context.mode
        if start_mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
        try:
            done = 0
            for ob in objs:
                # Both operators below poll on "object has vertex groups"; on an
                # unbound mesh Blender used to raise a traceback into the
                # console (Blender 5.2 headless check, 2026-11-06).
                if not ob.vertex_groups:
                    continue
                context.view_layer.objects.active = ob
                for v in ob.data.vertices:
                    v.select = True
                bpy.ops.object.vertex_group_limit_total(limit=self.limit)
                bpy.ops.object.vertex_group_normalize_all(lock_active=False)
                done += 1
        finally:
            if start_mode != "OBJECT":
                try:
                    bpy.ops.object.mode_set(mode=start_mode)
                except Exception:
                    pass
        if not done:
            self.report({"WARNING"},
                        "no weights to limit on the selected mesh(es) — bind or "
                        "transfer weights first")
            return {"CANCELLED"}
        if done < len(objs):
            self.report({"WARNING"}, "%d of %d mesh(es) have no weights yet" %
                        (len(objs) - done, len(objs)))
        self.report({"INFO"}, "limited to %d influences on %d mesh(es)" %
                    (self.limit, done))
        return {"FINISHED"}


class TLOUKIT_OT_transfer_weights(Operator):
    bl_idname = "tloukit.transfer_weights"
    bl_label = "Transfer weights from active"
    bl_description = ("Copy vertex weights from the active mesh to every other "
                      "selected mesh (nearest face, interpolated)")
    bl_options = {"REGISTER", "UNDO"}

    replace_existing: BoolProperty(
        name="Replace existing weights", default=True,
        description="Drop the target's own vertex groups first (an imported mesh "
                    "usually carries the rig of the game it came from)")

    def execute(self, context):
        src = context.active_object
        targets = [o for o in context.selected_objects if o.type == "MESH" and o is not src]
        if src is None or src.type != "MESH" or not targets:
            self.report({"WARNING"}, "select the source mesh last (active) and target meshes")
            return {"CANCELLED"}
        done, failed = _transfer_weights(context, src, targets, self.replace_existing)
        if failed:
            self.report({"WARNING"},
                        "weights transferred to %d mesh(es); FAILED on %s — "
                        "those have no weights, do not export them as-is"
                        % (done, ", ".join(failed)))
        else:
            self.report({"INFO"}, "weights transferred to %d mesh(es); normalised, empty groups dropped" % done)
        return {"FINISHED"}


def _bbox_center_world(ob):
    """World-space centre of the object's bounding box."""
    from mathutils import Vector
    corners = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return sum(corners, Vector()) / 8.0


def _pair_by_proximity(users, parts):
    """Pair user meshes with game parts, closest pair first.

    Fitting your mesh near its donor is how the workflow already works, so the
    distance between bounding-box centres is the pairing a modder expects —
    two Jordans near the shoes, three new garment pieces near their three
    game parts. Returns (pairs, unmatched_users); game parts without a user
    mesh are simply left alone.
    """
    users, parts = list(users), list(parts)
    pairs = []
    while users and parts:
        best = None
        for u in users:
            uc = _bbox_center_world(u)
            for d in parts:
                dist = (uc - _bbox_center_world(d)).length
                if best is None or dist < best[0]:
                    best = (dist, u, d)
        pairs.append((best[1], best[2]))
        users.remove(best[1])
        parts.remove(best[2])
    return pairs, users


def _explicit_target(ob):
    """The game part this mesh was paired with by hand, if it still exists."""
    name = str(ob.get("tloukit_target") or "")
    if not name:
        return None
    donor = bpy.data.objects.get(name)
    if donor is None or not _is_game_part(donor):
        return None
    return donor


def _resolve_pairs(users, parts):
    """(pairs, unmatched, explicit_count) — hand-picked pairs first.

    A pair the user made with "Pair with target" always wins over distance;
    everything left is paired by proximity. Parts nobody claims are ignored,
    and user meshes without a partner are returned instead of cancelling the
    whole operation — four shoes against three game parts must still replace
    three, not refuse everything.
    """
    users = list(users)
    parts = list(parts)
    pairs = []
    explicit = 0
    for user in list(users):
        donor = _explicit_target(user)
        if donor is not None and donor in parts:
            pairs.append((user, donor))
            users.remove(user)
            parts.remove(donor)
            explicit += 1
    auto, unmatched = _pair_by_proximity(users, parts)
    return pairs + auto, unmatched, explicit


class TLOUKIT_OT_pair_target(Operator):
    bl_idname = "tloukit.pair_target"
    bl_label = "Pair with target"
    bl_description = ("Remember which game part the selected mesh(es) replace: "
                      "select your mesh(es) plus exactly one game part")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        selected = [o for o in context.selected_objects if o.type == "MESH"]
        parts = [o for o in selected if _is_game_part(o)]
        users = [o for o in selected if not _is_game_part(o)]
        if not users:
            self.report({"WARNING"}, "select your own mesh too")
            return {"CANCELLED"}
        if len(parts) != 1:
            self.report({"WARNING"},
                        "select exactly one game part as the target (selected %d)"
                        % len(parts))
            return {"CANCELLED"}
        for user in users:
            user["tloukit_target"] = parts[0].name
        _set_report(context.scene,
                    "paired %d mesh(es) with %s (pak %s, submesh %s)"
                    % (len(users), parts[0].name,
                       parts[0].get("source_pak") or "-",
                       parts[0].get("source_submesh")))
        self.report({"INFO"}, "paired %d mesh(es)" % len(users))
        return {"FINISHED"}


class TLOUKIT_OT_auto_pair(Operator):
    bl_idname = "tloukit.auto_pair"
    bl_label = "Auto-pair by position"
    bl_description = ("Remember a target for every selected mesh by nearest "
                      "bounding-box centre — review the list, then adjust by hand")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        selected = [o for o in context.selected_objects if o.type == "MESH"]
        parts = [o for o in selected if _is_game_part(o)]
        users = [o for o in selected if not _is_game_part(o)]
        if not users or not parts:
            self.report({"WARNING"}, "select your mesh(es) and the game part(s)")
            return {"CANCELLED"}
        pairs, unmatched = _pair_by_proximity(users, parts)
        for user, donor in pairs:
            user["tloukit_target"] = donor.name
        _set_report(context.scene,
                    "auto-paired %d mesh(es)%s"
                    % (len(pairs),
                       "; %d left without a target: %s"
                       % (len(unmatched), ", ".join(o.name[:20] for o in unmatched[:4]))
                       if unmatched else ""))
        self.report({"INFO"}, "auto-paired %d mesh(es)" % len(pairs))
        return {"FINISHED"}


class TLOUKIT_OT_clear_pairing(Operator):
    bl_idname = "tloukit.clear_pairing"
    bl_label = "Clear pairing"
    bl_description = "Forget the remembered targets of the selected meshes"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        count = 0
        for ob in context.selected_objects:
            if ob.type == "MESH" and ob.get("tloukit_target"):
                del ob["tloukit_target"]
                count += 1
        self.report({"INFO"}, "cleared %d pairing(s)" % count)
        return {"FINISHED"}


class TLOUKIT_OT_replace_part(Operator):
    bl_idname = "tloukit.replace_part"
    bl_label = "Replace with active"
    bl_description = ("Swap game part(s) with your mesh(es): weights from each "
                      "game part, bind to the game skeleton, inherit its "
                      "PAK/submesh identity. Several meshes are paired by "
                      "proximity — fit each of yours near the part it replaces")
    bl_options = {"REGISTER", "UNDO"}

    use_donor_material: BoolProperty(
        name="Use the game material", default=False,
        description="Give your mesh the material of the part it replaces "
                    "(textures then come from the game, not from your file). "
                    "Off by default: your own textures stay yours")

    def execute(self, context):
        selected = [o for o in context.selected_objects if o.type == "MESH"]
        if not selected:
            self.report({"WARNING"}, "select your mesh(es) and the game part(s)")
            return {"CANCELLED"}
        # Game parts carry `source_pak` without a replacement mark; a mesh
        # replaced earlier stays on the user's side, so re-replacing works.
        parts = [o for o in selected if _is_game_part(o)]
        targets = [o for o in selected if not _is_game_part(o)]
        if not targets or not parts:
            if not parts:
                self.report({"WARNING"}, "no game part in the selection "
                                         "(an object with source_pak)")
            else:
                self.report({"WARNING"}, "select your own mesh too — the game "
                                         "part alone cannot be replaced")
            return {"CANCELLED"}
        pairs, unmatched, explicit = _resolve_pairs(targets, parts)
        if not pairs:
            self.report({"WARNING"},
                        "no pair could be made — select your mesh(es) and the "
                        "game part(s), or pair them by hand")
            return {"CANCELLED"}
        arm = _game_armature(context.scene)
        if arm is None:
            self.report({"WARNING"}, "no armature in the scene")
            return {"CANCELLED"}

        lines = []
        for user_mesh, donor in pairs:
            part = _part_of(donor)
            pak = str(donor.get("source_pak") or "")
            submesh = donor.get("source_submesh")
            lod = donor.get("source_lod")
            path = str(donor.get("source_path") or "")

            _transfer_weights(context, donor, [user_mesh], replace_existing=True)
            _apply_object_transform(context, user_mesh)
            _bind(context, user_mesh, arm)
            user_mesh["tloukit_part"] = part or user_mesh.name
            user_mesh["tloukit_replaces"] = donor.name
            if pak:
                user_mesh["source_pak"] = pak
            if submesh is not None:
                user_mesh["source_submesh"] = int(submesh)
            if lod is not None:
                user_mesh["source_lod"] = int(lod)
            if path:
                user_mesh["source_path"] = path
            if self.use_donor_material and donor.material_slots:
                mats = [s.material for s in donor.material_slots if s.material]
                if mats:
                    user_mesh.data.materials.clear()
                    for mat in mats:
                        user_mesh.data.materials.append(mat)
                    for poly in user_mesh.data.polygons:
                        poly.material_index = 0
            donor.hide_set(True)
            if donor.get("tloukit_part"):
                del donor["tloukit_part"]
            donor["tloukit_replaced_by"] = user_mesh.name
            lines.append("%s -> %s (pak %s, submesh %s, bones %d)"
                         % (donor.name[:28], user_mesh.name[:28], pak or "-",
                            submesh, len(_used_bone_names(user_mesh))))

        _set_report(context.scene,
                    "replaced %d pair(s)\n" % len(pairs)
                    + "\n".join(lines)
                    + ("\n%d mesh(es) left without a target: %s"
                       % (len(unmatched),
                          ", ".join(o.name[:24] for o in unmatched[:4]))
                       if unmatched else "")
                    + "\noriginals hidden — Outfit > Show all to bring them back")
        self.report({"INFO" if not unmatched else "WARNING"},
                    "replaced %d pair(s)%s"
                    % (len(pairs),
                       ", %d without a target" % len(unmatched) if unmatched else ""))
        return {"FINISHED"}


class TLOUKIT_OT_replace_many(Operator):
    bl_idname = "tloukit.replace_many"
    bl_label = "One mesh → all parts"
    bl_description = ("Replace every selected game part with copies of ONE mesh: "
                      "each copy takes that part's weights and identity, so a "
                      "garment can cover several original submeshes")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        selected = [o for o in context.selected_objects if o.type == "MESH"]
        parts = [o for o in selected if _is_game_part(o)]
        users = [o for o in selected if not _is_game_part(o)]
        if len(users) != 1:
            self.report({"WARNING"}, "select exactly one of your meshes "
                                     "(selected %d)" % len(users))
            return {"CANCELLED"}
        if not parts:
            self.report({"WARNING"}, "select the game parts it should cover")
            return {"CANCELLED"}
        arm = _game_armature(context.scene)
        if arm is None:
            self.report({"WARNING"}, "no armature in the scene")
            return {"CANCELLED"}
        user = users[0]
        collection = user.users_collection[0] if user.users_collection else context.collection
        lines = []
        for index, donor in enumerate(parts):
            if index == 0:
                mesh = user
            else:
                mesh = user.copy()
                mesh.data = user.data.copy()
                mesh.name = "%s__%s" % (user.name, donor.name.split("_LODShape")[0][:20])
                collection.objects.link(mesh)
            _transfer_weights(context, donor, [mesh], replace_existing=True)
            _apply_object_transform(context, mesh)
            _bind(context, mesh, arm)
            part = _part_of(donor)
            mesh["tloukit_part"] = part or mesh.name
            mesh["tloukit_replaces"] = donor.name
            pak = str(donor.get("source_pak") or "")
            submesh = donor.get("source_submesh")
            if pak:
                mesh["source_pak"] = pak
            if submesh is not None:
                mesh["source_submesh"] = int(submesh)
            if donor.get("source_lod") is not None:
                mesh["source_lod"] = int(donor["source_lod"])
            if donor.get("source_path"):
                mesh["source_path"] = str(donor["source_path"])
            donor.hide_set(True)
            if donor.get("tloukit_part"):
                del donor["tloukit_part"]
            donor["tloukit_replaced_by"] = mesh.name
            lines.append("%s -> %s" % (donor.name[:26], mesh.name[:26]))
        _set_report(context.scene,
                    "one mesh replaced %d part(s)\n" % len(parts)
                    + "\n".join(lines)
                    + "\noriginals hidden — Outfit > Show all to bring them back")
        self.report({"INFO"}, "one mesh replaced %d part(s)" % len(parts))
        return {"FINISHED"}


class TLOUKIT_OT_bind_to_skeleton(Operator):
    bl_idname = "tloukit.bind_to_skeleton"
    bl_label = "Bind to skeleton"
    bl_description = ("Point the selected meshes at the scene's game skeleton "
                      "(the armature with the most bones)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        arm = _game_armature(context.scene)
        if arm is None:
            self.report({"WARNING"}, "no armature in the scene")
            return {"CANCELLED"}
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            self.report({"WARNING"}, "select a mesh first")
            return {"CANCELLED"}
        for ob in objs:
            _bind(context, ob, arm)
        self.report({"INFO"}, "%d mesh(es) bound to %s (%d bones)"
                    % (len(objs), arm.name, len(arm.data.bones)))
        return {"FINISHED"}


class TLOUKIT_OT_use_project_dir(Operator):
    bl_idname = "tloukit.use_project_dir"
    bl_label = "Use project folder"
    bl_description = ("Send the export to <project>/blender, where TLOUKIT's "
                      "Mod Build lists it")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        folder = _project_blender_dir()
        if folder is None:
            self.report({"WARNING"}, "this .blend is not inside a TLOUKIT project")
            return {"CANCELLED"}
        context.scene.tloukit_out_dir = str(folder)
        self.report({"INFO"}, "export folder: %s" % folder)
        return {"FINISHED"}


class TLOUKIT_OT_use_active_bone(Operator):
    bl_idname = "tloukit.use_active_bone"
    bl_label = "Use active bone"
    bl_description = ("Take the bone name from the armature's active bone "
                      "(pose or edit mode)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        arm = _game_armature(scene)
        if arm is None:
            arm = context.active_object if context.active_object and \
                context.active_object.type == "ARMATURE" else None
        if arm is None:
            self.report({"WARNING"}, "no armature in the scene")
            return {"CANCELLED"}
        name = ""
        if arm.mode == "POSE" and arm.data.bones.active:
            name = arm.data.bones.active.name
        elif arm.mode == "EDIT" and arm.data.edit_bones.active:
            name = arm.data.edit_bones.active.name
        elif arm.data.bones.active:
            name = arm.data.bones.active.name
        if not name:
            self.report({"WARNING"}, "select a bone in %s first" % arm.name)
            return {"CANCELLED"}
        scene.tloukit_bone = name
        self.report({"INFO"}, "bone: %s" % name)
        return {"FINISHED"}


class TLOUKIT_OT_bind_to_bone(Operator):
    bl_idname = "tloukit.bind_to_bone"
    bl_label = "Bind to bone"
    bl_description = ("Rigidly attach the selected mesh(es) to one bone: every "
                      "vertex gets weight 1 on that bone, so a prop follows the "
                      "skeleton without hand painting")
    bl_options = {"REGISTER", "UNDO"}

    bone: StringProperty(name="Bone", default="")

    def execute(self, context):
        scene = context.scene
        name = (self.bone or scene.tloukit_bone or "").strip()
        meshes = [o for o in context.selected_objects if o.type == "MESH"]
        if not meshes:
            self.report({"WARNING"}, "select your mesh(es) first")
            return {"CANCELLED"}
        arm = _game_armature(scene)
        if arm is None:
            arm = next((o for o in context.selected_objects
                        if o.type == "ARMATURE"), None)
        if arm is None:
            self.report({"WARNING"}, "no armature in the scene")
            return {"CANCELLED"}
        if not name or name not in arm.data.bones:
            self.report({"WARNING"}, "bone %r is not in %s — pick one with "
                                     "'Use active bone'" % (name, arm.name))
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
        done = 0
        for ob in meshes:
            for vg in list(ob.vertex_groups):
                ob.vertex_groups.remove(vg)
            group = ob.vertex_groups.new(name=name)
            group.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
            _bind(context, ob, arm)
            ob["tloukit_bone"] = name
            done += 1
        _set_report(scene, "bound %d mesh(es) to bone %s (weight 1.0 on every "
                           "vertex)" % (done, name))
        self.report({"INFO"}, "bound %d mesh(es) to %s" % (done, name))
        return {"FINISHED"}


class TLOUKIT_OT_clean_groups(Operator):
    bl_idname = "tloukit.clean_groups"
    bl_label = "Clean unused groups"
    bl_description = ("Drop near-zero weights and vertex groups that ended up "
                      "empty after a transfer (keeps only the bones that move the part)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            self.report({"WARNING"}, "select a mesh first")
            return {"CANCELLED"}
        start_mode = context.mode
        if start_mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
        removed = 0
        try:
            for ob in objs:
                context.view_layer.objects.active = ob
                for v in ob.data.vertices:
                    v.select = True
                try:
                    bpy.ops.object.vertex_group_clean(group_select_mode="ALL",
                                                      limit=0.001, keep_single=False)
                except Exception as ex:
                    self.report({"WARNING"}, "%s: %s" % (ob.name, ex))
                removed += _prune_groups(ob)
        finally:
            if start_mode != "OBJECT":
                try:
                    bpy.ops.object.mode_set(mode=start_mode)
                except Exception:
                    pass
        self.report({"INFO"}, "removed %d empty group(s)" % removed)
        return {"FINISHED"}


class TLOUKIT_OT_isolate_bones(Operator):
    bl_idname = "tloukit.isolate_bones"
    bl_label = "Only bones of this mesh"
    bl_description = ("Show only the bones that carry weight on the selected meshes "
                      "(everything else is hidden, not deleted)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            self.report({"WARNING"}, "select a mesh first")
            return {"CANCELLED"}
        names = set()
        arm = None
        for ob in objs:
            arm = _armature_of(ob) or arm
            names |= _used_bone_names(ob)
        if arm is None:
            self.report({"WARNING"}, "mesh is not bound to an armature")
            return {"CANCELLED"}
        count = _isolate_bones(arm, names)
        _set_report(context.scene, "bones used by %s (%d):\n%s"
                    % (objs[0].name[:36], count, ", ".join(sorted(names))))
        self.report({"INFO"}, "%d bone(s) shown on %s" % (count, arm.name))
        return {"FINISHED"}


class TLOUKIT_OT_show_all_bones(Operator):
    bl_idname = "tloukit.show_all_bones"
    bl_label = "All bones"
    bl_description = "Show every bone of the game skeleton again"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        for arm in _armatures(context.scene):
            _show_all_bones(arm)
        return {"FINISHED"}


class TLOUKIT_OT_pack_images(Operator):
    bl_idname = "tloukit.pack_images"
    bl_label = "Pack textures"
    bl_description = ("Embed the images of the selected meshes into the .blend "
                      "so the mod does not depend on the folder they came from")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs and context.active_object and context.active_object.type == "MESH":
            objs = [context.active_object]
        if not objs:
            self.report({"WARNING"}, "select a mesh first")
            return {"CANCELLED"}
        packed = missing = 0
        for ob in objs:
            for slot in ob.material_slots:
                mat = slot.material
                if not mat or not mat.use_nodes:
                    continue
                for node in mat.node_tree.nodes:
                    if node.type != "TEX_IMAGE" or not node.image:
                        continue
                    img = node.image
                    if img.packed_file:
                        continue
                    try:
                        img.pack()
                        packed += 1
                    except Exception:
                        missing += 1
        self.report({"INFO"}, "packed %d image(s)%s"
                    % (packed, ", %d could not be read" % missing if missing else ""))
        return {"FINISHED"}


class TLOUKIT_OT_mark_for_export(Operator):
    bl_idname = "tloukit.mark_for_export"
    bl_label = "Mark for export"
    bl_description = "Tag the selected meshes with their part name"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs and context.active_object and context.active_object.type == "MESH":
            objs = [context.active_object]
        if not objs:
            self.report({"WARNING"}, "select a mesh first")
            return {"CANCELLED"}
        for ob in objs:
            ob["tloukit_part"] = _part_of(ob) or ob.name
        self.report({"INFO"}, "marked %d mesh(es)" % len(objs))
        return {"FINISHED"}


class TLOUKIT_OT_export_selection(Operator):
    bl_idname = "tloukit.export_selection"
    bl_label = "Export selection"
    bl_description = "Write a manifest of the marked meshes and export them as GLB"
    bl_options = {"REGISTER"}

    def execute(self, context):
        scene = context.scene
        out = pathlib.Path(bpy.path.abspath(scene.tloukit_out_dir or "//tloukit_export"))
        out.mkdir(parents=True, exist_ok=True)
        meshes = _export_meshes(context)
        if not meshes:
            self.report({"WARNING"}, "nothing marked or selected")
            return {"CANCELLED"}
        issues = _export_issues(scene, meshes)
        if issues:
            _set_report(scene, "export checks\n" + "\n".join(issues))
            self.report({"WARNING"}, "%d export warning(s) — see the Weights panel" % len(issues))
        objects_desc = [{"object": o.name,
                         "part": _part_of(o),
                         "pak": str(o.get("source_pak") or ""),
                         "submesh": o.get("source_submesh"),
                         "lod": o.get("source_lod"),
                         "replaces": str(o.get("tloukit_replaces") or ""),
                         "material": (o.material_slots[0].material.name
                                      if o.material_slots and o.material_slots[0].material else ""),
                         "vertices": len(o.data.vertices),
                         "polygons": len(o.data.polygons),
                         "armature": (_armature_of(o).name if _armature_of(o) else ""),
                         "groups": len(o.vertex_groups)} for o in meshes]
        bpy.ops.object.select_all(action="DESELECT")
        for o in meshes:
            o.hide_set(False)
            o.select_set(True)
        # A skinned mesh is exported with its skin only when the armature is part
        # of the selection — otherwise the GLB comes out with no JOINTS/WEIGHTS
        # and the weights we just checked are silently lost.
        for o in meshes:
            arm = _armature_of(o)
            if arm is not None:
                arm.hide_set(False)
                arm.select_set(True)
        context.view_layer.objects.active = meshes[0]
        # The glTF exporter reads the selection from the evaluated view layer;
        # without this update a background run exports an empty scene.
        context.view_layer.update()
        glb = out / (_export_file_name(scene) + ".glb")
        # export into a temp file and replace atomically: a failed exporter run
        # must not leave a truncated selection.glb (the builder would happily
        # read it), and the manifest is written only after a real GLB exists
        # the glTF exporter appends ".glb" when the path lacks it — the tmp
        # name must end with .glb or the file lands next to the expected one
        glb_tmp = out / (_export_file_name(scene) + ".glb.tmp."
                         + str(os.getpid()) + ".glb")
        try:
            bpy.ops.export_scene.gltf(filepath=str(glb_tmp), export_format="GLB",
                                      use_selection=True, export_yup=True,
                                      export_apply=bool(scene.tloukit_apply_modifiers),
                                      export_extras=True)
            if not glb_tmp.is_file() or glb_tmp.stat().st_size == 0:
                raise RuntimeError("the glTF exporter wrote nothing")
            os.replace(glb_tmp, glb)
        except Exception as ex:
            try:
                glb_tmp.unlink(missing_ok=True)
            except OSError:
                pass
            self.report({"ERROR"}, "GLB export failed: %s — no manifest written, "
                                   "the previous selection.glb is untouched" % ex)
            return {"CANCELLED"}
        manifest = {
            "schema": "tloukit-bridge-export/2",
            "blend": bpy.data.filepath,
            "objects": objects_desc,
        }
        (out / "tloukit_bridge_manifest.json").write_text(
            json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
        self.report({"INFO"}, "%d mesh(es) -> %s" % (len(meshes), out))
        return {"FINISHED"}


def _export_issues(scene, meshes):
    """Non-fatal export checks: things the game build would choke on silently.

    Modifiers are only baked when the user turned that on; without it a Mirror
    modifier exports half a mesh and nothing complains. UVs are the game
    material's coordinates — zeros render garbage. Two marked meshes with the
    same game identity make the TLOUKIT builder refuse the GLB, and the game
    index buffer is uint16, so a submesh over 65 535 vertices cannot ship.
    """
    issues = []
    for ob in meshes:
        mods = [m.name for m in ob.modifiers
                if m.type != "ARMATURE" and m.show_viewport]
        if mods:
            issues.append("%s: %d modifier(s) not on the armature (%s) — %s"
                          % (ob.name[:30], len(mods), ", ".join(mods)[:40],
                             "baked on export" if scene.tloukit_apply_modifiers
                             else "NOT exported — turn on Apply modifiers"))
        if not ob.data.uv_layers:
            issues.append("%s: no UV map — the game material needs UV0, "
                          "textures would be garbage" % ob.name[:30])
        if len(ob.data.vertices) > 65535:
            issues.append("%s: %d vertices — over the 65 535 limit of the "
                          "game's uint16 index buffer, the build will refuse"
                          % (ob.name[:30], len(ob.data.vertices)))
    seen = {}
    for ob in meshes:
        key = (str(ob.get("source_pak") or ""), ob.get("source_submesh"))
        if key != ("", None):
            if key in seen:
                issues.append("%s and %s target the same game submesh — the "
                              "builder accepts exactly one"
                              % (seen[key][:26], ob.name[:26]))
            else:
                seen[key] = ob.name
    return issues


# ------------------------------------------------------- raw weights (.tloumesh)
def _raw_extras(ob):
    """The six Bridge properties that travel in GLB extras — and nothing else."""
    extras = {}
    for key in raw_mesh.EXTRAS:
        if key not in ob.keys():
            continue
        value = ob[key]
        if hasattr(value, "to_list"):          # IDPropertyArray
            value = value.to_list()
        elif not isinstance(value, (str, int, float, bool)):
            value = str(value)
        extras[key] = value
    return extras


def _bone_index_map(arm):
    """{bone name: source_bone_index} of the game armature.

    The glTF importer stores a joint node's extras on its bone, so a rig that
    came from a TLOUKIT GLB carries the game bone index there. A hand-made rig
    does not — such groups make the export fail instead of skinning to bone 0.
    """
    index = {}
    for bone in arm.data.bones:
        value = bone.get("source_bone_index")
        if value is None:
            pose_bone = arm.pose.bones.get(bone.name)
            value = pose_bone.get("source_bone_index") if pose_bone is not None else None
        if value is None:
            continue
        try:
            index[bone.name] = int(value)
        except (TypeError, ValueError):
            print("[TLOUKIT] bone %s: source_bone_index %r is not a number"
                  % (bone.name, value))
    return index


def _export_mesh_data(context, ob, apply_modifiers):
    """(mesh, release) — modifiers baked the way the GLB export bakes them.

    `export_apply` in the glTF exporter excludes the armature modifier, so a
    posed scene is never baked into the mesh; the same rule holds here. Without
    "Apply modifiers" both paths write the base mesh.
    """
    if not apply_modifiers:
        return ob.data, (lambda: None)
    if not any(m.type != "ARMATURE" and m.show_viewport for m in ob.modifiers):
        return ob.data, (lambda: None)
    muted = [m for m in ob.modifiers if m.type == "ARMATURE" and m.show_viewport]
    for mod in muted:
        mod.show_viewport = False
    context.view_layer.update()
    ob_eval = ob.evaluated_get(context.evaluated_depsgraph_get())
    mesh = ob_eval.to_mesh()

    def release():
        ob_eval.to_mesh_clear()
        for mod in muted:
            mod.show_viewport = True
        context.view_layer.update()

    return mesh, release


def _mesh_arrays(mesh, name, matrix=None):
    """pos, uv0, uv1, indices, vertex_of — geometry in the GLB's coordinate space.

    A glTF primitive carries one UV per vertex, so the exporter splits a vertex
    that sits on a UV seam into one vertex per corner. The game index buffer
    works the same way, so this does the same split (keyed by the source vertex
    and both UVs) — otherwise a seam vertex would get one arbitrary UV and the
    texture would smear across the seam. `vertex_of` maps every written vertex
    back to the source vertex, which is how the weights follow the split.
    """
    nv = len(mesh.vertices)
    co = np.empty(nv * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(nv, 3)
    # The glTF exporter writes the object transform into the node and the
    # builder applies it; the raw file has no nodes, so the same world matrix
    # must be baked into the positions here. Without it a mesh that was moved
    # in the scene (the usual "fit it on the character") exports at the origin
    # of its local space and the game shows it shifted.
    if matrix is not None:
        basis = np.asarray(matrix.to_3x3(), dtype=np.float32)
        origin = np.asarray(matrix.translation, dtype=np.float32)
        co = co @ basis.T + origin
    # Blender is Z-up, the game (and the GLB the builder reads) is Y-up: the
    # same swizzle the glTF exporter applies, so both exports land identically.
    pos = np.stack([co[:, 0], co[:, 2], -co[:, 1]], axis=1)
    n_loops = len(mesh.loops)
    loops_vertex = np.empty(n_loops, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", loops_vertex)
    uv_loops = []
    for layer_index in (0, 1):
        if layer_index >= len(mesh.uv_layers):
            uv_loops.append(None)
            continue
        uv = np.empty(n_loops * 2, dtype=np.float32)
        mesh.uv_layers[layer_index].data.foreach_get("uv", uv)
        uv = uv.reshape(n_loops, 2)
        # glTF (and the game's UV space) has V growing downwards, so the glTF
        # exporter flips it; without the same flip every texture would mirror
        uv[:, 1] = 1.0 - uv[:, 1]
        uv_loops.append(uv)

    columns = [loops_vertex.astype(np.float64)]
    for uv in uv_loops:
        if uv is not None:
            columns.extend([uv[:, 0].astype(np.float64), uv[:, 1].astype(np.float64)])
    keys = np.column_stack(columns)
    _unique, first, inverse = np.unique(keys, axis=0, return_index=True,
                                        return_inverse=True)
    # keep the source order: unique() sorts, and a re-ordered vertex list would
    # make two exports of the same scene differ for no reason
    order = np.argsort(first)
    rank = np.empty(len(first), dtype=np.int64)
    rank[order] = np.arange(len(first))
    new_index = rank[inverse]
    vertex_of = loops_vertex[first[order]]

    mesh.calc_loop_triangles()
    tri_loops = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("loops", tri_loops)
    if new_index.size and int(new_index.max()) > 65535:
        raise raw_mesh.RawExportError(
            "%s: %d vertices after the UV split — the game index buffer is "
            "uint16, a submesh cannot exceed 65 535" % (name, len(first)))
    indices = new_index[tri_loops].astype(np.uint16)
    pos = pos[vertex_of]
    uvs = [uv[first[order]] if uv is not None else None for uv in uv_loops]
    return pos, uvs[0], uvs[1], indices, vertex_of


def _raw_record(context, ob, apply_modifiers):
    """One mesh of the .tloumesh file; raises RawExportError with the reason."""
    arm = _armature_of(ob)
    if arm is None:
        raise raw_mesh.RawExportError(
            "%s: no armature modifier — the raw export resolves every group "
            "through the game skeleton's source_bone_index" % ob.name)
    mesh, release = _export_mesh_data(context, ob, apply_modifiers)
    try:
        pos, uv0, uv1, indices, vertex_of = _mesh_arrays(mesh, ob.name,
                                                        ob.matrix_world)
        source_vertices = len(mesh.vertices)
        # a vertex no face uses never reaches the file, so it must not be able
        # to fail the export either
        used = np.zeros(source_vertices, dtype=bool)
        used[vertex_of] = True
        per_vertex = [[(g.group, g.weight) for g in v.groups] for v in mesh.vertices]
    finally:
        release()
    group_names = [g.name for g in ob.vertex_groups]
    influences = raw_mesh.collect_influences(per_vertex, group_names)
    bad = [i for i in influences["unweighted"] if used[i]]
    if bad:
        raise raw_mesh.RawExportError(
            "%s: %d vertex/vertices carry no weight above %g (first: %s) — the "
            "file promises one normalised influence set per vertex. Run Weights > "
            "Check weights, then Transfer weights or Limit influences"
            % (ob.name, len(bad), raw_mesh.WEIGHT_EPS,
               ", ".join(str(i) for i in bad[:8])))
    joint_map = raw_mesh.resolve_joint_map(influences["names"], _bone_index_map(arm))
    return dict(name=ob.name, extras=_raw_extras(ob), pos=pos, uv0=uv0, uv1=uv1,
                indices=indices,
                joints=influences["joints"][vertex_of],
                weights=influences["weights"][vertex_of],
                joint_map=joint_map,
                stats=dict(source_vertices=source_vertices,
                           max_used=influences["max_used"],
                           clipped_vertices=influences["clipped"]))


class TLOUKIT_OT_export_raw(Operator):
    bl_idname = "tloukit.export_raw"
    bl_label = "Export raw weights"
    bl_description = ("Write selection.tloumesh: the same marked meshes as the GLB "
                      "export, but with up to 8 influences per vertex — glTF keeps "
                      "only 4, the game's own skinning does not")
    bl_options = {"REGISTER"}

    def execute(self, context):
        scene = context.scene
        meshes = _export_meshes(context)
        if not meshes:
            self.report({"WARNING"}, "nothing marked or selected")
            return {"CANCELLED"}
        out = pathlib.Path(bpy.path.abspath(scene.tloukit_out_dir or "//tloukit_export"))
        out.mkdir(parents=True, exist_ok=True)
        records, problems = [], []
        for ob in meshes:
            try:
                records.append(_raw_record(context, ob,
                                           bool(scene.tloukit_apply_modifiers)))
            except raw_mesh.RawExportError as ex:
                problems.append(str(ex))
            except Exception as ex:
                problems.append("%s: %s: %s" % (ob.name, type(ex).__name__, ex))
        if problems:
            _set_report(scene, "raw export refused — nothing was written\n"
                        + "\n".join(problems))
            self.report({"ERROR"}, problems[0][:200])
            return {"CANCELLED"}
        target = out / (_export_file_name(scene) + ".tloumesh")
        try:
            info = raw_mesh.write_tloumesh(
                target, records,
                generator="TLOUKIT Bridge %d.%d.%d" % bl_info["version"])
        except raw_mesh.RawExportError as ex:
            _set_report(scene, "raw export refused — nothing was written\n%s" % ex)
            self.report({"ERROR"}, str(ex)[:200])
            return {"CANCELLED"}
        issues = _export_issues(scene, meshes)
        lines = ["raw weights -> %s (%d B)" % (info["path"], info["bytes"])]
        for row in info["meshes"]:
            lines.append("%s: %d verts, %d tris, %d joints, max %d inf%s"
                         % (row["name"][:34], row["nv"], row["ni"] // 3,
                            row["joints"], row.get("max_used", 0),
                            ", %d clipped to 8" % row["clipped_vertices"]
                            if row.get("clipped_vertices") else ""))
        lines.extend(issues)
        _set_report(scene, "\n".join(lines))
        if issues:
            self.report({"WARNING"}, "%d mesh(es) written with %d warning(s) — see the Weights panel"
                        % (len(records), len(issues)))
        else:
            self.report({"INFO"}, "%d mesh(es) -> %s" % (len(records), info["path"]))
        return {"FINISHED"}


# --------------------------------------------------------------------- panels
class _Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "TLOUKIT"


class TLOUKIT_OT_split_axes(Operator):
    bl_idname = "tloukit.split_axes"
    bl_label = "Split along axes"
    bl_description = ("Cut every selected mesh in half along each chosen axis "
                      "(the cut plane is the bounding-box middle). Heavy meshes "
                      "must stay under 65 535 vertices per piece: the game's "
                      "index buffer is uint16, and the weight pool adds its own "
                      "page limit (~32k verts at 8 influences per vertex)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        import bmesh
        # the axes come from the scene checkboxes drawn in the panel
        scene = context.scene
        axes = [i for i, on in enumerate((scene.tloukit_split_x,
                                          scene.tloukit_split_y,
                                          scene.tloukit_split_z)) if on]
        if not axes:
            self.report({"WARNING"}, "tick at least one axis")
            return {"CANCELLED"}
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            self.report({"WARNING"}, "select mesh(es) to split")
            return {"CANCELLED"}
        letters = "XYZ"
        lines, over_limit = [], []
        for ob in objs:
            medians = []
            for k in axes:
                coords = [v.co[k] for v in ob.data.vertices]
                medians.append((coords and (min(coords) + max(coords)) / 2.0) or 0.0)
            for piece_i in range(2 ** len(axes)):
                piece = ob.copy()
                piece.data = ob.data.copy()
                context.collection.objects.link(piece)
                bm = bmesh.new()
                bm.from_mesh(piece.data)
                doomed = []
                for f in bm.faces:
                    c = f.calc_center_median()
                    for slot, k in enumerate(axes):
                        high = (piece_i >> slot) & 1
                        if (c[k] >= medians[slot]) != bool(high):
                            doomed.append(f)
                            break
                if doomed:
                    bmesh.ops.delete(bm, geom=doomed, context="FACES")
                bm.to_mesh(piece.data)
                bm.free()
                piece.data.update()
                if not piece.data.polygons:
                    bpy.data.objects.remove(piece, do_unlink=True)
                    continue
                tag = "".join(letters[k] + ("+" if (piece_i >> s) & 1 else "-")
                              for s, k in enumerate(axes))
                piece.name = "%s_%s" % (ob.name[:52], tag)
                nv = len(piece.data.vertices)
                results_line = "%s: %d verts" % (piece.name[:60], nv)
                if nv > 65535:
                    over_limit.append(piece.name)
                    results_line += "  — OVER the 65 535 index limit, split further"
                lines.append(results_line)
            lines.append("%s: original kept — hide or delete it before exporting"
                         % ob.name[:56])
        context.scene["tloukit_split_report"] = "split\n" + "\n".join(lines[:12])
        if over_limit:
            self.report({"WARNING"},
                        "split done, %d piece(s) still over 65 535 verts: %s"
                        % (len(over_limit), ", ".join(n[:30] for n in over_limit[:4])))
        else:
            self.report({"INFO"}, "split %d mesh(es) into %d piece(s)"
                                  % (len(objs), len(lines) - len(objs)))
        return {"FINISHED"}


class TLOUKIT_PT_outfit(_Base, Panel):
    bl_idname = "TLOUKIT_PT_outfit"
    bl_label = "Outfit"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        parts = _parts_in_scene(scene)
        if not parts:
            layout.label(text="No parts found in this file", icon="INFO")
        else:
            layout.label(text="%d parts" % len(parts))
            for part in sorted(parts, key=str.casefold):
                row = layout.row(align=True)
                row.label(text=part[:30])
                row.label(text=str(len(parts[part])))
                op = row.operator("tloukit.isolate_part", text="", icon="ZOOM_SELECTED")
                op.part = part
        layout.separator()
        row = layout.row(align=True)
        row.operator("tloukit.show_all", icon="HIDE_OFF")
        row.operator("tloukit.toggle_variants", icon="MOD_MASK")


class TLOUKIT_OT_merge_slots(Operator):
    bl_idname = "tloukit.merge_material_slots"
    bl_label = "Merge material slots"
    bl_description = ("Collapse every selected mesh to ONE material slot: the "
                      "slot used by the most polygons wins, all faces move to "
                      "it and the other slots are removed. One game submesh "
                      "accepts one material — this is the honest way to feed a "
                      "joined mesh to a single submesh (faces that used the "
                      "dropped material will show the kept material's maps)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if not objs:
            self.report({"WARNING"}, "select a mesh first")
            return {"CANCELLED"}
        start_mode = context.mode
        if start_mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
        merged = 0
        details = []
        try:
            for ob in objs:
                slots = ob.material_slots
                if len(slots) <= 1:
                    continue
                counts = [0] * len(slots)
                for poly in ob.data.polygons:
                    counts[poly.material_index] += 1
                keep = max(range(len(slots)), key=lambda i: counts[i])
                kept_mat = slots[keep].material
                dropped = []
                for i, slot in enumerate(slots):
                    if i != keep and slot.material:
                        dropped.append(slot.material.name)
                for i in reversed(range(len(slots))):
                    if i != keep:
                        ob.data.materials.pop(i)
                # the only slot left is index 0: point every face at it (indices
                # above the popped slots would be dangling otherwise)
                for poly in ob.data.polygons:
                    poly.material_index = 0
                merged += 1
                details.append("%s: kept %s, dropped %s"
                               % (ob.name, kept_mat.name if kept_mat else "?",
                                  ", ".join(dropped) or "-"))
        finally:
            if start_mode != "OBJECT":
                try:
                    bpy.ops.object.mode_set(mode=start_mode)
                except Exception:
                    pass
        _set_report(context.scene, "material slots merged\n" + "\n".join(details[:6]))
        self.report({"INFO"} if merged else {"WARNING"},
                    ("%d mesh(es) collapsed to one material slot; dropped "
                     "materials' maps no longer cover their old faces" % merged)
                    if merged else "nothing to merge: every selected mesh already has one slot")
        return {"FINISHED"}


class TLOUKIT_PT_materials(_Base, Panel):
    bl_idname = "TLOUKIT_PT_materials"
    bl_label = "Materials"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 1

    def draw(self, context):
        layout = self.layout
        ob = context.active_object
        mats = []
        if ob and ob.type == "MESH":
            mats = [s.material for s in ob.material_slots if s.material]
        if not mats:
            layout.label(text="Select a mesh", icon="INFO")
            return
        for mat in mats:
            status = _material_status(mat)
            row = layout.row(align=True)
            row.label(text=mat.name.split(":")[0][-28:])
            row.label(text=status,
                      icon="CHECKMARK" if status == "ok" else "ERROR")
            op = row.operator("tloukit.select_material_users", text="", icon="RESTRICT_SELECT_OFF")
            op.material = mat.name
        if len(mats) > 1:
            col = layout.column()
            col.alert = True
            col.label(text="%d slots: the game submesh takes one" % len(mats),
                      icon="ERROR")
            col.operator("tloukit.merge_material_slots", text="Merge material slots",
                         icon="MESH_CUBE")


class TLOUKIT_PT_replace(_Base, Panel):
    bl_idname = "TLOUKIT_PT_replace"
    bl_label = "Replace part"
    bl_order = 2

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        selected = [o for o in context.selected_objects if o.type == "MESH"]
        parts = [o for o in selected if _is_game_part(o)]
        targets = [o for o in selected if not _is_game_part(o)]
        box = layout.box()
        if targets and parts:
            pairs, unmatched, explicit = _resolve_pairs(targets, parts)
            box.label(text="Yours %d · game parts %d · pairs %d"
                      % (len(targets), len(parts), len(pairs)),
                      icon="MESH_DATA")
            for user, donor in pairs[:5]:
                hand = _explicit_target(user) is donor
                box.label(text="%s %s -> %s"
                          % ("hand" if hand else "near", user.name[:16],
                             donor.name[:16]),
                          icon="LINKED" if hand else "ARROW_LEFTRIGHT")
            if len(pairs) > 5:
                box.label(text="  … +%d more" % (len(pairs) - 5))
            if unmatched:
                box.label(text="%d without a target:" % len(unmatched),
                          icon="ERROR")
                for ob in unmatched[:3]:
                    box.label(text="  " + ob.name[:30])
        elif parts and not targets:
            box.label(text="Game part(s) selected.", icon="INFO")
            box.label(text="Add your mesh(es) to the selection.")
        else:
            box.label(text="Select your mesh(es)", icon="INFO")
            box.label(text="and the game part(s) together.")
        row = layout.row(align=True)
        row.operator("tloukit.pair_target", text="Pair 1:1", icon="LINKED")
        row.operator("tloukit.auto_pair", text="Auto-pair", icon="AUTO")
        layout.operator("tloukit.replace_many", text="One mesh → all parts",
                        icon="DUPLICATE")
        layout.operator("tloukit.clear_pairing", text="Clear pairing", icon="X")
        layout.prop(scene, "tloukit_use_donor_material")
        op = layout.operator("tloukit.replace_part", icon="AUTO")
        op.use_donor_material = scene.tloukit_use_donor_material
        layout.label(text="Weights, bind, part identity, hide the original.",
                     icon="BLANK1")


class TLOUKIT_PT_weights(_Base, Panel):
    bl_idname = "TLOUKIT_PT_weights"
    bl_label = "Weights"
    bl_order = 3

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        col = layout.column(align=True)
        col.operator("tloukit.check_weights", icon="CHECKMARK")
        col.operator("tloukit.bind_to_skeleton", icon="ARMATURE_DATA")
        col.operator("tloukit.clean_groups", icon="BRUSH_DATA")
        row = layout.row(align=True)
        row.operator("tloukit.limit_influences", text="Limit 4").limit = 4
        row.operator("tloukit.limit_influences", text="Limit 8").limit = 8
        layout.operator("tloukit.transfer_weights", icon="MOD_DATA_TRANSFER")
        layout.operator("tloukit.pack_images", icon="PACKAGE")
        layout.separator()
        box = layout.box()
        box.label(text="Rigid attach to one bone", icon="BONE_DATA")
        row = box.row(align=True)
        row.prop(scene, "tloukit_bone", text="")
        row.operator("tloukit.use_active_bone", text="", icon="EYEDROPPER")
        box.operator("tloukit.bind_to_bone", text="Bind to bone", icon="BONE_DATA")
        box.label(text="weight 1.0 everywhere — props, bags, accessories",
                  icon="BLANK1")
        report = _scene_report(scene)
        if report:
            box = layout.box()
            for line in report.splitlines()[:6]:
                box.label(text=line[:64])


class TLOUKIT_PT_bones(_Base, Panel):
    bl_idname = "TLOUKIT_PT_bones"
    bl_label = "Bones"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 4

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        col = layout.column(align=True)
        col.prop(scene, "tloukit_bone_display", text="")
        row = layout.row(align=True)
        row.prop(scene, "tloukit_bone_in_front", text="In front", toggle=True)
        row.prop(scene, "tloukit_bone_names", text="Names", toggle=True)
        layout.separator()
        col = layout.column(align=True)
        col.operator("tloukit.isolate_bones", icon="FILTER")
        col.operator("tloukit.show_all_bones", icon="ARMATURE_DATA")
        layout.separator()
        row = layout.row(align=True)
        row.prop(scene, "tloukit_markers", text="Joint markers", toggle=True)
        sub = row.row(align=True)
        sub.active = bool(scene.tloukit_markers)
        sub.prop(scene, "tloukit_marker_size", text="Size")


class TLOUKIT_PT_build(_Base, Panel):
    bl_idname = "TLOUKIT_PT_build"
    bl_label = "Build"
    bl_order = 5

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        project = _project_dir()
        if project is not None:
            row = layout.row(align=True)
            row.label(text="Project: " + project.name[:30], icon="FILE_FOLDER")
            row.operator("tloukit.use_project_dir", text="", icon="FILE_REFRESH")
        layout.prop(scene, "tloukit_out_dir", text="")
        layout.prop(scene, "tloukit_export_name", text="", icon="FILE_NEW")
        layout.prop(scene, "tloukit_apply_modifiers")
        row = layout.row(align=True)
        row.operator("tloukit.mark_for_export", icon="CHECKMARK")
        row.operator("tloukit.export_selection", text="Export", icon="EXPORT")
        layout.operator("tloukit.export_raw", text="Export raw weights (8 max)",
                        icon="EXPORT")
        layout.label(text="Editing an original part? Mark for export — no Replace.",
                     icon="INFO")
        marked = [o for o in scene.objects if o.type == "MESH" and o.get("tloukit_part")]
        layout.label(text="marked: %d mesh(es)" % len(marked))
        box = layout.box()
        for ob in marked[:6]:
            pak = str(ob.get("source_pak") or "")
            sub = ob.get("source_submesh")
            box.label(text="%s" % ob.name[:30])
            box.label(text="   %s · submesh %s" % (pak or "no pak", sub if sub is not None else "-"))


class TLOUKIT_PT_split(_Base, Panel):
    bl_idname = "TLOUKIT_PT_split"
    bl_label = "Split meshes"
    bl_order = 6
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        row = layout.row(align=True)
        row.prop(scene, "tloukit_split_x")
        row.prop(scene, "tloukit_split_y")
        row.prop(scene, "tloukit_split_z")
        layout.operator("tloukit.split_axes", icon="MOD_EXPLODE")
        report = scene.get("tloukit_split_report", "") or ""
        if report:
            box = layout.box()
            for line in report.splitlines()[:12]:
                box.label(text=line[:64])


# ------------------------------------------------------------------- register
classes = (TLOUKIT_OT_isolate_part, TLOUKIT_OT_show_all, TLOUKIT_OT_toggle_variants,
           TLOUKIT_OT_select_material_users, TLOUKIT_OT_check_weights,
           TLOUKIT_OT_merge_slots, TLOUKIT_OT_split_axes,
           TLOUKIT_OT_limit_influences, TLOUKIT_OT_transfer_weights,
           TLOUKIT_OT_pair_target, TLOUKIT_OT_auto_pair, TLOUKIT_OT_clear_pairing,
           TLOUKIT_OT_use_project_dir,
           TLOUKIT_OT_replace_part, TLOUKIT_OT_replace_many,
           TLOUKIT_OT_bind_to_skeleton,
           TLOUKIT_OT_use_active_bone, TLOUKIT_OT_bind_to_bone,
           TLOUKIT_OT_clean_groups,
           TLOUKIT_OT_isolate_bones, TLOUKIT_OT_show_all_bones, TLOUKIT_OT_pack_images,
           TLOUKIT_OT_mark_for_export, TLOUKIT_OT_export_selection,
           TLOUKIT_OT_export_raw,
           TLOUKIT_PT_outfit, TLOUKIT_PT_materials, TLOUKIT_PT_replace,
           TLOUKIT_PT_weights, TLOUKIT_PT_bones, TLOUKIT_PT_build,
           TLOUKIT_PT_split)


@bpy.app.handlers.persistent
def _on_load_project(_dummy):
    """A .blend exported by TLOUKIT knows its project: default the output there."""
    try:
        scene = bpy.context.scene
        if scene is None:
            return
        current = str(scene.tloukit_out_dir or "").strip()
        if current in ("", "//tloukit_export"):
            folder = _project_blender_dir()
            if folder is not None:
                scene.tloukit_out_dir = str(folder)
                print("[TLOUKIT] export folder from project: %s" % folder)
    except Exception as ex:
        print("[TLOUKIT] project folder lookup skipped: %s" % ex)


def _update_display(self, context):
    _apply_bone_display(context.scene)


def _update_markers(self, context):
    _apply_markers(context.scene)


def _update_marker_size(self, context):
    _resize_markers(context.scene)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.tloukit_out_dir = StringProperty(
        name="Output", subtype="DIR_PATH", default="//tloukit_export")
    bpy.types.Scene.tloukit_split_x = BoolProperty(name="Split X")
    bpy.types.Scene.tloukit_split_y = BoolProperty(name="Split Y")
    bpy.types.Scene.tloukit_split_z = BoolProperty(name="Split Z")
    bpy.types.Scene.tloukit_split_report = StringProperty(default="")
    bpy.types.Scene.tloukit_export_name = StringProperty(
        name="File name", default="selection",
        description="File name for Export and Export raw, without the "
                    "extension (the manifest keeps its fixed name)")
    bpy.types.Scene.tloukit_apply_modifiers = BoolProperty(
        name="Apply modifiers on export",
        default=False,
        description="Bake non-armature modifiers (Mirror, Decimate, …) into "
                    "the exported GLB. Off, the export writes the base mesh "
                    "and a Mirror would silently ship half a shoe")
    bpy.types.Scene.tloukit_report = StringProperty(default="")
    if _on_load_project not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_project)
    bpy.types.Scene.tloukit_bone = StringProperty(
        name="Bone", default="",
        description="Bone that 'Bind to bone' attaches the selected mesh to")
    bpy.types.Scene.tloukit_use_donor_material = BoolProperty(
        name="Use the game material", default=False,
        description="Give your mesh the material of the part it replaces "
                    "(textures then come from the game). Off: your own textures stay yours")
    bpy.types.Scene.tloukit_bone_display = EnumProperty(
        name="Display",
        items=[("OCTAHEDRAL", "Octahedral", "Classic bone shape"),
               ("STICK", "Stick", "Thin lines — best for a 1000-bone rig"),
               ("WIRE", "Wire", "Edges only"),
               ("BBONE", "B-Bone", "Curved segments"),
               ("ENVELOPE", "Envelope", "Influence radii")],
        default="OCTAHEDRAL", update=_update_display)
    bpy.types.Scene.tloukit_bone_in_front = BoolProperty(
        name="In front", default=True,
        description="Draw bones through the mesh", update=_update_display)
    bpy.types.Scene.tloukit_bone_names = BoolProperty(
        name="Names", default=False,
        description="Show bone names", update=_update_display)
    bpy.types.Scene.tloukit_markers = BoolProperty(
        name="Joint markers", default=False,
        description="Draw a small marker on every bone that moves the selected mesh",
        update=_update_markers)
    bpy.types.Scene.tloukit_marker_size = FloatProperty(
        name="Size", default=0.02, min=0.001, max=0.5, subtype="DISTANCE",
        update=_update_marker_size)


def unregister():
    try:
        if _on_load_project in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.remove(_on_load_project)
    except Exception:
        pass
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    for prop in ("tloukit_out_dir", "tloukit_export_name",
                 "tloukit_split_x", "tloukit_split_y", "tloukit_split_z",
                 "tloukit_split_report",
                 "tloukit_apply_modifiers", "tloukit_report",
                 "tloukit_bone",
                 "tloukit_use_donor_material",
                 "tloukit_bone_display",
                 "tloukit_bone_in_front", "tloukit_bone_names",
                 "tloukit_markers", "tloukit_marker_size"):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)


if __name__ == "__main__":
    register()
