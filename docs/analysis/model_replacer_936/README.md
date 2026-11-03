# Model Replacer ModKit

Export and replace character, outfit, weapon and prop models in The Last of Us Part II Remastered (PC), with their textures. Models are exported as glb with PNG textures for Blender and any image editor, then built back into one psarc for [ndmodloader](https://www.nexusmods.com/thelastofuspart2/mods/32).

## Installing

Players need ndmodloader and the mod psarc in the game's `mods` folder.

## Usage

The first command run reads the game's archives and saves a list of models in the cache folder, which takes a few seconds. Later commands reuse it, and it is rebuilt automatically after a game update.

### Patterns

`list` and `export` pick models with patterns, written as `PATTERN...`: one or more patterns separated by spaces. A model is picked when its name matches every pattern, ignoring case:

- Plain text matches anywhere, eg `ellie seattle` picks models whose name contains both `ellie` and `seattle`.
- A pattern containing `*` (any text) or `?` (any one character) is a glob that must match the whole name, eg `"pistol-*"`. Quote globs so the shell leaves them alone.

### list

```
ModelReplacer list PATTERN...
```

Prints the name and part, vertex, texture and joint counts of every model matching the patterns, then the count. Patterns are optional here; with none it lists every model.

| Option | |
|---|---|
| `--details` | Print parts, materials, textures, skeleton and looks for every match. |
| `--all` | Include skeleton, animation and other paks. |
| `--skeletons` | List skeleton paks only. |
| `--limit N` | Only the first N matches, in name order. |

### export

```
ModelReplacer export PATTERN... --out DIR
```

Writes each model matching the patterns to its own folder in `DIR`:

- `<model>.glb`: meshes, skeleton, skin weights, UVs and materials
- `textures/*.png`: every texture the model uses
- `manifest.json`: how everything maps back to the game files (leave it alone)

| Option | |
|---|---|
| `--out DIR` | Output folder. Required. |
| `--lods` | Also export the lower detail meshes. |
| `--skeleton NAME` | Use this skeleton pak instead of the detected one. |
| `--limit N` | Only the first N matches, in name order. |

### build

```
ModelReplacer build DIR... --out MOD.psarc
```

Builds the edited models into a mod psarc. Each `DIR` is an export folder or a folder holding several. See [Editing a model](#editing-a-model).

| Option | Default | |
|---|---|---|
| `--out FILE` | | Output psarc. Required. |
| `--max-influences N` | 8 | Bones a vertex may use. Never less than the original model uses. |
| `--weld-angle DEG` | 60 | Normals of vertices split along UV seams are welded when they are closer than this. |

### dump

```
ModelReplacer dump --out FILE
```

Writes every model with its parts, textures, skeleton and looks to `FILE`, as JSON, or as readable text when `FILE` ends in `.txt`.

### Options for every command

| Option | Default | |
|---|---|---|
| `--game DIR` | found through Steam | Game folder. |
| `--cache DIR` | `cache` next to `ModelReplacer.exe` | Where the model list is saved. |

## Editing a model

1. `ModelReplacer export ellie-seattle-tshirt --out work`
2. In Blender, **File > Import > glTF 2.0** and open `work/ellie-seattle-tshirt/ellie-seattle-tshirt.glb`. The default import settings are fine.
3. Edit the meshes. Each object is one part of the model, named like `s00_LOD0_seattle_tshirt_shirt_lod0`.
   - Keep the `sNN_` start of each object name. Objects with the same `sNN_` start are merged into that part, so you can duplicate or separate freely.
   - Delete an object to hide that part in game.
   - Vertex and polygon counts can change freely. Large parts are split into several parts automatically.
   - Weights are the vertex groups named after the game's bones. Vertices without weights copy them from the nearest original vertex, and an object exported without its armature keeps the original weights.
   - An object whose name doesn't start with `sNN_` becomes a new part, added to every LOD. Give it one of the model's materials (they are named after the game materials); new materials aren't supported.
4. Edit the PNGs in `textures` and keep their names. Sizes must be multiples of 4; powers of two are best. Normal maps only use the red and green channels.
5. **File > Export > glTF 2.0**, format **glTF Binary (.glb)**, and save over the original `.glb`. Under **Data > Armature**, tick **Include All Bone Influences** if you painted more than 4 bones onto a vertex. Leave **+Y Up** on.
6. `ModelReplacer build work\ellie-seattle-tshirt --out MyShirt.psarc`, then put the psarc in the game's `mods` folder.

## What build does

- The LODs are made from your edit, unless you exported and edited them yourself with `--lods`.
- Models you didn't change are left out of the psarc.
- The skeleton and materials stay as they are in the game.

## Notes

- Level geometry, facial blendshapes and cloth physics are not supported. Cloth parts (models ending in `-cloth`) export and build, but the game's cloth simulation still drives them.
- An edited texture changes only on the model it was built with, even when other models share it.
- BC6H and BC2 textures are listed in the manifest but not exported.
