import zipfile, pathlib, re, hashlib
ZP = pathlib.Path(r'C:\TLOUKIT\handoff\TLOUKIT_M3_GLTF_EXPORT_BUNDLE.zip')
z = zipfile.ZipFile(ZP)
print('testzip:', z.testzip())
names = z.namelist()
print('files:', len(names), 'bytes:', ZP.stat().st_size)
need = ['app/main.py', 'app/ui_main.py', 'app/jobs.py', 'app/search_index.py', 'app/extract_state.py',
        'app/tree_paths.py', 'app/glb_export.py', 'app/glb_validate.py', 'app/pak_caps.py',
        'app/blender_check.py', 'app/export_dialog.py', 'app/export_smoke.py', 'app/cache_ops.py',
        'app/settings.py', 'app/psarc_adapter.py',
        'app/vendor/astra_convert.py', 'app/vendor/dsar_low.py', 'app/vendor/validate_glb_file.cjs',
        'app/vendor/gltf-validator/index.js',
        'tests/test_m3_export.py', 'tests/test_cache_state.py', 'tests/test_export_button.py',
        'tests/blender_import_smoke.py', 'tests/test_tree_paths.py', 'tests/test_ui_repair.py',
        'BUILD_TLOUKIT.bat', 'RUN_TLOUKIT.bat', 'TLOUKIT.spec',
        'dist/TLOUKIT/TLOUKIT.exe',
        'docs/M3_GUI_EXPORT_TEST_REPORT.md', 'docs/M3_EXPORT_REPORT.md', 'docs/UI_LAYOUT_WINDOWS_VERIFICATION.md',
        'docs/ASTRA_AUDIT.md', 'docs/FORMAT_SUPPORT_MATRIX.md', 'docs/TEST_DATA_MAP.md',
        'TLOUKIT_SPEC.md', 'TLOUKIT_M3_GLTF_EXPORT_AND_CACHE_FIX.md', 'CHANGELOG.md', 'README.md',
        'research/joel_texture_validation/CHATGPT_HANDOFF.md',
        'ASTRA ULTRA HIGH OUTPUT/work/astra_convert.py',
        'handoff/M3_BUNDLE_MANIFEST.md', 'handoff/m3_main.png', 'handoff/m3_relaunch.png']
missing = [n for n in need if n not in names]
print('missing:', missing if missing else 'none')
assert not missing
ints = [n for n in names if n.startswith('dist/TLOUKIT/_internal')]
print('_internal:', len(ints), '| pyside:', sum(1 for n in ints if 'PySide6' in n),
      '| numpy:', sum(1 for n in ints if '/numpy' in n.replace('\\', '/')), '| lz4:', sum(1 for n in ints if '/lz4' in n.lower()))
bad = [n for n in names if n.lower().endswith('.psarc') or 'TLOUKIT_Data' in n or n.endswith('.pyc')
       or '__pycache__' in n or n.endswith('M3_GLTF_EXPORT_BUNDLE.zip')]
print('forbidden:', bad[:5] if bad else 'none')
assert not bad
print('secret-names:', [n for n in names if re.search(r'token|secret|password|api[_-]?key', n, re.I)] or 'none')
h = hashlib.sha256()
with open(ZP, 'rb') as f:
    for c in iter(lambda: f.read(8 * 1024 * 1024), b''):
        h.update(c)
print('sha256:', h.hexdigest())
print('M3-BUNDLE CHECKS PASS')
