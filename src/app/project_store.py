"""Projects: one folder per mod idea.

Layout on disk (under ``TLOUKIT_Data/Projects``)::

    <Project>/
        project.json      what it is: character, outfit, exports, timestamps
        source/           the Characters export (GLB, .blend, textures)
        blender/          what the Bridge add-on exports back (selection.glb)
        textures/         PNGs used by texture edits
        build/            finished .psarc files

Nothing here invents data: the manifest is written by the app, the folders are
plain directories, and a project is recognised by the presence of
``project.json`` — so a project can be copied, zipped or moved by hand.
"""
import json
import os
import pathlib
import re
import tempfile
import time

SCHEMA = "tloukit-project/1"
FOLDERS = ("source", "blender", "textures", "build")
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def root(paths):
    """<data>/Projects; falls back next to Mods/Source for hand-built setups."""
    value = (paths or {}).get("projects")
    if value:
        return pathlib.Path(value)
    source = (paths or {}).get("mods_source")
    base = pathlib.Path(source).parent if source else pathlib.Path(".")
    return base / "Projects"


def slug(name):
    """A folder-safe name; Windows forbids <>:"/\\|?* and trailing dots."""
    text = _BAD.sub("_", str(name or "")).strip(" .")
    return text[:80] or "Project"


def folders(folder):
    folder = pathlib.Path(folder)
    return {name: folder / name for name in FOLDERS}


def ensure(folder):
    folder = pathlib.Path(folder)
    for path in folders(folder).values():
        path.mkdir(parents=True, exist_ok=True)
    return folder


def load(folder):
    """Read a manifest; None when absent.

    A corrupt manifest is never silently discarded: it is copied to
    ``corrupt-project-<stamp>.json`` first (same trick as settings), so the
    export history survives even when a fresh manifest replaces the broken one.
    """
    path = pathlib.Path(folder) / "project.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("not a %s manifest" % SCHEMA)
    except (OSError, ValueError):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        try:
            (pathlib.Path(folder) / ("corrupt-project-%s.json" % stamp)).write_bytes(
                path.read_bytes())
        except OSError:
            pass
        return None
    return data


def save(folder, data):
    """Atomic write: a half-written manifest never replaces a good one."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    data = dict(data or {})
    data.setdefault("schema", SCHEMA)
    data["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    path = folder / "project.json"
    fd, tmp_name = tempfile.mkstemp(prefix="project.", suffix=".tmp", dir=str(folder))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, indent=1, ensure_ascii=False)
            stream.write("\n")
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return path


def create(paths, name, **meta):
    """Create (or reopen) a project by name and return its folder."""
    folder = ensure(root(paths) / slug(name))
    data = load(folder) or {
        "schema": SCHEMA,
        "name": folder.name,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "exports": [],
    }
    for key, value in meta.items():
        if value not in (None, ""):
            data[key] = value
    save(folder, data)
    return folder


def list_projects(paths):
    """Newest first; only folders that actually carry a manifest."""
    base = root(paths)
    out = []
    if not base.is_dir():
        return out
    for child in base.iterdir():
        if not child.is_dir():
            continue
        data = load(child)
        if data is None:
            continue
        try:
            mtime = child.stat().st_mtime
        except OSError:
            mtime = 0
        out.append({"path": child, "data": data, "mtime": mtime})
    return sorted(out, key=lambda item: item["mtime"], reverse=True)


def register_export(folder, export_dir, recipe="", character="", outfit=""):
    """Remember which Characters export belongs to this project."""
    folder = pathlib.Path(folder)
    data = load(folder) or {"schema": SCHEMA, "name": folder.name,
                            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            "exports": []}
    entry = {"dir": str(export_dir), "recipe": recipe,
             "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    exports = [e for e in data.get("exports") or []
               if str(e.get("dir")) != entry["dir"]]
    exports.insert(0, entry)
    data["exports"] = exports[:20]
    if character:
        data["character"] = character
    if outfit:
        data["outfit"] = outfit
    save(folder, data)
    return data


def newest_export(folder):
    data = load(folder) or {}
    for entry in data.get("exports") or []:
        path = pathlib.Path(str(entry.get("dir") or ""))
        if path.is_dir():
            return path
    return None


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        # a build may delete the file between glob() and stat(); treat it as
        # oldest instead of crashing the panel listing
        return 0.0


def scans(folder):
    """Files the import/export panels list, grouped by purpose."""
    folder = pathlib.Path(folder)
    dirs = folders(folder)
    imports = sorted(
        [p for p in dirs["blender"].glob("*") if p.suffix.lower() in (".glb", ".tloumesh")],
        key=_mtime, reverse=True) if dirs["blender"].is_dir() else []
    textures = sorted(
        [p for p in dirs["textures"].glob("*") if p.suffix.lower() in (".png", ".tga", ".jpg")],
        key=_mtime, reverse=True) if dirs["textures"].is_dir() else []
    builds = sorted(
        [p for p in dirs["build"].glob("*.psarc*")],
        key=_mtime, reverse=True) if dirs["build"].is_dir() else []
    return {"imports": imports, "textures": textures, "builds": builds}


def project_of(path, paths):
    """The project folder that contains `path`, or None."""
    try:
        path = pathlib.Path(path).resolve()
    except OSError:
        return None
    base = root(paths).resolve()
    for parent in [path] + list(path.parents):
        if parent == base:
            break
        if (parent / "project.json").is_file():
            return parent
    return None
