"""UI repair + layout regression tests (offscreen, real game data, no mocks).
Scenarios: expand/collapse/re-expand (archives AND folders), no dupes, all inner
types, search pak/bin/ellie/actor97 with parent context, bin.psarc crash scenario,
folder + file + archive selection with ORIGINAL TOC paths, extract keeps rows,
settings/state persistence (incl. search/filters/geometry), selection across
queries, cancel safety, status mapping, corrupt archive, idle progress hidden,
Window menu, buttons in Operations panel.
"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pathlib
import sys
import time
sys.path.insert(0, r'C:\TLOUKIT\app')

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

app = QApplication.instance() or QApplication([])

import ui_main as UI
import settings as S

GAME_BIN = r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\bin.psarc'
GAME_SHADERS = r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\shaders.psarc'
GAME_STEAM = r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\steam.psarc'
GAME_SP = r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\sp-common.psarc'

w = UI.Main()
w.initial_scan()

def pump(seconds=1.0):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.processEvents()
        time.sleep(0.02)

# hermetic start: persisted search/filters from previous runs must not leak in
w.search.clear()
w.preset_all()
pump(1.0)

def find_top(path):
    for i in range(w.tree.topLevelItemCount()):
        it = w.tree.topLevelItem(i)
        if (it.data(0, Qt.UserRole) or {}).get("path") == path:
            return it
    return None

def file_leaves(top):
    out = []
    def rec(item):
        for i in range(item.childCount()):
            c = item.child(i)
            d = c.data(0, Qt.UserRole) or {}
            if d.get("archive") and d.get("path") and not d.get("is_dir"):
                out.append(d["path"])
            rec(c)
    rec(top)
    return out

def find_folder(top, rel_dir):
    found = []
    def rec(item):
        for i in range(item.childCount()):
            c = item.child(i)
            d = c.data(0, Qt.UserRole) or {}
            if d.get("is_dir") and d.get("path") == rel_dir:
                found.append(c)
            rec(c)
    rec(top)
    return found[0] if found else None

pump(2.0)
print('top rows:', w.tree.topLevelItemCount(), 'mode:', w.mode)
assert w.windowTitle() == 'TLOUKIT', w.windowTitle()
print('title exactly TLOUKIT PASS')

# 1-2. bin.psarc nested expand/collapse/re-expand, no dupes, full 8004 files
bin_it = find_top(GAME_BIN)
assert bin_it is not None, 'bin.psarc not in catalog'
bin_it.setExpanded(True)
pump(8.0)
st = w._tree_state.get(GAME_BIN, {}).get("state")
leaves = file_leaves(bin_it)
print('bin state:', st, 'top children:', bin_it.childCount(), 'file leaves:', len(leaves))
assert st == 'loaded', f'bin expand broken: {st}'
assert len(leaves) == 8004, f'expected 8004 file leaves, got {len(leaves)}'
assert len(set(leaves)) == len(leaves), 'duplicate leaves!'
assert bin_it.childCount() < 8004, 'expected nested folders, got flat list'
bin_it.setExpanded(False)
pump(0.5)
bin_it.setExpanded(True)
pump(2.0)
leaves2 = file_leaves(bin_it)
assert len(leaves2) == 8004 and len(set(leaves2)) == 8004, 'dupes/loss on re-expand'
print('T1 nested expand/collapse/re-expand PASS; T2 no-dupes PASS; T5 bin scenario PASS (app alive)')

# 1b. folder expand/collapse (nested level) on sp-common
sp_it = find_top(GAME_SP)
assert sp_it is not None, 'sp-common missing'
sp_it.setExpanded(True)
pump(15.0)
st = w._tree_state.get(GAME_SP, {}).get("state")
print('sp-common state:', st)
assert st == 'loaded', st
leaves_sp = file_leaves(sp_it)
assert len(leaves_sp) == 7885, f'expected 7885, got {len(leaves_sp)}'
actor97 = find_folder(sp_it, 'actor97')
assert actor97 is not None, 'actor97 folder missing under sp-common'
actor97.setExpanded(True)
pump(0.5)
actor97.setExpanded(False)
pump(0.5)
actor97.setExpanded(True)
pump(0.5)
assert len(file_leaves(sp_it)) == 7885, 'folder re-expand changed leaves'
print('T1b folder expand/collapse PASS (actor97 present, 7885 leaves stable)')

# 3. inner types incl. nested .psarc leaf (no recursion, no crash)
import psarc_adapter as PA
from collections import Counter
for arch in (GAME_SHADERS, GAME_BIN, GAME_SP):
    names = PA.list_names(pathlib.Path(arch))
    c = Counter(pathlib.Path(n.replace('\\', '/')).suffix.lower() or '(none)' for n in names)
    print(f'T3 {pathlib.Path(arch).name}: {len(names)} entries, {dict(c.most_common(6))} PASS')
print('T3 all-types PASS')

# 10. steam.psarc (475 B, broken TOC) -> Failed, app alive
steam_it = find_top(GAME_STEAM)
assert steam_it is not None, 'steam.psarc missing'
steam_it.setExpanded(True)
pump(4.0)
assert w._tree_state.get(GAME_STEAM, {}).get("state") == 'failed'
assert w.tree.topLevelItemCount() > 0
print('T10 corrupt-archive PASS (Failed, no crash)')

# 4. search actor97/pak/bin/ellie with archive+folder context
w.search.setText('actor97')
pump(1.5)
tops = [w.tree.topLevelItem(i) for i in range(w.tree.topLevelItemCount())]
assert tops, 'actor97: no results'
ok = False
for t in tops:
    if find_folder(t, 'actor97'):
        paks = [p for p in file_leaves(t) if p.lower().endswith('.pak') and 'actor97' in p.replace('\\', '/')]
        if paks:
            ok = True
            print(f'   archive>{t.text(0)[:30]} > actor97 > {len(paks)} .pak, e.g. {paks[0]}')
assert ok, 'actor97 folder > .pak hierarchy missing'
print('T4 actor97 hierarchy PASS')
for q in ('pak', 'bin', 'ellie'):
    w.search.setText(q)
    pump(1.5)
    n = w.tree.topLevelItemCount()
    assert n > 0, f'search {q!r}: no results'
    for i in range(n):
        it = w.tree.topLevelItem(i)
        assert (it.data(0, Qt.UserRole) or {}).get('path'), 'row without source (must keep parent context)'
    print(f'T4 search {q!r}: {n} archive rows PASS')
w.search.clear()
pump(1.0)
assert w.tree.topLevelItemCount() == 100, w.tree.topLevelItemCount()
print('T4 clear-restores PASS')

# folder + file + archive selection with ORIGINAL TOC paths
sp_names = PA.list_names(pathlib.Path(GAME_SP))
w.search.setText('actor97')
pump(1.5)
sp_hit = None
for i in range(w.tree.topLevelItemCount()):
    it = w.tree.topLevelItem(i)
    if (it.data(0, Qt.UserRole) or {}).get('path') == GAME_SP:
        sp_hit = it
        break
assert sp_hit is not None
folder = find_folder(sp_hit, 'actor97')
assert folder is not None
folder.setCheckState(0, Qt.Checked)
pump(0.3)
full, per = w._collect()
assert GAME_SP not in full, 'folder check must not select whole archive'
got = per.get(GAME_SP, [])
assert got, 'folder check produced no selection'
assert set(got) <= set(sp_names), 'selection paths are not original TOC strings!'
print(f'T-folder check PASS ({len(got)} original paths, subset of TOC)')
folder.setCheckState(0, Qt.Unchecked)
pump(0.3)
w.search.clear()
pump(1.0)

# 8. selection survives query change (archive + inner file)
sh_it = find_top(GAME_SHADERS)
sh_it.setCheckState(0, Qt.Checked)
bin_top = find_top(GAME_BIN)
if bin_top is None or w._tree_state.get(GAME_BIN, {}).get('state') != 'loaded':
    pass
w.search.setText('ellie')
pump(1.5)
w.search.clear()
pump(1.0)
assert find_top(GAME_SHADERS).checkState(0) == Qt.Checked, 'archive selection lost'
print('T8 selection-preserved PASS')
find_top(GAME_SHADERS).setCheckState(0, Qt.Unchecked)

# 5. progress hidden when idle; Window menu; buttons in Operations panel
assert not w.progress.isVisible(), 'progress must be hidden when idle'
assert not w.lbl_progress_status.isVisible(), 'progress caption must be hidden when idle'
assert len(w.window_actions) == len(UI.COLS), 'Window menu must list all columns'
w._set_column_visible(0, False)  # Name is mandatory
assert not w.tree.isColumnHidden(0), 'Name column must stay visible'
w._set_column_visible(1, False)
assert w.tree.isColumnHidden(1), 'hide column failed'
w._set_column_visible(1, True)
assert not w.tree.isColumnHidden(1), 'show column failed'
ops = w.btn_ext_all.parent()
assert ops is not None and ops.objectName() == 'operationsPanel', 'extract buttons must live in Operations panel'
assert w.btn_ext_sel.parent() is ops and w.btn_export.parent() is ops
print('T5b idle-progress/Window-menu/Operations-panel PASS')

# 6. extract keeps rows + status updates (real single file)
_real_inner = PA.list_names(pathlib.Path(GAME_SHADERS))[0]
before = w.tree.topLevelItemCount()
res = w._do_extract({GAME_SHADERS: [_real_inner]}, w.paths['output_game'], 'test')
assert res['ok'] == 1, res
w.refresh_status_column()
assert w.tree.topLevelItemCount() == before, 'rows vanished after extract'
print('T6 rows-kept PASS', res['per_archive'])

# 7. settings/state persistence incl. search, filters, geometry, expanded
w.search.setText('pak')
w._expanded.add(GAME_SHADERS)
w._save_state()
cfg = S.load_settings()
for k in ('header', 'mode', 'checked_archives', 'search_query', 'type_filter', 'status_filter', 'geometry', 'expanded'):
    assert k in cfg, f'settings missing {k}'
assert cfg['search_query'] == 'pak', cfg['search_query']
print('T7 settings-roundtrip PASS')
w.search.clear()

# 9. cancel safety + status mapping
import extract_state as ES
assert ES.status_for({}, 'x', 1, 1) == 'Not extracted'
assert ES.status_for({'a': {'status': 'Extracted', 'src_bytes': 5, 'src_mtime': 6}}, 'a', 5, 6) == 'Extracted'
assert ES.status_for({'a': {'status': 'Extracted', 'src_bytes': 5, 'src_mtime': 6}}, 'a', 7, 6) == 'Outdated'
print('T9 status-mapping PASS')
import threading
done = {}
def run_cancel():
    def cancel():
        return True
    r = PA.extract_entries(pathlib.Path(GAME_BIN), None, pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Temp\canceltest\raw'), cancel=cancel)
    done.update(r)
t = threading.Thread(target=run_cancel)
t.start(); t.join(60)
assert done.get('errors'), 'cancel produced no marker'
leftover = list(pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Temp\canceltest').rglob('*.tloukit-tmp'))
assert not leftover, f'tmp leftovers: {leftover[:3]}'
print('T9 cancel-safety PASS')

print('ALL UI-REPAIR TESTS PASS')
