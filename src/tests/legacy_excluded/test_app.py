import pathlib, sys
sys.path.insert(0, r'C:\TLOUKIT\app')
import game_locator as GL
# mods exclusion unit (no game needed)
assert GL.is_mods_path(pathlib.Path(r'C:\g\Mods\a.psarc'))
assert GL.is_mods_path(pathlib.Path(r'c:\G\MODS\x\y.PSARC'))
assert not GL.is_mods_path(pathlib.Path(r'C:\Games\X\build\pc\main\sp-common.psarc'))
print('mods-exclusion PASS')
# scan real root
root, how = GL.detect_root("")
print('detect:', root, how)
g, m = GL.scan_psarcs(root)
print(f'scan game={len(g)} mods_excluded={len(m)}')
assert len(g) >= 40, f'expected >=40, got {len(g)}'
assert all(not GL.is_mods_path(pathlib.Path(e["path"])) for e in g)
print('scan PASS')
# pak inventory
import pak_adapter as PKA
inv = PKA.inventory(pathlib.Path(r'C:\TLOUKIT\ASTRA ULTRA HIGH OUTPUT\work\ASTRA_source\actor97\joel-pants.pak'))
print('pak inv:', inv['submeshes'], inv['lod0'], inv['vram_desc'])
assert inv['submeshes'] == 4 and inv['lod0'] == 1
print('pak PASS')
# output atomic
import output_layout as OL, tempfile
d = OL.job_dir(pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Output'), 'test-arch', 'abc123')
OL.write_reports(d, {"a": 1}, {"status": "Success", "errors": []}, ["l1"])
assert (d/'reports'/'manifest.json').exists()
print('output PASS')
print('ALL APP TESTS PASS')
