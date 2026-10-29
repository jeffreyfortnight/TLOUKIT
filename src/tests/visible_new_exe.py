import pathlib, subprocess, time, json
EXE = r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT.exe'
H = pathlib.Path(r'C:\TLOUKIT\handoff')
SP = r'C:\Games\The Last of Us - Part II Remastered\build\pc\main\sp-common.psarc'

# pass 1: build content index in new EXE (visible), screenshot mid-indexing
p = subprocess.Popen([EXE, '--smoke-quit', '50'])
time.sleep(30)
assert p.poll() is None, 'new EXE died during index build'
from PIL import ImageGrab
ImageGrab.grab().save(H / 'new_indexing.png')
print('indexing screenshot ok')
rc = p.wait(timeout=120)
assert rc == 0, rc
print('pass1 exit 0 (index built)')

# seed search + expansion for pass 2
st = pathlib.Path(r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT_Data\Settings\settings.json')
cfg = json.loads(st.read_text(encoding='utf-8'))
cfg['search_query'] = 'actor97'
cfg['expanded'] = [SP]
cfg['expanded_paths'] = [SP + '\nactor97']
st.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding='utf-8')
p2 = subprocess.Popen([EXE, '--smoke-quit', '25'])
time.sleep(18)
assert p2.poll() is None, 'new EXE died on actor97 view'
ImageGrab.grab().save(H / 'new_actor97.png')
print('actor97 screenshot ok')
assert p2.wait(timeout=120) == 0
cfg2 = json.loads(st.read_text(encoding='utf-8'))
assert cfg2.get('search_query') == 'actor97', 'search query not persisted by new EXE'
print('pass2 exit 0, search persisted')

# pass 3: 125% scaling
import os
env = dict(os.environ, QT_SCALE_FACTOR='1.25')
p3 = subprocess.Popen([EXE, '--smoke-quit', '12'], env=env)
time.sleep(9)
assert p3.poll() is None, 'new EXE died at 125%'
ImageGrab.grab().save(H / 'new_scaling125.png')
print('125% screenshot ok')
assert p3.wait(timeout=120) == 0
print('VISIBLE-EXE CHECKS PASS')
