"""Portable test collection. Historical live-game scripts are opt-in, never PASS by default."""
import os,sys
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
# 2026-11-01 (audit): the five historical integration scripts moved to
# legacy_excluded/ (see its README). They execute against C:\Games and mutate
# C:\TLOUKIT at import time, so they must never be collected silently again —
# the old collect_ignore-by-name left regressions in those zones invisible.
collect_ignore=['legacy_excluded']
