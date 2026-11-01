"""Read the game's own character "look" database (dc1/look2/characters.bin).

Why this exists
---------------
Presets used to be guessed from PAK names: "everything starting with
`ellie-savage-starlight-` plus head/hair/skel". The game ships the real answer in
`bin.psarc :: dc1/look2/characters.bin` — a plain (uncompressed) table that names
every character look, its skeleton and its mesh parts. This module reads it so a
preset is a *fact from the game*, not a naming convention.

Format (verified 2026-10-28 by following the pointers, see docs/LOOK_DATABASE.md)

    header "00CD", version 1, u32, u32 name_pool_offset, ...
    name pool: NUL-separated, sorted, referenced by absolute u32 file offsets
    look record:
        +0   u32 name offset
        +4   0
        +8   u32 skeleton name offset
        +12  0
        +16  u64 hash
        +24  u32 name offset (empty string)
        +40  u32 "movers" name (bandage helper), may be empty
        +56  u32 "movers" name, may be empty
        +152 u32 pointer to the mesh array
        +160 u32 mesh count
    mesh array: `count` x 8 bytes, each {u32 pointer to a part record, u32 0}
    part record:
        +16  u32 mesh name offset   (e.g. "ellie-head-astro")

Every read is bounds-checked; anything that does not fit is reported instead of
being guessed.
"""
from __future__ import annotations

import struct

MAGIC = b"00CD"


class LookDatabase:
    def __init__(self, data: bytes):
        if data[:4] != MAGIC:
            raise ValueError(f"not a 00CD table: {data[:4]!r}")
        self.data = data
        self.version = struct.unpack_from("<I", data, 4)[0]
        # header: +0 "00CD", +4 version, +8 end-of-table offset,
        #         +12 name-pool offset, +16 1, +20 0x520, +24 0x28
        self.pool_start = struct.unpack_from("<I", data, 12)[0]
        self.table_end = struct.unpack_from("<I", data, 8)[0]
        if not 0 < self.pool_start < len(data):
            raise ValueError("name pool offset out of range")
        self._names = {}
        pos = self.pool_start
        while pos < len(data):
            end = data.find(b"\x00", pos)
            if end < 0:
                break
            raw = data[pos:end]
            if raw:
                try:
                    self._names[pos] = raw.decode("ascii")
                except UnicodeDecodeError:
                    pass
            pos = end + 1

    # ------------------------------------------------------------------ helpers
    def name_at(self, offset):
        return self._names.get(offset)

    def _u32(self, offset):
        if not 0 <= offset <= len(self.data) - 4:
            return None
        return struct.unpack_from("<I", self.data, offset)[0]

    def _part_name(self, ptr):
        if not 0 < ptr < self.pool_start:
            return None
        off = self._u32(ptr + 16)
        return self.name_at(off) if off else None

    # -------------------------------------------------------------------- looks
    def looks(self):
        """[{name, skeleton, parts:[...], movers:[...], offset}] for every look."""
        out = []
        data = self.data
        for off in range(0, self.pool_start - 12, 4):
            name = self.name_at(self._u32(off) or 0)
            if not name or self._u32(off + 4) != 0:
                continue
            skel = self.name_at(self._u32(off + 8) or 0)
            if not skel or not skel.endswith("skel"):
                continue
            arr = self._u32(off + 152)
            count = self._u32(off + 160)
            if arr is None or count is None or not (0 < arr < self.pool_start) or count > 64:
                continue
            parts = []
            ok = True
            for i in range(count):
                ptr = self._u32(arr + i * 8)
                if not ptr:
                    ok = False
                    break
                part = self._part_name(ptr)
                if part is None:
                    ok = False
                    break
                parts.append(part)
            if not ok or not parts:
                continue
            movers = [self.name_at(self._u32(off + 40) or 0),
                      self.name_at(self._u32(off + 56) or 0)]
            # 2026-10-31 (structure decoded on shipped data, 'ellie' record):
            # after the mesh array the record carries three more 8-byte-entry
            # arrays. +168 = cloth-simulation attachments (direct name offsets:
            # ellie -> ellie-hair-cloth, ellie-strand-hair-cloth,
            # ellie-jacket-cloth, ellie-backpack-zip-cloth) — the game's own
            # hair/cloth binding for EVERY look. +184 = additional rigs,
            # +200 = the character's resource pool (skeletons, anims). This
            # replaces the hair-cloth heuristics with table data.
            cloth = []
            carr = self._u32(off + 168)
            ccount = self._u32(off + 176)
            if carr is not None and ccount is not None \
                    and 0 < carr < self.pool_start and 0 < ccount <= 64:
                for i in range(ccount):
                    ptr = self._u32(carr + i * 8)
                    if not ptr:
                        break
                    nm = self.name_at(ptr) or self._part_name(ptr)
                    if nm:
                        cloth.append(nm)
            out.append(dict(name=name, skeleton=skel, parts=parts, cloth=cloth,
                            movers=[m for m in movers if m], offset=off))
        return out


def load(path):
    with open(path, "rb") as f:
        return LookDatabase(f.read())


# --------------------------------------------------------------- name index
# 2026-10-28 (external-RE answer, verified here): every name in the file is also
# stored in a hash index — 24-byte records `{u64 fnv1a64(name), u64 hash2,
# u64 pointer}` sorted by the first field. The pointer leads to a descriptor whose
# first u32 is the name offset in the pool. This is how a crossover skin that has
# no look record still resolves: `ellie-iconic14-fantavision` -> descriptor
# `ellie-iconic14-alt-skin`.
FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3


def fnv1a64(name):
    h = FNV_OFFSET
    for b in str(name).encode("utf-8"):
        h ^= b
        h = (h * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF
    return h


# ---------------------------------------------------------- crossover aliases
# 2026-10-28 (verified on all 26 playable aliases): the FNV index record points
# to an alias descriptor. It names the base look and adds its own mesh parts.
# Each added part carries two ordered material lists: +0x58 = base materials,
# +0x60 = skin materials. A list is {u64 count, u32 array_offset, u32 zero},
# followed by count 8-byte entries {u32 name_offset, u32 zero}.
def _looks_db_part_materials(self, part, field):
    binding = self._u32(part + field)
    if binding is None:
        raise ValueError("material binding outside table")
    if not binding:
        return None
    # Parts with no default-material binding do not have the two-list material
    # layout at all. In the shipped table their +0x60 u32 may be an unrelated
    # name pointer (ellie-seattle-hoodie-yellow-cloth -> 0x14C0E4, beyond the
    # table). It is not a skin-material list and must not be dereferenced.
    if field == 0x60 and not self._u32(part + 0x58):
        return None
    if not 0 < binding < self.pool_start - 16:
        raise ValueError("material binding pointer outside table")
    count = struct.unpack_from("<Q", self.data, binding)[0]
    if count == 0:
        return []
    if count > 64:
        raise ValueError(f"unreasonable material count: {count}")
    array = self._u32(binding + 8)
    if not array or not 0 < array < self.pool_start or array + count * 8 > self.pool_start:
        raise ValueError("material name array outside table")
    out = []
    for i in range(count):
        name = self.name_at(self._u32(array + i * 8) or 0)
        if not name:
            raise ValueError("unresolved material name in alias part")
        out.append(name)
    return out


def _looks_db_alias_details(self, name):
    """Return the game's base look, added parts and material swaps for a skin.

    ``None`` means that the name has no alias descriptor. Malformed references
    raise instead of silently turning a skin into its base appearance.

    2026-10-29 (structure proven on all 26 playable skins): the descriptor has
    **two arrays of different record kinds**, not two halves of one list.

    ``+0x10`` — renderable parts. Records carry the material lists at
    ``+0x58/+0x60``; the lists may be empty (``ellie-backpack``), which means
    "part of the skin, no material swap".
    ``+0x20`` — cloth-simulation attachments. Different record layout: the
    ``+0x30/+0x34`` pair holds two fixed hashes instead of the constant
    ``0x136ff8``, ``+0x48/+0x50/+0x54`` point elsewhere, and ``+0x58`` is the
    shared empty-list structure, not a material list. Every entry of this array
    in the shipped table ends in ``-cloth`` (jacket/bib/braid/hoodie cloth).

    Keeping them apart matters: `ellie-seattle` — the game's own regular look —
    lists both `hoodie-up` and `hoodie-nocloth` in ``+0x10``, so the two hood
    states are data, not a mistake. And the cloth PAKs of the Ellie skins
    (`ellie-seattle-hoodie-yellow-cloth`, `ellie-plaid-jacket-cloth`,
    `ellie-seattle-hoodie-string-yellow-cloth`) are referenced by the table but
    are **not shipped in any indexed archive**, so they cannot be exported at all.
    """
    if not name:
        return None
    pattern = struct.pack("<Q", fnv1a64(name))
    start = 0
    while True:
        at = self.data.find(pattern, start, self.pool_start)
        if at < 0:
            return None
        start = at + 1
        ptr = self._u32(at + 16)
        if not ptr or not 0 < ptr < self.pool_start:
            continue
        base = self.name_at(self._u32(ptr) or 0)
        if not base or ptr + 16 > len(self.data):
            continue
        if fnv1a64(base) != struct.unpack_from("<Q", self.data, ptr + 8)[0]:
            continue
        parts, cloth_parts = [], []
        for field, bucket in ((0x10, parts), (0x20, cloth_parts)):
            array = self._u32(ptr + field)
            count = self._u32(ptr + field + 8)
            if array is None or count is None or count > 64:
                raise ValueError("invalid alias part array")
            if not count:
                continue
            if not array or not 0 < array < self.pool_start or array + count * 8 > self.pool_start:
                raise ValueError("alias part array outside table")
            for i in range(count):
                part = self._u32(array + i * 8)
                if not part or not 0 < part < self.pool_start:
                    raise ValueError("alias part pointer outside table")
                mesh = self._part_name(part)
                if not mesh:
                    raise ValueError("alias part has no mesh name")
                bucket.append({
                    "name": mesh,
                    "default_materials": _looks_db_part_materials(self, part, 0x58),
                    "skin_materials": _looks_db_part_materials(self, part, 0x60),
                    "offset": part,
                })
        return {"name": name, "base": base, "offset": ptr,
                "parts": parts, "cloth_parts": cloth_parts}
    return None


LookDatabase.part_materials = _looks_db_part_materials
LookDatabase.alias_details = _looks_db_alias_details
