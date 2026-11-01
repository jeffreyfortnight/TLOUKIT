"""Rebuild the texture catalogue from the currently installed game.

Why: the live catalogue still points at an install that no longer exists
(``C:\\Games\\The Last of Us - Part II Remastered``). Those rows are skipped at
read time, but they are dead weight and they make "what does the game actually
ship" unanswerable.

This tool builds a NEW database file and never touches the live one, so it can
run while the program (or an audit) is open. Swap the file in when the program
is closed.

    python tools/rebuild_texture_catalog.py \
        --out ..\\TLOUKIT_Data\\State\\textures_v2.sqlite

It indexes every ``*.psarc`` of the game (all PAKs inside), plus the mods in
``TLOUKIT_Data/Mods/Source`` and ``data/mod``. Game and mod sources are kept
apart by their path (``origin_of_path``), which is what the export uses to
decide "game textures for a game export, mod textures for a mod export".
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))

import game_locator                     # noqa: E402
from texture_catalog import Catalog, index_paths, origin_of_path  # noqa: E402


def game_archives(root: Path):
    # detect_root() returns build/pc/main itself; --game-root may be the game
    # folder. Accept both.
    main = root if root.name == "main" and root.is_dir() else root / "build" / "pc" / "main"
    return sorted(main.glob("*.psarc"))


def mod_archives(root: Path):
    out = []
    for folder in (root / "TLOUKIT_Data" / "Mods" / "Source", root / "data" / "mod"):
        if folder.is_dir():
            out += sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".psarc", ".pak"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="new database file (never the live one)")
    ap.add_argument("--game-root", default="")
    ap.add_argument("--no-mods", action="store_true")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    detected = game_locator.detect_root()
    root = Path(args.game_root) if args.game_root else Path(detected[0] if isinstance(detected, tuple) else detected)
    if not root:
        raise SystemExit("game root not found; pass --game-root")
    root = Path(root)
    out = Path(args.out).resolve()
    if out.exists():
        raise SystemExit(f"{out} already exists; pick another name or delete it first")

    archives = game_archives(root)
    project_root = Path(__file__).resolve().parents[2]
    mods = [] if args.no_mods else mod_archives(project_root)
    print(f"game: {root}")
    print(f"  {len(archives)} PSARC")
    print(f"mods: {len(mods)} archive(s)")
    if not archives:
        raise SystemExit("no PSARC found under build/pc/main")

    started = time.time()
    result = index_paths(out, [str(p) for p in archives] + [str(p) for p in mods],
                         progress=lambda i, n, label: print(f"  {i}/{n} {label}", flush=True)
                         if i % 500 == 0 else None)
    print(f"index_paths: {result['status']} ok={result['ok']} errors={len(result['errors'])} "
          f"in {(time.time()-started)/60:.1f} min")
    for e in result["errors"][:10]:
        print("  ERROR", e)

    cat = Catalog(out)
    try:
        sources = cat.db.execute("SELECT path, inner_path FROM sources WHERE kind='archive'").fetchall()
        origins = collections.Counter(origin_of_path(r["path"]) for r in sources)
        dead = [r["path"] for r in sources if "\\Games\\" in r["path"] or "/Games/" in r["path"]]
        stats = dict(
            sources=len(sources), origins=dict(origins),
            textures=cat.db.execute("SELECT count(*) FROM textures").fetchone()[0],
            bindings=cat.db.execute("SELECT count(*) FROM bindings").fetchone()[0],
            dead_install_rows=len(dead),
            max_size_by_origin={},
            errors=result["errors"][:20])
        for origin, like in (("game", "%build\\pc\\main\\%"), ("mod", "%Mods\\Source\\%")):
            row = cat.db.execute("""SELECT max(t.width) m, count(*) n FROM textures t
                JOIN sources s ON s.id=t.source
                WHERE t.confidence='Confirmed' AND s.path LIKE ?""", (like,)).fetchone()
            stats["max_size_by_origin"][origin] = dict(max_width=row["m"], textures=row["n"])
        print(json.dumps(stats, indent=1, ensure_ascii=False))
        if args.report:
            Path(args.report).write_text(json.dumps(stats, indent=1, ensure_ascii=False), encoding="utf-8")
    finally:
        cat.close()
    print(f"new catalogue: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
