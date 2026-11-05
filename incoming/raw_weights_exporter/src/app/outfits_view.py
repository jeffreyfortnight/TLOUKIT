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

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget, QProgressBar)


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


def _pretty(material):
    head = str(material or "").split(",", 1)[0].split(":", 1)[0]
    parts = [p for p in head.split("/") if p]
    return " / ".join(parts[-2:]) if len(parts) >= 2 else (parts[-1] if parts else head)


def _build_mod_job(glb, out, slot_plan=None, lods=False, white=True,
                   progress=None, cancel=None, log=None):
    """Job worker: no Qt widgets or mutable UI state are touched here."""
    import game_locator as GL
    from game_mod import build_mod
    root, _detail = GL.detect_root("")
    return build_mod(
        glb, out, root,
        log=(lambda message: log("INFO", message)) if log else (lambda _message: None),
        slot_plan=slot_plan, lods=lods,
        vertex_colour="white" if white else "nearest",
        progress=progress, cancel=cancel)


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
        self._build_busy = False
        self._build_job = None
        self._build()
        self.reload()

    # ---------------------------------------------------------------- build
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        head = QHBoxLayout()
        self.title = QLabel("Outfits")
        self.title.setObjectName("panelTitle")
        head.addWidget(self.title)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("hint")
        head.addWidget(self.subtitle)
        head.addStretch(1)
        self.btn_build_mod = QPushButton("Build mod…")
        self.btn_build_mod.setObjectName("primaryAction")
        self.btn_build_mod.setToolTip(
            "Turn the Bridge export (.glb, or .tloumesh for more than four\n"
            "influences per vertex) into a .psarc the game can load\n"
            "(replaces the game submesh named in the export)")
        self.btn_build_mod.clicked.connect(self._build_mod)
        head.addWidget(self.btn_build_mod)
        self.btn_materials = QPushButton("Materials…")
        self.btn_materials.setToolTip(
            "See every texture slot the replaced part's material samples, and\n"
            "choose what to do with each one. Shared slots are locked, because\n"
            "the same texture is bound by another material.")
        self.btn_materials.clicked.connect(self._open_materials)
        head.addWidget(self.btn_materials)
        self.chk_lods = QCheckBox("LODs")
        self.chk_lods.setToolTip(
            "Also replace LOD1-3 with meshes generated from yours.\n"
            "Without it the original part reappears as soon as the camera\n"
            "pulls back.")
        self.chk_lods.setChecked(bool(self.main.cfg.get("build_lods", True)))
        head.addWidget(self.chk_lods)
        self.chk_white = QCheckBox("White vertex colour")
        self.chk_white.setToolTip(
            "Write neutral white into the vertex-colour stream instead of\n"
            "copying the original part's baked occlusion. For a foreign mesh\n"
            "the copied values draw a ghost of the old detail (shoe laces,\n"
            "stitching) — white removes it. Turn off only when the\n"
            "replacement is a lightly edited copy of the original mesh and\n"
            "you want to keep its baked shading.")
        self.chk_white.setChecked(bool(self.main.cfg.get("build_white", True)))
        head.addWidget(self.chk_white)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.clicked.connect(self.reload)
        head.addWidget(self.btn_refresh)
        self.btn_open_output = QPushButton("Open output folder")
        self.btn_open_output.clicked.connect(self.main.open_output)
        head.addWidget(self.btn_open_output)
        root.addLayout(head)

        self.job_row = QWidget()
        job_layout = QHBoxLayout(self.job_row)
        job_layout.setContentsMargins(2, 0, 2, 0)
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
        root.addWidget(self.job_row)
        self.job_row.hide()

        split = QSplitter(Qt.Horizontal)
        self.split = split
        root.addWidget(split, 1)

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
        self.list.setColumnWidth(0, 150)
        self.list.setColumnWidth(1, 80)
        self.list.setColumnWidth(2, 95)
        self.list.itemClicked.connect(self._pick_outfit)
        lv.addWidget(self.list, 1)
        split.addWidget(left)

        middle = QWidget()
        mv = QVBoxLayout(middle)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(6)
        self.parts_label = QLabel("Parts")
        self.parts_label.setObjectName("panelTitle")
        mv.addWidget(self.parts_label)
        self.parts_hint = QLabel(
            "Choose an exported outfit on the left to browse its parts and textures.")
        self.parts_hint.setObjectName("hint")
        self.parts_hint.setWordWrap(True)
        mv.addWidget(self.parts_hint)
        self.parts = QTreeWidget()
        self.parts.setObjectName("assetTree")
        self.parts.setHeaderLabels(["Part / mesh", "Verts"])
        self.parts.setAlternatingRowColors(True)
        self.parts.setColumnWidth(0, 320)
        self.parts.setColumnWidth(1, 70)
        self.parts.itemClicked.connect(self._pick_mesh)
        mv.addWidget(self.parts, 1)
        split.addWidget(middle)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        self.mat_label = QLabel("Material")
        self.mat_label.setObjectName("panelTitle")
        rv.addWidget(self.mat_label)
        self.mat_name = QLabel("Select a mesh")
        self.mat_name.setObjectName("hint")
        self.mat_name.setWordWrap(True)
        rv.addWidget(self.mat_name)
        self.thumb = QLabel()
        self.thumb.setMinimumHeight(180)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet("QLabel { background:#191b1e; border:1px solid #353b43;"
                                 " border-radius:6px; color:#7d858f; }")
        self.thumb.setText("no map selected")
        rv.addWidget(self.thumb, 1)
        self.maps = QTreeWidget()
        self.maps.setObjectName("assetTree")
        self.maps.setHeaderLabels(["Map", "Resolution", "Size"])
        self.maps.setRootIsDecorated(False)
        self.maps.setAlternatingRowColors(True)
        self.maps.setMaximumHeight(200)
        self.maps.setColumnWidth(0, 110)
        self.maps.setColumnWidth(1, 90)
        self.maps.setColumnWidth(2, 70)
        self.maps.itemClicked.connect(self._pick_map)
        rv.addWidget(self.maps)
        row = QHBoxLayout()
        self.btn_extract = QPushButton("Extract PNG…")
        self.btn_extract.clicked.connect(self._extract)
        self.btn_extract.setEnabled(False)
        self.btn_replace = QPushButton("Replace PNG…")
        self.btn_replace.setToolTip("Copy an edited PNG over the exported one. The 3D preview "
                                    "updates after the GLB is rebuilt (stage C).")
        self.btn_replace.clicked.connect(self._replace)
        self.btn_replace.setEnabled(False)
        self.btn_folder = QPushButton("Open folder")
        self.btn_folder.clicked.connect(self._open_folder)
        self.btn_folder.setEnabled(False)
        row.addWidget(self.btn_extract)
        row.addWidget(self.btn_replace)
        row.addWidget(self.btn_folder)
        rv.addLayout(row)
        self.note = QLabel("")
        self.note.setObjectName("hint")
        self.note.setWordWrap(True)
        rv.addWidget(self.note)
        split.addWidget(right)
        split.setSizes([340, 420, 400])
        split.setStretchFactor(1, 1)

    # ---------------------------------------------------------------- state
    def state(self):
        try:
            return {"split": list(self.split.sizes()),
                    "cols": [self.list.columnWidth(i) for i in range(3)]}
        except Exception:
            return {}

    def apply_state(self, data):
        try:
            sizes = (data or {}).get("split")
            if sizes and len(sizes) == 3:
                self.split.setSizes([int(x) for x in sizes])
            cols = (data or {}).get("cols")
            if cols and len(cols) == 3:
                for i, width in enumerate(cols):
                    self.list.setColumnWidth(i, int(width))
        except Exception:
            pass


    # ------------------------------------------------------------- build mod
    def _game_mods_dir(self):
        """<game>/mods when it exists, otherwise the game root."""
        try:
            import game_locator as GL
            root, _detail = GL.detect_root("")
            game = pathlib.Path(root).parents[2]      # build/pc/main -> game root
            mods = game / "mods"
            return mods if mods.is_dir() else game
        except Exception:
            return pathlib.Path(self.main.paths.get("output_game") or ".")

    @staticmethod
    def _bridge_targets(path):
        """Every Bridge target identity in an edited Bridge export.

        One target is the classic single-part export; several mean the user
        marked multiple meshes in the Bridge add-on and wants one mod that
        replaces them all (the builder groups them by pak). Source part GLBs
        under parts/LOD0 are never valid inputs. Both containers the add-on
        writes are accepted: `.glb` (JSON chunk) and `.tloumesh` (header only —
        the geometry blob is never read here, the scan visits many files).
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
        """Return the newest Bridge export (GLB or .tloumesh) with a target."""
        candidates = []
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

    def _selected_part_source(self):
        """(part GLB, mesh name) for the selected Outfits tree mesh."""
        if not (self._current_glb and self._current_part and self._current_mesh):
            return None
        assets = self._current_glb.parent.parent.parent
        part_glb = assets / "GLB" / "parts" / "LOD0" / (self._current_part + ".glb")
        if not part_glb.is_file():
            return None
        return part_glb, self._current_mesh

    @staticmethod
    def _same_mod_target(candidate, source_extras):
        """Whether a Bridge GLB targets this PAK submesh (among its targets)."""
        try:
            expected = (str(source_extras.get("source_pak", "")).casefold(),
                        int(source_extras.get("source_submesh", -1)))
        except (TypeError, ValueError):
            return False
        return expected in OutfitsView._bridge_targets(candidate)

    def _matching_bridge_glb(self, source_extras):
        """Find the newest Bridge export matching a part's exact identity."""
        candidates = []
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
                if self._same_mod_target(path, source_extras):
                    valid.append(path)
            except OSError:
                continue
        return max(valid, key=lambda p: p.stat().st_mtime) if valid else None

    def _open_materials(self):
        """Inspect the selected part's source material, then build from Bridge GLB."""
        from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox
        import game_mod as GM
        import game_locator as GL
        from materials_dialog import MaterialSlotsDialog

        selected = self._selected_part_source()
        mesh_name = None
        contextual_part = bool(selected)
        if selected:
            source_glb, mesh_name = selected
        elif self._current_mesh:
            QMessageBox.warning(
                self, "Materials",
                "The selected part GLB was not found under parts/LOD0. "
                "Re-export this outfit, then select the mesh again.")
            return
        else:
            default_glb = self._default_glb()
            source, _ = QFileDialog.getOpenFileName(
                self, "Choose a TLOUKIT Bridge export",
                str(default_glb) if default_glb else "",
                "TLOUKIT Bridge export (*.glb *.tloumesh)")
            if not source:
                return
            source_glb = pathlib.Path(source)

        try:
            if pathlib.Path(source_glb).suffix.lower() == ".tloumesh":
                # the raw container carries no node selection: it is one target
                found = GM.read_raw_mesh(source_glb)
                if len(found) != 1:
                    raise ValueError("choose a single-target .tloumesh export")
                mesh = found[0]
            else:
                mesh = GM.read_glb_mesh(source_glb, mesh_name=mesh_name,
                                        require_target=not contextual_part)
            source_extras = mesh["extras"] or {}
            pak_name = source_extras.get("source_pak")
            if not pak_name:
                raise ValueError("the GLB has no source_pak extra")
            if not contextual_part and len(self._bridge_targets(source_glb)) != 1:
                raise ValueError("choose a single-target TLOUKIT Bridge GLB, not an assembly preview")
            root, _detail = GL.detect_root("")
            # find_pak logs one string; Main.log_msg wants (level, text). Passing
            # the bound method raised TypeError on the first successful lookup,
            # so Materials... never reached the dialog.
            pak_path, pak_data = GM.find_pak(
                root, pak_name, log=lambda message: self.main.log_msg("INFO", message))
            submesh = int(source_extras.get("source_submesh", 0))
            material = GM._material_of_submesh(pak_data, submesh)
        except Exception as ex:
            QMessageBox.warning(self, "Materials", "%s: %s" % (type(ex).__name__, ex))
            return

        dlg = MaterialSlotsDialog(self, pak_path, pak_data, material)
        if dlg.exec() != QDialog.Accepted:
            return

        # The part GLB above identifies the vanilla material only. Building a
        # mod from it would restore the unedited geometry. Use a matching Bridge
        # export; if one is absent, ask for it and validate its source identity.
        bridge_glb = (self._matching_bridge_glb(source_extras)
                      if contextual_part else pathlib.Path(source_glb))
        if bridge_glb is None:
            chosen, _ = QFileDialog.getOpenFileName(
                self, "Choose edited Bridge export for this part",
                str(self._default_glb() or ""),
                "TLOUKIT Bridge export (*.glb *.tloumesh)")
            if not chosen:
                return
            bridge_glb = pathlib.Path(chosen)
            if not self._same_mod_target(bridge_glb, source_extras):
                QMessageBox.warning(
                    self, "Materials",
                    "This Bridge GLB targets a different PAK/submesh. "
                    "Choose an edited export for the selected part.")
                return

        out, _ = QFileDialog.getSaveFileName(
            self, "Save mod",
            str(self._game_mods_dir() / (bridge_glb.stem + ".psarc")),
            "PSARC (*.psarc)")
        if not out:
            return
        # The plan belongs to this part; the Bridge GLB may carry several
        # targets, and the others keep their vanilla materials.
        keyed_plan = {"targets": {
            "%s|%s" % (str(source_extras.get("source_pak", "")).casefold(),
                       int(source_extras.get("source_submesh", 0))): dlg.plan()}}
        self._run_build(bridge_glb, out, slot_plan=keyed_plan)

    def _build_mod(self):
        from PySide6.QtWidgets import QFileDialog
        default_glb = self._default_glb()
        glb, _ = QFileDialog.getOpenFileName(
            self, "Bridge export from the TLOUKIT add-on",
            str(default_glb) if default_glb else "",
            "TLOUKIT Bridge export (*.glb *.tloumesh)")
        if not glb:
            return
        targets = self._bridge_targets(glb)
        if not targets:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, "Build mod",
                "Choose an export made by the TLOUKIT Bridge add-on "
                "(selection.glb or selection.tloumesh). "
                "An assembled outfit preview is not a safe replacement input.")
            return
        out, _ = QFileDialog.getSaveFileName(
            self, "Save mod", str(self._game_mods_dir() / (pathlib.Path(glb).stem + ".psarc")),
            "PSARC (*.psarc)")
        if not out:
            return
        if len(targets) > 1 and not self._confirm_multi(targets):
            return
        self._run_build(glb, out)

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

    def _run_build(self, glb, out, slot_plan=None):
        """Run the mod builder as a normal app Job (progress + cancellation)."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        from jobs import Job

        if getattr(self.main, "job", None) is not None:
            QMessageBox.information(self, "Build mod", "Another operation is already running.")
            return
        if not self._bridge_targets(glb):
            QMessageBox.warning(
                self, "Build mod",
                "This is not a TLOUKIT Bridge export (.glb or .tloumesh). "
                "Choose an edited part export, not the assembled outfit preview.")
            return
        lods = bool(self.chk_lods.isChecked())  # snapshot on the UI thread
        self.main.cfg["build_lods"] = lods
        white = bool(self.chk_white.isChecked())  # snapshot on the UI thread
        self.main.cfg["build_white"] = white
        try:
            self.main._save_timer.start()
        except Exception:
            pass

        self._active_build_glb = str(glb)
        job = Job(_build_mod_job, str(glb), str(out), slot_plan, lods, white)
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
        for widget in (self.btn_build_mod, self.btn_materials,
                       self.btn_refresh, self.chk_lods):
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
            QMessageBox.warning(self, "Build mod", "The builder finished without producing a mod file.")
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
        if len(targets) > 1:
            lines = "\n".join(
                "%s · submesh %s: %d verts%s"
                % (t.get("pak", "?"), t.get("submesh"), t.get("nv", 0),
                   ", LODs" if t.get("lods") else "")
                for t in targets[:14])
            more = "\n…" if len(targets) > 14 else ""
            QMessageBox.information(
                self, "Build mod",
                "Mod written:\n%s\n\n%d targets replaced:\n%s%s\n%.1f MB" % (
                    mod_path, len(targets), lines, more,
                    stats.get("mod_bytes", 0) / 2 ** 20))
            return
        siblings = stats.get("siblings") or []
        extra = ("\n\nNot replaced: %d other LOD submesh(es) of the same part\n"
                 "(they still show the original geometry at distance)."
                 % len(siblings)) if siblings else ""
        QMessageBox.information(
            self, "Build mod",
            "Mod written:\n%s\n\n%s\n%d verts, %d indices, %.1f MB%s" % (
                mod_path, stats.get("submesh", ""), stats.get("nv", 0),
                stats.get("ni", 0), stats.get("mod_bytes", 0) / 2 ** 20, extra))
        self.reload()

    # ---------------------------------------------------------------- data
    def _output_base(self):
        return pathlib.Path(self.main.paths.get("output_game") or "")

    def scan(self):
        """Every published export, not one per outfit name.

        The same outfit can be exported several times and with different
        recipes (GLB only, .blend scene, Standard scene). Collapsing them by
        name hid that, so each job is listed with its kind and time.
        """
        base = self._output_base()
        found = {}
        if not base.is_dir():
            return []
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
        self._outfits = self.scan()
        self._fill_outfits(force_reload=True)
        self.subtitle.setText(f"{len(self._outfits)} exported outfit(s) on disk")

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
        self.title.setText("Outfits")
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
        shutil.copy2(src, target)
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
        except OSError:
            pass
        shutil.copy2(src, path)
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
        self.reload()
