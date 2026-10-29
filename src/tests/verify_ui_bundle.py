import zipfile, pathlib, re
ZP = pathlib.Path(r'C:\TLOUKIT\handoff\TLOUKIT_UI_REPAIR_BUNDLE.zip')
z = zipfile.ZipFile(ZP)
print('testzip:', z.testzip())
names = z.namelist()
print('files:', len(names), 'bytes:', ZP.stat().st_size)
for need in ['app/main.py', 'app/ui_main.py', 'app/jobs.py', 'app/search_index.py', 'app/extract_state.py',
             'app/psarc_adapter.py', 'app/game_locator.py', 'app/settings.py', 'app/output_layout.py',
             'app/vendor/dsar_low.py', 'app/vendor/psarc_low.py', 'app/vendor/pak_low.py', 'app/vendor/pak_geo_low.py',
             'tests/test_ui_repair.py', 'tests/test_app.py', 'tests/smoke_psarc.py', 'tests/real_exe_check.py',
             'BUILD_TLOUKIT.bat', 'RUN_TLOUKIT.bat', 'TLOUKIT.spec',
             'dist/TLOUKIT/TLOUKIT.exe', 'docs/UI_REPAIR_REPORT.md', 'docs/ASTRA_AUDIT.md',
             'docs/FORMAT_SUPPORT_MATRIX.md', 'docs/TEST_DATA_MAP.md', 'docs/MILESTONES.md',
             'TLOUKIT_SPEC.md', 'CHANGELOG.md',
             'research/joel_texture_validation/CHATGPT_HANDOFF.md',
             'research/joel_texture_validation/RECONCILIATION.md',
             'ASTRA ULTRA HIGH OUTPUT/work/astra_convert.py',
             'ASTRA ULTRA HIGH OUTPUT/work/package/manifest.json',
             'handoff/UI_BUNDLE_MANIFEST.md', 'handoff/smoke_main.png']:
    print(('OK  ' if need in names else 'MISS'), need)
ints = [n for n in names if n.startswith('dist/TLOUKIT/_internal')]
print('_internal:', len(ints), '| pyside:', sum(1 for n in ints if 'PySide6' in n), '| lz4:', sum(1 for n in ints if '/lz4' in n.lower()))
bad = [n for n in names if n.lower().endswith('.psarc') or 'TLOUKIT_Data' in n or n.endswith('.pyc') or '__pycache__' in n or n.endswith('UI_REPAIR_BUNDLE.zip')]
print('forbidden:', bad[:5] if bad else 'none')
print('secret-names:', [n for n in names if re.search(r'token|secret|password|api[_-]?key', n, re.I)] or 'none')
import hashlib
h = hashlib.sha256()
with open(ZP, 'rb') as f:
    for c in iter(lambda: f.read(8 * 1024 * 1024), b''):
        h.update(c)
print('sha256:', h.hexdigest())
