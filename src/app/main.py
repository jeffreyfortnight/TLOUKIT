"""TLOUKIT entry: portable, offline, no admin fallback message."""
import pathlib
import sys
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

def _install_crash_hook():
    def hook(typ, val, tb):
        try:
            import settings as S
            import time
            p = S.ensure_dirs()["logs"] / f"crash-{time.strftime('%Y%m%d-%H%M%S')}.txt"
            p.write_text("".join(traceback.format_exception(typ, val, tb)), encoding="utf-8")
        except Exception:
            pass
        traceback.print_exception(typ, val, tb)
    sys.excepthook = hook

def main(argv):
    if '--verify-core' in argv:
        from diagnostics import core
        i=argv.index('--verify-core')
        if len(argv) < i+3:
            # 2026-10-30 (review): a missing report-dir argument used to raise
            # IndexError from inside the entry point.
            print("usage: TLOUKIT.exe --verify-core <pak_folder> <report_dir>")
            return 2
        return core(argv[i+1],argv[i+2])
    if '--verify-ui' in argv:
        from diagnostics import ui
        def value(flag):return argv[argv.index(flag)+1] if flag in argv else None
        return ui(value('--verify-ui'),value('--catalog'),value('--preview'))
    if "--preset-list" in (argv or []):
        # 2026-10-28: what the character preset list actually is, read from the
        # game's own look table. Prints JSON so it can be diffed between builds.
        import json
        import game_locator as GL
        import search_index as SI
        import character_variants as CV
        try:  # the console codepage is not UTF-8 on a Russian Windows
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        root, how = GL.detect_root("")
        if not root:
            print(json.dumps({"ok": False, "error": "game not found"}))
            return 2
        import settings as S
        cache = SI.load(pathlib.Path(S.ensure_dirs()["cache"]))
        loaded = CV.load_from_game(root, cache)
        out = {"ok": True, "root": str(root), "detected_by": how,
               "source": CV.catalog_source(), "game_catalog": loaded,
               "variants": [{"id": v.variant_id, "label": v.label,
                             "character": v.character,
                             "paks": [p.path.rsplit("/", 1)[-1] for p in v.paks],
                             "assembly": v.assembly} for v in CV.variants()]}
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return 0
    if "--scene-smoke" in (argv or []):
        # 2026-10-28: headless check of the BUNDLED Blender script. The frozen
        # layout (resources/ next to _internal/) is different from a source
        # checkout, and a wrong sys.path there broke every .blend build while
        # every source-tree test passed. usage: --scene-smoke <manifest> <blender.exe>
        import json
        try:
            i = argv.index("--scene-smoke")
            manifest, blender = argv[i + 1], argv[i + 2]
        except IndexError:
            print(json.dumps({"ok": False, "error":
                              "usage: --scene-smoke <scene_manifest.json> <blender.exe>"}))
            return 2
        from blend_export import export_blend
        result = export_blend(blender, manifest, fmt="blend")
        print(json.dumps(result, indent=1))
        return 0 if result.get("ok") else 1
    if "--export-smoke" in (argv or []):
        # Headless frozen-bundle check (no Qt): export + validate, JSON to stdout.
        from export_smoke import main as smoke_main
        import json
        try:
            target = argv[argv.index("--export-smoke") + 1]
        except IndexError:
            print(json.dumps({"ok": False, "error": "usage: --export-smoke <outdir>"}))
            return 2
        result = smoke_main(target)
        print(json.dumps(result, indent=1))
        return 0 if result.get("ok") else 1
    try:
        import settings as S
        S.ensure_dirs()
    except RuntimeError as ex:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(ex), "TLOUKIT — data dir", 0x10)
        except Exception:
            pass
        print(str(ex))
        return 1
    _install_crash_hook()
    from ui_main import run
    run(argv)
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception:
        # 2026-10-30 (review): the old handler computed argv indexes itself and
        # crashed with IndexError when the report directory argument was
        # missing, masking the original traceback.
        try:
            flag = ('--verify-ui' if '--verify-ui' in sys.argv
                    else '--verify-core' if '--verify-core' in sys.argv else None)
            rest = sys.argv[sys.argv.index(flag) + 1:] if flag else []
            if rest:
                out = pathlib.Path(rest[0])
                out.mkdir(parents=True, exist_ok=True)
                (out / 'fatal_error.txt').write_text(traceback.format_exc(), encoding='utf-8')
                raise SystemExit(1)
        except SystemExit:
            raise
        except Exception:
            pass
        traceback.print_exc()
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, traceback.format_exc()[-1500:], "TLOUKIT fatal", 0x10)
        except Exception:
            pass
        raise
