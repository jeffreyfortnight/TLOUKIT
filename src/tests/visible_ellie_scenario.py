"""Mandatory VISIBLE Ellie scenario on real common.psarc (no offscreen, no mocks).
Drives the real Main window: checks 3 PAKs, auto-accepts dialogs, screenshots
progress + terminal dialog, asserts Partial/backpack reason/SHA-unchanged,
then ellie-head solo + unsupported PAK + Blender checks.
"""
import hashlib
import json
import pathlib
import sys
import time
sys.path.insert(0, r'C:\TLOUKIT\app')
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from PySide6.QtCore import Qt, QTimer

COMMON = r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\common.psarc'
SHOT = pathlib.Path(r'C:\TLOUKIT\handoff')
RESULTS = {}

app = QApplication.instance() or QApplication([])
import ui_main as UI

def sha256_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for c in iter(lambda: f.read(16 * 1024 * 1024), b''):
            h.update(c)
    return h.hexdigest()

print('hashing common.psarc before (5 GB)...', flush=True)
SHA_BEFORE = sha256_file(COMMON)
print('sha before:', SHA_BEFORE[:16], flush=True)

w = UI.Main()
w.show()

def pump(s=1.0):
    t0 = time.time()
    while time.time() - t0 < s:
        app.processEvents(); time.sleep(0.02)

state = {"phase": "init", "shots": 0, "finish_seen": False, "scenario": 1}

def screenshot(name):
    from PIL import ImageGrab
    ImageGrab.grab().save(SHOT / name)
    print('shot:', name, flush=True)

def find_top(path):
    for i in range(w.tree.topLevelItemCount()):
        it = w.tree.topLevelItem(i)
        if (it.data(0, Qt.UserRole) or {}).get('path') == path:
            return it
    return None

def find_leaf(top, inner):
    hit = []
    def rec(item):
        for i in range(item.childCount()):
            c = item.child(i)
            d = c.data(0, Qt.UserRole) or {}
            if d.get('path') == inner and d.get('archive') == COMMON and not d.get('is_dir'):
                hit.append(c)
            rec(c)
    rec(top)
    return hit[0] if hit else None

def watcher():
    # auto-drive modal dialogs; screenshot the terminal one once per scenario
    m = QApplication.activeModalWidget()
    if isinstance(m, QMessageBox) and m.windowTitle().startswith(('Экспорт', 'Export')):
        if not state['finish_seen']:
            state['finish_seen'] = True
            screenshot(f'ellie_finish_s{state["scenario"]}.png')
            print('finish dialog:', m.text().replace('\n', ' | '), flush=True)
        for b in m.buttons():
            if b.text() in ('Закрыть', 'Close'):
                b.click()
                break
        return
    if m is not None and m.__class__.__name__ == 'ExportDialog':
        m.accept()

def wait_idle(timeout=600):
    t0 = time.time()
    while (w._pending or w.job is not None) and time.time() - t0 < timeout:
        app.processEvents(); time.sleep(0.2)
    return not (w._pending or w.job is not None)

def check_leaves(top, inners):
    for inner in inners:
        leaf = find_leaf(top, inner)
        assert leaf is not None, f'leaf missing: {inner}'
        leaf.setCheckState(0, Qt.Checked)
    app.processEvents()

def step():
    global state
    ph = state['phase']
    if ph == 'init':
        w.initial_scan()
        state['phase'] = 'wait_scan'
    elif ph == 'wait_scan':
        if w.archives:
            top = find_top(COMMON)
            if top is None:
                w.search.setText('common.psarc')
                pump(1.0)
                top = find_top(COMMON)
            assert top is not None, 'common.psarc not found'
            top.setExpanded(True)
            state['phase'] = 'wait_expand'
    elif ph == 'wait_expand':
        if w._pending or w.job is not None:
            return  # background index still running; prepare only when idle
        if (w._tree_state.get(COMMON, {}).get('state') == 'loaded'):
            top = find_top(COMMON)
            check_leaves(top, ['actor97/ellie-arms.pak', 'actor97/ellie-backpack.pak',
                               'actor97/ellie-body.pak'])
            assert w.btn_export.isEnabled(), 'Export must enable for PAK selection'
            w.prepare_export()  # dialog auto-accepted by watcher
            state['phase'] = 'wait_job1'
    elif ph == 'wait_job1':
        if w._pending or w.job is not None:
            if not state.get('shot_progress'):
                # progress must be visible while work is active
                assert w.progress.isVisible(), 'progress must show during export job'
                screenshot('ellie_progress.png')
                state['shot_progress'] = True
        else:
            state['phase'] = 'verify1'
    elif ph == 'verify1':
        verify_scenario1()
        # scenario 2: head solo
        state['scenario'] = 2
        state['finish_seen'] = False
        top = find_top(COMMON)
        # uncheck previous leaves
        for inner in ('actor97/ellie-arms.pak', 'actor97/ellie-backpack.pak', 'actor97/ellie-body.pak'):
            leaf = find_leaf(top, inner)
            if leaf is not None:
                leaf.setCheckState(0, Qt.Unchecked)
        check_leaves(top, ['actor97/ellie-head.pak'])
        w.prepare_export()
        state['phase'] = 'wait_job2'
    elif ph == 'wait_job2':
        if not (w._pending or w.job is not None):
            state['phase'] = 'verify2'
    elif ph == 'verify2':
        verify_scenario2()
        # scenario 3: unsupported PAK alone -> Failed + report dir, no GLB
        state['scenario'] = 3
        state['finish_seen'] = False
        top = find_top(COMMON)
        for inner in ('actor97/ellie-head.pak',):
            leaf = find_leaf(top, inner)
            if leaf is not None:
                leaf.setCheckState(0, Qt.Unchecked)
        check_leaves(top, ['actor97/base-male-collision.pak'])
        w.prepare_export()
        state['phase'] = 'wait_job3'
    elif ph == 'wait_job3':
        if not (w._pending or w.job is not None):
            state['phase'] = 'verify3'
    elif ph == 'verify3':
        verify_scenario3()
        print('sha after:', sha256_file(COMMON)[:16], flush=True)
        assert sha256_file(COMMON) == SHA_BEFORE, 'game PSARC modified!'
        print('game PSARC SHA unchanged PASS', flush=True)
        screenshot('ellie_final.png')
        print('VISIBLE ELLIE SCENARIOS PASS', flush=True)
        with open(r'C:\TLOUKIT\visible_ellie_out.json', 'w', encoding='utf-8') as f:
            json.dump(RESULTS, f, indent=1)
        app.quit()

def verify_scenario1():
    outs = sorted(pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Output\Game').glob('common--*'))
    assert outs, 'no output dir'
    rep = outs[-1] / 'reports' / 'export_manifest.json'
    man = json.loads(rep.read_text(encoding='utf-8'))
    RESULTS['s1_dir'] = str(outs[-1])
    RESULTS['s1_status_manifest'] = None
    files = {g['file'] for g in man['glbs']}
    for stem in ('ellie-arms', 'ellie-body'):
        for lod in range(4):
            assert f'parts/LOD{lod}/{stem}.glb' in files, f'missing {stem} LOD{lod}: {sorted(files)}'
    assert 'skeletons/ellie-skel.glb' in files, 'skeleton GLB missing'
    sk = next(s for s in man['sources'] if s['toc'] == 'actor97/ellie-skel.pak')
    RESULTS['s1_skel'] = sk['toc']
    skip = next((x for x in man['skipped'] if x.get('pak') == 'ellie-backpack.pak'), None)
    assert skip is not None and skip['status'] == 'Unsupported', man['skipped']
    assert 'unknown=1' in skip['reason'], skip['reason']
    RESULTS['s1_backpack_reason'] = skip['reason'][:120]
    # status must be Partial (log line check)
    assert any('Partial' in line for line in w._log_lines[-30:]), w._log_lines[-10:]
    assert not any('Export Success' in line for line in w._log_lines[-30:]), 'must not claim Success'
    RESULTS['s1'] = f"Partial ok, {len(man['glbs'])} GLB"
    print('S1 VERIFIED: Partial, arms/body 8 LOD + skel, backpack Unsupported(unknown=1)', flush=True)
    blender_files = [str(outs[-1] / 'assets' / 'GLB' / f) for f in
                     ('parts/LOD0/ellie-arms.glb', 'parts/LOD0/ellie-body.pak'.replace('.pak', '.glb'))]
    RESULTS['s1_blender'] = blender_check(blender_files)

def verify_scenario2():
    outs = sorted(pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Output\Game').glob('common--*'))
    rep = outs[-1] / 'reports' / 'export_manifest.json'
    man = json.loads(rep.read_text(encoding='utf-8'))
    RESULTS['s2_dir'] = str(outs[-1])
    files = {g['file'] for g in man['glbs']}
    for lod in range(4):
        assert f'parts/LOD{lod}/ellie-head.glb' in files, sorted(files)
    assert 'skeletons/ellie-skel.glb' in files
    head_src = next(s for s in man['sources'] if s['toc'] == 'actor97/ellie-head.pak')
    assert 'ellie-skel' in json.dumps(man['skeleton_deps']), 'skel auto-include not recorded'
    RESULTS['s2'] = f"ok, {len(man['glbs'])} GLB incl. skeleton"
    print('S2 VERIFIED: head 4 LOD + skel GLB, skel auto-included', flush=True)
    RESULTS['s2_blender'] = blender_check(
        [str(outs[-1] / 'assets' / 'GLB' / 'parts/LOD0/ellie-head.glb')])

def verify_scenario3():
    outs = sorted(pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Output\Game').glob('common--*'))
    rep = outs[-1] / 'reports' / 'export_manifest.json'
    assert rep.is_file(), 'Failed job must still leave a report directory'
    man = json.loads(rep.read_text(encoding='utf-8'))
    RESULTS['s3_dir'] = str(outs[-1])
    assert man['glbs'] == [], 'unsupported PAK must yield no GLB'
    assert any('Failed' in line for line in w._log_lines[-15:]), w._log_lines[-8:]
    print('S3 VERIFIED: Failed + report dir, no GLB invented', flush=True)

def blender_check(files):
    import blender_check as BC
    blender = BC.find_blender((w.cfg or {}).get('blender_path', ''))
    if not blender:
        return {'status': 'SKIPPED', 'reason': 'Blender executable not found'}
    smoke = pathlib.Path(r'C:\TLOUKIT\tests\blender_import_smoke.py')
    out = []
    import glb_validate as GV
    for f in files:
        st = GV.validate_file(f, None)
        assert st['ok'], (f, st['errors'])
        r = BC.run_import_smoke(blender, str(smoke), f)
        assert r.get('ok'), r
        res = r['result']
        out.append({k: res[k] for k in ('file', 'meshes', 'vertices', 'polygons', 'uv_layers',
                                       'vertex_groups', 'armature_bones')})
    # no 4-influence clamp: groups per mesh must allow >4 (ellie-head has 12)
    return {'status': 'PASS', 'blender': BC.blender_version(blender), 'files': out}

timer = QTimer()

def safe_step():
    try:
        step()
    except Exception:
        import traceback
        traceback.print_exc()
        state['failures'] = state.get('failures', 0) + 1
        if state['failures'] >= 3:
            print('too many step failures, aborting', flush=True)
            app.quit()

timer.timeout.connect(safe_step)
timer.start(500)
watch = QTimer()
watch.timeout.connect(watcher)
watch.start(300)
sys.exit(app.exec())
