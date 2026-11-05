"""Bounded point reads, including compressed PSARC entries inside DSAR.

No extraction to disk; at most one entry-block plus the DSAR reader's bounded FIFO cache is held.
"""
from pathlib import Path
import hashlib
import zlib
from vendor.dsar_low import DSARReader, get_toc
from vendor.psarc_low import _split_manifest


class LocalReader:
    def __init__(self, path):
        self.path = Path(path)
        self.f = self.path.open('rb')
        self.size = self.path.stat().st_size

    def read(self, offset, size):
        if offset < 0 or size < 0 or offset + size > self.size:
            raise ValueError(f'Read outside source: {offset}+{size}/{self.size}')
        self.f.seek(offset)
        data = self.f.read(size)
        if len(data) != size:
            raise ValueError('Source changed or truncated during read')
        return data

    def close(self):
        self.f.close()


class EntryReader:
    def __init__(self, archive, entry):
        self.archive, self.entry = archive, entry
        self.size = entry['length']
        self.spans = []
        off = entry['offset']
        bs = archive.header['block_size']
        for n in range((self.size + bs - 1) // bs):
            idx = entry['zindex'] + n
            if idx >= len(archive.blocks):
                raise ValueError('PSARC block table truncated')
            logical = min(bs, self.size - n * bs)
            stored = archive.blocks[idx] or logical
            self.spans.append((off, stored, logical))
            off += stored
        self.cached = (-1, b'')

    def read(self, offset, size):
        if offset < 0 or size < 0 or offset + size > self.size:
            raise ValueError('Read outside PSARC entry')
        result = bytearray()
        bs = self.archive.header['block_size']
        while size:
            n, skip = divmod(offset, bs)
            off, stored, logical = self.spans[n]
            if self.cached[0] != n:
                raw = self.archive.read_raw(off, stored)
                if stored == logical:
                    block = raw
                else:
                    # 2026-11-05 (review): the one strict decoder for all three
                    # PSARC readers — a corrupt zlib stream must raise, never
                    # fall back to raw (that shipped garbage as if it were data)
                    try:
                        block = zlib.decompress(raw)
                    except zlib.error as ex:
                        raise ValueError(
                            f'PSARC block {n}: zlib stream corrupted '
                            f'(stored {stored} B): {ex}') from ex
                if len(block) != logical:
                    raise ValueError('Invalid PSARC decoded block length')
                self.cached = (n, block)
            count = min(size, logical - skip)
            result.extend(self.cached[1][skip:skip + count])
            offset += count
            size -= count
        return bytes(result)


class Archive:
    def __init__(self, path):
        self.path = Path(path)
        self.reader = DSARReader(self.path)
        try:
            self.header, self.entries, self.blocks = get_toc(self.reader)
            self.by_hash = {e['md5']: e for e in self.entries[1:]}
        except Exception:
            self.close()
            raise

    def read_raw(self, offset, size):
        return self.reader.read_range(offset, size)

    def names(self):
        r = EntryReader(self, self.entries[0])
        return _split_manifest(r.read(0, r.size))

    def entry(self, name):
        key = hashlib.md5(name.encode('utf-8')).digest()
        if key not in self.by_hash:
            raise ValueError(f'No TOC entry for exact source path: {name}')
        return EntryReader(self, self.by_hash[key])

    def close(self):
        self.reader.close()

