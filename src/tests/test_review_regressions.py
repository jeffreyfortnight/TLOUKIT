import hashlib,json,struct,zlib
from pathlib import Path
from contextlib import closing
import pytest
import numpy as np
from archive_io import Archive,LocalReader
from psarc_adapter import extract_entries,_safe_rel
from vendor.dsar_low import DSARReader
from vendor.psarc_low import _split_manifest
from texture_format import decode,PakView
from texture_catalog import Catalog
import settings as S


def make_psarc(path,files,compressed=False,dsar=False):
    contents=[('\n'.join(files)).encode()]+list(files.values());bs=65536
    blocks=[];payloads=[];entries=[];idx=0
    for data in contents:
        pay=bytearray();start=idx
        for off in range(0,len(data),bs):
            raw=data[off:off+bs];c=zlib.compress(raw) if compressed else raw
            if len(c)>=len(raw):c=raw
            blocks.append(0 if len(c)==bs else len(c));pay.extend(c);idx+=1
        entries.append((start,len(data),len(pay)));payloads.append(bytes(pay))
    toc=32+30*len(entries)+2*len(blocks);off=toc
    header=b'PSAR'+struct.pack('>I',0x10004)+b'zlib'+struct.pack('>5I',toc,30,len(entries),bs,0)
    buf=bytearray(header)
    for n,(zi,length,stored) in enumerate(entries):
        key=b'\0'*16 if not n else hashlib.md5(list(files)[n-1].encode()).digest()
        buf.extend(key+struct.pack('>I',zi)+length.to_bytes(5,'big')+off.to_bytes(5,'big'));off+=stored
    buf.extend(struct.pack('>'+str(len(blocks))+'H',*blocks));buf.extend(b''.join(payloads))
    if dsar:
        import lz4.block
        raw=bytes(buf);chunks=[raw[i:i+4096] for i in range(0,len(raw),4096)];n=len(chunks);base=32+n*32
        result=bytearray(struct.pack('<4sIIIQ',b'DSAR',1,n,base,len(raw))+b'\0'*8);parts=[];ro=0
        for c in chunks:
            packed=lz4.block.compress(c,store_size=False)
            result.extend(struct.pack('<QQIIB',ro,base,len(c),len(packed),3)+b'\0'*7)
            parts.append(packed);base+=len(packed);ro+=len(c)
        result.extend(b''.join(parts));buf=result
    path.write_bytes(buf)


@pytest.mark.parametrize('dsar',[False,True])
@pytest.mark.parametrize('compressed',[False,True])
def test_point_reads_and_stream_extract(tmp_path,dsar,compressed):
    raw=bytes(range(256))*800
    p=tmp_path/'a.psarc';make_psarc(p,{'Actor 97/Body.PAK':raw,'zero.bin':b''},compressed,dsar)
    with closing(Archive(p)) as a:
        assert a.names()==['Actor 97/Body.PAK','zero.bin']
        r=a.entry('Actor 97/Body.PAK')
        for off,size in [(0,32),(65530,200),(100000,40000),(len(raw),0)]:assert r.read(off,size)==raw[off:off+size]
    res=extract_entries(p,None,tmp_path/'out')
    assert res['status']=='Success' and res['ok']==2
    assert (tmp_path/'out/Actor 97/Body.PAK').read_bytes()==raw

@pytest.mark.parametrize('name',['../x','/x',r'C:\x','a:stream','CON.txt','a./x','a /x','NUL','x\x00y','a//b'])
def test_unsafe_windows_paths(name):
    with pytest.raises(ValueError):_safe_rel(name)

def test_missing_selection_is_partial_and_cancelled_is_not_failed(tmp_path):
    p=tmp_path/'a.psarc';make_psarc(p,{'a':b'data'})
    r=extract_entries(p,{'a','missing'},tmp_path/'out')
    assert r['status']=='Partial' and r['files']==2 and r['skipped']==1
    r=extract_entries(p,None,tmp_path/'out',cancel=lambda:True)
    assert r['status']=='Cancelled' and not list((tmp_path/'out').glob('*.tloukit-tmp'))

def test_collision_and_invalid_archive_safe(tmp_path):
    p=tmp_path/'a.psarc';make_psarc(p,{'A':b'first','a':b'second'})
    r=extract_entries(p,None,tmp_path/'out');assert r['status']=='Partial'
    assert (tmp_path/'out/A').read_bytes()==b'first'
    p.write_bytes(b'bad');r=extract_entries(p,None,tmp_path/'bad');assert r['status']=='Failed'

def test_damaged_compressed_block_does_not_export(tmp_path):
    p=tmp_path/'a.psarc';make_psarc(p,{'data':b'a'*200000},True,True)
    raw=bytearray(p.read_bytes());raw[-20:]=b'\xff'*20;p.write_bytes(raw)
    r=extract_entries(p,None,tmp_path/'out');assert r['status']=='Failed'
    assert not (tmp_path/'out/data').exists()

def test_zero_fixup_pointer():
    p=object.__new__(PakView);p.fix={40:100};p.unpack=lambda *args:(0,)
    p.reader=type('Reader',(),{'size':200})();assert p.ptr(40)==100

def test_skeleton_toc_spelling_retained():
    from skeleton_candidates import find_skeleton_candidates
    assert find_skeleton_candidates('actor97/ellie-body.pak',[r'Actor97\Ellie-Skel.PAK'])==[r'Actor97\Ellie-Skel.PAK']

def test_decode_known_bc1_and_bc4():
    # payloads are padded to the real pak mip size (256-byte row floor,
    # >= 512 B per mip) — exactly what a VRAM_DESC record carries
    import pak_texture as PT
    red=struct.pack('<HHI',0xf800,0,0)
    red+=b'\0'*(PT.mip_size(4,4,8)-len(red))
    assert decode(red,4,4,0x47).getpixel((0,0))[:3]==(255,0,0)
    bc4=bytes([200,100])+b'\0'*6
    bc4+=b'\0'*(PT.mip_size(4,4,8)-len(bc4))
    assert decode(bc4,4,4,0x50).getpixel((0,0))==200
    with pytest.raises(ValueError):decode(b'bad',1024,1024,0x53)
    with pytest.raises(ValueError):decode(b'\0'*100,4,4,0x1c)

def seed_catalog(c,tmp_path):
    p=tmp_path/'source.pak';p.write_bytes(b'original')
    tex=dict(key='0x0000000000000001',path='art/a.tga',width=4,height=4,fmt=0x47,format='BC1',confidence='Confirmed',evidence='synthetic test',offset=0,size=8)
    bind=dict(key=tex['key'],material='body',fetch='g_tNdFetchBaseColor01Map',role='BaseColor',material_addr=200,descriptor=300,ndb='art/a.tga',submesh='a_LODShape0',lod=0)
    c._replace('asset',p,'','pak','8:0',[tex],[bind])
    big=dict(tex,width=2048,height=2048,confidence='Partially confirmed')
    c._replace('candidate',p,'','payload','8:0',[big],[])
    return c.bindings('asset')[0]

def test_no_size_only_auto_assignment_and_manual_persistence(tmp_path):
    db=tmp_path/'state/db.sqlite'
    with closing(Catalog(db)) as c:
        b=seed_catalog(c,tmp_path);a=c.assignment(b)
        assert a['texture']['source']=='asset'
        cand=next(t for t in c.candidates(b) if t['source']=='candidate')
        c.select(b['id'],cand['id'],'BaseColor')
    with closing(Catalog(db)) as c:
        assert c.assignment(b)['manual'] and c.assignment(b)['texture']['width']==2048
        c.reset_choice(b['id']);assert not c.assignment(b)['manual']
        # Two confirmed variants inside this asset: larger wins independent of insertion order.
        t=c.texture(a['texture']['id']);d=json.loads(t['data']);d.update(width=16,height=16,descriptor=33)
        c._replace('asset',tmp_path/'source.pak','','pak','8:0',[d,json.loads(t['data'])],[dict(json.loads(b['data']),submesh='a_LODShape0',lod=0)])
        assert c.assignment(c.bindings('asset')[0])['texture']['width']==16

def test_unknown_roles_stay_manual_primary_roles_auto_by_key(tmp_path):
    # 2026-11-01 policy: primary fetch roles (incl. Normal and eye materials)
    # auto-assign through the texture key; UNKNOWN effect maps
    # (blood/dirt/mud masks) remain manual-only.
    with closing(Catalog(tmp_path/'cat')) as c:
        b=seed_catalog(c,tmp_path)
        # role derives from the engine fetch-slot name (slot is the truth);
        # an unmapped effect slot stays manual-only regardless of stored role
        assert c.assignment(dict(b,slot='g_tNdFetchMudColorMap',role='UNKNOWN',material='body')) is None
        for role in ('Normal','BaseColor','AO','Roughness'):
            slot={'Normal':'g_tNdFetchNormal01Map','BaseColor':'g_tNdFetchBaseColor01Map',
                  'AO':'g_tNdFetchAo01Map','Roughness':'g_tNdFetchRoughness01Map'}[role]
            for material in ('body','eyes','tear_line'):
                a=c.assignment(dict(b,slot=slot,role=role,material=material))
                assert a is not None and a['role']==role,(role,material)
                assert a['match']=='key' and 'Texture key' in a['reason']

def test_catalog_filter_provenance_and_restart(tmp_path):
    db=tmp_path/'cat'
    with closing(Catalog(db)) as c:seed_catalog(c,tmp_path)
    with closing(Catalog(db)) as c:
        rows,n=c.query(search='g_tNdFetchBaseColor',linked='asset',min_size=1024,confidence='Partially confirmed')
        assert n==1 and rows[0]['key']=='0x0000000000000001' and rows[0]['path'].endswith('source.pak')

def test_retry_failed_content_index(monkeypatch,tmp_path):
    import search_index as si
    monkeypatch.setattr(si.PA,'list_names',lambda p:['fixed.pak'])
    out=si.build([dict(path='x',bytes=1,mtime=2)],{'x':dict(bytes=1,mtime=2,names=[],error='bad')})
    assert out['x']['names']==['fixed.pak'] and not out['x'].get('error')

def test_cache_only_allowlist_and_state_survives(monkeypatch,tmp_path):
    import cache_ops as co
    monkeypatch.setenv('TLOUKIT_DATA_DIR',str(tmp_path));paths=S.ensure_dirs()
    S.save_settings({'language':'en'});S.save_state({'entries':{'test':{'status':'Success'}}})
    (tmp_path/'Output/keep').write_text('keep');(paths['cache']/'delete').write_text('cache')
    before=paths['settings'].read_bytes();co.remove_children_only(paths['cache'],tmp_path,'Cache')
    assert paths['settings'].read_bytes()==before and (tmp_path/'Output/keep').read_text()=='keep'
    assert S.load_state()['entries']['test']['status']=='Success'
    for name in ('State','Output','settings','Research'):
        with pytest.raises(RuntimeError):co.remove_children_only(tmp_path/name,tmp_path,'bad')

def test_khronos_error_gate():
    from ui_main import Main
    for kh in ({'errors':1},{'report':{'errors':1}}):
        assert not Main._glb_ok({'file':'bad.glb'},[{'file':'bad.glb','structural':{'ok':True},'khronos':kh}])

def test_tree_after_search_and_folder_restore(monkeypatch,tmp_path):
    from PySide6.QtWidgets import QApplication
    from ui_main import Main
    monkeypatch.setenv('TLOUKIT_DATA_DIR',str(tmp_path));app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(Main,'initial_scan',lambda *a,**k:None)
    w=Main();arch='C:/Fixture/a.psarc';names=['actor97/joel.pak','actor97/other.pak']
    w.archives=[dict(path=arch,bytes=2,mtime=1)];w._index_cache={arch:dict(names=names,bytes=2,mtime=1)}
    w._tree_state={arch:dict(state='loaded',names=names)};w._expanded_paths={arch+'\nactor97'}
    w.reload_tree();top=w.tree.topLevelItem(0);assert top.childCount()==1
    w.on_expand(top);assert len(list(w._iter_file_items(top)))==2
    assert top.child(0).isExpanded();w.on_expand(top);assert len(list(w._iter_file_items(top)))==2
    w.tree.header().setSortIndicator(2,Qt.DescendingOrder)
    w._save_state();assert S.load_settings()['sort_order']==1
    for _ in range(50):app.processEvents()
    w.close()

from PySide6.QtCore import Qt


def test_observed_bc1_row_pitch_removes_padding_without_guessing_dense_data():
    import numpy as np
    from texture_format import decode
    red=bytes.fromhex('00f8000000000000')
    blue=bytes.fromhex('1f00000000000000')
    padded=b''.join(red*16+b'\0'*128 for _ in range(16))+b'\0'*5120
    image=np.asarray(decode(padded,64,64,0x47))
    assert np.all(image[:,:,:3]==[255,0,0])
    # Real colored rows, rather than all-zero padding, must survive unchanged.
    dense=b''.join(red*16+blue*16 for _ in range(8))+blue*512
    im=np.asarray(decode(dense,64,64,0x47))
    assert tuple(im[0,0,:3])==(255,0,0) and tuple(im[4,0,:3])==(0,0,255)


def test_payload_reimport_same_sha_different_path_is_idempotent(tmp_path):
    import hashlib
    raw=bytes.fromhex('00f8000000000000');a=tmp_path/'a.bin';b=tmp_path/'b.bin'
    a.write_bytes(raw);b.write_bytes(raw)
    info=dict(key='0x0000000000000001',sha256=hashlib.sha256(raw).hexdigest(),size=8,width=4,height=4,fmt=0x47,mips=1,path='art/a.tga')
    with closing(Catalog(tmp_path/'db')) as c:
        c.import_payload(a,info,'a.json');first=c.query()[0][0]['id'];c.import_payload(b,info,'b.json')
        rows,total=c.query();assert total==1 and rows[0]['id']==first


def test_stale_manual_choice_is_unresolved_and_alpha_persists(tmp_path):
    with closing(Catalog(tmp_path/'db')) as c:
        b=seed_catalog(c,tmp_path);t=c.candidates(b)[0];c.select(b['id'],t['id'],'BaseColor',alpha='MASK')
        assert c.assignment(b)['alpha']=='MASK'
        with c.db:c.db.execute('DELETE FROM textures WHERE id=?',(t['id'],))
        assert c.assignment(b) is None


def test_staging_rejects_cross_folder_skeleton_ambiguity():
    from export_guard import validate_contexts
    assert validate_contexts([(None,'a/joel-head.pak',''),(None,'b/joel-body.pak','')])
    assert validate_contexts([('A','a/model.pak',''),('B','a/model.pak','')])
    assert validate_contexts([('A','a/joel-head.pak',''),('A','a/joel-body.pak','')]) is None


def test_preview_expands_indices_and_preserves_uv(tmp_path):
    import numpy as np
    from material_export import write_glb
    from model_viewer import read_scene
    arrays=[np.array([[0,0,0],[1,0,0],[0,1,0]],dtype='<f4'),np.array([[0,0,1]]*3,dtype='<f4'),np.array([[0,0],[1,0],[0,1]],dtype='<f4'),np.array([2,0,1],dtype='<u4')]
    data=b'';views=[];acc=[]
    for i,a in enumerate(arrays):
        views.append(dict(buffer=0,byteOffset=len(data),byteLength=a.nbytes));data+=a.tobytes()
        acc.append(dict(bufferView=i,componentType=5125 if i==3 else 5126,count=3,type=['VEC3','VEC3','VEC2','SCALAR'][i]))
    g=dict(asset=dict(version='2.0'),buffers=[{}],bufferViews=views,accessors=acc,meshes=[dict(primitives=[dict(attributes=dict(POSITION=0,NORMAL=1,TEXCOORD_0=2),indices=3)])],nodes=[dict(mesh=0,translation=[2,0,0])])
    p=tmp_path/'triangle.glb';write_glb(p,g,data);s=read_scene(p);v=np.frombuffer(s['records'][0]['vertices'],dtype='<f4').reshape(3,8)
    assert np.array_equal(v[:,:3],arrays[0][arrays[3]]+[2,0,0])
    assert np.array_equal(v[:,6:],arrays[2][arrays[3]])


def test_larger_candidate_wins_for_the_same_texture_key(tmp_path):
    # 2026-11-01 policy: identity is the 64-bit texture KEY. The inline copy
    # inside the PAK and the dictionary master share it, so several copies of
    # one key are one texture at several resolutions and the largest wins.
    # (Path-only matching is the fallback, not the rule.)
    from texture_catalog import fingerprint
    red=bytes.fromhex('00f8000000000000');blue=bytes.fromhex('1f00000000000000')
    a=tmp_path/'a';b=tmp_path/'b';big=tmp_path/'big';a.write_bytes(red);b.write_bytes(red*4);big.write_bytes(blue*16)
    base=dict(key='0x0000000000000001',path='art/a.tga',fmt=0x47,format='BC1',confidence='Confirmed',evidence='synthetic direct descriptor',offset=0)
    bind=dict(key=base['key'],material='body',fetch='g_tNdFetchBaseColor01Map',role='BaseColor',material_addr=10,descriptor=20,ndb='art/a.tga',submesh='a_LODShape0',lod=0)
    with closing(Catalog(tmp_path/'db')) as c:
        for sid,path,size,bindings in [('a',a,4,[bind]),('b',b,8,[]),('big',big,16,[])]:
            c._replace(sid,path,'','pak',fingerprint(path),[dict(base,width=size,height=size,size=path.stat().st_size)],bindings)
        chosen=c.assignment(c.bindings('a')[0])
        assert chosen['texture']['source']=='big' and chosen['texture']['width']==16
        assert chosen['match']=='key' and 'Texture key' in chosen['reason']


def test_empty_index_is_honest_success_not_failure(tmp_path):
    from texture_catalog import index_paths
    p=tmp_path/'shaders.psarc';make_psarc(p,{'a.cxo':b'data','b.pxo':b'data2'})
    r=index_paths(tmp_path/'db', [str(p)])
    assert r['status']=='Success' and r['ok']==0 and r['files']==0 and not r['errors'], r
    assert 'no .pak entries' in r.get('note',''), r



def test_preview_flags_hair_and_keeps_coverage_alpha(tmp_path):
    """2026-11-08 owner report: preview hair looked like clay.

    Two separate faults were measured with an offscreen render:
      * every alpha-tested material (hair cards, lashes, brows) was discarded,
        so only the solid `hair-base` shell was left. Cause: Qt's
        `setUniformValue(location, float)` resolved to the wrong overload for
        uniform location 0 and left `alphaFactor` at 0.0 — the shader then
        discarded every fragment. Fixed by pushing scalars through raw GL.
      * the fixed 0.4..0.6 cut band threw away half of each strand sheet, so
        the surviving cards were sparse. Replaced by coverage dithering.
    This test is a tripwire for both: it checks the record flag the shader
    needs and the two source contracts that made the failure silent.
    """
    import model_viewer as MV
    # 1. the shader must cut by coverage, not by a fixed band
    assert 'smoothstep(0.08, 0.55, alpha)' in MV.FRAG
    assert 'hash12(gl_FragCoord.xy)) discard' in MV.FRAG
    assert '0.5 + (d-0.5)' not in MV.FRAG
    # 2. scalars must not go through QOpenGLShaderProgram.setUniformValue
    src = Path(MV.__file__).read_text(encoding='utf-8')
    assert "setUniformValue(p.uniformLocation('alphaFactor')" not in src
    assert "setUniformValue(location" not in src
    assert "glUniform1f(self._loc('uAlphaFactor')" in src
    # 3. a hair material is flagged for the hair shading branch
    from material_export import write_glb
    arrays=[np.array([[0,0,0],[1,0,0],[0,1,0]],dtype='<f4'),
            np.array([[0,0,1]]*3,dtype='<f4'),
            np.array([[0,0],[1,0],[0,1]],dtype='<f4'),
            np.array([0,1,2],dtype='<u4')]
    data=b'';views=[];acc=[]
    for i,a in enumerate(arrays):
        views.append(dict(buffer=0,byteOffset=len(data),byteLength=a.nbytes));data+=a.tobytes()
        acc.append(dict(bufferView=i,componentType=5125 if i==3 else 5126,count=3,
                        type=['VEC3','VEC3','VEC2','SCALAR'][i]))
    mat=dict(name='objects/characters/ellie/hair-thin:default,abc,physical-character.fx',
             alphaMode='MASK',alphaCutoff=0.5,pbrMetallicRoughness={})
    g=dict(asset=dict(version='2.0'),buffers=[{}],bufferViews=views,accessors=acc,
           materials=[mat],
           meshes=[dict(name='default_hair_thin_lod0',primitives=[dict(
               attributes=dict(POSITION=0,NORMAL=1,TEXCOORD_0=2),indices=3,material=0)])],
           nodes=[dict(mesh=0)])
    p=tmp_path/'hair.glb';write_glb(p,g,data)
    rec=MV.read_scene(p)['records'][0]
    assert rec['alpha']=='MASK' and rec['hair']==1


def test_material_kind_reads_the_games_own_names():
    """The skin/hair branches must follow the game's material naming, not guesses.

    2026-11-09: the studio renderer softens the terminator only for skin. A
    token that is merely *contained* in a name would put `headband` or
    `hair-thin` on the wrong branch, so only the exact last path token counts.
    """
    from model_viewer import material_kind
    cases = {
        'objects/characters/ellie/head:default,abc,physical-character.fx': 'skin',
        'objects/characters/ellie/arms:default,abc,physical-character.fx': 'skin',
        'objects/characters/ellie/arms-epilogue-playerskin:default,abc,x': 'skin',
        'objects/characters/ellie/hair-thin:default,abc,x': 'hair',
        'objects/characters/ellie/hair-base:default,abc,x': 'hair',
        'objects/characters/ellie/headband:default,abc,x': 'cloth',
        'objects/characters/ellie/eyes:default,abc,x': 'eye',
        'objects/characters/ellie/jacket:default,abc,x': 'cloth',
        'objects/characters/ellie/pants-uv:default,abc,x': 'cloth',
    }
    for name, expected in cases.items():
        assert material_kind(name, 'mesh') == expected, name
    # a strand mesh is hair even when its material is generic
    assert material_kind('objects/characters/ellie/foliage:default,a,b',
                         'default_strand_hair_loose_lod0') == 'hair'


def test_studio_environment_is_a_lit_rig():
    """SH9 of the studio must be a plausible, non-negative-after-evaluation rig."""
    import model_viewer as MV
    irr, rad, avg = MV.studio_environment()
    assert irr.shape == (9, 3) and rad.shape == (9, 3) and avg.shape == (3,)
    assert np.isfinite(irr).all() and np.isfinite(rad).all()
    # the DC term carries the energy of a lit studio; the average is a mid grey
    assert irr[0].min() > 0.5
    assert 0.1 < float(avg.mean()) < 3.0
    # higher bands are a gradient, not a second sun
    assert np.abs(irr[1:]).max() < irr[0].min() * 2.0


def test_material_kind_reads_the_games_own_names():
    """The skin/hair branches must follow the game's material naming, not guesses.

    2026-11-09: the studio renderer softens the terminator only for skin. A
    token that is merely *contained* in a name would put `headband` or
    `hair-thin` on the wrong branch, so only the exact last path token counts.
    """
    from model_viewer import material_kind
    cases = {
        'objects/characters/ellie/head:default,abc,physical-character.fx': 'skin',
        'objects/characters/ellie/arms:default,abc,physical-character.fx': 'skin',
        'objects/characters/ellie/arms-epilogue-playerskin:default,abc,x': 'skin',
        'objects/characters/ellie/hair-thin:default,abc,x': 'hair',
        'objects/characters/ellie/hair-base:default,abc,x': 'hair',
        'objects/characters/ellie/headband:default,abc,x': 'cloth',
        'objects/characters/ellie/eyes:default,abc,x': 'eye',
        'objects/characters/ellie/jacket:default,abc,x': 'cloth',
        'objects/characters/ellie/pants-uv:default,abc,x': 'cloth',
    }
    for name, expected in cases.items():
        assert material_kind(name, 'mesh') == expected, name
    # a strand mesh is hair even when its material is generic
    assert material_kind('objects/characters/ellie/foliage:default,a,b',
                         'default_strand_hair_loose_lod0') == 'hair'


def test_studio_environment_is_a_lit_rig():
    """SH9 of the studio must be a plausible, non-negative-after-evaluation rig."""
    import model_viewer as MV
    irr, rad, avg = MV.studio_environment()
    assert irr.shape == (9, 3) and rad.shape == (9, 3) and avg.shape == (3,)
    assert np.isfinite(irr).all() and np.isfinite(rad).all()
    # the DC term carries the energy of a lit studio; the average is a mid grey
    assert irr[0].min() > 0.5
    assert 0.1 < float(avg.mean()) < 3.0
    # higher bands are a gradient, not a second sun
    assert np.abs(irr[1:]).max() < irr[0].min() * 2.0


def test_gore_decal_material_uses_its_named_base_layer():
    """2026-11-09 owner report (screenshots 96/97): white meshes on two exports.

    `bloater-gore-cap`, `bloater-gore-cap-head` and `stalker-fungus` ship no
    `g_tNdFetchBaseColor01Map`. The game names one of their layers
    `g_tNdFetchBaseGoreDecalBaseColorMap`, and that layer is the surface colour —
    the Blender builder already read it that way, the glTF path did not, so the
    meshes exported pure white. The rule must stay: prefer the layer the game
    names, and never invent one when the material ships none.
    """
    from material_export import gore_base_layer
    layers = [
        dict(slot='g_tNdFetchBaseGoreDecalFatColorMap', png='fat.png'),
        dict(slot='g_tNdFetchBaseGoreDecalBaseColorMap', png='gore-base.png'),
        dict(slot='g_tNdFetchMultiBlend03Map', png='mask.png'),
    ]
    assert gore_base_layer(layers)['png'] == 'gore-base.png'
    # a layer that was never written to disk cannot be the base
    assert gore_base_layer([dict(slot='g_tNdFetchBaseGoreDecalBaseColorMap', png=None)]) is None
    # a normal material is untouched by this rule
    assert gore_base_layer([dict(slot='g_tNdFetchBaseColor01Map', png='a.png')]) is None
    assert gore_base_layer([]) is None
