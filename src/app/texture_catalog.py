"""Persistent SQLite catalogue; independent connections per worker, atomic sources.

No hash-only automatic assignment. Imported research is evidence, never authority.
"""
from pathlib import Path
from contextlib import closing
import hashlib
import json
import sqlite3
from archive_io import Archive, LocalReader
from texture_format import PakView, canonical_path, decode, FORMATS, ROLES


def identity(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False).encode()).hexdigest()

def fingerprint(path):
    s=Path(path).stat()
    return f'{s.st_size}:{s.st_mtime_ns}'

def _get(row,key,default=None):
    """Read a column from a dict or a sqlite3.Row (both are used for bindings)."""
    try:return row[key]
    except (KeyError,IndexError,TypeError):
        return default

def origin_of_path(path):
    """'mod' for files under the mod folders, 'game' for everything else.

    A mod export must show the mod's own textures; a game export must never show
    a mod's. Deciding this from the file path (instead of a new column) keeps it
    working for rows that were indexed before the rule existed.
    """
    p=(path or '').replace('\\','/').lower()
    return 'mod' if ('/mods/source/' in p or '/data/mod/' in p) else 'game'

class Catalog:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path,timeout=30)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, path TEXT, inner_path TEXT,
            fingerprint TEXT, kind TEXT, status TEXT, error TEXT);
          CREATE TABLE IF NOT EXISTS textures(id TEXT PRIMARY KEY, source TEXT REFERENCES sources(id) ON DELETE CASCADE,
            key TEXT, name TEXT, width INTEGER, height INTEGER, format TEXT, confidence TEXT, evidence TEXT, data TEXT);
          CREATE INDEX IF NOT EXISTS texture_key ON textures(key);
          CREATE INDEX IF NOT EXISTS texture_source ON textures(source);
          CREATE TABLE IF NOT EXISTS bindings(id TEXT PRIMARY KEY, source TEXT REFERENCES sources(id) ON DELETE CASCADE,
            key TEXT, material TEXT, slot TEXT, role TEXT, data TEXT);
          CREATE INDEX IF NOT EXISTS binding_key ON bindings(key);
          CREATE INDEX IF NOT EXISTS binding_source ON bindings(source);
          CREATE TABLE IF NOT EXISTS choices(binding TEXT PRIMARY KEY, texture TEXT, role TEXT, normal_y TEXT);
          PRAGMA user_version=1;
        ''')
        # link_asset() resolves a tree PAK click to its asset row; without this
        # index the lookup scanned every sources row on the UI thread.
        self.db.execute('CREATE INDEX IF NOT EXISTS source_path ON sources(path, inner_path)')
        if 'alpha' not in {r[1] for r in self.db.execute('PRAGMA table_info(choices)')}:
            try:
                with self.db:self.db.execute("ALTER TABLE choices ADD COLUMN alpha TEXT DEFAULT 'OPAQUE'")
            except sqlite3.OperationalError:
                pass  # a concurrent open added it first (audit 2026-11-01)
        # 2026-10-25 agent3: canonical art path column for cross-source quality
        # lookups (inline PAK copies share the art path with the dictionary
        # masters while using different texture keys). New rows fill it in
        # _replace().
        # 2026-11-01 (audit): the guard must not be "column exists". ALTER TABLE
        # (DDL) autocommits in Python's legacy sqlite3 mode, so a crash during
        # the backfill left the column in place with canon IS NULL rows, and the
        # old guard skipped the migration forever. Re-run whenever unfilled rows
        # remain; the UPDATE is a no-op once every row is filled. The backfill
        # can be long on the full catalog, so it is chunked inside one
        # transaction per chunk: an interrupted run resumes, a completed one
        # costs one COUNT per open.
        _cols = {r[1] for r in self.db.execute('PRAGMA table_info(textures)')}
        if 'canon' not in _cols:
            try:
                with self.db:
                    self.db.execute('ALTER TABLE textures ADD COLUMN canon TEXT')
                    self.db.execute('CREATE INDEX IF NOT EXISTS texture_canon ON textures(canon)')
            except sqlite3.OperationalError:
                # 2026-11-01 (audit): a second connection opened at the same time
                # may have added the column first; re-read and continue below.
                pass
        if 'canon' in _cols or 'canon' in {r[1] for r in self.db.execute('PRAGMA table_info(textures)')}:
            pending = self.db.execute('SELECT COUNT(*) FROM textures WHERE canon IS NULL').fetchone()[0]
            if pending:
                chunk = 20000
                while True:
                    with self.db:
                        rows = self.db.execute(
                            'SELECT id,name FROM textures WHERE canon IS NULL LIMIT ?',
                            (chunk,)).fetchall()
                        if not rows:
                            break
                        for tid, name in rows:
                            self.db.execute('UPDATE textures SET canon=? WHERE id=?',
                                            (canonical_path(name), tid))

    def close(self):
        self.db.close()

    def _replace(self,sid,path,inner,kind,stamp,textures,bindings):
        with self.db:
            self.db.execute('DELETE FROM sources WHERE id=?',(sid,))
            self.db.execute('INSERT INTO sources(id,path,inner_path,fingerprint,kind,status,error) VALUES(?,?,?,?,?,?,?)',(sid,str(path),inner,stamp,kind,'Success',''))
            for t in textures:
                tid=identity(sid,t['key'],t.get('descriptor',0),t.get('offset',0))
                self.db.execute('INSERT INTO textures(id,source,key,name,width,height,format,'
                                'confidence,evidence,data,canon) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (tid,sid,t['key'],t['path'],t['width'],t['height'],t['format'],t['confidence'],t['evidence'],json.dumps(t),canonical_path(t['path'])))
            grouped={}
            for b in bindings:
                bid=identity(sid,b['material_addr'],b['descriptor'])
                if bid not in grouped:
                    grouped[bid]=dict(b,submeshes=[],lods=[])
                grouped[bid]['submeshes'].append(b['submesh'])
                grouped[bid]['lods'].append(b['lod'])
            for bid,b in grouped.items():
                b['submeshes']=sorted(set(b['submeshes']))
                b['lods']=sorted(set(b['lods']),key=lambda x:-1 if x is None else x)
                self.db.execute('INSERT INTO bindings(id,source,key,material,slot,role,data) '
                                'VALUES(?,?,?,?,?,?,?)',
                    (bid,sid,b['key'],b['material'],b['fetch'],b['role'],json.dumps(b)))

    def index_reader(self,path,inner,reader,kind='pak',force=False):
        path=Path(path).resolve()
        sid=identity(str(path),inner)
        stamp=fingerprint(path)
        old=self.db.execute('SELECT * FROM sources WHERE id=?',(sid,)).fetchone()
        if not force and old and old['status']=='Success' and old['fingerprint']==stamp:
            return sid,False
        try:
            pak=PakView(reader)
            tex=pak.textures()
            bindings=pak.bindings()
            if fingerprint(path)!=stamp:
                raise ValueError('Source changed during indexing')
            self._replace(sid,path,inner,kind,stamp,tex,bindings)
        except Exception as ex:
            with self.db:
                self.db.execute('DELETE FROM sources WHERE id=?',(sid,))
                self.db.execute('INSERT INTO sources(id,path,inner_path,fingerprint,kind,status,error) '
                                'VALUES(?,?,?,?,?,?,?)',
                    (sid,str(path),inner,stamp,kind,'Failed',f'{type(ex).__name__}: {ex}'))
            raise
        return sid,True

    def import_payload(self,path,metadata,origin):
        path=Path(path).resolve()
        raw=path.read_bytes()
        sha=hashlib.sha256(raw).hexdigest()
        if sha!=metadata['sha256'] or len(raw)!=metadata['size']:
            raise ValueError(f'Research payload hash/size mismatch: {path}')
        t=dict(metadata,offset=0,descriptor=0,confidence='Partially confirmed',
            evidence='Payload SHA-256 checked; dictionary header absent; manual candidate only',
            metadata_origin=str(origin),payload_sha256=sha)
        t['format']=FORMATS.get(t['fmt'],f'UNKNOWN 0x{t["fmt"]:X}')
        existing=self.db.execute("SELECT t.source FROM textures t JOIN sources s ON s.id=t.source WHERE s.kind='payload' AND json_extract(t.data,'$.payload_sha256')=? LIMIT 1",(sha,)).fetchone()
        sid=existing[0] if existing else identity('payload',sha)
        self._replace(sid,path,'','payload',fingerprint(path),[t],[])

    def query(self,search='',linked=None,fmt='',confidence='',min_size=0,order='name',descending=False,limit=300,offset=0):
        joins=' FROM textures t JOIN sources s ON t.source=s.id '
        clauses=["s.status='Success'",'t.width>=?','t.height>=?'];args=[min_size,min_size]
        if search:
            # 2026-10-30 (review): escape LIKE wildcards so a search for
            # "100%" finds the literal name, not "100" plus anything.
            like=search.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
            clauses.append('''(t.name LIKE ? ESCAPE '\\' OR t.key LIKE ? ESCAPE '\\' OR s.path LIKE ? ESCAPE '\\' OR s.inner_path LIKE ? ESCAPE '\\' OR
              EXISTS(SELECT 1 FROM bindings b WHERE b.key=t.key AND (b.material LIKE ? ESCAPE '\\' OR b.slot LIKE ? ESCAPE '\\' OR b.data LIKE ? ESCAPE '\\')))''')
            args += ['%'+like+'%']*7
        if linked:
            clauses.append('EXISTS(SELECT 1 FROM bindings b WHERE b.key=t.key AND b.source=?)');args.append(linked)
        if fmt: clauses.append('t.format=?');args.append(fmt)
        if confidence: clauses.append('t.confidence=?');args.append(confidence)
        where=' WHERE '+' AND '.join(clauses)
        total=self.db.execute('SELECT count(*)'+joins+where,args).fetchone()[0]
        sort={'name':'t.name','key':'t.key','width':'t.width*t.height','format':'t.format','confidence':'t.confidence','source':'s.path'}.get(order,'t.name')
        rows=self.db.execute('SELECT t.*,s.path,s.inner_path,s.kind,s.fingerprint'+joins+where+' ORDER BY '+sort+(' DESC' if descending else ' ASC')+',t.id LIMIT ? OFFSET ?',args+[min(limit,1000),offset]).fetchall()
        return [dict(r) for r in rows],total

    def texture(self,tid):
        r=self.db.execute('SELECT t.*,s.path,s.inner_path,s.kind,s.fingerprint FROM textures t JOIN sources s ON t.source=s.id WHERE t.id=?',(tid,)).fetchone()
        if not r: raise ValueError('Texture no longer indexed')
        return dict(r)

    def bindings(self,sid):
        return [dict(r) for r in self.db.execute('SELECT * FROM bindings WHERE source=? ORDER BY material,slot',(sid,))]

    def named_materials(self,sid,names):
        """Read exact named materials on demand without changing the catalog.

        Returns the same row shape as ``bindings()`` so the normal material
        builder, texture picker and parameter reader can be reused unchanged.
        """
        row=self.db.execute('SELECT path,inner_path,kind FROM sources WHERE id=?',(sid,)).fetchone()
        if not row:
            return {}
        if row['kind']=='archive':
            with closing(Archive(row['path'])) as a:
                found=PakView(a.entry(row['inner_path'])).named_materials(names)
        else:
            with closing(LocalReader(row['path'])) as r:
                found=PakView(r).named_materials(names)
        out={}
        for base,bindings in found.items():
            rows=[]
            for b in bindings:
                bid=identity('named-material',sid,b['material_addr'],b['descriptor'])
                rows.append(dict(id=bid,source=sid,key=b['key'],material=b['material'],
                                 slot=b['fetch'],role=b['role'],data=json.dumps(b)))
            out[base]=rows
        return out

    def assets(self):
        return [dict(r) for r in self.db.execute('SELECT DISTINCT s.* FROM sources s JOIN bindings b ON s.id=b.source ORDER BY s.path,s.inner_path')]

    def candidates(self,binding):
        """Every indexed copy of a key, any confidence (UI listing)."""
        key=(binding['key'] or '').strip()
        if not key or key in ('0x0000000000000000','0','0x0'):
            return []
        return [self.texture(r[0]) for r in
                self.db.execute('SELECT id FROM textures WHERE key=?',(key,))]

    def candidates_by_key(self,key):
        """Exact texture identity: the game's own 64-bit texture key.

        Measured on 2026-11-01 over all 49 ``texturedict3/*.pak`` of the
        installed game (60,561 keys): every key occurs exactly ONCE, so
        resolution and format are properties of the key, not of the art path.
        The inline copy inside an actor PAK carries the same key as its
        dictionary master (verified on 5,387 inline textures of 200 actor97
        PAKs: 0 keys unresolved, 0 cases where the master was smaller).

        This is also what keeps a mod out of a game export: a modded 4K copy
        of the same art path has a DIFFERENT key (measured on DinaNude.psarc:
        dina-arms-roughness 4096 has key 0xE929C8234E4F02AF, the shipped
        1024 has 0x093109BACA92A844), so path matching picked the mod while
        key matching cannot.
        """
        key=(key or '').strip()
        if not key or key in ('0x0000000000000000','0','0x0'):
            return []
        rows=self.db.execute('''SELECT t.id FROM textures t JOIN sources s ON t.source=s.id
            WHERE t.key=? AND s.status='Success' AND t.confidence='Confirmed'
            ORDER BY t.width*t.height DESC''',(key,)).fetchall()
        return [t for t in (self._live(self.texture(r[0])) for r in rows) if t]

    def _live(self,t):
        from os.path import exists
        # Skip sources whose file vanished (game moved between drives) so dead
        # copies never win the resolution pick.
        if t.get('kind')=='archive' and t.get('inner_path') and not exists(t['path']):
            return None
        return t

    def source_origin(self,sid):
        """Origin of a binding's own source ('game' or 'mod')."""
        cache=self.__dict__.setdefault('_origin_cache',{})
        if sid not in cache:
            row=self.db.execute('SELECT path FROM sources WHERE id=?',(sid,)).fetchone()
            cache[sid]=origin_of_path(row['path'] if row else '')
        return cache[sid]

    def candidates_for_binding(self,b):
        """Candidates for one material binding, with the rule that produced them.

        Two rules, in this order:

        1. **Key** — exact texture identity (the game's own 64-bit key).
        2. **Origin** — a mod export must see the mod's own copies first, a game
           export must never see a mod's copy. The origin comes from where the
           file lives (``Mods/Source`` vs the game folder), so it also works for
           rows indexed before this rule existed.

        Canonical art path is only a fallback for the 0.11% of bindings whose key
        is not in the index (245 of 225,689 character bindings, 2026-11-01).
        """
        key=_get(b,'key')
        origin=self.source_origin(_get(b,'source'))
        cands=self.candidates_by_key(key)
        if cands:
            own=[c for c in cands if origin_of_path(c.get('path'))==origin]
            if own:
                return own,('key' if len(own)==len(cands) else 'key+origin')
            # A mod may legitimately reuse the game's keys (it replaced only the
            # geometry), so a mod export falls back to the game's copy. A game
            # export never falls back to a mod: that would put someone else's
            # texture into the game's asset.
            if origin=='mod':
                return cands,'key+fallback'
            return [],'key+none'
        data=_get(b,'data')
        if isinstance(data,str):
            try:data=json.loads(data)
            except ValueError:data={}
        ndb=(data or {}).get('ndb') or _get(b,'ndb') or ''
        by_path=self.candidates_by_path(ndb)
        if by_path:
            own=[c for c in by_path if origin_of_path(c.get('path'))==origin]
            if own:
                return own,'path+origin'
            if origin=='mod':
                return by_path,'path'
            return [],'path+none'
        return [],'none'

    def larger_siblings(self,t):
        """Bigger files that share this texture's art path but are a DIFFERENT asset.

        Example: ``ellie-head-color`` ships at 2048 and at 1024 under two
        different keys; a material that names the 1024 one uses 1024, because
        the 2048 one is another resource (different key), not a higher mip.
        Reporting it keeps "why is this 1K when a 2K file exists" answerable
        without silently substituting art.
        """
        canon=t.get('canon') or canonical_path(t.get('name') or '')
        if not canon:
            return []
        area=int(t['width'])*int(t['height'])
        origin=origin_of_path(t.get('path'))
        rows=self.db.execute('''SELECT t.id FROM textures t JOIN sources s ON t.source=s.id
            WHERE t.canon=? AND t.confidence='Confirmed' AND t.width*t.height>?
            ORDER BY t.width*t.height DESC''',(canon,area)).fetchall()
        out=[]
        for r in rows:
            sib=self._live(self.texture(r[0]))
            # Never promote across the game/mod line: a mod's bigger file is not
            # a higher-resolution version of the game's texture.
            if sib and sib.get('key')!=t.get('key') and origin_of_path(sib.get('path'))==origin:
                out.append(sib)
        return out

    def candidates_by_path(self,ndb_path):
        """Canonical art path across ALL indexed sources (fallback only).

        Kept for bindings without a resolvable key and for the texture browser.
        Never use it as the primary rule: the same art path can exist at several
        resolutions with different keys (635 such paths in sp-common alone), and
        a mod that replaces a texture keeps the path but changes the key.
        """
        canon=canonical_path(ndb_path or '')
        if not canon:
            return []
        rows=self.db.execute('''SELECT t.id FROM textures t JOIN sources s ON t.source=s.id
            WHERE t.canon=? AND s.status='Success' AND t.confidence='Confirmed'
            ORDER BY t.width*t.height DESC''',(canon,)).fetchall()
        out=[]
        for r in rows:
            t=self._live(self.texture(r[0]))
            if t:
                out.append(t)
        return out

    def select(self,bid,tid,role,normal_y='stored',alpha='OPAQUE'):
        b=self.db.execute('SELECT * FROM bindings WHERE id=?',(bid,)).fetchone()
        t=self.texture(tid)
        if b is None or b['key']!=t['key']:
            raise ValueError('Candidate key must match the selected material binding')
        if role not in ('BaseColor','Normal','Roughness','AO','UNASSIGNED') or normal_y not in ('stored','flip') or alpha not in ('OPAQUE','MASK','BLEND'):
            raise ValueError('Unsupported material choice')
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO choices VALUES(?,?,?,?,?)',(bid,tid,role,normal_y,alpha))

    def reset_choice(self,bid):
        with self.db:
            self.db.execute('DELETE FROM choices WHERE binding=?',(bid,))

    def assignment(self,b):
        manual=self.db.execute('SELECT * FROM choices WHERE binding=?',(b['id'],)).fetchone()
        if manual:
            if manual['role']=='UNASSIGNED': return None
            try:chosen=self.texture(manual['texture'])
            except ValueError:return None  # Stale manual choice must never silently fall back.
            return {'texture':chosen,'role':manual['role'],
                    'normal_y':manual['normal_y'],'alpha':manual['alpha'],'reason':'Explicit manual choice','manual':True}
        # 2026-11-01: automatic assignment is key-first. The binding names a
        # 64-bit texture key; the inline copy in the actor PAK and the
        # dictionary master share it, so the master is found exactly instead of
        # "the biggest file with a similar path". Path matching stays only as a
        # fallback and is reported as such.
        data=json.loads(b['data'])
        # 2026-10-25 agent3: derive the role from the fetch-slot name so rows
        # indexed before a ROLES extension still resolve (no reindex needed).
        role=ROLES.get(b['slot'], b['role'])
        if role in ('BaseColor','Normal','AO','Roughness','Iris','Transparency') and data.get('ndb'):
            cands,match=self.candidates_for_binding(b)
            if cands:
                # Maximum shipped resolution wins; the same-PAK inline copy is a
                # 64x64 placeholder, the texturedict3 master is the real asset.
                t=max(cands,key=lambda x:(x['width']*x['height'],x['source']==b['source']))
                reason=('Texture key match; the dictionary master shares the key with '
                        'the inline copy, maximum shipped resolution selected'
                        if match=='key' else
                        'Texture key match within the same origin (game/mod kept apart)'
                        if match=='key+origin' else
                        'Texture key match, but this origin does not ship the texture; '
                        'the other origin is used'
                        if match=='key+fallback' else
                        'Canonical art path match within the same origin'
                        if match=='path+origin' else
                        'No key match in the index; canonical art path fallback, '
                        'maximum resolution selected'
                        if match=='path' else
                        'Texture belongs to the other origin (game/mod kept apart)')
                return {'texture':t,'role':role,'normal_y':'stored','alpha':'OPAQUE',
                        'reason':reason,'match':match,'manual':False}
        return None


def read_payload(t):
    d=json.loads(t['data'])
    if fingerprint(t['path'])!=t['fingerprint']:
        raise ValueError('Source changed since indexing; reindex before decoding')
    if t['kind']=='archive':
        with closing(Archive(t['path'])) as a:
            raw=a.entry(t['inner_path']).read(d['offset'],d['size'])
    else:
        with closing(LocalReader(t['path'])) as r:
            raw=r.read(d['offset'],d['size'])
    sha=hashlib.sha256(raw).hexdigest()
    if d.get('payload_sha256') and sha!=d['payload_sha256']:
        raise ValueError('Payload SHA-256 mismatch')
    return raw,sha


def image_for(t,normal_y='stored'):
    raw,sha=read_payload(t)
    d=json.loads(t['data'])
    im=decode(raw,t['width'],t['height'],d['fmt'],normal_y)
    return im,sha


def index_paths(db_path,paths,progress=None,cancel=None,log=None,force=False):
    result=dict(ok=0,errors=[],skipped=0,files=0)
    with closing(Catalog(db_path)) as cat:
        for path in paths:
            if cancel and cancel(): break
            path=Path(path)
            try:
                if path.suffix.lower()=='.psarc':
                    with closing(Archive(path)) as a:
                        names=[n for n in a.names() if n.lower().endswith('.pak')]
                        result['files']+=len(names)
                        for i,name in enumerate(names):
                            if cancel and cancel(): break
                            try:
                                _,changed=cat.index_reader(path,name,a.entry(name),'archive',force)
                                result['ok']+=1
                                result['skipped']+=not changed
                            except Exception as ex:
                                result['errors'].append(f'{path.name}!/{name}: {ex}')
                                if log: log('WARNING',result['errors'][-1])
                            if progress: progress(i+1,len(names),f'{path.name} / {name}')
                else:
                    result['files']+=1
                    with closing(LocalReader(path)) as r:
                        _,changed=cat.index_reader(path,'',r,force=force)
                    result['ok']+=1
                    result['skipped']+=not changed
                    if progress: progress(result['ok'],len(paths),path.name)
            except Exception as ex:
                result['errors'].append(f'{path}: {ex}')
                if log: log('WARNING',result['errors'][-1])
    result['cancelled']=bool(cancel and cancel())
    if result['cancelled']:
        result['status']='Cancelled'
    elif result['errors'] or (result['ok']==0 and result['files']>0):
        result['status']='Partial' if result['ok'] else 'Failed'
    elif result['files']==0:
        # Ran correctly but found nothing indexable (e.g. shader-only archive).
        # This is an honest empty result, not a failure.
        result['status']='Success'
        result['note']='no .pak entries found; nothing to index'
    else:
        result['status']='Success' if result['ok'] else 'Failed'
    return result


def import_research(db_path,root,progress=None,cancel=None,log=None):
    """Import available PAKs and SHA-indexed payloads; tolerate missing/rejected data."""
    root=Path(root)
    paks=[];seen=set()
    def _sha256(path):
        h = hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda: f.read(4 * 1024 * 1024), b''):
                h.update(chunk)
        return h.hexdigest()
    for p in sorted(root.rglob('*.pak')):
        # chunked hashing: dictionary paks reach tens of GiB, read_bytes()
        # used to pull the whole file into memory just to dedupe
        sha = _sha256(p)
        if sha not in seen:
            paks.append(p);seen.add(sha)
    result=index_paths(db_path,paks,progress,cancel,log)
    if result['cancelled']: return result
    seen=set()
    payload_paths={}
    for p in root.rglob('*.bin'):
        payload_paths.setdefault(p.name,[]).append(p)
    with closing(Catalog(db_path)) as cat:
        for meta in sorted(root.rglob('*.json')):
            if meta.name not in ('texture_metadata.json','payload_index_sources02.json'): continue
            rows=json.loads(meta.read_text(encoding='utf-8'))
            for i,r in enumerate(rows):
                if cancel and cancel():
                    result['cancelled']=True;result['status']='Cancelled';return result
                try:
                    if meta.name=='texture_metadata.json':
                        p=meta.parent.parent/r['payload_file']
                        info=dict(key=r['hash'],sha256=r['payload_sha256'],size=r['payload_bytes'],
                            width=r['width'],height=r['height'],fmt=int(r['fmt_code'],16),mips=r['mips'],
                            path=next((x.get('dict_path') or x.get('local_path') for x in r['associations']),''),
                            dictionary=r.get('dictFile'),claimed_source=r.get('primary_src'))
                    else:
                        p=meta.parent/r['file']
                        info=dict(key=r['hash'],sha256=r['sha256'],size=r['bytes'],width=r['w'],height=r['h'],
                            fmt=int(r['fmt'],16),mips=r['mips'],path=r['path'],dictionary=r['dictFile'])
                    if info['sha256'] in seen: continue
                    if not p.exists():
                        matches=[v for v in payload_paths.get(p.name,[]) if hashlib.sha256(v.read_bytes()).hexdigest()==info['sha256']]
                        if matches:
                            p=matches[0]
                            if log: log('INFO','Relocated research payload by exact SHA-256: '+p.name)
                    cat.import_payload(p,info,meta)
                    seen.add(info['sha256']);result['ok']+=1;result['files']+=1
                except Exception as ex:
                    result['errors'].append(f'{meta.name} {r.get("hash")}: {ex}')
                if progress: progress(i+1,len(rows),'Verify research payload '+r.get('hash',''))
    result['status']='Partial' if result['errors'] and result['ok'] else 'Failed' if result['errors'] else 'Success'
    return result
