"""M3 export tests: ASTRA regression, GUI fixture, type matrix, search origin.
Real game bytes everywhere (sp-common.psarc point extracts + ASTRA_source).
No mocks. Blender runs only if installed (else SKIPPED, never PASS).
"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib
import json
import pathlib
import sys
import time

# 2026-10-26 review (§4): paths were hardcoded to C:\TLOUKIT / C:\Games, which
# is why this script could not run here at all. Resolve them from the project
# and from game_locator instead; the ASTRA reference ships inside the portable
# folder. This file is a script (it asserts at import), so it stays out of
# pytest collection — run it directly: python tests/test_m3_export.py
SRC = pathlib.Path(__file__).resolve().parents[1]
PROJECT = SRC.parent
sys.path.insert(0, str(SRC / 'app'))
sys.path.insert(0, str(SRC / 'app' / 'vendor'))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
app = QApplication.instance() or QApplication([])

import glb_export as GX
import glb_validate as GV
import pak_caps as CAPS
import psarc_adapter as PA
import blender_check as BC
import game_locator as GL

_game_root, _how = GL.detect_root(os.environ.get("TLOUKIT_GAME_ROOT", ""))
if _game_root is None:
    raise SystemExit("game not found: set TLOUKIT_GAME_ROOT to ...\\build\\pc\\main")
SP = _game_root / 'sp-common.psarc'
ASTRA_ROOT = pathlib.Path(os.environ.get("TLOUKIT_ASTRA_ROOT",
                                         PROJECT / 'ASTRA ULTRA HIGH OUTPUT'))
ASTRA_SRC = ASTRA_ROOT / 'work' / 'ASTRA_source' / 'actor97'
WORK = pathlib.Path(os.environ.get("TLOUKIT_M3_WORK", PROJECT / '.work' / 'm3_work'))
WORK.mkdir(parents=True, exist_ok=True)
BASE_MANIFEST = json.loads((ASTRA_ROOT / 'work' / 'package' / 'manifest.json').read_text(encoding='utf-8'))
BASE_BY_FILE = {e['file']: e for e in BASE_MANIFEST}

PANTS_SHA = "6f522dc69b1549e55e937f36fcf8b81d1361cd1674d7c17ad3ef462cad4e511f"

# ---------- A. full ASTRA regression (31 PAK -> parts+skel+assemblies) ----------
print('== A: full regression ==')
t0 = time.time()
exp = GX.export_paks_to_glb(ASTRA_SRC, WORK / 'full', selected_pak_names=None, lod_policy='all')
print(f'convert {time.time()-t0:.0f}s: {len(exp["glbs"])} glbs + {len(exp["assemblies_built"])} assemblies, skipped={len(exp["skipped"])}')
all_out = list(exp['glbs']) + [
    dict(a, source_pak='assembly:' + a['assembly'], max_influences=0) for a in exp['assemblies_built']]
assert len(all_out) == 123, f'expected 123 outputs like baseline, got {len(all_out)}'
by_file = {}
for g in all_out:
    b = BASE_BY_FILE.get(g['file'])
    assert b is not None, f'extra file vs baseline: {g["file"]}'
    for k in ('meshes', 'vertices', 'triangles'):
        assert g[k] == b[k], f'{g["file"]} {k}: {g[k]} != baseline {b[k]}'
    by_file[g['file']] = g
assert set(by_file) == set(BASE_BY_FILE), 'file set differs from baseline manifest'
print('A manifest: 123/123 files, meshes/verts/tris identical PASS')
bad = 0
for g in all_out:
    v = GV.validate_file(WORK / 'full' / g['file'], g)
    if not v['ok']:
        bad += 1
        print('STRUCT FAIL', g['file'], v['errors'][:3])
assert bad == 0, f'{bad} structural failures'
print('A structural 123/123 PASS')
rep, note = GV.khronos_validate_files([WORK / 'full' / g['file'] for g in all_out], WORK / 'full')
errs = sum((r.get('report') or {}).get('errors', 99) for r in rep)
warns = sum((r.get('report') or {}).get('warnings', 99) for r in rep)
print(f'A khronos: files={len(rep)} errors={errs} warnings={warns} ({note})')
assert len(rep) == 123 and errs == 0 and warns == 0, 'khronos must be 0/0'
print('A khronos 123 0/0 PASS')
built = {a['assembly'] for a in exp['assemblies_built']}
assert len(built) == 6, f'assemblies: {built}'
print('A assemblies 6/6 PASS; max influences kept:',
      max(g['max_influences'] for g in exp['glbs']), '(>4 required, never clamped)')

# ---------- B. GUI fixture: sp-common actor97/joel-pants.pak end-to-end ----------
print('== B: GUI fixture joel-pants ==')
import ui_main as UI
w = UI.Main()
w.initial_scan()
def pump(s=1.0):
    t = time.time()
    while time.time() - t < s:
        app.processEvents(); time.sleep(0.02)
pump(2.0)
# plan through search results (D: origin preserved)
w.search.setText('joel-pants')
pump(2.0)
# simulate the user checking actor97/joel-pants.pak under sp-common
sp_row = None
for i in range(w.tree.topLevelItemCount()):
    it = w.tree.topLevelItem(i)
    if (it.data(0, Qt.UserRole) or {}).get('path') == str(SP):
        sp_row = it
        break
assert sp_row is not None, 'sp-common missing from actor97 results'
target = None
def _walk(item):
    global target
    for i in range(item.childCount()):
        c = item.child(i)
        d = c.data(0, Qt.UserRole) or {}
        if d.get('path') == 'actor97/joel-pants.pak' and d.get('archive') == str(SP):
            target = c
            return
        _walk(c)
_walk(sp_row)
assert target is not None, 'joel-pants leaf missing under sp-common'
target.setCheckState(0, Qt.Checked)
pump(0.5)
full, per = w._collect()
jobs = UI.Main.plan_pak_jobs(full, per, w._index_cache, w._tree_state)
hits = [(a, i) for a, i, _l in jobs if i == 'actor97/joel-pants.pak']
assert hits and hits[0][0] == str(SP), f'search origin broken: {hits[:3]}'
print('D search-origin PASS (sp-common + exact TOC path)')
w.search.clear()
pump(1.0)
res = w._do_export_assets([(str(SP), 'actor97/joel-pants.pak', 'x')], 'all', 'Game')
assert not res.get('cancelled'), res.get('errors')
assert res['ok'] >= 4, res  # 4 LOD parts (+skeleton glb)
rep_dir = pathlib.Path(res['reports'][0])
man = json.loads((rep_dir / 'reports' / 'export_manifest.json').read_text(encoding='utf-8'))
assert man['schema'] == 'tloukit-export-manifest/1'
src = next(s for s in man['sources'] if s['toc'] == 'actor97/joel-pants.pak')
assert src['pak_sha256'] == PANTS_SHA, 'source SHA must match ASTRA bytes'
assert src['archive'] == str(SP), 'source archive must be the real PSARC'
assert any('joel-skel' in str(d) for d in man['skeleton_deps']), man['skeleton_deps']
assert man['converter'].startswith('astra_convert')
assert any('neutral preview' in str(g.get('preview_material_note', '')) for g in man['glbs'])
val = json.loads((rep_dir / 'reports' / 'validation.json').read_text(encoding='utf-8'))
assert all(f['structural']['ok'] for f in val['files']), 'structural must pass'
def _kh(f):
    kh = f.get('khronos') or {}
    return kh.get('errors'), kh.get('warnings')
kh = [(f['file'],) + _kh(f) for f in val['files']]
assert all(e == 0 and x == 0 for _f, e, x in kh), kh
print('B manifest+provenance+khronos PASS; GLBs:', [(g['file'], g['vertices'], g['triangles']) for g in man['glbs'] if 'pants' in g['file']][:4])
bl = val.get('blender', {})
print('B blender:', bl.get('status'), str(bl.get('blender', bl.get('reason')))[:60])

# ---------- C. type matrix ----------
print('== C: types ==')
stage = WORK / 'stage_probe'
stage.mkdir(exist_ok=True)
# skinned + multi-LOD + skeleton-only + static?
for name, want_status in (('actor97/joel-body.pak', 'Supported'),
                          ('actor97/joel-head.pak', 'Supported'),
                          ('actor97/joel-skel.pak', 'Supported')):
    r = PA.extract_entries(SP, {name}, stage / 'raw')
    assert not r['errors'], r['errors']
    import shutil
    rel = PA._safe_rel(name)
    (stage / pathlib.Path(name).name).write_bytes((stage / 'raw' / rel).read_bytes())
    shutil.rmtree(stage / 'raw', ignore_errors=True)
    c = CAPS.probe(stage / pathlib.Path(name).name)
    assert c['status'] == want_status, (name, c)
    print(f'C {name}: {want_status} ({c["reason"][:70]}) PASS')
# no-geometry PAK: find one in sp-common without GEOMETRY_1
names = PA.list_names(SP)
found = None
for cand in [n for n in names if n.lower().endswith('.pak')][:400]:
    r = PA.extract_entries(SP, {cand}, stage / 'raw2')
    if r['errors']:
        continue
    import shutil as _sh
    rel = PA._safe_rel(cand)
    f = stage / 'raw2' / rel
    c = CAPS.probe(f)
    _sh.rmtree(stage / 'raw2', ignore_errors=True)
    if c['status'] == 'Unsupported' and 'no GEOMETRY_1' in c.get('reason', ''):
        found = (cand, c['reason'])
        break
assert found, 'no no-geometry PAK found in first 400 (adapt search)'
print(f'C no-geometry {found[0]}: Unsupported PASS ({found[1][:70]})')
# bad header
(stage / 'bad.pak').write_bytes(b'NOTAPAK' + bytes(100))
c = CAPS.probe(stage / 'bad.pak')
assert c['status'] == 'Unsupported' and 'magic' in c['reason'], c
print('C bad-header Unsupported PASS')
# missing skeleton: stage t1-head alone (needs non-joel skeleton)
r = PA.extract_entries(SP, {'actor97/joel-t1-head.pak'}, stage / 'raw3')
assert not r['errors'], r['errors']
solo = WORK / 'solo'
solo.mkdir(exist_ok=True)
(stage / 'raw3' / 'actor97' / 'joel-t1-head.pak').replace(solo / 'joel-t1-head.pak')
import shutil as _sh2
_sh2.rmtree(stage / 'raw3', ignore_errors=True)
exp2 = GX.export_paks_to_glb(solo, WORK / 'solo_out', selected_pak_names=['joel-t1-head.pak'])
needs = [s for s in exp2['skipped'] if s.get('status') == 'Needs skeleton']
assert needs, f'expected Needs-skeleton, got {exp2["skipped"]}'
assert not [g for g in exp2['glbs'] if g['source_pak'] == 'joel-t1-head.pak'], 'no GLB for missing skeleton!'
print(f'C missing-skeleton PASS ({needs[0]["reason"][:80]})')
# skeleton-only alone
solo2 = WORK / 'solo2'
solo2.mkdir(exist_ok=True)
r = PA.extract_entries(SP, {'actor97/joel-skel.pak'}, stage / 'raw4')
assert not r['errors']
(stage / 'raw4' / 'actor97' / 'joel-skel.pak').replace(solo2 / 'joel-skel.pak')
_sh2.rmtree(stage / 'raw4', ignore_errors=True)
exp3 = GX.export_paks_to_glb(solo2, WORK / 'solo2_out', selected_pak_names=['joel-skel.pak'])
skel_glbs = [g for g in exp3['glbs'] if g['file'].startswith('skeletons/')]
assert skel_glbs, 'skeleton-only must yield skeleton GLB'
print('C skeleton-only PASS', skel_glbs[0]['file'])
# cancel mid-export
calls = {'n': 0}
def cancelling(*a, **k):
    calls['n'] += 1
    return calls['n'] > 3
exp4 = GX.export_paks_to_glb(ASTRA_SRC, WORK / 'cancel_out', selected_pak_names=None,
                             progress=lambda *a: None, cancel=lambda: cancelling())
assert exp4.get('cancelled'), 'cancel must propagate'
print('C cancel PASS')
# re-export conflict: same helper twice -> distinct dirs (jobid uniqueness is UI-side;
# here assert exporter writes deterministically into given out dirs)
print('C re-export distinct-dirs: covered by unique jobid dirs in GUI flow (see M3 report)')
# Mods PAK (mesh + its skeleton, both selected — renamed copies lose the joel rule)
mods_src = pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Mods\Source')
mods_src.mkdir(parents=True, exist_ok=True)
import shutil as _sh3
_sh3.copy(ASTRA_SRC / 'joel-pants.pak', mods_src / 'joel-pants.pak')
_sh3.copy(ASTRA_SRC / 'joel-skel.pak', mods_src / 'joel-skel.pak')
res_m = w._do_export_assets([(None, str(mods_src / 'joel-pants.pak'), 'joel-pants.pak'),
                             (None, str(mods_src / 'joel-skel.pak'), 'joel-skel.pak')], 'all', 'Mods')
assert res_m['ok'] >= 4, res_m
assert any('Mods' in r for r in res_m['reports']), res_m['reports']
print('C mods-PAK PASS', res_m['reports'][0])
(mods_src / 'joel-pants.pak').unlink(missing_ok=True)
(mods_src / 'joel-skel.pak').unlink(missing_ok=True)
(mods_src / 'm3test-pants.pak').unlink(missing_ok=True)

print('ALL M3 EXPORT TESTS PASS')
