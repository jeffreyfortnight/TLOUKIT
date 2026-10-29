import pathlib, subprocess, time, sys, json
EXE = r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT.exe'
SHOT = pathlib.Path(r'C:\TLOUKIT\handoff\smoke_main.png')
SHOT.parent.mkdir(parents=True, exist_ok=True)

# launch 1: graceful self-close after 14 s (saves settings via closeEvent)
p = subprocess.Popen([EXE, '--smoke-quit', '14'])
time.sleep(6)
alive = p.poll() is None
print('launch1 alive at 6s:', alive)
assert alive, 'EXE exited early/crashed on visible launch'
from PIL import ImageGrab
img = ImageGrab.grab()
img.save(SHOT)
print('screenshot:', SHOT, img.size)
rc = p.wait(timeout=60)
print('launch1 exit code:', rc)
assert rc == 0, f'bad exit {rc}'

st = pathlib.Path(r'C:\TLOUKIT\dist\TLOUKIT\TLOUKIT_Data\Settings\settings.json')
assert st.exists(), 'settings.json not written by real EXE run'
cfg = json.loads(st.read_text(encoding='utf-8'))
print('settings keys:', sorted(cfg.keys()))
for k in ('language', 'mode', 'game_root', 'window'):
    assert k in cfg, f'settings missing {k}'

# launch 2: settings restored + window again, screenshot, graceful close
p2 = subprocess.Popen([EXE, '--smoke-quit', '10'])
time.sleep(6)
alive2 = p2.poll() is None
print('launch2 alive at 6s:', alive2)
assert alive2, 'second launch crashed'
img2 = ImageGrab.grab()
img2.save(pathlib.Path(r'C:\TLOUKIT\handoff\smoke_main2.png'))
print('screenshot2 ok', img2.size)
rc2 = p2.wait(timeout=60)
print('launch2 exit code:', rc2)
assert rc2 == 0
print('REAL-EXE CHECKS PASS')
