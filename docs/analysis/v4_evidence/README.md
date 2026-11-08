# v4 evidence — Mod Build open intent, Characters clear

Two live checks against the real application (PySide6 6.11.0, Python 3.12.10,
Windows), run on a sandbox data folder (`TLOUKIT_DATA_DIR`), never on the
owner's real `TLOUKIT_Data`.

## 1. The editor no longer loses the mod it just built

Scenario from the owner report: a branch was left open in the tree, a mod was
built, the new mod opened — and seconds later the editor switched to the old
branch by itself.

`mod_open_intent_old.json` / `mod_open_intent_new.json` are the same script
against two builds:

| sample | previous commit `792bd3e` | current code |
| --- | --- | --- |
| right after build | no mod open | reading `built.psarc` |
| +1.5 s | **no mod open, 0 rows** | `built.psarc`, 93 rows |
| +4.5 s (background read of the other branch finished) | **no mod open, 0 rows** | `built.psarc`, 93 rows |

The old code did not merely switch to the wrong mod — with a restored branch in
the tree the build result never opened at all, because the completion handler
bailed out when its tree node had been replaced by the refresh. The new code
opens the editor first and treats tree navigation as best effort.

Reproduction notes:

- the build job itself is replaced by its completion handler
  (`on_build_finished`) — a real build needs the game and Blender; everything
  after that is the real app;
- the background read of the other branch is given a fixed 3 s latency
  (`V4_SLOW=1`) so the race always lands inside the window. Only disk latency is
  emulated; no application code is patched;
- the old build is loaded from `git show 792bd3e:src/app/mod_build_view.py`
  registered in `sys.modules`, because app modules insert their own folder at
  `sys.path[0]` while importing.

Frames: `01_after_build.png`, `02_after_1_5s.png`, `03_after_4_5s.png`.

## 2. Characters has a way back to an empty workspace

`characters_clear.json` records the live state: 1208 variants loaded, a variant
selected, then the button clicked — title returns to `Pick a character`, the
preview goes to the placeholder, export and clear are disabled, and
`variant_selected` is removed from settings.

The archive selection is deliberately untouched: `_clear_selection` never calls
`apply_character_variant`, which is pinned by
`test_clearing_the_selection_returns_the_workspace_to_empty`.

Frames: `04_characters_selected.png`, `05_characters_cleared.png`.
