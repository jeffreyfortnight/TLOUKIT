"""Export Assets dialog: real counts, LOD policy, skeleton hints, Blender status.
No fake progress. Precise capability gates run in the job; skipped files get reasons.
"""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QRadioButton, QButtonGroup, QTextEdit, QFileDialog, QCheckBox,
                               QComboBox, QToolButton)
from PySide6.QtCore import Qt
import pathlib


def skeleton_hint(pak_name: str) -> str:
    """Human-readable candidate hint; final association still checks bone count."""
    # Labels may look like "<archive> > <inner path>"; hint on the PAK itself.
    leaf = str(pak_name).split(">")[-1].strip().replace("\\", "/").rsplit("/", 1)[-1]
    stem = pathlib.Path(leaf).stem
    if stem.startswith("joel-"):
        return f"{stem}-skel.pak if present; otherwise joel-skel.pak (verified 893-bone fallback)"
    family = stem.split("-", 1)[0]
    if "-" in stem:
        return (f"{stem}-skel.pak if present; otherwise {family}-skel.pak from the same "
                "archive (or indexed game archives for mod PAKs) when bone count matches")
    return f"{stem}-skel.pak in the same archive (bone count must match)"


class ExportDialog(QDialog):
    def __init__(self, parent, pak_jobs, lang="en", assembly_notes=None):
        """pak_jobs: [(archive_path_or_None, inner_or_None, label)] resolved selection.

        assembly_notes: precomputed human-readable warnings about known character
        assemblies that the selection only partially covers (missing components).
        """
        super().__init__(parent)
        self.lang = "en"  # English-only UI
        self.setWindowTitle("Export Assets")
        self.setMinimumWidth(520)
        # Windows dark QSS themes can leave native radio indicators almost
        # indistinguishable from the dialog background. Style indicator states
        # explicitly so the currently selected LOD policy is obvious.
        self.setStyleSheet("""
            QRadioButton { color: #e5e8ec; spacing: 10px; padding: 5px 2px; }
            QRadioButton::indicator {
                width: 17px; height: 17px; border-radius: 9px;
                border: 2px solid #9aa4b0; background: #191b1e;
            }
            QRadioButton::indicator:unchecked:hover {
                border-color: #e0e5eb; background: #2d3238;
            }
            QRadioButton::indicator:checked {
                border: 2px solid #d7e0e9; background: #9eafc2;
            }
            QRadioButton:focus { color: #ffffff; }
            QLabel { color: #d2d7de; }
            QTextEdit { background: #191b1e; color: #d9dee5; border: 1px solid #3a3e44; }
            QToolButton#activityToggle { border: 1px solid #3a3e44; border-radius: 4px;
                                         padding: 1px 5px; color: #d9dee5; }
        """)
        self.lod_policy = "all"
        self.blender_path = ""
        self._saved = dict(getattr(parent, "cfg", {}).get("export_state") or {})
        lv = QVBoxLayout(self)
        names = [label for _a, _i, label in pak_jobs]
        # 2026-10-27 (owner request): same square arrow button as the log panel,
        # placed right under the PAK count.
        head = QHBoxLayout()
        head.addWidget(QLabel(f"PAK: {len(names)}"))
        self._list_toggle = QToolButton()
        self._list_toggle.setObjectName("activityToggle")
        self._list_toggle.setCheckable(True)
        self._list_toggle.setChecked(True)
        self._list_toggle.setArrowType(Qt.DownArrow)
        self._list_toggle.setToolTip("Show/hide the PAK list")
        self._list_toggle.clicked.connect(lambda on: self._list_box.setVisible(on))
        head.addWidget(self._list_toggle)
        head.addStretch(1)
        lv.addLayout(head)
        # 2026-10-27 (owner request): the list was three lines tall and could not
        # be hidden. It is now a real list panel with a collapse toggle.
        self._list_box = QTextEdit()
        self._list_box.setReadOnly(True)
        self._list_box.setMinimumHeight(240)
        self._list_box.setMaximumHeight(360)
        self._list_box.setText("\n".join(names) if names else "(nothing selected)")
        lv.addWidget(self._list_box)
        lv.addWidget(QLabel("LOD:"))
        self.g_lod = QButtonGroup(self)
        r_all = QRadioButton("All LODs (recommended, nothing lost)")
        r_lod0 = QRadioButton("LOD0 only (explicit choice)")
        r_all.setChecked(True)
        self.g_lod.addButton(r_all, 0); self.g_lod.addButton(r_lod0, 1)
        lv.addWidget(r_all); lv.addWidget(r_lod0)
        # 2026-10-25 agent3: materials option (user-facing "All materials for
        # selected pak's"). Only meaningful for LOD0 exports: lower LODs have
        # no verified material mapping and the user asked for LOD0 only.
        self.cb_materials = QCheckBox("All materials for selected PAKs "
                                      "(embed textures, highest quality)")
        self.cb_materials.setEnabled(False)
        self.cb_materials.setToolTip(
            "Builds Principled-BSDF (glTF PBR) materials for every LOD0 mesh:\n"
            "baseColor, metallicRoughness (G=roughness, B=metalness), normal,\n"
            "occlusion and alpha. Texture channels are re-packed from the game\n"
            "format (R=roughness, G=AO, B=metalness). PNG copies are written to\n"
            "Textures/ beside the GLB.")
        self.cb_materials.setStyleSheet(
            "QCheckBox { color: #e5e8ec; spacing: 10px; padding: 5px 2px; }"
            "QCheckBox::indicator { width: 17px; height: 17px; border-radius: 4px;"
            " border: 2px solid #9aa4b0; background: #191b1e; }"
            "QCheckBox::indicator:checked { border: 2px solid #d7e0e9; background: #9eafc2; }")
        lv.addWidget(self.cb_materials)
        # 2026-10-27 (owner request): the scene export used to be unreachable
        # from the UI. A scene carries the materials that glTF cannot express
        # (eye on a computed UV with parallax, layer masks with switches).
        self.cmb_scene = QComboBox()
        self.cmb_scene.addItem("Scene: off (GLB only)", "none")
        self.cmb_scene.addItem("Scene: .blend — game materials (recommended)", "blend")
        self.cmb_scene.addItem("Scene: FBX — materials per slot", "fbx")
        self.cmb_scene.setToolTip(
            "Additionally build a Blender scene from the exported GLBs.\n"
            ".blend rebuilds every material as a node graph: sclera+iris on the\n"
            "computed UV with parallax, layer masks with per-family switches.\n"
            "FBX keeps the Principled inputs (base colour, normal, roughness,\n"
            "alpha) for other DCC tools; layered graphs stay .blend-only.")
        self.cmb_scene.setStyleSheet(
            "QComboBox { background: #191b1e; color: #d9dee5; border: 1px solid #3a3e44;"
            " border-radius: 6px; padding: 6px 8px; }")
        lv.addWidget(self.cmb_scene)
        row_tex = QHBoxLayout()
        row_tex.addWidget(QLabel("Texture resolution:"))
        self.cb_texcap = QComboBox()
        self.cb_texcap.addItem("Maximum available (game original)", None)
        self.cb_texcap.addItem("Up to 4096", 4096)
        self.cb_texcap.addItem("Up to 2048", 2048)
        self.cb_texcap.addItem("Up to 1024", 1024)
        self.cb_texcap.addItem("Up to 512", 512)
        self.cb_texcap.setEnabled(False)
        self.cb_texcap.setToolTip(
            "Default is the largest copy shipped in the game (texturedict3 master).\n"
            "A cap downscales only when the chosen texture is larger; the manifest\n"
            "records the requested cap, the chosen size and the source.")
        self.cb_texcap.setStyleSheet(
            "QComboBox { background: #191b1e; color: #d9dee5; border: 1px solid #3a3e44;"
            " padding: 3px 6px; }"
            "QComboBox QAbstractItemView { background: #191b1e; color: #d9dee5;"
            " selection-background-color: #3a4a5c; selection-color: #ffffff;"
            " border: 1px solid #3a3e44; }")
        row_tex.addWidget(self.cb_texcap, 1)
        lv.addLayout(row_tex)
        self.cb_materials.toggled.connect(self.cb_texcap.setEnabled)
        r_all.toggled.connect(lambda on: setattr(self, "lod_policy", "all" if on else self.lod_policy))
        r_lod0.toggled.connect(lambda on: setattr(self, "lod_policy", "lod0" if on else "all"))
        r_lod0.toggled.connect(self.cb_materials.setEnabled)
        self.apply_saved_state()
        lv.addWidget(QLabel("Skeleton dependencies (resolved precisely in the job):"))
        hints = QTextEdit()
        hints.setReadOnly(True)
        hints.setMaximumHeight(90)
        hints.setText("\n".join(f"{n} -> {skeleton_hint(n)}" for n in names[:12])
                      + (f"\n… +{len(names) - 12}" if len(names) > 12 else ""))
        lv.addWidget(hints)
        if assembly_notes:
            warn = QLabel("\n".join(assembly_notes))
            warn.setWordWrap(True)
            warn.setStyleSheet("QLabel { color: #e8b96a; }")
            lv.addWidget(warn)
        self.lbl_blender = QLabel()
        lv.addWidget(self.lbl_blender)
        row_b = QHBoxLayout()
        b_find = QPushButton("Blender…")
        b_find.clicked.connect(self.pick_blender)
        row_b.addWidget(b_find)
        lv.addLayout(row_b)
        note = QLabel("Geometry/UV and verified skin weights are exported for supported layouts. "
                      "Some PAKs can be skipped because their geometry/skin descriptor is unsupported, "
                      "even when a skeleton exists.")
        note.setWordWrap(True)
        lv.addWidget(note)
        row = QHBoxLayout()
        b_ok = QPushButton("Start export")
        b_ok.clicked.connect(self.accept)
        b_no = QPushButton("Cancel")
        b_no.clicked.connect(self.reject)
        row.addWidget(b_ok); row.addWidget(b_no)
        lv.addLayout(row)

    def set_blender(self, path: str):
        self.blender_path = path or ""
        self.lbl_blender.setText(
            f"Blender: {path} (import test will run)" if path
            else "Blender: not found (import test will be SKIPPED)")

    @property
    def materials(self) -> bool:
        """2026-10-25 agent3: True only when LOD0 + the materials box is checked."""
        return self.cb_materials.isEnabled() and self.cb_materials.isChecked()

    @property
    def texture_cap(self):
        """Maximum texture side in pixels, or None for the game's maximum."""
        if not self.materials:
            return None
        value = self.cb_texcap.currentData()
        return int(value) if value else None

    def apply_saved_state(self):
        """Re-apply the last choices (LOD, materials, cap, scene) to the widgets."""
        st = self._saved or {}
        try:
            if st.get("lod") == "lod0" and hasattr(self, "g_lod"):
                btn = self.g_lod.button(1)
                if btn:
                    btn.setChecked(True)
            if st.get("materials") and hasattr(self, "cb_materials") and self.cb_materials.isEnabled():
                self.cb_materials.setChecked(True)
            if st.get("texcap") and hasattr(self, "cb_texcap"):
                # 2026-10-30 (review): saved texcap is an int (currentData);
                # findData(str(...)) never matched it, so the cap was silently
                # reset to "Maximum available" on every reopen.
                try:
                    idx = self.cb_texcap.findData(int(st["texcap"]))
                except (TypeError, ValueError):
                    idx = -1
                if idx >= 0:
                    self.cb_texcap.setCurrentIndex(idx)
            if st.get("scene") and hasattr(self, "cmb_scene"):
                idx = self.cmb_scene.findData(st["scene"])
                if idx >= 0:
                    self.cmb_scene.setCurrentIndex(idx)
        except Exception:
            pass

    def export_state(self):
        """Current choices, persisted by the caller for the next dialog."""
        try:
            scene = self.cmb_scene.currentData() if hasattr(self, "cmb_scene") else "none"
        except Exception:
            scene = "none"
        return {"lod": "lod0" if getattr(self, "lod_policy", "all") == "lod0" else "all",
                "materials": bool(self.materials),
                "texcap": self.cb_texcap.currentData() if hasattr(self, "cb_texcap") else "",
                "scene": scene or "none"}

    def pick_blender(self):
        p, _ = QFileDialog.getOpenFileName(self, "blender.exe", "", "blender (blender.exe)")
        if p:
            self.set_blender(p)
