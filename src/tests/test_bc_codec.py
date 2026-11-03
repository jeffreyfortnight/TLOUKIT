"""BC1/BC3 codec: the encoder must survive a decode round-trip."""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import bc_codec as BC  # noqa: E402


def psnr(a, b):
    mse = np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2)
    return 99.0 if mse == 0 else 10.0 * np.log10(255.0 ** 2 / mse)


def gradient(w=64, h=64, alpha=False):
    x = np.linspace(0, 255, w, dtype=np.float32)[None, :]
    y = np.linspace(0, 255, h, dtype=np.float32)[:, None]
    img = np.zeros((h, w, 4), dtype=np.uint8)
    img[..., 0] = x
    img[..., 1] = y
    img[..., 2] = (x + y) / 2
    img[..., 3] = 255 if not alpha else np.clip(x, 0, 255)
    return img


def test_bc1_size_and_quality():
    img = gradient()
    blob = BC.encode_bc1(img)
    assert len(blob) == img.shape[0] * img.shape[1] // 2      # 8 bytes per 4x4
    back = BC.decode_bc1(blob, img.shape[1], img.shape[0])
    assert back.shape == img.shape
    assert psnr(img[..., :3], back[..., :3]) > 35.0


def test_bc1_flat_block_is_exact():
    img = np.zeros((4, 4, 4), dtype=np.uint8)
    img[..., :3] = (120, 30, 200)
    img[..., 3] = 255
    back = BC.decode_bc1(BC.encode_bc1(img), 4, 4)
    # a single colour must come back within one 565 step
    assert np.abs(back[..., :3].astype(int) - np.array([120, 30, 200])).max() <= 8


def test_bc3_alpha_roundtrip():
    img = gradient(alpha=True)
    blob = BC.encode_bc3(img)
    assert len(blob) == img.shape[0] * img.shape[1]          # 16 bytes per 4x4
    back = BC.decode_bc3(blob, img.shape[1], img.shape[0])
    assert psnr(img[..., :3], back[..., :3]) > 35.0
    # a linear alpha ramp survives within the 8-step palette
    assert np.abs(back[..., 3].astype(int) - img[..., 3].astype(int)).max() <= 12


def test_rejects_odd_sizes():
    with pytest.raises(ValueError):
        BC.encode_bc1(np.zeros((5, 5, 4), dtype=np.uint8))


def test_bc4_roundtrip():
    x = np.linspace(0, 255, 64, dtype=np.float32)[None, :].repeat(64, 0)
    plane = x.astype(np.uint8)
    blob = BC.encode_bc4(plane)
    assert len(blob) == 64 * 64 // 2                       # 8 bytes per 4x4
    back = BC.decode_bc4(blob, 64, 64)
    assert psnr(plane, back) > 40.0


def test_bc5_roundtrip_keeps_both_channels():
    y = np.linspace(0, 255, 64, dtype=np.float32)[:, None].repeat(64, 1)
    x = np.linspace(0, 255, 64, dtype=np.float32)[None, :].repeat(64, 0)
    blob = BC.encode_bc5(x.astype(np.uint8), y.astype(np.uint8))
    assert len(blob) == 64 * 64                                # 16 bytes per 4x4
    bx, by = BC.decode_bc5(blob, 64, 64)
    assert psnr(x, bx) > 40.0 and psnr(y, by) > 40.0
    assert np.corrcoef(bx.ravel(), by.ravel())[0, 1] < 0.9     # not the same plane
