# TLOUKIT — source audit findings and required fix for mod PSARC browsing/export

## Scope and evidence reviewed

This is based on the uploaded `TLOUKIT_LOCAL_PC_SOURCE_PATCH.zip` plus the previously uploaded `TLOUKIT_WINDOWS_PORTABLE.zip`, because the latter contains `TLOUKIT_Data/Mods/Source/ellie_nude_vanilla.psarc` and screenshots 10–13.

Verified locally in this analysis environment:
- `TLOUKIT_LOCAL_PC_SOURCE_PATCH.zip`: 8,948,654 bytes, 200 entries, ZIP integrity OK; SHA-256 `c627d365efdcfa26a524811a601fc6693db4625618386517c2414d3ff0093615`.
- `TLOUKIT_WINDOWS_PORTABLE.zip`: 201,675,858 bytes, 395 entries, ZIP integrity OK; SHA-256 `6243be0f986886626bbfda5ea1ba4a03bc928cc3743b08923d48cba690ca0363`.
- The source bundle contains the application code, reports, tests, and local-validation evidence. The mod PSARC itself is not in the source patch; it is included in the uploaded portable ZIP.
- `ellie_nude_vanilla.psarc` was extracted from that portable ZIP for read-only analysis: 130,015,193 bytes; SHA-256 `e83dcb87b7d70be5ffa5365bb5f50a2378856274f6b0a053b797a385a8a58f03`.
- Using the supplied source `app/archive_io.py` and `app/psarc_adapter.py`, I successfully read the archive and extracted all 14 PAK entries to a temporary analysis directory. No game files or source ZIPs were modified.
- Pure Python tests `tests/test_tree_paths.py` and `tests/test_skeleton_candidates.py`: 8 passed. PySide6 is not installed in this analysis environment, so I did not launch the GUI or build a Windows EXE here.

## 1. Confirmed root cause: Mods mode does not browse inside PSARC

In `app/ui_main.py`, `Main.reload_tree()` has a dedicated `if self.mode == "Mods"` branch which adds every path from `self.mods_files` as a top-level row and returns. Unlike Game mode, it does not build/load an inner PSARC index, does not add expandable placeholders for mod PSARCs, and does not construct `PSARC → directory → PAK/file` hierarchy.

Related behavior:
- `run_extract_archive()` and `run_extract_selected()` call `_run_mods_copy()` whenever mode is Mods. `_run_mods_copy()` copies selected loose files from `Mods/Source` to `Output/Mods/manual--copy/raw`; it does not open/extract entries from a selected PSARC container.
- `_pak_selected()` counts direct selected `.pak` files in Mods mode, but a selected `.psarc` is not treated as a container holding PAKs.
- `prepare_export()` in Mods mode exports only selected loose `.pak` paths (`[(None, m, Path(m).name)]`). It cannot accept a selected inner PAK from a PSARC because the tree cannot expose one.
- `app/game_locator.py:is_mods_path()` identifies a mod PSARC by a path component named `mods`. If `ellie_nude_vanilla.psarc` sits directly inside the game `build/pc/main` directory, it is classified as Game because that path has no `mods` component. This explains screenshot 10. Moving the file into `TLOUKIT_Data/Mods/Source` makes the source classification correct, but screenshot 11 then shows the flat Mods list with no inner tree.

Therefore the observed issue is not that the PSARC is unreadable. It is a missing UI/workflow feature for container files in Mods mode.

## 2. Actual contents of `ellie_nude_vanilla.psarc`

The supplied parser read a PSARC TOC with 26 TOC records (the manifest entry plus 25 manifest paths). The archive contains:
- 14 `.pak` entries;
- 10 `.bin` entries;
- 1 text manifest-like entry, `ellie_nude_vanilla-pak68.txt`.

The 14 PAKs and their actual uncompressed entry sizes are:

| Internal path | Bytes | Current ASTRA layout probe | Detail |
|---|---:|---|---|
| `actor97/ellie-astro-backpack.pak` | 2,366,384 | Supported layout | 9 submeshes; LOD 0–3; skinned; max 8 influences |
| `actor97/ellie-backpack.pak` | 4,372,816 | Unsupported | skin descriptor `(version=1, unknown=1)` |
| `actor97/ellie-bandage-bicep-l.pak` | 901,072 | Supported layout | 4 submeshes; LOD 0–3; skinned; max 8 influences |
| `actor97/ellie-bandage-forearm-r.pak` | 914,368 | Supported layout | 4 submeshes; LOD 0–3; skinned; max 7 influences |
| `actor97/ellie-intergalactic-arms.pak` | 55,377,556 | Supported layout | 30 submeshes; LOD 0–3; skinned; max 12 influences |
| `actor97/ellie-intergalactic-body.pak` | 6,694,560 | Unsupported | geometry decode assertion `(0, 0, 5)` |
| `actor97/ellie-intergalactic-fingerless-arms.pak` | 72,458,816 | Supported layout | 28 submeshes; LOD 0–3; skinned; max 12 influences |
| `actor97/ellie-intergalactic-jacket.pak` | 115,090,836 | Unsupported | geometry decode assertion `(0, 0, 3)` |
| `actor97/ellie-intergalactic-l-bicep-bandage.pak` | 5,574,160 | Unsupported | geometry decode assertion `(0, 0, 5)` |
| `actor97/ellie-intergalactic-r-forearm-bandage.pak` | 25,392,720 | Unsupported | geometry decode assertion `(0, 0, 3)` |
| `actor97/ellie-intergalactic-wrap.pak` | 5,702,032 | Unsupported | geometry decode assertion `(0, 0, 5)` |
| `actor97/ellie-santa-barbara-backpack.pak` | 3,435,280 | Unsupported | skin descriptor `(version=1, unknown=1)` |
| `actor97/ellie-swim-body.pak` | 5,295,888 | Supported layout | 20 submeshes; LOD 0–3; skinned; max 12 influences |
| `pak68/part-interaction-mud-character.pak` | 5,912,884 | Unsupported by character geometry converter | unknown LOD label `rubble_medium_2Shape_shader0_merged_partition0` |

These are results from `app/pak_caps.py` and the current ASTRA converter in the uploaded source patch, not guesses based on filenames.

### Crucial skeleton finding

There is no `ellie-skel.pak` or other skeleton PAK in the 25 manifest paths inside `ellie_nude_vanilla.psarc`. All six PAKs whose mesh layouts can be decoded are skinned and require a compatible skeleton to produce complete rigged GLBs.

I staged the 14 extracted PAKs and ran the existing `glb_export.export_paks_to_glb()` without an extra skeleton PAK. Result: **0 GLBs**; six layout-supported resources were correctly reported as `Needs skeleton`; eight resources were `Unsupported` for the specific format reasons above.

The existing converter checks bone-count compatibility; do not weaken that check. To export supported resources from this mod, TLOUKIT needs to locate a compatible Ellie skeleton from another known source (likely the installed game), stage it alongside the selected mod PAK, and prove bone-count compatibility before binding weights. This cross-source dependency must be explicit in the report/manifest. Do not bind a skeleton based on name alone.

## 3. Required application changes

Implement these changes in the active portable/source lineage. Do not mix unrelated older trees or replace the ASTRA converter unnecessarily.

### A. Mods PSARC tree and search

- In Mods mode, continue listing loose files normally.
- For `.psarc` entries, add lazy expandable placeholders just like Game mode.
- On expansion, read TOC/manifest in a background worker, create a cached list of inner entries, and show the real hierarchy `PSARC → folder → PAK/file`.
- Preserve exact TOC source paths for extraction and normalized display paths for the UI.
- Search inside mod PSARCs and preserve parent context for every matched result. Clearing search restores the full tree.
- Do not load all large payloads just to build the tree; TOC/manifest reads only.
- Cache mod indexes separately or key all index/state data by a stable source ID that includes full path and a source fingerprint (size + mtime at minimum). Never collide with Game indices for same-named archives.
- Handle bad mod PSARCs as per-file errors, not GUI crashes.
- Selection must distinguish selecting the whole mod PSARC, an entire folder inside it, a PAK, or an individual non-PAK file.

### B. Correct extraction semantics

- In Mods mode, **Extract Archive** on a PSARC must extract its entries to a unique folder under `Output/Mods/<archive-stem>--<job-id>/raw/` (or another documented, consistent structure).
- **Extract Selected Files** must extract checked internal entries from a selected mod PSARC. It must not merely copy the container PSARC to Output.
- Copying loose files from Mods/Source can remain a separate action, but its name and tooltip must say “Copy”, not “Extract”. Do not repurpose it silently.
- Maintain traversal/collision guards, temp-to-final atomic writes, progress, cancellation, per-file errors, manifests, and honest `Success`/`Partial`/`Failed`/`Cancelled` statuses.
- For extraction of a raw/unknown inner file, preserve the original bytes; lack of a converter must not prevent raw extraction.

### C. Export selected PAKs from a mod PSARC

- Enable `Export Assets` for selected PAK entries inside a mod PSARC, not only loose `.pak` files.
- Extract only selected PAKs to a job staging area. Do not modify or repack the source PSARC.
- Stage any same-archive skeleton candidate if present.
- If no skeleton exists in the mod PSARC, search the indexed Game archive candidates for a matching character-family skeleton. Keep this as a dependency resolution step, not a hard-coded assumption. Verify bone count with the mesh before export.
- Record both the mod PSARC path and inner PAK TOC path in `export_manifest.json`, plus the skeleton source and compatibility evidence.
- A selected PAK that decodes structurally but cannot find a compatible skeleton must report `Needs skeleton`, with a reason; it must not silently create a model without correct weights.
- Preserve `Unsupported` explanations for unknown layouts/skin flags. Do not bypass ASTRA assertions or invent vertex weights.
- Ensure export jobs preserve the provenance owner of each staged PAK; do not misattribute the result to `Mods/Source` as if it were the original file path.

### D. Improve Texture Browser mode clarity

In screenshot 12, the mode is `All Textures`, while the asset selector still shows `actor97/ellie-patrol-l-hand.pak`, but the visible rows are from Tommy/Samuel and shared world resources. The source code confirms that global mode sends `linked=None` to the database query, so the asset selector is not filtering the results. This is legitimate global-catalog behavior but visually misleading.

Fix the UI without removing functionality:
- In `All Textures`, disable or hide the asset selector and show a clear `Global catalogue — not filtered by asset` label; retain global search.
- In `Linked to Asset`, enable the selector and clearly indicate that the table is filtered to that asset.
- On switching modes, update control enabled state and status text immediately.
- If a selected asset is not indexed, say so and give the specific action to index/import it.
- Avoid a confusing combination where a selected Ellie PAK appears to govern a table containing unrelated Tommy/world textures.

### E. English-only UI consistency

The source has a RU/EN toggle and the Texture Browser report states that new controls are not fully localized. The desired delivered interface is English-only. Replace mixed Russian/English labels and remove the runtime language selector only if this is still the agreed product requirement; preserve all functions and document the change. Do not leave user-facing errors/statuses in Russian within an otherwise English UI.

## 4. Regression tests required

Add automated tests covering:
1. Mods mode displays a mod PSARC as expandable and builds its nested path hierarchy.
2. Re-expanding does not create duplicates.
3. Searching `ellie-intergalactic` within Mods mode shows matching PAKs with the PSARC parent.
4. Selection of an inner mod PAK is distinguished from selection of the whole PSARC.
5. Extract Archive and Extract Selected Files on a mod PSARC do actual entry extraction and preserve exact bytes/paths.
6. Selecting a loose file in Mods mode still performs the documented copy operation.
7. Export Assets is enabled for a selected inner mod PAK and disabled when no PAK is selected.
8. Mod PSARC PAK exports record source PSARC + inner PAK provenance.
9. Missing skeleton gives `Needs skeleton`; compatible Game skeleton is staged only after bone-count validation.
10. Unsupported pack layouts remain unsupported with detailed reasons.
11. Search-mode selector clearly distinguishes global All Textures from asset-filtered Linked to Asset.
12. A malformed mod PSARC reports an error but does not crash the app.
13. All existing tests still pass.

Then, on the actual Windows PC with the installed game and Blender, test the current PSARC and at least one successful export from a mod PAK if its matching rig can be confirmed. If some PAKs remain unsupported, document their exact reasons; do not call the whole archive “unsupported” if raw extraction works.

## 5. Evidence and deliverables

Create `docs/MODS_PSRAC_SUPPORT_REPORT.md` or an equivalent updated report with:
- the real contents of `ellie_nude_vanilla.psarc`;
- exact supported/unsupported PAK inventory;
- what was verified from code vs tested on the real Windows PC;
- skeleton dependency resolution results;
- tests and remaining limitations.

Produce a patch ZIP with updated source, tests, and documentation. If building in the project PC, preserve the last working build until the new one passes visible GUI tests. Include the updated EXE/runtime only in a separate verified portable ZIP if they were actually rebuilt and tested.

Do not claim that the 8 unsupported PAKs are solved. The current proven task is: allow browsing and raw extraction of all entries from a mod PSARC, then export those mesh PAKs whose geometry and compatible skeletons are supported, with truthful statuses for the rest.
