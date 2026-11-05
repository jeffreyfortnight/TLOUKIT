"""Cache maintenance with containment guards.
Only children of Cache/ and Temp/ may be removed. Settings, State, Output,
Mods, Logs, game and ASTRA locations can never be deleted through this module.
Symlinks/junctions pointing outside are never followed.
"""
import os
import pathlib
import shutil

FORBIDDEN_NAMES = {"Settings", "State", "Output", "Mods", "Logs"}

def _resolve(p: pathlib.Path) -> pathlib.Path:
    try:
        return p.resolve()
    except Exception:
        return p.absolute()

def _check_inside_data_root(target: pathlib.Path, data_root: pathlib.Path, what: str) -> pathlib.Path:
    t = _resolve(target)
    root = _resolve(data_root)
    if t == root or root not in t.parents:
        raise RuntimeError(f"Refusing unsafe cleanup path for {what}: {target}")
    return t

def remove_children_only(target: pathlib.Path, data_root: pathlib.Path, what: str) -> dict:
    """Delete children of target (files, dirs; symlinks unlinked, never followed).
    Returns {"removed_files": n, "removed_dirs": m, "bytes": b}."""
    t = _check_inside_data_root(target, data_root, what)
    relative = t.relative_to(_resolve(data_root))
    if not relative.parts or relative.parts[0].casefold() not in ('cache','temp'):
        raise RuntimeError(f'Refusing to clear outside Cache/Temp: {target}')
    if t.name in FORBIDDEN_NAMES:
        raise RuntimeError(f"Refusing to clear protected directory: {target}")
    if any(part in FORBIDDEN_NAMES for part in t.parts[len(_resolve(data_root).parts):]):
        raise RuntimeError(f"Refusing to clear inside protected tree: {target}")
    if not t.exists():
        t.mkdir(parents=True, exist_ok=True)
        return {"removed_files": 0, "removed_dirs": 0, "bytes": 0}
    files = dirs = 0
    freed = 0
    errors = []
    for child in sorted(t.iterdir()):
        try:
            # Junctions (Windows reparse points) report is_symlink()==False on
            # CPython, so they must be detected before is_dir(): rmtree would
            # otherwise empty the junction's TARGET. A junction inside Cache/
            # Temp is always unlinked as a link, never traversed (shutil.rmtree
            # in Python 3.8+ also refuses to recurse into junctions).
            if child.is_symlink() or os.path.isjunction(child):
                child.unlink()
                files += 1
            elif child.is_dir():
                freed += sum(f.stat().st_size for f in child.rglob("*") if f.is_file() and not f.is_symlink())
                shutil.rmtree(child, ignore_errors=False)
                dirs += 1
            else:
                try:
                    freed += child.stat().st_size
                except OSError:
                    pass
                child.unlink(missing_ok=True)
                files += 1
        except OSError as ex:
            # 2026-11-05 (review): one locked file used to abort the whole
            # clear; keep clearing the siblings and report what stayed
            errors.append(f"{child.name}: {ex}")
    return {"removed_files": files, "removed_dirs": dirs, "bytes": freed,
            "errors": errors}

def dir_size(p: pathlib.Path) -> int:
    try:
        return sum(f.stat().st_size for f in pathlib.Path(p).rglob("*") if f.is_file())
    except Exception:
        return 0
