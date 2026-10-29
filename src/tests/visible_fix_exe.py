import pathlib, subprocess, time, json
EXE = r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT.exe'
H = pathlib.Path(r'C:\TLOUKIT\handoff')
p = subprocess.Popen([EXE, '--smoke-quit', '40'])
time.sleep(25)
assert p.poll() is None, 'new FIX EXE died'
from PIL import ImageGrab
ImageGrab.grab().save(H / 'fix_main.png')
print('fix screenshot ok')
assert p.wait(timeout=120) == 0, 'bad exit'
st = pathlib.Path(r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT_Data\Settings\settings.json')
cfg = json.loads(st.read_text(encoding='utf-8'))
assert 'header' in cfg and 'checked_archives' in cfg
print('settings roundtrip ok:', sorted(cfg.keys())[:8])
p2 = subprocess.Popen([EXE, '--smoke-quit', '10'])
time.sleep(7)
assert p2.poll() is None, 'relaunch died'
assert p2.wait(timeout=120) == 0
print('VISIBLE FIX CHECKS PASS')
