"""Characters workspace: the character is the object, not the archive.

Left  — characters and their outfits (the game's own look table, 1208 presets).
Center— what the outfit contains and (after the first export) a 3D preview.
Right — inspector: parts, skeleton, materials and problems, all from real data.
Bottom— one export recipe instead of three independent controls.

Nothing here re-implements export: the button drives the same
``Main._run_export_assets`` path the dialog uses, so progress, cancellation and
reports stay in one place.
"""
from __future__ import annotations

import json
import pathlib

from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QScrollArea,
                               QSplitter, QStackedWidget, QTextEdit, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

_EXPORTED_ICON = None


def exported_icon():
    """The white dot that marks an outfit which already has exported files.

    An icon instead of a text prefix: the label stays the label (search, saved
    selection and tooltips all compare it), and the dot can simply be removed
    when the files are gone.
    """
    global _EXPORTED_ICON
    if _EXPORTED_ICON is not None:
        return _EXPORTED_ICON
    pm = QPixmap(24, 24)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(QColor(0, 0, 0, 110), 1.4))
    p.setBrush(QColor(255, 255, 255, 242))
    p.drawEllipse(5.0, 5.0, 14.0, 14.0)
    p.end()
    pm.setDevicePixelRatio(2.0)
    _EXPORTED_ICON = QIcon(pm)
    return _EXPORTED_ICON

ROLE_LABEL = {
    "head": "Head", "hair": "Hair", "shirt": "Outfit", "body": "Body",
    "legs": "Legs", "arms": "Arms", "skeleton": "Skeleton", "cloth": "Cloth",
    "backpack": "Backpack", "weapon": "Weapon", "prop": "Prop",
}

RECIPES = [
    ("Blender scene", "blend", True, "lod0",
     ".blend + textures + materials — ready to edit"),
    ("Game-ready GLB", "none", True, "lod0",
     ".glb + PNG textures, no .blend"),
    ("Standard scene", "none", True, "lod0",
     "one .glb + flat textures/ + manifest.json (interchange layout)"),
    ("All LODs", "none", False, "all",
     "geometry only, for reference"),
]
STANDARD_RECIPE = 2


def _pretty_material(name: str) -> str:
    """'objects/characters/ellie/shirt-inner-full:default,6159…' -> 'ellie / shirt-inner-full'."""
    text = str(name or "")
    head = text.split(",", 1)[0]
    head = head.split(":", 1)[0]
    parts = [p for p in head.split("/") if p]
    if len(parts) >= 2:
        return f"{parts[-2]} / {parts[-1]}"
    return parts[-1] if parts else text


class CharactersView(QWidget):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self._variants = []
        self._current = None
        self._viewer = None
        self._viewer_loaded = None
        self._pending_refresh = False
        self._exporting = False
        self._exported = set()
        self._last_char = ""
        self._build()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(1500)
        self._refresh_timer.timeout.connect(self._poll_export)

    # ---------------------------------------------------------------- build
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        split = QSplitter(Qt.Horizontal)
        self.split = split
        split.setObjectName("charactersSplitter")
        root.addWidget(split, 1)

        # ---- left: characters + outfits
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search characters or outfits…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lv.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setObjectName("assetTree")
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        # currentItemChanged alone drives selection (keyboard included);
        # itemClicked duplicated every click into two full rebuilds
        self.tree.currentItemChanged.connect(lambda cur, prev: self._on_item(cur))
        lv.addWidget(self.tree, 1)
        # 2026-11-05 (review): the splitter had no sizes and the left pane had
        # no minimum, so the character/outfit tree was laid out 72 px wide (a
        # sliver next to the preview) at every window size. The tree is the
        # workspace's navigation; it gets a real column.
        left.setMinimumWidth(300)
        split.addWidget(left)
        split.setStretchFactor(1, 1)

        # ---- center: title, preview, chips
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(8)
        self.title = QLabel("Pick a character")
        self.title.setObjectName("panelTitle")
        header.addWidget(self.title, 1)
        # Owner report (2026-11-07): a restored outfit filled the preview and
        # the inspector, but there was no way back to an empty view.
        self.btn_clear = QPushButton("Clear selection")
        self.btn_clear.setObjectName("quietAction")
        self.btn_clear.setToolTip(
            "Close this outfit: the preview and the inspector go back to empty.\n"
            "The PAK checkboxes in Archives are left exactly as they are.")
        self.btn_clear.setEnabled(False)
        self.btn_clear.clicked.connect(self._clear_selection)
        header.addWidget(self.btn_clear)
        cv.addLayout(header)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("hint")
        self.subtitle.setWordWrap(True)
        cv.addWidget(self.subtitle)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.cb_textures = QCheckBox("Textures")
        self.cb_textures.setChecked(True)
        self.cb_textures.setToolTip("Show or hide the material textures in the preview")
        self.cb_textures.toggled.connect(self._toggle_textures)
        controls.addWidget(self.cb_textures)
        self.cb_studio = QCheckBox("Studio light")
        # Off until the user asks for it, and then remembered. Forcing it on at
        # every launch was the owner's complaint: the shaded view is the heavy,
        # opinionated one, so it has to be a choice.
        self.cb_studio.setChecked(bool(self.main.cfg.get("preview_studio", False)))
        self.cb_studio.setToolTip("PBR studio light: soft key with shadows, skin "
                                  "and hair shading, AgX tone curve. Off = flat preview.")
        self.cb_studio.toggled.connect(self._toggle_studio)
        controls.addWidget(self.cb_studio)
        self.cb_bones = QCheckBox("Skeleton")
        self.cb_bones.setToolTip("Draw the bone segments of the skin")
        self.cb_bones.toggled.connect(self._toggle_bones)
        controls.addWidget(self.cb_bones)
        self.btn_reset_view = QPushButton("Reset view")
        self.btn_reset_view.setToolTip("Put the camera back (double-click in the view does the same)")
        self.btn_reset_view.clicked.connect(self._reset_view)
        controls.addWidget(self.btn_reset_view)
        self.btn_show_all = QPushButton("All parts")
        self.btn_show_all.setToolTip("Clear the part filter and show the whole outfit")
        self.btn_show_all.clicked.connect(self._show_all_parts)
        controls.addWidget(self.btn_show_all)
        controls.addStretch(1)
        cv.addLayout(controls)
        self.stack = QStackedWidget()
        self.placeholder_box = QWidget()
        pb = QVBoxLayout(self.placeholder_box)
        pb.addStretch(1)
        self.placeholder = QLabel("No preview yet.")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setObjectName("hint")
        self.placeholder.setWordWrap(True)
        pb.addWidget(self.placeholder)
        pb.addStretch(1)
        self.stack.addWidget(self.placeholder_box)
        self.preview_host = QWidget()
        self.preview_layout = QVBoxLayout(self.preview_host)
        self.preview_layout.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.preview_host)
        cv.addWidget(self.stack, 1)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        self.chips.setContentsMargins(0, 0, 0, 0)
        chip_host = QWidget()
        chip_host.setLayout(self.chips)
        cv.addWidget(chip_host)
        split.addWidget(center)

        # ---- right: inspector
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 0, 0)
        iv.setSpacing(8)

        iv.addWidget(self._section_label("Parts"))
        self.parts = QTreeWidget()
        self.parts.setObjectName("assetTree")
        self.parts.setHeaderLabels(["Part", "PAK"])
        self.parts.setRootIsDecorated(False)
        self.parts.setAlternatingRowColors(True)
        self.parts.setMaximumHeight(168)
        self.parts.itemClicked.connect(self._filter_part)
        iv.addWidget(self.parts)

        self.skeleton_label = QLabel("Skeleton: —")
        self.skeleton_label.setObjectName("hint")
        self.skeleton_label.setWordWrap(True)
        iv.addWidget(self.skeleton_label)

        iv.addWidget(self._section_label("Materials"))
        self.materials = QTreeWidget()
        self.materials.setObjectName("assetTree")
        self.materials.setHeaderLabels(["Material", "Status"])
        self.materials.setRootIsDecorated(False)
        self.materials.setAlternatingRowColors(True)
        self.materials.setMinimumHeight(140)
        self.materials.setMaximumHeight(240)
        self.materials.itemClicked.connect(self._material_details)
        iv.addWidget(self.materials, 1)
        self.materials_hint = QLabel("Materials appear after the first export of this outfit.")
        self.materials_hint.setObjectName("hint")
        self.materials_hint.setWordWrap(True)
        iv.addWidget(self.materials_hint)

        iv.addWidget(self._section_label("Problems"))
        self.problems = QLabel("Export the outfit to see material health.")
        self.problems.setWordWrap(True)
        self.problems.setObjectName("hint")
        iv.addWidget(self.problems)
        iv.addStretch(1)
        scroll.setWidget(inner)
        # Actions live under the inspector, not across the whole window.
        right_panel = QWidget()
        rp = QVBoxLayout(right_panel)
        rp.setContentsMargins(0, 0, 0, 0)
        rp.setSpacing(6)
        rp.addWidget(scroll, 1)
        self._right_layout = rp
        split.addWidget(right_panel)
        split.setSizes([240, 620, 300])
        split.setStretchFactor(1, 1)

        # ---- bottom: recipe, progress, actions
        actions = QWidget()
        bar = QGridLayout(actions)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setHorizontalSpacing(8)
        bar.setVerticalSpacing(6)
        self.recipe = QComboBox()
        # 2026-11-05 (review): "Name — long note" items demanded 994 px in a
        # 264 px pane, so the combo always painted an ellipsis. The name is the
        # choice; the note is the tooltip.
        for name, _scene, _mats, _lod, note in RECIPES:
            self.recipe.addItem(name)
            self.recipe.setItemData(self.recipe.count() - 1, note, Qt.ToolTipRole)
        self.recipe.currentIndexChanged.connect(self._on_recipe_changed)
        # Standard scene is the everyday recipe (owner, 04.11); the last choice
        # is remembered, so a deliberate switch is not undone on every start.
        try:
            self.recipe.setCurrentIndex(int(self.main.cfg.get("export_recipe",
                                                              STANDARD_RECIPE)))
        except (TypeError, ValueError):
            self.recipe.setCurrentIndex(STANDARD_RECIPE)
        self.recipe.setMinimumWidth(200)
        bar.addWidget(self.recipe, 0, 0, 1, 2)
        self.summary = QLabel("")
        self.summary.setObjectName("hint")
        self.summary.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.summary.setWordWrap(True)
        bar.addWidget(self.summary, 1, 0, 1, 2)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setMinimumHeight(14)
        self.progress.setVisible(False)
        bar.addWidget(self.progress, 3, 0, 1, 2)
        try:
            self.main.progress.valueChanged.connect(self._mirror_progress)
        except Exception:
            pass

        self.btn_output = QPushButton("Open output")
        self.btn_output.setMinimumHeight(34)
        self.btn_output.clicked.connect(self.main.open_output)
        bar.addWidget(self.btn_output, 2, 0)
        self.btn_export = QPushButton("Export")
        self.btn_export.setObjectName("primaryAction")
        self.btn_export.setMinimumHeight(34)
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._export)
        bar.addWidget(self.btn_export, 2, 1)
        bar.setColumnStretch(0, 1)
        bar.setColumnStretch(1, 1)
        self._right_layout.addWidget(actions)

    @staticmethod
    def _section_label(text):
        lab = QLabel(text)
        lab.setObjectName("panelTitle")
        return lab

    # ---------------------------------------------------------------- state
    def state(self):
        try:
            return {"split": list(self.split.sizes()),
                    "cols_parts": [self.parts.columnWidth(0), self.parts.columnWidth(1)],
                    "cols_mats": [self.materials.columnWidth(0), self.materials.columnWidth(1)]}
        except Exception:
            return {}

    def apply_state(self, data):
        try:
            sizes = (data or {}).get("split")
            if sizes and len(sizes) == 3:
                self.split.setSizes([int(x) for x in sizes])
            for key, widget in (("cols_parts", self.parts), ("cols_mats", self.materials)):
                cols = (data or {}).get(key)
                if cols and len(cols) == 2:
                    for i, width in enumerate(cols):
                        widget.setColumnWidth(i, int(width))
        except Exception:
            pass

    # ---------------------------------------------------------------- data
    def reload(self):
        """(Re)build the character tree from the loaded catalog."""
        try:
            import character_variants as CV
            variants = list(CV.variants(only_verified=True))
        except Exception:
            variants = []
        self._variants = variants
        self._exported = self._scan_exported()
        if not variants:
            # distinguish "still loading" from "there is nothing to load":
            # a machine without the game must not loop an indexing message forever
            if self.main.game_root:
                self.title.setText("Indexing the game's look table…")
                self.subtitle.setText("Presets come from bin.psarc :: dc1/look2/characters.bin")
            else:
                self.title.setText("Game not found")
                self.subtitle.setText("Set the game folder with the Game Path button "
                                      "in the toolbar, then press Refresh.")
            return
        self._fill_tree()
        saved = self.main.cfg.get("variant_selected") or ""
        if saved:
            self.select_label(saved, apply=False, reveal=True)

    def _scan_exported(self):
        """Assembly names that already have a published GLB, in any layout.

        Three places can hold an export, and a character preset is published to
        whichever one the recipe uses: ``Output/Game/<job>/characters/<name>/``
        for a multi-archive selection, ``<job>/archives/<archive>/assets/GLB/
        models/<name>.glb`` for a selection inside one archive, and
        ``<job>/archives/<archive>/assets/Standard/<name>/<name>.glb`` for the
        interchange layout. Exports land in the project's ``source`` folder, not
        only in ``Output/Game`` — scanning the latter alone is why a finished
        export never showed a mark.
        """
        bases = [pathlib.Path(self.main.paths.get("output_game") or "")]
        try:
            import project_store as PS
            for entry in PS.list_projects(self.main.paths):
                bases.append(PS.folders(entry["path"])["source"])
        except Exception:
            pass
        found = set()
        for base in bases:
            if not base.is_dir():
                continue
            found |= {p.name for p in base.glob("*/characters/*") if p.is_dir()}
            for pattern in ("*/archives/*/assets/GLB/models/*.glb",
                            "*/archives/*/assets/Standard/*/*.glb"):
                found |= {p.stem for p in base.glob(pattern)}
        return found

    def _fill_tree(self):
        by_char = {}
        for v in self._variants:
            by_char.setdefault(v.character, []).append(v)
        self.tree.clear()

        def group_key(char):
            # Animals (horse, dog, cat, bird, sheep) are their own look table and
            # belong under the cast, not between "Ellie" and "Fedra".
            animal = any(getattr(v, "kind", "character") == "animal"
                         for v in by_char[char])
            return (animal, char.casefold())

        for char in sorted(by_char, key=group_key):
            items = by_char[char]
            top = QTreeWidgetItem([f"{char}  ({len(items)})"])
            top.setData(0, Qt.UserRole, {"char": char})
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            for v in sorted(items, key=lambda x: x.label.casefold()):
                exported = v.assembly in getattr(self, "_exported", set())
                child = QTreeWidgetItem([v.label])
                child.setData(0, Qt.UserRole, {"label": v.label})
                if exported:
                    child.setIcon(0, exported_icon())
                    child.setToolTip(0, f"{v.variant_id}\nassembly: {v.assembly}\n"
                                        f"{len(v.paks)} PAK\n\nExported — files are in the project.")
                else:
                    child.setToolTip(0, f"{v.variant_id}\nassembly: {v.assembly}\n"
                                        f"{len(v.paks)} PAK" + (f"\n{v.note}" if v.note else ""))
                top.addChild(child)
            self.tree.addTopLevelItem(top)
        self.tree.collapseAll()
        self._filter(self.search.text())
        # A rebuild after an export used to collapse everything and lose the
        # user's place. Re-open the character of the current outfit and keep it
        # on screen.
        if self._current is not None:
            self._reveal_in_tree(self._current, scroll=False)
        elif self._last_char:
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                if top.text(0).split("  (")[0] == self._last_char:
                    top.setExpanded(True)
                    break

    def _filter(self, text):
        needle = (text or "").strip().casefold()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            char_hit = needle in top.text(0).casefold()
            shown = 0
            for j in range(top.childCount()):
                child = top.child(j)
                hit = not needle or char_hit or needle in child.text(0).casefold()
                child.setHidden(not hit)
                shown += 1 if hit else 0
            top.setHidden(bool(needle) and not char_hit and shown == 0)
            if needle and (char_hit or shown):
                top.setExpanded(True)

    def _on_item(self, item):
        if item is None:
            return
        data = item.data(0, Qt.UserRole) or {}
        if data.get("label"):
            # reveal=False: clicking must not re-centre the list under the cursor
            self.select_label(data["label"], reveal=False)
        elif data.get("char") is not None:
            item.setExpanded(not item.isExpanded())

    def select_label(self, label, apply=True, reveal=False):
        try:
            import character_variants as CV
            v = CV.variant_by_label(label)
        except Exception:
            v = None
        if v is None:
            return
        self._current = v
        self._last_char = v.character
        self.btn_clear.setEnabled(True)
        if apply:
            self.main.apply_character_variant(label)
            self.main.cfg["character_filter"] = v.character
            try:
                self.main._fill_variant_combo()
            except Exception:
                pass
        if reveal:
            self._reveal_in_tree(v)
        self._show_variant(v)

    def _clear_selection(self):
        """Return the workspace to its empty state.

        A view action, not an archive action: the PAK checkboxes in Archives
        belong to the user's own selection and are left untouched. Choosing
        another outfit re-applies that outfit's PAKs anyway, so nothing here
        needs to touch them — and a clear button that silently unchecks game
        archives would be a trap.
        """
        self._current = None
        self._last_char = ""
        self.main.cfg.pop("variant_selected", None)
        try:
            self.main._save_timer.start()
        except Exception:
            pass
        self.tree.setCurrentIndex(QModelIndex())
        self.tree.clearSelection()
        self.title.setText("Pick a character")
        self.subtitle.setText("Selection cleared. The PAK checkboxes in Archives "
                              "are unchanged.")
        self.parts.clear()
        self.skeleton_label.setText("Skeleton: —")
        self.summary.setText("")
        self._clear_chips()
        self.placeholder.setText("No outfit selected.")
        self._show_preview(None)
        self.btn_export.setEnabled(False)
        self.btn_clear.setEnabled(False)

    def _reveal_in_tree(self, v, scroll=True):
        """Expand the character of this outfit; optionally scroll to it."""
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                child = top.child(j)
                if (child.data(0, Qt.UserRole) or {}).get("label") == v.label:
                    top.setExpanded(True)
                    if self.tree.currentItem() is child:
                        return
                    self.tree.setCurrentItem(child)
                    if scroll:
                        self.tree.scrollToItem(child, QTreeWidget.PositionAtCenter)
                    return

    # ------------------------------------------------------------ inspector
    def _show_variant(self, v):
        self.title.setText(v.label)
        self.btn_export.setEnabled(True)
        roles = {}
        for p in v.paks:
            roles.setdefault(p.role, []).append(p)
        self.subtitle.setText(
            f"{len(v.paks)} PAK · {len(roles)} part types · "
            + ", ".join(f"{ROLE_LABEL.get(r, r.title())} {len(v_)}" for r, v_ in sorted(roles.items())))
        self.parts.clear()
        for role, refs in sorted(roles.items(), key=lambda kv: (kv[0] != "head", kv[0])):
            for p in refs:
                stem = p.path.rsplit("/", 1)[-1]
                item = QTreeWidgetItem([ROLE_LABEL.get(role, role.title()), stem])
                self.parts.addTopLevelItem(item)
        skel = [p for p in v.paks if p.role == "skeleton"]
        self.skeleton_label.setText(
            "Skeleton: " + (", ".join(p.path.rsplit("/", 1)[-1] for p in skel) if skel else "—"))
        self._set_chips(v)
        self._load_export_report(v)

    def _clear_chips(self):
        """Remove the material chips now, not on the next event loop turn.

        ``deleteLater`` alone leaves the widgets parented and painted until the
        loop runs, so a cleared workspace still showed the previous outfit's
        chips for a frame (and in a screenshot for ever).
        """
        while self.chips.count():
            item = self.chips.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.chips.addStretch(1)

    def _set_chips(self, v):
        self._clear_chips()
        roles = {}
        for p in v.paks:
            roles[p.role] = roles.get(p.role, 0) + 1
        for role, n in sorted(roles.items()):
            chip = QLabel(f"{ROLE_LABEL.get(role, role.title())} {n}")
            chip.setObjectName("dataChip")
            self.chips.addWidget(chip)

    def _export_paths(self, v):
        """Newest assembly GLB of this outfit, or (None, None).

        Two layouts exist: a multi-archive selection is published under
        ``characters/<assembly>/``, while a selection that lives in one archive
        (Ellie — Default is all `common`) is published under
        ``archives/<archive>/assets/GLB/models/``. Looking only in the first
        place made a perfectly good export invisible in the preview.
        """
        bases = [pathlib.Path(self.main.paths.get("output_game") or "")]
        try:
            import project_store as PS
            for entry in PS.list_projects(self.main.paths):
                bases.append(PS.folders(entry["path"])["source"])
        except Exception:
            pass
        hits = []
        for base in bases:
            if not base.is_dir():
                continue
            hits += list(base.glob(f"*/characters/{v.assembly}/assets/GLB/models/{v.assembly}.glb"))
            hits += list(base.glob(f"*/archives/*/assets/GLB/models/{v.assembly}.glb"))
        if not hits:
            return None, None
        glb = max(hits, key=lambda p: p.stat().st_mtime)
        mats = glb.with_suffix(".materials.json")
        return glb, (mats if mats.is_file() else None)

    def _load_export_report(self, v):
        glb, mats = self._export_paths(v)
        self.materials.clear()
        problems = []
        if not glb:
            self.summary.setText(f"{len(v.paks)} PAK · no export yet")
            self.problems.setText("Export the outfit to see material health.")
            self.materials_hint.setVisible(True)
            self.placeholder.setText(
                f"No preview yet for {v.label}.\n\n"
                "Use Export — the preview appears here from the exported GLB.")
            self._show_preview(None)
            return
        size = glb.stat().st_size
        self.summary.setText(f"{len(v.paks)} PAK · exported {size / 2 ** 20:.0f} MB")
        rows = {}
        if mats:
            try:
                data = json.loads(mats.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            for m in data.get("meshes") or []:
                name = _pretty_material(m.get("material"))
                maps = m.get("maps") or {}
                layers = m.get("layers") or []
                params = {str(p.get("name")): p.get("values") for p in (m.get("params") or [])}
                entry = rows.setdefault(name, {"status": str(m.get("status") or ""),
                                               "maps": len(maps), "layers": len(layers),
                                               "alpha": bool(m.get("alpha")),
                                               "has_color": "BaseColor" in maps,
                                               "has_alpha": "Transparency" in maps,
                                               "constant": None})
                entry["maps"] = max(entry["maps"], len(maps))
                entry["layers"] = max(entry["layers"], len(layers))
                entry["has_color"] = entry["has_color"] or ("BaseColor" in maps)
                entry["has_alpha"] = entry["has_alpha"] or ("Transparency" in maps)
                if not entry["constant"] and params.get("g_baseColor01"):
                    entry["constant"] = params["g_baseColor01"]
                entry.setdefault("raw", m)
        for name in sorted(rows):
            e = rows[name]
            if e["alpha"] and not e["has_alpha"]:
                label = "no alpha"
            elif e["status"] == "unresolved" or (not e["has_color"] and not e["constant"]):
                label = "unresolved"
            elif not e["has_color"]:
                label = "constant"
            else:
                label = "ok"
            item = QTreeWidgetItem([name, label])
            if label == "ok":
                item.setForeground(1, Qt.GlobalColor.green)
            elif label == "constant":
                item.setForeground(1, Qt.GlobalColor.darkYellow)
            else:
                item.setForeground(1, Qt.GlobalColor.yellow)
                if label == "no alpha":
                    problems.append(f"{name} — alpha is used but no transparency map was found")
                elif e["constant"]:
                    rgb = ", ".join(f"{float(c):.2f}" for c in e["constant"][:3])
                    problems.append(f"{name} — colour from g_baseColor01 constant ({rgb}), "
                                    f"no colour map in the game")
                else:
                    problems.append(f"{name} — no colour map and no constant in the game data "
                                    f"(white is what the data says)")
            item.setToolTip(0, f"{e['maps']} maps · {e['layers']} layers"
                               + (" · alpha" if e["alpha"] else "")
                               + (f" · g_baseColor01 {e['constant'][:3]}" if e["constant"] else ""))
            self.materials.addTopLevelItem(item)
        if problems:
            self.problems.setText("\n".join(f"• {p}" for p in problems[:8]))
        elif rows:
            self.problems.setText("No problems found in the last export.")
        else:
            self.problems.setText("This export has no material report (geometry only).")
        self.materials_hint.setVisible(not self.materials.topLevelItemCount())
        self._material_rows = rows
        self._part_meshes = self._scan_part_meshes(glb)
        self._show_preview(glb)


    # ---------------------------------------------------------- interactivity

    def _dedupe_job(self, v):
        """Link the Standard copy to the export it duplicates.

        The Standard layout is written after the export worker already ran its
        dedupe, so without this pass every texture in Standard/ is a second
        physical copy of the same PNG.
        """
        try:
            import dedupe as DD
            glb, _mats = self._export_paths(v)
            if not glb:
                return
            job = glb.parents[5] if len(glb.parents) > 5 else glb.parent
            res = DD.hardlink_duplicates(job)
            if res.get("linked"):
                self.main.log_msg("INFO", f"Dedupe (standard): {res['linked']} file(s) linked, "
                                         f"{res['saved'] / 2 ** 20:.0f} MB saved")
        except Exception as ex:
            self.main.log_msg("WARNING", f"dedupe (standard) skipped: {type(ex).__name__}: {ex}")

    def _write_standard(self, v):
        """Flat interchange layout: one GLB, textures/, manifest.json.

        Model Replacer ships exactly this shape (glb + textures + manifest), and
        it is the easiest thing to hand to another tool or a person. The rich
        per-material folders stay where they are; this is a copy, not a move.
        Runs in a background Job: hundreds of copied and sha1-hashed PNGs froze
        the UI thread right after the export finished.
        """
        from jobs import Job, JobCancelled
        glb, _mats = self._export_paths(v)
        if not glb:
            return
        assets = glb.parent.parent.parent          # .../assets
        meta = {
            "glb": str(glb),
            "out": str(assets / "Standard" / v.assembly),
            "tex_root": str(assets / "GLB" / "Textures"),
            "outfit": v.label,
            "assembly": v.assembly,
            "skeleton": next((p.path.rsplit("/", 1)[-1] for p in v.paks
                              if p.role == "skeleton"), ""),
            "paks": [p.path for p in v.paks],
        }

        def work(progress=None, cancel=None, log=None):
            import hashlib
            import shutil
            if cancel():
                raise JobCancelled("standard layout cancelled")
            out = pathlib.Path(meta["out"])
            tex_out = out / "textures"
            tex_out.mkdir(parents=True, exist_ok=True)
            glb_p = pathlib.Path(meta["glb"])
            shutil.copy2(glb_p, out / glb_p.name)
            entries = []
            tex_root = pathlib.Path(meta["tex_root"])
            pngs = sorted(tex_root.rglob("*.png")) if tex_root.is_dir() else []
            for i, png in enumerate(pngs):
                rel = png.relative_to(tex_root)
                flat = "__".join(rel.parts).replace(" ", "_")
                target = tex_out / flat
                shutil.copy2(png, target)
                entries.append({"file": f"textures/{flat}",
                                "source": str(rel.parent).replace("\\", "/"),
                                "bytes": target.stat().st_size,
                                "sha1": hashlib.sha1(target.read_bytes()).hexdigest()[:16]})
                if progress and i % 16 == 0:
                    progress(i + 1, max(len(pngs), 1), "Copying textures")
            manifest = {
                "schema": "tloukit-standard-scene/1",
                "tool": "TLOUKIT",
                "outfit": meta["outfit"],
                "assembly": meta["assembly"],
                "glb": glb_p.name,
                "skeleton": meta["skeleton"],
                "paks": meta["paks"],
                "textures": entries,
                "note": ("Flat interchange copy. The GLB keeps its embedded materials; "
                         "textures/ is a plain PNG mirror with readable names."),
            }
            (out / "manifest.json").write_text(
                json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
            return {"result": {"out": str(out), "textures": len(entries)}}

        job = Job(work, label='standard scene copy')
        self.main._register_job(job, "standard_scene", "")

        def _done(res):
            if res.get("cancelled"):
                return
            err = (res.get("errors") or [None])[0]
            if err:
                self.main.log_msg("WARNING", f"standard layout: {err.splitlines()[0]}")
                return
            info = res.get("result") or {}
            self.main.log_msg("INFO", f"Standard scene: {info.get('out')} "
                                      f"({info.get('textures')} textures)")
            self._dedupe_job(v)

        job.signals.finished.connect(_done, Qt.QueuedConnection)
        job.start()

    def _scan_part_meshes(self, assembly_glb):
        """{part pak stem: [mesh names]} from the per-part GLBs beside the assembly."""
        out = {}
        folder = assembly_glb.parent.parent / "parts" / "LOD0"
        for part in sorted(folder.glob("*.glb")) if folder.is_dir() else []:
            try:
                import struct
                d = part.read_bytes()
                off = 12
                while off < len(d):
                    clen, ctype = struct.unpack_from("<II", d, off)
                    if ctype == 0x4E4F534A:
                        j = json.loads(d[off + 8:off + 8 + clen].decode("utf-8"))
                        out[part.stem] = [m.get("name") for m in j.get("meshes", []) if m.get("name")]
                        break
                    off += 8 + clen
            except Exception:
                continue
        return out

    def _filter_part(self, item, _column=0):
        if self._viewer is None:
            return
        pak = item.text(1)
        stem = pak[:-4] if pak.lower().endswith(".pak") else pak
        meshes = (getattr(self, "_part_meshes", {}) or {}).get(stem) or []
        self._viewer.set_filter(meshes)
        self.main.status.showMessage(
            f"Preview: {item.text(0)} only ({len(meshes)} mesh(es)) — 'Show all parts' to reset")

    def _show_all_parts(self):
        self.parts.clearSelection()
        if self._viewer is not None:
            self._viewer.set_filter(None)
        self.main.status.showMessage("Preview: whole outfit")

    def _material_details(self, item, _column=0):
        name = item.text(0)
        row = (getattr(self, "_material_rows", {}) or {}).get(name) or {}
        raw = row.get("raw") or {}
        lines = [f"Material: {raw.get('material', name)}",
                 f"Status: {row.get('status', '')}",
                 f"Mesh: {raw.get('mesh', '')}",
                 f"Alpha: {'yes' if row.get('alpha') else 'no'}",
                 "", "Maps:"]
        for role, path in (raw.get("maps") or {}).items():
            lines.append(f"  {role:12s} {path}")
        if not raw.get("maps"):
            lines.append("  (none — the material ships no texture maps)")
        layers = raw.get("layers") or []
        if layers:
            lines += ["", f"Layers ({len(layers)}):"]
            for layer in layers:
                lines.append(f"  {str(layer.get('role')):12s} {layer.get('slot')} -> {layer.get('png')}")
        params = raw.get("params") or []
        if params:
            lines += ["", "Shader parameters:"]
            for par in params[:12]:
                vals = par.get("values")
                lines.append(f"  {par.get('name')}: {vals}")
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Material — {name}")
        dlg.resize(760, 520)
        lay = QVBoxLayout(dlg)
        box = QTextEdit()
        box.setReadOnly(True)
        box.setObjectName("detailsPane")
        box.setPlainText("\n".join(lines))
        lay.addWidget(box)
        dlg.exec()

    def _mirror_progress(self, value):
        if not self._exporting:
            return
        self.progress.setVisible(True)
        try:
            lo, hi = self.main.progress.minimum(), self.main.progress.maximum()
        except Exception:
            lo, hi = 0, 100
        self.progress.setRange(lo, hi)
        self.progress.setValue(int(value))
        if hi == 0:
            self.progress.setFormat("working…")

    def _toggle_textures(self, on):
        if self._viewer is not None:
            self._viewer.set_textures(on)

    def _toggle_studio(self, on):
        if self._viewer is not None:
            self._viewer.set_studio(on)
        self.main.cfg["preview_studio"] = bool(on)
        try:
            self.main._save_timer.start()
        except Exception:
            pass

    def _toggle_bones(self, on):
        if self._viewer is not None:
            self._viewer.set_bones(on)

    def _reset_view(self):
        if self._viewer is not None:
            self._viewer.reset_view()

    def _show_preview(self, glb):
        if not glb:
            self.stack.setCurrentWidget(self.placeholder_box)
            return
        if self._viewer is None:
            try:
                from model_viewer import ModelViewer
            except Exception as ex:
                self.placeholder.setText(f"3D preview unavailable: {ex}")
                self.stack.setCurrentWidget(self.placeholder_box)
                return
            self._viewer = ModelViewer(self.preview_host)
            self.preview_layout.addWidget(self._viewer)
            # A new viewer starts on its own defaults; the checkboxes are the
            # truth, including the studio light the user turned on last time.
            self._viewer.set_textures(self.cb_textures.isChecked())
            self._viewer.set_studio(self.cb_studio.isChecked())
            self._viewer.set_bones(self.cb_bones.isChecked())
        self.stack.setCurrentWidget(self.preview_host)
        if self._viewer_loaded != str(glb):
            self._viewer_loaded = str(glb)
            self._viewer.load_glb(str(glb))

    # ---------------------------------------------------------------- export
    def _on_recipe_changed(self, *_args):
        """The combo shows the recipe name; its tooltip explains the output."""
        recipe = self._recipe()
        self.recipe.setToolTip(recipe[4] if len(recipe) > 4 else "")

    def _recipe(self):
        idx = max(0, self.recipe.currentIndex())
        return RECIPES[idx] if idx < len(RECIPES) else RECIPES[0]

    def _pak_jobs(self, v):
        """(archive_path, inner, label) for every PAK of the outfit.

        Uses Main's own resolver — the same one ``apply_character_variant`` uses,
        so kits, aliases and archive fallbacks behave identically here and in the
        Assets workspace.
        """
        try:
            import character_variants as CV
            resolve = self.main._variant_resolver()
        except Exception:
            return []
        jobs = []
        for archive_key, toc, _role in CV.paks_for(v.variant_id):
            try:
                arch, raw = resolve(archive_key, toc)
            except Exception:
                arch, raw = None, None
            if arch is None or raw is None:
                continue
            jobs.append((arch, raw, f"{pathlib.Path(arch).name} > {raw}"))
        return jobs

    def _export(self):
        v = self._current
        if v is None:
            return
        if getattr(self.main, "job", None) is not None:
            self.main.log_msg("WARNING", "Job already running.")
            return
        jobs = self._pak_jobs(v)
        if not jobs:
            self.main.log_msg("WARNING", "No PAK of this outfit is present in the scanned archives.")
            return
        idx = max(0, self.recipe.currentIndex())
        self.main.cfg["export_recipe"] = idx
        _name, scene_fmt, materials, lod, _note = self._recipe()
        # The export becomes a project (Mod Build): one folder with a known
        # layout, and the files land in <project>/source instead of a date
        # folder nobody can find later.
        project = None
        try:
            import project_store as PS
            project = PS.create(self.main.paths, "%s_%s" % (v.character, v.label),
                                character=v.character, outfit=v.label)
            self.main._export_context = {"character": v.character, "outfit": v.label,
                                         "recipe": _name, "project": str(project)}
        except Exception as ex:
            self.main.log_msg("WARNING", f"project: {type(ex).__name__}: {ex}")
        self._standard_pending = (idx == STANDARD_RECIPE)
        blender = ""
        if scene_fmt == "blend":
            try:
                import blender_check as BC
                blender = BC.find_blender(self.main.cfg.get("blender_path", "")) or ""
            except Exception:
                blender = ""
            if not blender:
                self.main.log_msg("WARNING", "Blender not found — the scene step will be skipped.")
        self.main.cfg["export_state"] = {"lod": lod, "materials": materials,
                                         "scene": scene_fmt,
                                         "texcap": (self.main.cfg.get("export_state") or {}).get("texcap", "")}
        try:
            import settings as S
            S.save_settings(self.main.cfg)
        except Exception:
            pass
        self._exporting = True
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.progress.setFormat("preparing…")
        self.main._run_export_assets(jobs, lod, blender_path=blender or None,
                                     materials=materials, scene_fmt=scene_fmt,
                                     out_root=(project / "source") if project else None)
        self._pending_refresh = True
        self._refresh_timer.start()

    def _poll_export(self):
        if not self._pending_refresh:
            self._refresh_timer.stop()
            return
        if getattr(self.main, "job", None) is None:
            self._pending_refresh = False
            self._exporting = False
            self.progress.setVisible(False)
            self._refresh_timer.stop()
            if getattr(self, "_standard_pending", False) and self._current is not None:
                self._standard_pending = False
                try:
                    # 2026-11-05: copying a full texture set (each PNG sha1-hashed
                    # for the manifest) froze the window right after the export;
                    # the whole standard layout now runs in a background Job
                    self._write_standard(self._current)
                except Exception as ex:
                    self.main.log_msg("WARNING", f"standard layout: {type(ex).__name__}: {ex}")
            self._exported = self._scan_exported()
            self._fill_tree()
            if self._current is not None:
                self._load_export_report(self._current)

    # ---------------------------------------------------------------- hooks
    def on_catalog_ready(self):
        self.reload()

    def on_workspace_shown(self):
        if self._current is not None:
            self._load_export_report(self._current)
        # The dot has to disappear when the exported files are deleted, and that
        # happens outside the app. Re-scan on every visit to the workspace.
        if self._variants:
            found = self._scan_exported()
            if found != self._exported:
                self._exported = found
                self._fill_tree()
