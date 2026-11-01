"""Prove the native resolution of every texture a PAK's materials reference.

Why this tool exists
--------------------
The export used to choose a texture by its art path and "the biggest copy
wins". That is wrong in two measurable ways:

* one art path can exist at several resolutions with different 64-bit keys
  (635 such paths in sp-common alone), so the biggest copy may belong to a
  different asset;
* a mod that replaces a texture keeps the path but changes the key
  (DinaNude.psarc: dina-arms-roughness 4096 key 0xE929C8234E4F02AF vs the
  shipped 1024 key 0x093109BACA92A844), so path matching silently exported a
  modded upscale as if it were game data.

The game's own identity is the key: an inline VRAM_DESC inside an actor PAK and
its dictionary master share it. This tool reads the archives directly (no
catalog, no heuristics) and writes one JSONL row per texture key:

    key, art path, inline w/h/format/mips, master w/h/format/mips/dict,
    verdict (master | inline-only | missing), gain, bindings using it

Usage
-----
    python tools/audit_texture_sources.py \
        --psarc "…\\sp-common.psarc" --psarc "…\\common.psarc" \
        --prefix actor97/ --out ..\\docs\\evidence\\texture_sources_actor97.jsonl

`--pak archive.psarc::actor97/x.pak` audits a single PAK instead of a prefix.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))

from archive_io import Archive                      # noqa: E402
from texture_format import PakView, canonical_path  # noqa: E402


def dict_index(archives):
    """key -> list of dictionary copies (the game's masters)."""
    index = collections.defaultdict(list)
    for path in archives:
        arch = Archive(path)
        try:
            names = [n for n in arch.names() if n.startswith("texturedict3/")]
            for name in names:
                for t in PakView(arch.entry(name)).textures():
                    index[t["key"]].append(dict(
                        width=t["width"], height=t["height"], format=t["format"],
                        mips=t["mips"], archive=os.path.basename(path),
                        dict=name.split("/")[-1], path=t["path"]))
        finally:
            arch.close()
    return index


def audit_pak(arch, inner, index, agg):
    """Fold this PAK's material→texture links into ``agg`` (one entry per key).

    Aggregating by key keeps the evidence small and is what the export decides
    on: a key is one texture, no matter how many PAKs reference it.
    """
    view = PakView(arch.entry(inner))
    textures = {t["key"]: t for t in view.textures()}
    for b in view.bindings():
        key = b.get("key")
        if not key:
            continue
        entry = agg.get(key)
        if entry is None:
            inline = textures.get(key)
            copies = index.get(key) or []
            master = max(copies, key=lambda c: c["width"] * c["height"]) if copies else None
            if master and inline:
                verdict = ("master" if master["width"] * master["height"]
                           >= inline["width"] * inline["height"] else "inline-newer")
            elif master:
                verdict = "master"
            elif inline:
                verdict = "inline-only"
            else:
                verdict = "missing"
            entry = agg[key] = dict(
                key=key,
                art=canonical_path((inline or {}).get("path") or (master or {}).get("path") or ""),
                inline=({k: inline[k] for k in ("width", "height", "format", "mips", "path")} if inline else None),
                master=master, verdict=verdict,
                gain=(master["width"] // max(1, inline["width"])) if (master and inline and inline["width"]) else None,
                paks=0, slots=collections.Counter(), examples=[])
        entry["paks"] += 1
        entry["slots"][b.get("fetch")] += 1
        if len(entry["examples"]) < 3:
            entry["examples"].append(f'{os.path.basename(arch.path)}::{inner}')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--psarc", action="append", required=True, help="archive that holds texturedict3/*.pak")
    ap.add_argument("--pak", action="append", default=[], help="archive.psarc::inner/path.pak")
    ap.add_argument("--prefix", default="", help="audit every PAK under this prefix")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", required=True, help="JSONL evidence file")
    ap.add_argument("--summary", default="", help="optional summary JSON")
    args = ap.parse_args(argv)

    print("indexing dictionaries…", flush=True)
    index = dict_index(args.psarc)
    print(f"  {len(index)} texture keys in {len(args.psarc)} archive(s)", flush=True)

    jobs = []
    for spec in args.pak:
        archive, inner = spec.split("::", 1)
        jobs.append((archive, inner))
    for archive in args.psarc:
        if args.prefix:
            arch = Archive(archive)
            try:
                names = [n for n in arch.names() if n.startswith(args.prefix) and n.endswith(".pak")]
            finally:
                arch.close()
            if args.limit:
                names = names[:args.limit]
            jobs.extend((archive, n) for n in names)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stats = collections.Counter()
    gains = collections.Counter()
    verdicts = collections.Counter()
    per_archive = collections.Counter()
    agg = {}
    by_archive = collections.defaultdict(list)
    for archive, inner in jobs:
        by_archive[archive].append(inner)
    for archive, inners in by_archive.items():
        arch = Archive(archive)
        try:
            for i, inner in enumerate(inners, 1):
                audit_pak(arch, inner, index, agg)
                if i % 200 == 0:
                    print(f"  {os.path.basename(archive)}: {i}/{len(inners)}", flush=True)
        finally:
            arch.close()

    with out.open("w", encoding="utf-8") as fh:
        for entry in agg.values():
            entry["slots"] = dict(entry["slots"].most_common(6))
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            stats["keys"] += 1
            verdicts[entry["verdict"]] += 1
            per_archive[os.path.basename(entry["examples"][0].split("::")[0]) if entry["examples"] else "?"] += 1
            if entry["gain"]:
                gains[entry["gain"]] += 1

    summary = dict(unique_keys=stats["keys"], verdicts=dict(verdicts),
                   gain_histogram=dict(sorted(gains.items())),
                   keys_per_archive=dict(per_archive.most_common(20)),
                   out=str(out))
    print(json.dumps(summary, indent=1))
    if args.summary:
        Path(args.summary).write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
