"""Blender-side GLB import smoke + neutral-position preservation test.

Run inside Blender:
  blender --background --python blender_import_smoke.py -- file.glb

TLOUKIT_SMOKE JSON distinguishes a successful import from verified geometry. The
latter requires source_pak/source_submesh provenance and a neutral-pose position
comparison against the original GLB POSITION accessors.
"""
import sys
from pathlib import Path

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not args:
    raise SystemExit("Usage: blender --background --python blender_import_smoke.py -- file.glb")
source = Path(args[0]).resolve()
if not source.is_file():
    raise FileNotFoundError(source)

import bpy  # noqa: E402
import json  # noqa: E402

# In a source checkout the helper lives at src/app/resources; in the frozen
# portable runtime it is placed beside the other Blender resources.
_script_dir = Path(__file__).resolve().parent
_candidates = [_script_dir.parent / "resources",
               _script_dir.parent / "app" / "resources"]
for _candidate in _candidates:
    if (_candidate / "glb_position_validation.py").is_file():
        sys.path.insert(0, str(_candidate))
        break
from glb_position_validation import glb_expected_positions, validate_imported_objects  # noqa: E402

_expected_positions, _expected_mesh_names, _expected_mesh_nodes = glb_expected_positions(source)
_gltf_raw = source.read_bytes()
_jlen = int.from_bytes(_gltf_raw[12:16], 'little')
_gltf = json.loads(_gltf_raw[20:20 + _jlen])
_expected_mesh_names = {m.get('name', '') for m in _gltf.get('meshes', [])} | _expected_mesh_names
_expected_joints = max((len(s.get('joints', [])) for s in _gltf.get('skins', [])), default=0)

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
before = set(bpy.data.objects)
operator_props = bpy.ops.import_scene.gltf.get_rna_type().properties
settings = {"filepath": str(source), "merge_vertices": False}
# The ASTRA reference importer uses these options to reconstruct the original
# neutral bind pose; default glTF import can display otherwise-correct parts far
# from their intended positions. Add options only when this Blender build exposes them.
for key, value in (("guess_original_bind_pose", True),
                   ("bone_heuristic", "BLENDER"),
                   ("import_shading", "NORMALS")):
    if key in operator_props:
        settings[key] = value
import_result = bpy.ops.import_scene.gltf(**settings)
if "FINISHED" not in import_result:
    raise RuntimeError(f"glTF import did not finish: {import_result}")
new_objects = set(bpy.data.objects) - before

# Blender 5.x can create a 42-vertex Icosphere under glTF_not_exported. Remove
# only the known untagged importer residue, never a source-tagged game mesh.
# NOTE: attribute access on a removed RNA object raises ReferenceError, so the
# surviving set is partitioned during removal instead of filtering by name after.
removed_residue = []
live_objects = []
for obj in list(new_objects):
    if (obj.type == "MESH" and obj.get("source_pak") is None
            and obj.get("source_submesh") is None
            and obj.name.lower().startswith("icosphere")
            and len(obj.data.vertices) == 42 and len(obj.vertex_groups) == 0):
        removed_residue.append(obj.name)
        bpy.data.objects.remove(obj, do_unlink=True)
    else:
        live_objects.append(obj)
new_objects = set(live_objects)

meshes = [o for o in new_objects if o.type == "MESH"]
armatures = [o for o in new_objects if o.type == "ARMATURE"]
if _expected_mesh_names and not meshes:
    raise AssertionError(f"expected meshes {_expected_mesh_names} not imported; "
                         f"scene has {[o.name for o in bpy.context.scene.objects]}")
if _expected_mesh_nodes and not meshes:
    raise AssertionError("GLB imported without mesh objects")
uv_total = 0
for obj in meshes:
    if len(obj.data.vertices) == 0:
        raise AssertionError(f"Empty mesh: {obj.name}")
    uv_total += len(obj.data.uv_layers)
vgroups = {o.name: len(o.vertex_groups) for o in meshes}
bones = {a.name: len(a.data.bones) for a in armatures}
position_report = validate_imported_objects(source, new_objects)
payload = {
    "file": source.name,
    "meshes": len(meshes),
    "armatures": len(armatures),
    "vertices": sum(len(o.data.vertices) for o in meshes),
    "polygons": sum(len(o.data.polygons) for o in meshes),
    "uv_layers": uv_total,
    "vertex_groups": vgroups,
    "armature_bones": bones,
    "expected_skeleton_joints": _expected_joints,
    "import_settings": settings,
    "removed_import_residue": removed_residue,
    "mesh_position_checks": position_report.get("checks", []),
    "geometry_position_ok": bool(position_report.get("geometry_position_ok")),
    "max_neutral_error": position_report.get("max_neutral_error"),
    "position_report": position_report,
    "ok": bool(meshes) and bool(position_report.get("geometry_position_ok"))
          if _expected_mesh_nodes else not meshes,
}
print("TLOUKIT_SMOKE:" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
