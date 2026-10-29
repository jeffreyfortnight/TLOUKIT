import zipfile, pathlib, re, hashlib
ZP = pathlib.Path(r'C:\TLOUKIT\handoff\TLOUKIT_M3_EXPORT_FIX_VERIFIED.zip')
z = zipfile.ZipFile(ZP)
print('testzip:', z.testzip())
names = z.namelist()
print('files:', len(names), 'bytes:', ZP.stat().st_size)
need = ['app/skeleton_candidates.py', 'app/ui_main.py', 'app/glb_export.py',
        'tests/test_ellie_export_regression.py', 'tests/test_skeleton_candidates.py',
        'tests/test_export_dispatch_regression.py', 'tests/visible_ellie_scenario.py',
        'tests/fixtures/ellie_actor97/ellie-body.pak',
        'tests/fixtures/ellie_actor97/ellie-backpack.pak',
        'docs/M3_EXPORT_FAILURE_ANALYSIS.md',
        'reference/common--ead42ce58445/reports/manifest.json',
        'dist/TLOUKIT/TLOUKIT.exe',
        'handoff/M3_FIX_BUNDLE_MANIFEST.md', 'handoff/ellie_finish_s1.png',
        'handoff/export_failure_7.png', 'handoff/fix_main.png']
missing = [n for n in need if n not in names]
print('missing:', missing if missing else 'none')
assert not missing
f = z.read('tests/fixtures/ellie_actor97/ellie-body.pak')
print('fixture bytes:', len(f), 'sha16:', hashlib.sha256(f).hexdigest()[:16])
assert hashlib.sha256(f).hexdigest().startswith('5de351d97a0e5483')
bad = [n for n in names if n.lower().endswith('.psarc') or 'TLOUKIT_Data' in n or n.endswith('.pyc')
       or '__pycache__' in n or n.endswith('FIX_VERIFIED.zip')]
print('forbidden:', bad[:5] if bad else 'none')
assert not bad
h = hashlib.sha256()
with open(ZP, 'rb') as fh:
    for c in iter(lambda: fh.read(8 * 1024 * 1024), b''):
        h.update(c)
print('sha256:', h.hexdigest())
print('FIX-BUNDLE CHECKS PASS')
