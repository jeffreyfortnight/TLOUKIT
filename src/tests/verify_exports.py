from pathlib import Path
from contextlib import closing
import sys,json,shutil,hashlib,collections,time
import numpy as np
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'app'))
research=Path(sys.argv[1]).resolve()
import glb_export as GX,glb_validate as GV
from texture_catalog import Catalog
from material_export import augment_glb
ev=Path(sys.argv[2]).resolve();stage=ev/'paks';stage.mkdir(parents=True,exist_ok=True)
seen={}
for p in research.rglob('*.pak'):
    sha=hashlib.sha256(p.read_bytes()).hexdigest()
    if p.name in seen:
        assert seen[p.name]==sha
    else:shutil.copy2(p,stage/p.name);seen[p.name]=sha
start=time.monotonic()
out=ev/'geometry'
result=GX.export_paks_to_glb(stage,out,lod_policy='all',progress=lambda d,t,n:print(d,t,n,flush=True))
(ev/'geometry_export.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
files=result['glbs']+result['assemblies_built']
structural=[GV.validate_file(out/f['file'],f) for f in files]
kh,note=GV.khronos_validate_files([(out/f['file']).resolve() for f in files],out)
print('GEOMETRY',len(files),'skipped',len(result['skipped']),'seconds',time.monotonic()-start,flush=True)
material=[];matout=ev/'textured';matout.mkdir(exist_ok=True)
with closing(Catalog(ev/'catalog.sqlite')) as c:
    assets={Path(a['path']).name:a for a in c.assets()}
    for i,f in enumerate(result['glbs']):
        a=assets.get(f['source_pak'])
        if not a:continue
        rec=augment_glb(out/f['file'],matout/f['file'],c,a['id'],matout)
        material.append(rec)
        if i%15==0:print('MATERIAL',i,len(result['glbs']),flush=True)
(ev/'material_manifest.json').write_text(json.dumps(material,indent=2),encoding='utf-8')
mk,mnote=GV.khronos_validate_files([(matout/f['file']).resolve() for f in material],matout)
reference=[]
for p in research.rglob('*.glb'):
    new=out/'parts/LOD0'/p.name.replace('_textured','')
    if not new.exists():continue
    a,b=GV.GlbReader(p),GV.GlbReader(new)
    differences=[]
    byname={m['name']:m for m in b.g['meshes']}
    count=0
    for m in a.g['meshes']:
        if m['name'] not in byname:differences.append('missing mesh '+m['name']);continue
        for pr,qr in zip(m['primitives'],byname[m['name']]['primitives']):
            for k,idx in pr['attributes'].items():
                if k not in qr['attributes']:differences.append(m['name']+' missing '+k);continue
                aa,bb=a.array(idx),b.array(qr['attributes'][k]);count+=1
                if aa.shape!=bb.shape or not np.array_equal(aa,bb):differences.append(m['name']+' differs '+k+str((aa.shape,bb.shape)))
            if not np.array_equal(a.array(pr['indices']),b.array(qr['indices'])):differences.append(m['name']+' indices')
    reference.append(dict(file=p.name,reference_meshes=len(a.g['meshes']),new_meshes=len(b.g['meshes']),arrays_compared=count,differences=differences,
      nodes_identical=a.g.get('nodes')==b.g.get('nodes'),skins_identical=a.g.get('skins')==b.g.get('skins')))
summary=dict(geometry_files=len(files),geometry_skipped=result['skipped'],structural_failed=[r for r in structural if not r['ok']],
  khronos_note=note,khronos_files=len(kh),khronos_errors=sum(r['report']['errors'] for r in kh),khronos_warnings=sum(r['report']['warnings'] for r in kh),
  textured_files=len(material),material_structural_failed=[r['file'] for r in material if not r['validation']['ok']],
  material_khronos_note=mnote,material_khronos_files=len(mk),material_khronos_errors=sum(r['report']['errors'] for r in mk),material_khronos_warnings=sum(r['report']['warnings'] for r in mk),
  geometry_preservation_all=all(r['geometry_preserved'] for r in material),reference_comparison=reference,
  source_sha256_after={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in stage.glob('*.pak')})
(ev/'export_verification.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
(ev/'khronos_geometry.json').write_text(json.dumps(kh,indent=2))
(ev/'khronos_materials.json').write_text(json.dumps(mk,indent=2))
print('SUMMARY',json.dumps({k:v for k,v in summary.items() if k not in ('source_sha256_after','reference_comparison')}),flush=True)
print('REFERENCES',[(r['file'],len(r['differences'])) for r in reference],flush=True)
