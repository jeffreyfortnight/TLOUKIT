"""Windows-safe output paths. Archive spelling remains untouched in provenance."""
from pathlib import Path, PureWindowsPath
import re

RESERVED = {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}


def relative_path(name):
    if not isinstance(name,str) or not name or PureWindowsPath(name).drive:
        raise ValueError(f'Unsafe archive path: {name!r}')
    name = name.replace('\\','/')
    if name.startswith('/'):
        raise ValueError(f'Absolute archive path: {name!r}')
    parts = name.split('/')
    for p in parts:
        if (not p or p in ('.','..') or p.endswith((' ','.')) or
                re.search(r'[\x00-\x1f<>:"|?*]',p) or p.split('.')[0].upper() in RESERVED):
            raise ValueError(f'Unsafe Windows path component: {p!r}')
    return Path(*parts)


def destination(root, name):
    root = Path(root).resolve()
    dest = root/relative_path(name)
    if not dest.resolve().is_relative_to(root):
        raise ValueError(f'Output escapes root through link/junction: {name}')
    return dest
