# PROVENANCE: vendored verbatim from
#   C:\TLOUKIT\ASTRA ULTRA HIGH OUTPUT\work\astra_convert.py
#   (sha256 a84773532b0f5fb41c876229661b40f99800db6e548eee09395c7102290f4192, 2026-10-10).
# 2026-10-24 TLOUKIT additions (marked inline, verified on the mod
#   ellie_nude_vanilla.psarc): mod-repacked PAKs may zero nv/ni in the submesh
#   descriptor. nv is recovered from the positional stream header. ni is
#   recovered only when the next relocated payload boundary, triangle
#   alignment, vertex coverage, terminal triangle, and edge lengths agree;
#   otherwise the submesh is explicitly skipped. Mod PAKs may also store
#   uncompressed skinning (unknown==1: interleaved f32 weight + u32 joint pairs).
#   The original ASTRA copy in "ASTRA ULTRA HIGH OUTPUT" is untouched.
# No other logic changes; CLI kept working:
#   python app\vendor\astra_convert.py <src-paks-dir> <out-dir>
# GUI uses the same functions via app\glb_export.py.
"""Auditable ASTRA / TLOU2 PC PAK decoder. No Blender or Noesis dependency.

Only the observed 0xA79 / GEOMETRY_1 v57 / 192-byte descriptor layout is supported.
Format references: alphaZomega nd_pak.bt, fmt_nd_pak; Speclizer/Chandler PC fork.
This implementation reads the source inverse bind matrices for EVERY bone.
"""
import argparse, bisect, collections, hashlib, json, math, pathlib, re, struct
import numpy as np

class Pak:
    def __init__(self,path):
        self.path=pathlib.Path(path); self.d=self.path.read_bytes()
        h=self.unpack('11I',0)
        if h[0]!=0xa79: raise ValueError('Unsupported PAK header')
        self.pages=[self.unpack('III',h[5]+12*i) for i in range(h[4])]
        _,off,n=self.unpack('III',h[7]); self.fix={}
        for i in range(n):
            a,b,o=self.unpack('HHI',off+8*i)
            self.fix[self.pages[a][0]+o]=self.pages[b][0]
        self.items=[]
        for start,size,flags in self.pages:
            for i in range(self.unpack('H',start+18)[0]):
                _,o,_=self.unpack('QII',start+20+i*16)
                addr=start+o; name,typ=self.unpack('QQ',addr)
                self.items.append(dict(offset=addr,page=start,name=self.string(start+name),type=self.string(start+typ)))
    def unpack(self,fmt,off): return struct.unpack_from('<'+fmt,self.d,off)
    def string(self,off):
        assert 0<=off<len(self.d),off
        return self.d[off:self.d.index(b'\0',off)].decode('utf8')
    def ptr(self,off):
        o=self.unpack('Q',off)[0]
        if off in self.fix: return o+self.fix[off]
        if o: raise ValueError(f'Unresolved pointer at {off:x}: {o:x}')
        return 0
    def array(self,off,dtype,count,shape=None):
        arr=np.frombuffer(self.d,dtype=dtype,count=count,offset=off).copy()
        return arr.reshape(shape) if shape else arr
    def skeleton(self):
        """Best JOINT_HIERARCHY of this PAK.

        2026-10-29: some skeleton PAKs ship **two** hierarchies. The guitar
        free-play rigs (`world-guitar-freeplay.psarc :: joel-guitar-player-skel`,
        `gustavo-guitar-player-skel`) carry the 1074-joint character rig plus a
        13-joint stub whose SRT and inverse binds disagree by 1.0. The old
        `assert len(items)==1` rejected the whole PAK, the preset fell back to
        `joel-skel.pak` (893 bones), the bone-count check refused every mesh and
        the preset exported 0 of 5 PAKs. Each hierarchy is now parsed on its own;
        invalid ones are dropped and the largest valid one wins. `hierarchies`
        records how many the PAK had so the caller can report it.
        """
        items=[x for x in self.items if x['type']=='JOINT_HIERARCHY']
        if not items: return None
        if len(items)==1:
            return self._skeleton_at(items[0])
        best=None; rejected=[]
        for it in items:
            try:
                sk=self._skeleton_at(it)
            except Exception as ex:
                rejected.append(f'{type(ex).__name__}: {ex}')
                continue
            if best is None or len(sk['names'])>len(best['names']):
                best=sk
        if best is None:
            raise AssertionError(('no usable JOINT_HIERARCHY', rejected))
        best['hierarchies']=len(items)
        best['rejected_hierarchies']=rejected
        return best

    def _skeleton_at(self, item):
        o=item['offset']+48; n=self.unpack('I',o+20)[0]
        x=self.ptr(o+32); names=self.ptr(o+56)
        hdr=self.unpack('4H10I',x+16); assert hdr[0]==n
        hp=x+hdr[-1]; hp+=self.unpack('I',hp+20)[0]
        parents=self.array(hp,'<i4',n*4,(n,4))[:,1]
        ns=[self.string(self.ptr(names+16*i+8)) for i in range(n)]
        assert len(set(ns))==n
        ibm=np.tile(np.eye(4),(n,1,1))
        ibm[:,:3,:]=self.array(x+hdr[8],'<f4',n*12,(n,3,4))
        assert np.isfinite(ibm).all()
        bind=np.linalg.inv(ibm)
        local=bind.copy()
        for i,parent in enumerate(parents):
            assert -1<=parent<n and parent!=i
            seen={i}; j=int(parent)
            while j>=0:
                assert j not in seen,('cycle',i,j)
                seen.add(j); j=int(parents[j])
            if parent>=0: local[i]=ibm[parent]@bind[i]
        # Independently verify directly indexed primary SRT transforms.
        srt=self.array(x+hdr[6],'<f4',hdr[1]*12,(hdr[1],12))
        primary_count=self.unpack('I',o+28)[0]
        errs=[]
        for i,t in enumerate(srt[:primary_count]):
            mat=np.eye(4); mat[:3,:3]=quat_matrix(t[4:8])@np.diag(t[:3]); mat[:3,3]=t[8:11]
            errs.append(float(np.max(np.abs(mat-local[i]))))
        # 2026-10-27: a modded rig may move a couple of *helper* bones without
        # rewriting the inverse bind matrices. Dina's dina-skel.pak differs on
        # exactly 2 of 91 primary joints (r_hip_/r_thigh_knife_holster_attach_
        # mover_offset, error 30.0 each) and the old blanket assert threw the
        # whole skeleton away, so every Dina mesh was skipped as "Needs
        # skeleton". The IBMs stay authoritative (they are what the mesh skin
        # binds against); a small, bounded mismatch is recorded instead.
        mismatch=[i for i,e in enumerate(errs) if e>=1e-3]
        if len(mismatch)>max(4, int(0.02*max(len(errs),1))):
            raise AssertionError(('SRT/inverse bind mismatch',max(errs),len(mismatch)))
        return dict(name=self.path.stem,names=ns,parents=parents,ibm=ibm,bind=bind,local=local,
                    source=self.path.name,primary_srt_error=max(errs,default=0),
                    srt_mismatch=[ns[i] for i in mismatch],
                    srt_mismatch_error=float(max((errs[i] for i in mismatch),default=0.0)),
                    determinant_range=[float(np.linalg.det(m[:3,:3])) for m in ibm],
                    raw_srt_count=int(hdr[1]))
    def stream(self,s,*,component_bit_order='lsb'):
        """Decode one vertex stream.

        ``component_bit_order`` is normally ``lsb`` (the original ASTRA behavior).
        The ``msb`` option is reserved for the data-driven 47-bit mod fallback
        documented below; all other call sites retain the default byte-for-byte
        behavior.
        """
        if component_bit_order not in ('lsb','msb'):
            raise ValueError(f'unsupported component bit order: {component_bit_order}')
        off=self.ptr(s); n,bits,size=self.unpack('3I',s+8)
        typ,flags,stride,fmt,*widths=self.unpack('8B',s+20)
        scale=np.array(self.unpack('4f',s+32)); bias=np.array(self.unpack('4f',s+48))
        assert off+size<=len(self.d)
        meta=dict(type=typ,n=n,bits=bits,size=size,widths=widths,format=fmt)
        if typ in (64,65,75,76):
            assert sum(widths)==bits
            # Each component is an unsigned little-endian bitfield, tightly packed.
            raw=np.frombuffer(self.d,dtype=np.uint8,count=size,offset=off)
            bitvec=np.unpackbits(raw,bitorder='little')[:n*bits].reshape(n,bits)
            out=np.zeros((n,4),dtype=np.float64); cur=0
            for k,w in enumerate(widths):
                if w:
                    if component_bit_order=='lsb':
                        bit_weights=np.uint64(1)<<np.arange(w,dtype=np.uint64)
                    else:
                        bit_weights=np.uint64(1)<<np.arange(w-1,-1,-1,dtype=np.uint64)
                    vals=bitvec[:,cur:cur+w].astype(np.uint64)@bit_weights
                    out[:,k]=vals*scale[k]+bias[k]
                else: out[:,k]=bias[k]
                cur+=w
            return out,meta
        if typ in (1,11,12):
            return self.array(off,'<f2',n*2,(n,2)).astype(np.float64),meta
        if typ==0:
            return self.array(off,'<f4',n*3,(n,3)).astype(np.float64),meta
        return None,meta
    def meshes(self):
        out=[]
        # 2026-10-24 TLOUKIT addition: per-submesh decode failures are isolated
        # here instead of failing the whole PAK; export_paks_to_glb reports them.
        self.partial_skips=[]
        # 2026-10-27 TLOUKIT: how each zero-ni submesh count was recovered.
        self.mod_ni_proofs=[]
        # 2026-10-27: descriptors that failed the first pass, retried against
        # the other vertex streams of the same PAK.
        self._failed_descriptors=[]
        for it in self.items:
            if it['type']!='GEOMETRY_1': continue
            o=it['offset']+48
            version,fg,count,lods=self.unpack('4I',o)
            assert version==57,('unsupported geometry',version)
            start=self.ptr(o+40)
            for i in range(count):
                a=start+192*i
                try:
                    out.append(self._decode_submesh(start,i))
                # 2026-11-01 TLOUKIT: struct.error does not inherit ValueError,
                # so a truncated descriptor aborted the whole meshes() pass and
                # lost every already-decoded submesh of the PAK. Catch it beside
                # the other expected failure modes; reporting stays unchanged.
                except (AssertionError,ValueError,struct.error) as ex:
                    try:
                        name=self.string(self.ptr(a+32)).split('|')[-1]
                    except (AssertionError,ValueError,struct.error):
                        name=f'submesh {i}'
                    self.partial_skips.append((name,f'{type(ex).__name__}: {str(ex)[:180]}'))
                    self._failed_descriptors.append((a,i,name))
        # 2026-10-27: a descriptor whose stream pointer points at a decoy can
        # still be re-attached to the real stream (see _recover_foreign).
        if self._failed_descriptors and out:
            self._recover_foreign_streams(out)
        return out

    def _position_stream_for_aabb(self,streams,ns,stored_bbox):
        """Choose only an AABB-proven component-bit interpretation.

        2026-10-24 agent2: the supplied mod PAK contains a small family of
        47-bit (16/17/14) position streams whose component fields are read in
        the opposite significance order from ordinary ASTRA streams. Their
        descriptors do not tag the difference. Do not guess from names: retain
        the original mode unless its bbox is substantially wrong and the
        alternate interpretation fits the descriptor bbox within 5 mm.
        This is deliberately limited to 47-bit type-64 positions so vanilla
        26-bit Ellie and ASTRA 48-bit Joel streams are unchanged.
        """
        for j in range(ns):
            desc=streams+64*j
            typ=self.unpack('B',desc+20)[0]
            if typ not in (0,64):
                continue
            decoded,meta=self.stream(desc)
            if decoded is None or meta['n']<=0:
                continue
            selected_order='lsb'
            if typ==64 and meta['bits']==47 and meta['widths']==[16,17,14,0]:
                default_bbox=np.stack((decoded[:,:3].min(axis=0),decoded[:,:3].max(axis=0)))
                default_error=float(np.max(np.abs(default_bbox-stored_bbox)))
                if default_error>0.01:
                    alternate,alternate_meta=self.stream(desc,component_bit_order='msb')
                    alternate_bbox=np.stack((alternate[:,:3].min(axis=0),alternate[:,:3].max(axis=0)))
                    alternate_error=float(np.max(np.abs(alternate_bbox-stored_bbox)))
                    if alternate_error<=0.005 and alternate_error<default_error*0.1:
                        decoded,meta=alternate,alternate_meta
                        selected_order='msb'
            return desc,decoded,meta,selected_order
        return None,None,None,'lsb'

    # 2026-10-24 agent: recover a zeroed mod-PAK index count conservatively.
    # When agent2 has proved an alternate 47-bit position interpretation from
    # the descriptor AABB, use those positions for edge-length validation too.
    # 2026-10-27 TLOUKIT: graded recovery for community-repacked PAKs whose
    # payloads do not end at the next pointer target (821/900 repacker emits
    # merged partitions, alias descriptors and prefix-shared index buffers).
    # Modes, most to least strict — first proven hit wins:
    #   spanfill-strict  candidate range ends <=16 B before the next pointer
    #                    target and indices cover exactly nv vertices.
    #   spanfill-subset  same range; indices may cover a subset of the stream
    #                    vertices (repackers emit prefix-shared buffers).
    #   plateau-full     true buffer ends before the next pointer target; the
    #                    largest candidate covering exactly nv vertices whose
    #                    +3 extension fails (ground-truth verified: the
    #                    calibration "ambiguous" mesh recovers byte-exact).
    #   plateau-subset   as plateau-full but coverage may be a subset; the
    #                    candidate must still be >= nv so junk cannot pass.
    def _gate_indices(self, indices, nv, positions, max_area=None):
        """Return (uniq_size, geometry_ok) for one candidate index buffer.

        geometry_ok = valid tail triangle, finite non-degenerate tail area,
        no edge longer than 0.5 m and (when ``max_area`` is given) a coherent
        total surface area.

        2026-10-27 performance: the recovery scans ~180 k candidates on a
        116 MB jacket PAK. Profiling showed 51 s in ``np.unique`` hashing and
        26 s in three full-length ``np.linalg.norm`` passes, while most
        candidates die on the tail triangle. The checks are therefore ordered
        cheapest-first (tail -> sampled edges -> full squared edges ->
        bincount coverage), which preserves the exact acceptance rule: the
        sample can only reject a buffer that would also fail the full test.
        """
        if int(indices.max(initial=0)) >= nv:
            return -1, False
        triangles = indices.reshape(-1, 3)
        tail = triangles[-1].astype(np.int64, copy=False)
        if tail[0] == tail[1] or tail[1] == tail[2] or tail[0] == tail[2]:
            return -1, False
        tail_pos = positions[tail]
        cross = np.cross(tail_pos[1] - tail_pos[0], tail_pos[2] - tail_pos[0])
        cross_sq = float(cross @ cross)
        if not math.isfinite(cross_sq) or cross_sq <= 4e-24:
            return -1, False
        tris = triangles.astype(np.int64, copy=False)
        step = max(1, len(tris) // 64)
        if step > 1 and not self._edges_within(tris[::step], positions):
            return -1, False
        if not self._edges_within(tris, positions):
            return -1, False
        if max_area is not None:
            # 2026-10-27: garbage indices produce a coherent-looking vertex
            # count but an impossible surface. Measured on the shipped data:
            # every correct mesh (vanilla arms/body/head/jacket and the mod's
            # 37 good submeshes) lands at area/diag^2 <= 1.47; every broken
            # recovery is >= 28. Limit 5.0 keeps a 3x margin on both sides.
            p0 = positions[tris[:, 0]]
            p1 = positions[tris[:, 1]]
            p2 = positions[tris[:, 2]]
            area = 0.5 * float(np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1).sum())
            if not math.isfinite(area) or area > max_area:
                return -1, False
        # Coverage last: bincount is linear and has no sort/hash overhead.
        uniq = int(np.count_nonzero(np.bincount(indices, minlength=nv)))
        return uniq, True

    @staticmethod
    def _edges_within(tris, positions, limit_sq=0.25):
        """True when every triangle edge is at most sqrt(limit_sq) metres."""
        p0 = positions[tris[:, 0]]
        p1 = positions[tris[:, 1]]
        p2 = positions[tris[:, 2]]
        d1 = p1 - p0
        d2 = p2 - p1
        d3 = p0 - p2
        sq = np.maximum(np.einsum('ij,ij->i', d1, d1),
                        np.maximum(np.einsum('ij,ij->i', d2, d2),
                                   np.einsum('ij,ij->i', d3, d3)))
        worst = float(sq.max(initial=0.0))
        return math.isfinite(worst) and worst <= limit_sq

    def _position_variants(self, nv, streams, ns, positions_override,
                           position_desc, position_order, alternate_allowed=True):
        """AABB-selected positions first, then (only if unproven) the other order.

        2026-10-27: when the descriptor bbox already proves one bit order, the
        opposite order must NOT be offered as a fallback. On
        ``hybrid_LODShape0_top_p1`` the proven msb decode rejects the recovered
        ni (area/diag^2 751), while the *wrong* lsb decode makes the same
        garbage buffer look coherent — the fallback then won and produced the
        shredded mesh. The alternate stays available only for descriptors whose
        bbox is zeroed or does not match either order.
        """
        variants = []
        if positions_override is not None and positions_override.shape == (nv, 3) \
                and np.isfinite(positions_override).all():
            variants.append((positions_override, position_order or 'lsb'))
        if position_desc is not None and alternate_allowed:
            alt = 'msb' if (position_order or 'lsb') == 'lsb' else 'lsb'
            try:
                decoded, meta = self.stream(position_desc, component_bit_order=alt)
            except (ValueError, AssertionError):
                decoded = None
            if decoded is not None and meta['n'] == nv:
                pos = decoded[:, :3]
                if pos.shape == (nv, 3) and np.isfinite(pos).all() and not any(
                        np.array_equal(pos, q) for q, _ in variants):
                    variants.append((pos, alt))
        return variants

    def _infer_mod_index_count(self, faces_ptr, nv, streams, ns, positions_override=None,
                               position_desc=None, position_order='lsb',
                               alternate_allowed=True):
        if not (0 < faces_ptr < len(self.d)) or not (0 < nv <= 65536):
            return None, None

        targets = getattr(self, "_resolved_pointer_targets", None)
        if targets is None:
            found = set()
            for field, base in self.fix.items():
                raw = self.unpack('Q', field)[0]
                if not raw:
                    continue
                target = raw + base
                if 0 < target < len(self.d):
                    found.add(target)
            targets = sorted(found)
            self._resolved_pointer_targets = targets
        target_i = bisect.bisect_right(targets, faces_ptr)
        if target_i >= len(targets):
            return None, None
        next_payload = targets[target_i]
        span = next_payload - faces_ptr
        if span <= 0 or span > 2 * 200000 + 16:
            return None, None

        variants = self._position_variants(nv, streams, ns, positions_override,
                                           position_desc, position_order,
                                           alternate_allowed)
        if not variants:
            return None, None

        max_count = min(200000, span // 2)
        max_count -= max_count % 3
        if max_count < 3:
            return None, None

        def read(candidate):
            try:
                return self.array(faces_ptr, '<u2', candidate)
            except (ValueError, AssertionError):
                return None

        def _area_limit(positions):
            diag = float(np.linalg.norm(positions.max(axis=0) - positions.min(axis=0)))
            return 5.0 * diag * diag if diag > 0 else None

        # A: spanfill-strict — unchanged original semantics (gap <= 16, uniq == nv).
        for positions, tag in variants:
            max_area = _area_limit(positions)
            for candidate in range(max_count, 0, -3):
                gap = span - candidate * 2
                if gap > 16:
                    break
                if gap < 0 or gap % 2:
                    continue
                indices = read(candidate)
                if indices is None:
                    continue
                uniq, geo_ok = self._gate_indices(indices, nv, positions, max_area)
                if geo_ok and uniq == nv:
                    return int(candidate), f'spanfill-strict:{tag}'
        # B: spanfill-subset — same candidate range, subset coverage allowed.
        for positions, tag in variants:
            max_area = _area_limit(positions)
            for candidate in range(max_count, 0, -3):
                gap = span - candidate * 2
                if gap > 16:
                    break
                if gap < 0 or gap % 2 or candidate < nv:
                    continue
                indices = read(candidate)
                if indices is None:
                    continue
                uniq, geo_ok = self._gate_indices(indices, nv, positions, max_area)
                if geo_ok and uniq <= nv:
                    return int(candidate), f'spanfill-subset:{tag}'
        # C+D in one scan pass per position variant: plateau-full wins as soon
        # as its gates pass; plateau-subset is only a fallback recorded on the
        # way down and returned if no full-coverage candidate exists. Junk is
        # excluded by candidate >= nv plus the +3 boundary requirement.
        for positions, tag in variants:
            max_area = _area_limit(positions)
            fallback = None
            for candidate in range(max_count, nv - 1, -3):
                if candidate * 2 > span:
                    continue
                indices = read(candidate)
                if indices is None:
                    continue
                uniq, geo_ok = self._gate_indices(indices, nv, positions, max_area)
                if not geo_ok:
                    continue
                if uniq == nv:
                    nxt = read(candidate + 3) if (candidate + 3) * 2 <= span else None
                    nxt_ok = False
                    if nxt is not None:
                        nxt_uniq, nxt_geo = self._gate_indices(nxt, nv, positions, max_area)
                        nxt_ok = nxt_geo and nxt_uniq == nv
                    if not nxt_ok:
                        return int(candidate), f'plateau-full:{tag}'
                elif fallback is None and candidate >= nv:
                    nxt = read(candidate + 3) if (candidate + 3) * 2 <= span else None
                    nxt_ok = False
                    if nxt is not None:
                        nxt_uniq, nxt_geo = self._gate_indices(nxt, nv, positions, max_area)
                        nxt_ok = nxt_geo and nxt_uniq <= nv
                    if not nxt_ok:
                        fallback = (int(candidate), f'plateau-subset:{tag}')
            if fallback is not None:
                return fallback
        return None, None

    def _alias_ni_for(self, faces_ptr, nv, skin_ptr, streams_ptr=None):
        """Byte-provable duplicate descriptors: the 821/900 repacker emits
        zeroed alias submeshes that share faces_ptr, vertex count and skin
        header with an intact sibling; the sibling's ni is then a fact, not a
        guess.

        2026-10-27: sharing faces_ptr and nv is NOT enough. ``hardware_p0``
        shares the body's index buffer byte-for-byte (same faces_ptr, same
        nv=8895) but has its own vertex stream — the element-wise position
        difference is 0.34 m median, so applying the sibling's ni produced a
        shredded mesh (area/diag^2 = 643 against 1.5 for every correct mesh).
        The vertex-stream pointer must match as well."""
        cache = getattr(self, "_alias_by_faces", None)
        if cache is None:
            cache = {}
            for it in self.items:
                if it['type'] != 'GEOMETRY_1':
                    continue
                o = it['offset'] + 48
                try:
                    count = self.unpack('4I', o)[2]
                    base = self.ptr(o + 40)
                except (ValueError, AssertionError, struct.error):
                    continue
                for i in range(count):
                    a2 = base + 192 * i
                    try:
                        nv2, ni2 = self.unpack('2I', a2 + 136)
                        fp2 = self.ptr(a2 + 64)
                        sk2 = self.ptr(a2 + 88)
                    except (ValueError, AssertionError, struct.error):
                        continue
                    if nv2 and ni2 and 0 < fp2 < len(self.d):
                        nw2 = self.unpack('4I', sk2)[1] if sk2 else None
                        try:
                            st2 = self.ptr(a2 + 48)
                        except (ValueError, AssertionError, struct.error):
                            st2 = None
                        cache.setdefault(fp2, (nv2, ni2, nw2, st2))
            self._alias_by_faces = cache
        meta = cache.get(faces_ptr)
        if not meta or meta[0] != nv:
            return None
        if streams_ptr is not None and meta[3] is not None and meta[3] != streams_ptr:
            return None
        own_nw = self.unpack('4I', skin_ptr)[1] if skin_ptr else None
        if meta[2] is not None and own_nw is not None and meta[2] != own_nw:
            return None
        return int(meta[1])

    @staticmethod
    def _trim_incoherent_tail(triangles, positions, limit_frac=0.10, dense=0.40):
        """Drop a short run of impossible triangles at the end of a buffer.

        2026-10-27: a recovered ni can overshoot into the neighbouring payload.
        On ``growhouse_body_..._shader1_p1`` triangles 12014..12280 of 12280
        span 21 cm while the mesh median is 3.4 mm — that tail is another
        mesh's data. A cut is made only when the offending triangles start in
        the last ``limit_frac`` of the buffer and at least ``dense`` of that
        tail is out of distribution. Boots keep their 38 long sole edges
        (first offender at triangle 992 of 6640, 1% of the tail), so genuinely
        coarse geometry is never cut.
        """
        if len(triangles) < 32:
            return triangles
        P = positions
        T = triangles.astype(np.int64, copy=False)
        d1 = P[T[:, 1]] - P[T[:, 0]]
        d2 = P[T[:, 2]] - P[T[:, 1]]
        d3 = P[T[:, 0]] - P[T[:, 2]]
        sq = np.maximum(np.einsum('ij,ij->i', d1, d1),
                        np.maximum(np.einsum('ij,ij->i', d2, d2),
                                   np.einsum('ij,ij->i', d3, d3)))
        edge = np.sqrt(sq)
        bad = edge > max(8.0 * float(np.median(edge)), 0.05)
        if not bad.any():
            return triangles
        first = int(np.argmax(bad))
        tail = len(edge) - first
        if first < 3 or tail > limit_frac * len(edge):
            return triangles
        if float(bad[first:].mean()) < dense:
            return triangles
        return triangles[:first]

    # ------------------------------------------------------------- foreign streams

    def _pointer_targets(self):
        targets = getattr(self, "_resolved_pointer_targets", None)
        if targets is None:
            found = set()
            for field, base in self.fix.items():
                raw = self.unpack('Q', field)[0]
                if not raw:
                    continue
                target = raw + base
                if 0 < target < len(self.d):
                    found.add(target)
            targets = sorted(found)
            self._resolved_pointer_targets = targets
        return targets

    def _recover_foreign_streams(self, out):
        """Retry failed submeshes against the other vertex streams of this PAK."""
        for a, i, name in list(self._failed_descriptors):
            try:
                rec = self._recover_foreign(a, i, name, out)
            except (AssertionError, ValueError, KeyError):
                rec = None
            if rec is None:
                continue
            out.append(rec)
            self.partial_skips = [s for s in self.partial_skips if s[0] != name]

    @staticmethod
    def _bbox_contains(owner_bbox, stored, pad=0.02):
        lo = np.asarray(owner_bbox[0], dtype=np.float64)
        hi = np.asarray(owner_bbox[1], dtype=np.float64)
        return bool(np.all(lo - pad <= stored[0]) and np.all(stored[1] <= hi + pad))

    def _recover_foreign(self, a, i, name, decoded):
        """Re-attach a submesh whose vertex-stream pointer points at a decoy.

        The 821/900 repacker sometimes writes a descriptor whose streams
        pointer does not belong to its index buffer: the indices are valid, but
        only against a *different* vertex stream of the same PAK. Measured on
        ellie-intergalactic-jacket.pak (LOD0):

            hybrid_LODShape0_top_p1       own stream  area/diag^2 751.9
                                          body shader1_p0 stream  0.14
            hybrid_LODShape0_hardware_p0  own stream            643.2
                                          body shader2 stream     0.64

        A stream is accepted only when the gate passes and the bbox of the
        *referenced* vertices matches this descriptor's own stored bbox. The
        recovered mesh keeps the owner's vertices/UVs/skin (they are the real
        data) and its own triangles, and records ``recovered_stream_of``.

        Candidate lengths are pre-filtered vectorised (tail triangle must be
        non-degenerate with all edges <= 0.5 m and all indices below the
        owner's nv), so the expensive gate only runs on plausible ends.
        """
        faces = self.ptr(a + 64)
        if not (0 < faces < len(self.d)):
            return None
        targets = self._pointer_targets()
        ti = bisect.bisect_right(targets, faces)
        if ti >= len(targets):
            return None
        span = targets[ti] - faces
        if span < 6:
            return None
        stored = np.array(self.unpack('8f', a)).reshape(2, 4)[:, :3]
        try:
            raw = self.array(faces, '<u2', min(span // 2, 300000))
        except (ValueError, AssertionError):
            return None
        raw = raw[:len(raw) - len(raw) % 3]
        if len(raw) < 3:
            return None
        tris = raw.reshape(-1, 3).astype(np.int64, copy=False)
        best = None
        for owner in decoded:
            P = owner['positions']
            nv_o = len(P)
            if nv_o <= int(raw[0]) or not self._bbox_contains(owner['bbox'], stored):
                continue
            lo, hi = np.asarray(owner['bbox'][0]), np.asarray(owner['bbox'][1])
            diag = float(np.linalg.norm(hi - lo))
            max_area = 5.0 * diag * diag if diag > 0 else None
            # Garbage tails can index past this owner's stream; mask them out
            # before gathering so the vectorised pre-filter stays safe.
            below = tris.max(axis=1) < nv_o
            safe = np.where(below[:, None], tris, 0)
            p0 = P[safe[:, 0]]
            p1 = P[safe[:, 1]]
            p2 = P[safe[:, 2]]
            d1 = p1 - p0
            d2 = p2 - p1
            d3 = p0 - p2
            sq = np.maximum(np.einsum('ij,ij->i', d1, d1),
                            np.maximum(np.einsum('ij,ij->i', d2, d2),
                                       np.einsum('ij,ij->i', d3, d3)))
            distinct = ((tris[:, 0] != tris[:, 1]) & (tris[:, 1] != tris[:, 2])
                        & (tris[:, 0] != tris[:, 2]))
            ok = distinct & (sq <= 0.25) & below
            ends = (np.nonzero(ok)[0] + 1) * 3
            for cand in ends[::-1][:64]:
                idx = raw[:int(cand)]
                _uniq, geo = self._gate_indices(idx, nv_o, P, max_area)
                if not geo:
                    continue
                ref = np.unique(idx)
                bb = np.stack((P[ref].min(axis=0), P[ref].max(axis=0)))
                err = float(np.max(np.abs(bb - stored)))
                if err > 0.25:
                    continue
                if best is None or err < best[0]:
                    best = (err, owner, int(cand), bb)
                break
            if best is not None and best[0] <= 0.01:
                break
        if best is None:
            return None
        err, owner, cand, bb = best
        rec = dict(owner)
        rec.update(name=name, source_path=self.string(self.ptr(a + 32)), index=i,
                   triangles=raw[:cand].reshape(-1, 3), bbox=bb.tolist(),
                   bbox_error=err, recovered_stream_of=owner['name'])
        lodmatch = re.search(r'LODShape(\d+)', name)
        if lodmatch:
            rec['lod'] = int(lodmatch.group(1))
        self.mod_ni_proofs.append((name, 'foreign-stream:' + owner['name'], int(cand)))
        return rec

    def _decode_submesh(self,start,i):
        a=start+192*i; fullname=self.string(self.ptr(a+32)); name=fullname.split('|')[-1]
        nv,ni,ns,nd,nb,flag=self.unpack('6I',a+136)
        streams=self.ptr(a+48)
        stored_bbox=np.array(self.unpack('8f',a)).reshape(2,4)[:,:3]
        position_desc,position_data,position_meta,position_order=self._position_stream_for_aabb(streams,ns,stored_bbox)
        if position_meta is not None and position_order!='lsb':
            position_meta=dict(position_meta,component_bit_order=position_order)
        # 2026-10-27: a bbox-exact position decode proves the bit order; the
        # opposite order must then not be used to "rescue" a rejected ni.
        pos_proven=False
        if position_data is not None and position_data.shape[0]:
            _bb=np.stack([position_data[:,:3].min(axis=0),position_data[:,:3].max(axis=0)])
            pos_proven=float(np.max(np.abs(_bb-stored_bbox)))<=0.01
        recovered_counts=False
        if nv==0 or ni==0:
            # 2026-10-24 agent: mod repackers may zero descriptor counts while
            # retaining valid stream/index payload. The stream header is the
            # authoritative vertex count. Do not infer ni from the distance to
            # the skin map: for some meshes that distance includes unrelated
            # submesh payload and produced stretched triangles.
            if nv==0 and position_meta is not None:
                nv=int(position_meta['n'])
            if ni==0 and nv:
                faces_ptr=self.ptr(a+64)
                alias=self._alias_ni_for(faces_ptr,nv,self.ptr(a+88),self.ptr(a+48))
                if alias is not None:
                    ni=alias
                    recovered_counts=True
                    if not hasattr(self,'mod_ni_proofs'): self.mod_ni_proofs=[]
                    self.mod_ni_proofs.append((name,'alias',ni))
                else:
                    positions_override=(position_data[:,:3] if position_data is not None else None)
                    ni,kind=self._infer_mod_index_count(faces_ptr,nv,streams,ns,positions_override,
                                                        position_desc=position_desc,
                                                        position_order=position_order,
                                                        alternate_allowed=not pos_proven)
                    ni=int(ni) if ni else 0
                    if ni==0:
                        raise ValueError(
                            'mod index count is zero and could not be proven '
                            '(span-fill and plateau recovery exhausted against the next pointer '
                            'target; requires valid triangle alignment, vertex coverage and no long edges)'
                        )
                    recovered_counts=True
                    if not hasattr(self,'mod_ni_proofs'): self.mod_ni_proofs=[]
                    self.mod_ni_proofs.append((name,kind,ni))
        assert 0<nv<=65536 and ni%3==0 and 0<ns<32,(nv,ni,ns)
        verts=None; uvs={}; smeta=[]
        for j in range(ns):
            desc=streams+64*j
            if desc==position_desc:
                ar,meta=position_data,position_meta
            else:
                ar,meta=self.stream(desc)
            smeta.append(meta); t=meta['type']
            assert meta['n']==nv
            if t in (0,64): verts=ar[:,:3]
            elif t in (1,65): uvs[0]=ar[:,:2]
            elif t in (11,75): uvs[1]=ar[:,:2]
            elif t in (12,76): uvs[2]=ar[:,:2]
        assert verts is not None and np.isfinite(verts).all()
        triangles=self.array(self.ptr(a+64),'<u2',ni,(ni//3,3))
        if recovered_counts:
            # A recovered count may overshoot into the neighbouring payload;
            # drop only a short, clearly out-of-distribution suffix.
            trimmed=self._trim_incoherent_tail(triangles,verts)
            if len(trimmed)!=len(triangles):
                triangles=trimmed; ni=len(triangles)*3
        assert triangles.max()<nv
        skin=self.ptr(a+88); joints=weights=None; sums=None
        if skin:
            ver,nw,unknown,skflags=self.unpack('4I',skin)
            # 2026-10-24 TLOUKIT addition: unknown==1 (mod repackers) marks
            # uncompressed skinning — interleaved (f32 weight, u32 joint) pairs.
            # Verified against the mod ellie_nude_vanilla backpacks: per-vertex
            # weight sums are exactly 1.0 and joint ids stay below the bone
            # count. Same meaning as the "uncompressed" skin mode in the
            # community fmt_nd_pak plugin (TLOUP1).
            assert ver==1 and unknown in (0,1),(ver,unknown)
            maps=self.array(self.ptr(skin+16),'<u4',nv*2,(nv,2))
            maxinf=int(maps[:,0].max()); assert 0<maxinf<=32
            joints=np.zeros((nv,maxinf),dtype=np.uint16); weights=np.zeros((nv,maxinf),dtype=np.float64)
            wp=self.ptr(skin+24)
            for k,(cnt,offset) in enumerate(maps):
                assert cnt>0
                if unknown==0:
                    packed=self.array(wp+int(offset),'<u4',int(cnt))
                    joints[k,:cnt]=packed>>22
                    weights[k,:cnt]=packed&0x3fffff
                else:
                    pair=self.array(wp+int(offset),'<u4',int(cnt)*2)
                    joints[k,:cnt]=pair[1::2]
                    weights[k,:cnt]=pair[0::2].view('<f4')
            sums=weights.sum(axis=1)
            assert (sums>0).all() and joints.max()<nb
            weights/=sums[:,None]
        bb=np.array(self.unpack('8f',a)).reshape(2,4)[:,:3]
        computed=np.stack([verts.min(axis=0),verts.max(axis=0)])
        bb_error=float(np.max(np.abs(computed-bb)))
        assert bb_error<0.25,('unexpected source AABB discrepancy; investigate',name,bb_error)
        # 2026-10-28 (user report: NPC presets exported 7 of 17 PAKs with no
        # visible error): NPC submeshes are not named "...LODShape1...". Names
        # like `boots_lod0_lod1_loleg_r1Shape_shader0_...` carry the LOD as a
        # `lodN` token instead, and the old assert aborted the whole PAK.
        # Order: explicit LODShape, then the LAST lodN token (the trailing one is
        # the real level in `boots_lod0_lod1_...`), then 0.
        lodmatch=re.search(r'LODShape(\d+)',name,re.I)
        if lodmatch:
            lod=int(lodmatch[1])
        else:
            toks=re.findall(r'lod(\d+)',name,re.I)
            lod=int(toks[-1]) if toks else 0
        return dict(name=name,source_path=fullname,source=self.path.name,index=i,lod=lod,
            positions=verts,triangles=triangles,uvs=uvs,joints=joints,weights=weights,bone_count=nb,
            bbox_error=bb_error,bbox=computed.tolist(),streams=smeta,
            weight_sum_raw_min=float(sums.min()) if sums is not None else None,
            weight_sum_raw_max=float(sums.max()) if sums is not None else None)

def quat_matrix(q):
    x,y,z,w=map(float,q); n=x*x+y*y+z*z+w*w
    assert n>1e-15
    s=2/n
    return np.array([[1-s*(y*y+z*z),s*(x*y-z*w),s*(x*z+y*w)],
                     [s*(x*y+z*w),1-s*(x*x+z*z),s*(y*z-x*w)],
                     [s*(x*z-y*w),s*(y*z+x*w),1-s*(x*x+y*y)]])

def load_sources(folder):
    packs=[Pak(p) for p in sorted(pathlib.Path(folder).glob('*.pak'))]
    skeletons={}; assets=[]
    for p in packs:
        sk=p.skeleton()
        if sk: skeletons[p.path.name]=sk
    for p in packs:
        meshes=p.meshes()
        for m in meshes:
            if m['weights'] is None: m['skeleton']=None; continue
            if p.path.name in skeletons: source=p.path.name
            elif p.path.stem+'-skel.pak' in skeletons: source=p.path.stem+'-skel.pak'
            elif p.path.name.startswith('joel-') and m['bone_count']==893 and 'joel-skel.pak' in skeletons: source='joel-skel.pak'
            else: raise ValueError('No verified skeleton association: '+p.path.name)
            assert len(skeletons[source]['names'])==m['bone_count']
            m['skeleton']=source
        assets.append(dict(file=p.path.name,sha256=hashlib.sha256(p.d).hexdigest(),meshes=meshes,
                           skeleton=p.path.name if p.path.name in skeletons else None))
        print(p.path.name,'meshes',len(meshes),'LOD0',sum(m['lod']==0 for m in meshes),flush=True)
    return assets,skeletons

def inventory(assets,skeletons):
    return dict(skeletons={k:dict(bones=len(s['names']),roots=[s['names'][i] for i,p in enumerate(s['parents']) if p<0],
                                 primary_srt_error=s['primary_srt_error'],raw_srt_count=s['raw_srt_count'],
                                 determinant_min=min(s['determinant_range']),determinant_max=max(s['determinant_range']))
                           for k,s in skeletons.items()},
                assets=[dict(file=a['file'],sha256=a['sha256'],meshes=[{k:v for k,v in m.items() if k not in ('positions','triangles','uvs','joints','weights')}
                         |dict(vertices=len(m['positions']),triangles=len(m['triangles']),uv_layers=len(m['uvs']),
                               max_influences=m['weights'].shape[1] if m['weights'] is not None else 0)
                          for m in a['meshes']]) for a in assets])

def rigid_bind(s):
    """Blender edit bones have rigid rest frames. Keep source joint origins exactly.

    Use the nearest proper rotation after the signed-scale convention (all
    axes negative for a reflected frame). Retain original matrices in sidecar.
    Recompute both local rest and inverse bind together; never reuse affine IBMs
    against normalized bones, which would deform the neutral mesh on import.
    """
    b=s['bind'].copy()
    for m in b:
        a=m[:3,:3]
        if np.linalg.det(a)<0: a=-a
        u,_,vt=np.linalg.svd(a); r=u@vt
        assert np.linalg.det(r)>0
        m[:3,:3]=r
    ib=np.linalg.inv(b); local=b.copy()
    for i,p in enumerate(s['parents']):
        if p>=0: local[i]=ib[p]@b[i]
    assert np.max(abs(b[:,:3,3]-s['bind'][:,:3,3]))==0
    return b,ib,local

def normals(positions,triangles):
    normals=np.zeros_like(positions)
    t=positions[triangles.astype(np.int64)]
    fn=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    for i in range(3): np.add.at(normals,triangles[:,i],fn)
    length=np.linalg.norm(normals,axis=1)
    normals[length>1e-15]/=length[length>1e-15,None]
    normals[length<=1e-15]=[0,1,0]
    return normals.astype('<f4')

class Glb:
    def __init__(self,name):
        self.g=dict(asset=dict(version='2.0',generator='ASTRA auditable converter 1.0'),
          scene=0,scenes=[dict(name=name,nodes=[])],nodes=[],meshes=[],skins=[],materials=[],
          accessors=[],bufferViews=[],buffers=[])
        self.buf=bytearray(); self.skin_index={};self.asset_nodes={}
    def node(self,data):
        i=len(self.g['nodes']); self.g['nodes'].append(data); return i
    def accessor(self,data,typ,ctype=5126,target=None,bounds=False):
        dtype={5126:'<f4',5123:'<u2',5125:'<u4'}[ctype]
        a=np.asarray(data,dtype=dtype)
        if a.ndim==1: a=a[:,None]
        self.buf.extend(b'\0'*(-len(self.buf)%4))
        view=dict(buffer=0,byteOffset=len(self.buf),byteLength=a.nbytes)
        if target: view['target']=target
        bv=len(self.g['bufferViews']); self.g['bufferViews'].append(view); self.buf.extend(a.tobytes())
        acc=dict(bufferView=bv,componentType=ctype,count=len(a),type=typ)
        if bounds: acc.update(min=a.min(axis=0).tolist(),max=a.max(axis=0).tolist())
        i=len(self.g['accessors']);self.g['accessors'].append(acc);return i
    def skin(self,key,s):
        if key in self.skin_index:return self.skin_index[key]
        bind,ibm,local=rigid_bind(s)
        root=self.node(dict(name=s['name']+'_Armature',children=[],extras=dict(source_pak=key,role='skeleton')))
        self.g['scenes'][0]['nodes'].append(root)
        base=len(self.g['nodes'])
        for i,name in enumerate(s['names']):
            self.node(dict(name=name,matrix=local[i].T.reshape(-1).tolist(),
                extras=dict(source_bone_index=i,source_parent=int(s['parents'][i]))))
        for i,p in enumerate(s['parents']):
            parent=base+int(p) if p>=0 else root
            self.g['nodes'][parent].setdefault('children',[]).append(base+i)
        idx=len(self.g['skins']);self.skin_index[key]=idx
        self.g['skins'].append(dict(name=s['name'],inverseBindMatrices=self.accessor(ibm.transpose(0,2,1).reshape(-1,16),'MAT4'),
                                   skeleton=root,joints=list(range(base,base+len(local)))))
        return idx
    def mesh(self,m,skeletons):
        sk=self.skin(m['skeleton'],skeletons[m['skeleton']]) if m['skeleton'] else None
        key=m['source']
        pos=m['positions'];tri=m['triangles'];attrs={}
        attrs['POSITION']=self.accessor(pos,'VEC3',target=34962,bounds=True)
        attrs['NORMAL']=self.accessor(normals(pos,tri),'VEC3',target=34962)
        uv_order=sorted(m['uvs'])
        for uv_idx,source_uv_idx in enumerate(uv_order):
            uv=m['uvs'][source_uv_idx]
            attrs['TEXCOORD_'+str(uv_idx)]=self.accessor(uv,'VEC2',target=34962)
        if sk is not None:
            n=math.ceil(m['weights'].shape[1]/4)*4
            ids=np.zeros((len(pos),n),dtype='<u2'); ws=np.zeros((len(pos),n),dtype='<f4')
            ids[:,:m['joints'].shape[1]]=m['joints']; ws[:,:m['weights'].shape[1]]=m['weights']
            ids[ws==0]=0
            for k in range(n//4):
                attrs['JOINTS_'+str(k)]=self.accessor(ids[:,k*4:k*4+4],'VEC4',5123,34962)
                attrs['WEIGHTS_'+str(k)]=self.accessor(ws[:,k*4:k*4+4],'VEC4',5126,34962)
        mat=len(self.g['materials'])
        self.g['materials'].append(dict(name=m['name']+'_preview',doubleSided=True,
            pbrMetallicRoughness=dict(baseColorFactor=[0.57,0.59,0.62,1],metallicFactor=0,roughnessFactor=0.8),
            extras=dict(note='Neutral preview material. Original game shaders/textures not converted.')))
        primitive=dict(attributes=attrs,indices=self.accessor(tri.reshape(-1),'SCALAR',5123,34963),material=mat,mode=4)
        mi=len(self.g['meshes']);self.g['meshes'].append(dict(name=m['name'],primitives=[primitive]))
        extra=dict(source_pak=key,source_submesh=m['index'],source_lod=m['lod'],source_path=m['source_path'],source_uv_layers=uv_order)
        node=dict(name=m['name'],mesh=mi,extras=extra)
        if sk is not None:node['skin']=sk
        ni=self.node(node);self.g['scenes'][0]['nodes'].append(ni)
    def save(self,path):
        if not self.g['meshes']:self.g.pop('meshes');self.g.pop('materials')
        if not self.g['skins']:self.g.pop('skins')
        self.buf.extend(b'\0'*(-len(self.buf)%4));self.g['buffers']=[dict(byteLength=len(self.buf))]
        j=json.dumps(self.g,separators=(',',':'),ensure_ascii=False).encode('utf8');j+=b' '*(-len(j)%4)
        raw=struct.pack('<III',0x46546c67,2,28+len(j)+len(self.buf))+struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(self.buf),b'BIN\0')+self.buf
        pathlib.Path(path).parent.mkdir(parents=True,exist_ok=True);pathlib.Path(path).write_bytes(raw)

ASSEMBLIES={
 'Joel_Default_LOD0':['joel-body','joel-pants','joel-head','joel-jacket-nocloth','joel-hair-cloth'],
 'Joel_Backpack_LOD0':['joel-body','joel-pants','joel-head','joel-hair-cloth','joel-backpack','joel-backpack-jacket-cloth','joel-backpack-strap-cloth'],
 'Joel_T1_Hospital_LOD0':['joel-t1-hospital-body','joel-t1-head','joel-t1-hair','joel-t1-hospital-backpack-model-viewer'],
 'Joel_T1_Patrol_LOD0':['joel-t1-patrol-body','joel-t1-head','joel-t1-hair'],
 'Joel_T1_Swim_LOD0':['joel-t1-swim-body','joel-t1-head','joel-t1-hair','joel-t1-swim-backpack'],
 'Joel_Tracking_LOD0':['joel-tracking-body','joel-tracking-pants-model-viewer','joel-tracking-jacket','joel-head','joel-hair-cloth'],
 # 2026-10-24 TLOUKIT additions: verified by rendering the full staged sets
 # from sp-common/common (Lev assembles complete; Ellie is complete except for
 # the shoulders/back regions that are physically absent from the source data).
 # 2026-10-24 agent3: Ellie_Default_LOD0 gains the jacket layer — the in-game
 # default look wears the jacket, which covers the upper back and sleeve seams
 # (layer test 2026-10-25: 114 -> 5038 vertices in the upper-back region).
 'Lev_Default_LOD0':['lev-body','lev-shirt-nojacket','lev-head','lev-hair'],
 'Ellie_Default_LOD0':['ellie-body','ellie-arms','ellie-jacket-cloth','ellie-jacket-cloth-skel','ellie-head','ellie-hair-cloth','ellie-hair-cloth-skel','ellie-backpack'],
}
# 2026-10-24 agent3: render-verified character variant recipes (see
# src/app/character_variants.py). Guarded import keeps this vendored module
# usable standalone; existing recipe names above always win.
try:
    import character_variants as _character_variants
    for _name, _parts in _character_variants.assembly_recipes().items():
        ASSEMBLIES.setdefault(_name, list(_parts))
except Exception:
    pass

def export(assets,skeletons,out):
    out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=True)
    reports=out/'reports';reports.mkdir(exist_ok=True)
    (reports/'source_audit.json').write_text(json.dumps(inventory(assets,skeletons),indent=2))
    raw_skeletons={k:dict(names=s['names'],parents=s['parents'].tolist(),
                         source_inverse_bind_row_major=s['ibm'].tolist(),source_global_bind_row_major=s['bind'].tolist(),
                         blender_rigid_global_bind_row_major=rigid_bind(s)[0].tolist()) for k,s in skeletons.items()}
    (reports/'source_bind_matrices.json').write_text(json.dumps(raw_skeletons,separators=(',',':')))
    manifest=[]
    def save(name,meshes,relative,solo_skeleton=None):
        g=Glb(name)
        if solo_skeleton:g.skin(solo_skeleton,skeletons[solo_skeleton])
        for m in meshes:g.mesh(m,skeletons)
        g.save(out/relative)
        manifest.append(dict(file=relative,meshes=len(meshes),vertices=sum(len(m['positions']) for m in meshes),
                             triangles=sum(len(m['triangles']) for m in meshes),sources=sorted(set(m['source'] for m in meshes))))
    for a in assets:
        for lod in sorted(set(m['lod'] for m in a['meshes'])):
            save(pathlib.Path(a['file']).stem,[m for m in a['meshes'] if m['lod']==lod],
                 f"parts/LOD{lod}/{pathlib.Path(a['file']).stem}.glb")
        if not a['meshes'] and a['skeleton']:
            save(pathlib.Path(a['file']).stem,[],f"skeletons/{pathlib.Path(a['file']).stem}.glb",a['skeleton'])
    for name,parts in ASSEMBLIES.items():
        meshes=[m for a in assets if pathlib.Path(a['file']).stem in parts for m in a['meshes'] if m['lod']==0]
        save(name,meshes,'models/'+name+'.glb')
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print('EXPORTED',len(manifest),'GLB files',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('source'); ap.add_argument('output');args=ap.parse_args()
    assets,skeletons=load_sources(args.source)
    export(assets,skeletons,args.output)
