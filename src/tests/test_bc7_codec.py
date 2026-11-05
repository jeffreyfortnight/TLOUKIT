"""BC7 (mode 6) encoder: correctness against an independent decoder.

texture2ddecoder is a third-party, spec-driven decoder — the same one the
texture browser uses. If our blocks decode there the way they encode here,
the bit layout matches the DXBC spec, which is what the game's GPU will read.
"""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import bc_codec  # noqa: E402
import pak_texture as PT  # noqa: E402
import texture2ddecoder as td  # noqa: E402

BODY = (pathlib.Path(__file__).resolve().parents[2]
        / "docs" / "analysis" / "pak_roundtrip" / "vanilla_body.pak")


def _decode_bc1(blob, width, height):
    data = td.decode_bc1(bytes(blob), width, height)
    return np.frombuffer(data, dtype=np.uint8).reshape(height, width, 4)[:, :, [2, 1, 0, 3]]


def _decode_bc7(blob, width, height):
    data = td.decode_bc7(bytes(blob), width, height)
    return np.frombuffer(data, dtype=np.uint8).reshape(height, width, 4)[:, :, [2, 1, 0, 3]]


def test_roundtrip_random_blocks():
    """Random noise is the worst case for any block codec; BC7 must beat BC1."""
    rng = np.random.default_rng(9)
    image = rng.integers(0, 256, (64, 64, 4), dtype=np.uint8)
    blob = bc_codec.encode_bc7(image)
    assert len(blob) == 16 * 16 * 16
    back = _decode_bc7(blob, 64, 64)
    err = np.abs(back.astype(np.int32) - image.astype(np.int32))
    bc1 = _decode_bc1(bc_codec.encode_bc1(image), 64, 64)
    err1 = np.abs(bc1.astype(np.int32) - image.astype(np.int32))
    assert err.mean() <= err1.mean()          # mode 6 beats BC1 on its own turf
    # constant alpha survives exactly when the block is constant
    solid = np.full((32, 32, 4), 200, dtype=np.uint8)
    solid[..., 3] = 255
    back2 = _decode_bc7(bc_codec.encode_bc7(solid), 32, 32)
    assert np.abs(back2.astype(np.int32) - solid.astype(np.int32)).max() <= 1


def test_gradient_rows():
    ramp = np.zeros((32, 64, 4), dtype=np.uint8)
    ramp[..., 0] = np.tile(np.arange(64, dtype=np.uint8) * 4, (32, 1))
    ramp[..., 1] = 128
    ramp[..., 2] = 64
    ramp[..., 3] = 255
    back = _decode_bc7(bc_codec.encode_bc7(ramp), 64, 32)
    err = np.abs(back.astype(np.int32) - ramp.astype(np.int32))
    assert err[..., 0].mean() < 4.0
    # the shared P bit costs at most 1 on the channels that share it
    assert err[..., 1].max() <= 1 and err[..., 3].max() <= 1


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_vanilla_bc7_record_roundtrip():
    """Decode a real game BC7 map, re-encode, decode again: high agreement."""
    data = BODY.read_bytes()
    bc7 = [r for r in PT.read_records(data) if r.fmt in (0x62, 0x63)]
    assert bc7, "the fixture pak should carry BC7 maps"
    record = max(bc7, key=lambda r: r.size)
    mips = PT.decode(PT.read_payload(data, record), record)
    w, h, rgba = mips[0]
    reencoded = bc_codec.encode_bc7(rgba)
    back = _decode_bc7(reencoded, w, h)
    err = np.abs(back.astype(np.int32) - rgba.astype(np.int32))
    psnr = 10 * np.log10(255.0 ** 2 / max((err.astype(float) ** 2).mean(), 1e-9))
    print("BC7 record %dx%d: mean err %.2f, PSNR %.1f dB"
          % (w, h, err.mean(), psnr))
    assert psnr >= 26.0


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_replace_writes_a_bc7_slot():
    """replace_and_rekey on a BC7 record keeps the format and stays decodable."""
    data = BODY.read_bytes()
    bc7 = [r for r in PT.read_records(data) if r.fmt in (0x62, 0x63)]
    record = max(bc7, key=lambda r: r.size)
    yy, xx = np.mgrid[0:record.height, 0:record.width]
    image = np.zeros((record.height, record.width, 4), dtype=np.uint8)
    image[..., 0] = xx * 255 // max(record.width - 1, 1)
    image[..., 1] = yy * 255 // max(record.height - 1, 1)
    image[..., 2] = 128
    image[..., 3] = 255
    new_data, info = PT.replace_and_rekey(data, record, image)
    fresh = [r for r in PT.read_records(new_data) if r.item == record.item][0]
    assert fresh.fmt == record.fmt, "BC7 must stay BC7"
    assert fresh.size == fresh.expected_size()
    mips = PT.decode(PT.read_payload(new_data, fresh), fresh)
    w, h, back = mips[0]
    err = np.abs(back.astype(np.int32) - image.astype(np.int32))
    assert err.mean() < 8.0
