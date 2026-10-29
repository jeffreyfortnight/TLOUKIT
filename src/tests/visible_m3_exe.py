import pathlib, subprocess, time, json
EXE = r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT.exe'
H = pathlib.Path(r'C:\TLOUKIT\handoff')
p = subprocess.Popen([EXE, '--smoke-quit', '45'])
time.sleep(28)
assert p.poll() is None, 'new M3 EXE died'
from PIL import ImageGrab
ImageGrab.grab().save(H / 'm3_main.png')
print('m3 screenshot ok')
assert p.wait(timeout=120) == 0, 'bad exit'
st = pathlib.Path(r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT_Data\Settings\settings.json')
cfg = json.loads(st.read_text(encoding='utf-8'))
print('settings keys ok:', 'header' in cfg and 'checked_archives' in cfg)
p2 = subprocess.Popen([EXE, '--smoke-quit', '12'])
time.sleep(8)
assert p2.poll() is None, 'relaunch died'
ImageGrab.grab().save(H / 'm3_relaunch.png')
assert p2.wait(timeout=120) == 0
print('VISIBLE M3 CHECKS PASS')
