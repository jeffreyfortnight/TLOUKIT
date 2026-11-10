"""Portable test collection. Historical live-game scripts were removed 10.11."""
import os,sys
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
# 2026-11-10: legacy_excluded/ (five historical integration scripts pinned to
# C:\Games and to a 2026-10 build) was deleted by the confirmed cleanup. Those
# zones still have no coverage; the fact is recorded in CHANGELOG.
