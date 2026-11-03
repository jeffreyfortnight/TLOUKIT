"""Un-stride a BC payload: copy a cw x ch image out of rows `stride` px apart.

The texture payloads store rows with a padded stride, so a plain decode at the
nominal width comes out striped. This module repacks the rows into a
row-major blob that bc_codec can decode.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src' / 'app'))
import bc_codec  # noqa: E402


def repack(blob, offset, cw, ch, stride):
    """Row-major bytes for a cw x ch image taken with `stride` px per row."""
    bw = cw // 4
    bs = stride // 4
    rows = ch // 4
    need = offset + rows * bs * 8
    if need > len(blob):
        raise ValueError(f'repack needs {need} B, blob has {len(blob)}')
    src = np.frombuffer(blob[offset:need], dtype=np.uint8).reshape(-1, 8)
    idx = (np.arange(rows)[:, None] * bs + np.arange(bw)[None, :]).ravel()
    return src[idx].tobytes()


def decode(blob, offset, cw, ch, stride, fmt='BC1'):
    data = repack(blob, offset, cw, ch, stride)
    if fmt == 'BC1':
        return bc_codec.decode_bc1(data, cw, ch)
    raise ValueError(fmt)
