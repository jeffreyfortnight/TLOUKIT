"""GameLocator: best-effort Steam/Epic/manual roots, version probe, PSARC scan excluding mods.
Never scans whole disk without consent. Never writes into game dir.
"""
import hashlib
import pathlib

def _candidate_roots():
    """Standard install locations only; no machine-specific paths.

    2026-11-01 (audit): the list used to lead with this dev machine's install
    (`C:\\Games\\...`), which leaked the machine layout into the shipped app
    against the no-hardcoded-paths rule. Standard Steam/Epic layouts stay as
    heuristics; everything else is found via the settings hint (detect_root).
    Candidates must point AT the psarc directory — the Steam base folder alone
    never matches glob("*.psarc"), so the build/pc/main path is listed
    explicitly for each store layout.
    """
    steam = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\common")
    epic = pathlib.Path(r"C:\Program Files\Epic Games")
    game = "The Last of Us Part II"
    roots = [
        steam / game / "build" / "pc" / "main",
        steam / game,
        epic / "TheLastofUsPartII" / "build" / "pc" / "main",
        epic / "TheLastofUsPartII",
    ]
    # Steam libraries outside C:\Program Files (x86): read libraryfolders.vdf
    # instead of scanning the disk.
    try:
        vdf = pathlib.Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
        if vdf.is_file():
            for line in vdf.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line.startswith('"path"'):
                    lib = line.split('"')[-2].replace("\\\\", "\\")
                    roots.append(pathlib.Path(lib) / "steamapps" / "common" / game / "build" / "pc" / "main")
                    roots.append(pathlib.Path(lib) / "steamapps" / "common" / game)
    except OSError:
        pass
    return roots


CANDIDATE_ROOTS = _candidate_roots()


def detect_root(hint: str = "") -> tuple:
    """Returns (root: Path|None, how: str). hint wins if it contains a psarc."""
    if hint:
        p = pathlib.Path(hint)
        if p.is_file() and p.suffix.lower() == ".psarc":
            return p.parent, "hint-file"
        if p.is_dir():
            if next(p.glob("*.psarc"), None):
                return p, "hint-dir"
            # allow build/pc/main style: check children
            for sub in ("build/pc/main", "main"):
                c = p / sub
                if c.is_dir() and list(c.glob("*.psarc")):
                    return c, "hint-sub"
            return p, "hint-dir-empty"
    for c in CANDIDATE_ROOTS:
        if c.is_dir() and list(c.glob("*.psarc")):
            return c, "auto"
    # Steam library fallback: check parent of candidates? (no wide scan)
    return None, "not-found"

def version_info(root: pathlib.Path) -> dict:
    """Best-effort, never invented. Checks exe/version resource/mtime."""
    info = {"version": "unknown", "method": "none", "source": ""}
    if root is None:
        return info
    # look for exe near root
    cands = list(root.glob("*.exe")) + list(root.parent.glob("*.exe")) + list((root.parent.parent).glob("*.exe"))
    for exe in cands[:5]:
        try:
            st = exe.stat()
            info = {"version": "unknown",
                    "method": f"exe-present size={st.st_size} mtime={int(st.st_mtime)}",
                    "source": str(exe)}
            break
        except Exception:
            continue
    return info

def is_mods_path(p: pathlib.Path) -> bool:
    return any(part.lower() == "mods" for part in p.parts)

def scan_psarcs(root: pathlib.Path, cancel=None) -> tuple:
    """Recursive PSARC list under root, excluding any path with 'mods' component.
    Returns (game_list, mods_list). Each entry: {path, bytes, mtime}."""
    game, mods = [], []
    if root is None or not root.is_dir():
        return game, mods
    for f in root.rglob("*.psarc"):
        if cancel and cancel():break
        try:
            st = f.stat()
        except Exception:
            continue
        e = {"path": str(f), "bytes": st.st_size, "mtime": int(st.st_mtime)}
        (mods if is_mods_path(f) else game).append(e)
    # also loose .pak under Mods source is handled by Mods mode separately
    return game, mods

def stable_id(path: str, size: int, mtime: int) -> str:
    h = hashlib.sha256(f"{path}|{size}|{mtime}".encode("utf-8", "replace")).hexdigest()
    return h[:12]
