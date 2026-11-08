"""The material slot inspector: what a part's shader actually samples.

A replacement model brings three maps; a TLOU2 material has up to 31 slots, and
the rest are layer maps (mud, dust, snow, blood, burn, stitches, fabric blend)
drawn in the *original* mesh's UV space. Left alone they paint the old part's
details onto the new one — eyelets, stitching, panels.

This dialog exists so a modder can see that instead of guessing:

* every slot is listed with a plain-language name, its format and resolution;
* a slot whose texture another material also binds is marked **shared** and
  cannot be changed here — the key is the texture's identity, so replacing it
  would repaint that other material too (that is how a pair of shoes once
  turned Ellie's trousers green);
* the rest can be replaced with a file or blanked, and "Auto" fills in the
  sensible plan for the three maps a model actually brings.

The dialog only produces a plan; building stays in the Outfits view.
"""
import pathlib

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
import ui_theme as Theme

from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget)

KEEP = "keep"
REPLACE = "replace"
NEUTRALISE = "neutralise"

IMAGE_FILTER = "Images (*.png *.tga *.jpg *.jpeg *.bmp *.tif *.tiff)"


class MaterialSlotsDialog(QDialog):
    """Read and edit the texture slots of one pak's material."""

    def __init__(self, parent, pak_name, pak_data, material=None, suggestions=None,
                 source_sizes=None):
        super().__init__(parent)
        import pak_texture as PT
        self._PT = PT
        self._pak_name = pak_name
        self._data = pak_data
        self._suggestions = dict(suggestions or {})
        self._source_sizes = dict(source_sizes or {})
        self.rows = PT.material_report(pak_data, material)
        self.files = {}                 # fetch -> path chosen by the user
        self.actions = {}               # fetch -> KEEP / REPLACE / NEUTRALISE
        for row in self.rows:
            self.actions[row["fetch"]] = (
                KEEP if not row["editable"] else row["recommend"])
        self._apply_suggestions()
        self.setWindowTitle("Material slots — %s" % pathlib.Path(pak_name).name)
        self.resize(940, 620)
        self._build_ui()

    # ------------------------------------------------------------------- ui
    def _build_ui(self):
        root = QVBoxLayout(self)
        head = QLabel(
            "Every texture this material samples. <b>Shared</b> slots are also "
            "used by another material in the same pak — changing one would "
            "repaint that material too, so they are locked.\n"
            "A replacement model usually brings three maps: colour, surface "
            "relief and occlusion/roughness. <b>Auto</b> fills those in and "
            "blanks the layers that would otherwise draw the old part's "
            "details.")
        head.setWordWrap(True)
        root.addWidget(head)
        legend = QLabel(
            f"<span style='color:{Theme.color('success')}'>Green</span> — a slot that takes one of "
            "your maps (colour, relief, occlusion/roughness). "
            f"<span style='color:{Theme.color('danger')}'>Red</span> — a layer slot that can be "
            "blanked, otherwise it draws the old part's details. "
            f"<span style='color:{Theme.color('text_muted')}'>Grey</span> — shared with another "
            "material, locked.")
        legend.setObjectName("statusLegend")
        legend.setWordWrap(True)
        root.addWidget(legend)

        self.table = QTableWidget(len(self.rows), 5, self)
        self.table.setHorizontalHeaderLabels(
            ["Slot", "What it is", "Format", "Action", "File"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        head_view = self.table.horizontalHeader()
        head_view.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        head_view.setSectionResizeMode(1, QHeaderView.Stretch)
        head_view.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        head_view.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        head_view.setSectionResizeMode(4, QHeaderView.Stretch)

        for i, row in enumerate(self.rows):
            self.table.setItem(i, 0, QTableWidgetItem(str(row["slot"])))
            label = row["label"]
            if row["shared_with"]:
                label += "   (shared with %s)" % ", ".join(
                    s.split("/")[-1].split(":")[0] for s in row["shared_with"])
            item = QTableWidgetItem(label)
            if row["shared_with"]:
                item.setToolTip(
                    "This texture is bound by another material as well:\n  "
                    + "\n  ".join(row["shared_with"])
                    + "\nChanging it here is disabled — the key is the "
                      "texture's identity, so both materials would change.")
            self.table.setItem(i, 1, item)
            source = self._source_sizes.get(row["key"]) or (row["width"], row["height"])
            text = "%s  %dx%d" % (row["format"], source[0], source[1])
            if (source[0], source[1]) != (row["width"], row["height"]):
                text += "  (pak %dx%d)" % (row["width"], row["height"])
            self.table.setItem(i, 2, QTableWidgetItem(text))
            self._tint(i, row)
            self.table.setCellWidget(i, 3, self._combo(row))
            holder = QWidget()
            box = QHBoxLayout(holder)
            box.setContentsMargins(0, 0, 0, 0)
            button = QPushButton("Choose…")
            button.setEnabled(row["editable"])
            button.clicked.connect(lambda _=False, r=row: self._choose(r))
            box.addWidget(button)
            self.table.setCellWidget(i, 4, holder)
            self.table.setRowHeight(i, 26)
        root.addWidget(self.table, 1)

        buttons = QDialogButtonBox()
        self.btn_auto = QPushButton("Auto")
        self.btn_auto.setToolTip(
            "Colour, relief and occlusion/roughness are marked for replacement; "
            "the safe layer slots are blanked; shared slots are left alone.")
        self.btn_auto.clicked.connect(self._auto)
        buttons.addButton(self.btn_auto, QDialogButtonBox.ActionRole)
        self.btn_suggest = QPushButton("Use suggested maps")
        self.btn_suggest.setToolTip("Put the maps extracted from the Blender export "
                                    "into the matching slots")
        self.btn_suggest.setEnabled(bool(self._suggestions))
        self.btn_suggest.clicked.connect(self._use_suggestions)
        buttons.addButton(self.btn_suggest, QDialogButtonBox.ActionRole)
        self.btn_clear = QPushButton("Keep everything")
        self.btn_clear.clicked.connect(self._keep_all)
        buttons.addButton(self.btn_clear, QDialogButtonBox.ActionRole)
        buttons.addButton(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        self.btn_build = QPushButton("Build mod…")
        self.btn_build.setObjectName("primaryAction")
        self.btn_build.clicked.connect(self._accept_build)
        buttons.addButton(self.btn_build, QDialogButtonBox.AcceptRole)
        root.addWidget(buttons)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self._rebuild_table()
        if self._suggestions:
            self.status.setText(
                "Suggested maps from the export are already placed — check the "
                "green rows, then Build mod…")

    def _tint(self, index, row):
        """Green = takes a map, red = can be blanked, grey = shared."""
        if not row["editable"]:
            colour, text = QColor(Theme.color("info_bg")), QColor(Theme.color("text_muted"))
        elif row["recommend"] == REPLACE:
            colour, text = QColor(Theme.color("success_bg")), QColor(Theme.color("success"))
        elif row["recommend"] == NEUTRALISE:
            colour, text = QColor(Theme.color("danger_bg")), QColor(Theme.color("danger"))
        else:
            return
        for column in (0, 1, 2):
            item = self.table.item(index, column)
            if item is not None:
                item.setBackground(colour)
                item.setForeground(text)

    def _apply_suggestions(self):
        for row in self.rows:
            path = self._suggestions.get(row.get("role"))
            if path and row["editable"]:
                self.files[row["fetch"]] = str(path)
                self.actions[row["fetch"]] = REPLACE

    def _use_suggestions(self):
        self._apply_suggestions()
        self._rebuild_table()
        self._refresh_status()
        used = len([r for r in self.rows if r["editable"]
                    and self.files.get(r["fetch"])])
        self.status.setText("Suggested maps placed in %d slot(s)" % used)

    def _combo(self, row):
        combo = QComboBox()
        combo.addItem("Keep", KEEP)
        if row["editable"]:
            combo.addItem("Replace with file…", REPLACE)
            combo.addItem("Blank (no layer)", NEUTRALISE)
        combo.setCurrentIndex(max(0, combo.findData(self.actions[row["fetch"]])))
        combo.currentIndexChanged.connect(
            lambda _i, r=row, c=combo: self._set_action(r, c.currentData()))
        return combo

    # --------------------------------------------------------------- actions
    def _set_action(self, row, action):
        self.actions[row["fetch"]] = action
        if action == REPLACE and not self.files.get(row["fetch"]):
            self._choose(row)
        self._refresh_status()

    def _choose(self, row):
        start = self.files.get(row["fetch"], "")
        path, _ = QFileDialog.getOpenFileName(
            self, "Texture for slot %s — %s" % (row["slot"], row["label"]),
            str(pathlib.Path(start).parent) if start else "", IMAGE_FILTER)
        if not path:
            return
        self.files[row["fetch"]] = path
        self.actions[row["fetch"]] = REPLACE
        index = self.rows.index(row)
        combo = self.table.cellWidget(index, 3)
        combo.blockSignals(True)
        combo.setCurrentIndex(max(0, combo.findData(REPLACE)))
        combo.blockSignals(False)
        self.table.item(index, 1).setText(
            "%s   →  %s" % (row["label"], pathlib.Path(path).name))
        self._refresh_status()

    def _auto(self):
        for row in self.rows:
            if not row["editable"]:
                continue
            self.actions[row["fetch"]] = row["recommend"]
        self._refresh_status()
        missing = [r for r in self.rows
                   if r["recommend"] == REPLACE and not self.files.get(r["fetch"])]
        if missing:
            self.status.setText(
                "Auto marked %d slot(s) for replacement — choose a file for: %s"
                % (len(missing), ", ".join(r["label"] for r in missing[:4])))
        self._rebuild_table()

    def _keep_all(self):
        for row in self.rows:
            self.actions[row["fetch"]] = KEEP
        self.files.clear()
        self._rebuild_table()

    def _rebuild_table(self):
        for i, row in enumerate(self.rows):
            combo = self.table.cellWidget(i, 3)
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(self.actions[row["fetch"]])))
            combo.blockSignals(False)
            name = pathlib.Path(self.files.get(row["fetch"], "")).name
            text = row["label"]
            if row["shared_with"]:
                text += "   (shared with %s)" % ", ".join(
                    s.split("/")[-1].split(":")[0] for s in row["shared_with"])
            if name:
                text += "   →  " + name
            self.table.item(i, 1).setText(text)

    def _refresh_status(self):
        replace = [f for f, a in self.actions.items() if a == REPLACE]
        blank = [f for f, a in self.actions.items() if a == NEUTRALISE]
        ready = [f for f in replace if self.files.get(f)]
        self.status.setText(
            "%d replace (%d with a file), %d blank, %d kept"
            % (len(replace), len(ready), len(blank),
               len(self.actions) - len(replace) - len(blank)))

    # ------------------------------------------------------------------ plan
    def _accept_build(self):
        missing = self.missing_files()
        if missing:
            QMessageBox.information(
                self, "Material slots",
                "These slots are marked for replacement but have no file:\n  "
                + "\n  ".join(missing[:8]))
            return
        self.accept()

    def plan(self):
        """{'replace': {fetch: path}, 'neutralise': [fetch]} for the builder."""
        replace = {f: p for f, a in self.actions.items()
                   if a == REPLACE and (p := self.files.get(f))}
        blank = [f for f, a in self.actions.items() if a == NEUTRALISE]
        return {"replace": replace, "neutralise": blank}

    def missing_files(self):
        return [r["label"] for r in self.rows
                if self.actions[r["fetch"]] == REPLACE
                and not self.files.get(r["fetch"])]
