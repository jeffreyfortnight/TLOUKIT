"""Evidence-based mapping of TLOU2 PC material fetch slots to glTF 2.0 PBR channels.

Why this module exists
----------------------
The old exporter knew five slot names and copied a whole image into each glTF
channel. That is wrong for TLOU2: most props bind a *packed* map whose red
channel is roughness, green is ambient occlusion and blue is metalness. Copying
the image (or its luminance) into ``metallicRoughnessTexture`` produced AO-ish
"roughness" and garbage metalness.

Every rule below was measured on the shipped game (2026-10-26/27), not guessed:

* ``...Pack_RO_AO_ME_01Map`` and ``...Pack_RO_AO_01Map`` are byte-identical to
  the standalone ``...-roughness.tga`` bound to ``g_tNdFetchRoughness01Map``;
  correlation of pack R with that standalone map is exactly 1.000 on
  ``aqu-air-compressor-b`` and ``aqu-boat-engine`` (both live game files).
* On the hunting knife (metal object) the same pack reads B mean 0.456 with a
  bimodal distribution (blade 1.0, handle 0.0) — that is metalness, not AO.
* The G channel is smooth (mean gradient 0.0044 vs 0.018 for R) and bright
  (mean 0.943) — the signature of baked occlusion.
* ``Pack_AO_GN`` has no ``RO`` token: its R channel is the AO map (mean 0.740,
  p99 1.0) and G carries an unidentified extra channel (mean 0.42). Unknown
  channels are deliberately ignored instead of being mapped to something.
* ``g_tNdFetchSkinRoughness01/02Map`` are standalone BC4 roughness maps used by
  ``physical-character.fx`` (skin). They were previously UNKNOWN, so every
  character face lost its roughness.
* No ``*Emissive*`` / ``*Glow*`` fetch slot exists in 1.46 M indexed bindings.
  Emissive is therefore reported as "not present in data", never invented.

Two tiers (2026-10-27)
----------------------
Real materials carry far more than five slots. Measured on
``objects/characters/ellie/scrunchy`` (PAK ``actor97/ellie-hair-cloth.pak``,
material @0x43DB0): the descriptor declares ``nf=15`` fetches but only
``nt=6`` textures — the remaining nine are shader constants. Of the six
textures, none is a base colour: the scrunchy is tinted by a constant, and the
game ships no colour map for it. That is why a naive exporter leaves it grey.

So slots are classified into two tiers:

* **primary** — the material's own PBR channels (colour, normal, roughness, AO,
  transparency, iris). Only these build the glTF material.
* **layer** — blended overlays (blood, burn, mud, snow, dirt, scar, wetness,
  fabric layers, micro-detail, blends). They are exported as PNGs for the user
  but must never overwrite a primary channel: binding ``BaseColor03`` (blood)
  as the base colour would paint the whole mesh with a blood splatter.

Unknown slots return an empty plan and the caller records an honest
"unresolved" entry. A grey material plus a reason beats a wrong texture.
"""
from __future__ import annotations

import re

BASE_COLOR = "BaseColor"
NORMAL = "Normal"
ROUGHNESS = "Roughness"
METALNESS = "Metalness"
AO = "AO"
TRANSPARENCY = "Transparency"
IRIS = "Iris"
EMISSIVE = "Emissive"

# Eye-only roles. They do not map to a glTF channel; they are exported beside
# the GLB (and the iris colour is composited into the sclera, see
# material_export._composite_iris).
IRIS_NORMAL = "IrisNormal"
IRIS_HEIGHT = "IrisHeight"
SCLERA_RED = "ScleraRedness"
SCLERA_RED_MASK = "ScleraRedMask"

# Layer roles: exported as PNG only, never written into the PBR material.
LAYER_COLOR = "LayerColor"
LAYER_NORMAL = "LayerNormal"
LAYER_MASK = "LayerMask"
LAYER_BLEND = "LayerBlend"
LAYER_AO = "ExtraAO"
LAYER_SUBSURFACE = "SubsurfaceMask"

# Roles that make a material "textured" in the glTF sense.
PRIMARY_ROLES = (BASE_COLOR, NORMAL, ROUGHNESS, METALNESS, AO, TRANSPARENCY,
                 IRIS, EMISSIVE)

PRIMARY = "primary"
LAYER = "layer"

# Exact slot -> ((role, channel), ...). channel: 'rgb' | 'r' | 'g' | 'b'.
_EXACT = {
    "g_tNdFetchBaseColor01Map": ((BASE_COLOR, "rgb"),),
    "g_tNdFetchScleraColorMap": ((BASE_COLOR, "rgb"),),
    "g_tNdFetchNormal01Map": ((NORMAL, "rgb"),),
    "g_tNdFetchTransparency01Map": ((TRANSPARENCY, "r"),),
    "g_tNdFetchAo01Map": ((AO, "r"),),
    # Packed: R=roughness (proved by 1.000 correlation with the standalone map).
    "g_tNdFetchRoughness01Map": ((ROUGHNESS, "r"),),
    "g_tNdFetchSkinRoughness01Map": ((ROUGHNESS, "r"),),
    "g_tNdFetchSkinRoughness02Map": ((ROUGHNESS, "r"),),
    "g_tNdFetchIrisColor01Map": ((IRIS, "rgb"),),
    # Tear film: the mask IS the engine's alpha for this material and the tear
    # normal is its only normal (there is no Normal01 on tear_fma).
    "g_tNdFetchTearMaskMap": ((TRANSPARENCY, "r"),),
    "g_tNdFetchTearNormalMap": ((NORMAL, "rgb"),),
    # No such slot exists in the shipped data; kept so a future game build or a
    # mod that adds one is handled instead of silently dropped.
    "g_tNdFetchEmissive01Map": ((EMISSIVE, "rgb"),),
    "g_tNdFetchEmissiveColorMap": ((EMISSIVE, "rgb"),),
}

# Eye slots that carry real information but have no glTF equivalent.
_EYE = {
    "g_tNdFetchIrisNormalMap": (IRIS_NORMAL, "rgb"),
    "g_tNdFetchIrisForwardNormalMap": (IRIS_NORMAL, "rgb"),
    "g_tNdFetchIrisHeightMaskMap": (IRIS_HEIGHT, "r"),
    "g_tNdFetchScleraColorRedMap": (SCLERA_RED, "rgb"),
    "g_tNdFetchScleraColorRednessMap": (SCLERA_RED, "rgb"),
    "g_tNdFetchScleraRedMaskMap": (SCLERA_RED_MASK, "r"),
}

_PACK = re.compile(r"^g_tNdFetchPack_((?:[A-Z]{2,3})(?:_[A-Z]{2,3})*)_(\d+)Map$")

# Overlay/layer vocabulary. Measured slot names from the shipped bindings
# (1.46 M rows): blood, burn, mud, snow, dirt, scar, wetness, fabric layers,
# micro-detail masks, blend masks, stitches.
_OVERLAY_TOKENS = (
    "Blood", "Burn", "Mud", "Snow", "Dirt", "Wet", "Scar", "Stitches",
    "MultiBlend", "LinearBlend", "FuzzColorBlend", "Detail", "MicroDetail",
    "Var", "Felt", "Linen", "PurlPlain", "Gabardine", "Caps", "Contact",
    "Redness", "Thickness", "Transmitance", "Nail", "Artist", "Character",
)

# Human-readable reason attached to every resolved map.
EVIDENCE = {
    BASE_COLOR: "primary diffuse fetch slot",
    NORMAL: "primary tangent-space normal fetch slot",
    ROUGHNESS: "roughness channel of the bound map",
    METALNESS: "metalness channel of the packed map",
    AO: "baked occlusion channel",
    TRANSPARENCY: "engine alpha mask",
    IRIS: "iris colour (composited by the game shader)",
    EMISSIVE: "emissive fetch slot",
}


def pack_tokens(slot: str):
    """Return the channel tokens of a Pack_* slot, or () if it is not one."""
    m = _PACK.match(slot or "")
    return tuple(m.group(1).split("_")) if m else ()


def _overlay_token(slot: str):
    for token in _OVERLAY_TOKENS:
        if token in (slot or ""):
            return token
    return ""


def _layer_role(slot: str):
    """Role for a textured slot that is not a primary PBR channel."""
    if slot in _EYE:
        return _EYE[slot][0]
    token = _overlay_token(slot)
    if "Normal" in slot and "Rough" in slot:
        return LAYER_NORMAL
    if "Normal" in slot:
        return LAYER_NORMAL
    if "Color" in slot or "Colour" in slot:
        return LAYER_COLOR
    if "Blend" in slot:
        return LAYER_BLEND
    if "AO" in slot or "Ao" in slot:
        return LAYER_AO
    if "Thickness" in slot or "Transmitance" in slot or "Redness" in slot:
        return LAYER_SUBSURFACE
    if "Mask" in slot:
        return LAYER_MASK
    if token:
        return LAYER_MASK
    return ""


def classify(slot: str):
    """Return (tier, role, channel, note) for a fetch slot, or None.

    tier is PRIMARY or LAYER. Unknown slots return None.
    """
    slot = slot or ""
    if slot in _EXACT:
        role, ch = _EXACT[slot][0]
        return (PRIMARY, role, ch, EVIDENCE[role])
    tokens = pack_tokens(slot)
    if tokens:
        if "RO" in tokens:
            return (PRIMARY, ROUGHNESS, "r",
                    "packed map: R = roughness (corr 1.000 with the standalone "
                    "-roughness.tga)")
        if "AO" in tokens:
            return (PRIMARY, AO, "r", "packed map without RO: R = baked AO")
        return None
    role = _layer_role(slot)
    if not role:
        return None
    note = f"layer slot ({_overlay_token(slot) or 'aux'}) — exported as PNG, not a PBR channel"
    return (LAYER, role, "rgb", note)


def slot_plan(slot: str):
    """Return ((role, channel, evidence_note), ...) for a *primary* fetch slot.

    Empty tuple means "not proven / not primary" — the caller must record it as
    unresolved or as a layer.
    """
    slot = slot or ""
    if slot in _EXACT:
        return tuple((role, ch, EVIDENCE[role]) for role, ch in _EXACT[slot])
    tokens = pack_tokens(slot)
    if not tokens:
        return ()
    out = []
    if "RO" in tokens:
        out.append((ROUGHNESS, "r", "packed map: R = roughness (corr 1.000 with "
                                   "the standalone -roughness.tga)"))
        if "AO" in tokens:
            out.append((AO, "g", "packed map: G = baked AO (smooth, bright channel)"))
    elif "AO" in tokens:
        out.append((AO, "r", "packed map without RO: R = baked AO"))
    if "ME" in tokens:
        out.append((METALNESS, "b", "packed map: B = metalness (bimodal on metal props)"))
    return tuple(out)


def layer_plan(slot: str):
    """Return ((role, channel, note), ...) for a textured *layer* slot."""
    slot = slot or ""
    if slot in _EXACT or pack_tokens(slot):
        return ()
    role = _layer_role(slot)
    if not role:
        return ()
    token = _overlay_token(slot)
    if role == LAYER_NORMAL:
        note = "blended normal layer (fabric/detail); needs a mask to apply"
    elif role == LAYER_COLOR:
        note = "blended colour layer (blood/burn/mud/scar); needs a mask to apply"
    elif role == LAYER_BLEND:
        note = "blend mask for a layered shader input"
    elif role == LAYER_AO:
        note = "extra occlusion (contact/caps) for a layer"
    elif role == LAYER_SUBSURFACE:
        note = "subsurface helper map (thickness/transmittance/redness)"
    elif role == IRIS_NORMAL:
        note = "iris normal (used by the eye shader on UV2)"
    elif role == IRIS_HEIGHT:
        note = "iris height for parallax (game shader only)"
    elif role in (SCLERA_RED, SCLERA_RED_MASK):
        note = "sclera redness (veins) — game composites it by mask"
    else:
        note = "layer mask"
    if token:
        note += f"; token {token}"
    return ((role, "rgb", note),)


def is_primary_slot(slot: str) -> bool:
    return bool(slot_plan(slot))


def unknown_pack_channels(slot: str):
    """Extra tokens we deliberately do not map (GN/HT/TL), for the report."""
    tokens = pack_tokens(slot)
    known = {"RO", "AO", "ME"}
    return tuple(t for t in tokens if t not in known)

# Layer family/kind split, shared with the Blender material builder.
_LAYER_KINDS = (
    ("Color", "color"), ("Normal", "normal"), ("Mask", "mask"),
    ("Thick", "mask"), ("Threshold", "mask"), ("Roughness", "other"),
    ("Specular", "other"), ("SSS", "other"), ("Transmitance", "other"),
    ("Thickness", "other"), ("Blend", "mask"), ("Flow", "mask"),
)


def classify_layer(slot: str):
    """Split a fetch slot into (family, kind).

    ``g_tNdFetchSkinBurnColorMap`` -> ("SkinBurn", "color");
    ``g_tNdFetchDirtMask02Map``    -> ("Dirt", "mask");
    ``g_tNdFetchBloodNormalMap``   -> ("Blood", "normal").
    """
    if not slot:
        return None, None
    name = slot
    for prefix in ("g_tNdFetch", "g_tLm"):
        if name.startswith(prefix):
            name = name[len(prefix):]
    if name.endswith("Map"):
        name = name[:-3]
    for word, kind in _LAYER_KINDS:
        pos = name.find(word)
        if pos > 0:
            family = name[:pos].rstrip("0123456789")
            if family:
                return family, kind
    return None, None

# Tokens that describe the asset family rather than a layer.
_FAMILY_NOISE = {"ellie", "dina", "abby", "joel", "lev", "arms", "head", "legs",
                 "torso", "backpack", "shirt", "pants", "shoes", "holster",
                 "game", "default", "shared", "characters", "textures", "art",
                 "objects", "sanbar", "seattle", "festival"}

_LAYER_SUFFIXES = ("-normalrough", "-transmitance", "-thickness", "-roughness",
                   "-normal", "-color", "-mask", "-trans", "-ao", "-height")


def family_from_asset_name(name: str):
    """Layer family from the game's own file name.

    ``ellie-arms-blood-game-color`` -> ``Blood``;
    ``Textures/_layers/dirt-normal--1a2b.png`` -> ``Dirt``.

    Used when the slot name does not say it: the blood colour of the arms
    material is bound to ``BaseColor03Map`` while its normal is
    ``BloodNormalMap``, so only the art path links them.
    """
    if not name:
        return None
    base = str(name).replace("\\", "/").split("/")[-1]
    base = base.split("--")[0]
    for ext in (".png", ".tga", ".dds"):
        if base.lower().endswith(ext):
            base = base[: -len(ext)]
    for suffix in _LAYER_SUFFIXES:
        if base.lower().endswith(suffix):
            base = base[: -len(suffix)]
            break
    parts = [p for p in base.replace("_", "-").split("-") if p]
    for token in reversed(parts):
        low = token.lower()
        if low in _FAMILY_NOISE or low.isdigit():
            continue
        return token.capitalize()
    return None
