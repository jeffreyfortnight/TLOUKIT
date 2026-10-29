import zipfile, pathlib
ZP = pathlib.Path(r'C:\TLOUKIT\handoff\TLOUKIT_REVIEW_BUNDLE.zip')
z = zipfile.ZipFile(ZP)
print('testzip:', z.testzip())
names = z.namelist()
print('files:', len(names))
for need in ['app/main.py', 'app/ui_main.py', 'app/psarc_adapter.py', 'app/game_locator.py', 'app/settings.py',
             'app/vendor/dsar_low.py', 'app/vendor/psarc_low.py', 'app/vendor/pak_low.py',
             'BUILD_TLOUKIT.bat', 'RUN_TLOUKIT.bat', 'TLOUKIT.spec',
             'dist/TLOUKIT/TLOUKIT.exe', 'docs/ASTRA_AUDIT.md', 'docs/FORMAT_SUPPORT_MATRIX.md',
             'docs/TEST_DATA_MAP.md', 'TLOUKIT_SPEC.md',
             'research/joel_texture_validation/CHATGPT_HANDOFF.md',
             'research/joel_texture_validation/RECONCILIATION.md',
             'ASTRA ULTRA HIGH OUTPUT/work/astra_convert.py',
             'ASTRA ULTRA HIGH OUTPUT/work/package/manifest.json']:
    print(('OK  ' if need in names else 'MISS'), need)
# runtime check: _internal has PySide6 + lz4?
ints = [n for n in names if n.startswith('dist/TLOUKIT/_internal')]
print('_internal files:', len(ints))
print('pyside sample:', [n for n in ints if 'PySide6' in n][:3])
print('lz4 sample:', [n for n in ints if 'lz4' in n.lower()][:3])
# forbidden: game psarc? vr?
bad = [n for n in names if n.lower().endswith('.psarc') or 'TLOUKIT_Data' in n or n.endswith('.pyc') or '__pycache__' in n]
print('forbidden present:', bad[:10] if bad else 'none')
# secrets scan (names + small text files)
import re
hits = []
for n in names:
    if re.search(r'token|secret|password|api[_-]?key', n, re.I):
        hits.append(n)
print('secret-name hits:', hits if hits else 'none')
# check zip contains itself?
print('self-included:', sum(1 for n in names if n.endswith('TLOUKIT_REVIEW_BUNDLE.zip')))
