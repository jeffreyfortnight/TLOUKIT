"""Export Assets dialog: recipe first, details on demand.

The three independent controls (LOD / materials / scene) encoded one question —
"what do I want on disk?" — so they are replaced by a recipe picker. The old
controls stay under "Custom" for the rare case, and every value the job reads
(`lod_policy`, `materials`, `texture_cap`, `cmb_scene`) keeps its meaning.
"""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QRadioButton, QButtonGroup, QTextEdit, QFileDialog, QCheckBox,
                               QComboBox, QToolButton, QWidget)
from PySide6.QtCore import Qt
import pathlib

RECIPES = [
    ("Blender scene — .blend + textures + materials", "lod0", True, "blend"),
    ("Game-ready GLB — .glb + PNG textures", "lod0", True, "none"),
    ("All LODs — geometry only", "all", False, "none"),
    ("Custom — pick LOD, materials and scene myself", None, None, None),
]


def skeleton_hint(pak_name: str) -> str:
    """Human-readable candidate hint; final association still checks bone count."""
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
        super().__init__(parent)
        self.lang = "en"
        self.setWindowTitle("Export Assets")
        self.setMinimumWidth(560)
        self.lod_policy = "all"
        self.blender_path = ""
        # set_blender() runs right after construction; the fresh-install
        # default below uses whatever the parent already knows
        self.blender_found = bool(getattr(parent, "cfg", {}).get("blender_found", False))
        self._saved = dict(getattr(parent, "cfg", {}).get("export_state") or {})
        lv = QVBoxLayout(self)
        names = [label for _a, _i, label in pak_jobs]

        head = QHBoxLayout()
        head.addWidget(QLabel(f"PAK: {len(names)}"))
        self._list_toggle = QToolButton()
        self._list_toggle.setObjectName("activityToggle")
        self._list_toggle.setCheckable(True)
        self._list_toggle.setChecked(False)
        self._list_toggle.setArrowType(Qt.RightArrow)
        self._list_toggle.setToolTip("Show/hide the PAK list")
        self._list_toggle.clicked.connect(self._toggle_list)
        head.addWidget(self._list_toggle)
        head.addStretch(1)
        lv.addLayout(head)

        self._list_box = QTextEdit()
        self._list_box.setReadOnly(True)
        self._list_box.setMinimumHeight(120)
        self._list_box.setMaximumHeight(220)
        self._list_box.setText("\n".join(names) if names else "(nothing selected)")
        self._list_box.setVisible(False)
        lv.addWidget(self._list_box)

        lv.addWidget(QLabel("What do you want on disk?"))
        self.cmb_recipe = QComboBox()
        for title, _lod, _mats, _scene in RECIPES:
            self.cmb_recipe.addItem(title)
        self.cmb_recipe.currentIndexChanged.connect(self._recipe_changed)
        lv.addWidget(self.cmb_recipe)

        self._advanced = QWidget()
        av = QVBoxLayout(self._advanced)
        av.setContentsMargins(0, 4, 0, 0)
        av.setSpacing(4)
        av.addWidget(QLabel("LOD:"))
        self.g_lod = QButtonGroup(self)
        r_all = QRadioButton("All LODs (nothing lost)")
        r_lod0 = QRadioButton("LOD0 only")
        r_all.setChecked(True)
        self.g_lod.addButton(r_all, 0)
        self.g_lod.addButton(r_lod0, 1)
        av.addWidget(r_all)
        av.addWidget(r_lod0)
        self.cb_materials = QCheckBox("Materials for LOD0 (embed textures, highest quality)")
        self.cb_materials.setEnabled(False)
        self.cb_materials.setToolTip(
            "Builds glTF PBR materials for every LOD0 mesh:\n"
            "baseColor, metallicRoughness (G=roughness, B=metalness), normal,\n"
            "occlusion and alpha. Texture channels are re-packed from the game\n"
            "format (R=roughness, G=AO, B=metalness). PNG copies go beside the GLB.")
        self.cb_materials.setStyleSheet(
            "QCheckBox { color: #e5e8ec; spacing: 10px; padding: 5px 2px; }"
            "QCheckBox::indicator { width: 17px; height: 17px; border-radius: 4px;"
            " border: 2px solid #9aa4b0; background: #191b1e; }"
            "QCheckBox::indicator:checked { border: 2px solid #d7e0e9; background: #9eafc2; }")
        av.addWidget(self.cb_materials)
        self.cmb_scene = QComboBox()
        self.cmb_scene.addItem("Scene: off (GLB only)", "none")
        self.cmb_scene.addItem("Scene: .blend — game materials", "blend")
        self.cmb_scene.addItem("Scene: FBX — materials per slot", "fbx")
        self.cmb_scene.setToolTip(
            "Additionally build a Blender scene from the exported GLBs.\n"
            ".blend rebuilds every material as a node graph: sclera+iris on the\n"
            "computed UV with parallax, layer masks with per-family switches.\n"
            "FBX keeps the Principled inputs for other DCC tools.")
        self.cmb_scene.setStyleSheet(
            "QComboBox { background: #191b1e; color: #d9dee5; border: 1px solid #3a3e44;"
            " border-radius: 6px; padding: 6px 8px; }")
        av.addWidget(self.cmb_scene)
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
        av.addLayout(row_tex)
        self.cb_materials.toggled.connect(self.cb_texcap.setEnabled)
        r_all.toggled.connect(lambda on: setattr(self, "lod_policy",
                                                 "all" if on else self.lod_policy))
        r_lod0.toggled.connect(lambda on: setattr(self, "lod_policy",
                                                  "lod0" if on else "all"))
        r_lod0.toggled.connect(self.cb_materials.setEnabled)
        lv.addWidget(self._advanced)
        self._advanced.setVisible(False)

        self._hints_label = QLabel("Skeleton dependencies (resolved precisely in the job):")
        lv.addWidget(self._hints_label)
        self._hints = QTextEdit()
        self._hints.setReadOnly(True)
        self._hints.setMaximumHeight(84)
        self._hints.setText("\n".join(f"{n} -> {skeleton_hint(n)}" for n in names[:12])
                            + (f"\n… +{len(names) - 12}" if len(names) > 12 else ""))
        self._hints.setVisible(False)
        self._hints_label.setVisible(False)
        lv.addWidget(self._hints)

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
        self.btn_details = QToolButton()
        self.btn_details.setText("Details")
        self.btn_details.setCheckable(True)
        self.btn_details.setArrowType(Qt.RightArrow)
        self.btn_details.clicked.connect(self._toggle_details)
        row_b.addWidget(self.btn_details)
        row_b.addStretch(1)
        lv.addLayout(row_b)

        row = QHBoxLayout()
        b_ok = QPushButton("Start export")
        b_ok.setObjectName("primaryAction")
        b_ok.clicked.connect(self.accept)
        b_no = QPushButton("Cancel")
        b_no.clicked.connect(self.reject)
        row.addStretch(1)
        row.addWidget(b_ok)
        row.addWidget(b_no)
        lv.addLayout(row)

        self.apply_saved_state()

    # ------------------------------------------------------------------ state
    def _toggle_list(self, on):
        self._list_box.setVisible(bool(on))
        self._list_toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)

    def _toggle_details(self, on):
        self._hints.setVisible(bool(on))
        self._hints_label.setVisible(bool(on))
        self.btn_details.setArrowType(Qt.DownArrow if on else Qt.RightArrow)

    def _recipe_changed(self, index):
        lod, mats, scene = (RECIPES[index][1], RECIPES[index][2], RECIPES[index][3])
        custom = lod is None
        self._advanced.setVisible(custom)
        if custom:
            return
        btn = self.g_lod.button(0 if lod == "all" else 1)
        if btn:
            btn.setChecked(True)
        self.cb_materials.setChecked(bool(mats))
        idx = self.cmb_scene.findData(scene)
        if idx >= 0:
            self.cmb_scene.setCurrentIndex(idx)

    def _recipe_for(self, lod, mats, scene):
        for i, (_t, r_lod, r_mats, r_scene) in enumerate(RECIPES):
            if r_lod is None:
                continue
            if r_lod == lod and bool(r_mats) == bool(mats) and r_scene == scene:
                return i
        return len(RECIPES) - 1

    def set_blender(self, path: str):
        was = self.blender_found
        self.blender_path = path or ""
        self.blender_found = bool(path)
        self.lbl_blender.setText(
            f"Blender: {path} (import test will run)" if path
            else "Blender: not found — scene step will be skipped")
        if not self._saved and self.blender_found != was:
            # adjust the fresh-install default to the machine that actually runs
            scene = "blend" if self.blender_found else "none"
            self.cmb_recipe.setCurrentIndex(self._recipe_for("lod0", True, scene))
            self._recipe_changed(self.cmb_recipe.currentIndex())

    @property
    def materials(self) -> bool:
        return self.cb_materials.isEnabled() and self.cb_materials.isChecked()

    @property
    def texture_cap(self):
        if not self.materials:
            return None
        value = self.cb_texcap.currentData()
        return int(value) if value else None

    def apply_saved_state(self):
        st = self._saved or {}
        try:
            if st.get("lod") == "lod0" and hasattr(self, "g_lod"):
                btn = self.g_lod.button(1)
                if btn:
                    btn.setChecked(True)
            if st.get("materials") and hasattr(self, "cb_materials") and self.cb_materials.isEnabled():
                self.cb_materials.setChecked(True)
            if st.get("texcap") and hasattr(self, "cb_texcap"):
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
        # Preselect the recipe that matches the remembered choices (Blender scene
        # on a fresh install), and only fall back to Custom when nothing matches.
        try:
            scene = self.cmb_scene.currentData() or "none"
            lod = "lod0" if self.lod_policy == "lod0" else "all"
            mats = bool(self.materials)
            if not st:
                # 2026-11-05 (review): on a machine without Blender the fresh
                # default must not be the one recipe that silently skips its
                # scene step — pick the game-ready GLB instead
                scene, lod, mats = ("blend" if self.blender_found else "none"), "lod0", True
            self.cmb_recipe.setCurrentIndex(self._recipe_for(lod, mats, scene))
            self._recipe_changed(self.cmb_recipe.currentIndex())
        except Exception:
            pass

    def export_state(self):
        try:
            scene = self.cmb_scene.currentData() if hasattr(self, "cmb_scene") else "none"
        except Exception:
            scene = "none"
        return {"lod": "lod0" if getattr(self, "lod_policy", "all") == "lod0" else "all",
                "materials": bool(self.materials),
                "texcap": self.cb_texcap.currentData() if hasattr(self, "cb_texcap") else "",
                "scene": scene or "none"}

    def pick_blender(self):
        p, _ = QFileDialog.getOpenFileName(self, "blender.exe", "", "Blender (blender.exe)")
        if p:
            self.set_blender(p)
