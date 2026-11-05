# TLOUKIT Bridge — Blender add-on

The Blender side of TLOUKIT: it keeps an exported character scene readable and
answers the questions a modder actually has while replacing a part.

0.2.6 · tested headless on Blender 5.2 against a real export
(`Ellie — Intergalactic`, 51 meshes, 1074-bone skeleton) and a foreign shoe
model from a Cyberpunk 2077 mod.

## Install

1. Zip the `tloukit_bridge` folder (the folder itself must be the top level).
2. Blender → `Edit ▸ Preferences ▸ Add-ons ▸ Install…` → pick the zip → enable
   "TLOUKIT Bridge".
3. Open the 3D View sidebar (`N`) → tab **TLOUKIT**.

For a portable Blender: copy the folder to
`<blender>/<version>/scripts/addons/tloukit_bridge/` and enable it.

## Panels

### Outfit
- Lists every part with its object count and an `Isolate` button.
- Works for both export kinds: a `.blend` scene (collections `LOD0 / <part>`)
  and a plain GLB import (the part comes from the `source_pak` custom property
  the exporter writes on every node — real game data, not a guess).
- `Show all` / `Toggle damage variants`.

### Materials
- Status per material slot of the active mesh:
  `ok` · `constant` (colour is a shader constant, no map) · `no image` ·
  `N missing file(s)`.
- `Select users` selects every object using that material.

### Replace part
The swap. Select **your mesh and the game part together** — the order does not
matter: the object that carries `source_pak` is the donor.

Pairs are decided before anything moves, and the panel shows them:

- `near` — the closest pair by bounding-box centre (fit your mesh next to the
  part it replaces, as before);
- `hand` — set with **Pair 1:1**: select your mesh(es) plus exactly one game
  part, press it, and that target wins over distance;
- **Auto-pair** — writes the nearest target onto every selected mesh so you can
  review and fix the list;
- **Clear pairing** — forgets the remembered targets.
- **One mesh → all parts** — one garment covering several original submeshes:
  select your mesh and every part, press once; a copy per part is created, each
  with that part's weights and identity.

Editing an **original** part (sculpting the pants hem) needs no Replace at all:
select the game mesh, **Mark for export**, **Export** — the builder replaces
that submesh with your edited geometry.

Four meshes against three parts replaces three and names the fourth as "no
target" — the operation is not cancelled as a whole. A part nobody claims is
left alone.

Press `Replace with active`:

1. weights are transferred from the game part (nearest face, interpolated);
2. the mesh is bound to the game skeleton and re-parented without moving;
3. rotation and scale are applied, so the data sits in skeleton space;
4. it inherits the part identity: `tloukit_part`, `source_pak`,
   `source_submesh`, `source_lod`, `source_path`;
5. the original part is hidden and unmarked (kept in the file, not deleted).

`Use the game material` is **off** by default — your own textures stay yours.
Turn it on when you want the replaced part to be textured by the game.

### Weights
- **Check weights** — per mesh: vertices, max influences, vertices whose weights
  do not sum to 1, unweighted vertices, groups that are not bones of the bound
  skeleton.
- **Limit 4 / Limit 8** — keeps the N heaviest influences and normalises.
- **Transfer weights from active** — manual variant of step 1 above.
- **Clean unused groups** — drops near-zero weights and empty groups.
- **Bind to skeleton** — points meshes at the armature with the most bones.
- **Bind to bone** — rigid attachment: every vertex gets weight 1.0 on one bone
  (type the name or take it with the eyedropper from the armature's active
  bone). The mesh is parented to the armature too — glTF exports skinning only
  for a child of the armature, and without the parent the prop ships rigid
  while the weights look fine in Blender. Use it for props, bags and
  accessories; for clothing that must deform, transfer the donor's weights
  instead.
- **Pack textures** — embeds the images of the selected meshes into the file, so
  the mod does not break when the source folder moves.

### Bones
- `Display` — Octahedral / Stick / Wire / B-Bone / Envelope (Blender has no
  global "bone size"; Stick or Wire is what makes a 1074-bone rig readable).
- `In front`, `Names` toggles.
- **Only bones of this mesh** — puts the bones that carry weight on the selected
  meshes into `TLOUKIT · used` and hides the other 1000+ in `TLOUKIT · rest`
  (hidden, never deleted). `All bones` restores.
- **Joint markers** + `Size` — draws a small octahedron on every bone that moves
  the selected mesh; the size is adjustable, which is the practical answer to
  "make the bones bigger".

### Build
- **Project** — when the `.blend` was exported by TLOUKIT, the panel names its
  project and the button next to it sets the export folder to
  `<project>/blender`, where Mod Build lists the file. The same happens
  automatically when a project scene is opened.
- **Mark for export** — tags the selected meshes with their part name.
- **Export raw weights** writes `selection.tloumesh`; it bakes the object's
  world transform into the positions (a moved mesh used to land shifted in the
  game) and keeps up to 8 influences.
- **Export** — writes `tloukit_bridge_manifest.json` (object, part, pak, submesh,
  lod, material, vertices, polygons, armature, group count) and `selection.glb`.
  The GLB keeps the skin (the armature is included in the selection) and carries
  the same identity in node `extras`.

## Verified behaviour (headless run, 0.2.1)

| Step | Result |
|---|---|
| parts found in a GLB import | 13, from `source_pak` |
| replace (2 shoe meshes joined → 1) | `ellie-intergalactic-body.pak`, submesh 0, LOD 0 |
| weights after replace | 14 bones, sum = 1.0 on all 50 774 vertices |
| bind | Armature modifier → `ellie-skel` (1074 bones), scale applied (1.0) |
| bones panel | 14 shown / 1060 hidden; markers 0.02 → 0.07 live resize |
| export GLB | 1 skin, 1074 joints, `JOINTS_0`/`WEIGHTS_0`, node extras present |
| order-independent replace | active = user mesh, donor auto-detected, `FINISHED` |
| weights vs donor (600 verts) | same 18 bones, median L1 = 0.028, 78.5% identical bone set |

## Not in this version (0.2.6)

- No build back into a PAK/PSARC (TLOUKIT stage C — that is the app's Mod Build).
- No automatic material rebuild — the add-on reports, it does not invent data
  (`Merge material slots` collapses slots, it does not bake atlases).
- No LOD switching (only LOD0 is exported by default).
