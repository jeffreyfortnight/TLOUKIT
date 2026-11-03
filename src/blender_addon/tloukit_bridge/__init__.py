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
    Build     mark objects, write a manifest, export GLB

Nothing here invents data: every number comes from the scene itself.
"""
import json
import os
import pathlib

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty,
                       StringProperty)
from bpy.types import Operator, Panel

bl_info = {
    "name": "TLOUKIT Bridge",
    "author": "TLOUKIT",
    "version": (0, 2, 2),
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


def _set_report(scene, text):
    scene["tloukit_report"] = text
    print("[TLOUKIT] " + text.replace("\n", " | "))


def _transfer_weights(context, src, targets, replace_existing=True):
    """Copy vertex weights from `src` onto every object in `targets`."""
    done = 0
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
                print("[TLOUKIT] transfer failed on %s: %s" % (ob.name, ex))
    for ob in targets:
        _prune_groups(ob)
        context.view_layer.objects.active = ob
        for v in ob.data.vertices:
            v.select = True
        try:
            bpy.ops.object.vertex_group_normalize_all(lock_active=False)
        except Exception:
            pass
    return done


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
    # An imported mesh is usually parented to the rig of the game it came from.
    # Keep its place, but follow the game skeleton from now on.
    if ob.parent is not None and ob.parent.type == "ARMATURE" and ob.parent is not arm:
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
            bad_sum = unweighted = unknown = 0
            max_inf = 0
            for v in ob.data.vertices:
                if not v.groups:
                    unweighted += 1
                    continue
                total = sum(g.weight for g in v.groups)
                if abs(total - 1.0) > 1e-3:
                    bad_sum += 1
                max_inf = max(max_inf, len(v.groups))
                if bones and any(groups.get(g.group) not in bones for g in v.groups):
                    unknown += 1
            worst = max(worst, bad_sum, unweighted, unknown)
            lines.append("%s: verts %d, max %d inf, sum!=1 %d, unweighted %d, unknown bone %d"
                         % (ob.name[:42], len(ob.data.vertices), max_inf, bad_sum,
                            unweighted, unknown))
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
        for ob in objs:
            context.view_layer.objects.active = ob
            for v in ob.data.vertices:
                v.select = True
            bpy.ops.object.vertex_group_limit_total(limit=self.limit)
            bpy.ops.object.vertex_group_normalize_all(lock_active=False)
        self.report({"INFO"}, "limited to %d influences on %d mesh(es)" % (self.limit, len(objs)))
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
        done = _transfer_weights(context, src, targets, self.replace_existing)
        self.report({"INFO"}, "weights transferred to %d mesh(es); normalised, empty groups dropped" % done)
        return {"FINISHED"}


class TLOUKIT_OT_replace_part(Operator):
    bl_idname = "tloukit.replace_part"
    bl_label = "Replace with active"
    bl_description = ("Swap a game part with your mesh: weights from the game part, "
                      "bind to the game skeleton, inherit its PAK/submesh identity")
    bl_options = {"REGISTER", "UNDO"}

    use_donor_material: BoolProperty(
        name="Use the game material", default=False,
        description="Give your mesh the material of the part it replaces "
                    "(textures then come from the game, not from your file). "
                    "Off by default: your own textures stay yours")

    def execute(self, context):
        selected = [o for o in context.selected_objects if o.type == "MESH"]
        if not selected:
            self.report({"WARNING"}, "select your mesh and the game part")
            return {"CANCELLED"}
        # The game part is the one that carries `source_pak`. Which of the two
        # was clicked last does not matter: with exactly one game part in the
        # selection it is the donor, everything else is yours.
        parts = [o for o in selected if o.get("source_pak")]
        active = context.active_object
        donor = None
        if active is not None and active.type == "MESH" and active.get("source_pak"):
            donor = active
        elif len(parts) == 1:
            donor = parts[0]
        elif len(parts) > 1:
            self.report({"WARNING"}, "%d game parts selected — pick exactly one" % len(parts))
            return {"CANCELLED"}
        if donor is None:
            self.report({"WARNING"}, "no game part in the selection (an object with source_pak)")
            return {"CANCELLED"}
        targets = [o for o in selected if o is not donor and not o.get("source_pak")]
        skipped = len(selected) - 1 - len(targets)
        if not targets:
            self.report({"WARNING"}, "select your own mesh too — the game part alone cannot be replaced")
            return {"CANCELLED"}
        arm = _game_armature(context.scene)
        if arm is None:
            self.report({"WARNING"}, "no armature in the scene")
            return {"CANCELLED"}

        part = _part_of(donor)
        pak = str(donor.get("source_pak") or "")
        submesh = donor.get("source_submesh")
        lod = donor.get("source_lod")
        path = str(donor.get("source_path") or "")

        done = _transfer_weights(context, donor, targets, replace_existing=True)
        for ob in targets:
            _apply_object_transform(context, ob)
            _bind(context, ob, arm)
            ob["tloukit_part"] = part or ob.name
            ob["tloukit_replaces"] = donor.name
            if pak:
                ob["source_pak"] = pak
            if submesh is not None:
                ob["source_submesh"] = int(submesh)
            if lod is not None:
                ob["source_lod"] = int(lod)
            if path:
                ob["source_path"] = path
            if self.use_donor_material and donor.material_slots:
                mats = [s.material for s in donor.material_slots if s.material]
                if mats:
                    ob.data.materials.clear()
                    for mat in mats:
                        ob.data.materials.append(mat)
                    for poly in ob.data.polygons:
                        poly.material_index = 0
        donor.hide_set(True)
        if donor.get("tloukit_part"):
            del donor["tloukit_part"]
        donor["tloukit_replaced_by"] = targets[0].name

        _set_report(context.scene,
                    "replaced %s with %s\npart %s, pak %s, submesh %s, bones %d, materials %d\n"
                    "original hidden — Outfit > Show all to bring it back%s"
                    % (donor.name[:40], ", ".join(o.name for o in targets)[:60],
                       part, pak or "-", submesh, len(_used_bone_names(targets[0])),
                       len(targets[0].material_slots),
                       ", %d game part(s) skipped" % skipped if skipped else ""))
        self.report({"INFO"}, "replaced %s (%d mesh(es) -> part %s)"
                    % (donor.name[:30], done, part or "?"))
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
        removed = 0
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
        meshes = [o for o in scene.objects if o.type == "MESH" and o.get("tloukit_part")]
        if not meshes:
            meshes = [o for o in context.selected_objects if o.type == "MESH"]
        if not meshes and context.active_object and context.active_object.type == "MESH":
            meshes = [context.active_object]
        if not meshes:
            self.report({"WARNING"}, "nothing marked or selected")
            return {"CANCELLED"}
        manifest = {
            "schema": "tloukit-bridge-export/2",
            "blend": bpy.data.filepath,
            "objects": [{"object": o.name,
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
                         "groups": len(o.vertex_groups)} for o in meshes],
        }
        (out / "tloukit_bridge_manifest.json").write_text(
            json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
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
        glb = out / "selection.glb"
        try:
            bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB",
                                      use_selection=True, export_yup=True,
                                      export_apply=False, export_extras=True)
        except Exception as ex:
            self.report({"WARNING"}, "GLB export failed: %s" % ex)
        self.report({"INFO"}, "%d mesh(es) -> %s" % (len(meshes), out))
        return {"FINISHED"}


# --------------------------------------------------------------------- panels
class _Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "TLOUKIT"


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


class TLOUKIT_PT_replace(_Base, Panel):
    bl_idname = "TLOUKIT_PT_replace"
    bl_label = "Replace part"
    bl_order = 2

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        selected = [o for o in context.selected_objects if o.type == "MESH"]
        parts = [o for o in selected if o.get("source_pak")]
        targets = [o for o in selected if not o.get("source_pak")]
        box = layout.box()
        if targets and parts:
            box.label(text="Your mesh:", icon="MESH_DATA")
            for ob in targets[:3]:
                box.label(text="  " + ob.name[:34])
            box.label(text="Replaces:", icon="IMPORT")
            for ob in parts[:2]:
                box.label(text="  " + ob.name[:34])
            donor = parts[0]
            pak = str(donor.get("source_pak") or "-")
            box.label(text="  %s · %s" % (_part_of(donor) or "?", pak), icon="PACKAGE")
        elif parts and not targets:
            box.label(text="Game part selected.", icon="INFO")
            box.label(text="Add your mesh to the selection.")
        else:
            box.label(text="Select your mesh", icon="INFO")
            box.label(text="and the game part together.")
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
        layout.prop(scene, "tloukit_out_dir", text="")
        row = layout.row(align=True)
        row.operator("tloukit.mark_for_export", icon="CHECKMARK")
        row.operator("tloukit.export_selection", text="Export", icon="EXPORT")
        marked = [o for o in scene.objects if o.type == "MESH" and o.get("tloukit_part")]
        layout.label(text="marked: %d mesh(es)" % len(marked))
        box = layout.box()
        for ob in marked[:6]:
            pak = str(ob.get("source_pak") or "")
            sub = ob.get("source_submesh")
            box.label(text="%s" % ob.name[:30])
            box.label(text="   %s · submesh %s" % (pak or "no pak", sub if sub is not None else "-"))


# ------------------------------------------------------------------- register
classes = (TLOUKIT_OT_isolate_part, TLOUKIT_OT_show_all, TLOUKIT_OT_toggle_variants,
           TLOUKIT_OT_select_material_users, TLOUKIT_OT_check_weights,
           TLOUKIT_OT_limit_influences, TLOUKIT_OT_transfer_weights,
           TLOUKIT_OT_replace_part, TLOUKIT_OT_bind_to_skeleton, TLOUKIT_OT_clean_groups,
           TLOUKIT_OT_isolate_bones, TLOUKIT_OT_show_all_bones, TLOUKIT_OT_pack_images,
           TLOUKIT_OT_mark_for_export, TLOUKIT_OT_export_selection,
           TLOUKIT_PT_outfit, TLOUKIT_PT_materials, TLOUKIT_PT_replace,
           TLOUKIT_PT_weights, TLOUKIT_PT_bones, TLOUKIT_PT_build)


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
    bpy.types.Scene.tloukit_report = StringProperty(default="")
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
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    for prop in ("tloukit_out_dir", "tloukit_report", "tloukit_use_donor_material",
                 "tloukit_bone_display",
                 "tloukit_bone_in_front", "tloukit_bone_names",
                 "tloukit_markers", "tloukit_marker_size"):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)


if __name__ == "__main__":
    register()
