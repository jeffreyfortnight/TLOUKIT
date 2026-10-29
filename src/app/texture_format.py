"""Observed TLOU2 PC material/VRAM layout, parsed with bounded point reads.

Semantics beyond the exact primary fetch names remain unresolved. Geometry is
never decoded or modified here. Format variants are preserved, not conflated.
"""
import re
import struct
import numpy as np
from PIL import Image

FORMATS = {0x47:'BC1', 0x48:'BC1', 0x4D:'BC3', 0x4E:'BC3',
           0x50:'BC4', 0x53:'BC5', 0x62:'BC7', 0x63:'BC7'}
BLOCK_BYTES = {'BC1':8, 'BC4':8, 'BC3':16, 'BC5':16, 'BC7':16}
ROLES = {'g_tNdFetchBaseColor01Map':'BaseColor', 'g_tNdFetchNormal01Map':'Normal',
         'g_tNdFetchAo01Map':'AO', 'g_tNdFetchRoughness01Map':'Roughness',
         # 2026-10-25 agent3: eye/lash shader vocabulary. The eye material has
         # no BaseColor01 slot — the sclera map IS its diffuse base. Iris maps
         # are exported beside the GLB (composited by the game shader on UV2;
         # a single glTF baseColor cannot express them). Transparency01Map is
         # the engine's own alpha mask for lashes/hair strands.
         'g_tNdFetchScleraColorMap':'BaseColor',
         'g_tNdFetchIrisColor01Map':'Iris',
         'g_tNdFetchTransparency01Map':'Transparency'}


def canonical_path(path):
    p = path.replace('\\', '/')
    pos = p.find('art/')
    if pos >= 0:
        p = p[pos:]
    p = re.sub(r'/[0-9a-fA-F]{16}\.ndb$', '', p)
    return p.rsplit('.', 1)[0] if '.' in p.rsplit('/', 1)[-1] else p


class PakView:
    # 2026-10-25 agent3: texture-dictionary PAKs (texturedict3/*) use the same
    # container layout with an extra 0x10000 flag in the magic (0x10A79); they
    # carry the high-resolution masters while per-PAK VRAM_DESCs hold small
    # inline copies. Proven on sp-common-dict-1..8/common-dict(-1): identical
    # page table, fixups and VRAM_DESC descriptor offsets.
    MAGIC_PLAIN = 0xA79
    MAGIC_DICT = 0x10A79

    def __init__(self, reader):
        self.reader = reader
        h = self.unpack('11I', 0)
        if h[0] not in (self.MAGIC_PLAIN, self.MAGIC_DICT):
            raise ValueError('Unsupported PAK magic')
        if h[4] > 65536:
            raise ValueError('Invalid page count')
        self.pages = [self.unpack('3I', h[5]+12*i) for i in range(h[4])]
        for start, size, _ in self.pages:
            if start + size > reader.size:
                raise ValueError('PAK page outside resource')
        self.payload_base = max((a+b for a,b,_ in self.pages), default=0)
        _, off, count = self.unpack('3I', h[7])
        if count > reader.size // 8:
            raise ValueError('Invalid fixup count')
        self.fix = {}
        for i in range(count):
            a,b,o = self.unpack('HHI', off+8*i)
            if a >= len(self.pages) or b >= len(self.pages):
                raise ValueError('Invalid fixup page')
            self.fix[self.pages[a][0]+o] = self.pages[b][0]
        self.items = []
        for start, size, _ in self.pages:
            for i in range(self.unpack('H', start+18)[0]):
                _, off, _ = self.unpack('QII', start+20+16*i)
                addr = start+off
                name, typ = self.unpack('QQ', addr)
                self.items.append({'offset':addr,'type':self.string(start+typ),'name':self.string(start+name)})

    def unpack(self, fmt, off):
        return struct.unpack('<'+fmt, self.reader.read(off, struct.calcsize('<'+fmt)))

    def string(self, off):
        result = bytearray()
        while len(result) < 65536:
            part = self.reader.read(off, min(256, self.reader.size-off))
            if not part:
                break
            end = part.find(b'\0')
            if end >= 0:
                return (result+part[:end]).decode('utf-8')
            result.extend(part)
            off += len(part)
        raise ValueError('Unterminated PAK string')

    def ptr(self, off):
        value = self.unpack('Q', off)[0]
        if off in self.fix:  # A zero relative offset is a valid pointer with a fixup.
            target = value + self.fix[off]
            if target >= self.reader.size:
                raise ValueError('Pointer outside resource')
            return target
        if value:
            raise ValueError(f'Unresolved pointer at {off:x}')
        return 0

    def textures(self):
        result = []
        for it in self.items:
            if it['type'] != 'VRAM_DESC':
                continue
            b = it['offset']+16
            off, unknown, size, dict_id = self.unpack('4I', b+40)
            key = self.unpack('Q', b+56)[0]
            fmt = self.unpack('I', b+72)[0]
            mips,w,h = self.unpack('3I', b+80)
            path = self.string(b+112)
            position = self.payload_base+off
            valid = fmt in FORMATS and 0<w<=32768 and 0<h<=32768 and position+size<=self.reader.size
            result.append(dict(key=f'0x{key:016X}', descriptor=b, offset=position, size=size,
                               width=w,height=h,fmt=fmt,format=FORMATS.get(fmt,f'UNKNOWN 0x{fmt:X}'),
                               mips=mips,path=path,dict_id=dict_id,unknown_44=unknown,
                               confidence='Confirmed' if valid else 'Unsupported',
                               evidence=f'VRAM_DESC@0x{b:X}; key@+56; payload@{position}+{size}'))
        return result

    def _material_bindings(self, mat):
        """Read one material descriptor, including materials unused by submeshes."""
        name = self.string(self.ptr(mat))
        _, nt, _, nf = self.unpack('4I', mat + 272)
        if nt > 4096 or nf > 4096:
            raise ValueError('Invalid material counts')
        td = self.ptr(mat + 32)
        bindings = []
        for j in range(nt):
            e = td + 48 * j
            fetchptr, ndbptr, aux = self.ptr(e), self.ptr(e + 8), self.ptr(e + 24)
            fetch = self.string(fetchptr) if fetchptr else ''
            ndb = self.string(ndbptr) if ndbptr else ''
            key = self.unpack('Q', aux + 8)[0] if aux else 0
            slot, const = self.unpack('2Q', e + 32)
            bindings.append(dict(material=name, material_addr=mat, tex_count=nt, fetch_count=nf,
                fetch=fetch, ndb=ndb, key=f'0x{key:016X}', slot=slot, const_1b=const,
                aux=aux, aux_raw=list(self.unpack('5Q', aux)) if aux else [],
                role=ROLES.get(fetch, 'UNKNOWN'), descriptor=e,
                evidence=f'pMat@0x{mat:X}; texDesc@0x{e:X}+24 -> aux@0x{aux:X}+8'))
        return name, bindings

    def named_materials(self, names):
        """Find exact material base names through the PAK fixup table.

        Crossover materials are present in the PAK but are not referenced by any
        submesh, so ``bindings()`` cannot see them. A material starts with a
        pointer to its full name; the name and descriptor counts are validated
        before any texture binding is returned.
        """
        wanted = {str(n).split(',', 1)[0] for n in (names or []) if n}
        out = {}
        if not wanted:
            return out
        for off in sorted(self.fix):
            try:
                full = self.string(self.ptr(off))
                base = full.split(',', 1)[0]
                if base not in wanted:
                    continue
                full, bindings = self._material_bindings(off)
                if full.split(',', 1)[0] == base:
                    out[base] = bindings
                    if len(out) == len(wanted):
                        break
            except Exception:
                continue
        return out

    def bindings(self):
        result = []
        materials = {}
        for it in self.items:
            if it['type'] != 'GEOMETRY_1':
                continue
            o = it['offset']+48
            version,_,count,_ = self.unpack('4I',o)
            if version != 57:
                raise ValueError(f'Unsupported material geometry version {version}')
            table = self.ptr(o+40)
            for i in range(count):
                base = table+192*i
                full = self.string(self.ptr(base+32))
                sub = full.split('|')[-1]
                lod = re.search(r'LODShape(\d+)',sub)
                mat = self.ptr(base+72)
                if not mat:
                    continue
                if mat not in materials:
                    _name, bindings = self._material_bindings(mat)
                    materials[mat] = bindings
                for b in materials[mat]:
                    result.append(dict(b,submesh=sub,source_path=full,index=i,lod=int(lod[1]) if lod else None))
        return result


def decode(raw, width, height, fmt, normal_y='stored'):
    """Mip0 only. Return native stored channels; BC5 Z is reconstructed explicitly.

    Observed 64-wide BC1/BC4 layouts use 256-byte block-row pitch.
    De-pad only the observed 64/128 heights with every padding byte checked.
    """
    import texture2ddecoder as td
    bc = FORMATS.get(fmt)
    if bc is None or not (0<width<=16384 and 0<height<=16384) or width*height>67108864:
        raise ValueError(f'Unsupported texture {fmt:#x} {width}x{height}')
    row = ((width+3)//4)*BLOCK_BYTES[bc]
    rows = (height+3)//4
    count = row*rows
    if len(raw)<count:
        raise ValueError('Truncated mip0 payload')
    if width==64 and height in (64,128) and bc in ('BC1','BC4') and len(raw)>=256*rows:
        chunks = [raw[i*128:(i+1)*128] for i in range(2*rows)]
        if all(not any(c) for c in chunks[1::2]) and any(any(c) for c in chunks[::2]):
            raw = b''.join(chunks[::2])
    data = getattr(td,'decode_'+bc.lower())(raw[:count],width,height)
    bgra = np.frombuffer(data,dtype=np.uint8).reshape(height,width,4)
    if bc=='BC4':
        return Image.fromarray(bgra[:,:,2].copy(),'L')
    if bc=='BC5':
        xy = bgra[:,:,[2,1]].astype(np.float32)/127.5-1
        if normal_y=='flip':
            xy[:,:,1] *= -1
        z = np.sqrt(np.maximum(0,1-np.sum(xy*xy,axis=2)))
        rgb = np.dstack((xy,z))
        return Image.fromarray(np.rint((rgb*.5+.5)*255).clip(0,255).astype(np.uint8),'RGB')
    return Image.fromarray(bgra[:,:,[2,1,0,3]].copy(),'RGBA')
