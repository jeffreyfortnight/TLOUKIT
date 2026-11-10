"""Outfits workspace — the exported outfits on disk, down to a single texture.

Left: every outfit that already has a published GLB. Middle: its parts (one PAK
each) and the meshes inside. Right: the material of the selected mesh with every
map it uses, a preview, and extract/replace for one PNG.

This is the replacement for the old Texture Browser: same job (look at a texture,
take it out, put it back), but tied to the export you actually made instead of a
global catalogue with its own selection model.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import time

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap

from PySide6.QtWidgets import (QFileDialog, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QPushButton, QSplitter,
                               QStackedWidget, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from empty_state import EmptyState


def _read_glb_json(path):
    """Read only the GLB JSON chunk; do not load large geometry buffers."""
    import struct
    path = pathlib.Path(path)
    with path.open("rb") as stream:
        header = stream.read(12)
        if len(header) != 12:
            raise ValueError("truncated GLB header")
        magic, version, total_length = struct.unpack("<4sII", header)
        if magic != b"glTF" or version != 2:
            raise ValueError("not a glTF 2.0 binary file")
        offset = 12
        while offset + 8 <= min(total_length, path.stat().st_size):
            chunk_header = stream.read(8)
            if len(chunk_header) != 8:
                break
            chunk_length, chunk_type = struct.unpack("<II", chunk_header)
            if offset + 8 + chunk_length > total_length:
                raise ValueError("GLB chunk exceeds declared file length")
            if chunk_type == 0x4E4F534A:
                raw = stream.read(chunk_length)
                return json.loads(raw.decode("utf-8"))
            stream.seek(chunk_length, os.SEEK_CUR)
            offset += 8 + chunk_length
    return {}


def _image_size(path):
    """PNG size from the IHDR header — no full decode for a 1-2k texture."""
    import struct
    try:
        with open(path, "rb") as f:
            head = f.read(33)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", head[16:24])
            return int(w), int(h)
    except Exception:
        pass
    pm = QPixmap(str(path))
    return (pm.width(), pm.height()) if not pm.isNull() else (0, 0)


def _bold(item):
    font = item.font(0)
    font.setBold(True)
    item.setFont(0, font)


def _pretty(material):
    head = str(material or "").split(",", 1)[0].split(":", 1)[0]
    parts = [p for p in head.split("/") if p]
    return " / ".join(parts[-2:]) if len(parts) >= 2 else (parts[-1] if parts else head)


class OutfitsView(QWidget):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self._outfits = []
        self._parts = {}
        self._materials = {}
        self._current_glb = None
        self._current_mesh = None
        self._current_part = None
        self._build()
        self.reload()

    # ---------------------------------------------------------------- build
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        head = QHBoxLayout()
        self.title = QLabel("Library")
        self.title.setObjectName("panelTitle")
        head.addWidget(self.title)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("hint")
        head.addWidget(self.subtitle)
        head.addStretch(1)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.clicked.connect(self.reload)
        head.addWidget(self.btn_refresh)
        self.btn_open_output = QPushButton("Open output folder")
        self.btn_open_output.clicked.connect(self.main.open_output)
        head.addWidget(self.btn_open_output)
        root.addLayout(head)


        split = QSplitter(Qt.Horizontal)
        self.split = split
        # An empty library is one sentence and one action, not three headed
        # tables with nothing under them.
        self.empty = EmptyState(
            "No exported assets yet",
            "Choose a look in Characters and press Export. Every part, mesh and "
            "texture of that export appears here, down to a single PNG.",
            "Open Characters",
            lambda: self.main.workspace.setCurrentIndex(0))
        self.center = QStackedWidget()
        self.center.addWidget(self.empty)
        self.center.addWidget(split)
        root.addWidget(self.center, 1)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter outfits…")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._fill_outfits)
        lv.addWidget(self.filter)
        self.list = QTreeWidget()
        self.list.setObjectName("assetTree")
        self.list.setHeaderLabels(["Outfit", "Kind", "When"])
        self.list.setRootIsDecorated(False)
        self.list.setAlternatingRowColors(True)
        # QTreeWidget stretches the LAST section by default, so any divider
        # drag was undone on the next layout pass — the owner's "the column
        # moves strangely" (2026-11-09). Only the outfit name takes the spare
        # width; Kind and When size themselves from their own text, so the
        # timestamp is never cut and no divider can be dragged at all.
        self.list.header().setStretchLastSection(False)
        self.list.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for _col in (1, 2):
            self.list.header().setSectionResizeMode(_col, QHeaderView.ResizeToContents)
        self.list.itemClicked.connect(self._pick_outfit)
        lv.addWidget(self.list, 1)
        left.setMinimumWidth(280)
        left.setMaximumWidth(460)
        split.addWidget(left)

        middle = QWidget()
        mv = QVBoxLayout(middle)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(6)
        self.parts_label = QLabel("Parts")
        self.parts_label.setObjectName("panelTitle")
        # Match the filter field above the outfit list; otherwise the two
        # header rows below them start at different heights.
        self.parts_label.setMinimumHeight(self.filter.sizeHint().height())
        mv.addWidget(self.parts_label)
        self.parts_hint = QLabel(
            "Choose an exported outfit on the left to browse its parts and textures.")
        self.parts_hint.setObjectName("hint")
        self.parts_hint.setWordWrap(True)
        self.parts = QTreeWidget()
        self.parts.setObjectName("assetTree")
        self.parts.setHeaderLabels(["Part / mesh", "Verts"])
        self.parts.setAlternatingRowColors(True)
        self.parts.header().setStretchLastSection(False)
        self.parts.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.parts.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.parts.itemClicked.connect(self._pick_mesh)
        mv.addWidget(self.parts, 1)
        # Below the table: above it, its height moved the header row out of
        # line with the outfit list on the left.
        mv.addWidget(self.parts_hint)
        split.addWidget(middle)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        self.mat_label = QLabel("Material")
        self.mat_label.setObjectName("panelTitle")
        self.mat_label.setMinimumHeight(self.filter.sizeHint().height())
        rv.addWidget(self.mat_label)
        self.mat_name = QLabel("Select a mesh")
        self.mat_name.setObjectName("hint")
        self.mat_name.setWordWrap(True)
        rv.addWidget(self.mat_name)
        self.thumb = QLabel()
        self.thumb.setMinimumHeight(180)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setObjectName("previewCanvas")
        self.thumb.setText("no map selected")
        rv.addWidget(self.thumb, 1)
        self.maps = QTreeWidget()
        self.maps.setObjectName("assetTree")
        self.maps.setHeaderLabels(["Map", "Resolution", "Size"])
        self.maps.setRootIsDecorated(False)
        self.maps.setAlternatingRowColors(True)
        self.maps.setMaximumHeight(200)
        self.maps.header().setStretchLastSection(False)
        self.maps.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for _col in (1, 2):
            self.maps.header().setSectionResizeMode(_col, QHeaderView.ResizeToContents)
        self.maps.itemClicked.connect(self._pick_map)
        rv.addWidget(self.maps)
        row = QGridLayout()
        row.setHorizontalSpacing(6)
        row.setVerticalSpacing(6)
        self.btn_extract = QPushButton("Extract PNG…")
        self.btn_extract.setToolTip("Save this map to a PNG you can edit")
        self.btn_extract.clicked.connect(self._extract)
        self.btn_extract.setEnabled(False)
        self.btn_replace = QPushButton("Replace PNG…")
        self.btn_replace.setObjectName("primaryAction")
        self.btn_replace.setToolTip("Copy an edited PNG over the exported one. The 3D preview "
                                    "updates after the GLB is rebuilt (stage C).")
        self.btn_replace.clicked.connect(self._replace)
        self.btn_replace.setEnabled(False)
        self.btn_folder = QPushButton("Open folder")
        self.btn_folder.setToolTip("Open the folder that holds this map")
        self.btn_folder.clicked.connect(self._open_folder)
        self.btn_folder.setEnabled(False)
        # 2026-11-05 (review): three buttons in one row were painted with an
        # ellipsis (170 px needed, 130 px given) in the 340-560 px right pane.
        row.addWidget(self.btn_extract, 0, 0)
        row.addWidget(self.btn_replace, 0, 1)
        row.addWidget(self.btn_folder, 1, 0, 1, 2)
        row.setColumnStretch(1, 1)
        rv.addLayout(row)
        self.note = QLabel("")
        self.note.setObjectName("hint")
        self.note.setWordWrap(True)
        rv.addWidget(self.note)
        right.setMinimumWidth(360)
        right.setMaximumWidth(560)
        split.addWidget(right)
        split.setSizes([340, 420, 400])
        split.setStretchFactor(1, 1)

    # ---------------------------------------------------------------- state
    def state(self):
        try:
            return {"split": list(self.split.sizes())}
        except Exception:
            return {}

    def apply_state(self, data):
        try:
            sizes = (data or {}).get("split")
            if sizes and len(sizes) == 3:
                # A saved 56-pixel browser column is unusable, and a saved size
                # above a pane's ceiling is worse: QSplitter stops the widget at
                # the ceiling and leaves the handle where the size was, i.e. a
                # dead gap beside the pane (the defect the owner hit in Mod
                # Build on 2026-11-09). Clamp into each pane's real band.
                wanted = [max(260, int(sizes[0])),
                          max(320, int(sizes[1])),
                          max(360, int(sizes[2]))]
                for i in range(3):
                    pane = self.split.widget(i)
                    wanted[i] = min(wanted[i], pane.maximumWidth())
                self.split.setSizes(wanted)
            # Column widths are not restored any more: the outfit name stretches
            # and Kind/When size themselves from their own text.
        except Exception:
            pass

    # ---------------------------------------------------------------- data
    def _output_base(self):
        return pathlib.Path(self.main.paths.get("output_game") or "")

    def scan(self):
        """Every published export, not one per outfit name.

        The same outfit can be exported several times and with different
        recipes (GLB only, .blend scene, Standard scene). Collapsing them by
        name hid that, so each job is listed with its kind and time.
        """
        bases = [self._output_base()]
        try:
            import project_store as PS
            for entry in PS.list_projects(self.main.paths):
                bases.append(PS.folders(entry["path"])["source"])
        except Exception:
            pass
        found = {}
        for base in bases:
            if not base.is_dir():
                continue
            for glb in list(base.glob("*/characters/*/assets/GLB/models/*.glb")) + \
                    list(base.glob("*/archives/*/assets/GLB/models/*.glb")):
                st = glb.stat()
                assets = glb.parent.parent.parent
                kinds = []
                if (assets / "scene.blend").is_file():
                    kinds.append("blend")
                if (assets / "Standard" / glb.stem).is_dir():
                    kinds.append("standard")
                if not kinds:
                    kinds.append("glb")
                job = glb.parents[5].name if len(glb.parents) > 5 else ""
                key = (glb.stem, str(glb.parent))
                found[key] = {"name": glb.stem, "glb": glb, "mtime": st.st_mtime,
                              "size": st.st_size, "kind": " + ".join(kinds),
                              "job": job}
        return sorted(found.values(), key=lambda x: x["mtime"], reverse=True)

    def reload(self):
        """Full disk rescan (Refresh button, first show)."""
        self._outfits = self.scan()
        self._last_scan_at = time.monotonic()
        self._fill_outfits(force_reload=True)
        self.subtitle.setText("%d exported asset(s) on disk · mods live in Mod Build"
                              % len(self._outfits))

    def _fill_outfits(self, *_, force_reload=False):
        selected_path = str(self._current_glb) if self._current_glb else ""
        needle = (self.filter.text() or "").strip().casefold()
        self.list.clear()
        selected_item = None
        for o in self._outfits:
            if needle and needle not in o["name"].casefold():
                continue
            job = o.get("job") or ""
            when = (f"{job[:10]} {job[11:13]}:{job[13:15]}"
                    if len(job) >= 15 else job)
            item = QTreeWidgetItem([o["name"], o.get("kind", "glb"), when])
            item.setData(0, Qt.UserRole, o)
            item.setToolTip(0, str(o.get("glb", "")))
            self.list.addTopLevelItem(item)
            if selected_path and str(o.get("glb")) == selected_path:
                selected_item = item

        if selected_item is not None:
            self.list.setCurrentItem(selected_item)
            if force_reload or str(self._current_glb) != selected_path:
                self._pick_outfit(selected_item)
        elif self._current_glb is not None:
            self._clear_outfit("No matching export is visible. Change the filter or choose another outfit.")
        elif not self._outfits:
            self._clear_outfit(
                "No exports yet. Go to Characters, choose a look and select Export. "
                "Your exported outfits will appear here.")
        else:
            self._clear_outfit("Choose an exported outfit on the left to browse its parts and textures.")
        self.center.setCurrentWidget(self.empty if not self._outfits else self.split)

    def _clear_outfit(self, hint):
        self._current_glb = None
        self._current_mesh = None
        self._current_part = None
        self._parts = {}
        self._materials = {}
        self.parts.clear()
        self.parts_label.setText("Parts")
        self.parts_hint.setText(hint)
        self.parts_hint.show()
        self.title.setText("Library")
        self.mat_name.setText("Select a mesh")
        self.maps.clear()
        self.thumb.setPixmap(QPixmap())
        self.thumb.setText("no map selected")
        self.note.clear()
        self._update_map_actions()

    def _pick_outfit(self, item, _col=0):
        o = item.data(0, Qt.UserRole) or {}
        glb = o.get("glb")
        if not glb:
            return
        self._current_glb = pathlib.Path(glb)
        self._load_outfit(self._current_glb)
        self.title.setText(f"{o.get('name', 'Outfit')} · {o.get('kind', 'glb')}")

    def _load_outfit(self, glb):
        self._parts = {}
        self._materials = {}
        self._current_mesh = None
        self._current_part = None
        self._clear_mesh_details("Select a mesh")
        assets = glb.parent.parent.parent          # .../assets
        parts_dir = assets / "GLB" / "parts" / "LOD0"
        mats_file = glb.with_suffix(".materials.json")
        mat_by_mesh = {}
        if mats_file.is_file():
            try:
                data = json.loads(mats_file.read_text(encoding="utf-8"))
                for m in data.get("meshes") or []:
                    mat_by_mesh[m.get("mesh")] = m
            except Exception:
                pass
        self.parts.clear()
        for part in sorted(parts_dir.glob("*.glb")) if parts_dir.is_dir() else []:
            try:
                j = _read_glb_json(part)
            except Exception:
                continue
            meshes = [m.get("name") for m in j.get("meshes", []) if m.get("name")]
            verts = {}
            for m in j.get("meshes", []):
                total = 0
                for pr in m.get("primitives", []):
                    acc = j.get("accessors", [])[pr["attributes"].get("POSITION", -1)] \
                        if pr.get("attributes") else {}
                    total += int(acc.get("count") or 0)
                verts[m.get("name")] = total
            top = QTreeWidgetItem([part.stem, f"{sum(verts.values()):,}"])
            top.setData(0, Qt.UserRole, {"part": part.stem})
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            for name in meshes:
                child = QTreeWidgetItem([name, f"{verts.get(name, 0):,}"])
                child.setData(0, Qt.UserRole, {"mesh": name, "part": part.stem})
                top.addChild(child)
                self._materials[(part.stem, name)] = mat_by_mesh.get(name, {})
            self.parts.addTopLevelItem(top)
        self.parts.collapseAll()
        count = self.parts.topLevelItemCount()
        self.parts_label.setText(f"Parts ({count})")
        if count:
            self.parts_hint.hide()
        else:
            self.parts_hint.setText(
                "No per-part LOD0 GLBs were found in this export. Re-export the outfit "
                "with the current exporter to browse individual parts.")
            self.parts_hint.show()

    def _clear_mesh_details(self, prompt="Select a mesh"):
        self._current_mesh = None
        self.maps.clear()
        self.mat_name.setText(prompt)
        self.thumb.setPixmap(QPixmap())
        self.thumb.setText("no map selected")
        self.note.setText("")
        self._update_map_actions()

    def _update_map_actions(self):
        data = self._selected_map() if hasattr(self, "maps") else {}
        path = pathlib.Path(data.get("path") or "") if data.get("path") else None
        exists = bool(path and path.is_file())
        self.btn_extract.setEnabled(exists)
        self.btn_replace.setEnabled(exists)
        folder = path.parent if path else (self._current_glb.parent.parent if self._current_glb else None)
        self.btn_folder.setEnabled(bool(folder and folder.is_dir()))

    def _pick_mesh(self, item, _col=0):
        data = item.data(0, Qt.UserRole) or {}
        mesh = data.get("mesh")
        part = data.get("part")
        self._current_part = part
        if not mesh:
            self._clear_mesh_details(
                "Select a mesh inside this part" if item.childCount() else "This part has no mesh entries")
            item.setExpanded(not item.isExpanded())
            return
        self._current_mesh = mesh
        rec = self._materials.get((part, mesh)) or {}
        self.mat_name.setText(f"{_pretty(rec.get('material'))}\n{mesh}")
        self.maps.clear()
        self.thumb.setPixmap(QPixmap())
        self.thumb.setText("no map selected")
        for role, rel in (rec.get("maps") or {}).items():
            path = self._resolve(rel)
            size = ""
            res = ""
            if path and path.is_file():
                size = f"{path.stat().st_size // 1024} KB"
                w, h = _image_size(path)
                if w and h:
                    res = f"{w}×{h}"
            it = QTreeWidgetItem([role, res, size])
            it.setData(0, Qt.UserRole, {"role": role, "path": str(path) if path else "",
                                        "rel": rel})
            self.maps.addTopLevelItem(it)
        self.note.setText("" if rec else "No material record for this mesh.")
        if self.maps.topLevelItemCount():
            self.maps.setCurrentItem(self.maps.topLevelItem(0))
            self._pick_map(self.maps.topLevelItem(0))
        else:
            self._update_map_actions()

    def _resolve(self, rel):
        if not rel or not self._current_glb:
            return None
        base = self._current_glb.parent.parent      # .../assets/GLB
        p = (base / str(rel).replace("\\", "/")).resolve()
        return p if p.is_file() else None

    def _pick_map(self, item, _col=0):
        data = item.data(0, Qt.UserRole) or {}
        path = data.get("path")
        if not path or not pathlib.Path(path).is_file():
            self.thumb.setText("file missing")
            self.thumb.setPixmap(QPixmap())
            self._update_map_actions()
            return
        pm = QPixmap(path)
        if pm.isNull():
            self.thumb.setText("cannot preview this file")
            self._update_map_actions()
            return
        self.thumb.setPixmap(pm.scaled(self.thumb.width() or 320, 320,
                                       Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self._update_map_actions()

    # ------------------------------------------------------------- actions
    def _selected_map(self):
        item = self.maps.currentItem()
        return (item.data(0, Qt.UserRole) or {}) if item else {}

    def _extract(self):
        data = self._selected_map()
        path = data.get("path")
        if not path:
            self.note.setText("Pick a map first.")
            return
        src = pathlib.Path(path)
        material_rec = self._materials.get((self._current_part, self._current_mesh)) or {}
        stem = f"{_pretty(material_rec.get('material')).replace(' / ', '_')}__{data.get('role')}"
        target, _ = QFileDialog.getSaveFileName(self, "Save texture", f"{stem}.png",
                                                "PNG image (*.png)")
        if not target:
            return
        try:
            shutil.copy2(src, target)
        except OSError as ex:
            # a PNG opened in an editor is write-locked on Windows; the slot
            # must report instead of raising unhandled
            self.note.setText(f"Save failed: {ex}")
            self.main.log_msg("ERROR", f"save PNG: {ex}")
            return
        self.note.setText(f"Saved {target}")

    def _replace(self):
        data = self._selected_map()
        path = data.get("path")
        if not path:
            self.note.setText("Pick a map first.")
            return
        src, _ = QFileDialog.getOpenFileName(self, "Replace texture", "", "Images (*.png *.tga *.jpg)")
        if not src:
            return
        # The export may hard-link identical textures (see dedupe.py), so a file
        # must be REPLACED, not overwritten in place — otherwise every link to it
        # would change too.
        try:
            os.unlink(path)
        except OSError as ex:
            self.note.setText(f"Replace failed: the file is locked (open in an editor?): {ex}")
            self.main.log_msg("ERROR", f"replace PNG: {ex}")
            return
        try:
            shutil.copy2(src, path)
        except OSError as ex:
            self.note.setText(f"Replace failed: {ex}")
            self.main.log_msg("ERROR", f"replace PNG: {ex}")
            return
        self.note.setText("Replaced in the export. Re-export or rebuild the GLB to "
                          "refresh the 3D preview.")
        self.main.log_msg("INFO", f"texture replaced: {path}")

    def _open_folder(self):
        data = self._selected_map()
        path = data.get("path")
        target = pathlib.Path(path).parent if path else (
            self._current_glb.parent.parent if self._current_glb else None)
        if target and target.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    # -------------------------------------------------------------- hooks
    def on_workspace_shown(self):
        # 2026-11-05 (review): every tab switch did a full disk rescan; within
        # two seconds the cached list is as honest as a fresh one, and the
        # Refresh button still forces a real rescan
        if time.monotonic() - getattr(self, "_last_scan_at", 0.0) < 2.0:
            self._fill_outfits()
            return
        self.reload()
