"""TLOUKIT — main window (M1/M2 + UI repair).
Rules enforced here:
- Widgets are touched ONLY on the UI thread. Worker results arrive via
  QueuedConnection slots and are re-validated (item may be gone after filter).
- Expand arrow only expands/collapses. Checkboxes are separate. No placeholder
  checkbox. No duplicate children (per-archive state machine). Leaves have no arrow.
- One bad archive never kills the app: every parse is try/except with Failed status.
- Extraction never removes catalog rows; statuses Not extracted/Extracted/Partial/Failed/Outdated.
- Single settings.json. Offline. No fake Success.
"""
import json
import pathlib
import sys
import time

from PySide6.QtCore import Qt, QTimer, Slot, QUrl, QSignalBlocker
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QMenu, QPushButton, QSplitter, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget, QProgressBar, QTextEdit,
    QToolBar, QStatusBar, QToolButton, QGroupBox, QHeaderView, QTabWidget,
)

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import settings as S
import cache_ops as CO
import export_dialog as ED
import i18n as I
import game_locator as GL
import mods_index as MI
import psarc_adapter as PA
import search_index as SI
import extract_state as ES
import output_layout as OL
import tree_paths as TP
import skeleton_candidates as SC
from selection_index import ArchiveSelectionIndex
from jobs import Job

COLS = ["name", "type", "size", "children", "source", "status"]
COL_H_EN = {"name": "Name", "type": "Type", "size": "Size", "children": "Children",
            "source": "Source", "status": "Status"}
SEARCH_CAP = 200       # matched children shown per archive


def _size_bytes(size):
    """Human-readable size for tree cells and the Details pane."""
    size = int(size or 0)
    if size >= 2 ** 30:
        return "%.2f GB" % (size / 2 ** 30)
    if size >= 2 ** 20:
        return "%.1f MB" % (size / 2 ** 20)
    return "%d KB" % max(1, size // 1024)
CHILD_CAP = 10000      # one PSARC in this game has 8004 TOC entries; show the full known archive
EXPAND_PERSIST_CAP = 200
CHECK_PERSIST_CAP = 100000

QSS = """
/* TLOUKIT theme — one neutral surface scale, one steel-blue accent.
   Rules of the system: hairline borders, generous padding, one accent
   reserved for the primary action and the active tab/selection. */

QWidget { background: #17191c; color: #e8ebee; font-family: "Segoe UI"; font-size: 12px; }
QMainWindow, QDialog { background: #17191c; }

/* ---- surfaces ---- */
QToolBar#mainToolbar { background: #1c1f23; border: none; border-bottom: 1px solid #2b3036; spacing: 6px; padding: 8px 10px; }
QStatusBar { background: #1c1f23; color: #9aa2ac; border-top: 1px solid #2b3036; }
QTabWidget::pane { border: 1px solid #2b3036; border-radius: 0 0 4px 4px; top: -1px; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: #9aa2ac; padding: 10px 20px; border-bottom: 2px solid transparent; font-weight: 600; }
QTabBar::tab:hover { color: #cfd5dc; }
QTabBar::tab:selected { color: #f2f5f8; border-bottom: 2px solid #6f8fb2; }

/* ---- text ---- */
QLabel { color: #c9cfd7; background: transparent; }
/* 2026-11-05 (review): QLabel#title was removed — no widget ever set that
   objectName, so the rule was dead CSS. panelTitle is the one title style. */
QLabel#panelTitle { color: #eef0f3; font-size: 13px; font-weight: 600; padding: 3px 1px; }
QLabel#hint { color: #8a919b; font-size: 11px; }

/* ---- inputs ---- */
QLineEdit { background: #121417; color: #edf0f3; border: 1px solid #30353c; border-radius: 5px; padding: 7px 10px; selection-background-color: #3d4a5a; }
QLineEdit:hover { border-color: #3d444c; }
QLineEdit:focus { border: 1px solid #6f8fb2; }
QTextEdit, QPlainTextEdit { background: #121417; color: #d3d8de; border: 1px solid #2b3036; border-radius: 5px; padding: 6px; selection-background-color: #3d4a5a; }
QTextEdit#detailsPane, QTextEdit#activityLog { background: #121417; color: #d8dce1; border: 1px solid #2b3036; }
QComboBox { background: #23272c; color: #e6e9ed; border: 1px solid #31363d; border-radius: 5px; padding: 6px 10px; min-height: 20px; }
QComboBox:hover { border-color: #3d444c; }
QComboBox:focus { border-color: #6f8fb2; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: none; border-left: 4px solid transparent; border-right: 4px solid transparent; border-top: 5px solid #8a919b; margin-right: 8px; }
QComboBox QAbstractItemView { background: #1e2126; color: #e8eaed; selection-background-color: #35414f; selection-color: #ffffff; border: 1px solid #31363d; outline: 0; }

/* ---- buttons ---- */
QPushButton { background: #26292e; color: #e6e9ed; border: 1px solid #3a3f46; border-radius: 5px; padding: 7px 12px; min-height: 18px; }
QPushButton:hover { background: #2f333a; border-color: #4d545d; }
QPushButton:pressed { background: #1e2125; border-color: #6f8fb2; }
QPushButton:focus { border: 1px solid #6f8fb2; }
QPushButton:disabled { background: #1f2125; color: #6d747d; border-color: #2b2f34; }
QPushButton:checked, QPushButton#modeButton:checked { background: #2f3a47; color: #ffffff; border-color: #52687f; }
QPushButton#primaryAction { background: #3f5878; border-color: #55708f; color: #ffffff; font-weight: 600; }
QPushButton#primaryAction:hover { background: #4a6689; border-color: #6f8fb2; }
QPushButton#primaryAction:pressed { background: #3a5070; }
QPushButton#primaryAction:disabled { background: #242a31; color: #6d747d; border-color: #2b3036; }
QToolButton { background: transparent; color: #d3d8de; border: 1px solid transparent; border-radius: 5px; padding: 6px 10px; }
QToolButton:hover { background: #262a2f; border-color: #3a3f46; }
QToolButton:pressed, QToolButton:checked { background: #2f3a47; border-color: #52687f; }
QToolButton#activityToggle { border: 1px solid #31363d; border-radius: 4px; padding: 2px 8px; color: #d3d8de; background: #1c1f23; }

/* ---- check boxes and radio buttons (dark theme needs explicit indicators) ---- */
QCheckBox, QRadioButton { color: #c9cfd7; spacing: 8px; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; border: 1px solid #4a515a; background: #121417; }
QCheckBox::indicator { border-radius: 4px; }
QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:hover, QRadioButton::indicator:unchecked:hover { border-color: #6f8fb2; background: #1a1e23; }
QCheckBox::indicator:checked { background: #4f6b8f; border-color: #6f8fb2; image: none; }
QRadioButton::indicator:checked { background: #4f6b8f; border: 3px solid #6f8fb2; }
QCheckBox::indicator:checked:hover, QRadioButton::indicator:checked:hover { border-color: #8aa5c4; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { border-color: #2b2f34; background: #1c1f23; }

/* ---- item views ---- */
QTreeWidget, QTreeView, QListWidget { background: #1b1e22; color: #e3e7eb; border: 1px solid #2b3036; alternate-background-color: #1f2226; outline: 0; }
QTreeWidget::item, QTreeView::item { padding: 4px 3px; border: none; }
QTreeWidget::item:hover, QTreeView::item:hover { background: #262b31; }
QTreeWidget::item:selected, QTreeView::item:selected { background: #35414f; color: #ffffff; }
QTreeWidget#assetTree { font-size: 12px; }
QTableWidget { background: #1b1e22; alternate-background-color: #1f2226; color: #e3e7eb; gridline-color: #2b3036; selection-background-color: #35414f; selection-color: #ffffff; border: 1px solid #2b3036; }
QHeaderView { background: #20242a; }
QHeaderView::section { background: #20242a; color: #b9c0c9; border: none; border-right: 1px solid #2b3036; border-bottom: 1px solid #2b3036; padding: 7px 9px; font-size: 11px; font-weight: 600; }

/* ---- scrollbars: slim, out of the way ---- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 3px 2px 1px; }
QScrollBar::handle:vertical { background: #33383f; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #454c55; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 1px 2px 3px 2px; }
QScrollBar::handle:horizontal { background: #33383f; border-radius: 4px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: #454c55; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---- progress, splitters, groups ---- */
QProgressBar { background: #121417; border: 1px solid #2b3036; border-radius: 4px; text-align: center; color: #e6e8eb; height: 17px; }
QProgressBar::chunk { background: #4f6b8f; border-radius: 3px; }
QSplitter::handle { background: #262a2f; }
QSplitter::handle:hover { background: #3d4a5a; }
QGroupBox { color: #c9cfd7; border: 1px solid #2b3036; border-radius: 6px; margin-top: 12px; padding: 10px 8px 8px 8px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #9aa2ac; }

/* ---- menus, tooltips, messages ---- */
QMenu { background: #1e2126; color: #e8eaed; border: 1px solid #31363d; padding: 5px; }
QMenu::item { padding: 7px 26px 7px 12px; border-radius: 4px; }
QMenu::item:selected { background: #35414f; }
QMenu::separator { height: 1px; background: #2b3036; margin: 5px 8px; }
QToolTip { background: #22262b; color: #e6e9ed; border: 1px solid #3a3f46; padding: 6px 8px; font-size: 11px; }
QMessageBox { background: #1d2024; }
QMessageBox QLabel { color: #dde2e8; }
"""


def _resolve_material_overrides(path, owners, overrides_by_source, sid_by_source,
                                source_by_stem, part_sources):
    """Which alias material swaps belong to this GLB — and nothing more.

    A part GLB belongs to exactly one PAK, so only that PAK's record may be
    applied: the same material name in a sibling PAK must stay untouched. An
    assembly GLB merges several PAKs, so every record of those archives applies;
    downstream each one is still constrained to its own source id.

    Module-level on purpose: the headless harnesses (tools/audit_presets.py,
    tools/verify_export_scenarios.py) call the export worker on a stand-in object
    that carries a fixed list of methods, and this decision must not depend on
    being a bound method of the window class.
    """
    if not overrides_by_source:
        return []
    src = (part_sources or {}).get(str(path).replace("\\", "/"))
    arch_names = {pathlib.Path(a).name.casefold() for a in (owners or ()) if a}
    is_assembly = pathlib.Path(path).parent.name == "models"
    out = []
    for (a, inner), sid in sid_by_source.items():
        if a is None:  # loose mod file: the game alias table cannot address it
            continue
        key = (pathlib.Path(a).name.casefold(), inner)
        ov = overrides_by_source.get(key)
        if ov is None:
            continue
        if src == "*":
            take = key[0] in arch_names
        elif src:
            origin = source_by_stem.get(str(src).casefold())
            take = bool(origin) and (
                (pathlib.Path(origin[0]).name.casefold() if origin[0] else "",
                 str(origin[1]).replace("\\", "/").casefold()) == key)
        else:
            take = is_assembly and key[0] in arch_names
        if take:
            out.append(dict(source_id=sid, **ov))
    return out


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = S.load_settings()
        # English-only UI (audit section E): the legacy RU/EN toggle is removed
        # and the stored 'language' value is ignored. i18n.py stays as an
        # English string table for compatibility.
        self.lang = "en"
        self.mode = self.cfg.get("mode", "Game")
        if self.mode not in ("Game", "Mods"):
            self.mode = "Game"
        self.paths = S.ensure_dirs()
        self.game_root = None
        self.archives = []
        self.mods_files = []
        self._game_archive_paths = set()
        self._mods_file_paths = set()
        self.verinfo = {"version": "unknown", "method": "none", "source": ""}
        self.job = None            # active extract/index job (only one at a time)
        self._pending = {}         # job_id -> {"kind": "expand"/"extract"/"index", "arch": ...}
        self._tree_state = {}      # archive path -> {"state": str, "names": [...], "error": str}
        self._checked = set(self.cfg.get("checked", [])[:CHECK_PERSIST_CAP])
        self._checked_archives = set(self.cfg.get("checked_archives", [])[:CHECK_PERSIST_CAP])
        # Fast path for the export-button affordance. These indexes mirror only
        # explicit per-file PAK choices; whole-archive selections remain in
        # _checked_archives and whole-archive exceptions stay in _unchecked.
        self._checked_paks = {key for key in self._checked if self._key_is_pak(key)}
        self._checked_pak_count_by_archive = {}
        for key in self._checked_paks:
            arch = key.split("\n", 1)[0]
            self._checked_pak_count_by_archive[arch] = self._checked_pak_count_by_archive.get(arch, 0) + 1
        # A checked archive plus compact exceptions is more efficient than expanding
        # a whole-archive choice into thousands of explicit checked paths.
        self._unchecked = set(self.cfg.get("unchecked", [])[:CHECK_PERSIST_CAP])
        self._selection_indexes = {}  # archive path -> ArchiveSelectionIndex, built lazily per TOC
        self._expanded = set(self.cfg.get("expanded", [])[:EXPAND_PERSIST_CAP])
        self._expanded_paths = set(self.cfg.get("expanded_paths", [])[:EXPAND_PERSIST_CAP])
        self._index_cache = SI.load(self.paths["cache"])
        # 2026-10-24 agent3 / 2026-10-26 review: switching a variant reverts the
        # PAK list of the variant that was applied before, including PAKs the
        # user had ticked by hand (that is the behaviour the user asked for);
        # selections unrelated to any variant are never touched. The combo
        # tooltip states exactly this.
        self._variant_applied = None
        self._variant_added_keys = set()
        self._mods_index = MI.load(self.paths["cache"])
        self._extract_cache = ES.load(self.paths["cache"])
        self._log_lines = []
        self._log_filter = self.cfg.get("log_filter", "ALL")
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(300)
        self._search_timer.timeout.connect(self.reload_tree)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._autosave_state)
        self._build()
        self._apply_lang()
        self._restore_state()
        self.workspace_changed(self.workspace.currentIndex())
        try:
            warn = S.last_load_warning()
            if warn:
                self.log_msg("WARNING", warn)
            # 2026-11-01 (audit): a cache reset by a damaged/unreadable index
            # file must be visible, not a silent slow re-index.
            for _getter in (SI.last_load_warning, MI.last_load_warning):
                _w = _getter()
                if _w:
                    self.log_msg("WARNING", _w)
        except Exception:
            pass
        # persist workspace a short time after header/splitter moves (crash-safe,
        # not only on close)
        try:
            hdr = self.tree.header()
            hdr.sectionMoved.connect(lambda *a: self._save_timer.start())
            hdr.sectionResized.connect(lambda *a: self._save_timer.start())
            hdr.sortIndicatorChanged.connect(lambda *a: self._save_timer.start())
            self.split.splitterMoved.connect(lambda *a: self._save_timer.start())
            self.activity_split.splitterMoved.connect(lambda *a: self._save_timer.start())
        except Exception:
            pass
        QTimer.singleShot(100, self.initial_scan)

    # ================= build =================
    def _build(self):
        # Native-looking workstation layout: source/tools above, tree in the middle,
        # context/details on the right, and operations beside the activity log below.
        self.setWindowTitle("TLOUKIT")
        self.resize(1560, 920)
        self.setStyleSheet(QSS)

        tb = QToolBar("main")
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        # 2026-11-02 (owner screenshot): two QWidgetActions side by side were
        # painted twice — a ghost row of buttons hung above Game/Mods. One
        # container widget avoids the double paint and reads as a segmented
        # control instead of two loose buttons.
        mode_box = QWidget()
        mode_lay = QHBoxLayout(mode_box)
        mode_lay.setContentsMargins(0, 0, 0, 0)
        mode_lay.setSpacing(4)
        self.btn_game = QPushButton()
        self.btn_game.setCheckable(True)
        self.btn_game.setObjectName("modeButton")
        self.btn_game.clicked.connect(lambda: self.set_mode("Game"))
        mode_lay.addWidget(self.btn_game)
        self.btn_mods = QPushButton()
        self.btn_mods.setCheckable(True)
        self.btn_mods.setObjectName("modeButton")
        self.btn_mods.clicked.connect(lambda: self.set_mode("Mods"))
        mode_lay.addWidget(self.btn_mods)
        tb.addWidget(mode_box)

        # 2026-11-02 (owner request): the path string plus a "…" button read as
        # clutter. One button says what it does; the path lives in the tooltip
        # and in the Sources panel. 2026-11-05: the hidden lbl_game chip is gone
        # entirely — the tooltip and the Sources panel carry the same data.
        self.btn_game_path = QPushButton("Game Path")
        self.btn_game_path.setToolTip("Choose the game folder")
        self.btn_game_path.clicked.connect(self.browse)
        tb.addWidget(self.btn_game_path)
        tb.addSeparator()

        self.btn_refresh = QPushButton()
        self.btn_refresh.clicked.connect(self.initial_scan)
        tb.addWidget(self.btn_refresh)
        self.btn_rescan = QPushButton()
        self.btn_rescan.clicked.connect(lambda: self.initial_scan(full=True))
        tb.addWidget(self.btn_rescan)

        # 2026-11-05 (owner decision): the toolbar search is gone for good —
        # every workspace owns its own search field where the results are.
        self.btn_refresh.setToolTip(
            "Re-read the archives, keeping cached indexes (fast)")
        self.btn_rescan.setToolTip(
            "Full re-index from scratch (slow; use when the cache looks wrong)")
        # 2026-11-05 (review): the "Build index" button is gone. Indexing is
        # automatic (maybe_auto_index after every scan) and Rescan already
        # rebuilds it by hand, so the third entry point only offered a way to
        # start the same job the app would start on its own.
        tb.addSeparator()

        self.btn_window = QToolButton()
        self.btn_window.setText("\u22ef")
        self.btn_window.setToolTip("Columns and maintenance")
        self.btn_window.setPopupMode(QToolButton.InstantPopup)
        self.window_menu = QMenu(self)
        self.window_actions = []
        hdrs = COL_H_EN
        for i, c in enumerate(COLS):
            if c == "children":
                # the column is hard-hidden at restore (always empty); a menu
                # item that switches on a permanently empty column is noise
                self.window_actions.append(None)
                continue
            act = QAction(hdrs[c], self)
            act.setCheckable(True)
            act.setChecked(True)
            act.toggled.connect(lambda on, idx=i: self._set_column_visible(idx, on))
            self.window_menu.addAction(act)
            self.window_actions.append(act)
        self.window_menu.addSeparator()
        self.window_menu.addAction("Reset columns", self.reset_columns)
        self.window_menu.addSeparator()
        self.window_menu.addAction("Cache\u2026", self.cache_dialog)
        self.btn_window.setMenu(self.window_menu)
        tb.addWidget(self.btn_window)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self.split = QSplitter(Qt.Horizontal)
        self.split.setObjectName("mainSplitter")
        self.workspace = QTabWidget()
        # 2026-11-02: Archives gets the same header strip as the other
        # workspaces — title, counts, and what this section is actually for.
        self.assets_page = QWidget()
        _ap = QVBoxLayout(self.assets_page)
        _ap.setContentsMargins(0, 0, 0, 0)
        _ap.setSpacing(6)
        _head = QHBoxLayout()
        _head.setSpacing(10)
        self.assets_title = QLabel("Archives")
        self.assets_title.setObjectName("panelTitle")
        _head.addWidget(self.assets_title)
        self.assets_sub = QLabel("")
        self.assets_sub.setObjectName("hint")
        _head.addWidget(self.assets_sub)
        _head.addStretch(1)
        self.assets_hint = QLabel("Browse and extract source archives, or export selected PAK resources")
        self.assets_hint.setObjectName("hint")
        _head.addWidget(self.assets_hint)
        _ap.addLayout(_head)
        _ap.addWidget(self.split, 1)
        self.workspace.addTab(self.assets_page, 'Archives')
        root.addWidget(self.workspace, 1)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        # 2026-11-02 (owner request): the asset search belongs in the panel, in
        # the same place as the Characters search — not in the global toolbar.
        self.assets_search = QLineEdit()
        self.assets_search.setPlaceholderText("Search assets by name or path…")
        self.assets_search.setClearButtonEnabled(True)
        self.assets_search.textChanged.connect(self._on_assets_search_changed)
        lv.addWidget(self.assets_search)
        gb_src = QGroupBox("Sources")
        gl = QVBoxLayout(gb_src)
        self.lbl_sources = QLabel()
        self.lbl_sources.setWordWrap(True)
        gl.addWidget(self.lbl_sources)
        lv.addWidget(gb_src)

        gb_f = QGroupBox("Filters")
        # 2026-11-05 (review): "All statuses" needs 202 px; the pane was given
        # 194, so the combo elided its own item text.
        gb_f.setMinimumWidth(206)
        gf = QVBoxLayout(gb_f)
        self.cmb_type = QComboBox()
        self.cmb_type.currentTextChanged.connect(self.on_filter_changed)
        gf.addWidget(self.cmb_type)
        self.cmb_status = QComboBox()
        self.cmb_status.currentTextChanged.connect(self.on_filter_changed)
        gf.addWidget(self.cmb_status)
        # 2026-10-24 agent3: character variant picker — render-verified catalog
        # (character_variants.py). Game mode only; hidden in Mods.
        # 2026-10-28 (owner request): the catalog now holds ~54 game looks, so a
        # character filter sits above it — pick a character and the preset list
        # shows only that character's looks instead of one long dropdown.
        # 2026-11-02: the character/preset pickers moved to the Characters
        # workspace. The combos stay as the shared state the Characters view
        # writes into, but they are not part of this panel any more. (The
        # "Character"/"Preset" captions were removed 2026-11-05: a caption for
        # a permanently hidden combo is dead UI.)
        self.cmb_character = QComboBox()
        self.cmb_character.setVisible(False)
        self.cmb_character.currentTextChanged.connect(self._on_character_filter_changed)
        self.lbl_variant = QLabel("Preset")
        self.lbl_variant.setVisible(False)
        self.cmb_variant = QComboBox()
        self.cmb_variant.setVisible(False)
        self.cmb_variant.currentTextChanged.connect(self.on_variant_selected)
        # 2026-11-05 (owner decision): "All archives"/"With selection" were
        # leftovers of an old preset system whose labels promised something
        # the handlers never did. One honest button remains.
        self.btn_reset_filters = QPushButton()
        self.btn_reset_filters.clicked.connect(self.reset_filters)
        self.btn_reset_filters.setToolTip("Clear the search box and the type/status filters")
        gf.addWidget(self.btn_reset_filters)
        lv.addWidget(gb_f)
        lv.addStretch(1)
        self.split.addWidget(left)

        self.tree = QTreeWidget()
        self.tree.setObjectName("assetTree")
        self.tree.setColumnCount(len(COLS))
        # Qt auto-sort re-sorts the whole model on every item state change while
        # enabled; with several expanded archives that froze mass checkbox
        # updates (measured +50% on select-all over 30x8004 items). Sorting stays
        # available as a one-shot action on header click (see _on_header_sort).
        self.tree.setSortingEnabled(False)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setExpandsOnDoubleClick(True)
        for _column, _width in enumerate((420, 76, 108, 82, 280, 125)):
            self.tree.setColumnWidth(_column, _width)
        self.tree.setColumnHidden(3, True)  # "Children" is empty for every archive
        self.tree.itemChanged.connect(self.on_item_changed)
        self.tree.itemExpanded.connect(self.on_expand)
        self.tree.itemCollapsed.connect(self.on_collapse)
        self.tree.itemClicked.connect(self.on_select)
        self.tree.header().sectionClicked.connect(self._on_header_sort)
        self.tree.header().setSectionsMovable(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tree.header().setDefaultSectionSize(110)
        self.tree.header().setMinimumSectionSize(58)
        self.tree.header().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.header().customContextMenuRequested.connect(self.header_menu)
        self.split.addWidget(self.tree)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        details_title = QLabel("Details")
        details_title.setObjectName("panelTitle")
        rv.addWidget(details_title)
        self.details = QTextEdit()
        self.details.setObjectName("detailsPane")
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("Select an archive or resource to see details.")
        rv.addWidget(self.details, 1)
        self.split.addWidget(right)
        self.split.setSizes([252, 920, 350])
        self.split.setStretchFactor(1, 1)

        self.btn_log_toggle = QToolButton()
        self.btn_log_toggle.setObjectName("activityToggle")
        self.btn_log_toggle.setCheckable(True)
        self.btn_log_toggle.setChecked(True)
        # text + arrow: a bare QToolButton arrow paints over setText, so the
        # "Activity log" label never showed
        self.btn_log_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_log_toggle.setArrowType(Qt.DownArrow)
        self.btn_log_toggle.setText("Activity log")
        self.btn_log_toggle.clicked.connect(self.toggle_log_panel)
        root.addWidget(self.btn_log_toggle)

        self.bot = QWidget()
        self.bot.setObjectName("activityHost")
        outer_activity = QHBoxLayout(self.bot)
        outer_activity.setContentsMargins(0, 0, 0, 0)
        outer_activity.setSpacing(8)
        self.activity_split = QSplitter(Qt.Horizontal)
        outer_activity.addWidget(self.activity_split)

        log_panel = QWidget()
        log_panel.setObjectName("logPanel")
        lvlog = QVBoxLayout(log_panel)
        lvlog.setContentsMargins(0, 0, 0, 0)
        lvlog.setSpacing(4)
        logrow = QHBoxLayout()
        self.lbl_level = QLabel()
        logrow.addWidget(self.lbl_level)
        self.cmb_level = QComboBox()
        self.cmb_level.addItems(["ALL", "INFO", "SUCCESS", "WARNING", "ERROR"])
        self.cmb_level.currentTextChanged.connect(self.on_log_filter)
        logrow.addWidget(self.cmb_level)
        bcopy = QPushButton("Copy")
        bcopy.clicked.connect(self.copy_log)
        logrow.addWidget(bcopy)
        bsave = QPushButton("Save")
        bsave.clicked.connect(self.save_log)
        logrow.addWidget(bsave)
        logrow.addStretch(1)
        lvlog.addLayout(logrow)
        self.log = QTextEdit()
        self.log.setObjectName("activityLog")
        self.log.setReadOnly(True)
        self.log.document().setMaximumBlockCount(5000)
        self.log.setMinimumHeight(105)
        self.log.setMaximumHeight(230)
        lvlog.addWidget(self.log, 1)
        self.activity_split.addWidget(log_panel)

        ops_panel = QGroupBox("Operations")
        ops_panel.setObjectName("operationsPanel")
        ops = QVBoxLayout(ops_panel)
        ops.setContentsMargins(10, 12, 10, 10)
        ops.setSpacing(6)
        self.btn_ext_all = QPushButton()
        self.btn_ext_all.setMinimumHeight(32)
        self.btn_ext_all.clicked.connect(self.run_extract_archive)
        ops.addWidget(self.btn_ext_all)
        self.btn_ext_sel = QPushButton()
        self.btn_ext_sel.setObjectName("primaryAction")
        self.btn_ext_sel.setMinimumHeight(32)
        self.btn_ext_sel.clicked.connect(self.run_extract_selected)
        ops.addWidget(self.btn_ext_sel)
        self.btn_export = QPushButton()
        self.btn_export.setEnabled(False)
        self.btn_export.setToolTip(I.t("export_unsupported", self.lang))
        self.btn_export.clicked.connect(self.prepare_export)
        ops.addWidget(self.btn_export)
        row_out = QHBoxLayout()
        self.btn_open_out = QPushButton()
        self.btn_open_out.clicked.connect(self.open_output)
        row_out.addWidget(self.btn_open_out, 1)
        self.btn_cancel = QPushButton()
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_job)
        row_out.addWidget(self.btn_cancel)
        ops.addLayout(row_out)
        self.lbl_progress_status = QLabel("No active operation")
        self.lbl_progress_status.setObjectName("hint")
        self.lbl_progress_status.setWordWrap(True)
        self.lbl_progress_status.setVisible(False)
        ops.addWidget(self.lbl_progress_status)
        self.progress = QProgressBar()
        self.progress.setObjectName("operationProgress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setMinimumHeight(18)
        self.progress.setVisible(False)
        ops.addWidget(self.progress)
        self.activity_split.addWidget(ops_panel)
        self.activity_split.setSizes([1200, 320])
        self.activity_split.setStretchFactor(0, 1)
        self.activity_split.setStretchFactor(1, 0)
        root.addWidget(self.bot)
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        # 2026-11-05 (owner decision): the legacy Texture catalogue window is
        # removed — Outfits covers the daily flow and the Archives workspace
        # covers whole-archive lookups; the browser module is gone.
        # 2026-11-02: the character is the object, not the archive. The new
        # workspace reads the game's own look table and drives the same export
        # path as the dialog, so there is still exactly one export engine.
        from characters_view import CharactersView
        self.characters_view = CharactersView(self)
        self.workspace.insertTab(0, self.characters_view, 'Characters')
        # 2026-11-02: Outfits replaces the old Texture Browser workflow —
        # exported outfit -> part -> mesh -> texture, extract/replace.
        from outfits_view import OutfitsView
        self.outfits_view = OutfitsView(self)
        self.workspace.insertTab(1, self.outfits_view, 'Outfits')
        # 2026-11-04: everything that TURNS something into a mod (build,
        # materials, texture edits of a finished mod) lives in its own
        # workspace; Outfits stays the export browser.
        from mod_build_view import ModBuildView
        self.mod_build_view = ModBuildView(self)
        self.workspace.insertTab(2, self.mod_build_view, 'Mod Build')
        _saved_ws = self.cfg.get('workspace') or 'characters'
        if not self.cfg.get('characters_seen'):
            # First run after the workspace landed: show it once, then respect
            # whatever the user picks next.
            _saved_ws = 'characters'
            self.cfg['characters_seen'] = True
        _ws_index = {'characters': 0, 'outfits': 1, 'modbuild': 2,
                     'assets': 3}.get(_saved_ws, 3)
        self.workspace.setCurrentIndex(_ws_index)
        self.workspace.currentChanged.connect(self.workspace_changed)
        self.workspace_changed(self.workspace.currentIndex())
        # 2026-11-05 (review): the app had no keyboard access at all; two
        # shortcuts cover the everyday loop (refresh, jump to search)
        QShortcut(QKeySequence(Qt.Key_F5), self, self.initial_scan)
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search)

    def _focus_search(self):
        """Ctrl+F: put the cursor into the active workspace's own search."""
        widget = self.workspace.widget(self.workspace.currentIndex())
        try:
            if widget is self.characters_view:
                self.characters_view.search.setFocus()
            elif widget is self.outfits_view:
                self.outfits_view.filter.setFocus()
            elif widget is self.mod_build_view:
                self.mod_build_view.slot_filter.setFocus()
            else:  # Archives
                self.assets_search.setFocus()
        except Exception:
            pass

    def _on_assets_search_changed(self, text):
        """The Archives panel search: the panel owns its query."""
        self.cfg["search_query"] = str(text or "")
        self._search_timer.start()
        self._save_timer.start()

    def workspace_changed(self, index):
        widget = self.workspace.widget(index) if hasattr(self, "workspace") else None
        is_characters = widget is getattr(self, "characters_view", None)
        is_outfits = widget is getattr(self, "outfits_view", None)
        is_mod_build = widget is getattr(self, "mod_build_view", None)
        is_archives = widget is getattr(self, "assets_page", None)
        chrome = not (is_characters or is_outfits or is_mod_build)
        self.bot.setVisible(chrome and self.btn_log_toggle.isChecked())
        self.btn_window.setVisible(chrome)
        # The log drawer is hidden in Characters, so its toggle must be
        # hidden with it instead of sitting there doing nothing.
        self.btn_log_toggle.setVisible(chrome)
        if is_archives:
            try:
                blocker = QSignalBlocker(self.assets_search)
                self.assets_search.setText(self.cfg.get("search_query", "") or "")
                del blocker
            except Exception:
                pass
            self.cfg["workspace"] = "assets"
            self.status.showMessage("Archives · browse and extract raw PSARC/PAK")
            self._save_timer.start()
            return
        if is_characters or is_outfits:
            self.cfg["workspace"] = "characters" if is_characters else "outfits"
            self.status.showMessage("Characters · pick an outfit, then export" if is_characters
                                    else "Outfits · exported outfits, parts, textures")
            try:
                if is_characters:
                    self.characters_view.on_workspace_shown()
                else:
                    self.outfits_view.on_workspace_shown()
            except Exception:
                pass
            self._save_timer.start()
            return
        if is_mod_build:
            self.cfg["workspace"] = "modbuild"
            self.status.showMessage("Mod Build · open a built mod or build one from an add-on export")
            try:
                self.mod_build_view.on_workspace_shown()
            except Exception:
                pass
            self._save_timer.start()
            return
        self.cfg["workspace"] = "assets"
        self._save_timer.start()

    def _set_column_visible(self, index, visible):
        if not hasattr(self, "tree"):
            return
        if index == 0 and not visible:
            visible = True
            if index < len(self.window_actions) and self.window_actions[index]:
                self.window_actions[index].blockSignals(True)
                self.window_actions[index].setChecked(True)
                self.window_actions[index].blockSignals(False)
        self.tree.setColumnHidden(index, not visible)
        # Persist immediately so the Window menu acts like a real workspace setting.
        try:
            self.cfg["header"] = bytes(self.tree.header().saveState()).hex()
            S.save_settings(self.cfg)
        except Exception:
            pass

    def _sync_window_menu(self):
        hdrs = COL_H_EN
        if len(self.window_actions) != len(COLS):
            return
        for i, col in enumerate(COLS):
            act = self.window_actions[i]
            if act is None:      # the always-empty Children column has no item
                continue
            act.setText(hdrs[col])
            act.blockSignals(True)
            act.setChecked(not self.tree.isColumnHidden(i))
            act.blockSignals(False)

    # ================= i18n (English-only UI) =================
    def _apply_lang(self):
        L = "en"
        # The OS title bar intentionally contains only the product name.
        self.setWindowTitle("TLOUKIT")
        self.btn_game.setText("Game")
        self.btn_mods.setText("Mods")
        self.btn_game.setChecked(self.mode == "Game")
        self.btn_mods.setChecked(self.mode == "Mods")
        self.btn_refresh.setText(I.t("refresh", L))
        self.btn_rescan.setText(I.t("rescan", L))
        self.btn_ext_all.setText(I.t("extract_archive", L))
        self.btn_ext_all.setToolTip("Extract entries from the selected archive(s) "
                                    "(original bytes preserved).")
        self.btn_ext_sel.setText(I.t("extract_selected", L))
        self.btn_export.setText(I.t("export_assets", L))
        self.btn_export.setToolTip(I.t("export_unsupported", L))
        self.btn_open_out.setText(I.t("open_output", L))
        self.btn_cancel.setText(I.t("cancel", L))
        self.btn_window.setText("\u22ef")
        self.lbl_level.setText("Log level:")
        self.btn_log_toggle.setText("Activity log")
        self.btn_reset_filters.setText("Reset filters")
        self.tree.setHeaderLabels([COL_H_EN[c] for c in COLS])
        self._sync_window_menu()
        self._fill_filter_combos()
        try:
            self.cmb_level.setCurrentText(self._log_filter)
        except Exception:
            pass
        self.refresh_game_label()

    def _fill_filter_combos(self):
        cur_t = self.cfg.get("type_filter") or (self.cmb_type.currentText() if self.cmb_type.count() else "All types")
        cur_s = self.cfg.get("status_filter") or (self.cmb_status.currentText() if self.cmb_status.count() else "All statuses")
        self.cmb_type.blockSignals(True); self.cmb_status.blockSignals(True)
        self.cmb_type.clear()
        self.cmb_type.addItem("All types")
        exts = sorted({pathlib.Path(e["path"]).suffix.lower() or "(no extension)" for e in self.archives} or {".psarc"})
        for x in exts:
            self.cmb_type.addItem(x)
        self.cmb_status.clear()
        self.cmb_status.addItem("All statuses")
        for s in ("Not extracted", "Extracted", "Partial", "Failed", "Cancelled", "Outdated"):
            self.cmb_status.addItem(s)
        for cb, cur in ((self.cmb_type, cur_t), (self.cmb_status, cur_s)):
            i = cb.findText(cur)
            cb.setCurrentIndex(i if i >= 0 else 0)
        self.cmb_type.blockSignals(False); self.cmb_status.blockSignals(False)
        self._fill_variant_combo()  # 2026-10-24 agent3

    def _fill_variant_combo(self):
        """'(none)' + the presets of the selected character.

        2026-10-28 (owner request): with the game catalog the list holds ~54
        looks; the character combo narrows it so nobody has to scroll past every
        Abby and Joel entry to reach Ellie. The applied preset stays visible even
        when the filter would hide it, so the combo never lies about the state.
        """
        try:
            import character_variants as CV
        except Exception as ex:
            self.log_msg("WARNING", f"character variant catalog unavailable: {ex}")
            return
        variants = list(CV.variants(only_verified=True))
        characters = sorted({v.character for v in variants}, key=str.casefold)
        cur_char = self.cfg.get("character_filter") or "All characters"
        blocker = QSignalBlocker(self.cmb_character)
        self.cmb_character.clear()
        self.cmb_character.addItem("All characters")
        for c in characters:
            self.cmb_character.addItem(c)
        i = self.cmb_character.findText(cur_char)
        self.cmb_character.setCurrentIndex(i if i >= 0 else 0)
        del blocker
        chosen_char = self.cmb_character.currentText()
        applied = CV.variant_by_id(self._variant_applied or "")
        saved = self.cfg.get("variant_selected") or ""
        blocker = QSignalBlocker(self.cmb_variant)
        self.cmb_variant.clear()
        self.cmb_variant.addItem("(none)")
        for v in variants:
            if chosen_char != "All characters" and v.character != chosen_char:
                # Keep the applied / remembered preset visible even when the
                # filter would hide it, otherwise the combo would show "(none)"
                # while that preset is in fact applied.
                keep = (v.label == saved
                        or (applied is not None and v.variant_id == applied.variant_id))
                if not keep:
                    continue
            self.cmb_variant.addItem(v.label)
            tip = v.note or f"assembly: {v.assembly}"
            self.cmb_variant.setItemData(
                self.cmb_variant.count() - 1,
                f"{tip}\nPAKs: " + ", ".join(p.path for p in v.paks),
                Qt.ToolTipRole)
        saved = self.cfg.get("variant_selected") or ""
        i = self.cmb_variant.findText(saved) if saved else 0
        self.cmb_variant.setCurrentIndex(i if i >= 0 else 0)
        del blocker

    def _on_character_filter_changed(self, text):
        self.cfg["character_filter"] = text or "All characters"
        try:
            S.save_settings(self.cfg)
        except Exception:
            pass
        self._fill_variant_combo()

    def on_filter_changed(self, *_args):
        self.cfg["type_filter"] = self.cmb_type.currentText()
        self.cfg["status_filter"] = self.cmb_status.currentText()
        try:
            S.save_settings(self.cfg)
        except Exception:
            pass
        self.reload_tree()

    # ================= character variants (2026-10-24 agent3) =================
    def on_variant_selected(self, text):
        if not text or text == "(none)":
            # 2026-10-27 (user report): '(none)' used to only forget the variant
            # bookkeeping, so the PAKs it had checked stayed selected and the
            # next variant added its own on top — two variants ticked at once.
            # '(none)' now means "no variant": uncheck what the applied variant
            # checked (only its own PAKs; unrelated manual picks stay).
            self._uncheck_previous_variant()
            self._variant_applied = None
            self._variant_added_keys = set()
            self.cfg["variant_selected"] = ""
            self._save_timer.start()
            return
        self.apply_character_variant(text)

    def _set_selection_keys(self, keys, selected):
        """Set exact 'archive\\npath' keys through the compact selection
        structures (selection index + persistent sets), so a variant works
        for collapsed PSARCs exactly like manual checkboxes."""
        per_arch = {}
        for key in keys:
            arch, raw = str(key).split("\n", 1)
            per_arch.setdefault(arch, []).append(raw)
        for arch, raws in per_arch.items():
            idx = self._selection_index(arch)
            for raw in raws:
                if idx is not None:
                    idx.set_file(raw, selected)
                    self._store_index_file_state(arch, idx, raw)
                else:
                    # collapsed, never expanded archive: explicit keys persist
                    # and _collect() expands them when exporting
                    self._set_explicit_file_check(arch, raw, selected)
                    if selected:
                        self._unchecked.discard(f"{arch}\n{raw}")
            self._sync_variant_tree_items(arch, set(raws), selected)
        self._refresh_export_button()

    def _sync_variant_tree_items(self, arch, rawset, selected):
        """Mirror selection changes onto materialized tree items (cheap:
        only the variant's own rows), then refresh tristates."""
        top = self._find_top(arch)
        if top is None:
            return
        idx = self._selection_indexes.get(arch)
        state = Qt.Checked if selected else Qt.Unchecked
        prev = self.tree.signalsBlocked()
        self.tree.blockSignals(True)
        try:
            for item in self._iter_file_items(top):
                data = item.data(0, Qt.UserRole) or {}
                if data.get("archive") == arch and data.get("path") in rawset:
                    item.setCheckState(0, state)
        finally:
            self.tree.blockSignals(prev)
        self._sync_subtree_budgeted(top, arch, idx)

    def _variant_resolver(self):
        """Return (archive_key, toc) -> (archive path, raw toc) for this mode."""
        import character_variants as CV
        by_name = {}
        for e in (self.archives if self.mode == "Game" else self.mods_files):
            by_name.setdefault(pathlib.Path(e["path"]).name.casefold(), e["path"])

        def resolve_target(archive_key, toc):
            psarc = CV.archive_for_toc(archive_key) or archive_key
            arch = by_name.get(str(psarc).casefold())
            if not arch:
                return None, None
            names = self._all_names(arch)
            if names:
                raw = toc if toc in names else next(
                    (n for n in names if TP.normalize_entry_path(n) == TP.normalize_entry_path(toc)),
                    None)
            else:
                raw = toc  # collapsed and not indexed: the catalog TOC path is exact
            return arch, raw

        return resolve_target

    def _restore_variant_selection(self):
        """Re-link the preset combo with the restored selection after a restart.

        2026-10-28 (user report): `variant_selected` was restored into the combo
        with signals blocked, so `_variant_applied` stayed None. Choosing another
        preset then never unchecked the previous one — Ellie 16 (7 PAK) plus
        Lev (6 PAK) went to the exporter as 13 PAK — and "(none)" cleared
        nothing. The combo is also reset to "(none)" when none of the saved
        preset's PAKs is actually selected, so it never shows a preset that is
        not applied.
        """
        if self.mode != "Game":
            return
        try:
            import character_variants as CV
        except Exception:
            return
        saved = (self.cfg.get("variant_selected") or "").strip()
        if not saved:
            self._variant_applied = None
            self._variant_added_keys = set()
            return
        v = CV.variant_by_label(saved)
        if v is None:
            self.cfg["variant_selected"] = ""
            self._variant_applied = None
            return
        resolve_target = self._variant_resolver()
        selected_keys, found = set(), 0
        for archive_key, toc, _role in CV.paks_for(v.variant_id):
            arch, raw = resolve_target(archive_key, toc)
            if arch is None or raw is None:
                continue
            found += 1
            key = f"{arch}\n{raw}"
            idx = self._selection_indexes.get(arch)
            if idx is not None:
                hit = idx.is_selected(raw)
            else:
                hit = arch in self._checked_archives or key in self._checked
            if hit:
                selected_keys.add(key)
        if selected_keys:
            self._variant_applied = v.variant_id
            self._variant_added_keys = selected_keys
            # 2026-10-28 (user report): the table still held PAKs of a *second*
            # preset, so the export contained two characters while the combo
            # showed one. The restored preset wins: the other presets' PAKs are
            # cleared (PAKs outside the catalog stay).
            try:
                dropped = self._clear_other_variant_paks(v.variant_id)
                if dropped:
                    self.log_msg("INFO", f"Character preset '{v.label}': removed {dropped} PAK "
                                         "of other presets that were still selected.")
            except Exception as ex:
                self.log_msg("WARNING", f"character preset cleanup: {type(ex).__name__}: {ex}")
            return
        # The preset is remembered but nothing it contains is selected.
        self._variant_applied = None
        self._variant_added_keys = set()
        self.cfg["variant_selected"] = ""
        try:
            blocker = QSignalBlocker(self.cmb_variant)
            self.cmb_variant.setCurrentIndex(0)
            del blocker
        except Exception:
            pass
        if found:
            self.log_msg("INFO", f"Character preset reset to (none): no PAK of "
                                 f"'{v.label}' is selected in the table.")

    def _uncheck_previous_variant(self):
        """Uncheck the PAKs belonging to the currently applied variant."""
        if self._variant_applied is None:
            return
        import character_variants as CV
        prev = CV.variant_by_id(self._variant_applied)
        if prev is None:
            return
        resolve_target = self._variant_resolver()
        remove = set()
        for archive_key, toc, _role in CV.paks_for(prev.variant_id):
            arch, raw = resolve_target(archive_key, toc)
            if raw is None:
                continue
            key = f"{arch}\n{raw}"
            idx = self._selection_indexes.get(arch)
            was = (idx.is_selected(raw) if idx is not None
                   else (arch in self._checked_archives or key in self._checked))
            if was:
                remove.add(key)
        if remove:
            self._set_selection_keys(remove, False)

    def _clear_other_variant_paks(self, keep_variant_id):
        """Uncheck catalog PAKs of *other* variants before applying a preset.

        2026-10-28 (user report): after picking "Ellie — Default" the table still
        held the PAKs of the preset applied before, so the export contained two
        characters. The old rule only removed the *previously applied* variant,
        which is nothing after a restart or after a manual edit. Now every PAK
        that belongs to any catalog variant but not to the one being applied is
        cleared. PAKs outside the catalog (a hand-picked prop) stay selected.
        """
        import character_variants as CV
        keep = {str(toc).replace("\\", "/").casefold()
                for _a, toc, _r in CV.paks_for(keep_variant_id)}
        others = set()
        for variant in CV.variants(only_verified=False):
            if variant.variant_id == keep_variant_id:
                continue
            for _a, toc, _r in CV.paks_for(variant.variant_id):
                key = str(toc).replace("\\", "/").casefold()
                if key not in keep:
                    others.add(key)
        if not others:
            return 0
        # Only the *checked* keys are inspected: with the full game catalog
        # (~1200 looks) resolving every variant's PAKs would mean tens of
        # thousands of lookups for one preset click.
        removed = 0
        keys = {k for k in list(self._checked)
                if k.split("\n", 1)[-1].replace("\\", "/").casefold() in others}
        if keys:
            self._set_selection_keys(keys, False)
            removed += len(keys)
        # A whole-archive tick selects everything in it, including PAKs of other
        # presets. Leaving individual exclusions while keeping the archive flag
        # would re-select them on the next write, so the archive is un-wholed and
        # only the PAKs that do not belong to another preset are checked again.
        for arch in list(self._checked_archives):
            names = self._all_names(arch)
            if not names:
                continue
            drop = [n for n in names if n.replace("\\", "/").casefold() in others]
            if not drop:
                continue
            keep_names = [n for n in names if n.replace("\\", "/").casefold() not in others]
            self._set_archive_whole_selection(arch, False)
            if keep_names:
                self._set_selection_keys({f"{arch}\n{n}" for n in keep_names}, True)
            removed += len(drop)
        return removed

    def apply_character_variant(self, label):
        """Check every catalog PAK of a variant; replace any other preset.

        A preset means "this character": PAKs of every other catalog variant are
        unchecked first (including ones checked by hand), while PAKs that belong
        to no variant stay selected. Missing PAKs (archive not scanned, filtered
        out) are reported as WARNING with the exact list.
        """
        import character_variants as CV
        v = CV.variant_by_label(label)
        if v is None:
            self.log_msg("WARNING", f"character variant not in catalog: {label}")
            return
        resolve_target = self._variant_resolver()
        # 2026-10-28 (user report): replacing only the *previously applied*
        # preset left a second character's PAKs in the selection.
        self._clear_other_variant_paks(v.variant_id)
        targets, missing = [], []
        for archive_key, toc, _role in CV.paks_for(v.variant_id):
            arch, raw = resolve_target(archive_key, toc)
            if arch is None or raw is None:
                missing.append(f"{CV.archive_for_toc(archive_key) or archive_key} :: {toc}")
                continue
            targets.append((arch, raw))
        added, already = set(), set()
        to_add = []
        for arch, raw in targets:
            key = f"{arch}\n{raw}"
            idx = self._selection_indexes.get(arch)
            was = (idx.is_selected(raw) if idx is not None
                   else (arch in self._checked_archives or key in self._checked))
            if was:
                already.add(key)
                continue
            to_add.append(key)
        # 2026-10-26 review (§3.8): one batched call per archive instead of one
        # per PAK. _set_selection_keys already groups by archive, and each call
        # walks every materialized row of that archive plus its tristate chain,
        # so the old per-key loop did ~N full tree walks for an N-PAK variant.
        if to_add:
            self._set_selection_keys(set(to_add), True)
            added.update(to_add)
        self._variant_applied = v.variant_id
        self._variant_added_keys = added
        self.cfg["variant_selected"] = label
        self._save_timer.start()
        msg = (f"Character variant '{label}': checked {len(added)} PAK"
               + (f", {len(already)} already selected" if already else ""))
        self.log_msg("INFO", msg)
        if missing:
            self.log_msg("WARNING", f"Character variant '{label}': {len(missing)} PAK not found "
                         f"in the current tree: " + "; ".join(missing))

    def set_mode(self, m):
        self.mode = m
        self.cfg["mode"] = m; S.save_settings(self.cfg)
        # 2026-10-24 agent3: variant recipes reference game archives only
        try:
            # Preset pickers are not part of this panel any more (see _build);
            # the Characters workspace owns them.
            self.lbl_variant.setVisible(False)
            self.cmb_variant.setVisible(False)
        except Exception:
            pass
        # 2026-11-02 (owner: "жму Mods и ничего не происходит"): the Characters
        # workspace is game-only, so Mods has to move to the archive tree and
        # take the game tabs out of the way instead of silently doing nothing.
        try:
            is_mods = (m == "Mods")
            # Characters is game-only. Outfits now lists built mods as well, so
            # it stays available in Mods mode (it is the browser; Mod Build is
            # the editor).
            self.workspace.setTabEnabled(0, not is_mods)
            self.workspace.setTabToolTip(
                0, "Game content only — switch back to Game" if is_mods else "")
            if is_mods:
                self.workspace.setCurrentWidget(self.assets_page)
        except Exception:
            pass
        self._apply_lang(); self.reload_tree()
        try:
            self._restore_variant_selection()
        except Exception:
            pass
        self.log_msg("INFO", I.t("mode_game", self.lang) if m == "Game" else I.t("mode_mods", self.lang))

    # ================= scan =================
    def browse(self):
        d = QFileDialog.getExistingDirectory(self, "Game folder", self.cfg.get("last_browse", ""))
        if d:
            self.cfg["game_root"] = d; self.cfg["last_browse"] = d; S.save_settings(self.cfg)
            self.initial_scan()

    def initial_scan(self, full=False):
        # The toolbar Refresh/Rescan is the one refresh button of the app; the
        # project workspace follows it instead of shipping a second button.
        try:
            self.mod_build_view.refresh_all()
        except Exception:
            pass
        if full:
            # Rescan: drop cached TOC/index/tree states (sources themselves untouched)
            self._tree_state.clear()
            self._selection_indexes.clear()
            self._mods_index = {}
            try:
                for fn in ("content_index.json", "index.json", "mods_index.json"):
                    p = self.paths["cache"] / fn
                    if p.exists():
                        p.unlink()
            except Exception as ex:
                self.log_msg("WARNING", f"rescan cache clear: {ex}")
            self._index_cache = {}
        if getattr(self, '_scan_job', None):
            self._scan_job.cancel()
            self._scan_again = True
            return
        hint = self.cfg.get('game_root', '')
        ms = self.paths['mods_source']
        def scan(progress=None, cancel=None, log=None):
            root, how = GL.detect_root(hint)
            g, m = GL.scan_psarcs(root, cancel=cancel)
            mods=[]
            for p in ms.rglob('*'):
                if cancel():return dict(cancelled=True)
                if p.is_file():
                    try:mods.append(dict(path=str(p),bytes=p.stat().st_size,mtime=int(p.stat().st_mtime)))
                    except OSError:pass
                    if len(mods)>=5000:break
            return dict(root=root,how=how,archives=g,excluded=len(m),mods=mods,version=GL.version_info(root))
        self._scan_job=Job(scan)
        self._scan_job.signals.finished.connect(self.scan_finished,Qt.QueuedConnection)
        self._scan_job.start()

    @Slot(dict)
    def scan_finished(self, result):
        self._scan_job=None
        if getattr(self,'_closing',False):return
        if getattr(self,'_scan_again',False):
            self._scan_again=False;self.initial_scan();return
        if result.get('cancelled'):return
        if result.get('errors'):
            self.log_msg('ERROR',str(result['errors'][0]));return
        self.game_root=result['root'];self.verinfo=result['version'];self.archives=result['archives'];self.mods_files=result['mods']
        self._game_archive_paths = {str(entry.get("path", "")) for entry in self.archives}
        self._mods_file_paths = {str(entry.get("path", "")) for entry in self.mods_files}
        self._prune_stale_selection()
        self.log_msg('INFO',f"Scan: {len(self.archives)} archives, {result['excluded']} mod archives excluded")
        self._load_game_preset_catalog()
        try:
            self.characters_view.on_catalog_ready()
        except Exception as ex:
            self.log_msg("WARNING", f"characters workspace: {type(ex).__name__}: {ex}")
        self._fill_filter_combos()
        self.reload_tree()
        try:
            self._restore_variant_selection()
        except Exception as ex:
            self.log_msg("WARNING", f"character preset state: {type(ex).__name__}: {ex}")
        self.refresh_game_label()
        self.refresh_sources_label()
        # background content index (incremental, cancellable)
        if self.mode == "Game" and self.archives:
            self.maybe_auto_index()

    def _load_game_preset_catalog(self):
        """Presets from the game's own look table (`bin.psarc`, dc1/look2).

        2026-10-28 (owner question: "по какому принципу собираются пресеты?"):
        the hand-written catalog was assembled from PAK names. The game ships the
        real composition — `dc1/look2/characters.bin` names every look, its
        skeleton and its mesh parts, and `level-sets-menu.json` lists the
        playable ones. When both are readable the presets come from there and
        the source is written to the log; otherwise the built-in list stays.
        """
        import character_variants as CV
        try:
            if not self.game_root:
                return
            if CV.load_from_game(self.game_root, self._index_cache,
                            cache_dir=self.paths["cache"]):
                import vendor.astra_convert as AC
                AC.ASSEMBLIES.update(CV.assembly_recipes())
                n = len(CV.variants())
                self.log_msg("INFO", f"Character presets: {n} looks from the game "
                                     f"({CV.catalog_source()}).")
            else:
                self.log_msg("INFO", "Character presets: built-in catalog "
                                     "(game look table not readable).")
        except Exception as ex:
            self.log_msg("WARNING", f"character preset catalog: {type(ex).__name__}: {ex}")

    def _prune_stale_selection(self):
        """Drop persisted checks that point at archives this scan did not find.

        2026-10-28: the owner moved the game folder; settings kept 19 checked
        PAK keys for the old root, so the export button counted a selection the
        table could not show and a preset looked applied while nothing was
        ticked. A key whose archive is not part of the current scan can never
        match a row again, so it is removed once per scan (and said out loud).
        """
        alive = {str(e.get("path", "")) for e in (self.archives or [])}
        alive |= {str(e.get("path", "")) for e in (self.mods_files or [])}
        if not self.archives:
            # No game detected at all: keep the remembered selection instead of
            # destroying it because the folder is temporarily unreachable.
            return
        stale_checked = {k for k in self._checked if str(k).split("\n", 1)[0] not in alive}
        stale_unchecked = {k for k in self._unchecked if str(k).split("\n", 1)[0] not in alive}
        stale_arch = {a for a in self._checked_archives if str(a) not in alive}
        if not (stale_checked or stale_unchecked or stale_arch):
            return
        self._checked -= stale_checked
        self._unchecked -= stale_unchecked
        self._checked_archives -= stale_arch
        self._checked_paks = {k for k in self._checked_paks if k in self._checked}
        self._checked_pak_count_by_archive = {}
        for key in self._checked_paks:
            arch = key.split("\n", 1)[0]
            self._checked_pak_count_by_archive[arch] = (
                self._checked_pak_count_by_archive.get(arch, 0) + 1)
        self.log_msg("WARNING", f"Selection cleaned: {len(stale_checked) + len(stale_arch)} "
                                "remembered item(s) pointed at archives that are not in the "
                                "current scan (game folder moved or archive removed).")

    def refresh_game_label(self):
        r = str(self.game_root) if self.game_root else "—"
        v = self.verinfo.get("version", "unknown")
        vs = I.t("version_unknown", self.lang) if v == "unknown" else v
        try:
            self.btn_game_path.setToolTip(f"{r}\n{vs}\nClick to choose another folder")
        except Exception:
            pass

    def refresh_sources_label(self):
        self.lbl_sources.setText(f"Game: {len(self.archives)} PSARC (mods excluded)\n"
                                 f"Mods: {len(self.mods_files)} files\n"
                                 f"Index: {len(self._index_cache)} archives cached")
        try:
            self.assets_sub.setText(f"{len(self.archives)} archives · "
                                    f"{len(self._index_cache)} indexed · "
                                    f"{len(self.mods_files)} mod files")
        except Exception:
            pass

    # ================= content index =================
    def index_fresh(self):
        for e in self.archives:
            c = self._index_cache.get(e["path"])
            if not c or c.get("error") or c.get("bytes") != e["bytes"] or c.get("mtime") != e["mtime"]:
                return False
        return True

    def maybe_auto_index(self):
        if self.index_fresh() or self.job is not None:
            self._update_index_label()
            return
        self.build_index(auto=True)

    def build_index(self, auto=False):
        if self.job is not None:
            if not auto:
                self.log_msg("WARNING", "Job already running.")
            return
        job = Job(self._index_worker, self.archives, dict(self._index_cache), label='index build')
        self._register_job(job, "index", "")
        self.btn_cancel.setEnabled(True)
        self.job = job
        self.progress.setVisible(True)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText("Indexing archive contents…")
        self.progress.setRange(0, 0)  # busy until first progress
        self.log_msg("INFO", "content index: building (TOC reads only, no unpacking)…")
        job.start()

    @staticmethod
    def _index_worker(archives, cache, progress=None, cancel=None, log=None):
        try:
            idx = SI.build(archives, cache, progress=progress, cancel=cancel, log=log)
            return {"index": idx, "errors": [v["error"] for v in idx.values() if v.get("error")]}
        except Exception as ex:
            import traceback
            return {"index": cache,
                    "errors": [f"index FATAL {type(ex).__name__}: {ex}\n{traceback.format_exc(limit=5)}"]}

    def _update_index_label(self):
        n = len(self._index_cache)
        # 2026-11-05: the hidden toolbar chip is gone; index state lives in the
        # status bar only
        if not self.archives:
            state = ""
        elif self.index_fresh():
            state = f"index: {n} archives OK"
        else:
            state = "index stale"
        if state:
            self.status.showMessage(state, 4000)

    # ================= tree =================
    def _status_of(self, e):
        return ES.status_for(self._extract_cache, e["path"], e["bytes"], e["mtime"])

    def _passes_filters(self, e, status):
        tf = self.cmb_type.currentText()
        if tf and tf != "All types":
            if pathlib.Path(e["path"]).suffix.lower() != tf:
                return False
        sf = self.cmb_status.currentText()
        if sf and sf != "All statuses":
            if status != sf:
                return False
        return True

    def reload_tree(self):
        """Rebuild the tree with signals blocked, then ALWAYS unblock them.

        2026-10-26 review (§3.2): the body used to call blockSignals(False) on
        every exit path with no try/finally. One exception inside _populate left
        the tree with signals blocked for the rest of the session — checkboxes
        silently stopped reacting, with no error anywhere. That is exactly the
        symptom class the user reported. The finally clause makes the state
        impossible to leak.
        """
        self.tree.blockSignals(True)
        self.tree.setSortingEnabled(False)
        try:
            self._reload_tree_body()
        finally:
            self.tree.blockSignals(False)
            self.tree.setSortingEnabled(False)

    def _reload_tree_body(self):
        self.tree.clear()
        # 2026-10-28: archives that hold at least one explicit checked entry —
        # one pass per reload, so the archive row can show a partial checkbox
        # without building a selection index for every collapsed PSARC.
        self._checked_prefix_archives = {str(k).split("\n", 1)[0] for k in self._checked
                                         if "\n" in str(k)}
        q = (self.cfg.get("search_query") or "").strip()
        if self.mode == "Mods":
            # Mods mode lists loose files directly and exposes every mod PSARC
            # as a lazy expandable container (PSARC -> folder -> PAK/file),
            # exactly like Game mode. TOC reads are cached; payloads are never
            # loaded just to build the tree.
            self._refresh_mods_index()
            if q:
                return self._reload_mods_search(q)
            items = self.mods_files
            shown = 0
            for e in items:
                status = self._status_of(e)
                it = self._top_item(e, status)
                self.tree.addTopLevelItem(it)
                shown += 1
                # restore expansion safely: only from cached index (no IO here)
                if e["path"] in self._expanded and e["path"].lower().endswith(".psarc"):
                    names = self._all_names(e["path"])
                    if names:
                        self._populate(it, e["path"], names, silent=True)
                        it.setExpanded(True)
            self.status.showMessage(f"{shown}/{len(items)} | {I.t('ready', self.lang)}")
            self._refresh_export_button()
            return
        # Game mode
        if q:
            hits = SI.search(self._index_cache, self.archives, q, SEARCH_CAP) if self._index_cache else [
                (e, [], 0) for e in self.archives
                if q.lower() in e["path"].lower() or q.lower() in pathlib.Path(e["path"]).name.lower()]
            shown_a = 0
            shown_c = 0
            for e, matched, total in hits:
                status = self._status_of(e)
                if not self._passes_filters(e, status):
                    continue
                # Preserve the complete index independently of the narrowed search view.
                cached_names = (self._index_cache.get(e["path"]) or {}).get("names", [])
                if cached_names:
                    self._tree_state[e["path"]] = {"state": "loaded", "names": cached_names}
                it = self._top_item(e, status)
                self.tree.addTopLevelItem(it)
                shown_a += 1
                if matched:
                    self._populate(it, e["path"], matched, silent=True, persist_state=False)
                    shown_c += len(matched)
                    if total > len(matched):
                        more = QTreeWidgetItem([f"… +{total - len(matched)} matches", "", "", "", "", ""])
                        more.setFlags(Qt.NoItemFlags)
                        more.setDisabled(True)
                        it.addChild(more)
                    self._sync_parent(it, e["path"])
                    # In search view the hierarchy contains matching paths only, so
                    # actor97/ellie-body.pak is represented by actor97 > ellie-body.pak.
                    it.setExpanded(True)
                else:
                    # The archive name matched, but none of the inner paths did.
                    # Keep the row expandable without eagerly materializing thousands
                    # of unrelated entries for broad searches such as "psarc".
                    marker = QTreeWidgetItem(["…", "", "", "", "", "Expand to browse contents"])
                    marker.setFlags(Qt.ItemIsEnabled)
                    marker.setDisabled(True)
                    it.addChild(marker)
                    it.setData(0, Qt.UserRole + 1, "search-archive-only")
            self.status.showMessage(f"search '{q}': {shown_a} archives, {shown_c} inner matches | {I.t('ready', self.lang)}")
            self._refresh_export_button()
            return
        shown = 0
        for e in self.archives:
            status = self._status_of(e)
            if not self._passes_filters(e, status):
                continue
            it = self._top_item(e, status)
            self.tree.addTopLevelItem(it)
            shown += 1
            # restore expansion safely: only from cached index (no IO here)
            if e["path"] in self._expanded:
                cached = (self._index_cache.get(e["path"]) or {}).get("names")
                if cached is not None:
                    self._populate(it, e["path"], cached, silent=True)
                    it.setExpanded(True)
        self.status.showMessage(f"{shown}/{len(self.archives)} | {I.t('ready', self.lang)}")
        self._refresh_export_button()

    # ================= Mods PSARC index/tree =================
    def _refresh_mods_index(self):
        """TOC-only refresh of mod PSARC entries in a background Job.

        Fresh entries (size + mtime match) cost one stat call; only new or
        changed containers are read, TOC/manifest bytes only. Reading the TOC
        of every fresh container used to freeze the window when entering Mods
        mode; now the tree paints with the previous index and repaints when
        the job lands. One bad container becomes a per-file error: it is
        logged and the row stays usable, the app never crashes.
        """
        if getattr(self, "_mods_index_job", None) is not None:
            return                      # a refresh is already reading
        from jobs import Job
        job = Job(lambda progress=None, cancel=None, log=None:
                  {"result": MI.build(self.mods_files, self._mods_index)},
                  label="mods index")
        self._mods_index_job = job
        self._register_job(job, "mods_index", "")

        def _done(res):
            self._mods_index_job = None
            if res.get("cancelled"):
                return
            new = res.get("result")
            if not isinstance(new, dict) or new == self._mods_index:
                return
            for arch, info in new.items():
                old_err = (self._mods_index.get(arch) or {}).get("error")
                if info.get("error") and info.get("error") != old_err:
                    self.log_msg("ERROR", f"mod archive {pathlib.Path(arch).name}: "
                                          f"{info['error']} (container skipped, app continues)")
            self._mods_index = new
            self._selection_indexes.clear()
            try:
                MI.save(self.paths["cache"], self._mods_index)
            except Exception as ex:
                self.log_msg("ERROR", f"mods index save failed: {ex}")
            # repaint only when something actually changed (this keeps the
            # refresh-once loop from re-arming itself on every keystroke)
            if self.mode == "Mods":
                self.reload_tree()

        job.signals.finished.connect(_done, Qt.QueuedConnection)
        job.start()

    def _mods_index_error(self, arch):
        return (self._mods_index.get(arch) or {}).get("error")

    def _reload_mods_search(self, q):
        """Search filenames AND the inside of mod PSARCs, keeping parent context."""
        hits = MI.search(self._mods_index, self.mods_files, q, SEARCH_CAP)
        shown_a = 0
        shown_c = 0
        for e, matched, total in hits:
            status = self._status_of(e)
            is_psarc = str(e["path"]).lower().endswith(".psarc")
            it = self._top_item(e, status)
            self.tree.addTopLevelItem(it)
            shown_a += 1
            if matched and is_psarc:
                # Preserve the complete mod index independently of the narrowed view.
                full_names = list((self._mods_index.get(e["path"]) or {}).get("names", []))
                if full_names:
                    self._tree_state[e["path"]] = {"state": "loaded", "names": full_names}
                self._populate(it, e["path"], matched, silent=True, persist_state=False)
                shown_c += len(matched)
                if total > len(matched):
                    more = QTreeWidgetItem([f"… +{total - len(matched)} matches", "", "", "", "", ""])
                    more.setFlags(Qt.NoItemFlags)
                    more.setDisabled(True)
                    it.addChild(more)
                self._sync_parent(it, e["path"])
                it.setExpanded(True)
            elif is_psarc and not self._mods_index_error(e["path"]):
                # The archive name matched, but none of the inner paths did.
                it.takeChildren()
                marker = QTreeWidgetItem(["…", "", "", "", "", "Expand to browse contents"])
                marker.setFlags(Qt.ItemIsEnabled)
                marker.setDisabled(True)
                it.addChild(marker)
                it.setData(0, Qt.UserRole + 1, "search-archive-only")
        self.tree.blockSignals(False)
        self.tree.setSortingEnabled(False)
        self.status.showMessage(f"search '{q}': {shown_a} mods files, {shown_c} inner matches | {I.t('ready', self.lang)}")
        self._refresh_export_button()

    def _top_item(self, e, status):
        p = pathlib.Path(e["path"])
        is_psarc = p.suffix.lower() == ".psarc"
        it = QTreeWidgetItem([p.name, p.suffix or "file", _size_bytes(e.get("bytes")),
                              "…" if is_psarc else "", e["path"], status])
        # Manual tri-state (no ItemIsAutoTristate): parent checkbox is independent;
        # whole-archive selection lives in _checked_archives and survives child loads.
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        idx = self._selection_indexes.get(e["path"])
        if idx is not None:
            code = idx.root_state()
            root_state = Qt.Checked if code == 2 else Qt.PartiallyChecked if code == 1 else Qt.Unchecked
        elif e["path"] in self._checked_archives:
            root_state = Qt.Checked
        elif e["path"] in getattr(self, "_checked_prefix_archives", ()):
            # 2026-10-28 (user report): after a restart the archive row showed
            # Unchecked even though its PAKs were still selected, because the
            # tristate was only derived from a lazily built selection index.
            # The prefix set is rebuilt from the persisted selection on every
            # reload, so the row is honest without reading a single TOC.
            root_state = Qt.PartiallyChecked
        else:
            root_state = Qt.Unchecked
        it.setCheckState(0, root_state)
        it.setData(0, Qt.UserRole, e)
        it.setToolTip(0, e["path"])
        it.setToolTip(4, e["path"])
        if is_psarc:
            st = self._tree_state.get(e["path"], {}).get("state")
            if st != "empty":
                ph = QTreeWidgetItem(["…", "", "", "", "", ""])
                ph.setFlags(Qt.ItemIsEnabled)  # arrow only, never a checkbox
                ph.setDisabled(True)
                it.addChild(ph)
        return it

    @staticmethod
    def _folder_item(folder_name, arch, relative_dir):
        item = QTreeWidgetItem([folder_name, "Folder", "", "", arch, "Folder"])
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(0, Qt.Unchecked)
        item.setData(0, Qt.UserRole, {"path": relative_dir, "archive": arch, "is_dir": True})
        item.setToolTip(0, relative_dir + "/")
        return item

    @staticmethod
    def _child_item(source_path, arch, display_path=None):
        # The display path is normalized for a readable tree, while UserRole keeps
        # the exact PSARC TOC string required by the extractor (some TOCs use '\\').
        clean = TP.normalize_entry_path(display_path if display_path is not None else source_path) or str(source_path)
        c = QTreeWidgetItem([clean.rsplit("/", 1)[-1], pathlib.Path(clean).suffix or "file",
                             "", "", arch, "listed"])
        c.setFlags(c.flags() | Qt.ItemIsUserCheckable)
        c.setCheckState(0, Qt.Unchecked)
        c.setData(0, Qt.UserRole, {"path": source_path, "archive": arch, "is_dir": False})
        c.setToolTip(0, clean)
        c.setToolTip(4, arch)
        return c

    def _all_names(self, arch):
        state = self._tree_state.get(arch) or {}
        names = state.get("names")
        if names is None:
            names = (self._index_cache.get(arch) or {}).get("names")
        if names is None:
            # Mod PSARC indexes live in a separate cache keyed by the same
            # absolute source path, so same-named game/mod archives never collide.
            names = (self._mods_index.get(arch) or {}).get("names", [])
        # Keep the exact archive TOC name for extraction. Unsafe paths are excluded
        # from folder-selection operations by normalize_entry_path returning None.
        return [str(n) for n in names if TP.normalize_entry_path(n)]

    def _iter_file_items(self, item):
        for i in range(item.childCount()):
            child = item.child(i)
            data = child.data(0, Qt.UserRole) or {}
            if data.get("archive") and data.get("path") and not data.get("is_dir"):
                yield child
            yield from self._iter_file_items(child)

    def _populate(self, top_item, arch, names, silent=False, persist_state=True):
        """Build true nested folders from PSARC-relative names without extracting data."""
        top_item.takeChildren()
        if not names:
            if persist_state:
                self._tree_state[arch] = {"state": "empty", "names": []}
            top_item.setText(3, "0")
            return

        tree_model = TP.build_entry_hierarchy(names, CHILD_CAP)
        # Search views are sparse. Build/cache the selection index only from the full TOC
        # already stored in _tree_state/_index_cache/_mods_index; never index only matches.
        selection_index = self._selection_index(arch, names if persist_state else None)
        previous_block = self.tree.signalsBlocked()
        previous_sort = self.tree.isSortingEnabled()
        self.tree.blockSignals(True)
        self.tree.setSortingEnabled(False)
        try:
            whole = arch in self._checked_archives

            def append_node(parent_item, model_node):
                for folder_name in sorted(model_node["dirs"], key=str.casefold):
                    child_model = model_node["dirs"][folder_name]
                    folder = self._folder_item(folder_name, arch, child_model["path"])
                    parent_item.addChild(folder)
                    append_node(folder, child_model)
                    # Search results are sparse trees of only matching paths: expand
                    # those ancestors automatically so users see why each result matched.
                    if not persist_state or (child_model["path"] and arch + "\n" + child_model["path"] in self._expanded_paths):
                        folder.setExpanded(True)
                for file_model in sorted(model_node["files"], key=lambda row: row["name"].casefold()):
                    rel_path = file_model["path"]
                    source_path = file_model.get("source_path", rel_path)
                    file_item = self._child_item(source_path, arch, display_path=rel_path)
                    if selection_index is not None:
                        selected = selection_index.is_selected(source_path)
                    else:
                        ck = arch + "\n" + source_path
                        selected = whole or ck in self._checked
                    if selected:
                        file_item.setCheckState(0, Qt.Checked)
                    parent_item.addChild(file_item)

            append_node(top_item, tree_model["root"])
            if tree_model["truncated"]:
                more = QTreeWidgetItem([f"… +{tree_model['truncated']} files", "", "", "", "", ""])
                more.setFlags(Qt.NoItemFlags)
                more.setDisabled(True)
                top_item.addChild(more)
                if not silent:
                    self.log_msg("WARNING", f"{pathlib.Path(arch).name}: showing {len(tree_model['files'])} of {len(names)} files")
            if tree_model["rejected"] and not silent:
                self.log_msg("WARNING", f"{pathlib.Path(arch).name}: hidden unsafe paths: {tree_model['rejected']}")
            if persist_state:
                self._tree_state[arch] = {"state": "loaded", "names": list(names)}
            top_item.setText(3, str(len(names)))
            self._sync_parent(top_item, arch)
        finally:
            self.tree.setSortingEnabled(previous_sort)
            self.tree.blockSignals(previous_block)

    def _find_top(self, arch):
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            e = it.data(0, Qt.UserRole) or {}
            if e.get("path") == arch:
                return it
        return None

    def _selection_index(self, arch, names=None):
        """Return/create one TOC selection index for an archive.

        The index is deliberately lazy: initial game scans do not build one for every
        PSARC. A full TOC is supplied on first expansion; search views reuse that full
        cache rather than mistakenly indexing only their sparse matches.
        """
        if not arch:
            return None
        existing = self._selection_indexes.get(arch)
        if existing is not None:
            return existing
        full_names = self._all_names(arch)
        if not full_names and names:
            full_names = list(names)
        if not full_names:
            return None
        try:
            idx = ArchiveSelectionIndex(full_names)
            prefix = str(arch) + "\n"
            explicit = [entry[len(prefix):] for entry in self._checked
                        if entry.startswith(prefix)]
            excluded = [entry[len(prefix):] for entry in self._unchecked
                        if entry.startswith(prefix)]
            idx.restore(whole=arch in self._checked_archives,
                        explicit=explicit, excluded=excluded)
            self._selection_indexes[arch] = idx
            return idx
        except Exception as ex:
            self.log_msg("ERROR", f"selection index failed for {pathlib.Path(arch).name}: {type(ex).__name__}: {ex}")
            return None

    @staticmethod
    def _key_is_pak(key):
        """True when an explicit-selection key encodes an internal PAK path."""
        if "\n" not in str(key):
            return False
        return str(key).split("\n", 1)[1].casefold().endswith(".pak")

    def _set_explicit_file_check(self, arch, raw_path, selected):
        """Update explicit selection and its per-archive PAK counter incrementally."""
        key = str(arch) + "\n" + str(raw_path)
        selected = bool(selected)
        was_selected = key in self._checked
        if was_selected == selected:
            return
        if selected:
            self._checked.add(key)
        else:
            self._checked.discard(key)
        if str(raw_path).casefold().endswith(".pak"):
            if selected:
                self._checked_paks.add(key)
                self._checked_pak_count_by_archive[arch] = self._checked_pak_count_by_archive.get(arch, 0) + 1
            else:
                self._checked_paks.discard(key)
                count = self._checked_pak_count_by_archive.get(arch, 0) - 1
                if count > 0:
                    self._checked_pak_count_by_archive[arch] = count
                else:
                    self._checked_pak_count_by_archive.pop(arch, None)

    def _clear_archive_selection_keys(self, arch):
        prefix = str(arch) + "\n"
        self._checked = {key for key in self._checked if not key.startswith(prefix)}
        self._unchecked = {key for key in self._unchecked if not key.startswith(prefix)}
        self._checked_paks = {key for key in self._checked_paks if not key.startswith(prefix)}
        self._checked_pak_count_by_archive.pop(arch, None)

    def _set_archive_whole_selection(self, arch, selected):
        self._clear_archive_selection_keys(arch)
        idx = self._selection_indexes.get(arch)
        if idx is not None:
            idx.set_whole(bool(selected))
        if selected:
            self._checked_archives.add(arch)
        else:
            self._checked_archives.discard(arch)

    def _store_index_file_state(self, arch, idx, raw_path):
        """Mirror one indexed choice into the compact persistent selection sets."""
        key = str(arch) + "\n" + str(raw_path)
        if idx.whole:
            self._checked_archives.add(arch)
            self._set_explicit_file_check(arch, raw_path, False)
            if idx.is_excluded(raw_path):
                self._unchecked.add(key)
            else:
                self._unchecked.discard(key)
        else:
            self._checked_archives.discard(arch)
            self._unchecked.discard(key)
            self._set_explicit_file_check(arch, raw_path, idx.is_explicit(raw_path))

    def _normalize_empty_whole_selection(self, arch, idx):
        # Do this only after a complete file/folder interaction; normalizing in the
        # middle of a folder loop would change subsequent entries from exclusions
        # into explicit selections.
        if idx is not None and idx.whole and idx.selected_count <= 0:
            idx.set_whole(False)
            self._set_archive_whole_selection(arch, False)

    def _item_check_state(self, item, arch, idx):
        data = item.data(0, Qt.UserRole) or {}
        if data.get("marker") or data.get("path") is None:
            return None
        if item.parent() is None:
            if data.get("path") != arch:
                return None
            if idx is not None:
                return (Qt.Checked if idx.root_state() == 2 else
                        Qt.PartiallyChecked if idx.root_state() == 1 else Qt.Unchecked)
            prefix = str(arch) + "\n"
            if arch in self._checked_archives:
                return Qt.Checked
            if any(k.startswith(prefix) for k in self._checked):
                return Qt.PartiallyChecked
            return Qt.Unchecked
        if data.get("archive") != arch:
            return None
        if data.get("is_dir"):
            if idx is None:
                return Qt.Unchecked
            _total, _selected, state = idx.directory_state(data.get("path", ""))
        else:
            if idx is None:
                key = str(arch) + "\n" + str(data.get("path", ""))
                selected = arch in self._checked_archives or key in self._checked
                return Qt.Checked if selected else Qt.Unchecked
            state = 2 if idx.is_selected(data.get("path", "")) else 0
        return Qt.Checked if state == 2 else Qt.PartiallyChecked if state == 1 else Qt.Unchecked

    SYNC_CHUNK = 1200  # tree nodes per event-loop chunk when syncing a big subtree

    def _sync_subtree_budgeted(self, root_item, arch, idx):
        """Walk up to SYNC_CHUNK nodes synchronously, defer the rest to the event loop.

        Each chunk derives states from the live selection index, so user edits
        between chunks stay consistent. Signals are blocked only around each
        chunk's own setCheckState calls, exactly like the synchronous walks.
        Returns True when the whole subtree was done synchronously.
        """
        if root_item is None or idx is None:
            return True
        stack = [root_item]
        tree = self.tree
        previous_block = tree.signalsBlocked()
        tree.blockSignals(True)
        try:
            processed = 0
            while stack and processed < self.SYNC_CHUNK:
                node = stack.pop()
                state = self._item_check_state(node, arch, idx)
                if state is not None and node.checkState(0) != state:
                    node.setCheckState(0, state)
                processed += 1
                for i in range(node.childCount()):
                    stack.append(node.child(i))
        finally:
            tree.blockSignals(previous_block)
        if not stack:
            return True

        def step():
            if getattr(self, "_closing", False):
                return
            block = tree.signalsBlocked()
            tree.blockSignals(True)
            try:
                done = 0
                while stack and done < self.SYNC_CHUNK:
                    node = stack.pop()
                    state = self._item_check_state(node, arch, idx)
                    if state is not None and node.checkState(0) != state:
                        node.setCheckState(0, state)
                    done += 1
            except RuntimeError:
                # Tree items were deleted mid-walk (reload/repopulate); a deferred
                # sync against a rebuilt tree is meaningless, so drop the rest.
                stack.clear()
                return
            finally:
                tree.blockSignals(block)
            if stack:
                self.status.showMessage(f"Syncing selection… ~{len(stack)} items left")
                QTimer.singleShot(0, step)
            else:
                self.status.showMessage(f"{len(self.archives)} | {I.t('ready', self.lang)}")
                self._refresh_export_button()

        QTimer.singleShot(0, step)
        return False

    def _sync_parent_responsive(self, top_item, arch):
        """Root-toggle sync that must not freeze the UI on huge expanded trees."""
        if top_item is None or not arch:
            return
        idx = self._selection_index(arch)
        if not self._sync_subtree_budgeted(top_item, arch, idx):
            self._refresh_export_button()

    def _sync_visible_subtree_responsive(self, item, arch, idx):
        """Folder-toggle sync: same budget pattern as root toggles."""
        if item is None:
            return
        old_updates = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            self._sync_subtree_budgeted(item, arch, idx)
        finally:
            self.tree.setUpdatesEnabled(old_updates)

    def _sync_parent(self, top_item, arch):
        """Synchronize visible tree checkboxes using cached O(1) counters.

        This is used when building/rebuilding a tree or toggling the root archive.
        Ordinary leaf clicks use _sync_ancestors and do not walk the full tree.
        """
        if top_item is None or not arch:
            return
        idx = self._selection_index(arch)
        previous_block = self.tree.signalsBlocked()
        self.tree.blockSignals(True)
        try:
            def walk(node):
                state = self._item_check_state(node, arch, idx)
                if state is not None and node.checkState(0) != state:
                    node.setCheckState(0, state)
                for i in range(node.childCount()):
                    walk(node.child(i))
            walk(top_item)
        finally:
            self.tree.blockSignals(previous_block)

    def _sync_visible_subtree(self, item, arch, idx):
        """Update only a folder and its currently materialized descendants."""
        if item is None:
            return
        old_updates = self.tree.updatesEnabled()
        previous_block = self.tree.signalsBlocked()
        self.tree.setUpdatesEnabled(False)
        self.tree.blockSignals(True)
        try:
            def walk(node):
                state = self._item_check_state(node, arch, idx)
                if state is not None and node.checkState(0) != state:
                    node.setCheckState(0, state)
                for i in range(node.childCount()):
                    walk(node.child(i))
            walk(item)
        finally:
            self.tree.blockSignals(previous_block)
            self.tree.setUpdatesEnabled(old_updates)

    def _sync_ancestors(self, item, arch):
        """Update only the ancestor chain after a single file/folder change."""
        idx = self._selection_index(arch)
        previous_block = self.tree.signalsBlocked()
        self.tree.blockSignals(True)
        try:
            node = item.parent() if item is not None else None
            while node is not None:
                state = self._item_check_state(node, arch, idx)
                if state is not None and node.checkState(0) != state:
                    node.setCheckState(0, state)
                node = node.parent()
        finally:
            self.tree.blockSignals(previous_block)

    def reset_filters(self):
        self.assets_search.clear()
        self.cmb_type.setCurrentIndex(0)
        self.cmb_status.setCurrentIndex(0)
        self.reload_tree()

    def on_item_changed(self, item, col):
        if col != 0:
            return
        self._save_timer.start()
        data = item.data(0, Qt.UserRole) or {}
        checked = item.checkState(0) == Qt.Checked
        partial = item.checkState(0) == Qt.PartiallyChecked
        if item.parent() is None:
            arch = data.get("path")
            if not arch:
                return
            if self.mode == "Mods" and item.childCount() == 0:
                # Loose mod files are represented as top-level leaf entries.
                self._set_archive_whole_selection(arch, checked)
                self._refresh_export_button()
                return
            if checked:
                self._set_archive_whole_selection(arch, True)
            elif not partial:
                self._set_archive_whole_selection(arch, False)
            else:
                # Partially checked is a derived state; do not expand a whole selection
                # into individual paths in response to a Qt parent-state notification.
                self._checked_archives.discard(arch)
            self._sync_parent_responsive(item, arch)
            self._refresh_export_button()
            return

        arch = data.get("archive")
        rel = data.get("path")
        if not arch or not rel or data.get("marker"):
            return
        idx = self._selection_index(arch)
        if idx is None:
            # Defensive fallback for a tree item created before its full TOC was indexed.
            ck = str(arch) + "\n" + str(rel)
            if data.get("is_dir"):
                prefix = (TP.normalize_entry_path(rel) or str(rel)).rstrip("/") + "/"
                names = self._all_names(arch)
                matches = [n for n in names if (TP.normalize_entry_path(n) or "").startswith(prefix)]
                for n in matches:
                    key = str(arch) + "\n" + n
                    if arch in self._checked_archives:
                        # Fallback only: keep whole-selection exceptions compact.
                        if checked:
                            self._unchecked.discard(key)
                        else:
                            self._unchecked.add(key)
                    else:
                        self._set_explicit_file_check(arch, n, checked)
                        self._unchecked.discard(key)
            else:
                key = str(arch) + "\n" + str(rel)
                if arch in self._checked_archives:
                    if checked:
                        self._unchecked.discard(key)
                    else:
                        self._unchecked.add(key)
                else:
                    self._set_explicit_file_check(arch, rel, checked)
                    self._unchecked.discard(key)
            self._sync_ancestors(item, arch)
            self._refresh_export_button()
            return

        if data.get("is_dir"):
            changed = idx.set_directory(rel, checked)
            # Store only changed descendants. Whole-archive state remains compact as
            # root + exclusions instead of converting the rest of the archive to N keys.
            for raw in changed:
                self._store_index_file_state(arch, idx, raw)
            self._normalize_empty_whole_selection(arch, idx)
            self._sync_visible_subtree_responsive(item, arch, idx)
        else:
            idx.set_file(rel, checked)
            self._store_index_file_state(arch, idx, rel)
            self._normalize_empty_whole_selection(arch, idx)
        self._sync_ancestors(item, arch)
        self._refresh_export_button()

    def _on_header_sort(self, logical_index):
        """One-shot user sort: auto-sort stays off to keep checkbox clicks cheap."""
        hdr = self.tree.header()
        order = Qt.DescendingOrder if (hdr.sortIndicatorSection() == logical_index
                                       and hdr.sortIndicatorOrder() == Qt.AscendingOrder) else Qt.AscendingOrder
        hdr.setSortIndicator(logical_index, order)
        previous_block = self.tree.signalsBlocked()
        self.tree.blockSignals(True)
        try:
            self.tree.sortItems(logical_index, order)
        finally:
            self.tree.blockSignals(previous_block)

    def header_menu(self, pos):
        hdr = self.tree.header()
        m = QMenu(self)
        for i, c in enumerate(COLS):
            act = m.addAction(hdr.model().headerData(i, Qt.Horizontal) or c)
            act.setCheckable(True)
            act.setChecked(not hdr.isSectionHidden(i))
            act.toggled.connect(lambda on, _i=i: self._set_column_visible(_i, on))
        m.addSeparator()
        m.addAction("Reset columns", self.reset_columns)
        m.exec(hdr.mapToGlobal(pos))
        try:
            self.cfg["header"] = bytes(self.tree.header().saveState()).hex()
            S.save_settings(self.cfg)
            self._sync_window_menu()
        except Exception:
            pass

    def reset_columns(self):
        hdr = self.tree.header()
        for i, width in enumerate((420, 76, 108, 82, 280, 125)):
            hdr.setSectionHidden(i, i == 3)   # Children is always empty
            hdr.resizeSection(i, width)
        self._sync_window_menu()
        try:
            self._save_state()
        except Exception:
            pass

    # ================= lazy expand (state machine, UI-thread populate) =================
    def on_expand(self, item):
        self._save_timer.start()
        if item.parent() is not None:
            data = item.data(0, Qt.UserRole) or {}
            if data.get("is_dir") and data.get("archive") and data.get("path"):
                self._expanded_paths.add(data["archive"] + "\n" + data["path"])
            return  # internal folders are already indexed; no disk I/O on expand
        e = item.data(0, Qt.UserRole) or {}
        arch = e.get("path")
        if not arch or not arch.lower().endswith(".psarc"):
            return
        if item.data(0, Qt.UserRole + 1) == "search-archive-only":
            item.setData(0, Qt.UserRole + 1, None)
            names = self._all_names(arch)
            self._populate(item, arch, names, silent=True, persist_state=False)
            self._expanded.add(arch)
            return
        st = self._tree_state.get(arch, {}).get("state", "unloaded")
        if st in ("loaded", "loading", "empty"):
            if st == "loaded":
                self._populate(item, arch, self._all_names(arch), silent=True)
                self._sync_parent_responsive(item, arch)
                self._expanded.add(arch)
            return  # native collapse/expand; never reload, never duplicate
        # Failed containers can be retried by collapsing and expanding again.
        # 2026-10-30 (review): on_expand is the only job launcher that did not
        # check for a running heavy job. Its finished slot mutates
        # _index_cache/_mods_index while an export worker iterates the same
        # dicts — "dictionary changed size during iteration" aborted a whole
        # export mid-run. Expand must wait like every other launcher.
        if self.job is not None:
            self.log_msg("WARNING", "Job already running; expand deferred — "
                                    "try again after it finishes.")
            self._tree_state.pop(arch, None)
            return
        self._tree_state[arch] = {"state": "loading", "names": []}
        self.progress.setVisible(True)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText("Reading archive: " + pathlib.Path(arch).name)
        self.progress.setRange(0, 0)
        self.btn_cancel.setEnabled(True)
        # replace placeholder with busy marker (no checkbox)
        item.takeChildren()
        busy = QTreeWidgetItem(["…", "", "", "", "", "loading…"])
        busy.setFlags(Qt.ItemIsEnabled); busy.setDisabled(True)
        item.addChild(busy)
        job = Job(self._list_children, arch, label='expand archive')
        self._register_job(job, "expand", arch)
        job.start()

    @Slot(object)
    def on_collapse(self, item):
        self._save_timer.start()
        if item.parent() is None:
            data = item.data(0, Qt.UserRole) or {}
            if data.get("path"):
                self._expanded.discard(data["path"])
        else:
            data = item.data(0, Qt.UserRole) or {}
            if data.get("is_dir") and data.get("archive") and data.get("path"):
                self._expanded_paths.discard(data["archive"] + "\n" + data["path"])

    def _list_children(self, psarc_path, progress=None, cancel=None, log=None):
        try:
            names = PA.list_names(pathlib.Path(psarc_path))
            return {"arch": psarc_path, "names": names, "errors": []}
        except Exception as ex:
            import traceback
            return {"arch": psarc_path, "names": [],
                    "errors": [f"expand {type(ex).__name__}: {ex}"] ,
                    "trace": traceback.format_exc(limit=3)}

    # ================= job plumbing (all UI updates on UI thread) =================
    def _register_job(self, job, kind, arch, extra=None):
        info = {"kind": kind, "arch": arch, "job": job}
        if extra:
            info.update(extra)
        self._pending[job.job_id] = info
        job.signals.progress.connect(self._on_job_progress, Qt.QueuedConnection)
        job.signals.message.connect(self._on_job_message, Qt.QueuedConnection)
        job.signals.finished.connect(self._on_job_finished, Qt.QueuedConnection)

    @Slot(int, int, str)
    def _on_job_progress(self, done, total, name):
        self.progress.setVisible(True)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText(name[:180])
        if total and total > 0:
            self.progress.setRange(0, max(total, 1))
            self.progress.setValue(min(done, total))
        else:
            self.progress.setRange(0, 0)
        self.status.showMessage(name[:140])

    @Slot(str, str)
    def _on_job_message(self, level, text):
        self.log_msg(level, text)

    @Slot(dict)
    def _on_job_finished(self, res):
        info = self._pending.pop(res.get("job_id", ""), None)
        if info is None:
            return
        kind, arch, job = info["kind"], info["arch"], info["job"]
        if job is self.job:
            self.job = None
        if kind == "expand":
            self._finish_expand(arch, res)
        elif kind == "index":
            self._finish_index(res)
        elif kind == "extract":
            self._finish_extract(res)
            # Mixed Mods selection: container entries were extracted above;
            # additionally selected loose files are copied afterwards.
            then_copy = (info or {}).get("then_copy")
            if then_copy and not res.get("cancelled") and not getattr(self, "_closing", False):
                self.log_msg("INFO", f"Mods: also copying {len(then_copy)} loose file(s) to Output/Mods/manual--copy/raw")
                self._run_mods_copy(list(then_copy))
        elif kind == "export":
            self._finish_export_assets(res)
        elif kind == "build_mod":
            self._set_actions_loading(False)
            self.btn_cancel.setEnabled(False)
            self.mod_build_view.on_build_finished(res)
        elif kind == "preexport":
            for e in res.get("errors", []):
                self.log_msg("ERROR", e)
            try:
                added = res.get("added") or {}
                if added:
                    self._index_cache.update(added)
                    SI.save(self.paths["cache"], self._index_cache)
                    self._update_index_label()
                    self.refresh_sources_label()
            except Exception as ex:
                self.log_msg("ERROR", f"pre-export index save failed: {ex}")
            then = info.get("then")
            if res.get("cancelled"):
                pass
            elif res.get("errors"):
                # 2026-10-30 (review): a failed pre-export index used to abort
                # the export silently — the user's Export click appeared to do
                # nothing beyond log lines. Surface a terminal dialog, the same
                # way a failed export reports itself.
                box = QMessageBox(self)
                box.setWindowTitle("Export Assets")
                box.setIcon(QMessageBox.Warning)
                box.setText("Pre-export indexing failed; the export was NOT started.\n"
                            "Check the log for details, then try Export again.")
                box.setDetailedText("\n".join(res.get("errors") or []))
                box.exec()
            elif callable(then):
                try:
                    then()
                except Exception as ex:
                    self.log_msg("ERROR", f"export prepare failed: {type(ex).__name__}: {ex}")
        if not self._pending and self.job is None:
            self.btn_cancel.setEnabled(False)
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.progress.setVisible(False)
            self.lbl_progress_status.setVisible(False)
            self.lbl_progress_status.setText("No active operation")

    def _finish_expand(self, arch, res):
        errs = res.get("errors", [])
        top = self._find_top(arch)
        if errs:
            self._tree_state[arch] = {"state": "failed", "names": [], "error": "; ".join(errs)[:500]}
            if top is not None:
                top.takeChildren()
                bad = QTreeWidgetItem(["✕", "", "", "", "", "Failed"])
                bad.setFlags(Qt.NoItemFlags); bad.setDisabled(True)
                top.addChild(bad)
            self.log_msg("ERROR", f"expand {pathlib.Path(arch).name}: {'; '.join(errs)[:400]} "
                                   f"(archive marked Failed, app continues)")
            return
        names = res.get("names", [])
        # update the owning content index opportunistically (game and mods
        # caches are separate; the path decides which one owns this archive)
        try:
            owned = False
            for e in self.archives:
                if e["path"] == arch:
                    self._index_cache[arch] = {"bytes": e["bytes"], "mtime": e["mtime"], "names": names}
                    owned = True
                    break
            if not owned:
                for e in self.mods_files:
                    if e["path"] == arch:
                        entry = dict(self._mods_index.get(arch) or {})
                        entry.update({"bytes": e["bytes"], "mtime": e["mtime"],
                                      "sid": MI.source_id(arch, e["bytes"], e["mtime"]),
                                      "names": names})
                        entry.pop("error", None)
                        self._mods_index[arch] = entry
                        try:
                            MI.save(self.paths["cache"], self._mods_index)
                        except Exception:
                            pass
                        break
        except Exception:
            pass
        if top is None:
            # item filtered out meanwhile: keep loaded state, no widget touch
            self._tree_state[arch] = {"state": "loaded", "names": names}
            return
        try:
            self._populate(top, arch, names)
            self._sync_parent_responsive(top, arch)
            self._expanded.add(arch)
        except Exception as ex:
            self._tree_state[arch] = {"state": "failed", "names": [], "error": str(ex)[:300]}
            self.log_msg("ERROR", f"tree populate {pathlib.Path(arch).name}: {type(ex).__name__}: {ex}")

    def _finish_index(self, res):
        errs = res.get("errors", [])
        if isinstance(res.get("index"), dict):
            self._index_cache = res["index"]
            # Rebuild per-archive selection counters against refreshed TOCs while keeping
            # the canonical checked/unchecked settings intact.
            self._selection_indexes.clear()
            try:
                SI.save(self.paths["cache"], self._index_cache)
            except Exception as ex:
                errs = list(errs) + [f"index save failed: {ex}"]
        self._update_index_label()
        self.refresh_sources_label()
        for e in errs[:5]:
            self.log_msg("ERROR", e)
        if not errs and not res.get("cancelled"):
            self.log_msg("SUCCESS", f"content index ready: {len(self._index_cache)} archives")
        # reload search view if query active
        if (self.cfg.get("search_query") or "").strip():
            self.reload_tree()

    def cancel_job(self):
        for info in list(self._pending.values()):
            try:
                info["job"].cancel()
            except Exception:
                pass
        # 2026-10-30 (review): the startup scan job is not registered in
        # _pending, so during the initial scan the enabled Cancel button was a
        # no-op. Cancel it too.
        scan_job = getattr(self, "_scan_job", None)
        if scan_job is not None:
            try:
                scan_job.cancel()
            except Exception:
                pass
        self.log_msg("INFO", "cancel requested (worker stops at its next safe checkpoint)")

    # ================= selection & extract =================
    def _collect(self):
        """Return full-archive selections and per-archive exact TOC paths.

        Whole-archive choices with exclusions stay compact in settings but are expanded
        only when the actual extraction/export job is collected.
        """
        allowed = {e['path'] for e in (self.mods_files if self.mode == 'Mods' else self.archives)}
        full = []
        per = {}
        whole_archives = sorted(self._checked_archives & allowed)
        for arch in whole_archives:
            prefix = str(arch) + "\n"
            excluded = {key[len(prefix):] for key in self._unchecked if key.startswith(prefix)}
            if not excluded:
                full.append(arch)
                continue
            names = self._all_names(arch)
            if not names:
                # Do not silently drop a checked archive because its index is stale.
                # Keep the full source selected and let the worker report its actual result.
                full.append(arch)
                continue
            remaining = [name for name in names if name not in excluded]
            if remaining:
                per[arch] = remaining
        full_set = set(full) | set(whole_archives)
        for ck in self._checked:
            if "\n" not in ck:
                continue
            arch, inner = ck.split("\n", 1)
            if arch in allowed and arch not in full_set:
                per.setdefault(arch, []).append(inner)
        for arch in list(per):
            per[arch] = sorted(set(per[arch]))
            if not per[arch]:
                per.pop(arch, None)
        return full, per

    def _current_item_archive(self):
        it = self.tree.currentItem()
        if it is None:
            return None
        while it.parent() is not None:
            it = it.parent()
        e = it.data(0, Qt.UserRole) or {}
        return e.get("path")

    def run_extract_archive(self):
        full, per = self._collect()
        if self.mode == "Mods":
            return self._run_mods_extract_or_copy(archive_button=True)
        if not full and per:
            self.run_extract_selected(); return
        if not full:
            self.log_msg("WARNING", "Nothing selected."); return
        self._run_extract({a: None for a in full}, "Extract Archive")

    def run_extract_selected(self):
        full, per = self._collect()
        if self.mode == "Mods":
            return self._run_mods_extract_or_copy(archive_button=False)
        wanted = {a: None for a in full}
        wanted.update(per)
        if not wanted:
            self.log_msg("WARNING", "Nothing selected."); return
        self._run_extract(wanted, "Extract Selected Files")

    # ================= Mods extraction (PSARC entries vs loose copy) =================
    def _split_mods_selection(self, full, per):
        """Split a Mods selection into PSARC entry extraction vs loose-file copy.

        Returns (psarc_wanted, loose_files). psarc_wanted maps a mod PSARC path
        to None (whole container) or to a sorted list of exact inner TOC paths.
        A selected container is NEVER merely copied to Output.
        """
        psarc_wanted, loose = {}, []
        for a in full or []:
            if str(a).lower().endswith(".psarc"):
                psarc_wanted.setdefault(a, None)
            else:
                loose.append(a)
        for arch, inners in (per or {}).items():
            if str(arch).lower().endswith(".psarc"):
                if psarc_wanted.get(arch) is None and arch in psarc_wanted:
                    continue  # whole container already selected
                psarc_wanted.setdefault(arch, [])
                if psarc_wanted[arch] is not None:
                    psarc_wanted[arch] = sorted(set(psarc_wanted[arch]) | set(inners or []))
            else:
                loose.extend(inners or [])
        return psarc_wanted, sorted(set(loose))

    def _run_mods_extract_or_copy(self, archive_button):
        full, per = self._collect()
        psarc_wanted, loose = self._split_mods_selection(full, per)
        if archive_button:
            whole = {a: None for a, v in psarc_wanted.items() if v is None}
            if whole:
                self._run_mods_extract(whole, "Extract Archive",
                                       then_copy=loose or None)
                return
            if psarc_wanted:
                # Only inner entries picked: Extract Archive degrades to Selected.
                wanted = {a: list(v) for a, v in psarc_wanted.items()}
                self._run_mods_extract(wanted, "Extract Selected Files",
                                       then_copy=loose or None)
                return
            if loose:
                self._run_mods_copy(loose); return
            self.log_msg("WARNING", "Nothing selected."); return
        if psarc_wanted:
            wanted = {a: (None if v is None else list(v)) for a, v in psarc_wanted.items()}
            self._run_mods_extract(wanted, "Extract Selected Files",
                                   then_copy=loose or None)
            return
        if loose:
            self._run_mods_copy(loose); return
        self.log_msg("WARNING", "Nothing selected.")

    def _run_mods_extract(self, wanted: dict, title: str, then_copy=None):
        """Real entry extraction from mod PSARC containers.

        Entries land under Output/Mods/<archive-stem>--<stable-id>/raw/ with
        original bytes preserved (atomic temp-to-final writes, traversal and
        collision guards, manifests, honest Success/Partial/Failed/Cancelled).
        """
        if self.job is not None:
            self.log_msg("WARNING", "Job already running."); return
        out_root = self.paths["output_mods"]
        self.btn_cancel.setEnabled(True)
        self.progress.setVisible(True)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText("Preparing extraction…")
        self.progress.setRange(0, 100); self.progress.setValue(0)
        self._set_actions_loading(True)
        self.log_msg("INFO", f"Mods {title}: {len(wanted)} containers")
        job = Job(self._do_extract, wanted, out_root, title, label=title or 'extract')
        self.job = job
        self._register_job(job, "extract", "", {"then_copy": list(then_copy)} if then_copy else None)
        job.start()

    def _run_extract(self, wanted: dict, title: str):
        if self.job is not None:
            self.log_msg("WARNING", "Job already running."); return
        out_root = self.paths["output_game"]
        self.btn_cancel.setEnabled(True)
        self.progress.setVisible(True)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText("Preparing extraction…")
        self.progress.setRange(0, 100); self.progress.setValue(0)
        self._set_actions_loading(True)
        self.log_msg("INFO", f"{title}: {len(wanted)} archives")
        job = Job(self._do_extract, wanted, out_root, title, label=title or 'extract')
        self.job = job
        self._register_job(job, "extract", "")
        job.start()

    def _set_actions_loading(self, busy: bool):
        for b in (self.btn_ext_all, self.btn_ext_sel, self.btn_export,
                  self.btn_refresh, self.btn_rescan):
            b.setEnabled(not busy)
        if not busy:
            self._refresh_export_button()

    def _do_extract(self, wanted: dict, out_root: pathlib.Path, title: str,
                    progress=None, cancel=None, log=None):
        from game_locator import stable_id
        total_ok = total_skip = 0; total_bytes = 0; errs = []; reports = []
        per_archive = {}
        items = list(wanted.items())
        for ai, (arch, sel) in enumerate(items):
            if cancel and cancel():
                errs.append("cancelled"); break
            p = pathlib.Path(arch)
            cur_b = p.stat().st_size if p.exists() else 0
            cur_m = int(p.stat().st_mtime) if p.exists() else 0
            sid = stable_id(arch, cur_b, cur_m)
            d = OL.job_dir(out_root, p.stem, sid)
            log and log("INFO", f"extract {p.name} -> {d}")
            def pg(done, tot, name, _ai=ai, _n=len(items), _pn=p.name):
                if progress:
                    progress(int(100 * (_ai + done / max(tot, 1)) / _n), 100, f"{_pn}: {name}")
            res = PA.extract_entries(p, sel, d / "raw", progress=pg, cancel=cancel)
            if cancel and cancel() and not res["errors"]:
                res["errors"] = ["cancelled"]
            if res.get("cancelled") or (cancel and cancel()):
                status = "Cancelled"
            elif res["errors"] and res["ok"] == 0:
                status = "Failed"
            elif (cancel and cancel()) or res["errors"]:
                status = "Cancelled" if (cancel and cancel()) else "Partial"
            else:
                status = "Success"
            manifest = {"job": OL.new_job_id(), "title": title, "archive": arch,
                        "bytes_src": cur_b, "selected": None if sel is None else len(sel),
                        "result": {k: v for k, v in res.items() if k != "errors"}}
            valid = {"status": status, "errors": res["errors"][:20]}
            OL.write_reports(d, manifest, valid,
                             [f"archive={arch}", f"ok={res['ok']} skipped={res['skipped']} bytes={res['bytes']}"])
            reports.append(str(d))
            total_ok += res["ok"]; total_skip += res["skipped"]; total_bytes += res["bytes"]
            errs.extend(res["errors"])
            per_archive[arch] = {"status": {"Success": "Extracted", "Partial": "Partial",
                                            "Failed": "Failed", "Cancelled": "Cancelled"}[status],
                                 "ok": res["ok"], "files": res["files"],
                                 "src_bytes": cur_b, "src_mtime": cur_m}
            log and log("INFO" if status == "Success" else "WARNING",
                        f"{p.name}: {status} ok={res['ok']}/{res['files']}")
        return {"ok": total_ok, "skipped": total_skip, "errors": errs, "bytes": total_bytes,
                "files": total_ok + total_skip, "reports": reports, "per_archive": per_archive}

    def _finish_extract(self, res):
        self._set_actions_loading(False)
        for arch, info in (res.get("per_archive") or {}).items():
            try:
                ES.record(self.paths["cache"], arch, info["status"], info["ok"], info["files"],
                          info["src_bytes"], info["src_mtime"])
            except Exception as ex:
                self.log_msg("ERROR", f"status save failed: {ex}")
        try:
            self._extract_cache = ES.load(self.paths["cache"])
        except Exception:
            pass
        self.refresh_status_column()  # rows stay; only Status cells change
        errs = res.get("errors", [])
        if res.get("cancelled"):
            self.log_msg("WARNING", f"Cancelled. Partial results kept, tmp cleaned. ok={res.get('ok')}")
        elif errs:
            self.log_msg("WARNING" if res.get("ok") else "ERROR", f"{'Partial' if res.get('ok') else 'Failed'} ok={res.get('ok')} skipped={res.get('skipped')} bytes={res.get('bytes')}")
            for e in errs[:15]:
                self.log_msg("ERROR", e)
        else:
            self.log_msg("SUCCESS", f"Success ok={res.get('ok')} bytes={res.get('bytes')}")
        for r in (res.get("reports") or [])[:5]:
            self.log_msg("INFO", f"report: {r}")

    def _register_export_project(self, status):
        """A finished export becomes a project: one folder, standard layout.

        The export itself stays where it was published (moving gigabytes on
        every run is not a feature); the project records the path and drops a
        marker next to the scene so the Blender add-on can find the project
        and send its exports into <project>/blender.
        """
        if status not in ("Success", "Partial"):
            return
        root = getattr(self, "_last_export_root", "") or ""
        if not root or not pathlib.Path(root).is_dir():
            return
        ctx = getattr(self, "_export_context", None) or {}
        character = str(ctx.get("character") or "")
        outfit = str(ctx.get("outfit") or "")
        name = "_".join(x for x in (character, outfit) if x) or pathlib.Path(root).name
        try:
            import project_store as PS
            chosen = str(ctx.get("project") or "")
            if chosen and pathlib.Path(chosen).is_dir():
                folder = pathlib.Path(chosen)
            else:
                folder = PS.create(self.paths, name, character=character, outfit=outfit)
            PS.register_export(folder, root, recipe=str(ctx.get("recipe") or ""),
                               character=character, outfit=outfit)
            (pathlib.Path(root) / "tloukit_project.json").write_text(
                json.dumps({"schema": "tloukit-project-link/1",
                            "project": str(folder)}, indent=1, ensure_ascii=False),
                encoding="utf-8")
            self.log_msg("INFO", f"Project: {folder} (source export {pathlib.Path(root).name})")
            self.mod_build_view.refresh_all()
        except Exception as ex:
            self.log_msg("WARNING", f"project: {type(ex).__name__}: {ex}")

    def _finish_export_assets(self, res):
        self._set_actions_loading(False)
        self._refresh_export_button()
        status = ("Cancelled" if res.get("cancelled") else
                  (res.get("result_status") or
                   ("Failed" if not res.get("ok") else
                    ("Partial" if res.get("errors") or res.get("skipped") else "Success"))))
        try:
            st = S.load_state()
            hist = st.get("exports", [])
            hist.append({"time": time.strftime("%Y-%m-%d %H:%M:%S"),
                         "job_id": res.get("job_id", ""), "mode": res.get("mode", ""),
                         "paks": res.get("files", 0), "glbs": res.get("ok", 0),
                         "status": status})
            st["exports"] = hist[-50:]
            S.save_state(st)
        except Exception as ex:
            self.log_msg("ERROR", f"export history save failed: {ex}")

        errs = list(res.get("errors") or [])
        skipped_items = list(res.get("skipped_items") or [])
        warnings = list(res.get("warnings") or [])
        ok_count = int(res.get("ok", 0) or 0)
        skip_count = int(res.get("skipped", 0) or 0)
        reports = list(res.get("reports") or [])
        self._last_export_root = res.get("output_root") or ""
        self._register_export_project(status)

        if res.get("cancelled"):
            self.log_msg("WARNING", f"Export Cancelled: {ok_count} GLB kept; temporary staging cleaned.")
        elif ok_count == 0:
            self.log_msg("ERROR", f"Export Failed: 0 GLB created; requested PAK={res.get('files', 0)}, skipped={skip_count}.")
        elif errs or skipped_items or warnings or skip_count:
            self.log_msg("WARNING", f"Export Partial: {ok_count} GLB created; skipped={skip_count}; errors={len(errs)}.")
        else:
            self.log_msg("SUCCESS", f"Export Success: {ok_count} GLB created.")
        for item in skipped_items[:50]:
            self.log_msg("WARNING", f"{item.get('status', 'Skipped')}: {item.get('pak', '(unknown PAK)')}: {item.get('reason', 'no reason provided')}")
        for assembly in list(res.get("assemblies_skipped") or [])[:10]:
            self.log_msg(
                "WARNING",
                f"Character assembly {assembly.get('assembly', '?')} was NOT created: "
                f"{assembly.get('reason', 'incomplete component set')}. Exported part GLBs are "
                "individual pieces; a character looks whole only with the complete component set "
                "(for example Joel needs joel-pants for legs and joel-jacket-nocloth for sleeves).")
        for warning in warnings[:25]:
            self.log_msg("WARNING", f"Export warning: {warning}")
        for e in errs[:25]:
            self.log_msg("ERROR", str(e))
        for r in reports[:10]:
            self.log_msg("INFO", f"Export result folder: {r}")
        # 2026-11-02: the worker collapsed identical textures into hard links;
        # report what it saved (or why it could not).
        _d = res.get("dedupe") or {}
        if _d.get("linked"):
            self.log_msg("INFO", f"Dedupe: {_d['linked']} identical file(s) hard-linked, "
                                 f"{_d['saved'] / 2 ** 20:.0f} MB saved")
        elif _d.get("error"):
            self.log_msg("WARNING", f"dedupe skipped: {_d['error']}")

        # Always give the user a visible terminal result, including total failure.
        # In particular, never close the dialog and silently leave Output unchanged.
        if (res.get("export") or res.get("job_id")) and not getattr(self,"_closing",False):
            box = QMessageBox(self)
            box.setWindowTitle("Export Assets")
            requested_paks = int(res.get("files", 0) or 0)
            glb_files = int(res.get("glb_files", ok_count) or 0)
            # 2026-10-28 (user report): "sources with output: about 6" next to
            # "GLB files created: 19" was contradictory. Per-submesh skips are
            # not skipped PAKs; report each class with its own number.
            paks_ok = int(res.get("paks_with_glb", 0) or 0)
            paks_skipped = int(res.get("paks_skipped", 0) or 0)
            submesh_skips = int(res.get("submesh_skips", 0) or 0)
            details = (f"Requested PAK: {requested_paks}\n"
                       f"PAK with GLB output: {paks_ok}\n"
                       f"GLB files created (each LOD is a separate file): {glb_files}\n"
                       f"PAK skipped (whole file): {paks_skipped}\n"
                       f"Submeshes skipped inside exported PAKs: {submesh_skips}\n"
                       f"Errors: {len(errs)}")
            scene = res.get("scene")
            if scene:
                written = scene.get("written") or []
                if written:
                    details += (f"\nScene ({scene.get('format')}): written — "
                                + "; ".join(pathlib.Path(w).name for w in written)
                                + f" in {len(written)} folder(s)")
                else:
                    details += (f"\nScene ({scene.get('format')}): NOT written — "
                                + "; ".join(scene.get("errors") or ["unknown reason"])[:300])
            box.setText(f"Export: {status}\n{details}")
            skipped_assemblies = list(res.get("assemblies_skipped") or [])
            if skipped_items:
                preview_skips = []
                for item in skipped_items[:3]:
                    preview_skips.append(f"{item.get('pak', '(unknown PAK)')}: {item.get('reason', 'No reason reported')}")
                extra = f"\n…and {len(skipped_items) - 3} more. Use Show Details or Open results for the full report." if len(skipped_items) > 3 else "\nOpen results contains the full export manifest."
                informative = "Skipped PAK reasons: " + "\n".join(preview_skips) + extra
            else:
                # 2026-11-05 (review): a "nothing was skipped" line is noise;
                # silence means nothing to explain
                informative = ""
            if skipped_assemblies and glb_files:
                first = skipped_assemblies[0]
                informative += ("\n\nCharacter assembly note: the selection is an INCOMPLETE character set "
                                f"({first.get('assembly', 'assembly')}: {first.get('reason', 'components missing')}). "
                                "Part GLBs are individual pieces — hands/boots can look detached when their "
                                "connecting parts (sleeves, legs) were not selected. Export the complete "
                                "component set for an assembled character.")
            box.setInformativeText(informative)
            detail_lines = ["Skipped / unsupported PAKs:"]
            if skipped_items:
                for item in skipped_items:
                    detail_lines.append(f"\n• {item.get('status', 'Skipped')}: {item.get('pak', '(unknown PAK)')}\n  {item.get('reason', 'No reason reported')}")
            else:
                detail_lines.append("\nNo per-PAK skip records were returned by the converter.")
            if warnings:
                detail_lines.append("\nWarnings:")
                detail_lines.extend(f"• {w}" for w in warnings)
            if errs:
                detail_lines.append("\nErrors:")
                detail_lines.extend(f"• {e}" for e in errs)
            # Add provenance for compatible skeletons and visible Blender-import
            # results so a partial export is explainable without hunting through logs.
            for report_root in reports:
                root_path = pathlib.Path(report_root)
                manifest_path = root_path / "reports" / "export_manifest.json"
                validation_path = root_path / "reports" / "validation.json"
                if manifest_path.is_file():
                    try:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                        deps = manifest.get("skeleton_deps", [])
                        if deps:
                            detail_lines.append(f"\nSkeleton / replacement evidence — {root_path.name}:")
                            for dep in deps:
                                target = dep.get("for", "(unknown PAK)")
                                replacement = dep.get("replacement_targets") or []
                                staged = dep.get("staged_skeletons") or []
                                reason = dep.get("reason", "")
                                if replacement:
                                    labels = []
                                    for candidate in replacement:
                                        if isinstance(candidate, dict):
                                            labels.append(f"{pathlib.Path(str(candidate.get('archive', ''))).name} :: {candidate.get('toc', '')}")
                                        else:
                                            labels.append(str(candidate))
                                    detail_lines.append(f"• {target}: exact same-path vanilla replacement candidate(s): {', '.join(labels)}")
                                if staged:
                                    detail_lines.append(f"  skeleton: {', '.join(str(x) for x in staged)}; {reason}")
                                elif reason:
                                    detail_lines.append(f"• {target}: {reason}")
                    except Exception as ex:
                        detail_lines.append(f"\nCould not read {manifest_path}: {ex}")
                if validation_path.is_file():
                    try:
                        validation = json.loads(validation_path.read_text(encoding="utf-8"))
                        blender_info = validation.get("blender", {})
                        detail_lines.append(f"\nBlender import check: {blender_info.get('status', 'Unknown')} — {blender_info.get('reason', blender_info.get('blender', 'see validation.json'))}")
                        for check in blender_info.get("checks", []) or []:
                            result = check.get("result") if isinstance(check.get("result"), dict) else check
                            # 2026-11-05 (review): the ten-field dump per file is
                            # report material (validation.json); the dialog needs
                            # pass/fail only
                            problem = check.get("error") or (
                                "" if (check.get("ok") and result.get("geometry_position_ok"))
                                else "geometry not verified")
                            detail_lines.append(
                                f"• {check.get('source_pak', '')} / {check.get('file')}: "
                                f"{'ok' if check.get('ok') else 'FAILED'}"
                                + (f" — {problem}" if problem else ""))
                    except Exception as ex:
                        detail_lines.append(f"\nCould not read {validation_path}: {ex}")
                if manifest_path.is_file():
                    try:
                        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                        built = manifest.get("assemblies_built") or []
                        skipped_assemblies = manifest.get("assemblies_skipped") or []
                        detail_lines.append("\nCharacter assembly completeness:")
                        if built:
                            detail_lines.append("Complete known assembly/assemblies created:")
                            detail_lines.extend(f"• {x.get('assembly', x.get('file', 'assembly'))}: {x.get('file', '')}"
                                                for x in built)
                        elif skipped_assemblies:
                            detail_lines.append("Separate PAK component GLBs were exported; no complete known character assembly was created.")
                            for assembly in skipped_assemblies:
                                detail_lines.append(f"• {assembly.get('assembly', 'assembly')}: {assembly.get('reason', 'incomplete component set')}")
                            detail_lines.append("Importing only a subset of separate component GLBs into Blender does not create a complete character. Select all required components or use an available assembled reference model.")
                        else:
                            detail_lines.append("No known assembly recipe matched the selected PAKs. Outputs are separate per-PAK components; completeness of a full character is not implied.")
                    except Exception as ex:
                        detail_lines.append(f"Could not read assembly result from {manifest_path}: {ex}")
            box.setDetailedText("\n".join(detail_lines))
            if reports:
                b_result = box.addButton("Open results", QMessageBox.AcceptRole)
            else:
                b_result = None
            b_output = box.addButton("Open Output", QMessageBox.ActionRole)
            box.addButton("Close", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if b_result is not None and clicked == b_result:
                # 2026-10-28: with the job-rooted output layout the useful
                # destination is the job folder (it holds job.json and both the
                # per-archive and per-character results), not one report folder.
                first = pathlib.Path(getattr(self, "_last_export_root", "") or reports[0])
                if first.exists():
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(first.resolve())))
                else:
                    self.open_output()
            elif clicked == b_output:
                self.open_output()

    # ================= Export Assets (M3, ASTRA-backed, honest gating) =================
    def _pak_selected(self):
        """(inner_paks, whole_archives, mods_paks): cheap, no IO.

        In Mods mode inner_paks holds checked PAK entries inside mod PSARC
        containers (arch = container path), while mods holds checked loose
        .pak files. Whole mod PSARCs stay in whole_archives.
        """
        full, per = self._collect()
        inner_paks = [(a, i) for a, lst in per.items() for i in lst
                      if i.lower().endswith(".pak")]
        whole = list(full)
        mods = []
        if self.mode == "Mods":
            for a in list(full):
                if a.lower().endswith(".pak"):
                    mods.append(a)
        return inner_paks, whole, mods

    def _refresh_export_button(self):
        """Update the export affordance without materializing selected TOC paths.

        This handler runs synchronously after every checkbox. Do not call _collect(),
        _pak_selected(), or read archive contents here. The explicit selected PAK count
        is maintained incrementally and whole-archive intent is represented separately.
        """
        # Precomputed by scan_finished; rebuilding a set of thousands of mod loose
        # files on every itemChanged signal would reintroduce an avoidable hot path.
        # The fallback covers lists injected without a scan (tests, reseed flows);
        # it only materializes when the cached set is empty while entries exist.
        if self.mode == "Mods":
            allowed = self._mods_file_paths
            if not allowed and self.mods_files:
                allowed = {str(entry.get("path", "")) for entry in self.mods_files}
        else:
            allowed = self._game_archive_paths
            if not allowed and self.archives:
                allowed = {str(entry.get("path", "")) for entry in self.archives}
        selected_roots = [path for path in self._checked_archives if path in allowed]
        whole_psarc = [path for path in selected_roots if path.casefold().endswith(".psarc")]
        loose_mod_paks = ([path for path in selected_roots if path.casefold().endswith(".pak")]
                          if self.mode == "Mods" else [])
        has_explicit_pak = any(
            arch in allowed and arch not in self._checked_archives and count > 0
            for arch, count in self._checked_pak_count_by_archive.items())

        if self.mode == "Mods":
            # A selected PSARC represents explicit intent to export its contents;
            # PAK presence is verified by the background worker, never by this slot.
            ok = bool(has_explicit_pak or loose_mod_paks or whole_psarc)
            reason = "" if ok else "No .pak files selected (Mods mode)"
            self._refresh_mods_buttons(has_explicit_pak, whole_psarc, loose_mod_paks)
        else:
            ok = bool(has_explicit_pak or selected_roots)
            reason = "" if ok else "No PAK resources selected (check .pak files or an archive)"

        selected_count = len(selected_roots) + sum(
            count for arch, count in self._checked_pak_count_by_archive.items()
            if arch in allowed and arch not in self._checked_archives)
        self.btn_export.setEnabled(ok and self.job is None)
        base = I.t("export_assets", self.lang)
        self.btn_export.setText(base)
        if reason:
            self.btn_export.setToolTip(reason)
        else:
            self.btn_export.setToolTip(
                f"Export {selected_count} selected PAK/archive source(s) to GLB; unsupported entries are reported")

    def _refresh_mods_buttons(self, has_inner_paks, whole_psarc, mods_loose):
        """Honest Mods action labels: Extract for containers, Copy for loose files."""
        has_container = bool(whole_psarc) or bool(has_inner_paks)
        self.btn_ext_all.setText("Extract Archive")
        self.btn_ext_all.setToolTip("Extract entries from the selected mod PSARC container(s) to "
                                    "Output/Mods/<archive>--<id>/raw/ (original bytes preserved).")
        if has_container:
            self.btn_ext_sel.setText("Extract Selected Files")
            self.btn_ext_sel.setToolTip("Extract checked entries from the selected mod PSARC "
                                        "container(s) (original bytes preserved). Loose files in the "
                                        "same selection are copied afterwards.")
        elif mods_loose:
            self.btn_ext_sel.setText("Copy selected to Output/Mods")
            self.btn_ext_sel.setToolTip("Copy loose files from Mods/Source to "
                                        "Output/Mods/manual--copy/raw (Copy, not Extract).")
        else:
            self.btn_ext_sel.setText("Extract Selected Files")
            self.btn_ext_sel.setToolTip("Extract checked entries from mod PSARC containers, "
                                        "or copy checked loose files.")

    def prepare_export(self):
        if self.job is not None:
            self.log_msg("WARNING", "Job already running.")
            return
        if self.mode == "Mods":
            inner_paks, whole, mods_loose = self._pak_selected()
            whole_psarc = [a for a in whole if str(a).lower().endswith(".psarc")]
            if not inner_paks and not mods_loose and not whole_psarc:
                self.log_msg("WARNING", "No .pak files selected (Mods mode).")
                return
            # Whole mod PSARCs expand via the cached mod index (same planner as
            # Game mode); inner picks stay exact.
            combined = dict(self._index_cache)
            for k, v in (self._mods_index or {}).items():
                combined.setdefault(k, v)
            per = {a: [i for _a, i in inner_paks if _a == a] for a in {a for a, _i in inner_paks}}
            pak_jobs = self.plan_pak_jobs(whole_psarc, per, combined, self._tree_state)
            seen = {(a, i) for a, i, _l in pak_jobs}
            for m in sorted(set(mods_loose)):
                if (None, m) not in seen:
                    pak_jobs.append((None, m, pathlib.Path(m).name))
                    seen.add((None, m))
            if not pak_jobs:
                self.log_msg("WARNING", "No .pak files found in the selection.")
                return
            explicit = {(a, i) for a, i in inner_paks} | {(None, m) for m in mods_loose}
            self._show_export_dialog(pak_jobs, explicit_paks=explicit)
            return
        inner_paks, whole, _mods = self._pak_selected()
        if not inner_paks and not whole:
            self.log_msg("WARNING", "No PAK resources selected.")
            return
        missing = [a for a in whole
                   if not (self._index_cache.get(a) or {}).get("names")]
        if missing:
            self.log_msg("INFO", f"indexing {len(missing)} archives for export planning…")
            job = Job(self._ensure_index_worker, missing, label='pre-export index')
            self.job = job
            self._register_job(job, "preexport", "", {"then": self._continue_prepare_export})
            self.btn_cancel.setEnabled(True)
            self.progress.setVisible(True)
            self.lbl_progress_status.setVisible(True)
            self.progress.setRange(0, 0)
            job.start()
            return
        self._continue_prepare_export()

    @staticmethod
    def _ensure_index_worker(arches, progress=None, cancel=None, log=None):
        try:
            idx = SI.build([{"path": a, "bytes": pathlib.Path(a).stat().st_size,
                             "mtime": int(pathlib.Path(a).stat().st_mtime)} for a in arches],
                           {}, progress=progress, cancel=cancel, log=log)
            return {"added": idx, "errors": [v["error"] for v in idx.values() if v.get("error")]}
        except Exception as ex:
            import traceback
            return {"added": {}, "errors": [f"pre-export index FATAL: {ex}\n{traceback.format_exc(limit=5)}"]}

    @staticmethod
    def plan_pak_jobs(full, per, index_cache, tree_state):
        """Pure planner: explicit selection -> [(arch, inner, label)].
        Whole archives expand via index (or loaded tree state); inner picks stay
        exact, including non-.pak names (capability gate decides later in the job).
        No Qt, unit-tested. Labels are display-only; (arch, inner) is source truth."""
        pak_jobs, seen = [], set()

        def add(arch, inner):
            if (arch, inner) in seen:
                return
            seen.add((arch, inner))
            label = inner if arch is None else f"{pathlib.Path(arch).name} > {inner}"
            pak_jobs.append((arch, inner, label))

        for arch, inners in (per or {}).items():
            for inner in inners:
                if str(inner).lower().endswith(".pak"):
                    add(arch, inner)
        for arch in full or []:
            names = (index_cache.get(arch) or {}).get("names")
            if names is None and (tree_state.get(arch, {}).get("state") == "loaded"):
                names = tree_state[arch].get("names", [])
            for n in sorted(set(names or [])):
                if str(n).lower().endswith(".pak"):
                    add(arch, n)
        return pak_jobs

    def _continue_prepare_export(self):
        # merge pre-export index results stored by _finish preexport branch
        inner_paks, whole, _mods = self._pak_selected()
        per = {a: [i for _a, i in inner_paks if _a == a] for a in {a for a, _i in inner_paks}}
        pak_jobs = self.plan_pak_jobs(whole, per, self._index_cache, self._tree_state)
        if not pak_jobs:
            self.log_msg("WARNING", "No .pak files found in the selection.")
            return
        if whole:
            box = QMessageBox(self)
            box.setWindowTitle("Export Assets")
            per_arch = {}
            for a, _i, _l in pak_jobs:
                per_arch[a] = per_arch.get(a, 0) + 1
            detail = "\n".join(f"{pathlib.Path(a).name}: {c} PAK" for a, c in sorted(per_arch.items())[:10])
            first = "\n".join(l for _a, _i, l in pak_jobs[:20])
            box.setText(f"Whole archives selected: {len(pak_jobs)} PAK matched "
                        f"(not the entire PSARC contents).\n"
                        f"PAK without GEOMETRY_1/JOINT_HIERARCHY (textures, dictionaries, "
                        f"data resources) are filtered before staging; the log states how many.\n"
                        f"{detail}\n---\n{first}"
                        + (f"\n… +{len(pak_jobs) - 20}" if len(pak_jobs) > 20 else ""))
            b_go = box.addButton("Export", QMessageBox.AcceptRole)
            box.addButton("Cancel", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() != b_go:
                self.log_msg("INFO", "export cancelled at confirmation")
                return
        self._show_export_dialog(pak_jobs, explicit_paks={(a, i) for a, i in inner_paks})

    @staticmethod
    def _assembly_completeness_notes(pak_jobs):
        """Warn BEFORE export when the selection only partially covers a known character.

        Game evidence: joel-body.pak holds the torso, bare forearms and boots only;
        joel-pants.pak adds the legs and joel-jacket-nocloth.pak the sleeved arms.
        Exporting a subset is valid, but the parts render detached (hands floating,
        boots on the floor) without their connecting components — spell that out up
        front instead of letting the user discover it in Blender.
        """
        try:
            import glb_export as GX
        except Exception:
            return []
        stems = set()
        for _a, _i, label in pak_jobs:
            leaf = str(label).split(">")[-1].strip().replace("\\", "/").rsplit("/", 1)[-1]
            stem = pathlib.Path(leaf).stem
            if stem:
                stems.add(stem)
        # Only the best-covered recipe warns: sharing components with another
        # recipe must not turn a complete selection into a wall of warnings.
        best = None
        for name, parts in GX.relevant_assemblies(stems):
            staged = sum(1 for p in parts if p in stems)
            ratio = staged / max(1, len(parts))
            if best is None or (ratio, staged) > (best[1], best[2]):
                best = (name, ratio, staged, parts)
        if best is None or best[1] >= 1.0:
            return []
        name, _ratio, _staged, parts = best
        missing = [p for p in parts if p not in stems]
        return [
            f"Known assembly '{name}' will be INCOMPLETE: missing {', '.join(missing)}. "
            "Exported parts can look detached (e.g. hands without sleeves, boots without legs) "
            "until the full component set is exported."
        ]

    @staticmethod
    def _filter_stageable_paks(arch, inners, explicit, log=None, cancel=None):
        """Drop whole-archive PAKs that cannot yield a GLB (header-only probe).

        Measured on the shipped game (2026-10-26): sp-common.psarc holds 4060
        .pak / 30.10 GiB, but 958 of them (18.02 GiB, mostly texturedict3
        dictionaries) have no GEOMETRY_1 and no JOINT_HIERARCHY. Copying them
        into the staging folder only to have the converter reject them wastes
        gigabytes of disk and minutes of time.

        Explicitly picked PAKs are never dropped here: the user asked for that
        exact file, so it goes through and keeps its honest "No geometry"
        report. Anything the probe cannot classify is kept (fail-safe).
        Returns (kept_inners, dropped_count, dropped_bytes).
        """
        import pak_caps as CAPS
        from archive_io import Archive as _Archive
        from contextlib import closing
        keep, dropped, dropped_bytes = [], 0, 0
        try:
            with closing(_Archive(pathlib.Path(arch))) as a:
                for inner in inners:
                    if cancel and cancel():
                        return list(inners), 0, 0
                    if (arch, inner) in explicit:
                        keep.append(inner)
                        continue
                    try:
                        entry = a.entry(inner)
                        cap = CAPS.probe_entry(entry)
                    except Exception:
                        keep.append(inner)
                        continue
                    if cap.get("ok") and not cap.get("has_geometry") and not cap.get("has_skeleton"):
                        dropped += 1
                        dropped_bytes += int(getattr(entry, "size", 0) or 0)
                    else:
                        keep.append(inner)
        except Exception as ex:
            if log:
                log("WARNING", f"capability pre-filter skipped for {pathlib.Path(arch).name}: "
                               f"{type(ex).__name__}: {ex}")
            return list(inners), 0, 0
        if dropped and log:
            log("INFO", f"{pathlib.Path(arch).name}: {dropped} PAK without GEOMETRY_1/JOINT_HIERARCHY "
                        f"({dropped_bytes / 2 ** 20:.1f} MiB) filtered before staging; "
                        f"{len(keep)} PAK queued")
        return keep, dropped, dropped_bytes

    def _show_export_dialog(self, pak_jobs, explicit_paks=None):
        import blender_check as BC
        dlg = ED.ExportDialog(self, pak_jobs, self.lang,
                              assembly_notes=self._assembly_completeness_notes(pak_jobs))
        found = BC.find_blender(self.cfg.get("blender_path", ""))
        dlg.set_blender(found)
        if dlg.exec() != QDialog.Accepted:
            self.log_msg("INFO", "export cancelled in dialog")
            return
        if dlg.blender_path and dlg.blender_path != self.cfg.get("blender_path", ""):
            self.cfg["blender_path"] = dlg.blender_path
        # 2026-10-27 (owner request): remember the dialog choices so the next
        # export opens with the same LOD / materials / cap / scene selection.
        try:
            self.cfg["export_state"] = dlg.export_state()
        except Exception:
            pass
        S.save_settings(self.cfg)
        # Start exactly one background export. The dialog is intentionally closed
        # after acceptance; progress and every terminal status are surfaced in the
        # main window and in a completion dialog.
        # 2026-10-25 agent3: user-facing materials option (LOD0 only)
        self._run_export_assets(pak_jobs, dlg.lod_policy, blender_path=dlg.blender_path,
                                materials=getattr(dlg, 'materials', False),
                                tex_cap=getattr(dlg, 'texture_cap', None),
                                explicit_paks=explicit_paks,
                                scene_fmt=(dlg.cmb_scene.currentData()
                                           if hasattr(dlg, 'cmb_scene') else 'none'))

    def _run_export_assets(self, pak_jobs, lod_policy, blender_path=None, materials=False,
                           tex_cap=None, explicit_paks=None, scene_fmt='none',
                           out_root=None):
        if self.job is not None:
            self.log_msg("WARNING", "Job already running.")
            return
        if materials and lod_policy != "lod0":
            # 2026-10-30 (review): the materials stage runs for LOD0 only; with
            # any other LOD policy the request used to be silently ignored and
            # produced neutral grey materials. Say so instead.
            self.log_msg("WARNING", "Materials are applied to LOD0 exports only "
                                    f"(requested lod_policy={lod_policy}); the GLBs "
                                    "will keep neutral grey materials.")
            materials = False
        if blender_path and blender_path != self.cfg.get("blender_path", ""):
            self.cfg["blender_path"] = blender_path
            S.save_settings(self.cfg)
        # 2026-10-27 (user report): a selection can contain the archive itself
        # ("common.psarc :: common.psarc"), which then fails staging and leaves
        # the user with "Export failed / Requested PAK: 0" and no explanation.
        # Drop such jobs up front and say so instead of starting a doomed run.
        bad_jobs = [(a, i) for a, i, _l in pak_jobs
                    if i is None or (a is not None and str(i) == str(a))]
        if bad_jobs:
            pak_jobs = [j for j in pak_jobs if j not in bad_jobs]
            self.log_msg("WARNING", f"{len(bad_jobs)} selection entr(y/ies) pointed at an "
                                    "archive instead of a PAK inside it and were ignored: "
                                    + "; ".join(f"{pathlib.Path(a).name if a else '?'} :: {i}"
                                                for a, i in bad_jobs[:5]))
        if not pak_jobs:
            self.log_msg("ERROR", "Nothing to export: the selection contains no PAK inside "
                                  "an archive. Pick PAKs (or a character variant) and retry.")
            self.btn_cancel.setEnabled(False)
            self.progress.setVisible(False)
            self.lbl_progress_status.setVisible(False)
            self._set_actions_loading(False)
            self.btn_export.setEnabled(True)
            QMessageBox.information(self, "TLOUKIT — export",
                                    "Nothing to export: the selection contains no PAK inside "
                                    "an archive.\n\nPick the PAK rows (or a character variant) "
                                    "and try again.")
            return
        self.btn_cancel.setEnabled(True)
        self.progress.setVisible(True)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText("Preparing export…")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self._set_actions_loading(True)
        self.btn_export.setEnabled(False)
        self.log_msg("INFO", f"Export Assets: {len(pak_jobs)} PAK, lod_policy={lod_policy}"
                             + (f", texture cap={tex_cap}" if tex_cap else ", textures=max"))
        job = Job(self._do_export_assets, pak_jobs, lod_policy, self.mode, materials,
                  tex_cap=tex_cap, explicit_paks=explicit_paks, scene_fmt=scene_fmt,
                  blender_path=blender_path, out_root=out_root, label="asset export")
        self.job = job
        self._register_job(job, "export", "")
        job.start()

    def _do_export_assets(self, pak_jobs, lod_policy, mode, materials=False,
                          progress=None, cancel=None, log=None, explicit_paks=None,
                          tex_cap=None, scene_fmt='none', blender_path=None,
                          out_root=None):
        import hashlib
        import shutil
        import time as _time
        import glb_export as GX
        import glb_validate as GV
        import pak_caps as CAPS
        import blender_check as BC
        from export_guard import validate_contexts
        # 2026-10-25 agent3: game PSARCs share one skeleton namespace — variants
        # legally combine sp-common + common parts. Mods/loose stay separate.
        game_archives = self._game_archive_paths or {str(e["path"]) for e in (self.archives or [])}
        problem = validate_contexts(pak_jobs, game_archives=game_archives)
        if problem:
            return dict(ok=0, skipped=len(pak_jobs), files=len(pak_jobs), errors=[problem],
                        result_status='Failed', cancelled=False, reports=[], export=True)
        jobid = OL.new_job_id()
        stamp = _time.strftime("%Y-%m-%dT%H:%M:%S")
        job_tmp = self.paths["jobs"] / jobid
        stage = job_tmp / "stage"
        glb_out = job_tmp / "glb_out"
        stage.mkdir(parents=True, exist_ok=True)
        total = max(len(pak_jobs), 1)
        per_archive = {}
        staged_map = {}
        used_names = set()
        errors, warnings = [], []
        prefiltered_paks = 0
        prefiltered_bytes = 0

        def cancelled():
            return bool(cancel and cancel())

        # ---- stages 1-2: Reading PSARC/TOC + Extracting PAK + skeleton candidates ----
        if log:
            log("INFO", "Reading PSARC/TOC")
        arch_inners = {}
        for a, inner, _label in pak_jobs:
            arch_inners.setdefault(a, []).append(inner)
        staged_names = []
        idx = 0
        for arch, inners in arch_inners.items():
            if cancelled():
                errors.append("cancelled during staging")
                break
            if arch is None:
                for inner in inners:  # Mods loose files (+ sibling skeleton if present)
                    src = pathlib.Path(inner)
                    cand, k = src.name, 1
                    while cand.lower() in used_names:
                        k += 1
                        cand = f"{src.stem}--{k}{src.suffix}"
                    used_names.add(cand.lower())
                    try:
                        data = src.read_bytes()
                    except OSError as ex:
                        errors.append(f"{inner}: read failed: {ex}")
                        continue
                    (stage / cand).write_bytes(data)
                    staged_map[(arch, inner)] = cand
                    staged_names.append(cand)
                    per_archive.setdefault("Mods:loose", {"tocs": [], "kind": "Mods"})["tocs"].append(
                        {"toc": inner, "staged": cand,
                         "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
                    sib = src.parent / f"{src.stem}-skel.pak"
                    if sib.is_file() and sib.name.lower() not in used_names:
                        used_names.add(sib.name.lower())
                        sdata = sib.read_bytes()
                        (stage / sib.name).write_bytes(sdata)
                        staged_map[(arch, str(sib))] = sib.name
                        staged_names.append(sib.name)
                        per_archive["Mods:loose"]["tocs"].append(
                            {"toc": str(sib), "staged": sib.name,
                             "sha256": hashlib.sha256(sdata).hexdigest(), "size": len(sdata)})
                        if log:
                            log("INFO", f"skeleton candidate staged: {sib.name} for {src.name}")
                    # Mods loose files use the same part-specific then character-family
                    # skeleton convention as files selected from a PSARC.
                    family = src.stem.split("-", 1)[0] if "-" in src.stem else ""
                    if family:
                        sib2 = src.parent / f"{family}-skel.pak"
                        if sib2.is_file() and sib2.name.lower() not in used_names:
                            used_names.add(sib2.name.lower())
                            sdata = sib2.read_bytes()
                            (stage / sib2.name).write_bytes(sdata)
                            staged_map[(arch, str(sib2))] = sib2.name
                            staged_names.append(sib2.name)
                            per_archive["Mods:loose"]["tocs"].append(
                                {"toc": str(sib2), "staged": sib2.name,
                                 "sha256": hashlib.sha256(sdata).hexdigest(), "size": len(sdata)})
                            if log:
                                log("INFO", f"skeleton candidate staged: {sib2.name} for {src.name}")
                    idx += 1
                    if progress:
                        progress(min(50, int(50 * idx / total)), 100, f"Staging PAK: {cand}")
                continue
            if self._is_mods_arch(arch):
                # Mod PSARC container: extract only the selected inner PAKs
                # (never modify or repack the source PSARC), plus any
                # same-archive skeleton candidate. Missing skeletons are then
                # resolved from indexed game archives with bone-count proof.
                idx = self._stage_mod_psarc(arch, inners, stage, used_names, staged_map,
                                            staged_names, per_archive, errors, log,
                                            progress, cancel, total, idx)
                continue
            try:
                all_names = PA.list_names(pathlib.Path(arch))
            except Exception as ex:
                errors.append(f"{pathlib.Path(arch).name}: TOC read failed: {type(ex).__name__}: {ex}")
                continue
            # 2026-10-26 review: a whole-PSARC selection expands to every .pak
            # name in the index, including texture dictionaries and data PAKs
            # that cannot produce a GLB. Classify them from their headers and
            # stage only what the converter can use; explicitly picked PAKs are
            # never dropped and keep their honest per-PAK report.
            if explicit_paks is not None:
                inners, f_paks, f_bytes = self._filter_stageable_paks(
                    arch, inners, explicit_paks, log=log, cancel=cancel)
                # Keep the post-filter request set for the dependency pass below;
                # otherwise a whole-archive selection can ask it to resolve PAKs
                # which were intentionally prefiltered as non-exportable.
                arch_inners[arch] = list(inners)
                prefiltered_paks += f_paks
                prefiltered_bytes += f_bytes
            lower = {n.lower(): n for n in all_names}
            want = []
            for inner in inners:
                exact = lower.get(str(inner).replace("\\", "/").lower(), inner)
                if exact not in want:
                    want.append(exact)
                # Include exact, same-archive candidates for the selected character
                # family. The converter verifies bone count before binding weights.
                for hit in SC.find_skeleton_candidates(exact, all_names):
                    if hit not in want:
                        want.append(hit)
                        if log:
                            log("INFO", f"skeleton candidate staged: {hit} for {exact}")
            # cross-archive joel-skel fallback (exact name, indexed only)
            if any(pathlib.Path(i.replace("\\", "/")).stem.startswith("joel-") for i in inners):
                if "actor97/joel-skel.pak" not in want and not lower.get("actor97/joel-skel.pak"):
                    for e in (self.archives or []):
                        names = (self._index_cache.get(e["path"]) or {}).get("names", [])
                        if "actor97/joel-skel.pak" in names and e["path"] != arch:
                            if log:
                                log("INFO", f"joel-skel.pak taken from {pathlib.Path(e['path']).name}")
                            extra = self._stage_from_other(e["path"], "actor97/joel-skel.pak", stage,
                                                           used_names, staged_map, per_archive, log)
                            if extra:
                                staged_names.append(extra)
                            break
            if log:
                log("INFO", f"Extracting PAK: {pathlib.Path(arch).name} ({len(want)} files)")
            res = PA.extract_entries(
                pathlib.Path(arch), set(want), stage / "raw_tmp",
                progress=lambda d, t, n: progress(min(50, int(50 * (idx + d / max(t, 1)) / total)), 100,
                                                  f"Extracting PAK: {n}") if progress else None,
                cancel=cancel)
            if res["errors"]:
                errors.extend(res["errors"][:10])
            for inner in want:
                try:
                    rel = PA._safe_rel(inner)
                except Exception:
                    continue
                src_file = stage / "raw_tmp" / rel
                if not src_file.is_file():
                    continue
                base = pathlib.Path(inner.replace("\\", "/")).name
                cand, k = base, 1
                while cand.lower() in used_names:
                    k += 1
                    cand = f"{pathlib.Path(base).stem}--{k}{pathlib.Path(base).suffix}"
                used_names.add(cand.lower())
                data = src_file.read_bytes()
                (stage / cand).write_bytes(data)
                staged_map[(arch, inner)] = cand
                if cand not in staged_names:
                    staged_names.append(cand)
                per_archive.setdefault(arch, {"tocs": [], "kind": "Game"})["tocs"].append(
                    {"toc": inner, "staged": cand,
                     "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
                idx += 1
        shutil.rmtree(stage / "raw_tmp", ignore_errors=True)
        # 2026-10-25 agent3: generalized cross-archive skeleton staging.
        # A variant (or manual selection) may stage meshes from sp-common while
        # their family skeleton (e.g. actor97/ellie-skel.pak) lives in
        # common.psarc. After every selected archive has been staged, add any
        # still-missing, name-legal skeleton basenames from OTHER indexed game
        # archives — the converter still verifies the bone count before
        # binding anything.
        staged_lower = {str(n).lower() for n in staged_names}
        pending = {}
        for _a, inner, _label in pak_jobs:
            if _a is None:
                continue
            for base in SC.wanted_skeleton_basenames(inner):
                bl = base.casefold()
                if bl not in staged_lower and bl not in pending:
                    pending[bl] = base
        for bl, base in sorted(pending.items()):
            for e in (self.archives or []):
                names = (self._index_cache.get(e["path"]) or {}).get("names", [])
                toc = next((n for n in names
                            if str(n).replace("\\", "/").rsplit("/", 1)[-1].casefold() == bl), None)
                if not toc:
                    continue
                extra = self._stage_from_other(e["path"], toc, stage,
                                               used_names, staged_map, per_archive, log)
                if extra:
                    staged_names.append(extra)
                    staged_lower.add(bl)
                    if log:
                        log("INFO", f"skeleton staged from {pathlib.Path(e['path']).name}: "
                                    f"{toc} (name-rule candidate for the selection)")
                break

        if cancelled():
            shutil.rmtree(job_tmp, ignore_errors=True)
            return {"ok": 0, "skipped": 0, "errors": errors + ["cancelled"], "bytes": 0,
                    "files": 0, "cancelled": True, "reports": [], "per_archive": {},
                    "job_id": jobid, "mode": mode}

        # ---- stage 3: capability on staged bytes ----
        if log:
            log("INFO", "Parsing PAK (capability)")
        caps = {n: CAPS.probe(stage / n) for n in staged_names}

        # Resolve dependencies only after every selected archive has been staged
        # and capability probing has measured mesh bone-count requirements. This
        # avoids decoding each large mesh PAK twice in Game mode.
        if mode == "Game":
            self._resolve_game_skeleton_dependencies(
                arch_inners, stage, used_names, staged_map,
                per_archive, staged_names, log, capabilities=caps)
        elif mode == "Mods":
            self._resolve_loose_mod_skeleton_dependencies(
                arch_inners, stage, used_names, staged_map,
                per_archive, staged_names, log, capabilities=caps)
        for name in staged_names:
            if name not in caps:
                caps[name] = CAPS.probe(stage / name)

        # ---- stage 4: Exporting GLB ----
        if log:
            log("INFO", "Exporting GLB")
        try:
            preferred_assembly = None
            try:
                import character_variants as CV
                applied = CV.variant_by_id(self._variant_applied or "")
                preferred_assembly = applied.assembly if applied is not None else None
                preferred_skeleton = next((p.path.rsplit("/", 1)[-1]
                                           for p in (applied.paks if applied else ())
                                           if p.role == "skeleton"), None)
            except Exception:
                preferred_assembly = None
                preferred_skeleton = None
            exp = GX.export_paks_to_glb(
                stage, glb_out, selected_pak_names=staged_names, lod_policy=lod_policy,
                preferred_assembly=preferred_assembly,
                preferred_skeleton=preferred_skeleton,
                progress=lambda d, t, n: progress(50 + int(30 * d / max(t, 1)), 100, n) if progress else None,
                cancel=cancel)
        except Exception as ex:
            import traceback
            errors.append(f"converter FATAL {type(ex).__name__}: {ex}\n{traceback.format_exc(limit=5)}")
            exp = {"glbs": [], "skipped": [], "assemblies_built": [], "assemblies_skipped": [],
                   "warnings": [], "cancelled": bool(cancelled())}
        warnings.extend(exp.get("warnings", []))
        skipped_items = list(exp.get("skipped", []))
        if exp.get("cancelled") or cancelled():
            shutil.rmtree(job_tmp, ignore_errors=True)
            return {"ok": 0, "skipped": 0, "errors": errors + ["cancelled"], "bytes": 0,
                    "files": 0, "cancelled": True, "reports": [], "per_archive": {},
                    "job_id": jobid, "mode": mode}

        # ---- stage 5: Validating ----
        if log:
            log("INFO", "Validating")
        validations = []
        khronos_note = ""
        khronos_on = GV.khronos_available()
        validation_targets = exp["glbs"] + exp.get("assemblies_built", [])
        for i, g in enumerate(validation_targets):
            if cancelled():
                break
            if progress:
                progress(80 + int(5 * i / max(len(exp["glbs"]), 1)), 100, f"Validating: {g['file']}")
            st = GV.validate_file(glb_out / g["file"], g)
            validations.append({"file": g["file"], "structural": st, "khronos": None})
        if khronos_on and validations:
            if progress:
                progress(86, 100, "Khronos glTF Validator (local)")
            rep, khronos_note = GV.khronos_validate_files(
                [glb_out / g["file"] for g in validation_targets], glb_out)
            # positional mapping (LOD files share basenames across folders)
            by_pos = {i: r.get("report") for i, r in enumerate(rep)}
            for i, v in enumerate(validations):
                r = by_pos.get(i)
                v["khronos"] = r if isinstance(r, dict) else {"unparsed": r}
        if progress:
            progress(88, 100, "Validating: done")
        blender_info = {"status": "SKIPPED", "reason": "not attempted"}
        blender = BC.find_blender((self.cfg or {}).get("blender_path", ""))
        meshed = [g for g in exp["glbs"] if g["meshes"] > 0]
        if blender and meshed:
            smoke_targets = BC.select_blender_smoke_targets(meshed, limit=8)
            if log:
                labels = ", ".join(
                    f"{g.get('source_pak', g['file'])} ({g.get('file')})"
                    for g in smoke_targets)
                log("INFO", f"Blender import test ({BC.blender_version(blender)}), "
                            f"{len(smoke_targets)} representative GLB(s): {labels}")
            smoke_root = pathlib.Path(__file__).resolve().parent if getattr(sys, "frozen", False) else pathlib.Path(__file__).resolve().parent.parent
            smoke = smoke_root / "tests" / "blender_import_smoke.py"
            checks = []
            for g in smoke_targets:
                if cancelled():
                    break
                checks.append({"file": g["file"], "source_pak": g.get("source_pak"),
                               "lod": g.get("lod"),
                               **BC.run_import_smoke(blender, str(smoke), str(glb_out / g["file"]))})
            skipped_rest = max(0, len(meshed) - len({c.get("file") for c in checks}))
            checks_ok = bool(checks) and all(c.get("ok") and
                                             int((c.get("result") or {}).get("meshes", 0)) > 0 and
                                             int((c.get("result") or {}).get("vertices", 0)) > 0 and
                                             bool((c.get("result") or {}).get("geometry_position_ok"))
                                             for c in checks)
            all_checked = skipped_rest == 0 and len(checks) == len(meshed)
            blender_info = {"status": "PASS" if checks_ok and all_checked else
                                       "Partial" if checks_ok else "Failed",
                            "blender": BC.blender_version(blender), "checks": checks,
                            "checked": len(checks), "mesh_glbs": len(meshed),
                            "skipped": skipped_rest,
                            "selection_policy": "up to 8 GLBs; distinct source PAKs first, prioritizing complex/high-influence meshes, then extra LODs",
                            "skip_reason": (f"bounded sample: {skipped_rest} mesh GLB(s) not import-tested"
                                            if skipped_rest else "")}
        elif not blender:
            blender_info = {"status": "SKIPPED", "reason": "Blender executable not found"}
        if cancelled():
            shutil.rmtree(job_tmp, ignore_errors=True)
            return {"ok": 0, "skipped": 0, "errors": errors + ["cancelled"], "bytes": 0,
                    "files": 0, "cancelled": True, "reports": [], "per_archive": {},
                    "job_id": jobid, "mode": mode}

        # ---- stage 6: Writing report + finalize only validated outputs ----
        if log:
            log("INFO", "Writing report")
        from game_locator import stable_id  # noqa: F401 (kept for future stable dir names)
        requested = {(a, inner) for a, inner, _label in pak_jobs}
        reports = []
        ok_files = 0
        per_archive_status = {}
        # 2026-10-28 (owner request: "нужна надёжная структура output"): one job
        # used to publish several sibling folders directly under Output/<Mode>
        # (`sp-common--<jobid>`, `Ellie_Set_LOD0--<jobid>`, …), so a run left a
        # scatter of folders with no shared root. Everything from one export now
        # lives under a single job folder:
        #   Output/<Mode>/<date>_<jobid>/
        #       job.json
        #       archives/<psarc>/assets/...     per-archive parts
        #       characters/<Look>/assets/...    assembled set + scene.blend
        # A Characters export can be published straight into its project
        # (<project>/source); Archives exports keep the global Output root.
        base_root = pathlib.Path(out_root) if out_root else (
            self.paths["output_mods"] if mode == "Mods" else self.paths["output_game"])
        job_root = base_root / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{jobid}"
        part_targets = []   # 2026-10-25 agent3: (published LOD0 glb, archive)
        # 2026-10-29: which staged PAK each published GLB came from. The skin
        # material overrides are addressed to ONE exact PAK (the game alias
        # table names the part), so the materials stage cannot guess it from
        # the archive alone. "*" means "a merged assembly of this archive".
        part_sources = {}
        scene_targets = []  # 2026-10-28: every published part GLB (any LOD)
        char_targets = []   # (published character-set glb folder, archives)
        exported_srcs = {g["source_pak"] for g in exp["glbs"] if self._glb_ok(g, validations)}
        req_with_glb = {s for (a, _i), s in staged_map.items()
                        if (a, _i) in requested and s in exported_srcs}
        for arch, info in per_archive.items():
            is_loose_mods = arch is None or str(arch).startswith("Mods:")
            # Mod PSARC containers publish under Output/Mods with their own
            # stem, but keep the real source container path in the manifest.
            is_mods = is_loose_mods or self._is_mods_arch(arch)
            amatch = None if is_loose_mods else arch  # staged_map uses None for loose Mods files
            out_root = self.paths["output_mods"] if is_mods else self.paths["output_game"]
            stem = "mods" if is_loose_mods else pathlib.Path(arch).stem
            outdir = job_root / "archives" / stem / "assets" / "GLB"
            ok_here = 0
            for g in exp["glbs"]:
                if not self._glb_ok(g, validations):
                    continue
                owners = [a for (a, _i), s in staged_map.items() if s == g["source_pak"]]
                if amatch not in owners:
                    continue
                dest = outdir / g["file"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(dest.name + ".tloukit-tmp")
                tmp.write_bytes((glb_out / g["file"]).read_bytes())
                tmp.replace(dest)
                ok_here += 1
                # 2026-10-25 agent3: LOD0 part files are augmentation targets
                if materials and g.get("lod") == 0:
                    part_targets.append((dest, arch))
                    part_sources[dest] = g.get("source_pak")
                # 2026-10-28: every published part GLB (any LOD) is a scene
                # target. Collecting scene inputs only when "All materials" was
                # ticked made the .blend cover just one folder otherwise.
                scene_targets.append((dest, arch))
            # Cross-archive game skeletons staged for a mod container are
            # published alongside the mod outputs (sidecar, not counted as
            # requested PAK results) so rigs stay reusable and inspectable.
            skeleton_glbs = []
            if is_mods and not is_loose_mods:
                skel_staged = {s for ev in (info.get("skeleton_evidence") or [])
                               for s in ev.get("staged_skeletons", [])}
                skel_staged |= {t["staged"] for t in info["tocs"]
                                if t.get("role", "").startswith("game skeleton")}
                for g in exp["glbs"]:
                    if g["source_pak"] in skel_staged and self._glb_ok(g, validations):
                        dest = outdir / g["file"]
                        if not dest.is_file():
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            tmp = dest.with_name(dest.name + ".tloukit-tmp")
                            tmp.write_bytes((glb_out / g["file"]).read_bytes())
                            tmp.replace(dest)
                        if g not in skeleton_glbs:
                            skeleton_glbs.append(g)
            published_assemblies = []
            for assembly in exp.get('assemblies_built', []):
                owned = {pathlib.Path(s).stem for (a, _), s in staged_map.items() if a == amatch}
                if not set(assembly.get('components', [])).issubset(owned):
                    continue
                if not self._glb_ok(assembly, validations):
                    errors.append('Assembly validation failed: ' + assembly['file'])
                    continue
                dest = outdir / assembly['file']
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_suffix('.tloukit-tmp')
                tmp.write_bytes((glb_out / assembly['file']).read_bytes())
                tmp.replace(dest)
                published_assemblies.append(assembly)
                ok_here += 1
                # 2026-10-26 materials: a character assembly published inside a
                # single archive folder used to be skipped by the materials
                # stage (only cross-archive sets reached char_targets), so
                # models/Ellie_Default_LOD0.glb shipped 30 grey preview
                # materials while its parts were textured. Augment it here.
                if materials and str(assembly.get('file', '')).startswith('models/'):
                    part_targets.append((dest, arch))
                    part_sources[dest] = "*"
            req_here = sorted({s for (a, _i), s in staged_map.items()
                               if a == amatch and (a, _i) in requested})
            missing_here = [s for s in req_here
                            if s not in exported_srcs and s not in {x.get("pak") for x in exp["skipped"]}]
            manifest = {
                "schema": "tloukit-export-manifest/1", "timestamp": stamp, "job_id": jobid,
                "app": "TLOUKIT M3", "converter": GX.CONVERTER_REV, "mode": mode,
                "lod_policy": lod_policy,
                "sources": [{**{"archive": (t.get("source_archive")
                                              or ("Mods/Source" if is_loose_mods else arch)),
                                 "toc": t["toc"], "staged": t["staged"],
                                 "pak_sha256": t["sha256"], "pak_size": t["size"]},
                             **{k: t[k] for k in ("source_archive", "role") if k in t}}
                            for t in info["tocs"]],
                "skeleton_deps": self._skeleton_manifest(info),
                "glbs": [g for g in exp["glbs"] if self._glb_ok(g, validations)
                         and amatch in [a for (a, _i), s in staged_map.items() if s == g["source_pak"]]],
                "skeleton_glbs": skeleton_glbs,
                "requested": sorted({s for (a, _i), s in staged_map.items()
                                     if a == amatch and (a, _i) in requested}),
                "skipped": exp["skipped"] + [
                    {"pak": s, "status": "Unsupported",
                     "reason": caps.get(s, {}).get("reason", "requested PAK produced no GLB")}
                    for s in missing_here],
                "assemblies_built": published_assemblies,
                "assemblies_skipped": exp["assemblies_skipped"],
                "capability": {t["staged"]: {"status": caps.get(t["staged"], {}).get("status"),
                                             "reason": caps.get(t["staged"], {}).get("reason")}
                               for t in info["tocs"]},
                "warnings": warnings,
                "prefiltered": {"paks": prefiltered_paks, "bytes": prefiltered_bytes,
                                "reason": "whole-archive PAK without GEOMETRY_1/JOINT_HIERARCHY; "
                                          "not staged, nothing exportable inside"},
                "materials_note": ("textures embedded; per-map provenance is in each GLB's "
                                   "extras.tloukit and in material_manifest.json; unproven "
                                   "slots stay unresolved with a reason"
                                   if materials else
                                   "neutral preview materials; enable 'All materials' to embed textures"),
            }
            validation = {
                "files": validations,
                "khronos": khronos_note or ("unavailable" if not khronos_on else "see per-file reports"),
                "blender": blender_info,
            }
            OL.write_reports(outdir.parent.parent, manifest, validation,
                             [f"job={jobid}", f"ok={ok_here}"],
                             manifest_name="export_manifest.json")
            n_missing = len([s for s in req_here if s not in exported_srcs])
            if ok_here == 0 and (errors or exp["skipped"] or n_missing):
                status = "Failed"
            elif errors or exp["skipped"] or n_missing or not exp["glbs"]:
                status = "Partial"
            else:
                status = "Success"
            per_archive_status[arch if arch else "Mods"] = {
                "status": status, "ok": ok_here, "files": len(req_here)}
            if ok_here == 0:
                # 2026-10-28 (user report: "only 2 of 3 exports"): an archive
                # that yields no GLB used to leave an empty folder and no
                # explanation. Say why, in the manifest and in the dialog.
                label = pathlib.Path(arch).name if arch else "Mods"
                paks_here = [t for t in info["tocs"]
                             if str(t.get("toc", "")).lower().endswith(".pak")]
                if not paks_here:
                    shown = ", ".join(str(t.get("toc")) for t in info["tocs"][:4]) or "empty"
                    warnings.append(f"{label}: contains no PAK — nothing to export "
                                    f"(only data files: {shown})")
                else:
                    warnings.append(f"{label}: {len(paks_here)} PAK staged but no GLB was "
                                    f"published — see the skip list for the reason")
            ok_files += ok_here
            reports.append(str(outdir.parent.parent))
        n_requested = len({(a, i) for a, i, _l in pak_jobs})
        n_ok_req = len(req_with_glb)
        # 2026-10-25 agent3: cross-archive complete character sets. A variant
        # spanning sp-common + common builds ONE assembly GLB that no single
        # archive folder owns — it used to be silently dropped at publication.
        # Publish it (plus every component part and skeleton GLB) into a
        # dedicated "<Character set>--<jobid>" folder so the complete figure,
        # head and face included, lives in one obvious place.
        for assembly in exp.get('assemblies_built', []):
            if not self._glb_ok(assembly, validations):
                continue  # validation failure already recorded per archive
            comp = set(assembly.get('components', []))
            owners = {a for (a, _i), s in staged_map.items()
                      if pathlib.Path(s).stem in comp
                      or pathlib.Path(str(_i).replace("\\", "/")).stem in comp}
            game_owners = {a for a in owners if a and not self._is_mods_arch(a)}
            if len(game_owners) <= 1:
                continue  # single-archive set already lives in its archive folder
            set_stem = pathlib.Path(assembly['file']).stem
            outdir = job_root / "characters" / set_stem / "assets" / "GLB"
            published = 0
            dest = outdir / assembly['file']
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix('.tloukit-tmp')
            tmp.write_bytes((glb_out / assembly['file']).read_bytes())
            tmp.replace(dest)
            published += 1
            comp_glbs = []
            for g in exp["glbs"]:
                if pathlib.Path(g["source_pak"]).stem in comp and self._glb_ok(g, validations):
                    d2 = outdir / g["file"]
                    d2.parent.mkdir(parents=True, exist_ok=True)
                    t2 = d2.with_name(d2.name + ".tloukit-tmp")
                    t2.write_bytes((glb_out / g["file"]).read_bytes())
                    t2.replace(d2)
                    # 2026-10-29: the character folder holds a *copy* of the same
                    # part GLB. Without its source PAK the skin material override
                    # was applied to the archives/ copy only, so the complete set
                    # shipped the base look next to the correct one.
                    part_sources[d2] = g["source_pak"]
                    comp_glbs.append(g)
                    published += 1
            comp_tocs = [{**{"archive": a, "toc": t["toc"], "staged": t["staged"],
                             "pak_sha256": t["sha256"], "pak_size": t["size"]},
                          **{k: t[k] for k in ("source_archive", "role") if k in t}}
                         for a, info in per_archive.items() if not self._is_mods_arch(a)
                         for t in info["tocs"]
                         if pathlib.Path(t["staged"]).stem in comp
                         or pathlib.Path(str(t["toc"]).replace("\\", "/")).stem in comp]
            manifest = {
                "schema": "tloukit-export-manifest/1", "timestamp": stamp, "job_id": jobid,
                "app": "TLOUKIT M3", "converter": GX.CONVERTER_REV, "mode": mode,
                "lod_policy": lod_policy,
                "character_set": set_stem,
                "note": "Complete character set assembled from multiple game archives; "
                        "import models/<set>.glb for the whole figure.",
                "sources": comp_tocs,
                "glbs": comp_glbs,
                "assemblies_built": [assembly],
                "assemblies_skipped": [],
                "skipped": [],
                "warnings": warnings,
                "materials_note": ("textures embedded; per-map provenance is in each GLB's "
                                   "extras.tloukit and in material_manifest.json; unproven "
                                   "slots stay unresolved with a reason"
                                   if materials else
                                   "neutral preview materials; enable 'All materials' to embed textures"),
            }
            OL.write_reports(outdir.parent.parent, manifest,
                             {"files": validations, "khronos": khronos_note or "see per-file reports",
                              "blender": blender_info},
                             [f"job={jobid}", f"character set={set_stem}", f"ok={published}"],
                             manifest_name="export_manifest.json")
            if log:
                log("INFO", f"complete character set published: {set_stem} "
                            f"({published} GLB incl. parts from {len(game_owners)} archives)")
            reports.append(str(outdir.parent.parent))
            ok_files += published
            per_archive_status[f"character:{set_stem}"] = {
                "status": "Success", "ok": published, "files": published}
            char_targets.append((outdir, game_owners))
        # 2026-10-25 agent3: materials stage (user option, LOD0 only).
        # Embeds BaseColor/Normal/AO/Roughness at the maximum shipped
        # resolution (texturedict3 masters) into the published LOD0 GLBs and
        # writes the decoded PNGs beside them under Textures/.
        if materials and lod_policy == "lod0" and (part_targets or char_targets):
            try:
                msummary = self._augment_with_materials(
                    part_targets, char_targets, pak_jobs, staged_map, jobid,
                    progress=progress, cancel=cancel, log=log, tex_cap=tex_cap,
                    part_sources=part_sources)
                if msummary:
                    if log:
                        log("INFO", "Materials: {assigned} materials / {maps} texture maps "
                                    "across {files} GLB; max resolution {max_res}; {unresolved} "
                                    "slots unresolved".format(**msummary))
                    if msummary.get("note"):
                        # 2026-10-26 review (§3.5): this note used to be dropped,
                        # so "All materials" on a fresh install silently produced
                        # 0 maps with no explanation anywhere.
                        warnings.append(f"materials: {msummary['note']}")
                        if log:
                            log("WARNING", warnings[-1])
                    if msummary.get("unresolved"):
                        breakdown = ", ".join(f"{k}: {v}" for k, v in
                                              sorted((msummary.get("unresolved_reasons") or {}).items()))
                        warnings.append(f"materials: {msummary['unresolved']} bindings had no "
                                        "confirmed automatic texture mapping and were left "
                                        "untextured"
                                        + (f" ({breakdown})" if breakdown else "")
                                        + " (see material_manifest.json)")
                    if msummary.get("dicts_indexed"):
                        warnings.append(f"texture dictionaries indexed on first use: "
                                        f"{msummary['dicts_indexed']} PAK")
                    # 2026-10-29: a crossover skin is only correct when its
                    # material swaps actually landed. Say it out loud instead of
                    # shipping the base look while the dialog says "success".
                    if msummary.get("skin_overrides"):
                        warnings.append(f"skin materials: {msummary['skin_overrides']} ordered "
                                        f"material override(s) applied from the game alias")
                    if msummary.get("skin_overrides_missing"):
                        warnings.append("skin materials: source PAK not in this export — "
                                        + ", ".join(msummary["skin_overrides_missing"]))
                    seen_unresolved = set()
                    for _u in msummary.get("skin_overrides_unresolved") or []:
                        key = (_u.get("file"), _u.get("skin"), _u.get("reason"))
                        if key in seen_unresolved:
                            continue
                        seen_unresolved.add(key)
                        warnings.append(
                            "skin materials: kept the base material — "
                            f"{_u.get('reason')}: {_u.get('skin')} "
                            f"({_u.get('file')})")
                    for _f in (msummary.get("failures") or [])[:5]:
                        warnings.append(f"materials failed: {_f}")
            except Exception as ex:
                import traceback
                warnings.append(f"materials stage failed: {type(ex).__name__}: {ex}"
                                + (f" | {traceback.format_exc(limit=3)}" if log else ""))
                if log:
                    log("WARNING", warnings[-1][:400])

        # 2026-10-27 (owner request): optional Blender scene with the rebuilt
        # materials. glTF cannot hold the eye shader or the layer masks.
        scene_summary = None
        if log:
            log("INFO", f"scene export: {scene_fmt} (lod={lod_policy}, "
                        f"parts={len(part_targets or [])}, assemblies={len(char_targets or [])}, "
                        f"blender={'set' if blender_path else 'MISSING'})")
        if scene_fmt and scene_fmt != 'none':
            # 2026-10-27: a failed scene stage used to disappear into warnings.
            # Everything about the decision and the result is written to
            # reports/scene.json so "no .blend" can be diagnosed without a screenshot.
            diag = {'requested': scene_fmt, 'lod': lod_policy,
                    'parts': [str(p) for p, _o in (scene_targets or part_targets or [])][:20],
                    'assemblies': [str(o) for o, _w in (char_targets or [])][:20],
                    'blender': bool(blender_path), 'blender_path': str(blender_path or '')}
            try:
                scene_res = self._export_scene(scene_targets or part_targets, char_targets,
                                               blender_path,
                                               fmt=scene_fmt, log=log, progress=progress,
                                               cancel=cancel,
                                               fallback_root=(reports[-1] if reports else None))
                diag['result'] = {k: scene_res.get(k) for k in
                                  ('ok', 'status', 'output', 'outputs', 'errors', 'scenes')}
                built = [o for o in (scene_res.get('outputs') or []) if o]
                scene_summary = {'format': scene_fmt, 'ok': int(scene_res.get('ok') or 0),
                                 'requested_folders': int(scene_res.get('scenes') or 0),
                                 'written': built,
                                 'status': scene_res.get('status') or 'Unknown',
                                 'errors': list(scene_res.get('errors') or [])}
                if built:
                    if log:
                        log("INFO", f"scene {scene_fmt}: {scene_res.get('ok')}/"
                                    f"{scene_res.get('scenes', len(built))} scene(s) written: "
                                    + "; ".join(built))
                    reports.extend(built)
                if not scene_res.get('ok'):
                    msg = (f"scene {scene_fmt} failed: "
                           + "; ".join(scene_res.get('errors') or ['unknown reason']))
                    errors.append(msg)
                    if log:
                        log("ERROR", msg[:400])
                elif scene_res.get('errors'):
                    msg = (f"scene {scene_fmt} partial: "
                           + "; ".join(scene_res.get('errors') or []))
                    errors.append(msg)
                    if log:
                        log("WARNING", msg[:400])
            except Exception as ex:
                diag['exception'] = f"{type(ex).__name__}: {ex}"
                msg = f"scene {scene_fmt} failed: {type(ex).__name__}: {ex}"
                scene_summary = {'format': scene_fmt, 'ok': 0, 'requested_folders': 0,
                                 'written': [], 'status': 'Failed',
                                 'errors': [f"{type(ex).__name__}: {ex}"]}
                errors.append(msg)
                if log:
                    log("ERROR", msg[:300])
            try:
                anchor = (part_targets or [])[:1] or []
                base = pathlib.Path(anchor[0][0]).parents[3] if anchor else None
                if base is not None:
                    (base / 'reports').mkdir(parents=True, exist_ok=True)
                    (base / 'reports' / 'scene.json').write_text(
                        json.dumps(diag, ensure_ascii=False, indent=1), encoding='utf-8')
            except Exception:
                pass

        shutil.rmtree(job_tmp, ignore_errors=True)
        # 2026-10-28 (user report): the dialog said "PAK skipped: 19" and
        # "sources with output: about 6" while 18 GLBs had in fact been written —
        # per-submesh skips were counted as whole-PAK skips. Report the two
        # classes separately and state exactly what the scene stage produced.
        whole_pak_skips = [s for s in skipped_items
                           if str(s.get("status", "")) != "Unsupported submesh"]
        submesh_skips = len(skipped_items) - len(whole_pak_skips)
        requested_names = {s for (a, i), s in staged_map.items() if (a, i) in requested}
        paks_with_glb = len(requested_names & exported_srcs)
        skipped_names = {str(s.get("pak", "")).split(" :: ")[0] for s in whole_pak_skips}
        paks_skipped = len(requested_names & skipped_names)
        # 2026-10-28 (user report: "the window showed no error although the
        # result was wrong"): skipped PAKs used to be a bare counter. Say WHY in
        # the warnings, so a half-exported character can never look like success.
        if whole_pak_skips:
            reasons = {}
            for s in whole_pak_skips:
                why = str(s.get("reason") or s.get("status") or "unknown reason")
                reasons[why[:120]] = reasons.get(why[:120], 0) + 1
            top = "; ".join(f"{why} ({n}x)" for why, n in
                            sorted(reasons.items(), key=lambda kv: -kv[1])[:3])
            warnings.append(f"{paks_skipped} PAK could not be exported: {top}")
        # Job summary at the root of the job folder: what was exported, from
        # which archives, and where each scene landed. One file to read when a
        # run needs to be explained later.
        try:
            job_root.mkdir(parents=True, exist_ok=True)
            (job_root / "job.json").write_text(json.dumps({
                "job_id": jobid, "mode": mode, "created": time.strftime('%Y-%m-%d %H:%M:%S'),
                "paks_requested": len(requested_names),
                "paks_with_glb": paks_with_glb,
                "paks_skipped": paks_skipped,
                "submesh_skips": submesh_skips,
                "glb_files": int(ok_files),
                "scene": scene_summary,
                "archives": sorted({pathlib.Path(a).stem for a, _i in requested if a}),
                # char_targets holds (…/characters/<Set>/assets/GLB, owners);
                # 2026-11-01 (audit): one .parent short reported the literal
                # "characters" instead of the character-set folder name.
                "characters": [pathlib.Path(o).parent.parent.parent.parent.name
                               for o, _w in (char_targets or [])],
                "errors": list(errors), "warnings": list(warnings),
            }, ensure_ascii=False, indent=1), encoding='utf-8')
        except Exception as ex:
            # 2026-11-01 (audit): this file is the user-facing job summary; a
            # silent write failure left no trace anywhere.
            warnings.append(f"job.json was not written: {type(ex).__name__}: {ex}")
        # 2026-11-02: after every file is published, collapse identical textures
        # (per-PAK, character set, BlenderTextures) into hard links. Never fatal.
        try:
            import dedupe as _DD
            _dedupe_stats = _DD.hardlink_duplicates(job_root)
        except Exception as _ex:
            _dedupe_stats = {"error": f"{type(_ex).__name__}: {_ex}"}
        return {"ok": ok_files,
                "skipped": max(paks_skipped, len(whole_pak_skips)),
                "paks_requested": len(requested_names),
                "paks_with_glb": paks_with_glb,
                "paks_skipped": paks_skipped,
                "submesh_skips": submesh_skips,
                "scene": scene_summary,
                "skipped_items": skipped_items, "warnings": warnings,
                "errors": errors, "bytes": 0,
                "prefiltered_paks": prefiltered_paks,
                "prefiltered_bytes": prefiltered_bytes,
                # 2026-10-27: the summary used to report 0 for variant-based
                # selections (n_requested counts explicit PAK names only) and 0
                # GLB when everything was published as an assembly. Report what
                # actually happened.
                "files": max(int(n_requested), len(pak_jobs)),
                "glb_files": int(ok_files) or len([g for g in exp.get("glbs", [])
                                                   if self._glb_ok(g, validations)]),
                "cancelled": False, "reports": reports, "per_archive": per_archive_status,
                "output_root": str(job_root), "dedupe": _dedupe_stats,
                "job_id": jobid, "mode": mode, "export": True,
                "result_status": ("Failed" if ok_files == 0 else ("Partial" if errors or skipped_items or warnings or n_ok_req < n_requested else "Success"))}

    def _export_scene(self, part_targets, char_targets, blender_path, fmt='blend',
                      log=None, progress=None, cancel=None, fallback_root=None):
        """Build .blend/.fbx from the published GLBs (materials rebuilt inside).

        2026-10-28 (user report: ".blend was selected but no .blend appeared"):
        one job can publish into several folders — two mod PSARCs, or a game
        archive plus a character-assembly folder. The old code took the `assets`
        root of the *first* target and called `relative_to()` on every other
        GLB, which raised ValueError before Blender ever started. Now the files
        are grouped by their own `assets` root and one scene is built per group.
        """
        import blend_export as BE

        def assets_root(p):
            p = pathlib.Path(p)
            return next((q for q in p.parents if q.name == 'assets'), p.parent)

        groups = {}   # root -> ordered list of relative paths
        order = []
        for path, _owners in list(part_targets or []):
            root = assets_root(path)
            key = str(root)
            if key not in groups:
                groups[key] = []
                order.append(key)
            rel = str(pathlib.Path(path).relative_to(root))
            if rel not in groups[key]:
                groups[key].append(rel)
        for outdir, _owners in list(char_targets or []):
            for p in sorted(pathlib.Path(outdir).rglob('*.glb')):
                root = assets_root(p)
                key = str(root)
                if key not in groups:
                    groups[key] = []
                    order.append(key)
                rel = str(p.relative_to(root))
                if rel not in groups[key]:
                    groups[key].append(rel)
        # 2026-10-28 (user report): a preset spanning two archives produced three
        # scenes — two half-characters plus the complete set — because the scene
        # was built for every folder. When a complete character folder exists it
        # already contains every part, so the per-archive folders only add a
        # second, incomplete copy. Keep them only for files the set does not have.
        set_roots = {str(assets_root(o)) for o, _w in (char_targets or [])}
        if set_roots:
            covered = set()
            for root_key in set_roots:
                covered |= {pathlib.PurePath(r).name.casefold() for r in groups.get(root_key, [])}
            for root_key in list(groups):
                if root_key in set_roots:
                    continue
                groups[root_key] = [r for r in groups[root_key]
                                    if pathlib.PurePath(r).name.casefold() not in covered]
                if not groups[root_key]:
                    del groups[root_key]
            order = [k for k in order if k in groups]
        # 2026-10-28 (user report, screenshot 73): a character-set folder holds
        # both the assembled `GLB/models/<Name>.glb` and the same geometry as
        # `GLB/parts/...`, so the scene imported every mesh twice (60 objects for
        # 30). Keep the parts (one object per part, own materials) and drop the
        # assembled duplicate; say so in the log.
        dropped_models = []
        for root_key in list(groups):
            files = groups[root_key]
            norm = [str(r).replace("\\", "/") for r in files]
            if any(f.startswith("GLB/models/") for f in norm) and \
                    any(f.startswith("GLB/parts/") for f in norm):
                keep = [r for r, n in zip(files, norm) if not n.startswith("GLB/models/")]
                dropped_models.append(pathlib.Path(root_key).parent.parent.name)
                groups[root_key] = keep
        if dropped_models and log:
            log("INFO", "scene: the assembled model duplicates the parts and is "
                        f"skipped for {', '.join(sorted(set(dropped_models)))}")
        # A folder that only holds skeleton GLBs (the archive that supplied the
        # rig, e.g. common.psarc) adds nothing to a scene: skip it instead of
        # spending a full Blender run on a rig-only .blend.
        for root_key in list(groups):
            files = groups[root_key]
            if files and all(str(r).replace("\\", "/").startswith("GLB/skeletons/")
                             or str(r).replace("\\", "/").startswith("skeletons/")
                             for r in files):
                del groups[root_key]
        order = [k for k in order if k in groups]
        if not groups and fallback_root is not None:
            # 2026-10-27: the target lists can be empty for some selection paths
            # even though GLBs were published. Fall back to whatever sits in the
            # export's assets folder instead of refusing to build a scene.
            try:
                base = pathlib.Path(fallback_root)
                base = base if base.name == 'assets' else (base / 'assets')
                files = sorted(base.rglob('*.glb'))
                if files:
                    groups[str(base)] = [str(p.relative_to(base)) for p in files]
                    order.append(str(base))
            except Exception:
                groups, order = {}, []
        if not groups:
            return {'ok': 0, 'status': 'Skipped',
                    'errors': ['no published GLB to assemble into a scene']}

        results, errors, outputs = [], [], []
        for key in order:
            if cancel and cancel():
                return {'ok': 0, 'status': 'Cancelled', 'cancelled': True,
                        'errors': errors + ['cancelled'], 'outputs': outputs}
            root = pathlib.Path(key)
            files = [{'file': rel} for rel in groups[key]]
            if not files:
                continue
            manifest = root / 'scene_manifest.json'
            try:
                manifest.write_text(json.dumps({'files': files}, ensure_ascii=False, indent=1),
                                    encoding='utf-8')
            except Exception as ex:
                errors.append(f'{root}: scene manifest not written: {type(ex).__name__}: {ex}')
                continue
            if log:
                log("INFO", f"scene {fmt}: assembling {len(files)} GLB into {root}")
            try:
                res = BE.export_blend(blender_path, manifest, progress=progress,
                                      cancel=cancel, log=log, fmt=fmt)
            except Exception as ex:
                res = {'ok': 0, 'status': 'Failed',
                       'errors': [f'{type(ex).__name__}: {ex}']}
            res['root'] = str(root)
            results.append(res)
            if res.get('ok'):
                outputs.append(str(res.get('output') or ''))
            for e in (res.get('errors') or []):
                errors.append(f'{root.parent.name}: {e}')
        ok = sum(1 for r in results if r.get('ok'))
        if ok == len(results) and results:
            status = 'Success'
            if any(r.get('warnings') for r in results):
                status = 'Partial'
        elif ok:
            status = 'Partial'
        else:
            status = 'Failed'
        warnings = [w for r in results for w in (r.get('warnings') or [])]
        return {'ok': ok, 'status': status, 'output': '; '.join(outputs),
                'outputs': outputs, 'errors': errors, 'warnings': warnings,
                'scenes': len(results)}

    def _ensure_dict_sources_indexed(self, cat, selected_archives=None,
                                     progress=None, cancel=None, log=None):
        """2026-10-25 agent3: index texture dictionaries on first materials use.

        Dict PAKs previously failed to parse (magic 0x10A79, fixed in
        texture_format); any source rows left as Failed/missing are rebuilt now
        from the archives that own the selected PAKs (character textures live
        in sp-common/common dictionaries — never speech/tts/world banks).
        Returns count indexed.
        """
        indexed = 0
        needed = {}
        wanted = {str(a) for a in (selected_archives or ())} or None
        for e in (self.archives or []):
            arch = e["path"]
            if wanted is not None and arch not in wanted:
                continue
            names = (self._index_cache.get(arch) or {}).get("names") or []
            for n in names:
                if str(n).replace("\\", "/").lower().startswith("texturedict3/") and str(n).lower().endswith(".pak"):
                    row = cat.db.execute("SELECT status FROM sources WHERE path=? AND inner_path=?",
                                         (arch, n)).fetchone()
                    if not row or row["status"] != "Success":
                        needed.setdefault(arch, []).append(n)
        if not needed:
            return 0
        from contextlib import closing as _closing
        from archive_io import Archive as _Archive
        total = sum(len(v) for v in needed.values())
        done = 0
        if log:
            log("INFO", f"indexing {total} texture dictionaries (one-time, ~30 s)…")
        for arch, inners in needed.items():
            if cancel and cancel():
                break
            try:
                with _closing(_Archive(pathlib.Path(arch))) as a:
                    for inner in inners:
                        if cancel and cancel():
                            break
                        try:
                            cat.index_reader(pathlib.Path(arch), inner, a.entry(inner), "archive")
                            indexed += 1
                        except Exception as ex:
                            if log:
                                log("WARNING", f"dict index failed {pathlib.Path(arch).name}!{inner}: {ex}")
                        done += 1
                        if progress:
                            progress(90 + done // max(total, 1), 100, f"Indexing textures: {inner.rsplit('/', 1)[-1]}")
            except Exception as ex:
                if log:
                    log("WARNING", f"dict archive open failed {arch}: {ex}")
        return indexed

    def _augment_with_materials(self, part_targets, char_targets, pak_jobs,
                                staged_map, jobid, progress=None, cancel=None, log=None,
                                tex_cap=None, part_sources=None):
        from contextlib import closing
        from texture_catalog import Catalog
        from material_export import augment_glb
        db_path = self.paths.get("textures")
        if not db_path or not pathlib.Path(db_path).exists():
            # 2026-10-29: this dict is formatted with {maps}/{files}/… by the
            # caller, so every key it mentions must exist here too — otherwise
            # "All materials" without a catalog died with KeyError 'maps' and the
            # real reason never reached the dialog.
            return {"assigned": 0, "files": 0, "maps": 0, "max_res": "-",
                    "unresolved": 0, "dicts_indexed": 0,
                    "unresolved_reasons": {}, "texture_cap": tex_cap,
                    "skin_overrides": 0, "skin_overrides_missing": [], "failures": [],
                    "note": f"texture catalog not built yet (open Texture Browser once); "
                            f"looked for {db_path}"}
        sid_by_archive = {}
        # 2026-10-29: crossover-skin material swaps. The game alias table names
        # one exact part PAK plus an ordered default->skin material list; nothing
        # here may apply to a same-named material from another PAK.
        sid_by_source = {}      # (archive, inner) -> catalog source id
        source_by_stem = {}     # staged PAK file name -> (archive, inner)
        part_sources = {str(k).replace("\\", "/"): v
                        for k, v in (part_sources or {}).items()}
        for (a, inner), staged in (staged_map or {}).items():
            source_by_stem[str(staged).casefold()] = (a, inner)
        with closing(Catalog(db_path)) as cat:
            sel_archives = {a for a, _i, _l in pak_jobs if a is not None}
            dicts_indexed = self._ensure_dict_sources_indexed(cat, sel_archives, progress, cancel, log)
            from archive_io import Archive as _Arch
            for a, inner, _label in pak_jobs:
                if a is None:
                    # 2026-10-26 review (§3.4): loose mod files used to be
                    # skipped here, so sid_by_archive[None] stayed empty and
                    # every published loose-mod GLB silently got 0 texture maps
                    # even with "All materials" ticked. A loose PAK is its own
                    # source: the catalog indexes it with inner_path ''.
                    path = pathlib.Path(inner)
                    try:
                        row = cat.db.execute(
                            "SELECT id FROM sources WHERE path=? AND inner_path=''",
                            (str(path.resolve()),)).fetchone()
                        if not row:
                            from archive_io import LocalReader as _LR
                            with closing(_LR(path)) as _r:
                                sid, _chg = cat.index_reader(path, "", _r)
                            row = {"id": sid}
                            if log:
                                log("INFO", f"texture bindings indexed: {path.name}")
                    except Exception as ex:
                        row = None
                        if log:
                            log("WARNING", f"binding index failed {path.name}: {ex}")
                    if row:
                        sid_by_archive.setdefault(None, set()).add(row["id"])
                        sid_by_source[(None, str(inner).replace("\\", "/").casefold())] = row["id"]
                    continue
                row = cat.db.execute("SELECT id FROM sources WHERE path=? AND inner_path=?",
                                     (str(a), str(inner))).fetchone()
                if not row:
                    # Source never indexed at this archive path (the game moved,
                    # or this is a mod PSARC container never opened in the
                    # Texture Browser): index the exact PAK now — descriptor-
                    # level, fast. 2026-10-27: mod containers used to be excluded
                    # here, so Mods-mode exports silently got 0 texture maps.
                    try:
                        from contextlib import closing as _cl
                        with _cl(_Arch(pathlib.Path(a))) as _ar:
                            sid, _chg = cat.index_reader(pathlib.Path(a), inner,
                                                         _ar.entry(inner), "archive")
                        row = {"id": sid}
                        if log:
                            log("INFO", f"texture bindings indexed: {inner.rsplit('/', 1)[-1]}")
                    except Exception as ex:
                        if log:
                            log("WARNING", f"binding index failed {inner}: {ex}")
                if row:
                    sid_by_archive.setdefault(a, set()).add(row["id"])
                    sid_by_source[(a, str(inner).replace("\\", "/").casefold())] = row["id"]
            # ---- crossover skin: ordered material swaps from the game alias ----
            # The alias descriptor is addressed to one exact part PAK. Resolve
            # every record to that PAK's catalog source id; anything that is not
            # in this export is reported, never silently replaced by the base look.
            overrides_by_source = {}
            override_missing = []
            variant = None
            try:
                import character_variants as CV
                variant = CV.variant_by_id(self._variant_applied or "")
            except Exception as ex:
                if log:
                    log("WARNING", f"preset lookup for material overrides failed: {ex}")
            if variant is not None and getattr(variant, "material_overrides", ()):
                for ov in variant.material_overrides:
                    key = (pathlib.Path(ov.archive).name.casefold(),
                           str(ov.path).replace("\\", "/").casefold())
                    overrides_by_source[key] = {
                        "defaults": tuple(ov.defaults), "skins": tuple(ov.skins),
                        "source": ov.source}
                indexed = {(pathlib.Path(a).name.casefold() if a else "",
                            str(i).replace("\\", "/").casefold()): sid
                           for (a, i), sid in sid_by_source.items()}
                for key in overrides_by_source:
                    if key not in indexed:
                        override_missing.append(key[1])
                if log:
                    log("INFO", f"skin material overrides: preset '{variant.label}', "
                                f"{len(overrides_by_source)} part PAK, "
                                f"{sum(len(v['defaults']) for v in overrides_by_source.values())} "
                                f"replacement(s), {len(override_missing)} source(s) not in export")
                for inner in override_missing:
                    if log:
                        log("WARNING", f"skin material override source not in this export: {inner}")
            assigned = unresolved = 0
            overrides_applied = 0
            override_unresolved = []
            failed_files = []
            maps_total = 0
            max_res = (0, 0)
            files = 0
            jobs_done = 0
            reasons = {}
            # 2026-10-27: a plain-text per-mesh material report next to the
            # export, so "this mesh has no material" can be checked without
            # opening the GLB.
            report_by_root = {}
            targets = list(part_targets)
            for outdir, owners in char_targets:
                for p in sorted(outdir.rglob("*.glb")):
                    targets.append((p, set(owners)))
            total = max(len(targets), 1)
            for path, archs in targets:
                # 2026-10-26 review (§3.4b): part_targets carries ONE archive
                # (a path string, or None for a loose mod file) while
                # char_targets carries a set. Iterating a bare string walked
                # its characters, so every lookup missed and per-part LOD0
                # GLBs silently received 0 texture maps. Normalise first.
                if archs is None:
                    owners = {None}
                elif isinstance(archs, (set, frozenset, list, tuple)):
                    owners = set(archs)
                else:
                    owners = {archs}
                if cancel and cancel():
                    break
                ids = sorted(set().union(*(sid_by_archive.get(a, set()) for a in owners))) if owners else []
                if not ids:
                    continue
                resolved = _resolve_material_overrides(
                    path, owners, overrides_by_source, sid_by_source,
                    source_by_stem, part_sources)
                try:
                    if progress:
                        progress(92 + int(6 * jobs_done / total), 100,
                                 f"Materials: {path.name}")
                    root = next((q for q in path.parents if q.parent.name == 'assets'),
                               path.parents[-1])
                    rec = augment_glb(path, path, cat, ids, root, tex_cap=tex_cap,
                                      material_overrides=resolved)
                    assigned += len(rec.get("assigned", []))
                    unresolved += len(rec.get("unresolved", []))
                    overrides_applied += len(resolved)
                    for u in rec.get("skin_overrides_unresolved") or []:
                        override_unresolved.append(dict(u, file=path.name))
                    files += 1
                    for u in rec.get("unresolved", []):
                        text = str(u.get("reason", ""))
                        if "not a proven PBR channel" in text:
                            bucket = "layer/mask slot (intentionally ignored)"
                        elif "no indexed copy" in text:
                            bucket = "no readable texture copy"
                        elif "no material binding" in text:
                            bucket = "no binding for submesh"
                        elif "no texture-producing role" in text:
                            bucket = "no primary map bound"
                        else:
                            bucket = "other"
                        reasons[bucket] = reasons.get(bucket, 0) + 1
                    lines = report_by_root.setdefault(str(root), [])
                    lines.append(f"{pathlib.Path(rec.get('file', path.name)).name}")
                    for m in rec.get("assigned", []):
                        roles = ", ".join(f"{mp.get('role')} {mp.get('width')}x{mp.get('height')}"
                                          for mp in m.get("maps", [])) or "-"
                        extra = []
                        if m.get("layers"):
                            extra.append(f"layers={len(m['layers'])}")
                        if (m.get("iris") or {}).get("applied"):
                            extra.append("iris=composited")
                        unresolved_names = [u.get("slot") or u.get("reason", "")[:40]
                                            for u in m.get("unresolved", [])]
                        tail = (" | unresolved: " + "; ".join(map(str, unresolved_names))
                                if unresolved_names else "")
                        lines.append(f"  {m.get('submesh')}  ->  {m.get('material')}  "
                                     f"[{m.get('status')}] {roles}"
                                     + (" | " + " ".join(extra) if extra else "") + tail)
                    lines.append("")
                    for m in rec.get("assigned", []):
                        maps_total += len(m.get("maps", []))
                        for mp in m.get("maps", []):
                            max_res = max(max_res, (mp.get("width", 0), mp.get("height", 0)),
                                          key=lambda wh: wh[0] * wh[1])
                except Exception as ex:
                    failed_files.append(f"{path.name}: {type(ex).__name__}: {ex}")
                    if log:
                        log("WARNING", f"materials failed for {path.name}: {type(ex).__name__}: {ex}")
                jobs_done += 1
        for root_str, lines in report_by_root.items():
            try:
                out = pathlib.Path(root_str) / "reports"
                out.mkdir(parents=True, exist_ok=True)
                (out / "materials.txt").write_text("\n".join(lines), encoding="utf-8")
            except Exception as ex:
                if log:
                    log("WARNING", f"materials report not written: {ex}")
        try:
            # 2026-11-01 (audit): material_params caches open Archive/PakView
            # handles for the whole process; without this call every staged PAK
            # stays locked until the app exits (Windows: cannot move/delete).
            import material_params as _MP
            _MP.close_views()
        except Exception:
            pass
        return {"assigned": assigned, "files": files, "maps": maps_total,
                "max_res": f"{max_res[0]}x{max_res[1]}" if max_res[0] else "-",
                "unresolved": unresolved, "dicts_indexed": dicts_indexed,
                "unresolved_reasons": reasons, "texture_cap": tex_cap,
                "skin_overrides": overrides_applied,
                "skin_overrides_missing": override_missing,
                "skin_overrides_unresolved": override_unresolved,
                "failures": failed_files}

    def _is_mods_arch(self, arch):
        """True for mod containers/loose files.

        Either living under Mods/Source, or listed by the Mods scan (covers
        injected test entries and relocated-but-scanned sources). Game archives
        from the game-root scan never match.
        """
        if arch is None:
            return False
        try:
            if pathlib.Path(arch).resolve().is_relative_to(self.paths["mods_source"].resolve()):
                return True
        except Exception:
            pass
        try:
            return any(str(m.get("path")) == str(arch) for m in (self.mods_files or []))
        except Exception:
            return False

    def _stage_mod_psarc(self, arch, inners, stage, used_names, staged_map,
                         staged_names, per_archive, errors, log,
                         progress, cancel, total, idx):
        """Stage selected inner PAKs from one mod PSARC container. Returns idx."""
        import hashlib as _hl
        if log:
            log("INFO", f"Reading mod PSARC: {pathlib.Path(arch).name}")
        try:
            all_names = PA.list_names(pathlib.Path(arch))
        except Exception as ex:
            errors.append(f"{pathlib.Path(arch).name}: TOC read failed: {type(ex).__name__}: {ex}")
            return idx
        lower = {str(n).replace("\\", "/").lower(): n for n in all_names}
        want = []
        for inner in inners:
            exact = lower.get(str(inner).replace("\\", "/").lower(), inner)
            if exact not in want:
                want.append(exact)
            # Same-archive skeleton candidates ride along; the converter still
            # verifies bone count before binding weights.
            for hit in SC.find_skeleton_candidates(exact, all_names):
                if hit not in want:
                    want.append(hit)
                    if log:
                        log("INFO", f"skeleton candidate staged: {hit} for {exact}")
        if log:
            log("INFO", f"Extracting mod PAK: {pathlib.Path(arch).name} ({len(want)} files)")
        res = PA.extract_entries(
            pathlib.Path(arch), set(want), stage / "raw_tmp",
            progress=lambda d, t, n: progress(min(50, int(50 * (idx + d / max(t, 1)) / total)), 100,
                                              f"Extracting mod PAK: {n}") if progress else None,
            cancel=cancel)
        if res["errors"]:
            errors.extend(res["errors"][:10])
        info = per_archive.setdefault(arch, {"tocs": [], "kind": "Mods-PSARC",
                                             "skeleton_evidence": []})
        staged_here = {}
        for inner in want:
            try:
                rel = PA._safe_rel(inner)
            except Exception:
                continue
            src_file = stage / "raw_tmp" / rel
            if not src_file.is_file():
                continue
            base = pathlib.Path(str(inner).replace("\\", "/")).name
            cand, k = base, 1
            while cand.lower() in used_names:
                k += 1
                cand = f"{pathlib.Path(base).stem}--{k}{pathlib.Path(base).suffix}"
            used_names.add(cand.lower())
            data = src_file.read_bytes()
            (stage / cand).write_bytes(data)
            staged_map[(arch, inner)] = cand
            if cand not in staged_names:
                staged_names.append(cand)
            staged_here[inner] = cand
            info["tocs"].append({"toc": inner, "staged": cand,
                                 "sha256": _hl.sha256(data).hexdigest(), "size": len(data)})
            idx += 1
        evidence = self._resolve_mod_skeletons(arch, list(inners), staged_here, all_names,
                                               stage, used_names, staged_map, info, log,
                                               per_archive=per_archive)
        info["skeleton_evidence"].extend(evidence)
        # Bone-verified game skeletons join the converter selection so their
        # skeleton GLB is produced and capability-checked like any staged PAK.
        for ev in evidence:
            for s in ev.get("staged_skeletons", []) or []:
                if s not in staged_names:
                    staged_names.append(s)
        return idx

    def _resolve_loose_mod_skeleton_dependencies(self, arch_inners, stage, used_names,
                                                 staged_map, per_archive, staged_names, log,
                                                 capabilities=None):
        """Resolve game-rig dependencies for loose mod PAKs too.

        Loose PAK staging used to stop after checking only ``<part>-skel`` and
        ``<family>-skel`` beside the file. A renamed community mod such as
        ``ellie821-intergalactic-jacket.pak`` therefore failed unless the user
        manually copied ``ellie-skel.pak`` beside it, even though the correct
        game rig was already indexed. This follows the same guarded game-rig
        resolver used for mod PSARCs; it never fabricates skeleton data.
        """
        requested = list((arch_inners or {}).get(None) or [])
        if not requested:
            return
        info = per_archive.setdefault(
            "Mods:loose", {"tocs": [], "kind": "Mods-LOOSE", "skeleton_evidence": []})
        info.setdefault("skeleton_evidence", [])
        staged_here = {inner: staged for (arch, inner), staged in (staged_map or {}).items()
                       if arch is None}
        evidence = self._resolve_mod_skeletons(
            None, requested, staged_here, list(staged_here.keys()),
            stage, used_names, staged_map, info, log, capabilities=capabilities,
            per_archive=per_archive)
        info["skeleton_evidence"].extend(evidence)
        for row in evidence:
            for name in row.get("staged_skeletons", []) or []:
                if name not in staged_names:
                    staged_names.append(name)

    def _resolve_game_skeleton_dependencies(self, arch_inners, stage, used_names,
                                            staged_map, per_archive, staged_names, log,
                                            capabilities=None):
        """Add a bone-count-verified fallback when a Game look picked the wrong rig.

        The in-game look table is usually authoritative, but this repro contains
        a real exception: ``militia-male-1hmelee-holster`` requires 857 bones while
        the look's ``base-male-crowd-skel`` has 261. The old Game path staged only
        name-rule skeletons and then abandoned the mesh. Run dependency resolution
        after ordinary staging so an incompatible named candidate cannot block a
        compatible indexed candidate from another game archive.
        """
        for arch, requested in (arch_inners or {}).items():
            if arch is None or self._is_mods_arch(arch):
                continue
            names = list(((self._index_cache or {}).get(arch) or {}).get("names") or [])
            if not names:
                continue
            staged_here = {inner: staged for (source_arch, inner), staged
                           in (staged_map or {}).items()
                           if str(source_arch).casefold() == str(arch).casefold()}
            info = per_archive.setdefault(arch, {"tocs": [], "kind": "Game"})
            info.setdefault("skeleton_evidence", [])
            evidence = self._resolve_mod_skeletons(
                arch, list(requested), staged_here, names,
                stage, used_names, staged_map, info, log, capabilities=capabilities,
                per_archive=per_archive)
            info["skeleton_evidence"].extend(evidence)
            for row in evidence:
                for name in row.get("staged_skeletons", []) or []:
                    if name not in staged_names:
                        staged_names.append(name)

    def _cached_stage_skeleton_bone_count(self, path):
        """Cache skeleton counts per file identity during one or more export jobs."""
        p = pathlib.Path(path)
        try:
            stat = p.stat()
            key = (str(p.resolve()), int(stat.st_size), int(stat.st_mtime_ns))
        except OSError:
            return 0
        cache = getattr(self, "_stage_skeleton_bone_cache", None)
        if cache is None:
            cache = self._stage_skeleton_bone_cache = {}
        if key not in cache:
            cache[key] = self._skeleton_bone_count(p)
        return cache[key]

    def _resolve_mod_skeletons(self, mod_arch, requested, staged_here, mod_names,
                               stage, used_names, staged_map, arch_info, log,
                               capabilities=None, per_archive=None):
        """Resolve missing/incompatible skeleton dependencies for staged PAKs.

        Resolution order is: explicitly staged part/family candidate; indexed
        name-compatible game rig; a same-base non-crowd sibling for an
        incompatible ``*-crowd-skel``; then count-only candidates. Count-only
        search stages every candidate for a required count so glb_export can
        group identical rigs and reject genuinely ambiguous ones rather than
        guessing. Bone-count equality alone is not proof of rig semantics.
        """
        evidence = []
        if per_archive is None:
            per_archive = {}
        # Only exclude the selected archive when it is a MOD container. In Game
        # mode the selected PSARC is still a legitimate source for a compatible
        # skeleton. Excluding it caused fallback to miss candidates that lived
        # beside the mesh but had not been staged by a filename rule.
        is_mod_source = bool(mod_arch and self._is_mods_arch(mod_arch))
        excluded = [mod_arch] if is_mod_source else []
        for inner in requested:
            base = str(inner).replace("\\", "/").rsplit("/", 1)[-1]
            if not base.lower().endswith(".pak") or base.lower().endswith("-skel.pak"):
                continue
            # For a Game selection, the same path in the selected archive is
            # the source asset, not a vanilla replacement target. Still allow
            # skeleton searches against that archive below.
            target_excluded = ([mod_arch] if mod_arch and not is_mod_source else excluded)
            replacement_targets = SC.find_replacement_targets(
                inner, self._index_cache or {}, exclude_arches=target_excluded)
            preferred_arches = [archive for archive, _toc in replacement_targets]
            if log and replacement_targets:
                target_labels = [f"{pathlib.Path(a).name} :: {toc}" for a, toc in replacement_targets]
                log("INFO", f"vanilla same-path replacement candidate(s) for {base}: "
                            + "; ".join(target_labels[:5]))
            staged_name = (staged_here or {}).get(inner)
            cap = (capabilities or {}).get(staged_name) if staged_name else None
            if cap is not None:
                if cap.get("supported") and cap.get("has_geometry"):
                    req = cap.get("bone_counts", [])
                elif cap.get("supported") and not cap.get("has_geometry"):
                    req = []
                else:
                    req = None
            else:
                req = self._mesh_bone_counts(stage / staged_name) if staged_name else None
            if req is None:
                evidence.append({"for": inner, "staged_skeletons": [], "source": "none",
                                 "replacement_targets": [{"archive": a, "toc": t} for a, t in replacement_targets],
                                 "reason": "mesh layout unsupported or mesh PAK not staged; "
                                           "no skeleton resolution attempted. A vanilla path match "
                                           "does not decode the mesh."})
                continue
            req = sorted({int(n) for n in req if int(n) > 0})
            if not req:
                evidence.append({"for": inner, "staged_skeletons": [], "source": "none",
                                 "replacement_targets": [{"archive": a, "toc": t} for a, t in replacement_targets],
                                 "mesh_bone_counts": [],
                                 "reason": "mesh needs no external skeleton (static/unweighted or "
                                           "no skin dependency detected). Exact vanilla path matches "
                                           "are recorded as likely replacement targets only."})
                continue

            # Prefer explicit part/family-name candidates even when an unrelated
            # skeleton already in the stage happens to have the same joint count.
            # Count equality alone must never mask a stronger rig association.
            import re as _re
            staged_skeletons = []
            for candidate in sorted(stage.glob("*.pak"), key=lambda x: x.name.casefold()):
                stem = candidate.stem.casefold()
                if not (stem.endswith("-skel") or _re.search(r"-skel--\d+$", stem)):
                    continue
                bones = self._cached_stage_skeleton_bone_count(candidate)
                if bones:
                    staged_skeletons.append((candidate.name, bones))

            required_counts = set(req)
            staged_rows = []
            resolved_name_counts = set()
            seen_candidates = set()

            # First honor exact part/family skeletons already staged from the
            # selected archive or loose sibling files. This keeps a user's local
            # paired skeleton authoritative rather than replacing it with an
            # arbitrary same-count game rig.
            for candidate_name in SC.find_skeleton_candidates(inner, mod_names or []):
                staged_name = (staged_here or {}).get(candidate_name)
                if not staged_name:
                    continue
                staged_file = stage / staged_name
                bones = self._cached_stage_skeleton_bone_count(staged_file) if staged_file.is_file() else 0
                if bones in required_counts and bones not in resolved_name_counts:
                    resolved_name_counts.add(bones)
                    staged_rows.append((candidate_name, staged_name, bones,
                                        str(mod_arch or "loose input"), "named candidate already staged"))
                elif bones and bones not in required_counts and log:
                    log("WARNING", f"named skeleton {candidate_name} has {bones} bones; "
                                   f"{base} needs {req} — searching indexed game skeletons")

            # Search indexed game archives for remaining name-compatible rigs.
            # The source-game archive is intentionally included in Game mode;
            # only the mod container itself is excluded in Mods mode.
            hits = SC.find_game_skeleton_hits(
                inner, self._index_cache or {}, exclude_arches=excluded,
                preferred_arches=preferred_arches)
            if log:
                log("INFO", f"skeleton search for {base}: mesh needs bones {req}; "
                            f"{len(hits)} name-compatible game candidate(s); "
                            f"{len(replacement_targets)} exact-path vanilla counterpart(s)")
            for garch, gtoc in hits:
                key = (str(garch).casefold(), str(gtoc).casefold())
                seen_candidates.add(key)
                bones = self._probe_game_skeleton_bones(garch, gtoc, stage, log)
                if bones not in required_counts:
                    if bones is not None and log:
                        log("INFO", f"skeleton {gtoc} from {pathlib.Path(garch).name} has {bones} bones; "
                                    f"mesh needs {req}")
                    continue
                # The first correctly named candidate for a bone count wins by
                # name specificity / replacement-archive ranking. More general
                # count-only candidates are considered only for unresolved rigs.
                if bones in resolved_name_counts:
                    continue
                target_info = (arch_info if is_mod_source else
                               per_archive.setdefault(garch, {"tocs": [], "kind": "Game"}))
                extra = self._stage_verified_skeleton(
                    garch, gtoc, stage, used_names, staged_map, target_info, log)
                if extra:
                    staged_rows.append((gtoc, extra, bones, garch, "name-matched game skeleton"))
                    resolved_name_counts.add(int(bones))
                elif log:
                    log("WARNING", f"skeleton {gtoc} from {pathlib.Path(garch).name}: "
                                   "compatible but staging failed")

            # If a preset staged an incompatible crowd rig, first try the
            # same-base non-crowd rig (e.g. base-male-crowd-skel ->
            # base-male-skel). This is a stronger relation than a global
            # bone-count guess and fixes the measured Slaver repro (261 vs 857).
            crowd_sibling_basenames = []
            for staged_name, staged_bones in staged_skeletons:
                if staged_bones in required_counts:
                    continue
                stem = pathlib.Path(staged_name).stem.casefold()
                stem = _re.sub(r"--\d+$", "", stem)
                suffix = "-crowd-skel"
                if stem.endswith(suffix):
                    sibling = stem[:-len(suffix)] + "-skel.pak"
                    if sibling not in crowd_sibling_basenames:
                        crowd_sibling_basenames.append(sibling)
            if crowd_sibling_basenames:
                preferred_rank = {str(a).casefold(): i
                                  for i, a in enumerate(preferred_arches or [])}
                excluded_lower = {str(a).casefold() for a in excluded}
                for sibling in crowd_sibling_basenames:
                    if required_counts <= resolved_name_counts:
                        break
                    candidates = []
                    for garch, index_entry in (self._index_cache or {}).items():
                        if str(garch).casefold() in excluded_lower:
                            continue
                        for gtoc in (index_entry or {}).get("names", []) or []:
                            toc_base = str(gtoc).replace("\\", "/").rsplit("/", 1)[-1].casefold()
                            if toc_base == sibling.casefold():
                                candidates.append((preferred_rank.get(str(garch).casefold(),
                                                                      len(preferred_rank) + 1),
                                                   str(garch).casefold(), str(gtoc).casefold(),
                                                   str(garch), str(gtoc)))
                    candidates.sort(key=lambda row: row[:3])
                    matching = []
                    for _rank, _a, _t, garch, gtoc in candidates:
                        key = (str(garch).casefold(), str(gtoc).casefold())
                        seen_candidates.add(key)
                        bones = self._probe_game_skeleton_bones(garch, gtoc, stage, log)
                        if bones in (required_counts - resolved_name_counts):
                            matching.append((garch, gtoc, int(bones)))
                    if not matching:
                        continue
                    # Pick the first matching count for this exact sibling name,
                    # but stage all indexed copies of that same candidate/count
                    # so genuinely different duplicate rigs remain detectable.
                    sibling_count = matching[0][2]
                    for garch, gtoc, bones in matching:
                        if bones != sibling_count:
                            continue
                        target_info = (arch_info if is_mod_source else
                                       per_archive.setdefault(garch, {"tocs": [], "kind": "Game"}))
                        extra = self._stage_verified_skeleton(
                            garch, gtoc, stage, used_names, staged_map, target_info, log)
                        if extra:
                            staged_rows.append((gtoc, extra, bones, garch,
                                                "crowd/base sibling candidate"))
                            resolved_name_counts.add(bones)

            # Name-less fallback is deliberately conservative. If multiple game
            # rigs have the same count, stage all of them so glb_export can group
            # identical rigs and report ambiguity between genuinely different
            # rigs. Do not silently bind to whichever archive happens to sort first.
            fallback_need_counts = required_counts - resolved_name_counts
            fallback_all_counts = set(fallback_need_counts)
            if fallback_need_counts:
                for garch, gtoc in self._game_skeleton_fallback(
                        inner, preferred_arches, exclude_arches=excluded):
                    key = (str(garch).casefold(), str(gtoc).casefold())
                    if key in seen_candidates:
                        continue
                    seen_candidates.add(key)
                    bones = self._probe_game_skeleton_bones(garch, gtoc, stage, log)
                    if bones not in fallback_all_counts:
                        continue
                    target_info = (arch_info if is_mod_source else
                                   per_archive.setdefault(garch, {"tocs": [], "kind": "Game"}))
                    extra = self._stage_verified_skeleton(
                        garch, gtoc, stage, used_names, staged_map, target_info, log)
                    if extra:
                        staged_rows.append((gtoc, extra, bones, garch, "bone-count-only candidate"))
                        fallback_need_counts.discard(int(bones))

            # A same-count skeleton already staged without any indexed identity is
            # retained as a candidate, but does not suppress archive-wide checks.
            # The converter independently verifies joint count and rejects
            # ambiguity before writing any skinned mesh.
            staged_row_names = {row[1].casefold() for row in staged_rows}
            named_or_fallback_counts = {int(row[2]) for row in staged_rows}
            for staged_name, bones in staged_skeletons:
                if bones in required_counts and staged_name.casefold() not in staged_row_names:
                    # Only report these in evidence when no index candidate was
                    # available for that count; otherwise the broader set below
                    # is the authoritative ambiguity check.
                    if bones not in named_or_fallback_counts:
                        staged_rows.append((staged_name, staged_name, bones,
                                            "already staged", "pre-staged count candidate"))
                        named_or_fallback_counts.add(bones)

            missing_counts = sorted(required_counts - named_or_fallback_counts)
            if staged_rows:
                staged_names_out = list(dict.fromkeys(row[1] for row in staged_rows))
                unresolved = list(missing_counts)
                sources = "; ".join(
                    f"{pathlib.Path(str(garch)).name} :: {gtoc} ({bones} bones; {kind})"
                    for gtoc, _extra, bones, garch, kind in staged_rows)
                reason = (f"staged skeleton candidate(s) after exact bone-count verification: {sources}. "
                          "Name-based candidates are preferred; count-only candidates are kept together "
                          "so the converter can reject genuinely ambiguous rigs.")
                if unresolved:
                    reason += f" Unresolved bone-count requirement(s): {unresolved}."
                # 2026-10-30 (review of the fallback patch): keep the archive/TOC
                # provenance in `source` and keep `skeleton_bones` an int for a
                # single resolved count. The patch replaced both, which broke
                # tests/test_mods_psarc.py and removed the "where did this rig
                # come from" answer from export_manifest.json. The full list is
                # still reported as `skeleton_bone_counts`.
                counts = sorted({int(r[2]) for r in staged_rows})
                provenance = []
                for gtoc, _extra, bones, garch, kind in staged_rows:
                    origin = pathlib.Path(str(garch)).name if garch else "already staged"
                    provenance.append(f"{origin} :: {gtoc}")
                kind_label = ("name-based skeleton resolution" if any(
                    r[4] in ("named candidate already staged", "name-matched game skeleton")
                    for r in staged_rows) else "bone-count fallback")
                evidence.append({"for": inner, "staged_skeletons": staged_names_out,
                                 "source": f"{kind_label}: " + "; ".join(dict.fromkeys(provenance)),
                                 "replacement_targets":
                                 [{"archive": a, "toc": t} for a, t in replacement_targets],
                                 "mesh_bone_counts": req,
                                 "skeleton_bones": counts[0] if len(counts) == 1 else None,
                                 "skeleton_bone_counts": counts,
                                 "unresolved_bone_counts": unresolved,
                                 "reason": reason})
            else:
                evidence.append({"for": inner, "staged_skeletons": [], "source": "none",
                                 "replacement_targets": [{"archive": a, "toc": t} for a, t in replacement_targets],
                                 "mesh_bone_counts": req,
                                 "reason": "no compatible skeleton in indexed game archives; "
                                           "export reports Needs skeleton. Exact vanilla path matches, "
                                           "if any, are recorded as likely replacement targets only."})
                if log:
                    log("WARNING", f"no compatible skeleton for {base} "
                                   f"(mesh needs {req}; tried indexed game skeleton candidates)")
        return evidence

    def _game_skeleton_fallback(self, inner, preferred_arches, exclude_arches=()):
        """Every indexed game ``*-skel.pak`` as (archive, toc), best first.

        Used for bone counts still unresolved after name-based candidates. The
        caller verifies joint counts and preserves all same-count candidates so
        the GLB resolver can detect ambiguity instead of guessing a rig.
        """
        excluded = {str(a).casefold() for a in (exclude_arches or [])}
        preferred = {str(a).casefold(): i for i, a in enumerate(preferred_arches or [])}
        rows = []
        for arch, entry in (self._index_cache or {}).items():
            if str(arch).casefold() in excluded:
                continue
            for toc in (entry or {}).get("names", []) or []:
                base = str(toc).replace("\\", "/").rsplit("/", 1)[-1].casefold()
                if not base.endswith("-skel.pak"):
                    continue
                rows.append((preferred.get(str(arch).casefold(), len(preferred) + 1),
                             str(arch).casefold(), str(toc).casefold(), str(arch), str(toc)))
        rows.sort(key=lambda r: r[:3])
        return [(r[3], r[4]) for r in rows]

    def _probe_game_skeleton_bones(self, garch, gtoc, stage, log):
        """Extract one game skeleton candidate to scratch and count its bones.

        Returns the bone count, or None when the candidate cannot be read.
        The scratch directory is always removed; nothing is staged here.
        Results are cached for the session: the bone-count fallback below may
        probe every skeleton in the game index for each mod part.
        """
        import shutil as _sh
        cache = getattr(self, "_skel_bones_cache", None)
        if cache is None:
            cache = self._skel_bones_cache = {}
        key = (str(garch), str(gtoc))
        if key in cache:
            return cache[key]
        tmp_raw = stage / "raw_skel_probe"
        try:
            try:
                res = PA.extract_entries(pathlib.Path(garch), {gtoc}, tmp_raw, cancel=None)
            except Exception as ex:
                if log:
                    log("WARNING", f"skeleton probe {gtoc}: extract failed: {ex}")
                return None
            try:
                rel = PA._safe_rel(gtoc)
            except Exception:
                return None
            src_file = tmp_raw / rel
            if not src_file.is_file() or res.get("ok", 0) == 0:
                return None
            bones = self._skeleton_bone_count(src_file)
            cache[key] = bones
            return bones
        finally:
            _sh.rmtree(tmp_raw, ignore_errors=True)

    def _stage_verified_skeleton(self, garch, gtoc, stage, used_names,
                                 staged_map, arch_info, log):
        """Stage a bone-verified game skeleton for a mod export. Returns its name.

        2026-10-28 (user report, "ambiguous skeleton by bone count"): the same
        game skeleton was copied once per mesh PAK, so ellie-skel.pak ended up
        staged as ellie-skel.pak, ellie-skel--2.pak … ellie-skel--13.pak. The
        converter's name rule no longer matched any of them, the bone-count
        fallback saw 13 identical candidates and refused to guess, and five
        Dina player PAKs were skipped. One staged copy per (archive, TOC) is
        enough — reuse it.
        """
        import hashlib as _hl
        import shutil as _sh
        existing = (staged_map or {}).get((garch, gtoc))
        if existing and (stage / existing).is_file():
            if log:
                log("INFO", f"skeleton already staged, reusing {existing} for {gtoc}")
            return existing
        tmp_raw = stage / "raw_skel_stage"
        try:
            try:
                res = PA.extract_entries(pathlib.Path(garch), {gtoc}, tmp_raw, cancel=None)
            except Exception as ex:
                if log:
                    log("WARNING", f"cross-archive stage failed: {ex}")
                return None
            try:
                rel = PA._safe_rel(gtoc)
            except Exception:
                return None
            src_file = tmp_raw / rel
            if not src_file.is_file() or res.get("ok", 0) == 0:
                return None
            base = pathlib.Path(gtoc.replace("\\", "/")).name
            cand, k = base, 1
            while cand.lower() in used_names:
                k += 1
                cand = f"{pathlib.Path(base).stem}--{k}{pathlib.Path(base).suffix}"
            used_names.add(cand.lower())
            data = src_file.read_bytes()
            (stage / cand).write_bytes(data)
            staged_map[(garch, gtoc)] = cand
            arch_info["tocs"].append({"toc": gtoc, "staged": cand,
                                      "sha256": _hl.sha256(data).hexdigest(), "size": len(data),
                                      "source_archive": garch,
                                      "role": "game skeleton (bone-count verified)"})
            if log:
                log("INFO", f"compatible game skeleton staged: {gtoc} from "
                            f"{pathlib.Path(garch).name} as {cand}")
            return cand
        finally:
            _sh.rmtree(tmp_raw, ignore_errors=True)

    @staticmethod
    def _mesh_bone_counts(path):
        """Sorted bone-count requirements of skinned meshes.

        [] = static/unweighted (no skeleton needed); None = layout unsupported
        or unparseable (resolution must not be attempted, converter reports).
        """
        try:
            from vendor import astra_convert as AC
            meshes = AC.Pak(pathlib.Path(path)).meshes()
        except Exception:
            return None
        req = set()
        for m in meshes or []:
            if m.get("weights") is not None:
                try:
                    req.add(int(m["bone_count"]))
                except (KeyError, TypeError, ValueError):
                    pass
        return sorted(req)

    @staticmethod
    def _skeleton_bone_count(path):
        try:
            from vendor import astra_convert as AC
            sk = AC.Pak(pathlib.Path(path)).skeleton()
            return len((sk or {}).get("names", []))
        except Exception:
            return 0

    def _stage_from_other(self, other_arch, inner, stage, used_names, staged_map, per_archive, log):
        existing = (staged_map or {}).get((other_arch, inner))
        if existing and (stage / existing).is_file():
            return existing
        try:
            res = PA.extract_entries(pathlib.Path(other_arch), {inner}, stage / "raw_tmp2")
        except Exception as ex:
            if log:
                log("WARNING", f"cross-archive stage failed: {ex}")
            return None
        try:
            rel = PA._safe_rel(inner)
        except Exception:
            return None
        src_file = stage / "raw_tmp2" / rel
        import shutil as _sh
        try:
            if not src_file.is_file() or res.get("ok", 0) == 0:
                return None
            base = pathlib.Path(inner.replace("\\", "/")).name
            cand, k = base, 1
            while cand.lower() in used_names:
                k += 1
                cand = f"{pathlib.Path(base).stem}--{k}{pathlib.Path(base).suffix}"
            used_names.add(cand.lower())
            data = src_file.read_bytes()
            (stage / cand).write_bytes(data)
            import hashlib as _hl
            staged_map[(other_arch, inner)] = cand
            per_archive.setdefault(other_arch, {"tocs": [], "kind": "Game"})["tocs"].append(
                {"toc": inner, "staged": cand,
                 "sha256": _hl.sha256(data).hexdigest(), "size": len(data)})
            return cand
        finally:
            _sh.rmtree(stage / "raw_tmp2", ignore_errors=True)

    @staticmethod
    def _skeleton_manifest(info, staged_map=None, caps=None):
        out = []
        sibs = sorted({t["staged"] for t in info["tocs"]
                       if t["staged"].lower().endswith("-skel.pak")})
        for t in info["tocs"]:
            if t["staged"].lower().endswith("-skel.pak"):
                continue
            out.append({"for": t["toc"], "staged_skeletons": sibs,
                        "reason": "ASTRA name-rule/joel-893 association verified at export; "
                                  "see per-file converter result"})
        # Cross-source resolutions (mod PAK + indexed game skeleton) carry
        # explicit provenance and bone-count evidence; name alone never binds.
        for ev in info.get("skeleton_evidence", []) or []:
            row = {"for": ev.get("for"), "staged_skeletons": ev.get("staged_skeletons", []),
                   "source": ev.get("source", ""), "reason": ev.get("reason", "")}
            if ev.get("mesh_bone_counts") is not None:
                row["mesh_bone_counts"] = ev["mesh_bone_counts"]
            if ev.get("skeleton_bones") is not None:
                row["skeleton_bones"] = ev["skeleton_bones"]
            if ev.get("skeleton_bone_counts") is not None:
                row["skeleton_bone_counts"] = ev["skeleton_bone_counts"]
            if ev.get("replacement_targets") is not None:
                row["replacement_targets"] = ev["replacement_targets"]
            out.append(row)
        return out

    @staticmethod
    def _glb_ok(g, validations):
        v = next((x for x in validations if x["file"] == g["file"]), None)
        if not v or not v["structural"]["ok"]:
            return False
        kh = v.get("khronos") or {}
        rep = kh.get("report", kh) if isinstance(kh, dict) else None
        if isinstance(rep, dict) and isinstance(rep.get("errors"), int) and rep["errors"] > 0:
            return False
        return True

    def refresh_status_column(self):
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            e = it.data(0, Qt.UserRole) or {}
            if e.get("path") and e.get("bytes") is not None:
                it.setText(5, ES.status_for(self._extract_cache, e["path"], e["bytes"], e["mtime"]))

    def _run_mods_copy(self, paths=None):
        """Copy loose files from Mods/Source (explicitly a Copy, never an Extract).

        PSARC containers are refused here: selecting a container means entry
        extraction, not copying the opaque file.
        """
        if self.job is not None:
            self.log_msg('WARNING','Job already running.'); return
        if paths is None:
            try:
                root = self.paths['mods_source'].resolve()
                paths=[p for p in sorted(self._checked_archives)
                       if pathlib.Path(p).resolve().is_relative_to(root)]
            except OSError:
                paths = sorted(self._checked_archives)
        refused = [p for p in paths if str(p).lower().endswith(".psarc")]
        for p in refused:
            self.log_msg('WARNING', f"not copied (use Extract for containers): {pathlib.Path(p).name}")
        paths = [p for p in paths if not str(p).lower().endswith(".psarc")]
        if not paths:
            self.log_msg('WARNING','Nothing selected.'); return
        from mods_copy import copy_files
        # 2026-10-30 (review): this job used to run with no progress bar and no
        # visible Cancel — a slow copy looked like a frozen window. Give it the
        # same busy surface as extraction.
        self.btn_cancel.setEnabled(True)
        self.progress.setVisible(True)
        self.lbl_progress_status.setVisible(True)
        self.lbl_progress_status.setText(f"Copying {len(paths)} file(s)…")
        self.progress.setRange(0, 0)
        job=Job(copy_files, paths, self.paths['mods_source'], self.paths['output_mods']/'manual--copy'/'raw')
        self.job=job; self._register_job(job,'extract',''); self._set_actions_loading(True); job.start()

    # ================= details =================
    def on_select(self, item, col):
        d = item.data(0, Qt.UserRole) or {}
        if self.mode == "Game" and item.parent() is None and d.get("bytes") is not None:
            try:
                key = d["path"]
                cached = self._index_cache.get(key, {})
                s = {'entries': len(cached.get('names', [])), 'psarc_blocks': 'not read'}
                st = ES.status_for(self._extract_cache, key, d["bytes"], d["mtime"])
                self.details.setText(f"Path: {key}\nSize: {_size_bytes(d.get('bytes'))}\n"
                                     f"TOC: entries={s['entries']} blocks={s['psarc_blocks']}\n"
                                     f"Status: {st}\n\n"
                                     "Full textures may live in texturedict3/*.pak inside "
                                     "sp-common/common.")
            except Exception as ex:
                self.details.setText(f"{d.get('path')}\nTOC error: {type(ex).__name__}: {ex}\n"
                                     "Status: Failed (not Success).")
        elif self.mode == "Mods" and item.parent() is None and d.get("bytes") is not None:
            try:
                key = d["path"]
                st = ES.status_for(self._extract_cache, key, d["bytes"], d["mtime"])
                if str(key).lower().endswith(".psarc"):
                    idx = self._mods_index.get(key) or {}
                    err = idx.get("error")
                    n = len(idx.get("names", []))
                    self.details.setText(
                        f"Mod container: {key}\nSize: {_size_bytes(d.get('bytes'))}\n"
                        f"TOC entries: {n}\nStatus: {st}\n"
                        + (f"Index error: {err}\n" if err else "") +
                        "\nExpand to browse inside (PSARC -> folder -> PAK/file).\n"
                        "Extract Archive pulls entries out to Output/Mods/<archive>--<id>/raw/ "
                        "with original bytes preserved.\n"
                        "Select inner PAK files and use Export Assets; a compatible game "
                        "skeleton is resolved and bone-count verified before binding.")
                else:
                    self.details.setText(
                        f"Loose mod file: {key}\nSize: {_size_bytes(d.get('bytes'))}\nStatus: {st}\n\n"
                        "Loose files are copied to Output/Mods/manual--copy/raw "
                        "(Copy, not Extract).\n"
                        "Loose .pak files can be exported directly with Export Assets.")
            except Exception as ex:
                self.details.setText(f"{d.get('path')}\nDetails error: {type(ex).__name__}: {ex}\n"
                                     "Status: Failed (not Success).")
        elif d.get("archive"):
            if d.get("is_dir"):
                idx = self._selection_index(d["archive"])
                if idx is not None:
                    count = idx.directory_state(d["path"])[0]
                else:
                    prefix = d["path"].rstrip("/") + "/"
                    count = sum(1 for n in self._all_names(d["archive"])
                                if (TP.normalize_entry_path(n) or "").startswith(prefix))
                self.details.setText(f"Folder: {d['path']}/\nSource: {d['archive']}\n"
                                     f"Files inside: {count}\n\n"
                                     "Check the folder to select every file inside it.")
            elif d["path"].lower().endswith(".pak"):
                stem = pathlib.Path(d["path"].replace("\\", "/")).stem
                if stem.startswith("joel-"):
                    skel_hint = (f"{stem}-skel.pak in the same archive; "
                                 "else actor97/joel-skel.pak (verified Joel rule)")
                elif "-" in stem:
                    skel_hint = (f"{stem}-skel.pak in the same archive; "
                                 f"else {stem.split('-', 1)[0]}-skel.pak from the indexed game "
                                 "archives when the bone count matches")
                else:
                    skel_hint = f"{stem}-skel.pak in the same archive (bone count must match)"
                self.details.setText(f"{d['path']}\nSource: {d['archive']}\n\n"
                                     "PAK: supported by Export Assets (button enables on selection).\n"
                                     "Geometry/skeleton/LOD are verified inside the export job; "
                                     "exact Unsupported reasons land in the report.\n"
                                     f"Expected skeleton: {skel_hint}.\n"
                                     "For materials and textures use the Texture Browser tab.")
            else:
                self.details.setText(f"{d['path']}\nSource: {d['archive']}\n\n"
                                     "Resource is extracted as-is (raw). Unknown formats are kept "
                                     "as original bytes and never marked converted.")
        elif d.get("bytes") is not None:
            pass
        else:
            self.details.setText(str(d.get("path", "")))
        self._refresh_export_button()

    def open_output(self):
        out = self.paths["output_game"] if self.mode == "Game" else self.paths["output_mods"]
        out.mkdir(parents=True, exist_ok=True)
        try:
            import os
            os.startfile(str(out))
        except Exception as ex:
            self.log_msg("ERROR", f"open output failed: {ex}")

    # ================= log =================
    def log_msg(self, level, text):
        ts = time.strftime("%H:%M:%S")
        self._log_lines.append(f"[{ts}] {level}: {text}")
        self._log_lines = self._log_lines[-5000:]
        if self._log_filter == "ALL" or level == self._log_filter:
            self.log.append(f"[{ts}] {level}: {text}")

    def on_log_filter(self, level):
        self._log_filter = level
        self.cfg["log_filter"] = level
        try:
            S.save_settings(self.cfg)
        except Exception:
            pass
        self.log.clear()
        for line in self._log_lines[-500:]:
            if level == "ALL" or f"] {level}:" in line:
                self.log.append(line)

    def copy_log(self):
        try:
            self.log.selectAll(); self.log.copy()
            self.status.showMessage("log copied")
        except Exception as ex:
            self.log_msg("ERROR", f"copy failed: {ex}")

    def save_log(self):
        try:
            p = self.paths["logs"] / f"activity-{time.strftime('%Y%m%d-%H%M%S')}.txt"
            p.write_text("\n".join(self._log_lines) + "\n", encoding="utf-8")
            self.log_msg("SUCCESS", f"log saved: {p}")
        except Exception as ex:
            self.log_msg("ERROR", f"save log failed: {ex}")

    def toggle_log_panel(self):
        visible = self.btn_log_toggle.isChecked()
        # Collapse only the log pane; keep the Operations panel accessible.
        self.activity_split.widget(0).setVisible(visible)
        self.btn_log_toggle.setArrowType(Qt.DownArrow if visible else Qt.RightArrow)
        self.cfg["activity_visible"] = visible
        try:
            S.save_settings(self.cfg)
        except Exception:
            pass

    # ================= cache =================
    def _autosave_state(self):
        # Debounced persist after UI geometry changes; never touches Cache/Temp.
        try:
            self._save_state()
        except Exception as ex:
            self.log_msg("ERROR", f"autosave failed: {type(ex).__name__}: {ex}")

    def cache_dialog(self):
        c = self.paths["cache"]
        t = self.paths["temp"]
        st, si = CO.dir_size(t), CO.dir_size(c)
        box = QMessageBox(self)
        box.setWindowTitle("Cache")
        box.setText(f"Temp: {_size_bytes(st)}\nCache(index): {_size_bytes(si)}\n"
                    "Clears ONLY regenerable Cache/Temp data.\n"
                    "Settings, State/history, Output, Mods, Source, game and ASTRA are NEVER deleted here.")
        b_tmp = box.addButton("Clear temporary files", QMessageBox.ActionRole)
        b_idx = box.addButton("Clear indexes and previews", QMessageBox.ActionRole)
        b_all = box.addButton("Clear all cache", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked in (b_tmp, b_idx, b_all) and (self.job is not None or self._pending):
            self.log_msg("WARNING", "cache clear refused: a job is running (cancel it first)")
            return
        if clicked == b_all:
            # the one button whose effect is not instantly reversible in feel:
            # ask once more before wiping everything regenerable
            again = QMessageBox.question(
                self, "Clear all cache",
                "Delete every cached index and preview?\n"
                "Nothing user-made is touched, but the next scan is slow.")
            if again != QMessageBox.Yes:
                return
        try:
            root = S.data_dir()
            def _note_errors(rep):
                for line in (rep.get("errors") or []):
                    self.log_msg("WARNING", f"cache clear left one item: {line}")
            if clicked == b_tmp:
                rep = self._clear_temp()
                _note_errors(rep)
                self.log_msg("SUCCESS", f"temp cleared ({rep['removed_files']} files, {rep['bytes']} B)")
            elif clicked == b_idx:
                rep = self._clear_indexes()
                _note_errors(rep)
                self.log_msg("SUCCESS", f"indexes cleared ({rep['removed_files']} files; next scan slower)")
            elif clicked == b_all:
                rep_t, rep_c = self._clear_all_cache()
                _note_errors(rep_t)
                _note_errors(rep_c)
                self.log_msg("SUCCESS", f"all cache cleared (temp {rep_t['removed_files']} files, "
                                        f"cache {rep_c['removed_files']} files; settings/state untouched)")
        except Exception as ex:
            self.log_msg("ERROR", f"cache clear failed: {type(ex).__name__}: {ex}")

    def _clear_temp(self) -> dict:
        return CO.remove_children_only(self.paths["temp"], S.data_dir(), "Temp")

    def _clear_indexes(self) -> dict:
        rep = CO.remove_children_only(self.paths["cache"], S.data_dir(), "Cache")
        self._index_cache = {}
        self._mods_index = {}
        self._tree_state.clear()
        self._selection_indexes.clear()
        self.reload_tree()
        self._update_index_label()
        return rep

    def _clear_all_cache(self) -> tuple:
        rep_t = CO.remove_children_only(self.paths["temp"], S.data_dir(), "Temp")
        rep_c = CO.remove_children_only(self.paths["cache"], S.data_dir(), "Cache")
        S.ensure_dirs()
        self._index_cache = {}
        self._mods_index = {}
        self._tree_state.clear()
        self._selection_indexes.clear()
        self.reload_tree()
        self._update_index_label()
        return rep_t, rep_c

    # ================= state =================
    def _restore_state(self):
        try:
            self.characters_view.apply_state(self.cfg.get('characters_view') or {})
            self.outfits_view.apply_state(self.cfg.get('outfits_view') or {})
            self.mod_build_view.apply_state(self.cfg.get('mod_build_view') or {})
        except Exception:
            pass
        try:
            lf = self.cfg.get("log_filter", "ALL")
            if lf in ("ALL", "INFO", "SUCCESS", "WARNING", "ERROR"):
                self._log_filter = lf
        except Exception:
            pass
        try:
            geom = self.cfg.get("geometry")
            if geom:
                self.restoreGeometry(bytes.fromhex(geom))
            else:
                win = self.cfg.get("window", {})
                if win.get("w") and win.get("h"):
                    self.resize(int(win["w"]), int(win["h"]))
            main_splitter_state = self.cfg.get("splitter_state")
            if main_splitter_state:
                self.split.restoreState(bytes.fromhex(main_splitter_state))
            elif self.cfg.get("splitter"):
                self.split.setSizes(self.cfg["splitter"])
            activity_state = self.cfg.get("activity_splitter_state")
            if activity_state:
                self.activity_split.restoreState(bytes.fromhex(activity_state))
            hs = self.cfg.get("header")
            if hs:
                self.tree.header().restoreState(bytes.fromhex(hs))
            # restoreState() brings back every column, including the ones the
            # layout hides on purpose ("Children" is empty for archives).
            self.tree.setColumnHidden(3, True)
            sc = self.cfg.get("sort_col")
            if sc is not None:
                try:
                    self.tree.sortByColumn(int(sc), Qt.SortOrder(int(self.cfg.get("sort_order", 0))))
                except Exception:
                    pass
        except Exception:
            pass
        try:
            self._expanded_paths = set(self.cfg.get("expanded_paths", [])[:EXPAND_PERSIST_CAP])
            try:
                blocker = QSignalBlocker(self.assets_search)
                self.assets_search.setText(self.cfg.get("search_query", "") or "")
                del blocker
            except Exception:
                pass
            self.btn_log_toggle.setChecked(bool(self.cfg.get("activity_visible", True)))
            self.activity_split.widget(0).setVisible(self.btn_log_toggle.isChecked())
            self.btn_log_toggle.setArrowType(Qt.DownArrow if self.btn_log_toggle.isChecked() else Qt.RightArrow)
            self._sync_window_menu()
        except Exception:
            self._expanded_paths = set()

    def _save_state(self):
        try:
            self.cfg['characters_view'] = self.characters_view.state()
            self.cfg['outfits_view'] = self.outfits_view.state()
            self.cfg['mod_build_view'] = self.mod_build_view.state()
        except Exception:
            pass
        _ws = self.workspace.widget(self.workspace.currentIndex())
        if _ws is getattr(self, "characters_view", None):
            self.cfg['workspace'] = 'characters'
        elif _ws is getattr(self, "outfits_view", None):
            self.cfg['workspace'] = 'outfits'
        elif _ws is getattr(self, "mod_build_view", None):
            self.cfg['workspace'] = 'modbuild'
        else:
            self.cfg['workspace'] = 'assets'
        self.cfg["mode"] = self.mode
        self.cfg["window"] = {"w": self.width(), "h": self.height()}
        try:
            self.cfg["geometry"] = bytes(self.saveGeometry()).hex()
            self.cfg["splitter"] = list(self.split.sizes())
            self.cfg["splitter_state"] = bytes(self.split.saveState()).hex()
            self.cfg["activity_splitter_state"] = bytes(self.activity_split.saveState()).hex()
        except Exception:
            pass
        try:
            self.cfg["header"] = bytes(self.tree.header().saveState()).hex()
            self.cfg["sort_col"] = self.tree.sortColumn()
            self.cfg["sort_order"] = self.tree.header().sortIndicatorOrder().value
        except Exception:
            pass
        try:
            self.cfg["log_filter"] = self._log_filter
            # 2026-10-26 review (§3.9): the cap used to truncate the selection
            # silently, so a very large manual selection quietly lost entries on
            # restart. Persist the same bounded lists, but say so once.
            for cfg_key, values in (("checked", self._checked),
                                    ("checked_archives", self._checked_archives),
                                    ("unchecked", self._unchecked)):
                ordered = sorted(values)
                if len(ordered) > CHECK_PERSIST_CAP and not getattr(self, "_cap_warned", False):
                    self._cap_warned = True
                    self.log_msg("WARNING",
                                 f"Selection exceeds the {CHECK_PERSIST_CAP}-entry persistence "
                                 f"cap ({cfg_key}: {len(ordered)} entries); entries beyond the "
                                 f"cap will not survive a restart.")
                self.cfg[cfg_key] = ordered[:CHECK_PERSIST_CAP]
            # expanded: currently expanded top items
            exp = []
            for i in range(self.tree.topLevelItemCount()):
                it = self.tree.topLevelItem(i)
                e = it.data(0, Qt.UserRole) or {}
                if it.isExpanded() and e.get("path"):
                    exp.append(e["path"])
            self.cfg["expanded"] = sorted(self._expanded | set(exp))[:EXPAND_PERSIST_CAP]
            self.cfg["expanded_paths"] = sorted(self._expanded_paths)[:EXPAND_PERSIST_CAP]
            self.cfg["search_query"] = self.assets_search.text()
            self.cfg["type_filter"] = self.cmb_type.currentText()
            self.cfg["status_filter"] = self.cmb_status.currentText()
            self.cfg["activity_visible"] = self.btn_log_toggle.isChecked()
        except Exception:
            pass
        S.save_settings(self.cfg)

    def closeEvent(self, ev):
        """Cancel and drain background work, then close — with a hard deadline.

        2026-10-26 review (§3.3): the old code ignored the close event whenever
        `_pending` was non-empty and re-posted `self.close` every 150 ms, while
        `job.wait(5)` sat *after* that early return and therefore never ran. A
        single stuck job made the window impossible to close. Now every pending
        job is cancelled and drained here, and after a bounded grace period the
        window closes anyway instead of trapping the user.
        """
        import time as _time
        self._closing = True
        if getattr(self, "_scan_job", None):
            self._scan_job.cancel()
        self.cancel_job()
        # The 3D preview parses a GLB in its own Job, which is not registered in
        # _pending (it belongs to the viewer, not to an export). Without this the
        # reader thread outlived the window and its queued result was delivered
        # to a half-destroyed widget.
        try:
            viewer = getattr(getattr(self, "characters_view", None), "_viewer", None)
            if viewer is not None:
                viewer.shutdown()
        except Exception:
            pass
        if getattr(self, "_close_deadline", None) is None:
            self._close_deadline = _time.monotonic() + 10.0
        pending = list((self._pending or {}).values())
        for info in pending:
            try:
                info["job"].cancel()
            except Exception:
                pass
        for info in pending:
            try:
                info["job"].wait(timeout=2)
            except Exception:
                pass
        busy = bool(self._pending) or getattr(self, "_scan_job", None)
        if busy and _time.monotonic() < self._close_deadline:
            self.status.showMessage('Finishing background operations…')
            ev.ignore()
            QTimer.singleShot(150, self.close)
            return
        if busy:
            # Grace period expired: never let a wedged worker hold the window.
            self.log_msg("WARNING", "Closing while background operations are still busy.")
        try:
            if self._index_cache is not None and self.archives:
                SI.save(self.paths["cache"], self._index_cache)
        except Exception:
            pass
        try:
            if self._mods_index is not None and self.mods_files:
                MI.save(self.paths["cache"], self._mods_index)
        except Exception:
            pass
        try:
            self._save_state()
        except Exception:
            pass
        super().closeEvent(ev)


def run(argv=None):
    app = QApplication(sys.argv)
    app.setApplicationName("TLOUKIT")
    w = Main()
    w.show()
    if argv and "--smoke-quit" in argv:
        try:
            secs = float(argv[argv.index("--smoke-quit") + 1])
        except Exception:
            secs = 8.0
        QTimer.singleShot(int(secs * 1000), w.close)
        QTimer.singleShot(int(secs * 1000) + 2000, app.quit)
    sys.exit(app.exec())
