"""Run only inside Blender, on a fresh scene. No modification of input GLBs."""
import bpy,json,sys,hashlib
from pathlib import Path
# glb_position_validation.py ships beside this script both in a source checkout
# (app/resources) and in the frozen runtime (resources/); Blender does not put
# the script directory on sys.path reliably, so bootstrap it explicitly.
_here = Path(__file__).resolve().parent
sys.path.insert(0, str(_here))
# 2026-10-28 (user report: ".blend never appears"): this used to add
# parent.parent unconditionally. In the frozen build that is `_internal/`, which
# holds our own compiled extension modules (_ctypes.pyd, python3xx.dll, ...).
# Blender's glTF importer then failed with
#   ImportError: Module use of python312.dll conflicts with this version of Python
# and exited 0, so the app reported "scene was not published" with no visible
# reason. material_map.py is shipped beside this script instead (see
# TLOUKIT.spec); the extra path is only added for a source checkout.
_app = _here.parent
if (_app / 'material_map.py').is_file() and str(_app) not in sys.path:
    sys.path.append(str(_app))
from glb_position_validation import validate_imported_objects
_args=sys.argv[sys.argv.index('--')+1:]
manifest,dest=Path(_args[0]),Path(_args[1])
fmt=(_args[2] if len(_args)>2 else 'blend').lower()
data=json.loads(manifest.read_text(encoding='utf-8'))

def glb_mesh_names(path):
    """Mesh names actually stored in the GLB (importer junk is not listed here)."""
    try:
        raw=Path(path).read_bytes()
        jlen=int.from_bytes(raw[12:16],'little')
        g=json.loads(raw[20:20+jlen])
        return {m.get('name','') for m in g.get('meshes',[])}
    except Exception:
        return set()


from name_contract import object_name  # noqa: E402  (ships beside this script)


def rename_meshes(objects, part):
    """Give every imported mesh a readable, unique name and keep the machine one.

    Contract (name_contract.py): the object is '<part>.<Label>' where part is the
    PAK stem; the original submesh name stays in `tloukit_mesh` and the
    exporter's own `source_pak` / `source_submesh` props are untouched — that is
    what the future build step reads. Renaming happens AFTER the geometry
    validation, which matches objects by their imported names.
    """
    used = {o.name for o in bpy.data.objects}
    renamed = 0
    for obj in sorted(objects, key=lambda o: o.name):
        if obj.type != 'MESH':
            continue
        original = obj.name
        obj['tloukit_mesh'] = original
        obj['tloukit_part'] = part
        name = object_name(part, original, used)
        used.discard(original)
        used.add(name)
        obj.name = name
        if obj.data is not None:
            obj.data.name = name
        renamed += 1
    return renamed


bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
geometry_reports=[]
file_collections=[]
file_stems=[]
for rec in data['files']:
    before=set(bpy.data.objects)
    path=manifest.parent/rec['file']
    operator_props=bpy.ops.import_scene.gltf.get_rna_type().properties
    settings={'filepath':str(path),'merge_vertices':False}
    # Match ASTRA's reference import. The default bind-pose guess can leave valid
    # skinned parts displaced in Blender even though their GLB POSITION arrays are correct.
    for key,value in (('guess_original_bind_pose',True),('bone_heuristic','BLENDER'),('import_shading','NORMALS')):
        if key in operator_props:settings[key]=value
    result=bpy.ops.import_scene.gltf(**settings)
    if 'FINISHED' not in result:raise RuntimeError(f'glTF import did not finish for {path}: {result}')
    new=set(bpy.data.objects)-before
    expected=glb_mesh_names(path)
    for obj in list(new):
        # Remove only the known Blender 5.x 42-vertex untagged import residue.
        if (obj.type=='MESH' and obj.get('source_pak') is None
                and obj.get('source_submesh') is None and obj.name.lower().startswith('icosphere')
                and len(obj.data.vertices)==42 and not len(obj.vertex_groups)):
            bpy.data.objects.remove(obj,do_unlink=True)
    new={o for o in bpy.data.objects if o in new}
    position_report=validate_imported_objects(path,new)
    geometry_reports.append({'file':rec['file'],**position_report})
    if not position_report.get('geometry_position_ok'):
        report_path=dest.with_name(dest.stem+'_geometry_validation.json')
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps({'status':'FAILED','files':geometry_reports},indent=2,ensure_ascii=False),encoding='utf-8')
        print('TLOUKIT_BLEND_GEOMETRY_FAILED',json.dumps(geometry_reports[-1],ensure_ascii=False))
        raise RuntimeError(f"neutral-pose geometry validation failed for {rec['file']}: {position_report.get('reason','see scene_geometry_validation.json')}")
    coll=bpy.data.collections.new(path.parent.name+' / '+path.stem)
    bpy.context.scene.collection.children.link(coll)
    file_collections.append(coll)
    file_stems.append((coll,path.stem))
    for obj in new:
        for old in list(obj.users_collection):old.objects.unlink(obj)
        coll.objects.link(obj)
    coll.hide_viewport=path.parent.name not in ('LOD0','skeletons')
    coll.hide_render=coll.hide_viewport
    try:
        rename_meshes(new, path.stem)
    except Exception as ex:
        print('TLOUKIT_BLEND_RENAME_WARNING %s: %s' % (type(ex).__name__, ex))

# 2026-10-30 (owner: "на лице каша из костей, на руках и ногах всё нормально").
# Measured cause, not a guess: the glTF importer gives EVERY childless bone the
# same default tail length — 94.6 cm on ellie-skel — so 399 leaf bones (351 of
# them facial) are drawn as metre-long spikes crossing the whole head. Bone
# POSITIONS are correct (worst face bone is 4.6 cm from the mesh surface; the
# only far ones are spine helpers at the neck), and the bind contract
# world x inverseBind = I holds to 7e-8. So the fix is display-only: keep the
# direction, cut the length of an over-long leaf bone to 2 cm. Bone matrices are
# unchanged (direction preserved, length is not part of the deform matrix), so
# skinning and the geometry validation stay exactly as they were.
def shorten_leaf_bones(max_len=0.02, threshold=0.05):
    changed=0
    for arm in [o for o in bpy.data.objects if o.type=='ARMATURE']:
        if not arm.data.bones:continue
        try:
            bpy.context.view_layer.objects.active=arm
            arm.select_set(True)
            bpy.ops.object.mode_set(mode='EDIT')
        except Exception:
            continue
        for eb in arm.data.edit_bones:
            d=eb.tail-eb.head
            kids=list(eb.children)
            if kids:
                # A bone whose children all sit on top of it has no usable
                # direction either: Blender falls back to the same 94.6 cm tail
                # (`root` above `spinea` is the common case).
                nearest=min((k.head-eb.head).length for k in kids)
                if nearest>0.05 or d.length<=threshold:
                    continue
            elif d.length<=threshold:
                continue
            if d.length>1e-6:
                eb.tail=eb.head+d.normalized()*max_len
                changed+=1
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except Exception:
            pass
    return changed

try:
    _short=shorten_leaf_bones()
    bpy.context.scene['tloukit_leaf_bones_shortened']=_short
    print('TLOUKIT_BLEND_LEAF_BONES shortened=%d' % _short)
except Exception as ex:
    print('TLOUKIT_BLEND_LEAF_BONES_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-31 (owner reminder: "хвосты в разные стороны создают видимость хаоса").
# После укорачивания листовые хвосты выравниваются по направлению родительской
# кости — тот же порядок, что владелец одобрил в линейках Blender MCP. Правка
# касается только хвостов листовых костей: rest-pose геометрия не двигается
# (деформация в rest = identity), geometry validation подтверждает позиции
# вершин; анимаций мы не экспортируем, так что семантика осей не задействована.
def align_leaf_tails_to_parents(leaf_len=0.02):
    aligned=0
    for arm in [o for o in bpy.data.objects if o.type=='ARMATURE']:
        if not arm.data.bones:continue
        try:
            bpy.context.view_layer.objects.active=arm
            bpy.ops.object.mode_set(mode='EDIT')
        except Exception:
            continue
        eb_map={eb.name:eb for eb in arm.data.edit_bones}
        for eb in arm.data.edit_bones:
            if eb.parent is None or eb.children:continue
            p=eb_map.get(eb.parent.name)
            d=p.tail-p.head
            if d.length>1e-6:
                eb.tail=eb.head+d.normalized()*leaf_len
                aligned+=1
        bpy.ops.object.mode_set(mode='OBJECT')
    return aligned

try:
    _aligned=align_leaf_tails_to_parents()
    bpy.context.scene['tloukit_leaf_bones_aligned']=_aligned
    print('TLOUKIT_BLEND_LEAF_BONES_ALIGNED %d' % _aligned)
except Exception as ex:
    print('TLOUKIT_BLEND_LEAF_BONES_ALIGNED_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-28 (owner report: "у каждого меша свой скелет — это проблема"): every
# part GLB carries its own copy of the same rig (ellie-body.glb, ellie-head.glb,
# ... each hold 1074 joints), so a scene of 8 parts had 8 identical armatures.
# The parts are skinned to the same rest pose, so one armature can drive them
# all: point every Armature modifier and every parent link at a single rig and
# delete the duplicates. Vertex groups are matched by bone NAME, which is
# exactly what a shared rig needs — nothing is renamed or re-posed.
def merge_identical_armatures():
    # Escape hatch for diagnosis: TLOUKIT_NO_RIG_MERGE=1 keeps every imported rig.
    import os as _os
    if _os.environ.get('TLOUKIT_NO_RIG_MERGE') == '1':
        return {'before':len([o for o in bpy.data.objects if o.type=='ARMATURE']),
                'merged':0,'groups':0,'skipped':'disabled by TLOUKIT_NO_RIG_MERGE'}
    arms=[o for o in bpy.data.objects if o.type=='ARMATURE']
    if len(arms)<2:return {'before':len(arms),'merged':0,'groups':0}
    groups={}
    for a in arms:
        sig=frozenset(b.name for b in a.data.bones)
        groups.setdefault(sig,[]).append(a)
    merged=0; kept_groups=0; refused=[]
    for sig,members in groups.items():
        if len(members)<2:continue
        # 2026-10-28 (user report, screenshot 73): merging by bone NAME SET alone
        # is not enough. Two rigs can carry the same 1074 bones with different
        # rest matrices; re-pointing a skinned mesh at such a rig deforms it into
        # spikes (the classic bind-pose mismatch). Only merge rigs whose rest
        # pose is identical, otherwise keep them and say why.
        ref=members[0]
        same=[m for m in members
              if m is ref or _rest_pose_delta(ref,m)<=1e-4]
        if len(same)<2:
            refused.append([m.name for m in members])
            continue
        kept_groups+=1
        def rank(o):
            dedicated=any(c.name.split(' / ')[0].strip()=='skeletons' for c in o.users_collection)
            return (0 if dedicated else 1,len(o.name),o.name)
        keep=sorted(same,key=rank)[0]
        for a in same:
            if a is keep:continue
            for mesh in [o for o in bpy.data.objects if o.type=='MESH']:
                for m in mesh.modifiers:
                    if m.type=='ARMATURE' and m.object is a:m.object=keep
            for child in list(a.children):
                world=child.matrix_world.copy()
                child.parent=keep
                child.matrix_world=world
            bpy.data.objects.remove(a,do_unlink=True)
            merged+=1
        keep.name=f'{keep.name} (shared rig)'
        keep['tloukit_shared_rig']=True
    return {'before':len(arms),'merged':merged,'groups':kept_groups,
            'refused':refused}


def _rest_pose_delta(a, b):
    """Largest difference between two armatures' bone rest matrices."""
    if len(a.data.bones)!=len(b.data.bones):return 1.0
    worst=0.0
    for bone in a.data.bones:
        other=b.data.bones.get(bone.name)
        if other is None:return 1.0
        for i in range(4):
            for j in range(4):
                d=abs(bone.matrix_local[i][j]-other.matrix_local[i][j])
                if d>worst:worst=d
    return worst

try:
    _rig=merge_identical_armatures()
    bpy.context.scene['tloukit_armatures_before']=_rig['before']
    bpy.context.scene['tloukit_armatures_merged']=_rig['merged']
    print('TLOUKIT_BLEND_RIGS armatures_before=%d merged=%d groups=%d'
          % (_rig['before'],_rig['merged'],_rig['groups']))
except Exception as ex:
    print('TLOUKIT_BLEND_RIGS_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-29 (owner report: "кости лица и волос выглядят как каша, а тело нормально").
# The rig is correct — every joint satisfies world @ inverseBind = identity to
# 7e-8 (checked with tools/check_skin_bind.py) — but it is dense where the game
# needs it: 1074 joints, 422 of them inside the head volume, plus a second
# 224-bone `*_hair_cloth` rig for the hair. In the viewport that reads as a ball
# of octahedra. Bones are now sorted into collections (body/face/hair/cloth/
# weapons/accessories) and drawn as sticks, so the face rig is one click away
# instead of hiding the body rig.
_FACE_TOKENS=('eye','brow','lip','cheek','nose','chin','lash','jaw','tongue',
              'teeth','tooth','mouth','gum','palate','temple','forehead','head','neck')
_WEAPON_TOKENS=('rifle','bow_string','bow_','arrow','quiver','holster','weapon','gun','magazine')
_CLOTH_TOKENS=('cloth','twist','jacket','shirt','sleeve','hoodie','pants','skirt','coat')
_ACC_TOKENS=('backpack','carrier','pouch','belt','strap','bandage','bracelet','watch','mask')

def _bone_group(name):
    low=name.lower()
    if 'hair' in low:return 'hair'
    if any(t in low for t in _WEAPON_TOKENS):return 'weapons'
    # facial helpers are named l_/r_/m_ + part + index (l_outereye_19, m_neck_5);
    # the structural `head`/`neck` bones have no side prefix and stay in body.
    if low[:2] in ('l_','r_','m_') and any(t in low for t in _FACE_TOKENS):return 'face'
    if any(t in low for t in _CLOTH_TOKENS):return 'cloth'
    if any(t in low for t in _ACC_TOKENS):return 'accessories'
    return 'body'

def organise_bones():
    made={}
    for arm in [o for o in bpy.data.objects if o.type=='ARMATURE']:
        ad=arm.data
        colls={}
        for g in ('body','face','hair','cloth','weapons','accessories'):
            try:colls[g]=ad.collections.new(g)
            except Exception:colls[g]=None
        counts={}
        for bone in ad.bones:
            g=_bone_group(bone.name)
            counts[g]=counts.get(g,0)+1
            if colls.get(g) is not None:
                try:colls[g].assign(bone)
                except Exception:pass
        try:ad.display_type='OCTAHEDRAL'
        except Exception:pass
        try:arm.show_in_front=False
        except Exception:pass
        arm['tloukit_bone_groups']=counts
        made[arm.name]=counts
    return made

try:
    _bones=organise_bones()
    bpy.context.scene['tloukit_bone_groups']=json.dumps(_bones)
    for _n,_c in _bones.items():
        print('TLOUKIT_BLEND_BONES rig=%s %s' % (_n,_c))
except Exception as ex:
    print('TLOUKIT_BLEND_BONES_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-31 (owner decision after the lineup acceptance): every armature gets
# the agreed uniform bone view — an octahedron with joint balls, FIXED size
# (1.6 cm, the size of c_patrol_hair_01) for every bone regardless of length.
# Display-only: bone matrices, skinning and geometry are untouched, so the
# geometry validation is unaffected.
def apply_uniform_bone_view(size=0.016):
    import bmesh,mathutils
    mesh=bpy.data.meshes.get('tloukit_bone_shape')
    if mesh is None:
        bm=bmesh.new()
        w=0.12
        octa_v=[(0,0,0),(0,1,0),(w,0.5,0),(-w,0.5,0),(0,0.5,w),(0,0.5,-w)]
        octa_f=[(0,2,1),(0,1,3),(0,4,1),(0,1,5),(1,3,2),(1,4,3),(1,5,4),(1,2,5)]
        bv=[bm.verts.new(v) for v in octa_v]
        for f in octa_f:bm.faces.new([bv[i] for i in f])
        bmesh.ops.create_uvsphere(bm,u_segments=10,v_segments=6,radius=0.14)
        bmesh.ops.create_uvsphere(bm,u_segments=10,v_segments=6,radius=0.10,
                                  matrix=mathutils.Matrix.Translation((0,1,0)))
        mesh=bpy.data.meshes.new('tloukit_bone_shape')
        bm.to_mesh(mesh);bm.free();mesh.update()
    shape=bpy.data.objects.get('tloukit_bone_shape_obj')
    if shape is None:
        shape=bpy.data.objects.new('tloukit_bone_shape_obj',mesh)
    count=0
    for arm in [o for o in bpy.data.objects if o.type=='ARMATURE']:
        for pb in arm.pose.bones:
            pb.custom_shape=shape
            pb.use_custom_shape_bone_size=False
            pb.custom_shape_scale_xyz=(size,size,size)
            count+=1
    return count

try:
    _shaped=apply_uniform_bone_view()
    bpy.context.scene['tloukit_bone_view_bones']=_shaped
    print('TLOUKIT_BLEND_BONE_VIEW bones=%d size=0.016' % _shaped)
except Exception as ex:
    print('TLOUKIT_BLEND_BONE_VIEW_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-31 (owner decision): the look records deliberately carry COMBAT
# VARIANTS of the same body region (head-01-gun-l/r/center, body-pose1,
# chopped/detached pieces) — the game swaps them on damage. Exporting them all
# is faithful to the record, but stacked in one view they hide the intact
# character. Variant parts now move into a separate "[damage variants]"
# collection, hidden by default — one click to reveal. Classification is by
# the recorded part NAME (the variants are named in the data); the base parts
# stay exactly where they were.
_VARIANT_TOKENS=('-gun-l','-gun-r','-gun-center','-chopped-','-detached-','-pustule')
# 2026-11-02: a trailing body-region word is a part, never a state of the part
# before it. Without this guard `ellie-seattle-tshirt-arms` was read as a damage
# variant of `ellie-seattle-tshirt` and moved into the hidden
# '[damage variants]' collection — the exported .blend then opened with the arms
# and legs of the outfit invisible (measured: 5 of 28 meshes, visible_get False).
_REGION_TAIL={'head','body','arms','arm','legs','leg','hair','hands','hand','feet',
              'foot','torso','face','eyes','eye','teeth','neck','backpack','jacket',
              'shirt','tshirt','pants','shorts','shoes','boots','holster','mask',
              'cloth','belt','hat','glasses'}
def _is_variant_stem(stem):
    low=stem.lower()
    import re as _re
    return any(t in low for t in _VARIANT_TOKENS) or bool(_re.search(r'-pose\d+$',low))

def _variant_base(stem, all_stems):
    """Base stem of a damage/state variant, or None.

    Measured naming patterns in the shipped look records:
      bloater:  bloater-head-01 + bloater-head-01-gun-l/-r/-center   (extension)
      scar:     scar-brute-female-torso + -torso-uparm-l/-loarm-r     (extension)
                scar-brute-female-head-01 + -head-bitten/-healed/
                -head-smashed/-head-accessories                     (numbered sibling)
      ellie-14: ellie-14-hospital-body + -body-pose1                  (extension)
    Rule: strip trailing '-'-segments until the remaining stem is itself an
    exported file — then this stem is a variant of it. If no file-prefix
    matches, the stem's sibling group (same parent) with exactly one numbered
    `-<digits>` member makes the numbered one the base. Word-only siblings
    (ellie-head / ellie-body / ellie-arms) never group: those are regions.
    """
    parts=stem.split('-')
    if parts[-1].lower() in _REGION_TAIL:
        return None
    for cut in range(len(parts)-1,0,-1):
        prefix='-'.join(parts[:cut])
        if prefix in all_stems:
            return prefix
    parent=stem.rsplit('-',1)[0]
    if parent in all_stems:
        return None  # extension already handled above
    siblings=[s for s in all_stems
              if s!=stem and s.rsplit('-',1)[0]==parent]
    numbered=[s for s in siblings
              if s.rsplit('-',1)[-1].isdigit()]
    if siblings and len(numbered)==1:
        return numbered[0]
    return None

def separate_variant_collections():
    variant=bpy.data.collections.get('[damage variants]')
    if variant is None:
        variant=bpy.data.collections.new('[damage variants]')
        bpy.context.scene.collection.children.link(variant)
    all_stems={stem for _coll,stem in file_stems}
    def _unlink_all(coll):
        for c in bpy.data.collections:
            if coll.name in c.children:c.children.unlink(coll)
        scn=bpy.context.scene.collection
        if coll.name in scn.children:scn.children.unlink(coll)
    # decide non-skeleton files first; a `-skel` file follows its part
    variant_of={}
    for coll,stem in file_stems:
        if stem.endswith('-skel'):continue
        base=_variant_base(stem,all_stems)
        if base is not None or _is_variant_stem(stem):
            variant_of[stem]=base or '(named state)'
    moved=0
    for coll,stem in file_stems:
        base=None
        if stem.endswith('-skel'):
            part_stem=stem[:-len('-skel')]
            if part_stem in variant_of:
                base=variant_of[part_stem]+' (rig)'
        elif stem in variant_of:
            base=variant_of[stem]
        if base is None:
            continue
        if coll.name.startswith('[damage variants]'):
            continue
        _unlink_all(coll)
        variant.children.link(coll)
        coll['tloukit_variant_of']=base
        coll.hide_viewport=True
        coll.hide_render=True
        moved+=1
    variant.hide_viewport=moved>0
    variant.hide_render=variant.hide_viewport
    return {'moved':moved,'total_file_collections':len(file_stems)}

try:
    _var=separate_variant_collections()
    bpy.context.scene['tloukit_variant_collections']=json.dumps(_var)
    print('TLOUKIT_BLEND_VARIANTS moved=%(moved)d of %(total_file_collections)d' % _var)
except Exception as ex:
    print('TLOUKIT_BLEND_VARIANTS_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-29: cloth hair ships its own 224-bone rig whose bones are the body rig
# with a `_hair_cloth` suffix (`l_head_13_hair_cloth`). Different names, so the
# merge above cannot join it and, without a link, the hair stays in place when
# the body is posed. Each hair bone now copies the world transform of its body
# counterpart; the hair keeps its own rig (and its own cloth bones) but follows
# the character. Constraints are named so they can be muted in one action.
_HAIR_SUFFIX='_hair_cloth'

def link_hair_cloth_rigs():
    arms=[o for o in bpy.data.objects if o.type=='ARMATURE']
    if len(arms)<2:
        return {'rigs':0,'linked':0,'missing':0}
    def is_hair(a):
        names=[b.name for b in a.data.bones]
        return bool(names) and sum(n.endswith(_HAIR_SUFFIX) for n in names)>len(names)*0.5
    body=[a for a in arms if not is_hair(a)]
    hair=[a for a in arms if is_hair(a)]
    if not body or not hair:
        return {'rigs':0,'linked':0,'missing':0}
    body=sorted(body,key=lambda a:-len(a.data.bones))[0]
    linked=missing=0
    for rig in hair:
        here=0
        for pb in rig.pose.bones:
            if not pb.name.endswith(_HAIR_SUFFIX):
                missing+=1
                continue
            target=pb.name[:-len(_HAIR_SUFFIX)]
            if target not in body.pose.bones:
                missing+=1
                continue
            con=pb.constraints.new('COPY_TRANSFORMS')
            con.name='TLOUKIT follow body'
            con.target=body
            con.subtarget=target
            con.target_space='WORLD'
            con.owner_space='WORLD'
            here+=1
        linked+=here
        rig['tloukit_hair_cloth_linked']=here
        rig['tloukit_hair_cloth_source']=body.name
    return {'rigs':len(hair),'linked':linked,'missing':missing,
            'body':body.name}

try:
    _hair=link_hair_cloth_rigs()
    bpy.context.scene['tloukit_hair_cloth']=json.dumps(_hair)
    if _hair.get('linked'):
        print('TLOUKIT_BLEND_HAIR_CLOTH rigs=%d linked=%d missing=%d body=%s'
              % (_hair['rigs'],_hair['linked'],_hair['missing'],_hair.get('body','-')))
except Exception as ex:
    print('TLOUKIT_BLEND_HAIR_CLOTH_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-28 (owner question about RE-style asset browsers): the RE Asset
# Library addon does not ship geometry either — it builds a Blender asset
# library whose assets point at game files and are imported on drag. The same
# idea works here with no extra addon: the whole character is one collection,
# marked as an asset, so it can be dragged from Blender's Asset Browser into any
# scene with its meshes, shared rig and materials.
try:
    _asset_name=manifest.parent.parent.name if manifest.parent.parent.name not in ('assets','') else dest.stem
    root_coll=bpy.data.collections.new('TLOUKIT '+_asset_name)
    bpy.context.scene.collection.children.link(root_coll)
    scene_coll=bpy.context.scene.collection
    for c in file_collections:
        try:
            scene_coll.children.unlink(c)
        except Exception:
            pass
        root_coll.children.link(c)
    root_coll.asset_mark()
    root_coll.asset_data.description=(
        'TLOUKIT character from The Last of Us Part II. Parts, one shared rig per '
        'skeleton and rebuilt materials. Add this folder as an Asset Library in '
        'Blender Preferences > File Paths to drag it into any scene.')
    root_coll.asset_data.tags.new('TLOUKIT')
    root_coll['tloukit_asset']=True
    root_coll['tloukit_parts']=len(data['files'])
    print('TLOUKIT_BLEND_ASSET name=%s collections=%d' % (root_coll.name,len(file_collections)))
except Exception as ex:
    print('TLOUKIT_BLEND_ASSET_ERROR %s: %s' % (type(ex).__name__,ex))

# 2026-10-27: rebuild every material as a node graph from the scene manifest.
# The glTF material cannot hold the game's eye (sclera on UV0 + iris on a
# computed UV with parallax), so Blender gets its own graph built from the
# exported PNGs. Missing manifests simply leave the imported material alone.
try:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from blender_materials import build_materials
    totals={'rebuilt':0,'eyes':0,'errors':[]}
    for rec in data['files']:
        scene_manifest=(manifest.parent/rec['file']).with_suffix('.materials.json')
        if not scene_manifest.is_file():
            continue
        res=build_materials(manifest.parent, scene_manifest, log=print)
        totals['rebuilt']+=res['rebuilt']; totals['eyes']+=res['eyes']
        totals['errors'].extend(res['errors'])
    bpy.context.scene['tloukit_materials_rebuilt']=totals['rebuilt']
    bpy.context.scene['tloukit_materials_eyes']=totals['eyes']
    print('TLOUKIT_BLEND_MATERIAL_TOTAL rebuilt=%d eyes=%d errors=%d'
          % (totals['rebuilt'],totals['eyes'],len(totals['errors'])))
except Exception as ex:
    print('TLOUKIT_BLEND_MATERIAL_TOTAL rebuilt=0 eyes=0 errors=1')
    print('TLOUKIT_BLEND_MATERIAL_ERROR scene-level: %s: %s' % (type(ex).__name__,ex))
texture_dir=dest.parent/'BlenderTextures';texture_dir.mkdir(exist_ok=True)
saved_images=0
skipped_images=[]
external_images=0
for n,img in enumerate(bpy.data.images):
    # Images the material builder loaded straight from the export folder are
    # already on disk; they need no unpacking and must not count as skipped.
    if img.type=='IMAGE' and img.packed_file is None and img.source=='FILE' and img.filepath:
        try:
            if Path(bpy.path.abspath(img.filepath)).is_file():
                external_images+=1
                continue
        except Exception:
            pass
    # Blender 5.x glTF import keeps images PACKED with has_data False until pixels
    # are touched. Prefer packed bytes directly; fall back to a pixel reload.
    payload=None
    try:
        if img.type=='IMAGE' and img.packed_file:
            try:
                payload=bytes(img.packed_file.data)
            except Exception:
                payload=None
        if payload is None and img.type=='IMAGE':
            try:
                img.reload()
            except Exception:
                pass
            if img.has_data:
                payload=b'__USE_SAVE__'
    except Exception as ex:
        skipped_images.append(f'{img.name}: {type(ex).__name__}: {ex}')
        continue
    if payload is None:
        skipped_images.append(f'{img.name}: no pixel data (not packed, reload gave nothing)')
        continue
    fname=f'{n:04d}-'+hashlib.sha256(img.name.encode()).hexdigest()[:12]+'.png'
    try:
        if payload==b'__USE_SAVE__':
            img.filepath_raw=str(texture_dir/fname);img.file_format='PNG';img.save()
        else:
            (texture_dir/fname).write_bytes(payload)
        if img.packed_file:
            img.unpack(method='REMOVE')
        img.filepath='//BlenderTextures/'+fname
        try:
            img.reload()
        except Exception:
            pass
        saved_images+=1
    except Exception as ex:
        skipped_images.append(f'{img.name}: save failed: {type(ex).__name__}: {ex}')
bpy.context.scene['tloukit_material_limitations']='Unknown masks/alpha and unchosen normal convention remain unresolved. See material_manifest.json.'
if fmt=='fbx':
    # FBX keeps the rebuilt materials' Principled inputs (base colour, normal,
    # roughness, alpha) and copies the PNGs beside the file; layered node
    # graphs and the eye mix do not survive the format and are documented as
    # a .blend-only feature.
    bpy.ops.export_scene.fbx(filepath=str(dest), path_mode='COPY', embed_textures=True,
                             use_selection=False, apply_scale_options='FBX_SCALE_ALL')
    (dest.parent/'scene_fbx_textures').mkdir(exist_ok=True)
else:
    bpy.ops.wm.save_as_mainfile(filepath=str(dest))
geometry_path=dest.with_name(dest.stem+'_geometry_validation.json')
geometry_payload={'status':'PASS','tolerance':5e-5,'input_files':len(data['files']),
                  'geometry_files_checked':sum(1 for x in geometry_reports if x.get('mesh_node_count',0)>0),
                  'files':geometry_reports,
                  'note':'Neutral-pose geometry/position validation; game animation and cloth simulation are not recreated.'}
geometry_path.write_text(json.dumps(geometry_payload,indent=2,ensure_ascii=False),encoding='utf-8')
print('TLOUKIT_BLEND_GEOMETRY checks='+str(geometry_payload['geometry_files_checked'])+' status=PASS report='+str(geometry_path))
print('TLOUKIT_BLEND_SAVED',dest)
total_images=sum(1 for _img in bpy.data.images if _img.type=='IMAGE')
print(f'TLOUKIT_BLEND_IMAGES saved={saved_images} skipped={len(skipped_images)} total={total_images} external={external_images}')
for line in skipped_images[:20]:
    print('TLOUKIT_BLEND_IMAGE_SKIPPED',line)
