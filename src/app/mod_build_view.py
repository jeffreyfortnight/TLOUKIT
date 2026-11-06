"""Mod Build: projects, built mods, and the texture editor.

Left  — projects (source export, Blender imports, textures, build) and the
        mods the game actually loads. A project is a folder with a manifest;
        everything that belongs to one mod idea sits inside it.
Middle— the file list of the selected project (the import panel), or the
        texture slots of the selected pak material.
Right — one slot in detail (preview, extract, replace) and the build box.

Editing a finished mod never touches its geometry: only the texture payload of
the chosen slot is rewritten, the pak keeps every other byte, and the result is
written atomically. Nothing is saved until "Save mod…" is pressed.
"""
import json
import pathlib
import re
import shutil
import time

from PySide6.QtCore import QFileSystemWatcher, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu,
    QProgressBar, QPushButton, QScrollArea, QSplitter, QStackedWidget,
    QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget)

from outfits_view import _read_glb_json

_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')

# glTF material slots we can show and extract, in reading order
_GLTF_MAPS = (
    ("baseColorTexture", "Base colour"),
    ("metallicRoughnessTexture", "Metallic / roughness"),
    ("normalTexture", "Normal"),
    ("occlusionTexture", "Occlusion"),
    ("emissiveTexture", "Emissive"),
)


def _safe_name(text, fallback="texture"):
    """A file name Windows accepts: no <>:"/\\|?*, no trailing dots/spaces."""
    name = _BAD_NAME.sub("_", str(text or "")).strip(" .")
    return name[:110] or fallback


def _build_mod_job(glb, out, slot_plan=None, lods=False, white=True,
                   textures=None, neutralise=False,
                   progress=None, cancel=None, log=None):
    """Job worker: no Qt widgets or mutable UI state are touched here.

    2026-11-06 (owner report: "Hide the pak's other submeshes breaks mods"):
    the blanket hide switch is gone. It zeroed EVERY submesh the export did not
    cover, which is right for a hair-only replacement and silently wrong for
    everything else, so the mod appeared empty in game. Hiding stays possible
    as a deliberate, per-submesh choice in the Materials dialog.
    """
    import game_locator as GL
    from game_mod import build_mod
    root, _detail = GL.detect_root("")
    return build_mod(
        glb, out, root,
        log=(lambda message: log("INFO", message)) if log else (lambda _message: None),
        slot_plan=slot_plan, lods=lods, hide_unreplaced=False,
        vertex_colour="white" if white else "nearest",
        textures=textures, neutralise=neutralise,
        progress=progress, cancel=cancel)


def _short_material(name, deep=False):
    """'objects/characters/ellie/arms:default,<guid>,fx' -> 'ellie/arms:default'."""
    head = str(name).split(",")[0]
    path, _, variant = head.partition(":")
    parts = [part for part in path.split("/") if part]
    take = 2 if deep else 1
    short = "/".join(parts[-take:]) or head
    return short + (":" + variant if variant else "")


def _qimage(rgba):
    """numpy RGBA -> QImage copy (the array may be a view of a decoded mip)."""
    height, width = rgba.shape[:2]
    return QImage(rgba.tobytes(), width, height, 4 * width,
                  QImage.Format_RGBA8888).copy()


def _kind_of(row):
    """A coarse group for the slot filter, from the material's own naming."""
    label = str(row.get("label") or "").casefold()
    role = row.get("role")
    if role == "color" or label.startswith("colour"):
        return "colour"
    if role == "normal" or "relief" in label or "normal" in label:
        return "normal"
    if label.startswith("layer"):
        return "layers"
    if "occlusion" in label or "roughness" in label or "tangent" in label:
        return "surface"
    return "other"


def _read_glb(path):
    """(json document, BIN chunk) of a GLB — images live in the BIN chunk."""
    import struct
    data = pathlib.Path(path).read_bytes()
    if len(data) < 12 or data[:4] != b"glTF":
        raise ValueError("not a GLB")
    off = 12
    doc, blob = {}, b""
    while off + 8 <= len(data):
        length, kind = struct.unpack_from("<II", data, off)
        body = data[off + 8:off + 8 + length]
        if kind == 0x4E4F534A:
            doc = json.loads(body.decode("utf-8"))
        elif kind == 0x004E4942:
            blob = body
        off += 8 + length
    return doc, blob


def _glb_map_bytes(doc, blob, image_index):
    """The encoded bytes of one glTF image (PNG or JPEG)."""
    image = (doc.get("images") or [])[image_index]
    view = (doc.get("bufferViews") or [])[image["bufferView"]]
    start = int(view.get("byteOffset", 0))
    return blob[start:start + int(view["byteLength"])], image.get("mimeType", "image/png")


def _pil_qimage(image):
    """PIL image -> QImage copy (RGBA, the decoder's own layout)."""
    image = image.convert("RGBA")
    data = image.tobytes()
    return QImage(data, image.width, image.height, 4 * image.width,
                  QImage.Format_RGBA8888).copy()


def _bold(item):
    font = item.font(0)
    font.setBold(True)
    item.setFont(0, font)


def _size(path):
    try:
        return _size_bytes(path.stat().st_size)
    except OSError:
        return ""


def _size_bytes(size):
    if size >= 2 ** 30:
        return "%.2f GB" % (size / 2 ** 30)
    if size >= 2 ** 20:
        return "%.1f MB" % (size / 2 ** 20)
    return "%d KB" % max(1, size // 1024)


def _when(path):
    try:
        return time.strftime("%d.%m %H:%M", time.localtime(path.stat().st_mtime))
    except OSError:
        return ""


def time_now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def plan_multi_targets(targets, materials, role_pngs, blank_layers=True,
                       overrides=None):
    """Fan one role->PNG set out over every target; honest per-target misses.

    `targets`: [(pak_name, submesh)]; `materials`: {plan key: {"material": name,
    "rows": pak_texture report rows}}; `role_pngs`: {role: png or None}.
    `blank_layers`: also blank the editable layer slots (mud, dust, stitching,
    panels). Without it the new geometry keeps the OLD part's details painted
    on it — the single-target dialog did this and the multi-target one did not
    (2026-11-06 owner report: materials on 17 submeshes still looked original).
    `overrides`: {target key: {"roles": {role: png or ""}, "blank": bool}} —
    what THIS submesh gets instead of the common set ("" means do not apply).
    Every unpredictable case has a place here: one submesh with its own colour,
    one that keeps its game textures, one whose layers must stay untouched.

    Returns (keyed_plan, lines):
      keyed_plan = {"targets": {"pak|sub": {"replace": {fetch: png},
                                           "neutralise": [fetch]}}} —
      a role lands on a target only when its material has a matching slot AND
      the slot is not shared with a material outside the target set (writing a
      shared slot repaints that other material too — that is a miss, named).
      `lines`: per-target human summary, including every miss with a reason.
    """
    import pak_texture as PT

    def _short(name):
        # material names carry a ",<guid>,<shader>" tail; the shared_with
        # entries are already comma-stripped — compare the same way
        return str(name or "").split(",")[0]

    overrides = overrides or {}
    target_materials = {_short((info or {}).get("material"))
                        for info in materials.values()}
    keyed_plan = {"targets": {}}
    lines = []
    for pak_name, submesh in targets:
        key = "%s|%s" % (str(pak_name).casefold(), int(submesh))
        info = materials.get(key) or {}
        rows = info.get("rows") or []
        own = overrides.get(key) or {}
        roles_here = dict(role_pngs)
        for role, png in (own.get("roles") or {}).items():
            roles_here[role] = png
        blank_here = (blank_layers if own.get("blank") is None
                      else bool(own.get("blank")))
        label = "%s · sub %d (%s)" % (
            pathlib.Path(str(pak_name)).name, int(submesh),
            _short(info.get("material"))[:36])
        replace, notes = {}, []
        for role, png in roles_here.items():
            if not png:
                continue
            row = PT.resolve_slot(rows, role)
            if row is None:
                notes.append("%s: no matching slot" % role)
                continue
            sharers = {_short(s) for s in (row.get("shared_with") or [])}
            outside = sharers - target_materials
            if outside:
                notes.append("%s: slot shared with %s — skipped (would repaint "
                             "them too)" % (role, ", ".join(sorted(outside)[:2])))
                continue
            replace[row["fetch"]] = png
        blank = []
        if blank_here:
            blank = [r["fetch"] for r in rows
                     if r.get("editable") and r.get("recommend") == "neutralise"]
        entry = {}
        if replace:
            entry["replace"] = replace
        if blank:
            entry["neutralise"] = blank
        if entry:
            keyed_plan["targets"][key] = entry
        parts = []
        if own and (replace or blank):
            parts.append("own maps")
        if replace:
            parts.append("%d map(s)" % len(replace))
        if blank:
            parts.append("%d layer(s) blanked" % len(blank))
        if parts:
            summary = ", ".join(parts)
        elif own:
            # An own choice that leaves the submesh alone is a decision, not a
            # failure: say so instead of the red "nothing applied".
            summary = "keeps the game's textures (own choice)"
        else:
            summary = "nothing applied"
        lines.append("%s -> %s%s" % (
            label, summary, ("; " + "; ".join(notes)) if notes else ""))
    return keyed_plan, lines


class MultiTargetsDialog(QDialog):
    """Materials for every target in one pass.

    Roles (color/normal/ao) map to the export's PNGs; each target takes a map
    only where its material has a matching slot, and slots shared with
    materials outside the target set are named as misses instead of silently
    repainting them.
    """

    def __init__(self, main, src, targets, materials, roles, parent=None):
        super().__init__(parent or main)
        self.setWindowTitle("Materials for %d target(s)" % len(targets))
        self.resize(860, 560)
        self._src = src
        self._targets = targets
        self._materials = materials
        self._role_pngs = dict(roles)      # role -> png (the suggestions)
        self._role_paths = {}              # role -> user-browsed png
        self._skips = []
        # {target key: {"roles": {role: png or ""}, "blank": bool}} — see
        # _TargetMapsDialog and plan_multi_targets.
        self._overrides = {}

        root = QVBoxLayout(self)
        head = QLabel("%d target(s) will receive the maps below. A map lands "
                      "only where the target's material has a matching slot."
                      % len(targets))
        head.setWordWrap(True)
        root.addWidget(head)

        roles_box = QGroupBox("Maps (from the export; Browse to override)")
        roles_layout = QVBoxLayout(roles_box)
        self._role_combos = {}
        for role in sorted(self._role_pngs):
            row = QHBoxLayout()
            row.addWidget(QLabel(role))
            combo = QComboBox()
            png = self._role_pngs.get(role) or ""
            combo.addItem(png, userData=png)
            combo.addItem("(do not apply)", userData="")
            row.addWidget(combo, 1)
            browse = QPushButton("Browse…")
            browse.clicked.connect(lambda _=False, r=role, c=combo: self._browse_role(r, c))
            row.addWidget(browse)
            self._role_combos[role] = combo
            roles_layout.addLayout(row)
        # 2026-11-06 (owner report: "materials on 17 submeshes still look like the
        # original"): the single-target dialog blanked the old part's layer maps,
        # the multi-target one did not. It is one switch, on by default.
        self._blank_layers = True
        self.chk_blank = QCheckBox("Blank the old part's layer maps")
        self.chk_blank.setToolTip(
            "Layer slots (mud, dust, snow, blood, stitching, fabric blend) are "
            "drawn in the ORIGINAL mesh's UV space. Left alone they paint the "
            "old part's details onto the new geometry. Slots shared with a "
            "material outside this target list are never touched.")
        self.chk_blank.setChecked(True)
        self.chk_blank.toggled.connect(self._on_blank_toggled)
        roles_layout.addWidget(self.chk_blank)
        root.addWidget(roles_box)

        root.addWidget(QLabel("Targets:"))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Target", "Material", "Status"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        # The submesh number is what the owner picks by; it must never be the
        # part that gets ellipsised (17 targets all start "ellie-hair-cloth.pak").
        target_hdr = self.tree.header()
        target_hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        target_hdr.setSectionResizeMode(1, QHeaderView.Interactive)
        target_hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        self.tree.setColumnWidth(1, 190)
        self.tree.itemSelectionChanged.connect(self._on_target_selected)
        root.addWidget(self.tree, 1)

        own_row = QHBoxLayout()
        # One switch for the rare case: this submesh gets different maps, or keeps
        # its game textures, or keeps its layer maps. Kept off the main form so
        # the common "one set for everything" stays three rows long.
        self.btn_own = QPushButton("Own maps for this submesh…")
        self.btn_own.setToolTip(
            "Give the selected submesh its own colour/normal, or let it keep\n"
            "the game's textures, or keep its layer maps. Everything else\n"
            "keeps using the set above.")
        self.btn_own.clicked.connect(self._edit_own)
        own_row.addWidget(self.btn_own)
        self.lbl_own = QLabel("")
        self.lbl_own.setObjectName("hint")
        own_row.addWidget(self.lbl_own, 1)
        root.addLayout(own_row)

        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        build = QPushButton("Build mod with this plan")
        build.setObjectName("primaryAction")
        build.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(build)
        root.addLayout(buttons)

        self._refresh()
        if self.tree.topLevelItemCount() == 0:
            self.summary.setText("No target could be planned — see the log.")

    def _browse_role(self, role, combo):
        start = str(combo.currentData() or "") or str(self._role_pngs.get(role) or "")
        path, _ = QFileDialog.getOpenFileName(self, "Map for %s" % role, start,
                                              "Images (*.png *.tga *.jpg *.jpeg *.bmp)")
        if not path:
            return
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(path, userData=path)
        combo.addItem("(do not apply)", userData="")
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
        self._refresh()

    def _role_pngs_now(self):
        return {role: str(combo.currentData() or "")
                for role, combo in self._role_combos.items()}

    # ------------------------------------------------------------ own maps
    def _selected_key(self):
        items = self.tree.selectedItems()
        if len(items) != 1:
            return None
        key = items[0].data(0, Qt.UserRole)
        return str(key) if key else None

    def _on_target_selected(self):
        key = self._selected_key()
        self.btn_own.setEnabled(bool(key))
        own = self._overrides.get(key) or {}
        roles = own.get("roles") or {}
        if not key:
            self.lbl_own.setText("select one submesh to give it its own maps")
        elif roles or own.get("blank") is not None:
            names = ", ".join(sorted(r for r, p in roles.items() if p)) or "nothing"
            self.lbl_own.setText("own maps: %s" % names)
        else:
            self.lbl_own.setText("this submesh uses the set above")

    def _edit_own(self):
        key = self._selected_key()
        if not key:
            return
        dialog = _TargetMapsDialog(self, key, self._role_pngs, self._overrides.get(key),
                                   self._blank_layers)
        if dialog.exec() != QDialog.Accepted:
            return
        own = dialog.result_override()
        if own is None:
            self._overrides.pop(key, None)
        else:
            self._overrides[key] = own
        self._refresh()
        self._on_target_selected()

    def _on_blank_toggled(self, on):
        self._blank_layers = bool(on)
        self._refresh()

    def _refresh(self):
        plan, lines = plan_multi_targets(
            self._targets, self._materials, self._role_pngs_now(),
            blank_layers=self._blank_layers, overrides=self._overrides)
        current = self._selected_key()
        self.tree.clear()
        for pak_name, submesh in self._targets:
            key = "%s|%s" % (str(pak_name).casefold(), int(submesh))
            info = self._materials.get(key) or {}
            line = next((l for l in lines if l.startswith(
                "%s · sub %d " % (pathlib.Path(str(pak_name)).name, int(submesh)))), "")
            status = line.split(" -> ", 1)[1] if " -> " in line else "?"
            item = QTreeWidgetItem([
                "%s · sub %d" % (pathlib.Path(str(pak_name)).name, int(submesh)),
                (info.get("material") or "?")[:44], status])
            item.setData(0, Qt.UserRole, key)
            if "nothing applied" in status:
                for col in (0, 1, 2):
                    item.setForeground(col, QColor(200, 90, 90))
            self.tree.addTopLevelItem(item)
            if key == current:
                item.setSelected(True)
        misses = [l for l in lines if "no matching slot" in l or "skipped" in l]
        extra = ("\n" + "\n".join(misses[:4])) if misses else ""
        blanked = sum(len((entry.get("neutralise") or []))
                      for entry in plan["targets"].values())
        self.summary.setText("%d target(s) planned, %d layer slot(s) blanked; "
                             "%d with a miss%s" %
                             (len(plan["targets"]), blanked, len(misses), extra))
        self._plan, self._lines = plan, lines
        self._on_target_selected()

    def plan(self):
        return self._plan

    def plan_lines(self):
        return self._lines


class _TargetMapsDialog(QDialog):
    """Own maps for one submesh — the rare case, kept out of the main form.

    Covers every unpredictable target: a submesh with its own colour, one that
    keeps the game's textures ("do not apply here"), one whose layer maps must
    stay untouched (blank off). "same as all targets" is the default for each
    role, so opening and accepting this dialog changes nothing.
    """

    SAME = "same as all targets"
    NONE = "(do not apply here)"
    BROWSE = "Choose a file…"

    def __init__(self, parent, key, role_pngs, current, default_blank):
        super().__init__(parent)
        pak, _sep, sub = str(key).partition("|")
        self.setWindowTitle("Own maps for %s · sub %s"
                            % (pathlib.Path(pak).name, sub))
        self._default_pngs = dict(role_pngs)
        self._default_blank = bool(default_blank)
        own = current or {}
        roles = own.get("roles") or {}
        self.resize(560, 300)

        root = QVBoxLayout(self)
        head = QLabel("Only this submesh uses the choices below.")
        head.setWordWrap(True)
        head.setObjectName("hint")
        root.addWidget(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        self._combos = {}
        for row, role in enumerate(sorted(role_pngs)):
            grid.addWidget(QLabel(role), row, 0)
            combo = QComboBox()
            combo.addItem(self.SAME, userData=None)
            combo.addItem(self.NONE, userData="")
            for png in {str(v) for v in role_pngs.values() if v}:
                combo.addItem(pathlib.Path(png).name, userData=png)
                combo.setItemData(combo.count() - 1, png, Qt.ToolTipRole)
            combo.addItem(self.BROWSE, userData=self.BROWSE)
            combo.currentIndexChanged.connect(
                lambda _i, r=role, c=combo: self._on_combo(r, c))
            if role in roles:
                value = roles[role]
                if value == "":
                    combo.setCurrentIndex(combo.findData(""))
                else:
                    idx = combo.findData(value)
                    if idx < 0:
                        combo.addItem(pathlib.Path(value).name, userData=value)
                        combo.setItemData(combo.count() - 1, value, Qt.ToolTipRole)
                        idx = combo.count() - 1
                    combo.setCurrentIndex(idx)
            self._combos[role] = combo
            grid.addWidget(combo, row, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        self.chk_blank = QCheckBox("Blank this submesh's layer maps")
        self.chk_blank.setChecked(bool(own.get("blank", self._default_blank)))
        self.chk_blank.setToolTip(
            "Layer slots (mud, dust, blood, stitching, fabric blend) are drawn "
            "in the ORIGINAL mesh's UV space. Off means this submesh keeps "
            "them, which is right when your mesh still occupies the same area.")
        root.addWidget(self.chk_blank)
        root.addStretch(1)

        buttons = QHBoxLayout()
        self.btn_reset = QPushButton("Same as all targets")
        self.btn_reset.setToolTip("Drop the own maps of this submesh")
        self.btn_reset.clicked.connect(self._reset)
        buttons.addWidget(self.btn_reset)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        ok = QPushButton("Use these maps")
        ok.setObjectName("primaryAction")
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        root.addLayout(buttons)

    def _on_combo(self, role, combo):
        if combo.currentData() != self.BROWSE:
            return
        start = str(self._default_pngs.get(role) or "")
        path, _ = QFileDialog.getOpenFileName(self, "Map for %s" % role, start,
                                              "Images (*.png *.tga *.jpg *.jpeg *.bmp)")
        if not path:
            combo.setCurrentIndex(0)
            return
        combo.blockSignals(True)
        combo.addItem(pathlib.Path(path).name, userData=path)
        combo.setItemData(combo.count() - 1, path, Qt.ToolTipRole)
        combo.setCurrentIndex(combo.count() - 1)
        combo.blockSignals(False)

    def _reset(self):
        for role, combo in self._combos.items():
            combo.setCurrentIndex(combo.findData(None))
        self.chk_blank.setChecked(self._default_blank)

    def result_override(self):
        """None when nothing differs from the common set."""
        roles = {}
        for role, combo in self._combos.items():
            value = combo.currentData()
            if value == self.BROWSE or value is None:
                continue
            roles[str(role)] = str(value)
        blank = bool(self.chk_blank.isChecked())
        if not roles and blank == self._default_blank:
            return None
        return {"roles": roles, "blank": blank}


class ModBuildView(QWidget):
    #: a mod finished reading in the background (path) — for tests and followers
    mod_read = Signal(str)

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self._build_busy = False
        self._build_job = None
        self._reading = set()   # mod paths with a read in flight
        self._active_build_glb = None
        self._active_build_plan = False
        # open mod state
        self._mod_path = None
        self._entries = []            # [(pak name, bytes)] — current state
        self._original = []           # the file as it was opened / last saved
        self._pak_name = None
        self._pak_data = None
        self._material = None
        self._dirty = set()           # fetch names edited in this session
        self._texture_sources = {}    # (material, fetch) -> the PNG the user chose
        self._rows = []               # material_report of the open pak
        self._preview_cache = {}
        self._preview_note = ""
        self._size_cache = {}         # texture key -> (w, h) of the largest copy
        self._catalog = None          # texture catalog, opened on first use
        self._master_info = {}        # key -> (w, h, source) of the streamed master
        self._mod_cache = {}          # str(path) -> (mtime, [(pak, bytes)])
        self._project = None
        self._glb_map = None
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._schedule_refresh)
        self._watcher.fileChanged.connect(self._schedule_refresh)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(600)
        self._refresh_timer.timeout.connect(self._on_watch_refresh)
        self._pending_refresh = False
        # Expanded branches restored from settings before the tree exists (the
        # view is built, then _restore_state runs, then the first scan fills the
        # tree). Kept here so the first fill can apply them; see refresh_all.
        self._saved_expanded = []
        # Column widths requested by settings (or the defaults). They cannot be
        # applied in _build: the splitter has no real width until the view is
        # laid out, and setSizes on a 100-px-wide splitter clamps everything it
        # does not fit (measured 2026-11-06: the middle pane collapsed to 234 px).
        self._split_target = [330, 520, 400]
        self._split_applied = False
        self._split_dragged = False
        self._placing = False
        self._build()

    def showEvent(self, event):
        super().showEvent(event)
        self._place_split()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_split()

    def _on_split_moved(self, *_):
        # The user's own split wins: stop re-proportioning on every resize.
        if getattr(self, "_placing", False):
            return
        self._split_dragged = True
        self._save_state()

    def _place_split(self):
        """Keep the three panes in proportion to their designed widths.

        Applying sizes in __init__ is a no-op: a splitter that is not laid out
        yet is a few pixels wide, so every pane clamps to its minimum and the
        middle one ends up tiny (measured 2026-11-06: 234 px at 1280x720). The
        proportions are re-applied on every resize until the user drags a
        handle, after which their own split is kept.
        """
        width = self.split.width()
        if width <= 0 or self._split_dragged:
            return
        weights = self._split_target
        total = float(sum(weights)) or 1.0
        sizes = [max(1, int(width * w / total)) for w in weights]
        sizes[1] += width - sum(sizes)      # rounding goes to the content pane
        self._split_applied = True
        # setSizes() emits splitterMoved, which would look like a user drag and
        # freeze the panes at whatever the first (clamped) placement was.
        self._placing = True
        try:
            self.split.setSizes(sizes)
        finally:
            self._placing = False

    # ================================================================ layout
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        head = QHBoxLayout()
        title = QLabel("Mod Build")
        title.setObjectName("panelTitle")
        head.addWidget(title)
        self.subtitle = QLabel("Projects, Blender imports, texture edits and the .psarc build")
        self.subtitle.setObjectName("hint")
        head.addWidget(self.subtitle)
        head.addStretch(1)
        self.btn_new_project = QPushButton("New project…")
        self.btn_new_project.setToolTip("Create an empty project folder with the standard layout")
        self.btn_new_project.clicked.connect(self._new_project)
        head.addWidget(self.btn_new_project)
        self.btn_open_mods = QPushButton("Open folders")
        self.btn_open_mods.setToolTip("Open the projects root folder")
        self.btn_open_mods.clicked.connect(self._open_roots)
        head.addWidget(self.btn_open_mods)
        root.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        self.split = split
        root.addWidget(split, 1)
        left = self._build_tree_pane()
        left.setMinimumWidth(300)
        # 2026-11-06 (measured at 1280x720): the defaults [360, 500, 440] sum to
        # 1300, more than the splitter had, so Qt squeezed the MIDDLE pane (the
        # workspace's content) to 234 px and the tree grew to its 520 px
        # maximum. A smaller left cap and defaults that fit keep the content
        # pane the widest one; extra width still goes to the middle.
        left.setMaximumWidth(440)
        split.addWidget(left)
        middle = self._build_middle_pane()
        # The middle pane is the workspace content; without a floor it was the
        # one pane Qt squeezed when the saved split did not fit.
        middle.setMinimumWidth(360)
        split.addWidget(middle)
        right = self._build_inspector_pane()
        right.setMinimumWidth(392)
        right.setMaximumWidth(620)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.splitterMoved.connect(self._on_split_moved)

        status = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("hint")
        status.addWidget(self.status, 1)
        root.addLayout(status)

        self.refresh_all()

    # ------------------------------------------------------------------ left
    def _build_tree_pane(self):
        pane = QWidget()
        v = QVBoxLayout(pane)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        head = QLabel("Projects & mods")
        head.setObjectName("panelTitle")
        v.addWidget(head)
        self.tree = QTreeWidget()
        self.tree.setObjectName("assetTree")
        self.tree.setHeaderLabels(["Name", "Details", "On"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setColumnWidth(1, 82)
        self.tree.setColumnWidth(2, 40)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemClicked.connect(self._on_tree_clicked)
        self.tree.itemDoubleClicked.connect(self._on_tree_double_clicked)
        self.tree.itemExpanded.connect(self._on_tree_expanded)
        self.tree.itemExpanded.connect(lambda *_: self._save_state())
        self.tree.itemCollapsed.connect(lambda *_: self._save_state())
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        v.addWidget(self.tree, 1)
        self.tree_hint = QLabel("")
        self.tree_hint.setObjectName("hint")
        self.tree_hint.setWordWrap(True)
        v.addWidget(self.tree_hint)
        return pane

    # ---------------------------------------------------------------- middle
    def _build_middle_pane(self):
        pane = QWidget()
        v = QVBoxLayout(pane)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.crumb = QLabel("Contents")
        self.crumb.setObjectName("panelTitle")
        v.addWidget(self.crumb)

        row = QHBoxLayout()
        self.slot_filter = QComboBox()
        self.slot_filter.addItem("All slots", "all")
        self.slot_filter.addItem("Colour", "colour")
        self.slot_filter.addItem("Normal / relief", "normal")
        self.slot_filter.addItem("Surface / roughness", "surface")
        self.slot_filter.addItem("Layers (mud, snow, blood…)", "layers")
        self.slot_filter.addItem("Other", "other")
        self.slot_filter.addItem("Shared (not editable)", "shared")
        self.slot_filter.currentIndexChanged.connect(self._fill_slots)
        self.slot_filter.setVisible(False)
        row.addWidget(self.slot_filter, 1)
        self.import_hint = QLabel("")
        self.import_hint.setObjectName("hint")
        row.addWidget(self.import_hint, 2)
        v.addLayout(row)

        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)

        # page 0 — import panel (files the add-on exported into the project)
        imports = QWidget()
        iv = QVBoxLayout(imports)
        iv.setContentsMargins(0, 0, 0, 0)
        iv.setSpacing(6)
        self.imports_table = QTableWidget(0, 4)
        self.imports_table.setObjectName("slotTable")
        self.imports_table.setHorizontalHeaderLabels(["Blender import", "Targets", "Size", "When"])
        self.imports_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.imports_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.imports_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.imports_table.setAlternatingRowColors(True)
        self.imports_table.verticalHeader().setVisible(False)
        # 2026-11-06 (measured 1280x720): fixed widths for four columns plus a
        # stretched last section left a 3 px overflow, i.e. a permanent
        # horizontal scrollbar. The name takes the spare room, the three short
        # columns size themselves ("3", "2.1 MB", "06.11 03:52").
        imports_hdr = self.imports_table.horizontalHeader()
        imports_hdr.setStretchLastSection(False)
        imports_hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for _col in (1, 2, 3):
            imports_hdr.setSectionResizeMode(_col, QHeaderView.ResizeToContents)
        self.imports_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.imports_table.itemSelectionChanged.connect(self._on_import_selected)
        self.imports_table.itemDoubleClicked.connect(self._build_from_row)
        iv.addWidget(self.imports_table, 1)
        row = QHBoxLayout()
        self.btn_export_maps = QPushButton("Extract all maps…")
        self.btn_export_maps.setToolTip("Write every material map of the selected "
                                        "import into the project's textures folder")
        self.btn_export_maps.clicked.connect(self._export_all_maps)
        row.addWidget(self.btn_export_maps)
        self.btn_imports_folder = QPushButton("Open blender folder")
        self.btn_imports_folder.clicked.connect(lambda: self._open_project_folder("blender"))
        # 2026-11-05 (review): the three-button row needed ~700 px in a pane
        # capped at 520, so "Open blender folder" was cut off. The folder is
        # one right-click away (project node → Open blender folder) and the
        # header's "Open folders" opens the projects root, so the button is
        # gone instead of being squeezed to an ellipsis.
        row.addStretch(1)
        iv.addLayout(row)
        self.stack.addWidget(imports)

        # page 1 — texture slots of the selected material
        slots = QWidget()
        sv = QVBoxLayout(slots)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(6)
        self.table = QTableWidget(0, 5)
        self.table.setObjectName("slotTable")
        self.table.setHorizontalHeaderLabels(["#", "Map", "Format", "Size", "Status"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        # 2026-11-06: 38+250+64+92 plus the status column overflowed by 2 px,
        # which is enough for Qt to show a permanent horizontal scrollbar.
        self.table.setColumnWidth(0, 32)
        self.table.setColumnWidth(1, 236)
        self.table.setColumnWidth(2, 56)
        self.table.setColumnWidth(3, 88)
        self.table.horizontalHeader().setStretchLastSection(False)
        # Status absorbs the spare width; Map stays user-resizable so its
        # width can be saved and restored.
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._on_slot_selected)
        sv.addWidget(self.table, 1)
        self.slots_hint = QLabel("")
        self.slots_hint.setObjectName("hint")
        self.slots_hint.setWordWrap(True)
        sv.addWidget(self.slots_hint)
        self.stack.addWidget(slots)
        return pane

    # ----------------------------------------------------------------- right
    def _build_inspector_pane(self):
        # 2026-11-06 (owner: "elements in the right places"): the inspector used
        # to be one scroll area, so at 1440x880 the build box (and with it the
        # workspace's main verb) sat 213 px below the fold. The scrolling part is
        # now only what belongs to the selected file; build + progress are a
        # fixed footer that is always visible.
        pane = QWidget()
        outer = QVBoxLayout(pane)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        outer.addWidget(scroll, 1)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 4, 0)
        v.setSpacing(8)

        slot_box = QGroupBox("Texture slot")
        sv = QVBoxLayout(slot_box)
        sv.setSpacing(6)
        self.preview = QLabel("no slot selected")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(160)
        self.preview.setStyleSheet(
            "QLabel { background:#191b1e; border:1px solid #353b43;"
            " border-radius:6px; color:#7d858f; }")
        sv.addWidget(self.preview)
        self.slot_info = QLabel("")
        self.slot_info.setObjectName("hint")
        self.slot_info.setWordWrap(True)
        self.slot_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        sv.addWidget(self.slot_info)
        row = QHBoxLayout()
        # 2026-11-05 (review): "Extract PNG…"/"Replace PNG…" needed 346 px in a
        # 370 px pane, so both labels were painted with an ellipsis. The group
        # title already says "Texture slot"; the tooltips keep the file kind.
        self.btn_extract = QPushButton("Extract…")
        self.btn_extract.setToolTip("Write this slot's texture to a PNG you can edit")
        self.btn_extract.clicked.connect(self._extract_png)
        self.btn_extract.setEnabled(False)
        row.addWidget(self.btn_extract)
        self.btn_replace = QPushButton("Replace…")
        self.btn_replace.setObjectName("primaryAction")
        self.btn_replace.setToolTip("Put your PNG into this slot. The pak keeps every "
                                    "other byte; nothing is written until Save mod…")
        self.btn_replace.clicked.connect(self._replace_png)
        self.btn_replace.setEnabled(False)
        row.addWidget(self.btn_replace)
        sv.addLayout(row)
        self.chk_keep_size = QCheckBox("Keep original size")
        self.chk_keep_size.setChecked(True)
        self.chk_keep_size.setToolTip(
            "Resize your PNG to the texture it replaces. The pak keeps its\n"
            "payload size and the game's mip chain stays consistent.\n"
            "Off: your PNG's own resolution is written, which changes the pak size.")
        sv.addWidget(self.chk_keep_size)
        v.addWidget(slot_box)

        file_box = QGroupBox("Mod file")
        fv = QVBoxLayout(file_box)
        fv.setSpacing(6)
        self.file_info = QLabel("No mod open")
        self.file_info.setObjectName("hint")
        self.file_info.setWordWrap(True)
        fv.addWidget(self.file_info)
        # 2026-11-05 (review): three buttons in one row needed 546 px in a
        # 370 px pane (horizontal scrollbar + cut labels). Two rows fit.
        file_row = QGridLayout()
        file_row.setHorizontalSpacing(6)
        file_row.setVerticalSpacing(6)
        self.btn_project = QPushButton("Textures folder")
        self.btn_project.setToolTip("Where the PNGs of this edit are kept")
        self.btn_project.clicked.connect(self._open_textures_folder)
        self.btn_project.setEnabled(False)
        file_row.addWidget(self.btn_project, 0, 0, 1, 2)
        self.btn_save_mod = QPushButton("Save mod…")
        self.btn_save_mod.setToolTip("Write the edited mod. Saving over the open file "
                                     "is atomic: a temp file replaces it in one step")
        self.btn_save_mod.clicked.connect(self._save_mod)
        self.btn_save_mod.setEnabled(False)
        file_row.addWidget(self.btn_save_mod, 1, 0)
        self.btn_revert_all = QPushButton("Revert changes")
        self.btn_revert_all.clicked.connect(self._revert_all)
        self.btn_revert_all.setEnabled(False)
        file_row.addWidget(self.btn_revert_all, 1, 1)
        file_row.setColumnStretch(1, 1)
        fv.addLayout(file_row)
        v.addWidget(file_box)
        v.addStretch(1)

        self.job_row = QWidget()
        job_layout = QHBoxLayout(self.job_row)
        job_layout.setContentsMargins(0, 0, 0, 0)
        job_layout.setSpacing(8)
        self.job_status = QLabel("Building mod…")
        self.job_status.setObjectName("hint")
        self.build_progress = QProgressBar()
        self.build_progress.setObjectName("operationProgress")
        self.build_progress.setRange(0, 100)
        self.build_progress.setValue(0)
        self.build_progress.setTextVisible(False)
        self.build_progress.setMinimumWidth(120)
        self.btn_cancel_build = QPushButton("Cancel")
        self.btn_cancel_build.clicked.connect(self._cancel_build)
        job_layout.addWidget(self.job_status, 2)
        job_layout.addWidget(self.build_progress, 3)
        job_layout.addWidget(self.btn_cancel_build)
        self.job_row.hide()

        scroll.setWidget(inner)

        footer = QWidget()
        fv2 = QVBoxLayout(footer)
        fv2.setContentsMargins(0, 0, 4, 0)
        fv2.setSpacing(6)
        fv2.addWidget(self._build_build_box())
        fv2.addWidget(self.job_row)
        outer.addWidget(footer)
        return pane

    def _build_build_box(self):
        box = QGroupBox("Build a mod")
        v = QVBoxLayout(box)
        v.setSpacing(6)
        row = QHBoxLayout()
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("selection.glb / .tloumesh from the add-on")
        self.source_edit.textChanged.connect(self._on_source_changed)
        row.addWidget(self.source_edit, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_source)
        row.addWidget(browse)
        v.addLayout(row)
        self.targets_label = QLabel("")
        self.targets_label.setObjectName("hint")
        self.targets_label.setWordWrap(True)
        v.addWidget(self.targets_label)
        opts = QGridLayout()
        opts.setHorizontalSpacing(12)
        opts.setVerticalSpacing(4)
        self.chk_lods = QCheckBox("LODs")
        self.chk_lods.setToolTip(
            "Also replace LOD1-3 with meshes generated from yours.\n"
            "Without it the original part reappears as soon as the camera\n"
            "pulls back.")
        self.chk_lods.setChecked(bool(self.main.cfg.get("build_lods", True)))
        self.chk_white = QCheckBox("White vertex colour")
        self.chk_white.setToolTip(
            "Write neutral white into the vertex-colour stream instead of\n"
            "copying the original part's baked occlusion. For a foreign mesh\n"
            "the copied values draw a ghost of the old detail (shoe laces,\n"
            "stitching) — white removes it.")
        self.chk_white.setChecked(bool(self.main.cfg.get("build_white", True)))
        self.chk_textures = QCheckBox("Use export textures")
        self.chk_textures.setToolTip(
            "Colour and normal from the export go into the replaced material's "
            "slots; the layer maps that would draw the old part's details are "
            "blanked. Works when the export has ONE material and ONE target — "
            "otherwise use Materials… and pick the maps yourself.")
        self.chk_textures.setChecked(False)   # per-build choice, not persisted
        # Two columns: the three-in-a-row version demanded 726 px in a pane
        # capped at 620, which gave the whole inspector a permanent horizontal
        # scrollbar (measured 2026-11-05 at 1440x880).
        opts.addWidget(self.chk_lods, 0, 0)
        opts.addWidget(self.chk_white, 0, 1)
        opts.addWidget(self.chk_textures, 1, 0, 1, 2)
        opts.setColumnStretch(1, 1)
        v.addLayout(opts)
        row = QHBoxLayout()
        self.btn_build = QPushButton("Build mod…")
        self.btn_build.setObjectName("primaryAction")
        self.btn_build.setMinimumWidth(124)
        self.btn_build.setToolTip("Turn the export into a .psarc the game can load")
        self.btn_build.clicked.connect(self._build_mod)
        row.addWidget(self.btn_build)
        self.btn_materials = QPushButton("Materials…")
        self.btn_materials.setMinimumWidth(112)
        self.btn_materials.setToolTip(
            "See every texture slot the replaced part's material samples, and\n"
            "choose what to do with each one before building.")
        self.btn_materials.clicked.connect(self._open_materials)
        row.addWidget(self.btn_materials)
        row.addStretch(1)
        v.addLayout(row)
        return box

    # ============================================================== tree fill
    def refresh_all(self):
        # A watcher refresh must not close the branches the user opened: keep
        # the expansion keys, rebuild, put them back.
        current = self._current_path()
        expanded = self._expanded_keys()
        if not expanded and self._saved_expanded:
            # 2026-11-06 (owner report: the tree forgets what was open after a
            # restart): settings are applied to an empty tree 100 ms before the
            # first scan fills it, so the restored keys must be carried over.
            expanded = list(self._saved_expanded)
            self._saved_expanded = []
        self.tree.clear()
        projects = self._fill_projects()
        mods = self._fill_mods()
        self.tree_hint.setText(
            "%d project(s) · %d mod file(s). Double-click a file to open it."
            % (projects, mods))
        self._restore_expanded(expanded)
        if current is not None:
            self._select_path(current)
        self._sync_watchers()

    def _watch_paths(self):
        """Folders whose changes must show up without pressing Refresh."""
        import project_store as PS
        import game_mod as GM
        paths = [str(PS.root(self.main.paths))]
        for entry in PS.list_projects(self.main.paths):
            for folder in PS.folders(entry["path"]).values():
                paths.append(str(folder))
        for _label, folder in GM.mods_folders(self.main.paths):
            paths.append(str(folder))
        return [p for p in dict.fromkeys(paths) if pathlib.Path(p).is_dir()]

    def _sync_watchers(self):
        wanted = set(self._watch_paths())
        current = set(self._watcher.directories())
        for path in current - wanted:
            self._watcher.removePath(path)
        for path in wanted - current:
            self._watcher.addPath(path)

    def _save_state(self):
        try:
            self.main._save_timer.start()
        except Exception:
            pass

    def _schedule_refresh(self, *_):
        # Editors write several files in a row; one debounced rescan is enough.
        self._pending_refresh = True
        self._refresh_timer.start()

    def _on_watch_refresh(self):
        if not self._pending_refresh:
            return
        self._pending_refresh = False
        self.refresh_all()

    def _current_path(self):
        if self._mod_path is not None:
            return self._mod_path
        return self._project

    def _fill_projects(self):
        import project_store as PS
        group = QTreeWidgetItem(["Projects", "", ""])
        group.setData(0, Qt.UserRole, {"kind": "group"})
        _bold(group)
        self.tree.addTopLevelItem(group)
        group.setExpanded(True)
        items = PS.list_projects(self.main.paths)
        for entry in items:
            folder = entry["path"]
            data = entry["data"]
            detail = " · ".join(x for x in (data.get("character"), data.get("outfit")) if x)
            item = QTreeWidgetItem([data.get("name") or folder.name, detail, ""])
            item.setData(0, Qt.UserRole, {"kind": "project", "path": str(folder)})
            item.setToolTip(0, str(folder))
            group.addChild(item)
            scans = PS.scans(folder)
            source = PS.newest_export(folder)
            src_item = QTreeWidgetItem(
                ["Source export",
                 "none" if source is None else source.name, ""])
            src_item.setData(0, Qt.UserRole, {"kind": "folder", "role": "source",
                                              "path": str(folder),
                                              "target": str(source or "")})
            if source is None:
                src_item.setForeground(1, QColor("#8a919b"))
            item.addChild(src_item)
            for role, label, files in (
                    ("imports", "Blender imports", scans["imports"]),
                    ("textures", "Textures", scans["textures"]),
                    ("build", "Build", scans["builds"])):
                folder_item = QTreeWidgetItem([label, str(len(files)), ""])
                folder_item.setData(0, Qt.UserRole, {"kind": "folder", "role": role,
                                                     "path": str(folder)})
                item.addChild(folder_item)
                if role == "imports":
                    for path in files:
                        targets = self._bridge_targets(path)
                        child = QTreeWidgetItem(
                            [path.name,
                             "%d target(s)" % len(targets) if targets else "no target",
                             _size(path)])
                        child.setData(0, Qt.UserRole,
                                      {"kind": "import", "path": str(path),
                                       "project": str(folder)})
                        child.setToolTip(0, str(path))
                        child.addChild(QTreeWidgetItem(["", "", ""]))
                        folder_item.addChild(child)
        if not items:
            empty = QTreeWidgetItem(["No projects yet", "export from Characters", ""])
            empty.setData(0, Qt.UserRole, {"kind": "hint"})
            empty.setForeground(0, QColor("#8a919b"))
            group.addChild(empty)
        return len(items)

    def _fill_mods(self):
        import game_mod as GM
        count = 0
        for label, folder in GM.mods_folders(self.main.paths):
            group = QTreeWidgetItem([label, "", ""])
            group.setData(0, Qt.UserRole, {"kind": "group", "path": str(folder)})
            _bold(group)
            group.setToolTip(0, str(folder))
            self.tree.addTopLevelItem(group)
            group.setExpanded(True)
            is_game = label == "Game mods"
            for path in sorted(folder.glob("*.psarc*")):
                if path.suffix.lower() not in (".psarc", ".disabled"):
                    continue
                state = ("on" if path.suffix.lower() == ".psarc" else "off") if is_game else "src"
                name = path.name[:-len(".disabled")] if state == "off" else path.name
                item = QTreeWidgetItem([name, _size(path), state])
                item.setData(0, Qt.UserRole, {"kind": "mod", "path": str(path),
                                              "toggle": is_game})
                item.setToolTip(0, str(path))
                if state == "off":
                    item.setForeground(2, QColor("#8a919b"))
                elif state == "src":
                    item.setForeground(2, QColor("#7f93a8"))
                group.addChild(item)
                count += 1
        return count

    def _find_item(self, path):
        """The tree item for a path, without touching the selection."""
        path = str(path).casefold()
        for i in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(i)
            for j in range(group.childCount()):
                item = group.child(j)
                data = item.data(0, Qt.UserRole) or {}
                if str(data.get("path", "")).casefold() == path:
                    return item
        return None

    def _select_path(self, path):
        """Re-select a tree item by path after a refresh."""
        item = self._find_item(path)
        if item is not None:
            item.parent().setExpanded(True)
            self.tree.setCurrentItem(item)
        return item

    # --------------------------------------------------------------- events
    def _on_tree_expanded(self, item):
        data = item.data(0, Qt.UserRole) or {}
        if data.get("kind") == "mod" and not item.childCount():
            self._load_mod(item, open_pak=False)
        elif data.get("kind") == "pak" and not item.childCount():
            self._fill_materials(item)
        elif data.get("kind") == "import":
            self._fill_import_materials(item)

    def _on_tree_double_clicked(self, item, _col=0):
        data = item.data(0, Qt.UserRole) or {}
        kind = data.get("kind")
        if kind == "project":
            self._open_folder(pathlib.Path(data["path"]))
        elif kind == "folder":
            target = data.get("target") or data.get("path")
            if target:
                self._open_folder(pathlib.Path(target))
        elif kind == "import":
            self._build_from_row(item)

    def _on_tree_clicked(self, item, _col=0):
        data = item.data(0, Qt.UserRole) or {}
        kind = data.get("kind")
        if kind == "project":
            self._select_project(pathlib.Path(data["path"]))
        elif kind == "folder":
            self._select_project(pathlib.Path(data["path"]))
            if data.get("role") == "imports":
                self.stack.setCurrentIndex(0)
        elif kind == "import":
            self._select_project(pathlib.Path(data["project"]))
            self._select_import(pathlib.Path(data["path"]))
        elif kind == "mod":
            if not item.childCount():
                self._load_mod(item, open_pak=True)
            elif item.childCount():
                self.tree.setCurrentItem(item.child(0))
                self._open_pak(item.child(0))
        elif kind == "pak":
            self._open_pak(item)
        elif kind == "material":
            self._open_pak(item.parent(), material=data.get("material"))
        elif kind == "glbmaterial":
            self._show_glb_material(data)
        elif kind == "glbmap":
            self._show_glb_map(data)

    # ------------------------------------------------------------- projects
    def _select_project(self, folder):
        self._project = pathlib.Path(folder)
        # Expand the project, but never steal the selection: the user may have
        # clicked one of its folders.
        item = self._find_item(self._project)
        if item is not None:
            item.setExpanded(True)
        import project_store as PS
        data = PS.load(self._project) or {}
        name = data.get("name") or self._project.name
        scans = PS.scans(self._project)
        self.crumb.setText("Project · %s" % name)
        self.import_hint.setVisible(True)
        self.import_hint.setText(
            "%d Blender import(s) · %d texture(s) · %d build(s)"
            % (len(scans["imports"]), len(scans["textures"]), len(scans["builds"])))
        self.slot_filter.setVisible(False)
        self.import_hint.setVisible(True)
        self.stack.setCurrentIndex(0)
        self._fill_imports(scans["imports"])
        newest = scans["imports"][0] if scans["imports"] else None
        if newest is not None and not self.source_edit.text().strip():
            self.source_edit.setText(str(newest))
        self.status.setText("Project %s — %s" % (name, self._project))

    def _export_maps(self, glb_path, target_dir, material_name=None):
        """Write every map of a GLB to PNG/JPG files; returns [{material, role, path}]."""
        doc, blob = _read_glb(glb_path)
        textures = doc.get("textures") or []
        images = doc.get("images") or []
        target_dir = pathlib.Path(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        written = []
        for index, material in enumerate(doc.get("materials") or []):
            name = material.get("name") or "material_%d" % index
            if material_name and name != material_name:
                continue
            pbr = material.get("pbrMetallicRoughness") or {}
            for key, label in _GLTF_MAPS:
                holder = pbr if key in pbr else material
                info = holder.get(key)
                if not isinstance(info, dict):
                    continue
                tex_index = info.get("index")
                if tex_index is None or tex_index >= len(textures):
                    continue
                source = (textures[tex_index] or {}).get("source")
                if source is None or source >= len(images):
                    continue
                try:
                    raw, mime = _glb_map_bytes(doc, blob, int(source))
                except Exception:
                    continue
                suffix = ".jpg" if "jpeg" in mime else ".png"
                path = target_dir / _safe_name("%s__%s%s" % (name, label, suffix))
                try:
                    path.write_bytes(raw)
                except OSError:
                    continue
                written.append({"material": name, "role": label, "key": key,
                                "path": path})
        return written

    def _export_all_maps(self):
        """One click: every map of the selected import lands in the project."""
        items = self.imports_table.selectedItems()
        if not items:
            self.status.setText("Select an import first.")
            return
        data = items[0].data(Qt.UserRole) or {}
        path = data.get("path")
        if not path:
            return
        target = self._textures_dir()
        try:
            written = self._export_maps(path, target)
        except Exception as ex:
            self.main.log_msg("ERROR", "Extract maps: %s: %s" % (type(ex).__name__, ex))
            return
        self.main.log_msg("INFO", "Mod Build: %d map(s) from %s -> %s"
                          % (len(written), pathlib.Path(path).name, target))
        self.status.setText("%d map(s) written to %s" % (len(written), target))
        self.refresh_all()

    def _suggestions_for(self, glb_path):
        """({role: png}, material count) for the Materials dialog."""
        target = self._textures_dir()
        try:
            written = self._export_maps(glb_path, target)
        except Exception as ex:
            self.main.log_msg("WARNING", "Extract maps: %s: %s" % (type(ex).__name__, ex))
            return {}, 0
        materials = {item["material"] for item in written}
        roles = {}
        for item in written:
            role = {"Base colour": "color", "Normal": "normal"}.get(item["role"])
            if role and role not in roles:
                roles[role] = str(item["path"])
        return roles, len(materials)

    def _fill_import_materials(self, item):
        """Materials of a Bridge export, read from the GLB itself.

        The add-on writes a normal glTF material per Blender material and
        embeds the images; showing them here means a texture can be looked at
        and taken out before the mesh is ever packed into a pak.
        """
        data = item.data(0, Qt.UserRole) or {}
        path = data.get("path")
        if not path:
            return
        item.takeChildren()
        try:
            doc, blob = _read_glb(path)
        except Exception as ex:
            item.addChild(QTreeWidgetItem(["cannot read: %s" % ex, "", ""]))
            return
        materials = doc.get("materials") or []
        textures = doc.get("textures") or []
        images = doc.get("images") or []
        if not materials:
            hint = QTreeWidgetItem(["no materials in this export", "", ""])
            hint.setForeground(0, QColor("#8a919b"))
            item.addChild(hint)
            return
        for index, material in enumerate(materials):
            name = material.get("name") or "Material %d" % (index + 1)
            pbr = material.get("pbrMetallicRoughness") or {}
            maps = []
            for key, label in _GLTF_MAPS:
                holder = pbr if key in pbr else material
                info = holder.get(key)
                if not isinstance(info, dict):
                    continue
                tex_index = info.get("index")
                if tex_index is None or tex_index >= len(textures):
                    continue
                source = (textures[tex_index] or {}).get("source")
                if source is None or source >= len(images):
                    continue
                maps.append((label, int(source)))
            node = QTreeWidgetItem([name, "%d map(s)" % len(maps), ""])
            node.setData(0, Qt.UserRole, {"kind": "glbmaterial", "path": path,
                                          "index": index, "name": name})
            node.setToolTip(0, name)
            item.addChild(node)
            for label, source in maps:
                image = images[source] or {}
                view = (doc.get("bufferViews") or [])[image.get("bufferView") or 0] or {}
                mime = str(image.get("mimeType") or "")
                leaf = QTreeWidgetItem([label, _size_bytes(int(view.get("byteLength") or 0)),
                                        mime.replace("image/", "")])
                leaf.setData(0, Qt.UserRole, {"kind": "glbmap", "path": path,
                                              "image": source, "role": label,
                                              "material": name, "mime": mime})
                node.addChild(leaf)

    def _show_glb_material(self, data):
        self._glb_map = None
        self.btn_extract.setEnabled(False)
        self.btn_replace.setEnabled(False)
        self.btn_replace.setToolTip(
            "Replace works on a texture slot inside a built mod")
        self.preview.setPixmap(QPixmap())
        self.preview.setText("material selected")
        self.slot_info.setText("%s\n%s" % (data.get("name") or "material",
                                            data.get("path") or ""))
        self.slot_info.setToolTip(self.slot_info.text())

    def _show_glb_map(self, data):
        try:
            doc, blob = _read_glb(data["path"])
            raw, mime = _glb_map_bytes(doc, blob, int(data["image"]))
            image = QImage.fromData(raw)
            if image.isNull():
                raise ValueError("cannot decode %s" % mime)
        except Exception as ex:
            self.preview.setPixmap(QPixmap())
            self.preview.setText(str(ex)[:90])
            self._glb_map = None
            self.btn_extract.setEnabled(False)
            return
        self._glb_map = dict(data)
        pix = QPixmap.fromImage(image).scaled(max(120, self.preview.width() - 8), 240,
                                              Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.preview.setPixmap(pix)
        text = ("%s\n%s\n%s %d×%d · %s"
                % (data.get("role"), data.get("material") or "",
                   mime.replace("image/", "").upper(), image.width(), image.height(),
                   _size_bytes(len(raw))))
        self.slot_info.setText(text)
        self.slot_info.setToolTip(text)
        self.btn_extract.setEnabled(True)
        self.btn_replace.setEnabled(False)
        self.btn_replace.setToolTip(
            "Replace works on a texture slot inside a built mod, not on a map "
            "inside an export — use Extract PNG here")

    def _fill_imports(self, files):
        self.imports_table.setRowCount(0)
        for path in files:
            row = self.imports_table.rowCount()
            self.imports_table.insertRow(row)
            targets = self._bridge_targets(path)
            cells = [path.name,
                     str(len(targets)) if targets else "—",
                     _size(path),
                     _when(path)]
            for col, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.UserRole, {"path": str(path),
                                           "targets": targets})
                if not targets and col == 1:
                    cell.setForeground(QColor("#c98a6a"))
                self.imports_table.setItem(row, col, cell)
            self.imports_table.item(row, 0).setToolTip(str(path))
        if files:
            self.imports_table.selectRow(0)

    def _select_import(self, path):
        self.stack.setCurrentIndex(0)
        for i in range(self.imports_table.rowCount()):
            data = self.imports_table.item(i, 0).data(Qt.UserRole) or {}
            if str(data.get("path", "")).casefold() == str(path).casefold():
                self.imports_table.selectRow(i)
                return

    def _on_import_selected(self):
        """Selecting an import fills the build box: one build verb, not two."""
        items = self.imports_table.selectedItems()
        if not items:
            return
        data = items[0].data(Qt.UserRole) or {}
        path = data.get("path")
        if not path:
            return
        if self.source_edit.text().strip() != path:
            self.source_edit.setText(path)

    def _build_from_row(self, item):
        row = item.row()
        data = self.imports_table.item(row, 0).data(Qt.UserRole) or {}
        if data.get("path"):
            self.source_edit.setText(data["path"])
            self._build_mod()

    def _new_project(self):
        name, ok = QInputDialog.getText(self, "New project", "Project name:")
        if not ok or not name.strip():
            return
        import project_store as PS
        folder = PS.create(self.main.paths, name.strip())
        self.refresh_all()
        self._select_path(folder)
        self.status.setText("Created %s" % folder)

    # ------------------------------------------------------------------ mods
    def _load_mod(self, item, open_pak=True):
        """Read a mod's paks in the background and hang them under the item."""
        path = pathlib.Path((item.data(0, Qt.UserRole) or {}).get("path") or "")
        self._read_mod(path, lambda entries:
                       self._load_mod_done(item, path, entries, open_pak))

    def _item_alive(self, item):
        """False when the C++ object was deleted while a read was in flight
        (tree rebuilt by the watcher/filter) — touching it would raise."""
        try:
            item.data(0, Qt.UserRole)
            return True
        except RuntimeError:
            return False

    def _load_mod_done(self, item, path, entries, open_pak):
        if entries is None:
            return
        if not self._item_alive(item):
            return
        data = item.data(0, Qt.UserRole) or {}
        if str(data.get("path") or "").casefold() != str(path).casefold():
            return
        self._set_mod(path, entries)
        item.takeChildren()
        for name, pak in entries:
            child = QTreeWidgetItem([name.rsplit("/", 1)[-1], _size_bytes(len(pak)), ""])
            child.setData(0, Qt.UserRole, {"kind": "pak", "entry": name,
                                           "mod": str(path)})
            child.setToolTip(0, name)
            item.addChild(child)
        item.setExpanded(True)
        self._update_file_box()
        if open_pak and item.childCount():
            self.tree.setCurrentItem(item.child(0))
            self._open_pak(item.child(0))

    def _read_mod(self, path, on_done):
        """Read a mod's paks in a background Job; on_done(entries|None) on the
        UI thread. Reading a 24 MB psarc used to freeze the window on every
        click under a WaitCursor; repeat clicks hit the cache and are instant.
        A read already in flight is not duplicated — the caller just waits.
        """
        import game_mod as GM
        from jobs import Job, JobCancelled
        path = pathlib.Path(path)
        key = str(path)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0
        cached = self._mod_cache.get(key)
        if cached and cached[0] == mtime:
            on_done(cached[1])
            return
        if key in self._reading:
            return
        self._reading.add(key)
        self.status.setText("Reading %s…" % path.name)

        def work(progress=None, cancel=None, log=None):
            if cancel():
                raise JobCancelled("mod read cancelled")
            # Jobs return a dict: the entries travel under "result"
            return {"result": list(GM.read_mod_paks(str(path)))}

        job = Job(work, label='mod read')
        self.main._register_job(job, "read_mod", "")

        def _done(res):
            self._reading.discard(key)
            if res.get("cancelled"):
                self.status.setText("Reading cancelled")
                self.mod_read.emit(key)
                return
            err = (res.get("errors") or [None])[0]
            if err:
                self.main.log_msg("ERROR", "Mod Build: %s" % err.splitlines()[0])
                self.status.setText("Cannot read %s" % path.name)
                on_done(None)
                self.mod_read.emit(key)
                return
            entries = res.get("result") or []
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0
            self._mod_cache[key] = (mtime, entries)
            self.status.setText("Read %s" % path.name)
            on_done(entries)
            # last: followers (and tests) may rely on everything on_done built
            self.mod_read.emit(key)

        job.signals.finished.connect(_done, Qt.QueuedConnection)
        job.start()

    def _read_mod_cached(self, path):
        """Cache-only lookup for flows that must not wait for a read."""
        key = str(path)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0
        cached = self._mod_cache.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        return None

    def _set_mod(self, path, entries):
        """Switch the editor to a mod; stale rows never survive the switch."""
        self._mod_path = pathlib.Path(path)
        self._entries = list(entries)
        self._original = list(entries)
        self._dirty = set()
        self._texture_sources = {}
        self._preview_cache.clear()
        self._pak_name = None
        self._pak_data = None
        self._material = None
        self._rows = []
        self.table.setRowCount(0)
        self.crumb.setText("Contents")
        self._update_file_box()

    def open_mod(self, path, pak=None, material=None):
        """Open a mod from another workspace; returns True when a read started
        (the read itself runs in the background and finishes into the same
        selection — follow view.mod_read to know when it is done)."""
        path = pathlib.Path(path)
        item = self._select_path(path)
        if item is None:
            self.refresh_all()
            item = self._select_path(path)
        if item is None:
            return False
        self._read_mod(path, lambda entries:
                       self._open_mod_done(item, path, entries, pak, material))
        return True

    def _open_mod_done(self, item, path, entries, pak, material):
        if entries is None:
            return
        if not self._item_alive(item):
            return
        data = item.data(0, Qt.UserRole) or {}
        if str(data.get("path") or "").casefold() != str(path).casefold():
            return
        if not item.childCount():
            self._load_mod_done(item, path, entries, open_pak=False)
        if not item.childCount():
            return
        self.tree.setCurrentItem(item)
        target = item.child(0)
        if pak:
            for i in range(item.childCount()):
                if (item.child(i).data(0, Qt.UserRole) or {}).get("entry") == pak:
                    target = item.child(i)
                    break
        self.tree.setCurrentItem(target)
        self._open_pak(target, material=material)

    def _fill_materials(self, pak_item):
        """Material children under a pak: the tree replaces the old combo box."""
        data = pak_item.data(0, Qt.UserRole) or {}
        entry = data.get("entry")
        entries = self._entries_for(data.get("mod"))
        pak = dict(entries or {}).get(entry) if entries else None
        if pak is None:
            return
        import pak_texture as PT
        try:
            rows = PT.material_report(pak)
        except Exception as ex:
            self.main.log_msg("ERROR", "Mod Build: %s: %s" % (type(ex).__name__, ex))
            return
        counts = {}
        for row in rows:
            counts[row["material"]] = counts.get(row["material"], 0) + 1
        pak_item.takeChildren()
        for material in sorted(counts):
            child = QTreeWidgetItem([_short_material(material),
                                     "%d slots" % counts[material], ""])
            child.setData(0, Qt.UserRole, {"kind": "material", "material": material})
            child.setToolTip(0, material)
            pak_item.addChild(child)

    def _entries_for(self, mod_path):
        """The mod's entries when they are already in memory (the open editor
        state or the cache); callers handle None — by the time material
        children are filled, the mod was loaded and the cache is warm."""
        if mod_path and self._mod_path and str(self._mod_path).casefold() == str(mod_path).casefold():
            return self._entries
        if not mod_path:
            return None
        return self._read_mod_cached(pathlib.Path(mod_path))

    def _open_pak(self, item, material=None):
        data = item.data(0, Qt.UserRole) or {}
        entry = data.get("entry")
        mod_path = data.get("mod")
        if not entry:
            return
        # A pak can be clicked while another mod is open (several expanded
        # branches): switch the editor to the pak's own mod first, otherwise
        # the table would keep showing the previous mod's textures.
        if mod_path and (self._mod_path is None
                         or str(self._mod_path).casefold() != str(mod_path).casefold()):
            self._read_mod(pathlib.Path(mod_path),
                           lambda entries: self._open_pak_done(entry, mod_path,
                                                               entries, material))
            return
        self._open_pak_continue(entry, mod_path, material)

    def _open_pak_done(self, entry, mod_path, entries, material):
        if entries is None:
            return
        # only switch the editor if the read actually produced the clicked mod
        self._set_mod(mod_path, entries)
        self._open_pak_continue(entry, mod_path, material)

    def _open_pak_continue(self, entry, mod_path, material):
        pak = dict(self._entries or {}).get(entry)
        if pak is None:
            self.status.setText("%s is not part of the open mod." % entry)
            return
        self._pak_name = entry
        self._pak_data = pak
        self._material = material
        self._refresh_slots(material)

    def _refresh_slots(self, material=None):
        import pak_texture as PT
        self.table.setRowCount(0)
        self._rows = []
        self.slot_filter.setVisible(True)
        self.stack.setCurrentIndex(1)
        if self._pak_data is None:
            return
        try:
            rows = PT.material_report(self._pak_data)
        except Exception as ex:
            self.slots_hint.setText("Cannot read this pak's materials: %s" % ex)
            self.main.log_msg("ERROR", "Mod Build: %s: %s" % (type(ex).__name__, ex))
            return
        self._rows = rows
        self._annotate_source_sizes(rows)
        self.import_hint.setVisible(False)
        materials = sorted({r["material"] for r in rows})
        short = _short_material(material) if material else "%d material(s)" % len(materials)
        self.crumb.setText("Texture slots · %s · %s"
                           % ((self._pak_name or "").rsplit("/", 1)[-1], short))
        self.slots_hint.setText(
            "%d slot(s) in %s · a shared slot cannot be repainted alone"
            % (len([r for r in rows if not material or r["material"] == material]),
               short))
        self._material = material
        self._fill_slots()

    def _annotate_source_sizes(self, rows):
        """A pak often carries a 64x64 streaming placeholder, not the master.

        The texture catalog indexes every copy by key, so the largest one is
        the resolution the game actually streams. Show that instead of the
        placeholder; the pak's own size stays in the tooltip.
        """
        keys = [r["key"] for r in rows]
        missing = [k for k in keys if k not in self._size_cache]
        if missing:
            db = pathlib.Path(self.main.paths.get("textures") or "")
            found = {}
            if db.is_file():
                try:
                    import sqlite3
                    con = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True)
                    try:
                        marks = ",".join("?" * len(missing))
                        query = ("SELECT key, width, height FROM textures "
                                 "WHERE key IN (%s) ORDER BY width*height DESC" % marks)
                        for key, width, height in con.execute(query, missing):
                            found.setdefault(key, (int(width), int(height)))
                    finally:
                        con.close()
                except Exception as ex:
                    self.main.log_msg("WARNING", "texture sizes: %s" % ex)
            for key in missing:
                self._size_cache[key] = found.get(key, (0, 0))
        for row in rows:
            width, height = self._size_cache.get(row["key"], (0, 0))
            row["source_width"] = max(width, row["width"])
            row["source_height"] = max(height, row["height"])
            row["placeholder"] = (width * height > row["width"] * row["height"])

    def _fill_slots(self, *_):
        needle = self.slot_filter.currentData() or "all"
        rows = [r for r in self._rows if not self._material or r["material"] == self._material]
        for position, row in enumerate(rows, 1):
            row["position"] = position
        if needle != "all":
            if needle == "shared":
                rows = [r for r in rows if not r["editable"]]
            else:
                rows = [r for r in rows if _kind_of(r) == needle]
        self.table.setRowCount(0)
        for row in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            status = ("edited" if row["fetch"] in self._dirty
                      else ("shared" if not row["editable"] else ""))
            size = "%d×%d" % (row["source_width"], row["source_height"])
            if row.get("placeholder"):
                size += " *"
            cells = [str(row.get("position", i + 1)), row["label"], row["format"],
                     size, status]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, row)
                if col == 0:
                    item.setToolTip("game slot id: %s" % row["slot"])
                elif col == 3 and row.get("placeholder"):
                    item.setToolTip(
                        "the pak holds %d×%d; the game streams the %d×%d master"
                        % (row["width"], row["height"],
                           row["source_width"], row["source_height"]))
                if col == 4 and status == "edited":
                    item.setForeground(QColor("#e2c46a"))
                elif col == 4 and status == "shared":
                    item.setForeground(QColor("#8a919b"))
                self.table.setItem(i, col, item)
        if self.table.rowCount() and self.table.currentRow() < 0:
            self.table.selectRow(0)
        self._on_slot_selected()

    # ------------------------------------------------------------- inspector
    def _selected_row(self):
        items = self.table.selectedItems()
        if not items:
            return None
        return items[0].data(Qt.UserRole)

    def _on_slot_selected(self):
        self._glb_map = None
        row = self._selected_row()
        self.btn_extract.setEnabled(bool(row))
        self.btn_replace.setEnabled(bool(row and row.get("editable")))
        self.btn_replace.setToolTip(
            "This texture is shared with another material; replacing it would "
            "repaint that material too" if row and not row.get("editable")
            else "Put your PNG into this slot. The pak keeps every other byte; "
                 "nothing is written until Save mod…")
        if not row:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("no slot selected")
            self.slot_info.setText("")
            return
        size = _size_bytes(row["size"])
        key = row["key"][2:] if row["key"].startswith("0x") else row["key"]
        resolution = "%d×%d" % (row["source_width"], row["source_height"])
        if row.get("placeholder"):
            resolution += " (pak: %d×%d)" % (row["width"], row["height"])
        key = " ".join(key[i:i + 4] for i in range(0, len(key), 4))
        text = ("%s · #%s\n%s\n%s %s · %s\ngame slot id %s · key %s%s"
                % (row["label"], row.get("position", "?"),
                   _short_material(row["material"]),
                   row["format"], resolution, size,
                   row["slot"], key,
                   ("\nshared with " + ", ".join(s.rsplit("/", 1)[-1]
                                                for s in row["shared_with"]))
                   if row["shared_with"] else ""))
        self._show_preview(row)
        if self._preview_note:
            text += "\n" + self._preview_note
        self.slot_info.setText(text)
        self.slot_info.setToolTip(text)

    def _catalog_open(self):
        """The texture catalog, opened once; None when it is not indexed yet."""
        if self._catalog is not None:
            return self._catalog or None
        db = pathlib.Path(self.main.paths.get("textures") or "")
        if not db.is_file():
            self._catalog = False
            return None
        try:
            import texture_catalog as TC
            self._catalog = TC.Catalog(db)
        except Exception as ex:
            self.main.log_msg("WARNING", "texture catalog: %s" % ex)
            self._catalog = False
        return self._catalog or None

    def _master_image(self, key):
        """(PIL image, (w, h, source name)) of the streamed master, or None.

        The pak usually holds a 64x64 streaming stub; the game's dictionary
        carries the real texture under the same 64-bit key, and the catalog
        knows which archive holds the largest copy.
        """
        if key in self._master_info:
            info = self._master_info[key]
            if not info:
                return None
            candidates = info.get("candidates") or []
        else:
            catalog = self._catalog_open()
            if catalog is None:
                self._master_info[key] = None
                return None
            try:
                candidates = catalog.candidates_by_key(key)
            except Exception as ex:
                self.main.log_msg("WARNING", "texture master: %s" % ex)
                self._master_info[key] = None
                return None
            if not candidates:
                self._master_info[key] = None
                return None
            self._master_info[key] = {"candidates": candidates}
        try:
            import texture_catalog as TC
            image, _sha = TC.image_for(candidates[0])
        except Exception as ex:
            self.main.log_msg("WARNING", "texture master decode: %s" % ex)
            self._master_info[key] = None
            return None
        source = pathlib.Path(str(candidates[0].get("path") or "")).name
        return image, (candidates[0].get("width"), candidates[0].get("height"), source)

    def _show_preview(self, row):
        import pak_texture as PT
        cache_key = (str(self._mod_path), self._pak_name, row["key"])
        if cache_key in self._preview_cache:
            pix, note = self._preview_cache[cache_key]
            self._preview_note = note
            if pix is None:
                self.preview.setText("cannot preview this format")
            else:
                self.preview.setPixmap(pix)
            return
        master = self._master_image(row["key"])
        note = ""
        try:
            if master is not None:
                image = _pil_qimage(master[0])
                note = "preview: master %d×%d" % (image.width(), image.height())
            else:
                record = PT.record_by_key(self._pak_data, int(row["key"], 16))
                if record is None:
                    raise ValueError("no VRAM_DESC for this slot")
                mips = PT.decode(PT.read_payload(self._pak_data, record), record)
                image = _qimage(mips[0][2])
                note = "preview: pak copy %d×%d" % (image.width(), image.height())
            pix = QPixmap.fromImage(image).scaled(
                max(120, self.preview.width() - 8), 240,
                Qt.KeepAspectRatio, Qt.SmoothTransformation)
        except Exception as ex:
            self._preview_cache[cache_key] = (None, "")
            self._preview_note = ""
            self.preview.setText(str(ex)[:80])
            return
        self._preview_cache[cache_key] = (pix, note)
        self._preview_note = note
        self.preview.setPixmap(pix)

    # --------------------------------------------------------------- actions
    def _extract_png(self):
        if self._glb_map is not None:
            self._extract_glb_map()
            return
        import pak_texture as PT
        row = self._selected_row()
        if not row:
            return
        stem = "%s__%s.png" % (_safe_name(_short_material(row["material"])),
                               _safe_name(row["fetch"].replace("g_tNdFetch", "")))
        start = self._textures_dir()
        target, _ = QFileDialog.getSaveFileName(
            self, "Save texture", str(start / stem), "PNG image (*.png)")
        if not target:
            return
        try:
            master = self._master_image(row["key"])
            if master is not None:
                image = _pil_qimage(master[0])
            else:
                record = PT.record_by_key(self._pak_data, int(row["key"], 16))
                mips = PT.decode(PT.read_payload(self._pak_data, record), record)
                image = _qimage(mips[0][2])
            if not image.save(target, "PNG"):
                raise ValueError("Qt could not write %s" % target)
        except Exception as ex:
            self.main.log_msg("ERROR", "Extract PNG: %s: %s" % (type(ex).__name__, ex))
            self.status.setText("Extract failed: %s" % ex)
            return
        self.status.setText("Saved %s" % target)

    def _extract_glb_map(self):
        data = self._glb_map or {}
        try:
            doc, blob = _read_glb(data["path"])
            raw, mime = _glb_map_bytes(doc, blob, int(data["image"]))
        except Exception as ex:
            self.main.log_msg("ERROR", "Extract texture: %s: %s" % (type(ex).__name__, ex))
            return
        suffix = ".jpg" if "jpeg" in mime else ".png"
        stem = "%s__%s%s" % (_safe_name(data.get("material") or "material"),
                             _safe_name(data.get("role") or "map"), suffix)
        target, _ = QFileDialog.getSaveFileName(
            self, "Save texture", str(self._textures_dir() / stem),
            "Images (*.png *.jpg)")
        if not target:
            return
        try:
            pathlib.Path(target).write_bytes(raw)
        except OSError as ex:
            self.main.log_msg("ERROR", "Extract texture: %s" % ex)
            return
        self.status.setText("Saved %s" % target)

    def _replace_png(self):
        import pak_texture as PT
        from game_mod import _load_map
        row = self._selected_row()
        if not row:
            return
        src, _ = QFileDialog.getOpenFileName(
            self, "Replace %s" % row["label"], str(self._textures_dir()),
            "Images (*.png *.tga *.jpg *.jpeg *.bmp)")
        if not src:
            return
        try:
            record = PT.record_by_key(self._pak_data, int(row["key"], 16))
            if record is None:
                raise ValueError("no VRAM_DESC for this slot")
            image = _load_map(src, None)
            keep = self.chk_keep_size.isChecked()
            new_pak, info = PT.replace_and_rekey(
                self._pak_data, record, image,
                width=record.width if keep else image.shape[1],
                height=record.height if keep else image.shape[0])
        except Exception as ex:
            self.main.log_msg("ERROR", "Replace PNG: %s: %s" % (type(ex).__name__, ex))
            self.status.setText("Replace failed: %s" % ex)
            return
        self._pak_data = new_pak
        self._entries = [(n, new_pak if n == self._pak_name else p)
                         for n, p in self._entries]
        self._mod_cache.pop(str(self._mod_path), None)
        self._dirty.add(row["fetch"])
        self._texture_sources[(row["material"], row["fetch"])] = pathlib.Path(src)
        self._preview_cache.clear()
        self._refresh_slots(self._material)
        self._select_fetch(row["fetch"])
        self._update_file_box()
        self.main.log_msg("INFO", "Mod Build: %s · %s -> %dx%d, %d B (not saved yet)"
                          % (row["fetch"], pathlib.Path(src).name,
                             info["width"], info["height"], info["size"]))
        self.status.setText("%s replaced in memory — press Save mod… to write it"
                            % row["label"])

    def _select_fetch(self, fetch):
        for i in range(self.table.rowCount()):
            row = self.table.item(i, 0).data(Qt.UserRole)
            if row and row["fetch"] == fetch:
                self.table.selectRow(i)
                return

    def _revert_all(self):
        if not self._original:
            return
        self._entries = list(self._original)
        self._dirty = set()
        self._preview_cache.clear()
        self._mod_cache.pop(str(self._mod_path), None)
        if self._pak_name:
            self._pak_data = dict(self._entries).get(self._pak_name)
        self._refresh_slots(self._material)
        self._update_file_box()
        self.status.setText("Reverted to the file on disk")

    def _textures_dir(self):
        """Project textures folder when the mod lives in a project, else Mods/Source."""
        import project_store as PS
        if self._mod_path is not None:
            project = PS.project_of(self._mod_path, self.main.paths)
            if project is not None:
                return PS.folders(project)["textures"]
        elif self._project is not None:
            return PS.folders(self._project)["textures"]
        # Not in a project: keep extracted maps in the toolkit's scratch area
        # instead of inventing a folder next to the .psarc.
        temp = pathlib.Path(self.main.paths.get("temp") or "")
        return (temp / "maps") if temp else pathlib.Path(".")

    def _update_file_box(self):
        if not self._mod_path:
            self.file_info.setText("No mod open")
            self.btn_save_mod.setEnabled(False)
            self.btn_revert_all.setEnabled(False)
            self.btn_project.setEnabled(False)
            return
        changed = sum(1 for a, b in zip(self._entries, self._original) if a[1] != b[1])
        self.file_info.setText("%s\n%d slot(s) changed in %d pak(s)"
                               % (self._mod_path.name, len(self._dirty), changed))
        self.btn_save_mod.setEnabled(bool(self._dirty))
        self.btn_revert_all.setEnabled(bool(self._dirty))
        self.btn_project.setEnabled(True)

    def _open_textures_folder(self):
        folder = self._textures_dir()
        if folder.is_dir():
            self._open_folder(folder)
        else:
            self.status.setText("No textures folder yet — replace a texture and save first.")

    def _save_mod(self):
        import game_mod as GM
        if not self._mod_path or not self._dirty:
            return
        default_dir = self._mod_path.parent
        import project_store as PS
        project = PS.project_of(self._mod_path, self.main.paths)
        if project is not None:
            default_dir = PS.folders(project)["build"]
        target, _ = QFileDialog.getSaveFileName(
            self, "Save mod", str(default_dir / self._mod_path.name), "PSARC (*.psarc)")
        if not target:
            return
        target = pathlib.Path(target)
        tmp = target.with_name(target.name + ".tmp")
        try:
            GM.write_mod_paks(tmp, self._entries)
            tmp.replace(target)          # os.replace: atomic, overwrites in place
        except Exception as ex:
            try:
                tmp.unlink()
            except OSError:
                pass
            self.main.log_msg("ERROR", "Save mod: %s: %s" % (type(ex).__name__, ex))
            return
        self._mod_path = target
        project = self._write_project(target)
        self.main.log_msg("INFO", "Mod Build: saved %s (%.1f MB)%s"
                          % (target, target.stat().st_size / 2 ** 20,
                             "; project %s" % project if project else ""))
        self.status.setText("Saved %s" % target)
        self._original = list(self._entries)
        self._dirty = set()
        self._update_file_box()
        self.refresh_all()
        self.open_mod(target)

    def _write_project(self, mod_path):
        """Keep the sources of an edit with the project, not in the game folder."""
        import project_store as PS
        project = PS.project_of(mod_path, self.main.paths)
        if project is None:
            base = pathlib.Path(self.main.paths.get("mods_source") or "")
            if not base or not self._texture_sources:
                return None
            project = base / pathlib.Path(mod_path).stem
            PS.ensure(project)
        data = PS.load(project) or {"schema": PS.SCHEMA, "name": project.name,
                                    "created": time_now(), "exports": []}
        textures = PS.folders(project)["textures"]
        textures.mkdir(parents=True, exist_ok=True)
        slots = []
        for (material, fetch), src in self._texture_sources.items():
            name = "%s__%s%s" % (_safe_name(_short_material(material)),
                                 _safe_name(fetch.replace("g_tNdFetch", "")),
                                 pathlib.Path(src).suffix or ".png")
            dst = textures / name
            try:
                shutil.copy2(src, dst)
            except OSError:
                continue
            slots.append({"material": material, "fetch": fetch,
                          "png": str(dst.relative_to(project))})
        edits = [e for e in data.get("texture_edits") or []
                 if str(e.get("mod")) != str(mod_path)]
        edits.insert(0, {"mod": str(mod_path), "saved": time_now(), "slots": slots})
        data["texture_edits"] = edits[:50]
        PS.save(project, data)
        return project

    # ---------------------------------------------------------- tree actions
    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        data = item.data(0, Qt.UserRole) or {}
        kind = data.get("kind")
        menu = QMenu(self)
        if kind == "project":
            folder = pathlib.Path(data["path"])
            menu.addAction("Open folder").triggered.connect(
                lambda: self._open_folder(folder))
            menu.addAction("Open build folder").triggered.connect(
                lambda: self._open_folder(folder / "build"))
            menu.addAction("Open blender folder").triggered.connect(
                lambda: self._open_folder(folder / "blender"))
            menu.addAction("Rebuild file list").triggered.connect(self.refresh_all)
        elif kind == "import":
            path = pathlib.Path(data["path"])
            menu.addAction("Use for build").triggered.connect(
                lambda: self.source_edit.setText(str(path)))
            menu.addAction("Open folder").triggered.connect(
                lambda: self._open_folder(path.parent))
        elif kind == "mod" and data.get("toggle"):
            path = pathlib.Path(data["path"])
            if path.suffix.lower() == ".disabled":
                menu.addAction("Enable mod").triggered.connect(
                    lambda: self._toggle_mod(path))
            else:
                menu.addAction("Disable mod").triggered.connect(
                    lambda: self._toggle_mod(path))
            menu.addAction("Open folder").triggered.connect(
                lambda: self._open_folder(path.parent))
        elif kind == "mod":
            menu.addAction("Open folder").triggered.connect(
                lambda: self._open_folder(pathlib.Path(data["path"]).parent))
        if menu.actions():
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _toggle_mod(self, path):
        target = (path.with_suffix("") if path.suffix.lower() == ".disabled"
                  else path.with_name(path.name + ".disabled"))
        try:
            path.rename(target)
        except OSError as ex:
            self.main.log_msg("ERROR", "Mod Build: cannot rename %s: %s" % (path.name, ex))
            return
        self.main.log_msg("INFO", "Mod Build: %s -> %s"
                          % (path.name, "enabled" if target.suffix == ".psarc" else "disabled"))
        self.refresh_all()

    def _open_folder(self, folder):
        import os
        try:
            os.startfile(str(folder))
        except OSError as ex:
            self.main.log_msg("ERROR", "Mod Build: %s" % ex)

    def _open_project_folder(self, role):
        import project_store as PS
        if self._project is None:
            self.status.setText("Select a project first.")
            return
        folder = PS.folders(self._project).get(role)
        if folder is not None:
            self._open_folder(folder)

    def _open_roots(self):
        import project_store as PS
        self._open_folder(PS.root(self.main.paths))

    # ============================================================== building
    def _current_source(self):
        text = self.source_edit.text().strip()
        if text and pathlib.Path(text).is_file():
            return pathlib.Path(text)
        return self._default_glb()

    def _browse_source(self):
        default = self._current_source()
        start = default.parent if default else (
            (self._project / "blender") if self._project else pathlib.Path(""))
        glb, _ = QFileDialog.getOpenFileName(
            self, "Bridge export from the TLOUKIT add-on", str(start),
            "TLOUKIT Bridge export (*.glb *.tloumesh)")
        if glb:
            self.source_edit.setText(glb)

    def _on_source_changed(self):
        src = self._current_source()
        if src is None:
            self.targets_label.setText("No export selected yet — build one in "
                                       "Blender (Mark for export -> Export).")
            return
        targets = self._bridge_targets(src)
        if not targets:
            self.targets_label.setText("%s is not a TLOUKIT Bridge export "
                                       "(no source_pak/submesh extras)." % src.name)
            return
        paks = sorted({t[0] for t in targets})
        self.targets_label.setText(
            "%s -> %d target(s) across %d pak(s): %s"
            % (src.name, len(targets), len(paks),
               ", ".join("%s #%d" % t for t in targets[:6])
               + ("…" if len(targets) > 6 else "")))
        self.main.cfg["last_mod_glb"] = str(src)
        try:
            self.main._save_timer.start()
        except Exception:
            pass

    @staticmethod
    def _bridge_targets(path):
        """Every Bridge target identity in an edited Bridge export.

        One target is the classic single-part export; several mean the user
        marked multiple meshes in the add-on and wants one mod that replaces
        them all (the builder groups them by pak). Both containers the add-on
        writes are accepted: `.glb` (JSON chunk) and `.tloumesh` (header only
        — the geometry blob is never read here).
        """
        try:
            path = pathlib.Path(path)
            parts = tuple(part.casefold() for part in path.parts)
            if any(parts[i:i + 2] == ("parts", "lod0") for i in range(len(parts) - 1)):
                return []
            if path.suffix.lower() == ".tloumesh":
                from game_mod import read_raw_header
                records = read_raw_header(path).get("meshes") or []
                targets = []
                for record in records:
                    extras = record.get("extras") or {}
                    pak = extras.get("source_pak")
                    submesh = extras.get("source_submesh")
                    if pak is not None and submesh is not None:
                        targets.append((str(pak).casefold(), int(submesh)))
                return targets
            j = _read_glb_json(path)
            targets = []
            for node in j.get("nodes", []):
                if node.get("mesh") is None:
                    continue
                extras = node.get("extras") or {}
                pak = extras.get("source_pak")
                submesh = extras.get("source_submesh")
                if pak is not None and submesh is not None:
                    targets.append((str(pak).casefold(), int(submesh)))
            return targets
        except Exception:
            return []

    def _default_glb(self):
        """The newest Bridge export (GLB or .tloumesh) with a target."""
        candidates = []
        if self._project is not None:
            folder = self._project / "blender"
            if folder.is_dir():
                candidates.extend(sorted(folder.glob("*.gl*"),
                                         key=lambda p: p.stat().st_mtime, reverse=True))
                candidates.extend(sorted(folder.glob("*.tloumesh"),
                                         key=lambda p: p.stat().st_mtime, reverse=True))
        last = (self.main.cfg or {}).get("last_mod_glb")
        if last:
            candidates.append(pathlib.Path(last))
        base = pathlib.Path(self.main.paths.get("output_game") or "")
        if base.is_dir():
            candidates.extend(base.glob("**/selection.glb"))
            candidates.extend(base.glob("**/selection.tloumesh"))
        valid = []
        seen = set()
        for path in candidates:
            try:
                key = str(path.resolve())
                if key in seen or not path.is_file():
                    continue
                seen.add(key)
                if self._bridge_targets(path):
                    valid.append(path)
            except OSError:
                continue
        return max(valid, key=lambda p: p.stat().st_mtime) if valid else None

    def _build_mod(self):
        src = self._current_source()
        if src is None:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, "Build mod",
                "Choose an export made by the TLOUKIT Bridge add-on "
                "(selection.glb or selection.tloumesh). "
                "An assembled outfit preview is not a safe replacement input.")
            return
        targets = self._bridge_targets(src)
        if not targets:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, "Build mod",
                "%s is not a TLOUKIT Bridge export (no source_pak/submesh "
                "extras)." % src.name)
            return
        out, _ = QFileDialog.getSaveFileName(
            self, "Save mod", str(self._build_default_path(src)), "PSARC (*.psarc)")
        if not out:
            return
        if len(targets) > 1 and not self._confirm_multi(targets):
            return
        textures = None
        if self.chk_textures.isChecked():
            roles, material_count = self._suggestions_for(src)
            if not roles:
                QMessageBox.warning(self, "Build mod",
                                    "The export carries no base colour or normal map.")
                return
            if material_count > 1 or len(targets) > 1:
                # 2026-11-06 (owner request): Materials now plans every target
                # in one dialog - route there instead of dead-ending
                self._open_materials()
                return
            textures = roles
        self._run_build(src, out, textures=textures)

    def _build_default_path(self, src):
        if self._project is not None:
            return self._project / "build" / (src.stem + ".psarc")
        import game_mod as GM
        folders = GM.mods_folders(self.main.paths)
        if folders:
            return folders[0][1] / (src.stem + ".psarc")
        return pathlib.Path(src).with_suffix(".psarc")

    def _confirm_multi(self, targets):
        """A multi-target build replaces every listed submesh — say so first."""
        from PySide6.QtWidgets import QMessageBox
        paks = sorted({t[0] for t in targets})
        lines = "\n".join("  %s · submesh %d" % t for t in targets[:14])
        more = "\n  …" if len(targets) > 14 else ""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Build mod")
        box.setText("%d targets across %d pak(s) will be replaced in one mod:\n\n%s%s"
                    % (len(targets), len(paks), lines, more))
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def _open_materials(self):
        """Inspect the export's material, then build with a per-slot plan."""
        from PySide6.QtWidgets import QDialog, QMessageBox
        import game_locator as GL
        import game_mod as GM
        from materials_dialog import MaterialSlotsDialog

        src = self._current_source()
        if src is None:
            QMessageBox.warning(self, "Materials", "Choose a Bridge export first.")
            return
        targets = self._bridge_targets(src)
        if not targets:
            QMessageBox.warning(self, "Materials",
                                "%s is not a TLOUKIT Bridge export." % src.name)
            return
        if len(targets) == 1:
            pak_name, submesh = targets[0]
        else:
            return self._open_materials_multi(src, targets)
        pak_name, submesh = targets[0]
        try:
            root, _detail = GL.detect_root("")
            pak_path, pak_data = GM.find_pak(
                root, pak_name,
                log=lambda message: self.main.log_msg("INFO", message))
            material = GM._material_of_submesh(pak_data, int(submesh))
        except Exception as ex:
            QMessageBox.warning(self, "Materials", "%s: %s" % (type(ex).__name__, ex))
            return
        try:
            import pak_texture as PT
            report = PT.material_report(pak_data, material)
            self._annotate_source_sizes(report)
            source_sizes = {r["key"]: (r["source_width"], r["source_height"])
                            for r in report}
        except Exception:
            source_sizes = {}
        suggestions, materials_in_export = self._suggestions_for(src)
        if materials_in_export > 1:
            self.main.log_msg("WARNING",
                              "Mod Build: the export has %d materials; one game "
                              "submesh can use one material. Suggested maps come "
                              "from the first material." % materials_in_export)
        dlg = MaterialSlotsDialog(self, pak_path, pak_data, material,
                                  suggestions=suggestions,
                                  source_sizes=source_sizes)
        if dlg.exec() != QDialog.Accepted:
            return
        out, _ = QFileDialog.getSaveFileName(
            self, "Save mod", str(self._build_default_path(src)), "PSARC (*.psarc)")
        if not out:
            return
        # The plan belongs to this target; the export may carry several
        # targets, and the others keep their vanilla materials.
        keyed_plan = {"targets": {
            "%s|%s" % (str(pak_name).casefold(), int(submesh)): dlg.plan()}}
        self._run_build(src, out, slot_plan=keyed_plan)

    def _open_materials_multi(self, src, targets):
        """One dialog for every target: role -> PNG fan-out with honest
        per-target misses (a map lands only where the material has the slot,
        and slots shared with materials outside the target set are named)."""
        from PySide6.QtWidgets import QDialog, QMessageBox
        import game_locator as GL
        import game_mod as GM
        import pak_texture as PT

        try:
            root, _detail = GL.detect_root("")
        except Exception as ex:
            QMessageBox.warning(self, "Materials", "%s: %s" % (type(ex).__name__, ex))
            return
        pak_cache, materials = {}, {}
        for pak_name, submesh in targets:
            cname = str(pak_name).casefold()
            if cname not in pak_cache:
                try:
                    pak_cache[cname] = GM.find_pak(
                        root, pak_name,
                        log=lambda m: self.main.log_msg("INFO", m))
                except Exception as ex:
                    QMessageBox.warning(self, "Materials", "%s: %s" % (pak_name, ex))
                    return
            _pak_path, pak_data = pak_cache[cname]
            key = "%s|%s" % (cname, int(submesh))
            try:
                material = GM._material_of_submesh(pak_data, int(submesh))
                rows = PT.material_report(pak_data, material)
                self._annotate_source_sizes(rows)
                materials[key] = {"material": material, "rows": rows}
            except Exception as ex:
                materials[key] = {"material": None, "rows": []}
                self.main.log_msg("WARNING", "Materials: %s · sub %d: %s: %s"
                                  % (pak_name, submesh, type(ex).__name__, ex))
        roles, _count = self._suggestions_for(src)
        if not roles:
            QMessageBox.warning(self, "Materials",
                                "The export carries no base colour or normal map.")
            return
        dlg = MultiTargetsDialog(self.main, src, targets, materials, roles)
        if dlg.exec() != QDialog.Accepted:
            return
        for line in dlg.plan_lines():
            level = "WARNING" if ("no matching slot" in line or "skipped" in line) else "INFO"
            self.main.log_msg(level, "Materials: " + line)
        out, _ = QFileDialog.getSaveFileName(
            self, "Save mod", str(self._build_default_path(src)), "PSARC (*.psarc)")
        if not out:
            return
        self._run_build(src, out, slot_plan=dlg.plan())

    def _run_build(self, glb, out, slot_plan=None, textures=None):
        """Run the mod builder as a normal app Job (progress + cancellation)."""
        from PySide6.QtWidgets import QMessageBox
        from jobs import Job

        if getattr(self.main, "job", None) is not None:
            QMessageBox.information(self, "Build mod",
                                    "Another operation is already running.")
            return
        if not self._bridge_targets(glb):
            QMessageBox.warning(
                self, "Build mod",
                "This is not a TLOUKIT Bridge export. Choose an edited part "
                "export, not the assembled outfit preview.")
            return
        lods = bool(self.chk_lods.isChecked())   # snapshot on the UI thread
        self.main.cfg["build_lods"] = lods
        white = bool(self.chk_white.isChecked())  # snapshot on the UI thread
        self.main.cfg["build_white"] = white
        try:
            self.main._save_timer.start()
        except Exception:
            pass

        self._active_build_glb = str(glb)
        self._active_build_plan = bool(slot_plan or textures)
        job = Job(_build_mod_job, str(glb), str(out), slot_plan, lods, white,
                  textures, bool(textures), label='mod build')
        self._build_job = job
        self.main.job = job
        self.main._register_job(job, "build_mod", "")
        self.main.btn_cancel.setEnabled(True)
        self.main._set_actions_loading(True)
        self._set_build_busy(True)
        self.job_status.setText("Starting mod build…")
        self.build_progress.setRange(0, 0)
        self.job_row.show()
        job.signals.progress.connect(self._on_build_progress, Qt.QueuedConnection)
        job.start()

    def _cancel_build(self):
        """Cancel only this build, not unrelated background jobs."""
        job = self._build_job
        if job is None:
            return
        job.cancel()
        self.btn_cancel_build.setEnabled(False)
        self.job_status.setText("Cancelling at the next safe checkpoint…")
        self.main.log_msg("INFO", "Build mod cancellation requested.")

    def _set_build_busy(self, busy):
        self._build_busy = bool(busy)
        for widget in (self.btn_build, self.btn_materials,
                       self.btn_new_project, self.chk_lods, self.chk_white,
                       self.chk_textures):
            widget.setEnabled(not self._build_busy)
        self.btn_cancel_build.setEnabled(self._build_busy)

    def _on_build_progress(self, done, total, name):
        self.job_status.setText(str(name or "Building mod…"))
        if total <= 0:
            self.build_progress.setRange(0, 0)
        else:
            self.build_progress.setRange(0, int(total))
            self.build_progress.setValue(max(0, min(int(done), int(total))))

    def on_build_finished(self, result):
        """UI-thread completion handler called by Main._on_job_finished."""
        from PySide6.QtWidgets import QMessageBox
        self._build_job = None
        self._set_build_busy(False)
        self.job_row.hide()
        errors = result.get("errors") or []
        # If the cancellation request arrived after the builder's atomic
        # publish checkpoint, a complete mod path is authoritative success.
        if result.get("cancelled") and not result.get("mod"):
            self.main.log_msg("INFO", "Mod build cancelled; no partial output was published.")
            return
        if errors:
            detail = "\n".join(str(x) for x in errors[:8])
            QMessageBox.warning(self, "Build mod", detail or "The mod could not be built.")
            return
        stats = result
        mod_path = stats.get("mod")
        if not mod_path or not pathlib.Path(mod_path).is_file():
            QMessageBox.warning(self, "Build mod",
                                "The builder finished without producing a mod file.")
            return
        # Persist settings on the UI thread only.
        self.main.cfg["last_mod_glb"] = str(getattr(self, "_active_build_glb", "") or "")
        try:
            if not self.main.cfg["last_mod_glb"]:
                self.main.cfg.pop("last_mod_glb", None)
            self.main._save_timer.start()
        except Exception:
            pass
        targets = stats.get("targets") or []
        siblings = stats.get("siblings") or []
        extra = ("\n\nNot replaced: %d other LOD submesh(es) of the same part\n"
                 "(they still show the original geometry at distance)."
                 % len(siblings)) if siblings else ""
        if len(targets) > 1:
            detail = "%d targets replaced in one mod" % len(targets)
        else:
            detail = "%s" % (stats.get("submesh", "") or "one submesh replaced")
        QMessageBox.information(
            self, "Build mod",
            "Mod written:\n%s\n\n%s\n%.1f MB%s" % (
                mod_path, detail, stats.get("mod_bytes", 0) / 2 ** 20, extra))
        self.refresh_all()
        self.open_mod(mod_path)

    # ---------------------------------------------------------------- state
    @staticmethod
    def _item_key(item):
        data = item.data(0, Qt.UserRole) or {}
        kind = data.get("kind")
        if kind == "group":
            # 2026-11-06 (owner report): "Game mods" and "TLOUKIT source"
            # forgot whether they were open, because group nodes had no key and
            # _fill_mods re-expanded them on every start.
            return "group|%s" % (data.get("path") or item.text(0))
        if kind in ("project", "folder", "mod", "import"):
            return "%s|%s" % (kind, data.get("path") or data.get("target") or "")
        if kind == "pak":
            return "pak|%s|%s" % (data.get("mod"), data.get("entry"))
        if kind == "material":
            parent = item.parent()
            pdata = parent.data(0, Qt.UserRole) or {} if parent else {}
            return "material|%s|%s|%s" % (pdata.get("mod"), pdata.get("entry"),
                                          data.get("material"))
        return ""

    def _expanded_keys(self):
        keys = []

        def walk(item):
            if item.isExpanded():
                key = self._item_key(item)
                if key:
                    keys.append(key)
            for i in range(item.childCount()):
                walk(item.child(i))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        return keys

    def _restore_expanded(self, keys):
        wanted = set(keys or [])
        # Only collapse groups when the saved state actually knows about groups;
        # otherwise a first start would close every group the user expects open.
        two_way = any(str(key).startswith("group|") for key in wanted)

        def walk(item):
            key = self._item_key(item)
            if key and key in wanted:
                item.setExpanded(True)
            elif two_way and str(key).startswith("group|"):
                item.setExpanded(False)
            for i in range(item.childCount()):
                walk(item.child(i))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))

    def state(self):
        return {"source": self.source_edit.text(),
                "split": list(self.split.sizes()),
                "tree_cols": [self.tree.columnWidth(i) for i in range(3)],
                "slot_cols": [self.table.columnWidth(i) for i in range(5)],
                "expanded": self._expanded_keys()}

    def apply_state(self, data):
        data = data or {}
        self._saved_expanded = [str(key) for key in (data.get("expanded") or [])]
        src = data.get("source")
        if src:
            self.source_edit.setText(str(src))
        for key, widths in (("tree_cols", 3), ("slot_cols", 5)):
            values = data.get(key)
            if not values or len(values) != widths:
                continue
            target = {"tree_cols": self.tree, "slot_cols": self.table}[key]
            for i, width in enumerate(values):
                try:
                    target.setColumnWidth(i, max(28, int(width)))
                except (TypeError, ValueError):
                    pass
        self._restore_expanded(self._saved_expanded or [])
        sizes = data.get("split")
        if sizes and len(sizes) == 3:
            try:
                left, middle, right = (int(sizes[0]), int(sizes[1]), int(sizes[2]))
            except (TypeError, ValueError):
                left = middle = right = 0
            # Settings written by an older layout can name sizes this build
            # cannot honour (a saved middle of 1000 px squeezed both side panes
            # to their minimums, measured 2026-11-06). Anything outside the
            # band the panes are designed for falls back to the defaults.
            if (300 <= left <= 500 and 360 <= middle <= 900
                    and 392 <= right <= 640):
                self._split_target = [left, middle, right]
                self._split_dragged = False
                self._place_split()

    def on_workspace_shown(self):
        # Rebuilding the tree would drop the open mod and re-read a 24 MB psarc
        # on every tab switch; the Refresh button is the explicit rescan.
        if self._mod_path is None or not self._mod_path.is_file():
            self.refresh_all()
