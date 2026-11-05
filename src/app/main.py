"""TLOUKIT entry: portable, offline, no admin fallback message."""
import pathlib
import sys
import time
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

KNOWN_FLAGS = {
    "--verify-core", "--verify-ui", "--catalog", "--preview",
    "--preset-list", "--scene-smoke", "--build-mod", "--texture", "--material",
    "--size", "--lods", "--vertex-colour", "--multi", "--edit-mod",
    "--swap-texture", "--new-key", "--materials", "--list-textures",
    "--export-smoke", "--help",
}

USAGE = """TLOUKIT command line (the GUI needs no arguments):
  --build-mod <selection.glb> <out.psarc> [--texture role=<png>] [--material <name>]
              [--size N] [--lods] [--vertex-colour white|nearest] [--multi]
  --edit-mod <mod.psarc> <out.psarc> --texture needle=<png> [--size N]
  --swap-texture <pak-name> <texture-substring> <in.png> <out.psarc> [--size WxH] [--new-key]
  --materials <pak-name> [material-substring]
  --list-textures <pak-name> [substring]
  --preset-list
  --scene-smoke <scene_manifest.json> <blender.exe>
  --export-smoke <outdir>
  --verify-core <pak_folder> <report_dir>
  --verify-ui <report_dir> [--catalog <db>] [--preview <pak>]
  --help       this text
Everything prints JSON; exit 0 = ok, 1 = failed run, 2 = bad usage."""


def _unknown_flags(argv):
    """Flags nobody handles: a typo like --hepl used to launch the full GUI."""
    return [a for a in (argv or [])
            if a.startswith("--") and a not in KNOWN_FLAGS]


def main(argv):
    unknown = _unknown_flags(argv)
    if unknown or "--help" in (argv or []):
        if unknown:
            print("unknown argument(s): %s" % ", ".join(unknown))
        print(USAGE)
        return 2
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
        # 2026-11-05 (review): a bare --verify-ui used to raise IndexError from
        # inside value() — the same class of bug --verify-core already guards.
        def value(flag):
            if flag not in argv:
                return None
            i = argv.index(flag)
            return argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else None
        if value('--verify-ui') is None:
            print("usage: TLOUKIT.exe --verify-ui <report_dir> [--catalog <db>] [--preview <pak>]")
            return 2
        return ui(value('--verify-ui'), value('--catalog'), value('--preview'))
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
    if "--build-mod" in (argv or []):
        # Headless mod build: GLB from the Blender add-on -> .psarc for the mods
        # folder. usage: --build-mod <selection.glb> <out.psarc>
        #            [--texture color=<png>] [--texture normal=<png>]
        #            [--texture ao=<png>] [--material <name>] [--size N]
        #            [--lods] [--vertex-colour white|nearest]
        #            [--multi: a GLB with several Bridge targets replaces
        #             them all in one mod]
        import json
        try:
            i = argv.index("--build-mod")
            glb, out = argv[i + 1], argv[i + 2]
        except IndexError:
            print(json.dumps({"ok": False, "error":
                              "usage: --build-mod <selection.glb> <out.psarc> "
                              "[--texture role=<png>] [--material <name>] [--size N] "
                              "[--lods] [--vertex-colour white|nearest]"}))
            return 2
        textures = {}
        for j, a in enumerate(argv):
            if a == "--texture" and j + 1 < len(argv):
                role, _, path = argv[j + 1].partition("=")
                if not path:
                    print(json.dumps({"ok": False, "error":
                                      "--texture wants role=<png>, e.g. color=shoe.png"}))
                    return 2
                textures[role.strip().lower()] = path
        material = None
        if "--material" in argv:
            # symmetric with --texture/--size: a bare --material is a usage error
            k = argv.index("--material")
            if k + 1 >= len(argv):
                print(json.dumps({"ok": False, "error": "--material wants a name"}))
                return 2
            material = argv[k + 1]
        size = None
        if "--size" in argv:
            try:
                size = int(argv[argv.index("--size") + 1].lower().split("x")[0])
            except (IndexError, ValueError):
                print(json.dumps({"ok": False, "error": "--size wants a number, e.g. 1024"}))
                return 2
        # "white" is the proven default for a foreign replacement mesh: the
        # vanilla vertex colour is baked occlusion in the original mesh's UV
        # space and draws a ghost of the old part on a different mesh.
        vertex_colour = "white"
        if "--vertex-colour" in argv:
            k = argv.index("--vertex-colour")
            vertex_colour = argv[k + 1] if len(argv) > k + 1 else ""
            if vertex_colour not in ("white", "nearest"):
                print(json.dumps({"ok": False, "error":
                                  "--vertex-colour wants white or nearest"}))
                return 2
        import game_locator as GL
        from game_mod import build_mod, read_glb_targets
        try:
            root, _detail = GL.detect_root("")
            n_targets = len(read_glb_targets(glb))
            if n_targets > 1 and "--multi" not in argv:
                print(json.dumps({"ok": False, "error":
                                  "%d Bridge targets in the GLB — pass --multi "
                                  "to replace them all in one mod" % n_targets}))
                return 2
            stats = build_mod(glb, out, root, log=lambda m: print("[build]", m),
                              textures=textures or None, material=material,
                              size=size, lods="--lods" in argv,
                              vertex_colour=vertex_colour)
            print(json.dumps(dict(ok=True, **stats), indent=1, ensure_ascii=False))
            return 0
        except Exception as ex:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(ex).__name__, ex)}))
            return 1
    if "--edit-mod" in (argv or []):
        # Point-edit a built mod: swap textures without rebuilding geometry.
        # usage: --edit-mod <mod.psarc> <out.psarc> [--texture needle=<png>]...
        #        [--size N]
        import json
        try:
            i = argv.index("--edit-mod")
            src, out = argv[i + 1], argv[i + 2]
        except IndexError:
            print(json.dumps({"ok": False, "error":
                              "usage: --edit-mod <mod.psarc> <out.psarc> "
                              "[--texture needle=<png>]... [--size N]"}))
            return 2
        swaps = []
        size = None
        for j, a in enumerate(argv):
            if a == "--texture" and j + 1 < len(argv):
                needle, _, path = argv[j + 1].partition("=")
                if not path:
                    print(json.dumps({"ok": False, "error":
                                      "--texture wants needle=<png>"}))
                    return 2
                swaps.append((needle, path))
            if a == "--size" and j + 1 < len(argv):
                try:
                    size = int(argv[j + 1].lower().split("x")[0])
                except ValueError:
                    print(json.dumps({"ok": False, "error": "--size wants a number"}))
                    return 2
        if not swaps:
            print(json.dumps({"ok": False, "error":
                              "nothing to do: pass --texture needle=<png>"}))
            return 2
        from game_mod import edit_mod_texture
        try:
            stats = {}
            cur = src
            for needle, path in swaps:
                stats = edit_mod_texture(cur, out, needle, path, size=size,
                                         log=lambda m: print("[edit]", m))
                cur = out
            print(json.dumps(dict(ok=True, **stats), indent=1, ensure_ascii=False))
            return 0
        except Exception as ex:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(ex).__name__, ex)}))
            return 1
    if "--swap-texture" in (argv or []):
        # Headless texture swap: put a PNG into one texture slot of a pak and
        # ship the result as a mod. usage:
        #   --swap-texture <pak-name> <texture-substring> <in.png> <out.psarc>
        #        [--size WxH]
        import json
        try:
            i = argv.index("--swap-texture")
            pak_name, texture, png, out = argv[i + 1], argv[i + 2], argv[i + 3], argv[i + 4]
        except IndexError:
            print(json.dumps({"ok": False, "error":
                              "usage: --swap-texture <pak-name> <texture-substring> "
                              "<in.png> <out.psarc> [--size WxH]"}))
            return 2
        width = height = None
        if "--size" in argv:
            try:
                spec = argv[argv.index("--size") + 1]
                width, height = (int(v) for v in spec.lower().split("x"))
            except (IndexError, ValueError):
                print(json.dumps({"ok": False, "error": "--size wants WxH, e.g. 256x256"}))
                return 2
        import game_locator as GL
        from game_mod import swap_texture
        rekey = "--new-key" in argv
        try:
            root, _detail = GL.detect_root("")
            stats = swap_texture(pak_name, texture, png, out, root,
                                 width=width, height=height, rekey=rekey,
                                 log=lambda m: print("[texture]", m))
            print(json.dumps(dict(ok=True, **stats), indent=1, ensure_ascii=False))
            return 0
        except Exception as ex:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(ex).__name__, ex)}))
            return 1
    if "--materials" in (argv or []):
        # Every texture slot of a pak's materials, in plain language, with what
        # the guided build would do with it. usage:
        #   --materials <pak-name> [material-substring]
        import json
        try:
            i = argv.index("--materials")
            pak_name = argv[i + 1]
        except IndexError:
            print(json.dumps({"ok": False, "error":
                              "usage: --materials <pak-name> [material-substring]"}))
            return 2
        needle = argv[i + 2] if len(argv) > i + 2 else None
        import game_locator as GL
        from game_mod import find_pak
        import pak_texture as PT
        try:
            root, _detail = GL.detect_root("")
            pak_path, pak_data = find_pak(root, pak_name)
            rows = PT.material_report(pak_data, needle)
            for line in PT.describe_material(pak_data, needle):
                print(line)
            print(json.dumps(dict(ok=True, pak=pak_path, slots=len(rows),
                                  rows=rows), indent=1, ensure_ascii=False))
            return 0
        except Exception as ex:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(ex).__name__, ex)}))
            return 1
    if "--list-textures" in (argv or []):
        # Which textures a pak carries, with their offsets and sizes.
        # usage: --list-textures <pak-name> [substring]
        import json
        try:
            i = argv.index("--list-textures")
            pak_name = argv[i + 1]
        except IndexError:
            print(json.dumps({"ok": False, "error": "usage: --list-textures <pak-name> [substring]"}))
            return 2
        needle = argv[i + 2] if len(argv) > i + 2 else ""
        import game_locator as GL
        from game_mod import find_pak
        import pak_texture as PT
        try:
            root, _detail = GL.detect_root("")
            pak_path, pak_data = find_pak(root, pak_name)
            rows = [dict(format=r.format_name, width=r.width, height=r.height,
                         mips=r.mips, offset=r.offset, size=r.size,
                         size_ok=r.fmt not in PT.BLOCK_BYTES or r.size == r.expected_size(),
                         path=r.path)
                    for r in PT.read_records(pak_data)
                    if needle.lower() in r.path.lower()]
            print(json.dumps(dict(ok=True, pak=pak_path, count=len(rows),
                                  textures=rows), indent=1, ensure_ascii=False))
            return 0
        except Exception as ex:
            print(json.dumps({"ok": False, "error": "%s: %s" % (type(ex).__name__, ex)}))
            return 1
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
        # 2026-11-05 (review): the trace now goes to TLOUKIT's own logs folder —
        # the previous version treated "first argument after any known flag" as
        # a writable report directory and created folders inside game data.
        try:
            import settings as S
            logs = S.ensure_dirs()["logs"]
            (logs / ("fatal-%s.txt" % time.strftime("%Y%m%d-%H%M%S"))).write_text(
                traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        traceback.print_exc()
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0, traceback.format_exc()[-1500:]
                + "\n\nThe full trace was saved to the TLOUKIT logs folder.",
                "TLOUKIT fatal", 0x10)
        except Exception:
            pass
        raise
