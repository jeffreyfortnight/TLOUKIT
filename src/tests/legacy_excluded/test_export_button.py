"""Export button gating (fast, offscreen, real catalog)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
import time
sys.path.insert(0, r'C:\TLOUKIT\app')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
app = QApplication.instance() or QApplication([])
import ui_main as UI
w = UI.Main()
w.show()
for _ in range(8):
    app.processEvents(); time.sleep(0.05)
w.initial_scan()
for _ in range(8):
    app.processEvents(); time.sleep(0.05)
assert not w.btn_export.isEnabled(), 'export must start disabled (nothing selected)'
for i in range(w.tree.topLevelItemCount()):
    it = w.tree.topLevelItem(i)
    if 'sp-common' in ((it.data(0, Qt.UserRole) or {}).get('path', '')):
        it.setCheckState(0, Qt.Checked)
        break
app.processEvents()
assert w.btn_export.isEnabled(), 'export must enable for checked archive'
w.sel_none()
app.processEvents()
assert not w.btn_export.isEnabled(), 'export must disable after clear'
print('EXPORT BUTTON GATING PASS')
