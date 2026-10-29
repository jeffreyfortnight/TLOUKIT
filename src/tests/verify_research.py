from pathlib import Path
import sys,json,hashlib,collections,csv
from contextlib import closing
from PIL import Image,ImageFilter
import numpy as np
R=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(R/'app'))
from texture_catalog import Catalog,import_research,image_for,read_payload
from texture_format import canonical_path
root=Path(sys.argv[1]).resolve()
report=Path(sys.argv[2]).resolve();report.mkdir(parents=True,exist_ok=True)
res=import_research(report/'catalog.sqlite',root,log=lambda l,s: print(l,s,flush=True))
print('IMPORT',res,flush=True)
(report/'import_result.json').write_text(json.dumps(res,indent=2))
checks=[]
for p in root.rglob('SHA256SUMS.txt'):
    for line in p.read_text().splitlines():
        if not line.strip():continue
        sha,name=line.split(None,1);f=p.parent/name.strip()
        checks.append(dict(manifest=str(p.relative_to(root)),file=name,status='PASS' if f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest()==sha else 'MISSING' if not f.exists() else 'MISMATCH'))
audit=json.loads(next(root.rglob('audit_raw.json')).read_text())
pakhash={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*.pak')}
for p in audit['detail']:
    checks.append(dict(file=p['file'],status='PASS' if pakhash.get(p['file'])==p['sha256'] else 'MISMATCH',kind='PAK SHA256 vs audit'))
(report/'provided_hash_checks.json').write_text(json.dumps(checks,indent=2))
with closing(Catalog(report/'catalog.sqlite')) as c:
    counts={table:c.db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('sources','textures','bindings')}
    print('COUNTS',counts,flush=True)
    original=json.loads((root/'work/joel_material_texture_graph.json').read_text())
    originalkeys={(b['model_pak'],b['material'],b['texture_slot_fetch'],b['vramHash']) for b in original}
    newkeys=set();rows=[];local={};formats=collections.Counter()
    for asset in c.assets():
        for b in c.bindings(asset['id']):
            d=json.loads(b['data'])
            newkeys.add((Path(asset['path']).name,b['material'],b['slot'],b['key']))
            a=c.assignment(b)
            candidates=c.candidates(b)
            for t in candidates:
                if t['source']==b['source']:
                    local.setdefault(b['key'],t)
                    for sub in d['submeshes']:
                        td=json.loads(t['data'])
                        rows.append({'Mesh':Path(asset['path']).name,'Submesh':sub,'Material':b['material'],
                          'Slot':b['slot'],'Source':asset['path'],'PSARC':'Unresolved: original archive absent',
                          'Payload key/hash':b['key'],'Payload format':t['format'],
                          'Decoded dimensions':f'{t["width"]}x{t["height"]}',
                          'Confidence':'Confirmed local binding; game provenance Partially confirmed',
                          'Evidence':d['evidence']+'; '+t['evidence'],'Notes':f'LOD {d["lods"]}; slotId={d["slot"]}; const={d["const_1b"]}; auto={bool(a)}'})
    print('GRAPH',len(originalkeys),len(newkeys),'missing',len(originalkeys-newkeys),'added',len(newkeys-originalkeys),flush=True)
    with (report/'verified_material_graph.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    stats=dict(counts=counts,original_unique_bindings=len(originalkeys),new_unique_bindings=len(newkeys),
      missing_old_bindings=sorted(originalkeys-newkeys),new_bindings=sorted(newkeys-originalkeys),rows=len(rows),
      original_2160p_refs=sum('2160p' in str(x) for x in original),hash_checks=collections.Counter(x['status'] for x in checks))
    payloads=[c.texture(r[0]) for r in c.db.execute('SELECT t.id FROM textures t JOIN sources s ON t.source=s.id WHERE s.kind="payload"')]
    decodes=[]
    for i,t in enumerate(payloads):
        try:
            image,sha=image_for(t)
            rec=dict(key=t['key'],sha256=sha,width=image.width,height=image.height,mode=image.mode,
                status='PASS',dictionary=json.loads(t['data']).get('dictionary'),path=t['path'])
            l=local.get(t['key'])
            if l:
                im,_=image_for(l)
                da=np.asarray(im.convert('L').resize((64,64)).filter(ImageFilter.GaussianBlur(3)),dtype=float).ravel()
                db=np.asarray(image.convert('L').resize((64,64)).filter(ImageFilter.GaussianBlur(3)),dtype=float).ravel()
                rec['correlation']=float(np.corrcoef(da,db)[0,1]) if da.std() and db.std() else None
                rec['canonical_path_match']=canonical_path(l['name'])==canonical_path(t['name'])
                rec['local_wh']=[im.width,im.height]
            decodes.append(rec)
        except Exception as ex:decodes.append(dict(key=t['key'],status='FAIL',error=str(ex)))
        if (i+1)%40==0:print('DECODE',i+1,len(payloads),flush=True)
    stats['payload_decodes']=collections.Counter(x['status'] for x in decodes)
    stats['unique_local_keys']=len(local)
    (report/'payload_decode_checks.json').write_text(json.dumps(decodes,indent=2))
    pngs=[]
    for p in root.rglob('*.png'):
        try:
            with Image.open(p) as im:
                im.load();pngs.append(dict(file=str(p.relative_to(root)),size=im.size,mode=im.mode,status='PASS'))
        except Exception as ex:pngs.append(dict(file=str(p.relative_to(root)),status='FAIL',error=str(ex)))
    (report/'png_checks.json').write_text(json.dumps(pngs,indent=2))
    stats['pngs']=collections.Counter(x['status'] for x in pngs)
    stats['blend_headers']=[dict(file=str(p.relative_to(root)),header=p.read_bytes()[:12].hex(),bytes=p.stat().st_size,opened_in_blender=False) for p in root.rglob('*.blend')]
    (report/'research_summary.json').write_text(json.dumps(stats,indent=2))
    print('SUMMARY',json.dumps(stats)[:1800],flush=True)
