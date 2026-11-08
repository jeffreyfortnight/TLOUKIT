"""Shared visual system for TLOUKIT.

Keep product styling here rather than scattering one-off QSS snippets through
workspaces and dialogs. Semantic status colours are intentionally separate
from the monochrome interaction palette.
"""
from __future__ import annotations

COLORS = {
    # Surfaces
    "canvas": "#090A0C",
    "surface": "#101316",
    "surface_raised": "#15191D",
    "surface_hover": "#1B2025",
    "input": "#0D1013",
    "border": "#252B31",
    "border_strong": "#343C44",
    "separator": "#20262C",
    # Typography
    "text": "#F2F4F6",
    "text_soft": "#C8CED5",
    "text_muted": "#929BA5",
    "text_dim": "#6F7984",
    "text_disabled": "#535D67",
    # Monochrome interaction states
    "selection": "#293139",
    "selection_hover": "#323B44",
    "focus": "#E9EDF1",
    "primary": "#F2F4F6",
    "primary_text": "#090A0C",
    "primary_hover": "#FFFFFF",
    # Semantic status colours (not decorative accents)
    "success": "#91B69A",
    "success_bg": "#1B2A21",
    "warning": "#D5B47B",
    "warning_bg": "#2B241A",
    "danger": "#D58D8D",
    "danger_bg": "#2D2020",
    "info": "#AEB9C5",
    "info_bg": "#20262D",
}

QSS = f"""
/* TLOUKIT · monochrome workspace system */
QWidget {{
    background: {COLORS['canvas']};
    color: {COLORS['text_soft']};
    font-family: "Segoe UI";
    font-size: 13px;
}}
QMainWindow, QDialog {{ background: {COLORS['canvas']}; }}

/* App chrome and workspace navigation */
QToolBar#mainToolbar {{
    background: {COLORS['surface']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    spacing: 7px;
    padding: 5px 7px;
}}
QToolBar::separator {{
    background: {COLORS['separator']};
    width: 1px;
    margin: 5px 4px;
}}
QStatusBar {{
    background: {COLORS['surface']};
    color: {COLORS['text_muted']};
    border-top: 1px solid {COLORS['border']};
    padding: 3px 8px;
}}
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {COLORS['border']};
    top: -1px;
}}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent;
    color: {COLORS['text_muted']};
    padding: 12px 20px 11px 20px;
    min-width: 74px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}}
QTabBar::tab:hover {{ color: {COLORS['text']}; }}
QTabBar::tab:selected {{
    color: {COLORS['text']};
    border-bottom: 2px solid {COLORS['primary']};
}}
QTabBar::tab:disabled {{ color: {COLORS['text_disabled']}; }}

/* Type hierarchy */
QLabel {{ color: {COLORS['text_soft']}; background: transparent; }}
QLabel#panelTitle {{
    color: {COLORS['text']};
    font-size: 14px;
    font-weight: 600;
    padding: 3px 1px;
}}
QLabel#hint {{ color: {COLORS['text_muted']}; font-size: 11px; }}
QLabel#warningText {{ color: {COLORS['warning']}; }}
QLabel#statusLegend {{ color: {COLORS['text_muted']}; }}
QLabel#dataChip {{
    background: {COLORS['surface_raised']};
    border: 1px solid {COLORS['border']};
    border-radius: 10px;
    padding: 3px 9px;
    color: {COLORS['text_muted']};
    font-size: 11px;
}}
QLabel#previewCanvas {{
    background: {COLORS['canvas']};
    border: 1px solid {COLORS['border']};
    border-radius: 7px;
    color: {COLORS['text_dim']};
}}

/* Inputs */
QLineEdit, QTextEdit, QPlainTextEdit {{
    background: {COLORS['input']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 6px;
    padding: 7px 10px;
    selection-background-color: {COLORS['selection']};
    selection-color: {COLORS['text']};
}}
QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover {{
    border-color: {COLORS['border_strong']};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {COLORS['focus']};
}}
QTextEdit#detailsPane, QTextEdit#activityLog {{
    background: {COLORS['input']};
    color: {COLORS['text_soft']};
    border: 1px solid {COLORS['border']};
}}
QComboBox {{
    background: {COLORS['surface_raised']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 21px;
}}
QComboBox:hover {{ border-color: {COLORS['text_muted']}; }}
QComboBox:focus {{ border-color: {COLORS['focus']}; }}
QComboBox:disabled {{ color: {COLORS['text_disabled']}; }}
QComboBox::drop-down {{ border: none; width: 23px; }}
QComboBox::down-arrow {{
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {COLORS['text_muted']};
    margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background: {COLORS['surface_raised']};
    color: {COLORS['text']};
    selection-background-color: {COLORS['selection']};
    selection-color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    outline: 0;
    padding: 4px;
}}

/* Buttons: one height, one radius, one obvious primary action */
QPushButton {{
    background: {COLORS['surface_raised']};
    color: {COLORS['text_soft']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 6px;
    padding: 7px 13px;
    min-height: 19px;
}}
QPushButton:hover {{
    background: {COLORS['surface_hover']};
    border-color: {COLORS['text_muted']};
    color: {COLORS['text']};
}}
QPushButton:pressed {{ background: {COLORS['selection']}; }}
QPushButton:focus {{ border: 1px solid {COLORS['focus']}; }}
QPushButton:disabled {{
    background: {COLORS['surface']};
    color: {COLORS['text_disabled']};
    border-color: {COLORS['border']};
}}
QPushButton#primaryAction {{
    background: {COLORS['primary']};
    color: {COLORS['primary_text']};
    border: 1px solid {COLORS['primary']};
    font-weight: 700;
}}
QPushButton#primaryAction:hover {{
    background: {COLORS['primary_hover']};
    border-color: {COLORS['primary_hover']};
}}
QPushButton#primaryAction:pressed {{ background: #DCE0E4; }}
QPushButton#primaryAction:disabled {{
    background: #333940;
    color: {COLORS['text_disabled']};
    border-color: #333940;
}}
QPushButton#modeButton {{
    background: transparent;
    color: {COLORS['text_muted']};
    border: 1px solid transparent;
    padding: 6px 12px;
}}
QPushButton#modeButton:hover {{
    background: {COLORS['surface_hover']};
    color: {COLORS['text']};
}}
QPushButton#modeButton:checked {{
    background: {COLORS['primary']};
    color: {COLORS['primary_text']};
    border-color: {COLORS['primary']};
    font-weight: 700;
}}
/* A tertiary action that must be reachable but must not compete with the
   workspace's primary button (e.g. "Clear selection" next to a title). */
QPushButton#quietAction {{
    background: transparent;
    color: {COLORS['text_muted']};
    border: 1px solid transparent;
    padding: 4px 10px;
    font-weight: 400;
}}
QPushButton#quietAction:hover {{
    color: {COLORS['text']};
    border-color: {COLORS['border_strong']};
}}
QPushButton#quietAction:disabled {{
    background: transparent;
    color: {COLORS['text_disabled']};
    border-color: transparent;
}}
QToolButton {{
    background: transparent;
    color: {COLORS['text_soft']};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 6px 10px;
}}
QToolButton:hover {{
    background: {COLORS['surface_hover']};
    border-color: {COLORS['border_strong']};
}}
QToolButton:pressed, QToolButton:checked {{
    background: {COLORS['selection']};
    border-color: {COLORS['border_strong']};
}}
QToolButton#activityToggle {{
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
    padding: 3px 9px;
    color: {COLORS['text_soft']};
    background: {COLORS['surface']};
}}

/* Checkboxes and radio buttons */
QCheckBox, QRadioButton {{
    color: {COLORS['text_soft']};
    spacing: 8px;
    background: transparent;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {COLORS['border_strong']};
    background: {COLORS['input']};
}}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:unchecked:hover {{
    border-color: {COLORS['text_muted']};
}}
QCheckBox::indicator:checked {{
    background: {COLORS['primary']};
    border-color: {COLORS['primary']};
    image: none;
}}
QRadioButton::indicator:checked {{
    background: {COLORS['primary']};
    border: 3px solid {COLORS['primary']};
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    border-color: {COLORS['border']};
    background: {COLORS['surface']};
}}
QCheckBox#largeCheckBox {{ padding: 5px 2px; spacing: 10px; }}
QCheckBox#largeCheckBox::indicator {{ width: 18px; height: 18px; }}

/* Trees and tables */
QTreeWidget, QTreeView, QListWidget, QTableWidget, QTableView {{
    background: {COLORS['surface']};
    color: {COLORS['text_soft']};
    border: 1px solid {COLORS['border']};
    alternate-background-color: {COLORS['surface_raised']};
    outline: 0;
    gridline-color: {COLORS['separator']};
    selection-background-color: {COLORS['selection']};
    selection-color: {COLORS['text']};
}}
QTreeWidget::item, QTreeView::item {{
    padding: 5px 4px;
    border: none;
}}
QTreeWidget::item:hover, QTreeView::item:hover {{
    background: {COLORS['surface_hover']};
}}
QTreeWidget::item:selected, QTreeView::item:selected {{
    background: {COLORS['selection']};
    color: {COLORS['text']};
}}
QTreeWidget#assetTree {{ font-size: 12px; }}
QTableWidget {{ gridline-color: transparent; }}
QHeaderView {{ background: {COLORS['surface_raised']}; }}
QHeaderView::section {{
    background: {COLORS['surface_raised']};
    color: {COLORS['text_muted']};
    border: none;
    border-bottom: 1px solid {COLORS['border']};
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 600;
}}

/* Scrollbars, progress and splitters */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px 3px; }}
QScrollBar::handle:vertical {{
    background: {COLORS['border_strong']};
    border-radius: 4px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{ background: {COLORS['text_muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 3px; }}
QScrollBar::handle:horizontal {{
    background: {COLORS['border_strong']};
    border-radius: 4px;
    min-width: 32px;
}}
QScrollBar::handle:horizontal:hover {{ background: {COLORS['text_muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QProgressBar {{
    background: {COLORS['surface_raised']};
    border: 1px solid {COLORS['border']};
    border-radius: 5px;
    text-align: center;
    color: {COLORS['text']};
    height: 14px;
}}
QProgressBar::chunk {{
    background: {COLORS['primary']};
    border-radius: 4px;
}}
QSplitter::handle {{ background: {COLORS['separator']}; }}
QSplitter::handle:hover {{ background: {COLORS['text_muted']}; }}
QGroupBox {{
    color: {COLORS['text_soft']};
    background: {COLORS['surface']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 9px 9px 9px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 11px;
    padding: 0 5px;
    color: {COLORS['text_muted']};
    font-size: 11px;
}}
QScrollArea {{ background: transparent; border: none; }}

/* Empty workspaces: a hairline, one sentence, one action. Nothing else. */
QWidget#emptyState {{ background: transparent; }}
QLabel#emptyRule {{ background: {COLORS['border_strong']}; border: none; }}
QLabel#emptyTitle {{
    color: {COLORS['text']};
    font-size: 15px;
    font-weight: 600;
}}
QLabel#emptyHint {{
    color: {COLORS['text_muted']};
    font-size: 12px;
    padding-top: 4px;
}}
QPushButton#emptyAction {{
    background: transparent;
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 6px;
    padding: 7px 16px;
    font-weight: 600;
}}
QPushButton#emptyAction:hover {{
    background: {COLORS['surface_hover']};
    border-color: {COLORS['text_muted']};
}}

/* Menus, tooltips and messages */
QMenu {{
    background: {COLORS['surface_raised']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    padding: 5px;
}}
QMenu::item {{ padding: 8px 28px 8px 12px; border-radius: 4px; }}
QMenu::item:selected {{ background: {COLORS['selection']}; }}
QMenu::separator {{
    height: 1px;
    background: {COLORS['border']};
    margin: 5px 8px;
}}
QToolTip {{
    background: {COLORS['surface_raised']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    padding: 6px 8px;
    font-size: 11px;
}}
QMessageBox {{ background: {COLORS['surface']}; }}
QMessageBox QLabel {{ color: {COLORS['text_soft']}; }}
"""


def color(name: str) -> str:
    """Return a named design token; fail loudly on misspelled token names."""
    try:
        return COLORS[name]
    except KeyError as exc:
        raise KeyError(f"Unknown TLOUKIT UI colour token: {name}") from exc
