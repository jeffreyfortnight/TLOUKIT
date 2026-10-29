"""Rebuild TLOUKIT materials as Blender node graphs. Runs inside Blender only.

The glTF material can hold one baseColor, one normal and one UV set per texture,
so the game's eye shader (sclera on UV0 + iris on a computed UV with parallax)
cannot be expressed there. Blender can: a node graph may sample any number of
images with independent UV inputs. This module turns the exported
``*.materials.json`` manifest into such a graph, using only the game's own PNGs.

Eye model (all numbers come from the shipped assets, see docs/MATERIALS_RESEARCH):

* sclera colour on UV0;
* the sclera texture reserves a circular placeholder for the iris
  (``iris-height.tga`` gives its centre and radius in UV0 space);
* the iris colour/normal textures are discs that fill 0.448 of their frame, so
  the iris UV is ``(uv0 - centre) / radius * 0.448 + 0.5``;
* inside that disc the iris replaces the sclera, outside it nothing changes;
* depth: the iris height map shifts the iris UV radially (the game does a real
  parallax-occlusion march; a radial shift is the cheap, stable equivalent).
"""
from __future__ import annotations

import json
from pathlib import Path

import bpy

import material_map as MM

classify_layer = MM.classify_layer

IRIS_DISC_FRACTION = 0.448

# 2026-10-28: the game stores how strong each blended layer is for a material in
# `g_<family>StrengthNN` (wetness: `g_wetnessStrengthCharacterNN`). Measured over
# 2976 actor97 PAKs: dirt is non-zero in 54.6 % of materials (corpses and slaver
# kits sit at 0.9–1.0, Ellie's arms at 0.0), mud 7.8 %, wetness 12.4 %. That is
# the authored state the gallery shows, so the layer switch starts from it
# instead of 0. Blood is deliberately NOT taken from `g_bloodStrength`: it is
# non-zero in 84 % of materials and mostly exactly 1.0, which looks like a decal
# scale rather than a state.
_STRENGTH_PREFIX = {
    "dirt": ("g_dirtStrength",),
    "mud": ("g_mudStrength",),
    "wet": ("g_wetnessStrengthCharacter", "g_wetnessStrength"),
}


def _slot_group(name):
    import re
    m = re.search(r"(\d{2})(?:Map)?$", str(name or ""))
    return m.group(1) if m else ""


def _layer_default_amount(entry, family, slots):
    """(amount, param_name) from the material's own strength parameter.

    ``slots`` are the layer's own fetch slots (colour, mask, normal…). Only the
    ones that carry a two-digit material group can name a parameter, and the
    normal slot usually has none — so every slot is tried, not just the first.
    """
    params = {p.get("name"): p for p in (entry.get("params") or []) if p.get("name")}
    groups = []
    for slot in slots or []:
        group = _slot_group(slot)
        if group and group not in groups:
            groups.append(group)
    if not groups:
        return 0.0, ""
    low = (family or "").lower()
    for key, prefixes in _STRENGTH_PREFIX.items():
        if key not in low:
            continue
        for group in groups:
            for prefix in prefixes:
                p = params.get(f"{prefix}{group}")
                vals = (p or {}).get("values") or []
                if vals and not (p or {}).get("suspicious"):
                    try:
                        return max(0.0, min(1.0, float(vals[0]))), f"{prefix}{group}"
                    except (TypeError, ValueError):
                        break
    return 0.0, ""


def _param_scalar(entry, prefix):
    """First `g_<prefix>NN` scalar of a material (group 01 first)."""
    params = {p.get("name"): p for p in (entry.get("params") or []) if p.get("name")}
    for group in ("01", "02", "03", "04", "05", "06", "07"):
        p = params.get(f"{prefix}{group}")
        vals = (p or {}).get("values") or []
        if vals and not (p or {}).get("suspicious"):
            try:
                return max(0.0, min(1.0, float(vals[0])))
            except (TypeError, ValueError):
                continue
    return None


def _load(root: Path, rel: str, non_color: bool = False):
    path = (root / rel.replace("\\", "/")).resolve()
    if not path.is_file():
        return None
    img = bpy.data.images.load(str(path), check_existing=True)
    if non_color:
        try:
            img.colorspace_settings.name = "Non-Color"
        except Exception:
            pass
    return img


def _node(nt, kind, loc, **props):
    n = nt.nodes.new(kind)
    n.location = loc
    for key, value in props.items():
        setattr(n, key, value)
    return n


def _uv(nt, name, loc):
    n = _node(nt, "ShaderNodeUVMap", loc)
    n.uv_map = name
    return n


def _tex(nt, img, loc, uv_node=None, non_color=False, label=None):
    n = _node(nt, "ShaderNodeTexImage", loc)
    n.image = img
    n.label = label or (img.name if img else "missing")
    if non_color:
        n.image.colorspace_settings.name = "Non-Color" if img else n.image.colorspace_settings.name
    if uv_node is not None:
        nt.links.new(uv_node.outputs["UV"], n.inputs["Vector"])
    return n


def _vmath(nt, op, loc, a=None, b=None):
    n = _node(nt, "ShaderNodeVectorMath", loc)
    n.operation = op
    if a is not None:
        nt.links.new(a, n.inputs[0])
    if b is not None:
        if hasattr(b, "is_output"):
            nt.links.new(b, n.inputs[1])
        else:
            n.inputs[1].default_value = b
    return n


def _iris_uv_chain(nt, uv0, centre, radius, loc):
    """uv' = (uv0 - centre) / radius * 0.448 + 0.5 and the radial mask."""
    c = (float(centre[0]), float(centre[1]), 0.0)
    r = max(float(radius), 1e-4)
    sub = _vmath(nt, "SUBTRACT", loc, uv0.outputs["UV"], c)
    div = _vmath(nt, "DIVIDE", (loc[0] + 160, loc[1]), sub.outputs["Vector"], (r, r, 1.0))
    norm_len = _vmath(nt, "LENGTH", (loc[0] + 160, loc[1] - 200), div.outputs["Vector"])
    mul = _vmath(nt, "MULTIPLY", (loc[0] + 320, loc[1]), div.outputs["Vector"],
                 (IRIS_DISC_FRACTION, IRIS_DISC_FRACTION, 1.0))
    add = _vmath(nt, "ADD", (loc[0] + 480, loc[1]), mul.outputs["Vector"], (0.5, 0.5, 0.0))
    rng = _node(nt, "ShaderNodeMapRange", (loc[0] + 320, loc[1] - 200))
    rng.inputs["From Min"].default_value = 0.92
    rng.inputs["From Max"].default_value = 1.0
    rng.inputs["To Min"].default_value = 1.0
    rng.inputs["To Max"].default_value = 0.0
    nt.links.new(norm_len.outputs["Value"], rng.inputs["Value"])
    return add.outputs["Vector"], rng.outputs["Result"]



def _layer_stack(nt, root, entry, uv0, base_out, normal_out, bsdf, x0=-260, y0=760):
    """Wire every colour/normal layer with its own mask and an amount switch.

    The game blends these layers by masks; the amount is the shader constant
    ``g_<family>StrengthNN``. Every family therefore gets its own
    ``<Family> amount`` value node, starting from that stored value (0 when the
    material has no such parameter) — turning it up or down shows exactly what
    the game would show.
    """
    groups = {}
    for layer in entry.get("layers", []):
        family, kind = classify_layer(layer.get("slot"))
        if family in (None, "Base"):
            # BaseColor03 on the arms material is the *blood* colour; only the
            # art file name says so (ellie-arms-blood-game-color).
            family = MM.family_from_asset_name(layer.get("png") or layer.get("slot"))
        if not family or kind not in ("color", "normal", "mask"):
            continue
        if family.lower() in ("base", "sclera", "iris", "transparency"):
            continue
        groups.setdefault(family, {})[kind] = layer
    made = []
    row = 0
    for family in sorted(groups):
        parts = groups[family]
        if not parts.get("color") and not parts.get("normal"):
            continue
        candidate_slots = [parts[k].get("slot") for k in ("color", "mask", "normal")
                           if parts.get(k)]
        default_amount, amount_param = _layer_default_amount(entry, family, candidate_slots)
        amount = _node(nt, "ShaderNodeValue", (x0, y0 - row * 220))
        amount.name = f"{family} amount"
        amount.label = (f"{family} amount ({amount_param}={default_amount:g})"
                        if amount_param else f"{family} amount (0 = off)")
        amount.outputs[0].default_value = default_amount
        factor = amount.outputs[0]
        if parts.get("mask"):
            mask_img = _load(root, parts["mask"]["png"], non_color=True)
            if mask_img is not None:
                mt = _tex(nt, mask_img, (x0 + 180, y0 - row * 220 - 60),
                          uv_node=uv0, non_color=True, label=f"{family} mask")
                mul = _node(nt, "ShaderNodeMath", (x0 + 400, y0 - row * 220 - 40))
                mul.operation = "MULTIPLY"
                nt.links.new(amount.outputs[0], mul.inputs[0])
                nt.links.new(mt.outputs["Color"], mul.inputs[1])
                factor = mul.outputs["Value"]
        if parts.get("color"):
            img = _load(root, parts["color"]["png"])
            if img is not None:
                t = _tex(nt, img, (x0 + 180, y0 - row * 220), uv_node=uv0,
                         label=f"{family} colour")
                mix = _node(nt, "ShaderNodeMix", (x0 + 620, y0 - row * 220))
                mix.data_type = "RGBA"
                mix.blend_type = "MIX"
                nt.links.new(factor, mix.inputs["Factor"])
                if base_out is not None:
                    nt.links.new(base_out, mix.inputs[6])
                else:
                    # Materials without a colour map (lashes, tear film) have no
                    # upstream socket; white = no tint, as everywhere else.
                    mix.inputs[6].default_value = (1.0, 1.0, 1.0, 1.0)
                nt.links.new(t.outputs["Color"], mix.inputs[7])
                base_out = mix.outputs[2]
        if parts.get("normal"):
            img = _load(root, parts["normal"]["png"], non_color=True)
            if img is not None:
                t = _tex(nt, img, (x0 + 180, y0 - row * 220 - 160), uv_node=uv0,
                         non_color=True, label=f"{family} normal")
                nm = _node(nt, "ShaderNodeNormalMap", (x0 + 400, y0 - row * 220 - 160))
                nt.links.new(t.outputs["Color"], nm.inputs["Color"])
                blend = _node(nt, "ShaderNodeMix", (x0 + 620, y0 - row * 220 - 160))
                blend.data_type = "VECTOR"
                nt.links.new(factor, blend.inputs["Factor"])
                if normal_out is not None:
                    nt.links.new(normal_out, blend.inputs[4])
                else:
                    flat = _node(nt, "ShaderNodeCombineXYZ", (x0 + 400, y0 - row * 220 - 300))
                    flat.inputs[0].default_value = 0.0
                    flat.inputs[1].default_value = 0.0
                    flat.inputs[2].default_value = 1.0
                    nt.links.new(flat.outputs[0], blend.inputs[4])
                nt.links.new(nm.outputs["Normal"], blend.inputs[5])
                normal_out = blend.outputs[1]
        made.append(family)
        row += 1
    if base_out is not None:
        for link in list(bsdf.inputs["Base Color"].links):
            nt.links.remove(link)
        nt.links.new(base_out, bsdf.inputs["Base Color"])
    if normal_out is not None:
        for link in list(bsdf.inputs["Normal"].links):
            nt.links.remove(link)
        nt.links.new(normal_out, bsdf.inputs["Normal"])
    return made

def _eye_material(nt, root, entry, out_node, bsdf):
    eye = entry.get("eye") or {}
    centre = eye.get("disc_centre") or [0.5, 0.5]
    radius = eye.get("disc_radius") or 0.17
    uv0 = _uv(nt, "UVMap", (-1600, 300))
    iris_uv, mask = _iris_uv_chain(nt, uv0, centre, radius, (-1400, 300))

    sclera_img = _load(root, entry["maps"].get("Sclera") or entry["maps"].get("BaseColor", ""))
    iris_img = _load(root, entry["maps"].get("Iris", ""))
    normal_img = None
    height_img = None
    for layer in entry.get("layers", []):
        if layer.get("role") == "IrisNormal" and normal_img is None:
            normal_img = _load(root, layer["png"], non_color=True)
        if layer.get("role") == "IrisHeight" and height_img is None:
            height_img = _load(root, layer["png"], non_color=True)

    # --- depth: shift the iris UV radially by the height map
    if height_img is not None:
        h = _tex(nt, height_img, (-1200, -200), uv_node=None, non_color=True, label="iris height")
        nt.links.new(iris_uv, h.inputs["Vector"])
        centred = _vmath(nt, "SUBTRACT", (-1000, -200), iris_uv, (0.5, 0.5, 0.0))
        # (height - 0.5) * strength
        hc = _node(nt, "ShaderNodeMath", (-1000, -400))
        hc.operation = "MULTIPLY_ADD"
        hc.inputs[1].default_value = 0.35          # parallax strength (UV units)
        hc.inputs[2].default_value = -0.175        # centre the height around 0
        nt.links.new(h.outputs["Color"], hc.inputs[0])
        scaled = _vmath(nt, "SCALE", (-840, -260))
        nt.links.new(centred.outputs["Vector"], scaled.inputs[0])
        scaled.inputs["Scale"].default_value = 1.0
        nt.links.new(hc.outputs["Value"], scaled.inputs["Scale"])
        iris_uv = _vmath(nt, "ADD", (-680, -200), iris_uv, scaled.outputs["Vector"]).outputs["Vector"]

    sclera = _tex(nt, sclera_img, (-700, 320), uv_node=uv0, label="sclera (UV0)")
    iris = _tex(nt, iris_img, (-700, 60), label="iris colour")
    nt.links.new(iris_uv, iris.inputs["Vector"])
    mix = _node(nt, "ShaderNodeMix", (-380, 260))
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    nt.links.new(mask, mix.inputs["Factor"])
    nt.links.new(sclera.outputs["Color"], mix.inputs[6])
    nt.links.new(iris.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])

    if normal_img is not None:
        nt_img = _tex(nt, normal_img, (-700, -520), non_color=True, label="iris normal")
        nt.links.new(iris_uv, nt_img.inputs["Vector"])
        neutral = _node(nt, "ShaderNodeRGB", (-700, -760))
        neutral.outputs[0].default_value = (0.5, 0.5, 1.0, 1.0)
        nmix = _node(nt, "ShaderNodeMix", (-380, -620))
        nmix.data_type = "RGBA"
        nt.links.new(mask, nmix.inputs["Factor"])
        nt.links.new(neutral.outputs[0], nmix.inputs[6])
        nt.links.new(nt_img.outputs["Color"], nmix.inputs[7])
        nmap = _node(nt, "ShaderNodeNormalMap", (-180, -620))
        nt.links.new(nmix.outputs[2], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    base_src = bsdf.inputs["Base Color"].links[0].from_socket if bsdf.inputs["Base Color"].links else None
    normal_src = bsdf.inputs["Normal"].links[0].from_socket if bsdf.inputs["Normal"].links else None
    entry["_families"] = _layer_stack(nt, Path(root), entry, uv0, base_src, normal_src, bsdf,
                                      x0=-260, y0=-1100)
    return True



def _apply_params(nt, entry, bsdf, base_src):
    """Wire only the parameters whose meaning is unambiguous.

    ``g_baseColorTint01`` is the game's own tint on the diffuse — multiplying it
    into the base colour is what the shader does. Specular/roughness/SSS values
    are exported as data but NOT wired: their exact role (bias vs scale vs
    multiplier) is not proven yet, and a wrong number is worse than none.
    """
    params = {p.get("name"): p for p in (entry.get("params") or []) if p.get("name")}
    tint = params.get("g_baseColorTint01")
    if not tint or len(tint.get("values") or []) != 3 or base_src is None:
        return []
    rgb = [max(0.0, min(4.0, float(v))) for v in tint["values"]]
    mul = _node(nt, "ShaderNodeMix", (-460, 260))
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(base_src, mul.inputs[6])
    mul.inputs[7].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    for link in list(bsdf.inputs["Base Color"].links):
        nt.links.remove(link)
    nt.links.new(mul.outputs[2], bsdf.inputs["Base Color"])
    return ["g_baseColorTint01"]

def _standard_material(nt, root, entry, out_node, bsdf):
    maps = entry.get("maps") or {}
    uv0 = _uv(nt, "UVMap", (-1500, 300))
    base = _load(root, maps.get("BaseColor", ""))
    t = None
    if base is not None:
        t = _tex(nt, base, (-1200, 320), uv_node=uv0)
        nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        # No colour map in the game data: white = no tint applied.
        bsdf.inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    # Alpha is independent of the colour map: lashes and hair strands bind only
    # a transparency mask, and the old branch skipped them entirely.
    if entry.get("alpha"):
        alpha = _load(root, maps.get("Transparency", ""), non_color=True)
        if alpha is not None:
            a = _tex(nt, alpha, (-1200, 40), uv_node=uv0, non_color=True, label="alpha")
            nt.links.new(a.outputs["Color"], bsdf.inputs["Alpha"])

    ao = _load(root, maps.get("AO", ""), non_color=True)
    if ao is not None and t is not None:
        a = _tex(nt, ao, (-1200, -160), uv_node=uv0, non_color=True, label="occlusion")
        mul = _node(nt, "ShaderNodeMix", (-700, 200))
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 1.0
        # re-link base color through the multiply
        for link in list(bsdf.inputs["Base Color"].links):
            nt.links.remove(link)
        nt.links.new(t.outputs["Color"], mul.inputs[6])
        nt.links.new(a.outputs["Color"], mul.inputs[7])
        nt.links.new(mul.outputs[2], bsdf.inputs["Base Color"])

    normal = _load(root, maps.get("Normal", ""), non_color=True)
    if normal is not None:
        n = _tex(nt, normal, (-1200, -400), uv_node=uv0, non_color=True)
        nmap = _node(nt, "ShaderNodeNormalMap", (-800, -400))
        nt.links.new(n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    rough = _load(root, maps.get("Roughness", ""), non_color=True)
    if rough is not None:
        r = _tex(nt, rough, (-1200, -640), uv_node=uv0, non_color=True)
        nt.links.new(r.outputs["Color"], bsdf.inputs["Roughness"])
    else:
        # 2026-10-28: same rule as the glTF material — a group without a
        # roughness map uses the game's own `g_roughnessNN` constant.
        constant = _param_scalar(entry, "g_roughness")
        bsdf.inputs["Roughness"].default_value = constant if constant is not None else 0.6
    base_src = bsdf.inputs["Base Color"].links[0].from_socket if bsdf.inputs["Base Color"].links else None
    normal_src = bsdf.inputs["Normal"].links[0].from_socket if bsdf.inputs["Normal"].links else None
    entry["_families"] = _layer_stack(nt, Path(root), entry, uv0, base_src, normal_src, bsdf)
    base_src = bsdf.inputs["Base Color"].links[0].from_socket if bsdf.inputs["Base Color"].links else None
    entry["_params"] = _apply_params(nt, entry, bsdf, base_src)
    return True


def build_materials(root: Path, manifest: Path, log=print) -> dict:
    """Rebuild every material listed in ``manifest`` inside the current scene."""
    data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    # The manifest names the folder its png paths are relative to; fall back to
    # the caller's root for older manifests.
    manifest_base = Path(data.get("base") or root)
    if not manifest_base.is_absolute():
        manifest_base = (Path(manifest).parent / manifest_base).resolve()
    # Older manifests have no "base": probe the usual layouts instead of
    # silently loading nothing (that produced a texture-less scene).
    sample = ""
    for entry in data.get("meshes", []):
        for rel in (entry.get("maps") or {}).values():
            sample = rel
            break
        if sample:
            break
    if sample:
        rel = sample.replace("\\", "/")
        if not (manifest_base / rel).is_file():
            for cand in (manifest_base / "GLB", manifest_base.parent / "GLB"):
                if (cand / rel).is_file():
                    manifest_base = cand
                    break
    by_material = {}
    for entry in data.get("meshes", []):
        if entry.get("material"):
            by_material.setdefault(entry["material"], []).append(entry)
    rebuilt = eyes = 0
    missing = []
    for mat in bpy.data.materials:
        entries = by_material.get(mat.name)
        if not entries:
            # glTF import may suffix names; fall back to a prefix match
            for name, rows in by_material.items():
                if mat.name.startswith(name[:40]):
                    entries = rows
                    break
        if not entries:
            continue
        entry = entries[0]
        nt = mat.node_tree
        if nt is None:
            continue
        nt.nodes.clear()
        out = _node(nt, "ShaderNodeOutputMaterial", (400, 0))
        bsdf = _node(nt, "ShaderNodeBsdfPrincipled", (0, 0))
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        try:
            if (entry.get("eye") or {}).get("applied"):
                _eye_material(nt, manifest_base, entry, out, bsdf)
                eyes += 1
            else:
                _standard_material(nt, manifest_base, entry, out, bsdf)
            rebuilt += 1
        except Exception as ex:  # never abort the whole scene for one material
            missing.append(f"{mat.name}: {type(ex).__name__}: {ex}")
        if entry.get("alpha"):
            try:
                mat.surface_render_method = "DITHERED"
            except Exception:
                pass
    log(f"TLOUKIT_BLEND_MATERIALS rebuilt={rebuilt} eyes={eyes} errors={len(missing)}")
    for line in missing[:10]:
        log("TLOUKIT_BLEND_MATERIAL_ERROR " + line)
    return {"rebuilt": rebuilt, "eyes": eyes, "errors": missing}
