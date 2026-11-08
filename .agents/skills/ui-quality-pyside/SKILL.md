---
name: ui-quality-pyside
description: >
  UI quality and UX rules for TLOUKIT's PySide6 interface. Use whenever creating,
  moving, or renaming any widget, button, dialog, menu item, or status text in
  src/app (ui_main.py, characters_view.py, outfits_view.py, mod_build_view.py,
  texture_browser.py, materials_dialog.py, export_dialog.py, model_viewer.py),
  even if the user just says "fix the UI", "add a button", or "clean up the dialog".
  Also triggers on reviewing UI code, wiring handlers, or adding workspace tabs.
---

# UI quality rules for TLOUKIT (PySide6)

Distilled for this desktop app from the impeccable and taste-skill design
principles (web-focused tools; their rules do not run on Qt, their standards do).
Goal the owner set: a clean interface — no dead controls, no stacked dialogs,
no technical noise, honest states.

## 1. Every visible control must work

Before delivering UI changes, inventory the view: list every button, checkbox,
menu action, combo. For each: which slot is connected, does the slot exist, does
the button text describe what the slot actually does?

- A control whose handler does not exist is a crash (real case: `mod_build_view.py`
  called a non-existent `_material_note()` after every successful build).
- A control whose text promises something else ("All archives" that only resets
  filters) is worse than a missing control: the user trusts it.
- Combos with a single item, columns that are always empty, search fields that
  are always hidden — remove them instead of shipping them.

## 2. Never block the UI thread

Any operation that can take >200 ms (copying PNGs, hashing files, reading a
24 MB psarc, building a mods index, scanning folders) must run in a `Job`
(`src/app/jobs.py`) with progress and Cancel — same pattern as `_build_mod_job`.
A frozen window with no feedback reads as "the app died".

## 3. One final dialog per operation

After an operation: one dialog with status + a few counters + action buttons
("Open results"). Provenance, validation fields, per-map details go to the
activity log and the validation report — not into stacked QMessageBoxes.
Never chain two or three modal boxes in a row.

## 4. Error messages: what happened + what to do next

- No raw tracebacks in dialogs or the Details panel. Short message in the UI;
  full traceback goes to the log file only.
- Offer the next step: "Game not found — set Game Path" beats "Indexing the
  game's look table…" forever-looping on a machine with no game installed.
- Distinguish "loading…" from "not found" from "failed" — they need different texts.

## 5. Restraint: hide the machinery

- Technical metadata (SHA-256, raw JSON dumps, shader params, byte sizes) goes
  into Details/tooltip/log, not the primary panel. Sizes are human-readable
  (KB/MB — reuse `_size_bytes` from mod_build_view).
- Buttons that are easy to confuse sitting side by side (Refresh / Rescan) get
  tooltips explaining the difference.
- Destructive or irreversible actions (Clear all cache, Replace PNG, overwrite)
  get a confirmation; Replace/Extract paths are wrapped in try/except with a
  status message — a locked file on Windows must not raise an unhandled
  exception in a slot.

## 6. One design system

Global QSS only. No per-dialog stylesheets copying the global one. Same
margins/spacing rhythm across dialogs; same wording for the same concept
(filter labels, folder names — "Unpacked textures", not "texture_browser folder").
The app is intentionally English-only: no new Russian strings, no dead i18n keys.

## 7. Honest empty states and defaults

- Empty state names the cause and the action (see rule 4).
- Defaults must fit the machine: do not preselect a Blender scene recipe when
  Blender was not found; warn and let the user choose.
- Side effects (writing PNGs into a project folder) happen only after the user
  commits the action, not on the way to it.

## 8. Verify before delivering

1. Offscreen launch: `QT_QPA_PLATFORM=offscreen` + instantiate `ui_main.Main()`,
   run a short event loop — window must build and close cleanly.
2. `pytest src/tests` must stay green; актуальный baseline — в `TLOUKIT_SESSION_CONTEXT.md`.
3. Grep every new `.connect(` target for `def <slot>` in the same file.
4. Walk the scenario by reading the code end-to-end: no game installed →
   select → extract → export → build mod, checking each state the user sees.
