"""A calm placeholder for a workspace that has nothing to show yet.

The first screen a new user meets is usually an empty one. Three empty tables
with headers and a grey sentence in a corner tell them nothing; this widget
says what is missing, why, and offers the one action that fixes it.

Kept deliberately plain: a hairline, a title, one sentence, one button. It is
the visual rest between two dense workspaces, not another panel.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget


class EmptyState(QWidget):
    def __init__(self, title, hint="", action="", on_action=None, parent=None):
        super().__init__(parent)
        self.setObjectName("emptyState")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)

        self.rule = QLabel(self)
        self.rule.setObjectName("emptyRule")
        self.rule.setFixedSize(36, 2)
        outer.addWidget(self.rule, 0, Qt.AlignHCenter)
        outer.addSpacing(18)

        self.title = QLabel(title, self)
        self.title.setObjectName("emptyTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setWordWrap(True)
        outer.addWidget(self.title)

        self.hint = QLabel(hint, self)
        self.hint.setObjectName("emptyHint")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        # A fixed width, not just a maximum: a word-wrapped label centred in a
        # layout is measured at its single-line height and the second line gets
        # clipped (seen in the first screenshot of the empty Library).
        self.hint.setFixedWidth(440)
        self.hint.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        self.hint.setVisible(bool(hint))
        outer.addWidget(self.hint, 0, Qt.AlignHCenter)

        self.action = QPushButton(action, self)
        self.action.setObjectName("emptyAction")
        self.action.setCursor(Qt.PointingHandCursor)
        self.action.setVisible(bool(action))
        if on_action is not None:
            self.action.clicked.connect(on_action)
        outer.addSpacing(6)
        outer.addWidget(self.action, 0, Qt.AlignHCenter)

        outer.addStretch(1)
        self._fit()

    def _fit(self):
        """Give the wrapped hint its real height.

        QLabel reports a single-line size hint until a width is known, and a
        centred label in a box layout never gets one — the second line was
        clipped in the first screenshot of the empty Library.
        """
        if not self.hint.text():
            return
        width = self.hint.width() or 440
        self.hint.setMinimumHeight(self.hint.heightForWidth(width))

    def set_text(self, title=None, hint=None):
        if title is not None:
            self.title.setText(title)
        if hint is not None:
            self.hint.setText(hint)
            self.hint.setVisible(bool(hint))
            self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()
