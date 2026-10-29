import zipfile, pathlib, re, hashlib
ZP = pathlib.Path(r'C:\TLOUKIT\handoff\TLOUKIT_UI_LAYOUT_VERIFIED.zip')
z = zipfile.ZipFile(ZP)
print('testzip:', z.testzip())
names = z.namelist()
print('files:', len(names), 'bytes:', ZP.stat().st_size)
need = ['app/main.py', 'app/ui_main.py', 'app/jobs.py', 'app/search_index.py', 'app/extract_state.py',
        'app/tree_paths.py', 'app/psarc_adapter.py', 'app/game_locator.py', 'app/settings.py', 'app/output_layout.py',
        'app/vendor/dsar_low.py', 'app/vendor/psarc_low.py', 'app/vendor/pak_low.py', 'app/vendor/pak_geo_low.py',
        'tests/test_tree_paths.py', 'tests/test_ui_repair.py', 'tests/test_app.py', 'tests/smoke_psarc.py',
        'tests/real_exe_check.py', 'tests/visible_new_exe.py',
        'BUILD_TLOUKIT.bat', 'RUN_TLOUKIT.bat', 'TLOUKIT.spec',
        'dist/TLOUKIT/TLOUKIT.exe',
        'docs/UI_LAYOUT_WINDOWS_VERIFICATION.md', 'docs/UI_LAYOUT_REFINEMENT.md', 'docs/UI_REPAIR_REPORT.md',
        'docs/ASTRA_AUDIT.md', 'docs/FORMAT_SUPPORT_MATRIX.md', 'docs/TEST_DATA_MAP.md', 'docs/MILESTONES.md',
        'TLOUKIT_SPEC.md', 'OPENCODE_UI_LAYOUT_INTEGRATION.md', 'PATCH_SCOPE.md', 'CHANGELOG.md', 'README.md',
        'patches/TLOUKIT_UI_LAYOUT_SOURCE.diff',
        'research/joel_texture_validation/CHATGPT_HANDOFF.md',
        'research/joel_texture_validation/RECONCILIATION.md',
        'research/joel_texture_validation/VALIDATION_RESULTS.json',
        'ASTRA ULTRA HIGH OUTPUT/work/astra_convert.py',
        'ASTRA ULTRA HIGH OUTPUT/work/package/manifest.json',
        'handoff/UI_VERIFIED_MANIFEST.md', 'handoff/new_actor97.png', 'handoff/new_scaling125.png', 'handoff/new_indexing.png']
missing = [n for n in need if n not in names]
print('missing:', missing if missing else 'none')
assert not missing
pops = [n for n in names if 'ui_main' in n or 'tree_paths' in n]
print('ui/tree entries:', pops)
ints = [n for n in names if n.startswith('dist/TLOUKIT/_internal')]
print('_internal:', len(ints), '| pyside:', sum(1 for n in ints if 'PySide6' in n), '| lz4:', sum(1 for n in ints if '/lz4' in n.lower()))
bad = [n for n in names if n.lower().endswith('.psarc') or 'TLOUKIT_Data' in n or n.endswith('.pyc') or '__pycache__' in n or n.endswith('VERIFIED.zip')]
print('forbidden:', bad[:5] if bad else 'none')
assert not bad
print('secret-names:', [n for n in names if re.search(r'token|secret|password|api[_-]?key', n, re.I)] or 'none')
h = hashlib.sha256()
with open(ZP, 'rb') as f:
    for c in iter(lambda: f.read(8 * 1024 * 1024), b''):
        h.update(c)
print('sha256:', h.hexdigest())
print('VERIFIED-BUNDLE CHECKS PASS')
