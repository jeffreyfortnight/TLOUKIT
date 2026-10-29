"""Cache/State regression tests (MD section 1 + 12-cache): no Qt dialogs needed.
All clear operations go through the same Main._clear_* methods the dialog calls.
"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib
import json
import pathlib
import sys
import time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/'app'))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
app = QApplication.instance() or QApplication([])

import ui_main as UI
import settings as S
import cache_ops as CO

w = UI.Main()
w.show()
for _ in range(8):
    app.processEvents(); time.sleep(0.05)

# 2. non-default workspace
w.lang = "en"; w.cfg["language"] = "en"; w._apply_lang()
w.set_mode("Game")
w.resize(1400, 850)
w.tree.header().resizeSection(0, 500)
w.tree.header().moveSection(1, 3)
w.tree.sortByColumn(2, Qt.DescendingOrder)
w.search.setText("pak")
w.btn_log_toggle.setChecked(False); w.toggle_log_panel()
w._checked_archives.add("X:\\fake\\a.psarc")
w._expanded.add("X:\\fake\\a.psarc")
w._save_state()
app.processEvents()

sp = S.default_paths()["settings"]
h1 = hashlib.sha256(sp.read_bytes()).hexdigest()
cfg1 = json.loads(sp.read_text(encoding="utf-8"))
assert cfg1["header"], "header state must be saved"
print('step2 non-defaults saved PASS')

# seed State history + Cache + Temp
import extract_state as ES
ES.record(None, "X:\\fake\\a.psarc", "Extracted", 3, 3, 100, 200)
cp, tp = S.default_paths()["cache"], S.default_paths()["temp"]
(cp / "content_index.json").write_text(json.dumps({"seed": 1}), encoding="utf-8")
(tp / "Jobs" / "old").mkdir(parents=True, exist_ok=True)
(tp / "Jobs" / "old" / "x.bin").write_text("x", encoding="utf-8")
state_before = ES.load(None)
assert state_before.get("X:\\fake\\a.psarc", {}).get("status") == "Extracted"

# 5. same Clear All Cache path the dialog calls
rep_t, rep_c = w._clear_all_cache()
h2 = hashlib.sha256(sp.read_bytes()).hexdigest()
assert h1 == h2, "settings.json changed by Clear All Cache!"
assert not [f for f in cp.rglob("*") if f.is_file()], "cache files remain"
assert not [f for f in tp.rglob("*") if f.is_file()], "temp files remain"
state_after = ES.load(None)
assert state_after == state_before, "State/history lost by Clear All Cache!"
print('step5-6 clear-all PASS (settings sha identical, state kept, cache/temp empty)')

# 7. fresh instance loads everything back
cfg2 = S.load_settings()
for k in ("header", "window", "splitter", "sort_col", "checked_archives", "expanded",
          "search_query", "log_filter", "language", "mode"):
    assert cfg2.get(k) == cfg1.get(k), f"key lost: {k}"
w2 = UI.Main()
w2.show()
for _ in range(8):
    app.processEvents(); time.sleep(0.05)
assert w2.tree.header().sectionSize(0) == 500, "column width not restored in new instance"
assert w2._extract_cache.get("X:\\fake\\a.psarc", {}).get("status") == "Extracted"
print('step7 reload PASS (header applied, history present)')

# forbidden dirs
root = S.data_dir()
paths = S.default_paths()
for name in ("settings", "state", "output_game", "output_mods", "mods_source", "logs"):
    target = paths[name].parent if name in ("settings", "state") else paths[name]
    try:
        CO.remove_children_only(target, root, "test")
    except RuntimeError:
        pass
    else:
        raise AssertionError(f"forbidden clear allowed: {name}")
try:
    CO.remove_children_only(pathlib.Path(r'C:\Windows\Temp'), root, "test")
except RuntimeError:
    pass
else:
    raise AssertionError("outside-root clear allowed!")
try:
    CO.remove_children_only(root, root, "test")
except RuntimeError:
    pass
else:
    raise AssertionError("root clear allowed!")
print('forbidden-dirs PASS (Settings/State/Output/Mods/Logs/outside/root refused)')

# corrupt settings.json -> defaults + backup + warning (no silent loss)
sp.write_text("{not json", encoding="utf-8")
cfg3 = S.load_settings()
assert cfg3["language"] == "en", "defaults not applied on corrupt file"
warn = S.last_load_warning()
assert warn and "corrupt" in warn, f"no warning: {warn}"
backs = list(sp.parent.glob("settings.corrupt-*"))
assert backs, "corrupt file not backed up"
print('corrupt-settings PASS:', warn[:80])

# migration: legacy Cache state -> State (once, never overwrite newer)
stp = S.default_paths()["state"]
if stp.exists():
    stp.unlink()
(cp / "extract_state.json").write_text(json.dumps({"A": {"status": "Extracted"}}), encoding="utf-8")
s1 = S.load_state()
assert s1.get("entries", {}).get("A", {}).get("status") == "Extracted", s1
assert s1.get("version") == S.STATE_VERSION
s1["entries"]["B"] = {"status": "Partial"}
S.save_state(s1)
(cp / "extract_state.json").write_text(json.dumps({"A": {"status": "Failed"}}), encoding="utf-8")
s2 = S.load_state()
assert s2["entries"]["B"]["status"] == "Partial", "newer State overwritten by legacy!"
assert s2["entries"]["A"]["status"] == "Extracted"
print('migration PASS (once, newer kept)')

# frozen-path structure: everything under app_dir, disjoint subtrees, no MEIPASS/tempdir
src = pathlib.Path(S.__file__).read_text(encoding='utf-8')
assert "sys._MEIPASS" not in src.replace("Never sys._MEIPASS temp dir", "")
assert "gettempdir" not in src and "GetTempPath(" not in src
dd = S.data_dir()
assert dd==pathlib.Path(os.environ['TLOUKIT_DATA_DIR']).resolve() if os.environ.get('TLOUKIT_DATA_DIR') else dd.parent==S.app_dir()
subs = [S.default_paths()[k].parent if k in ("settings", "state") else S.default_paths()[k] for k in ("settings", "state", "cache", "temp", "output_game", "mods_source", "logs")]
assert len({str(s) for s in subs}) == len(subs), "subtrees must be disjoint"
print('frozen-path structure PASS')

print('ALL CACHE/STATE TESTS PASS')

w.close();w2.close()
for _ in range(20):app.processEvents();time.sleep(.01)
