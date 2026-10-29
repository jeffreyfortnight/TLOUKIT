"""Regression checks for evidence-gated 47-bit mod position decoding."""
from __future__ import annotations

import numpy as np

from vendor.astra_convert import Pak


class _FakePak:
    """Minimal stand-in for the selector: no external PAK fixtures required."""

    def __init__(self, default_positions, alternate_positions, bbox, bits=47, widths=None):
        self.default_positions = np.asarray(default_positions, dtype=np.float64)
        self.alternate_positions = np.asarray(alternate_positions, dtype=np.float64)
        self.bbox = np.asarray(bbox, dtype=np.float64)
        self.bits = bits
        self.widths = widths or [16, 17, 14, 0]
        self.calls = []

    def unpack(self, fmt, offset):
        assert fmt == 'B'
        return (64,)

    def stream(self, desc, *, component_bit_order='lsb'):
        self.calls.append(component_bit_order)
        data = self.default_positions if component_bit_order == 'lsb' else self.alternate_positions
        return data.copy(), {'type': 64, 'n': len(data), 'bits': self.bits, 'widths': self.widths}


def _bbox(positions):
    p = np.asarray(positions, dtype=np.float64)
    return np.stack((p[:, :3].min(axis=0), p[:, :3].max(axis=0)))


def test_standard_mode_is_kept_when_its_bbox_matches():
    expected = np.array([[-1.0, 0.0, -0.5], [1.0, 2.0, 0.5]])
    default = np.array([[-1.0, 0.0, -0.5], [1.0, 2.0, 0.5]])
    alternate = np.array([[-9.0, 8.0, -7.0], [6.0, 5.0, 4.0]])
    fake = _FakePak(default, alternate, expected)

    desc, chosen, meta, mode = Pak._position_stream_for_aabb(fake, 100, 1, expected)

    assert desc == 100
    assert mode == 'lsb'
    assert np.array_equal(chosen, default)
    assert fake.calls == ['lsb']  # don't even try to reinterpret a good stream


def test_alternate_mode_is_used_only_when_it_uniquely_fits_aabb():
    expected = np.array([[-0.5, 0.8, -0.08], [0.4, 1.4, 0.18]])
    default = np.array([[-0.50, 1.02, -0.08], [-0.08, 1.22, 0.06]])
    alternate = expected.copy()
    fake = _FakePak(default, alternate, expected)

    desc, chosen, meta, mode = Pak._position_stream_for_aabb(fake, 200, 1, expected)

    assert desc == 200
    assert mode == 'msb'
    assert np.array_equal(chosen, alternate)
    assert meta['bits'] == 47
    assert fake.calls == ['lsb', 'msb']


def test_alternate_is_not_used_without_a_close_bbox_match():
    expected = np.array([[-0.5, 0.8, -0.08], [0.4, 1.4, 0.18]])
    default = np.array([[-0.50, 1.02, -0.08], [-0.08, 1.22, 0.06]])
    alternate = np.array([[-0.50, 0.8, -0.08], [0.0, 1.4, 0.18]])
    fake = _FakePak(default, alternate, expected)

    desc, chosen, meta, mode = Pak._position_stream_for_aabb(fake, 300, 1, expected)

    assert desc == 300
    assert mode == 'lsb'
    assert np.array_equal(chosen, default)
    assert fake.calls == ['lsb', 'msb']


def test_non_47_bit_stream_is_never_reinterpreted():
    expected = np.array([[-0.5, 0.8, -0.08], [0.4, 1.4, 0.18]])
    default = np.array([[-0.50, 1.02, -0.08], [-0.08, 1.22, 0.06]])
    alternate = expected.copy()
    fake = _FakePak(default, alternate, expected, bits=26)

    desc, chosen, meta, mode = Pak._position_stream_for_aabb(fake, 400, 1, expected)

    assert mode == 'lsb'
    assert np.array_equal(chosen, default)
    assert fake.calls == ['lsb']


def test_alternate_is_not_used_for_other_47_bit_width_layouts():
    expected = np.array([[-0.5, 0.8, -0.08], [0.4, 1.4, 0.18]])
    default = np.array([[-0.50, 1.02, -0.08], [-0.08, 1.22, 0.06]])
    alternate = expected.copy()
    fake = _FakePak(default, alternate, expected, bits=47, widths=[15, 18, 14, 0])

    _desc, chosen, _meta, mode = Pak._position_stream_for_aabb(fake, 500, 1, expected)

    assert mode == 'lsb'
    assert np.array_equal(chosen, default)
    assert fake.calls == ['lsb']
