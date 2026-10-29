import pathlib, sys
sys.path.insert(0, r'C:\TLOUKIT\app')
import psarc_adapter as PA
# 1. shaders TOC
print('shaders names:', len(PA.list_names(pathlib.Path(r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\shaders.psarc'))))
# 2. sp-common manifest contains actor97?
names=PA.list_names(pathlib.Path(r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\sp-common.psarc'))
joel=[n for n in names if 'joel' in n.lower()]
print('sp-common total', len(names), 'joel hits', len(joel))
print(joel[:10])
# 3. single-file extract joel-pants to temp
out=pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Temp\smoke\raw')
res=PA.extract_entries(pathlib.Path(r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\sp-common.psarc'), {'actor97/joel-pants.pak'}, out)
print('single extract:', res)
import hashlib
f=out/'actor97'/'joel-pants.pak'
print('exists', f.exists(), 'size', f.stat().st_size if f.exists() else 0)
print('sha16', hashlib.sha256(f.read_bytes()).hexdigest()[:16] if f.exists() else '')
# expected from Joel validation: 1692720 bytes, sha starts 6f522dc6
# 4. full shaders extract to temp
out2=pathlib.Path(r'C:\TLOUKIT\TLOUKIT_Data\Temp\smoke_shaders\raw')
res2=PA.extract_entries(pathlib.Path(r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\shaders.psarc'), None, out2)
print('shaders full:', {k:v for k,v in res2.items() if k!='errors'}, 'errs', len(res2['errors']))
