"""Texture payloads in a pak: the layout formula and the write path.

The size formula is the load-bearing part — it is what says "the record's +64
field is a size, and this is how it decomposes". It is checked against real
game data when the analysis pak is present, and against hand-computed values
otherwise, so the suite still runs on a clean checkout.
"""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import pak_texture as T  # noqa: E402

BODY = (pathlib.Path(__file__).resolve().parents[2]
        / "docs" / "analysis" / "pak_roundtrip" / "vanilla_body.pak")


# ------------------------------------------------------------------ the maths
def test_mip_chain_64_bc1():
    """64x64 BC1: rows are 128 B of pixels padded to 256 B, small mips floor at 512."""
    chain = T.mip_chain(64, 64, 7, 8)
    assert [c[0] for c in chain] == [0, 4096, 6144, 7168, 7680, 8192, 8704]
    assert [c[4] for c in chain] == [4096, 2048, 1024, 512, 512, 512, 512]
    assert sum(c[4] for c in chain) == 9216
    assert {c[3] for c in chain} == {128}


def test_mip_chain_512_bc1():
    assert T.payload_size(512, 512, 10, 8) == 181248
    assert T.payload_size(1024, 1024, 11, 8) == 705536
    assert T.payload_size(2048, 2048, 12, 8) == 2802688


def test_mip_chain_uses_block_size_not_just_width():
    """A 64x64 BC7 row is 256 B of pixels, so it needs no padding."""
    assert T.stride_px(64, 8) == 128
    assert T.stride_px(64, 16) == 64
    assert T.payload_size(64, 64, 7, 16) == 9216
    assert T.payload_size(512, 512, 10, 16) == 353280


def test_non_square_chain():
    assert T.payload_size(256, 64, 9, 8) == 14336
    assert T.payload_size(128, 64, 8, 16) == 13824
    assert T.payload_size(64, 128, 8, 16) == 17408


def test_mip_count_for():
    assert T.mip_count_for(64, 64) == 7
    assert T.mip_count_for(512, 512) == 10
    assert T.mip_count_for(2048, 2048) == 12


# ------------------------------------------------------------ real game data
@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_every_record_size_matches():
    data = BODY.read_bytes()
    records = T.read_records(data)
    assert len(records) == 117
    known = 0
    for r in records:
        if r.fmt not in T.BLOCK_BYTES:
            continue
        known += 1
        assert r.size == r.expected_size(), r
    assert known == 116


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_payloads_tile_the_tail():
    data = BODY.read_bytes()
    base = T.payload_base(data)
    tail = T.tail_size(data)
    assert base + tail == len(data)
    records = sorted(T.read_records(data), key=lambda r: r.offset)
    cursor = 0
    for r in records:
        assert r.offset == cursor, r
        cursor += r.size
    assert cursor == tail


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_rebuild_without_changes_is_byte_identical():
    data = BODY.read_bytes()
    assert T.rebuild_payload(data, {}) == data


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_decode_encode_decode_keeps_the_image():
    data = BODY.read_bytes()
    rec = next(r for r in T.read_records(data) if "ellie-shoes-color" in r.path)
    mips = T.decode(T.read_payload(data, rec), rec)
    assert [m[:2] for m in mips] == [(64, 64), (32, 32), (16, 16), (8, 8),
                                     (4, 4), (2, 2), (1, 1)]
    again = T.encode(mips, rec.fmt)
    assert len(again) == rec.size
    back = T.decode(again, rec)
    mse = np.mean((mips[0][2].astype(float) - back[0][2].astype(float)) ** 2)
    assert 10 * np.log10(255.0 ** 2 / mse) > 40


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_replacing_one_texture_moves_only_that_payload():
    data = BODY.read_bytes()
    rec = next(r for r in T.read_records(data) if "ellie-shoes-color" in r.path)
    mips = T.decode(T.read_payload(data, rec), rec)
    flat = [(w, h, np.full_like(img, 128)) for w, h, img in mips]
    payload = T.encode(flat, rec.fmt)
    out = T.rebuild_payload(data, {rec.item: payload})
    assert len(out) == len(data)
    after = {r.item: r for r in T.read_records(out)}
    assert after[rec.item].size == rec.size
    assert after[rec.item].offset == rec.offset
    # every other record still points at the same bytes
    for r in T.read_records(data):
        if r.item == rec.item:
            continue
        assert T.read_payload(out, after[r.item]) == T.read_payload(data, r)
    image = T.decode(T.read_payload(out, after[rec.item]), after[rec.item])[0][2]
    # BC1 stores RGB565 endpoints, so 128 comes back a couple of codes off
    assert abs(float(image[..., 0].mean()) - 128) <= 8


# ------------------------------------------------------------------ rekeying
@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_key_appears_at_the_record_and_in_material_bindings():
    data = BODY.read_bytes()
    rec = next(r for r in T.read_records(data) if "ellie-shoes-color" in r.path)
    sites = T.key_offsets(data, rec.key)
    assert rec.item + T.F_KEY in sites
    assert len(sites) == 3          # own key + the shoe material's two id tables


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_rekey_rewrites_every_reference_and_nothing_else():
    data = BODY.read_bytes()
    rec = next(r for r in T.read_records(data) if "ellie-shoes-color" in r.path)
    out, info = T.rekey(data, rec)
    assert len(out) == len(data)
    assert info["sites"] == 3
    assert T.key_offsets(out, rec.key) == []
    new = next(r for r in T.read_records(out) if r.item == rec.item)
    assert new.key == int(info["key"], 16)
    assert new.path == rec.path
    # the payload and every other record are untouched
    assert T.read_payload(out, new) == T.read_payload(data, rec)
    for r in T.read_records(data):
        if r.item != rec.item:
            assert r.key == next(x.key for x in T.read_records(out) if x.item == r.item)


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_rekey_refuses_a_key_that_is_already_used():
    data = BODY.read_bytes()
    records = T.read_records(data)
    rec = next(r for r in records if "ellie-shoes-color" in r.path)
    other = next(r for r in records if r.key not in (0, rec.key))
    with pytest.raises(T.TextureError):
        T.rekey(data, rec, new_key=other.key)


# ------------------------------------------------------------ material slots
@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_material_bindings_name_the_three_maps():
    data = BODY.read_bytes()
    rows = T.material_bindings(data, "ellie/shoes")
    assert rows, "the shoe material should have bindings"
    fetches = {r["fetch"] for r in rows}
    for role, fetch in T.ROLE_SLOTS.items():
        assert fetch in fetches, role


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_apply_material_rekeys_every_slot_it_writes():
    data = BODY.read_bytes()
    before = {r["fetch"]: r["key"] for r in T.material_bindings(data, "ellie/shoes")}
    flat = np.dstack([np.full((64, 64), 128, np.uint8)] * 3
                     + [np.full((64, 64), 255, np.uint8)])
    images = {"color": flat, "normal": flat, "ao": flat}
    out, report = T.apply_material(data, "ellie/shoes", images)
    assert len(report) == 3
    after = {r["fetch"]: r["key"] for r in T.material_bindings(out, "ellie/shoes")}
    for row in report:
        fetch = T.ROLE_SLOTS[row["role"]]
        assert after[fetch] != before[fetch]
        assert after[fetch] == row["key"]
        # the old key must be gone everywhere, not just in the record
        assert T.key_offsets(out, int(before[fetch], 16)) == []
    assert len(out) == len(data)          # same 64x64 size, so no growth


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_apply_material_leaves_other_slots_alone():
    data = BODY.read_bytes()
    before = {r["fetch"]: r["key"] for r in T.material_bindings(data, "ellie/shoes")}
    flat = np.dstack([np.full((64, 64), 200, np.uint8)] * 3
                     + [np.full((64, 64), 255, np.uint8)])
    out, _report = T.apply_material(data, "ellie/shoes", {"color": flat})
    after = {r["fetch"]: r["key"] for r in T.material_bindings(out, "ellie/shoes")}
    for fetch, key in before.items():
        if fetch == T.ROLE_SLOTS["color"]:
            assert after[fetch] != key
        else:
            assert after[fetch] == key, fetch


# ------------------------------------------------------------- page size limit
def test_no_page_exceeds_one_megabyte():
    """Every page of every vanilla pak and of the working community mod is
    <= 1 048 576 B. A 2.6 MB page made the game read only the first megabyte
    and the replaced mesh exploded into shards, so the builder splits pages."""
    import game_mod as G
    assert G.MAX_PAGE == 1024 * 1024
    for name in ("vanilla_body.pak", "vanilla_arms.pak", "mod_arms.pak"):
        path = BODY.parent / name
        if not path.exists():
            continue
        sizes = [size for _start, size, _flag in T.pak_pages(path.read_bytes())]
        assert max(sizes) <= G.MAX_PAGE, (name, max(sizes))


# ------------------------------------------------------ neutralising layer slots
@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_neutral_role_classifies_every_shoe_slot():
    data = BODY.read_bytes()
    rows = T.material_bindings(data, "ellie/shoes")
    roles = {r["fetch"]: T.neutral_role(r["fetch"]) for r in rows}
    assert roles["g_tNdFetchWetnessMask04Map"] == "mask"
    assert roles["g_tNdFetchLinearBlend02Map"] == "mask"
    assert roles["g_tNdFetchStitchesColorMap"] == "colour"
    assert roles["g_tNdFetchVar1NormalMap"] == "normal"
    assert roles["g_tNdFetchDirtNormalMap"] == "normal"


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_neutralise_keeps_three_slots_and_clears_the_exclusive_rest():
    data = BODY.read_bytes()
    before = {r["fetch"]: r["key"] for r in T.material_bindings(data, "ellie/shoes")}
    out, report = T.neutralise_material(data, "ellie/shoes")
    done = {r["fetch"] for r in report if not r["skipped"]}
    assert done == {"g_tNdFetchSnowMask04Map", "g_tNdFetchArtistMudMask04Map",
                    "g_tNdFetchDirtMask04Map", "g_tNdFetchLinearBlend02Map",
                    "g_tNdFetchLinearBlend03Map", "g_tNdFetchLinenANormalMap"}
    assert len(out) == len(data)             # the 256-byte row floor keeps sizes
    after = {r["fetch"]: r["key"] for r in T.material_bindings(out, "ellie/shoes")}
    for role, fetch in T.ROLE_SLOTS.items():
        assert after[fetch] == before[fetch], role      # the Jordan slots survive
    for fetch in done:
        assert after[fetch] != before[fetch]
        assert T.key_offsets(out, int(before[fetch], 16)) == []
    for r in T.read_records(out):
        if r.fmt in T.BLOCK_BYTES:
            assert r.size == r.expected_size(), r


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_neutralise_never_repaints_another_material():
    """The shoe shares snow/mud/dirt/stitch/burn maps with Ellie's Jordan pants
    and t-shirt. Rekeying a shared texture rewrites every binding, so a slot may
    only be neutralised when the shoe material is its sole owner."""
    data = BODY.read_bytes()
    others = ("ellie-jordan-pants", "ellie-jordan-tshirt", "dina-bracelet")
    before = {m: {r["fetch"]: r["key"] for r in T.material_bindings(data, m)}
              for m in others}
    out, report = T.neutralise_material(data, "ellie/shoes")
    for m in others:
        after = {r["fetch"]: r["key"] for r in T.material_bindings(out, m)}
        assert after == before[m], m
    done = [r for r in report if not r["skipped"]]
    skipped = [r for r in report if r["skipped"]]
    assert len(done) == 6 and len(skipped) == 17
    for row in skipped:
        assert row["shared_with"], row


# --------------------------------------------------- roles on other materials
def test_role_patterns_prefer_the_first_numbered_slot():
    rows = [{"fetch": n} for n in ("g_tNdFetchBaseColor03Map",
                                   "g_tNdFetchBaseColor02Map",
                                   "g_tNdFetchNormal02Map",
                                   "g_tNdFetchPack_RO_AO_01Map")]
    assert T.resolve_slot(rows, "color")["fetch"] == "g_tNdFetchBaseColor02Map"
    assert T.resolve_slot(rows, "normal")["fetch"] == "g_tNdFetchNormal02Map"
    assert T.resolve_slot(rows, "ao")["fetch"] == "g_tNdFetchPack_RO_AO_01Map"
    assert T.resolve_slot(rows, "roughness") is None


# ------------------------------------------------------------ slot inspector
@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_material_report_explains_every_slot():
    data = BODY.read_bytes()
    rows = T.material_report(data, "ellie/shoes")
    assert len(rows) == 26
    by_fetch = {r["fetch"]: r for r in rows}
    assert by_fetch["g_tNdFetchBaseColor01Map"]["label"] == "Colour"
    assert by_fetch["g_tNdFetchBaseColor01Map"]["recommend"] == "replace"
    assert by_fetch["g_tNdFetchAo01Map"]["label"] == "Occlusion and roughness"
    # a shared slot is not editable and is left alone
    shared = by_fetch["g_tNdFetchStitchesColorMap"]
    assert shared["editable"] is False and shared["recommend"] == "keep"
    assert shared["shared_with"]
    # a slot the shoe owns is offered for blanking
    assert by_fetch["g_tNdFetchLinearBlend02Map"]["recommend"] == "neutralise"
    assert by_fetch["g_tNdFetchLinearBlend02Map"]["editable"] is True


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_apply_slots_refuses_a_shared_slot():
    data = BODY.read_bytes()
    flat = np.dstack([np.full((64, 64), 128, np.uint8)] * 3
                     + [np.full((64, 64), 255, np.uint8)])
    with pytest.raises(T.TextureError):
        T.apply_slots(data, "ellie/shoes",
                      replace={"g_tNdFetchStitchesColorMap": flat})


@pytest.mark.skipif(not BODY.exists(), reason="analysis pak not present")
def test_apply_slots_writes_a_plan():
    data = BODY.read_bytes()
    flat = np.dstack([np.full((64, 64), 90, np.uint8)] * 3
                     + [np.full((64, 64), 255, np.uint8)])
    out, done = T.apply_slots(
        data, "ellie/shoes",
        replace={"g_tNdFetchBaseColor01Map": flat},
        neutralise=["g_tNdFetchLinearBlend02Map"])
    assert len(done) == 2
    after = {r["fetch"]: r["key"] for r in T.material_bindings(out, "ellie/shoes")}
    before = {r["fetch"]: r["key"] for r in T.material_bindings(data, "ellie/shoes")}
    assert after["g_tNdFetchBaseColor01Map"] != before["g_tNdFetchBaseColor01Map"]
    assert after["g_tNdFetchLinearBlend02Map"] != before["g_tNdFetchLinearBlend02Map"]
    assert after["g_tNdFetchStitchesColorMap"] == before["g_tNdFetchStitchesColorMap"]
    for r in T.read_records(out):
        if r.fmt in T.BLOCK_BYTES:
            assert r.size == r.expected_size(), r


def test_an_opacity_slot_blanks_to_opaque_not_transparent():
    """A "transparency" slot is coverage, so its neutral value is 1.0.

    Blanking it to zero (the generic mask value) makes an alpha-tested part
    disappear instead of "adding nothing" — the hair cards in the owner's
    Grace build would have gone invisible (2026-11-10).
    """
    assert T.neutral_role("g_tNdFetchTransparency01Map") == "opacity"
    assert T.neutral_role("g_tNdFetchTransparency03Map") == "opacity"
    assert T.neutral_role("g_tNdFetchWetnessMask04Map") == "mask"
    image = T.neutral_image("opacity", 8, 8)
    assert image.shape == (8, 8, 4)
    assert int(image[..., 3].min()) == 255
    assert int(T.neutral_image("mask", 8, 8)[..., 3].max()) == 0


# ------------------------------------------------------- coverage and surface
def test_a_coverage_slot_takes_the_alpha_of_a_hair_card():
    """The strand mask lives in the alpha of the base colour PNG.

    The game's BaseColor01 is BC1 (no alpha) and the coverage is a separate
    BC4 slot. Writing the PNG's red there put 255 (opaque) into every hair
    slot: the cards became solid quads (2026-11-10, owner's Grace hair).
    """
    alpha = np.zeros((4, 4), np.uint8)
    alpha[0, :] = 255
    image = np.dstack([np.full((4, 4), 255, np.uint8)] * 3 + [alpha])
    out = T.opacity_image(image)
    assert out.shape == (4, 4, 4)
    assert int(out[0, 0, 0]) == 255
    assert int(out[1, 0, 0]) == 0          # transparent strand stays transparent
    assert int(out[..., 3].min()) == 255


def test_a_coverage_slot_falls_back_to_red_for_a_grey_mask():
    """A hand-made mask has no alpha at all — its red channel is the mask."""
    grey = np.dstack([np.tile(np.arange(4, dtype=np.uint8), (4, 1))] * 3
                     + [np.full((4, 4), 255, np.uint8)])
    out = T.opacity_image(grey)
    assert [int(v) for v in out[0, :, 0]] == [0, 1, 2, 3]


def test_roughness_comes_from_green_then_blue_then_red():
    """Three packings, one channel: pick the one that actually varies."""
    def image(r, g, b):
        return np.dstack([np.full((4, 4), r, np.uint8),
                          np.full((4, 4), g, np.uint8),
                          np.full((4, 4), b, np.uint8),
                          np.full((4, 4), 255, np.uint8)])

    gltf = image(255, 128, 0)                       # flat green? no: 128 is flat
    gltf[0, 0, 1] = 10                              # give green a range
    grey, where = T.roughness_channel(gltf)
    assert where == "green of the surface map"
    assert int(grey[0, 0, 0]) == 10

    packed = image(255, 255, 160)                   # this game's packing
    packed[0, 0, 2] = 20
    grey, where = T.roughness_channel(packed)
    assert where == "blue of the surface map"
    assert int(grey[0, 0, 0]) == 20

    hand = image(160, 255, 255)
    hand[0, 0, 0] = 20
    grey, where = T.roughness_channel(hand)
    assert where == "red of the surface map"
    assert int(grey[0, 0, 0]) == 20

    flat = image(255, 255, 255)
    assert T.roughness_channel(flat) == (None, "")


def test_a_surface_slot_keeps_the_ao_that_is_already_in_the_pak():
    """Pack_RO_AO_01 is R = roughness, G = AO: only red may be replaced."""
    old = np.dstack([np.full((4, 4), 200, np.uint8),
                     np.full((4, 4), 191, np.uint8),
                     np.full((4, 4), 141, np.uint8),
                     np.full((4, 4), 255, np.uint8)])
    rough = np.full((4, 4), 160, np.uint8)
    out = T.surface_image(old, rough)
    assert int(out[0, 0, 0]) == 160
    assert int(out[0, 0, 1]) == 191
    assert int(out[0, 0, 2]) == 141


def test_curve_alpha_keeps_endpoints_and_lifts_midtones():
    """14.11: the raw mask is the density lever (hybrid alpha blend reads it;
    the material's transparency min/max parameters change nothing in game).
    Zeros stay gaps, opaque stays opaque, mid-tones rise."""
    c = np.array([[0, 64, 128, 255]], np.uint8)
    img = np.dstack([c, c, c, c])
    for curve in ("smoothstep", "gamma"):
        out = T.curve_alpha(img, curve)
        assert int(out[0, 0, 0]) == 0 and int(out[0, 3, 0]) == 255
        assert int(out[0, 1, 0]) < int(out[0, 2, 0])
    g = T.curve_alpha(img, "gamma")
    assert int(g[0, 1, 0]) == pytest.approx((64 / 255) ** 0.35 * 255, abs=2)
    s = T.curve_alpha(img, "smoothstep")
    assert 0 < int(s[0, 1, 0]) < int(g[0, 1, 0])
    with pytest.raises(ValueError):
        T.curve_alpha(img, "linear")


def test_apply_slots_alpha_curve_densifies_a_coverage_slot():
    """The curve rides the normal replace path: same zeros, higher coverage."""
    mod = pathlib.Path(__file__).resolve().parents[2] / "data" / "mod" / \
        "ellie_nude_vanilla.psarc"
    if not mod.exists():
        pytest.skip("mod fixture not present")
    import game_mod as G
    hit = None
    for name, pak in G.read_mod_paks(mod):
        rows = [r for r in T.material_bindings(pak)
                if r.get("fetch") == "g_tNdFetchTransparency01Map"]
        if rows:
            hit = (name, pak, rows[0])
            break
    assert hit, "no coverage slot found in the mod fixture"
    name, pak, row = hit
    rec = T.record_by_key(pak, int(row["key"], 16))
    before = T.decode(T.read_payload(pak, rec), rec)[0][2][..., 0]
    img = np.dstack([before, before, before, before])
    sharers = sorted({r["material"] for r in T.material_bindings(pak)
                      if r.get("fetch") == "g_tNdFetchTransparency01Map"})
    pak2, _report = T.apply_slots(
        pak, row["material"], replace={
            "g_tNdFetchTransparency01Map": img},
        shared_ok=sharers, alpha_curve="gamma")
    # the write rekeys the slot: read the binding back from the patched pak
    row2 = [r for r in T.material_bindings(pak2, row["material"])
            if r.get("fetch") == "g_tNdFetchTransparency01Map"][0]
    rec2 = T.record_by_key(pak2, int(row2["key"], 16))
    after = T.decode(T.read_payload(pak2, rec2), rec2)[0][2][..., 0]
    assert float(after.mean()) > float(before.mean())
    assert int((after == 0).sum()) == int((before == 0).sum())
