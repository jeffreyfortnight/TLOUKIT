from pathlib import Path
from types import SimpleNamespace
import sys,os,json
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'app'))
import ui_main as UI, settings as S, blender_check as BC
# Explicitly no Blender execution in this evidence check.
BC.find_blender=lambda *_:''
source=Path(sys.argv[1]).resolve();out=Path(sys.argv[2]).resolve();os.environ['TLOUKIT_DATA_DIR']=str(out/'data')
host=SimpleNamespace(paths=S.ensure_dirs(),cfg={},archives=[],_index_cache={},_glb_ok=UI.Main._glb_ok,_skeleton_manifest=UI.Main._skeleton_manifest)
names=['joel-body.pak','joel-head.pak','joel-hair-cloth.pak','joel-jacket-nocloth.pak','joel-pants.pak']
result=UI.Main._do_export_assets(host,[(None,str(source/n),n) for n in names],'all','Mods')
assert result['ok']>0,result
manifests=[json.loads(p.read_text(encoding='utf-8')) for p in out.rglob('export_manifest.json')]
assemblies=[a for m in manifests for a in m['assemblies_built']]
assert assemblies,'No assemblies published'
for m in manifests:
    for a in m['assemblies_built']:
        found=list(out.rglob(Path(a['file']).name));assert found,a
        assert any(p.stat().st_size>0 for p in found)
(out/'gui_export_verification.json').write_text(json.dumps(dict(result=result,published_assemblies=assemblies,ok=True),indent=2),encoding='utf-8')
print('GUI worker export PASS; published assemblies:',len(assemblies))
