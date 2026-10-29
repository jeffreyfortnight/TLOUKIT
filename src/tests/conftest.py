"""Portable test collection. Historical live-game scripts are opt-in, never PASS by default."""
import os,sys
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
# These files execute against C:\Games and mutate C:\TLOUKIT at import time.
# Preserve them as historical integration scripts; run explicitly on that host.
collect_ignore=['test_app.py','test_cache_state.py','test_export_button.py','test_m3_export.py','test_ui_repair.py']
