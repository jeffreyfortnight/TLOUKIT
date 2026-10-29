# `physical-character.fx` material-parameter semantics — evidence report

**Verdict:** The shader formulas for roughness, specular and SSS are **not decidable from this archive alone**. The supplied roughness-map experiment cannot identify the formula because the scalar selected in the question (`g_roughness03`) belongs to a different numbered group than the bound skin roughness map (`g_tNdFetchSkinRoughness02Map`). The archive does, however, provide useful negative evidence and partial support for interpreting suffixes as logical material groups.

The attached `ellie-arms.pak` was read directly (without unwrapping it as PSARC). Both material pointers and texture references were resolved via the PAK fixups. I found **four** distinct `physical-character.fx` material records, not just the one reachable from the only `GEOMETRY_1` record.

## Results at a glance

| Material | Params / texture slots | `g_roughness02` | `g_roughness03` | `g_specular02` | `g_specular03` | Primary `SkinRoughness02Map` |
|---|---:|---:|---:|---:|---:|---|
| `ellie/arms:default` | 53 / 34 | absent | 0.06 | absent | 0.70 | present; median 0.478431, max 0.831373 |
| `ellie/arms:promo` | 53 / 34 | absent | 0.06 | absent | 0.70 | present; same resolved art texture/statistics as default |
| `ellie/pants-cap:promo` | 46 / 21 | 0.71 | 0.26 | 0.16 | 0.47 | absent; no matching skin roughness fetch |
| `ellie/arms-scar-game:default` | 47 / 34 | absent | 0.06 | absent | 0.70 | present; median 0.466667, max 0.596078 |

No `g_roughnessRangeNN` parameter was present in any of these four material tables. The range example cited in `QUESTION.md` (`[0.92, -0.82]`) refers to a different material not included in this ZIP, so it cannot be paired with the textures here.

## The roughness-map test is not a valid comparison for `g_roughness03`

In `arms:default`, `arms:promo`, and `arms-scar-game:default`, the bound primary roughness texture is named **`g_tNdFetchSkinRoughness02Map`**. The scalar `g_roughness02` is absent in all three; those materials instead carry `g_skinRoughnessBias02 = 0.24` and `g_skinRoughnessContrast02 = 1.30`. Their `g_roughness03 = 0.06` and `g_specular03 = 0.70` values belong to the `03` group, whose bound numbered textures are `BaseColor03Map`, `Normal03Map`, and `MultiBlend03Map` (the Ellie arms blood-game color/normal/mask set).

Mip-0 roughness-map statistics were computed from the texture payload embedded in this PAK. The two *distinct* BC4 maps decode as:

| Bound fetch | Art path | Size / format | Median | Mean | 95th percentile | Maximum |
|---|---|---|---:|---:|---:|---:|
| `g_tNdFetchSkinRoughness02Map` | `ellie-arms-roughness.tga` | 64×64 BC4 | 0.478431 | 0.490366 | 0.580392 | 0.831373 |
| `g_tNdFetchSkinRoughness02Map` | `ellie-arms-scar-roughness.tga` | 64×64 BC4 | 0.466667 | 0.463529 | 0.529412 | 0.596078 |

Values are decoded 8-bit BC4 samples normalized to `[0,1]`, mip 0. The decoder honors the observed padded-row layout used by this PAK. `arms:default` and `arms:promo` refer to the same resolved roughness source and are not independent samples.

These statistics **do not show** that `g_roughness03` is the center, high end, or scale for either map: its suffix is `03`, while both maps are in slot `02`, and `g_roughness02` is not serialized on the map-bound materials. The data is consistent with `g_roughnessNN` being a scalar for a group without a corresponding map (the pants-cap material has `g_roughness02 = 0.71` but no primary slot-02 skin roughness map), but a stored value by itself does not prove what the engine does with it.

## Answers to the four questions

### 1. Meaning of `g_roughnessNN` when a matching roughness map is bound

**Not decidable from the available data.** The supplied PAK does not provide a case with all of the following simultaneously: a roughness map for group `NN`, a `g_roughnessNN` value for that same group, and an independent observed shader output. Its map-bound group `02` has the map plus `g_skinRoughnessBias02` and `g_skinRoughnessContrast02`, but no `g_roughness02`. Its `g_roughness03` value is not evidence about the `02` map.

The safe exporter behavior is to preserve the raw named values and map binding, but **do not apply `g_roughness03` to the slot-02 map** or claim a center/high/scale formula.

### 2. Meaning of `g_roughnessRangeNN = [high, low]`

**Not decidable from the available data.** None of the four inspected material tables has a `g_roughnessRangeNN` entry. The single reported pair `[0.92, -0.82]` from a different no-map material does not discriminate a remap equation from clamp bounds. Merely having a serialized range on a material without a named roughness map also does not prove that the runtime derives roughness from that range; it could be a fallback, an input to a different material branch, or an unused/default parameter.

Do not implement either `low + map * (high - low)` or min/max clamp semantics as a fact until the same group is observed with a known source map and the resulting shader output, or the shader implementation is recovered.

### 3. Meaning of `g_specularNN`, `g_skinSSSradiusNN`, and `g_skinSSStransmittanceNN`

**Formula-level semantics are not decidable.** Partial structural observations:

- `g_specular02 = 0.16` appears on `pants-cap:promo`, which has no `g_tNdFetchSkinSpecularMask02Map`. Conversely, the arms materials bind `g_tNdFetchSkinSpecularMask02Map` but have no `g_specular02`; they have `g_skinCavityBrightness02` instead. This does not establish constant-vs-mask-multiplier behavior.
- `g_specular03 = 0.70` on the arms materials accompanies group-03 BaseColor/Normal/MultiBlend textures, not a `SpecularMask03` fetch. Treating it as the multiplier for the slot-02 skin specular mask would mismatch the names/groups.
- `g_skinSSSradius02 = 8.0` and `g_skinSSStransmittance02 = 0.15` occur alongside `g_tNdFetchSSSThicknessArmsMap` and `g_tNdFetchTransmitanceArmsMap`. The names support identifying their intended SSS-related roles, but the PAK contains neither the equations nor a post-shader result that would establish whether/how these scalars multiply, remap, clamp, or otherwise affect those textures.

Do not synthesize shader math from the parameter names alone.

### 4. Meaning of trailing digits

**Partially supported as logical material-group/layer identifiers; not a universal one-to-one texture-slot index.** Concrete pairings in these materials include:

- **01:** `BaseColor01Map`, `Normal01Map`, `Ao01Map`, along with `g_baseColorTint01` and `g_normalStrength01`.
- **02:** `DetailNormal02Map`, `SkinRoughness02Map`, `SkinSpecularMask02Map`, `ArtistMudMask02Map`, `DirtMask02Map`, and skin controls such as `g_skinRoughnessBias02`, `g_skinRoughnessContrast02`, and the SSS parameters.
- **03:** `BaseColor03Map`, `Normal03Map`, and `MultiBlend03Map` reference the blood-game color/normal/mask set, while `g_roughness03` and `g_specular03` are also present. In this sample, **03 is not the detail-normal group**; `DetailNormal` is numbered 02.
- **04:** `WetnessMask04Map` (and `WetnessMaskFlow04Map` on pants-cap) accompanies `g_wetnessStrengthCharacter04` and other wetness-named parameters.
- **05:** burn/gore controls carry suffix `05`, but the bound `SkinBurnNormalMap`, `SkinBurnRoughnessMap`, `SkinBurnColorMap`, `NewBloodColorMap`, and `BloodNormalMap` names are unnumbered; the numbered game-blood textures are in group 03.

Thus the suffix is useful evidence for a shader-side logical grouping, and often correlates with a family of numbered fetches. It is **not safe to require every parameter suffix to equal a texture fetch suffix**, nor to hard-code the proposed mapping `03 = detail` across this material family.

## A tooling issue found during the audit

The supplied `dump_material.py` does not work correctly against the raw `.pak` included in the ZIP:

1. It calls `material_params.read_material_params(path, "", mat)`, but that reader opens a container through `Archive`; on an already-extracted raw PAK this path fails and returns `[]`.
2. It calls `slots_of(pak, a)`, passing the submesh descriptor `a`; the texture pointer/count fields are on the material struct `mat`, so this also leads to an empty texture list.
3. It follows only `GEOMETRY_1` material pointers and consequently misses three additional `physical-character.fx` material records stored in this PAK.

The included `material_semantics_audit.py` reads a raw `.pak` directly, enumerates the four material records, resolves their values and texture slots, and calculates mip-0 statistics for the BC4 primary roughness maps. Run it from the extracted bundle with:

```bash
python material_semantics_audit.py ellie-arms.pak audit.json
```

## What would settle the formulas

Any of the following would give genuinely discriminating evidence:

1. The compiled/source shader code or a decompiled shader path for `physical-character.fx`, including the instructions where these named constants and sampled textures are combined.
2. A controlled in-engine test material where one relevant texture channel and one parameter are changed independently, then the shader's roughness/specular/SSS output is captured—not merely final lit color.
3. Across many materials, matching layer-specific scalar, range, and texture inputs, plus independently measured runtime outputs. The current ZIP has two distinct primary roughness maps but no matching-layer `g_roughness02` and no `g_roughnessRangeNN`, so its data cannot select among the requested formulas.

**Shipping recommendation:** export the resolved names, raw values, bound texture paths, and unknown-semantic flags. Do not convert these parameters into Blender roughness/specular/SSS equations yet.
