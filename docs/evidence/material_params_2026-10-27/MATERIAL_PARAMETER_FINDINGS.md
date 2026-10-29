# Findings: TLOU2 `physical-character.fx` material parameters

**Result: the apparent “hashes” in the supplied `ellie-arms.pak` are not hashes. They are raw relative pointer offsets to parameter-name strings.** The parser in the supplied `probe_params.py` reads the first pointer without applying the fixup table, and also reads the value pointer as a raw file offset. Applying `Pak.ptr()` to both fields recovers the parameter names and correct value data.

## Verified sample

- Input: `ellie-arms.pak` from the user-provided archive; ZIP integrity check passed.
- Material: `objects/characters/ellie/arms:default` at PAK address `0x260A8`.
- Shader string: `physical-character.fx`.
- Header counts at `material + 0x110`: **53 parameters**, **34 texture descriptors**, **8 shader-option-name entries**, **15 fetch-map entries**. The supplied question says 60 entries in one place, but the actual material header and `probe_params.py` report 53.
- First entry: raw first qword `0x808F`; fixup-resolved address `0x1368F`; string `g_baseColorTint01`. Its raw value-pointer offset `0x25560` resolves to `0x30B60`, which decodes as `[0.922, 0.882, 0.882]` in an f32 view.

## 1. What are the apparent hashes?

They are **page-relative pointer offsets**, not 32-bit hashes or IDs. In this PAK, the stored value `0x808F` is the relative part of the name pointer; the PAK fixup adds the owning page base and resolves it to the actual string address. The observed offsets advance roughly with string storage because they point into a string area. Do not use these values as stable parameter identifiers, and do not search for a hash function or salt.

The applicable community parser `nd_pak.bt` models each parameter entry as `StringRead name(0)`, `pointerFixup valueOffs`, and `uint64 numFloats`, then reads `numFloats` float values. See the [template source](https://github.com/alphazolam/nd_pak.bt/blob/main/nd_pak.bt), around the `materialParam` structure. This is a community format template, not an official Naughty Dog specification, but its layout matches the pointer-fixup behavior reproduced against the supplied binary.

## 2. What tells us the type?

The 24-byte entry contains only a name pointer, value pointer, and 64-bit count. There is **no explicit per-parameter type field in that entry**. The template interprets the count as a number of floats, which correctly explains the ordinary scalar values and three-component tint values in this sample, but one parameter (`g_surfaceIndex01`) produces the suspicious f32 interpretation `-1.09978e+21` from raw word `0xE26E7A0E`. Its type is **unresolved**; it could be non-float data, but the supplied evidence does not prove its exact type. Preserve its raw bits rather than coercing it to a float or inventing an enum/type name.

The material header fields are counts/pointers for adjacent structures, not per-entry type tags: at `+272` `param_count=53`; `+276` `texture_count=34`; `+280` `name_count=8`; `+284` `fetch_map_count=15`. The values at `+288` (`0x11`) and `+296` (`8`) remain undocumented in this sample and do not provide an observed per-parameter type map.

`EFFECT_TABLE` and `PAK_LOGIN_TABLE` are separate PAK resource structures. They are not needed to recover these names, because each parameter entry directly references its name string. The current inspection did not establish a reflection/type signature in those structures, so the type question remains open for entries whose payload is not safely interpretable as f32.

## 3. Parameters found in this arms material

The values below are decoded from fixup-resolved value pointers. “f32 view” is the raw payload interpreted as little-endian float32; it is not a claim that the file encodes a type tag.

| Raw name offset (not a hash) | Name | Count | f32 view | Type note |
|---:|---|---:|---|---|
| `0x808F` | `g_baseColorTint01` | 3 | `[0.922, 0.882, 0.882]` | 3 values; f32 view plausible, no explicit type tag |
| `0x80A1` | `g_contrastMultiBlend1G03` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x80BA` | `g_detailNormalStrength02` | 1 | `[1.2]` | 1 value; f32 view plausible, no explicit type tag |
| `0x80D3` | `g_detailSkinBurnMaskContrast05` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x80F2` | `g_detailSkinBurnMaskScale05` | 1 | `[5]` | 1 value; f32 view plausible, no explicit type tag |
| `0x810E` | `g_detailSkinBurnTint05` | 3 | `[1, 0.843, 0.945]` | 3 values; f32 view plausible, no explicit type tag |
| `0x8125` | `g_dirtMaskContrast02` | 1 | `[0.15]` | 1 value; f32 view plausible, no explicit type tag |
| `0x813A` | `g_dirtScale02` | 1 | `[5.24]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8148` | `g_dirtStrength02` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8159` | `g_dirtTint02` | 3 | `[0.49, 0.435, 0.4]` | 3 values; f32 view plausible, no explicit type tag |
| `0x8166` | `g_finalBaseColorMultiplier` | 1 | `[1]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8181` | `g_goreHeroBloodBrightness05` | 1 | `[0.76]` | 1 value; f32 view plausible, no explicit type tag |
| `0x819D` | `g_goreHeroBloodContrast05` | 1 | `[0.5]` | 1 value; f32 view plausible, no explicit type tag |
| `0x81B7` | `g_goreHeroBloodDry05` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x81CC` | `g_goreHeroBloodUvSize05` | 1 | `[4]` | 1 value; f32 view plausible, no explicit type tag |
| `0x81E4` | `g_microDetailSize02` | 1 | `[31.89]` | 1 value; f32 view plausible, no explicit type tag |
| `0x81F8` | `g_microDetailStrength02` | 1 | `[0.47]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8210` | `g_mudDetailStrength02` | 1 | `[1]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8226` | `g_mudDry02` | 1 | `[0.14]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8231` | `g_mudMaskLevel02` | 1 | `[0.2]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8242` | `g_mudNormalStrength02` | 1 | `[1.25]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8258` | `g_mudScale02` | 1 | `[6.09]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8265` | `g_mudStrength02` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8275` | `g_mudTint02` | 3 | `[0.737972, 0.523292, 0.297118]` | 3 values; f32 view plausible, no explicit type tag |
| `0x8281` | `g_multiBlend1A03` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8292` | `g_multiBlend1B03` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x82A3` | `g_multiBlend1G03` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x82B4` | `g_multiBlend1R03` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x82C5` | `g_normalStrength01` | 1 | `[1.25]` | 1 value; f32 view plausible, no explicit type tag |
| `0x82D8` | `g_rednessColdAmount01` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x82EE` | `g_roughness03` | 1 | `[0.06]` | 1 value; f32 view plausible, no explicit type tag |
| `0x82FC` | `g_skinCavityBrightness02` | 1 | `[1.64]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8315` | `g_skinNailPolish02` | 1 | `[0.03]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8328` | `g_skinRoughnessBias02` | 1 | `[0.24]` | 1 value; f32 view plausible, no explicit type tag |
| `0x833E` | `g_skinRoughnessContrast02` | 1 | `[1.3]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8358` | `g_skinSSSradius02` | 1 | `[8]` | 1 value; f32 view plausible, no explicit type tag |
| `0x836A` | `g_skinSSStransmittance02` | 1 | `[0.15]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8383` | `g_specular03` | 1 | `[0.7]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8390` | `g_surfaceIndex01` | 1 | `[-1.09978e+21]` | Unresolved; f32 interpretation suspicious |
| `0x83A1` | `g_surfaceIndex02` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x83B2` | `g_surfaceIndex03` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x83C3` | `g_surfaceIndex04` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x83D4` | `g_surfaceIndex05` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x83E5` | `g_wetnessPorosityCharacter04` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8402` | `g_wetnessRefractiveEdge04` | 1 | `[0.1]` | 1 value; f32 view plausible, no explicit type tag |
| `0x841C` | `g_wetnessRefractiveThreshold04` | 1 | `[0.65]` | 1 value; f32 view plausible, no explicit type tag |
| `0x843B` | `g_wetnessStrengthCharacter04` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8458` | `g_wrinkleDiffuseRelaxRoughness01` | 1 | `[0]` | 1 value; f32 view plausible, no explicit type tag |
| `0x8479` | `g_wrinkleDiffuseRelaxTint01` | 3 | `[0.982484, 0.882978, 0.882978]` | 3 values; f32 view plausible, no explicit type tag |
| `0x8495` | `g_wrinkleDiffuseScale` | 1 | `[1]` | 1 value; f32 view plausible, no explicit type tag |
| `0x84AB` | `g_wrinkleDiffuseTightDesaturation01` | 1 | `[0.84]` | 1 value; f32 view plausible, no explicit type tag |
| `0x84CF` | `g_wrinkleDiffuseTightRoughness01` | 1 | `[0.07]` | 1 value; f32 view plausible, no explicit type tag |
| `0x84F0` | `g_wrinkleDiffuseTightTint01` | 3 | `[1, 0.916202, 0.804789]` | 3 values; f32 view plausible, no explicit type tag |

## Specifically relevant values

| Purpose / exact parameter name | Value in this material | What is safe to conclude |
|---|---:|---|
| `g_baseColorTint01` | `[0.922, 0.882, 0.882]` | Three-component tint value; exact name is recovered. |
| `g_finalBaseColorMultiplier` | `1.0` | Explicit base-colour multiplier parameter. |
| `g_specular03` | `0.7` | Explicit specular parameter. |
| `g_roughness03` | `0.06` | Explicit roughness parameter; no separate parameter literally named “roughness scale” in this material. |
| `g_skinRoughnessBias02` / `g_skinRoughnessContrast02` | `0.24` / `1.3` | Additional skin roughness controls. |
| `g_skinSSSradius02` | `8.0` | Explicit SSS radius parameter, not a generic SSS-strength label. |
| `g_skinSSStransmittance02` | `0.15` | Explicit SSS transmittance parameter. |
| `g_dirtStrength02` | `0.0` | Explicit dirt strength parameter in this material. |
| `g_wetnessStrengthCharacter04` | `0.0` | Explicit character wetness strength parameter in this material. |
| `g_goreHeroBloodBrightness05` / `g_goreHeroBloodContrast05` / `g_goreHeroBloodDry05` / `g_goreHeroBloodUvSize05` | `0.76` / `0.5` / `0.0` / `4.0` | Blood-related controls found, but no parameter literally named blood strength in this table. |
| `g_detailSkinBurnMaskContrast05` / `g_detailSkinBurnMaskScale05` / `g_detailSkinBurnTint05` | `0.0` / `5.0` / `[1.0, 0.843, 0.945]` | Burn-mask/tint controls found, but no parameter literally named burn strength in this table. |
| `g_multiBlend1A03` / `g_multiBlend1B03` / `g_multiBlend1G03` / `g_multiBlend1R03` | all `0.0` | Named generic blend-channel parameters; do **not** map them to blood/dirt/snow/burn without additional evidence. |

No parameter containing `snow` appears among the 53 names in this **one material**. This does not prove `physical-character.fx` has no snow parameter in other variants/materials. It only means the requested per-layer strength table cannot be completed from this arms material alone without assumptions.

## Recommended TLOUKIT handling

1. Resolve `entry + 0` with `Pak.ptr()` and read the resulting null-terminated string. Use that string as the parameter key, not the raw qword.
2. Resolve `entry + 8` with `Pak.ptr()` before reading values. The original probe reads from the unrelocated offsets and therefore prints incorrect values for this sample.
3. Store `count`, raw 32-bit words, and candidate f32 values. For ordinary values, the f32 view is useful; where it is implausible or type metadata is absent, preserve the raw representation and mark type as unknown.
4. Do not generate aliases such as `bloodStrength`, `snowStrength`, or `burnStrength` unless another material, compiled shader signature, or independent evidence proves the mapping.

## Reproducible outputs

- `ellie-arms-resolved-params.csv`: flat table for spreadsheet inspection.
- `ellie-arms-resolved-params.json`: structured material/parameter data including raw pointer offsets, resolved addresses, raw words, float32 view, and a suspicious-float flag.
- `probe_params_resolved.py`: corrected probe, designed to sit beside `astra_convert.py`.
