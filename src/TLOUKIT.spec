# Reproducible relative-path onedir Windows build. No game data, user state or browser engine.
from pathlib import Path
root=Path(SPECPATH)
a=Analysis([str(root/'app/main.py')],pathex=[str(root/'app'),str(root/'app/vendor')],
    binaries=[],datas=[(str(root/'app/resources/export_blend_scene.py'),'resources'),
    (str(root/'app/vendor/gltf-validator'),'vendor/gltf-validator'),
    (str(root/'app/vendor/validate_glb_file.cjs'),'vendor'),
    (str(root/'app/resources/glb_position_validation.py'),'resources'),
    (str(root/'app/resources/name_contract.py'),'resources'),
    (str(root/'app/resources/blender_materials.py'),'resources'),
    # 2026-10-28: blender_materials.py imports material_map; inside Blender the
    # module has to exist as a real file beside the script (Blender's Python
    # cannot read our PYZ). Without it every .blend build failed.
    (str(root/'app/material_map.py'),'resources'),
    (str(root/'tests/blender_import_smoke.py'),'tests'),
    (str(root/'app/resources/glb_position_validation.py'),'tests')],
    hiddenimports=['psarc_low','texture2ddecoder','PIL.PngImagePlugin','PySide6.QtOpenGL','PySide6.QtOpenGLWidgets','material_params','material_map','look_database','dedupe','pak_streams','pak_edit','psarc_write','game_mod','pak_texture','bc_codec','mesh_lod','materials_dialog','mod_build_view','outfits_view','project_store','portable_paths','empty_state'],
    excludes=['PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtQml','PySide6.QtQuick','tkinter','pytest'],
    noarchive=False,optimize=0)
# Qt 6.11 uses the ICU API supplied by Windows 11. Do not shadow it with a
# same-named, ABI-incompatible DLL discovered on a build tool's PATH (e.g. Poppler).
a.binaries=[b for b in a.binaries if Path(b[0]).name.lower() not in ('icuuc.dll','icudt78.dll')]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='TLOUKIT',console=False,upx=False)
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='TLOUKIT')
