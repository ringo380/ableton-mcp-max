# tests/test_serum_state_codec.py
import binascii, gzip, re, glob, os, sys
import pytest
from ableton_mcp_max import serum_state_codec as sc

def _serum_factory_root():
    """Serum 2's factory preset dir on this OS (macOS path unchanged)."""
    from ableton_mcp_max import platform_utils as plat, server
    for path, label in plat.serum_preset_roots(
            sys.platform, os.path.expanduser("~"), server._documents_dir()):
        if label == "factory" and os.path.isdir(path):
            return path
    return plat.serum_preset_roots(sys.platform, os.path.expanduser("~"))[0][0]


FACTORY = _serum_factory_root()
TEST_ALS = "/Users/ryanrobson/Desktop/serum2_test Project/serum2_idtest.als"

def _als_processor_blob(path):
    raw = gzip.open(path, "rb").read()
    txt = raw.decode("utf-8", "replace")
    m = re.search(r"<ProcessorState[^>]*>(.*?)</ProcessorState>", txt, re.S)
    hexonly = re.sub(r"<[^>]+>", "", re.sub(r"\s", "", m.group(1)))
    return binascii.unhexlify(hexonly[: len(hexonly) // 2 * 2])

@pytest.mark.skipif(not os.path.exists(TEST_ALS), reason="live test set absent")
def test_decode_then_encode_noop_is_tree_equal():
    blob = _als_processor_blob(TEST_ALS)
    st = sc.decode(blob)
    assert "FXRack0" in st.tree
    re_blob = sc.encode(st, st.tree)
    st2 = sc.decode(re_blob)
    assert st2.tree == st.tree
    assert st2.meta["hash"] == sc.hashlib.md5(re_blob[re_blob.find(b"\x28\xb5\x2f\xfd"):]).hexdigest()

@pytest.mark.skipif(not glob.glob(FACTORY + "/**/*.SerumPreset", recursive=True),
                    reason="factory presets absent")
def test_all_factory_presets_roundtrip_tree_equal():
    files = glob.glob(FACTORY + "/**/*.SerumPreset", recursive=True)
    for f in files:
        blob = open(f, "rb").read()
        st = sc.decode(blob)
        st2 = sc.decode(sc.encode(st, st.tree))
        assert st2.tree == st.tree, f


def _blob(meta, tree, cbor_bytes=None):
    """A synthetic XferJson container, framed the way Serum frames it."""
    import hashlib, json, struct
    import zstandard
    cbor = cbor_bytes if cbor_bytes is not None else sc.dumps(tree)
    z = zstandard.ZstdCompressor().compress(cbor)
    meta = dict(meta, hash=hashlib.md5(z).hexdigest())
    mj = json.dumps(meta).encode()
    return (b"XferJson\x00" + struct.pack("<Q", len(mj)) + mj
            + struct.pack("<II", len(cbor), 2) + z)


def test_dumps_keeps_floats_32_bit_like_serum():
    # Serum writes 1.0 as fa 3f800000. cbor2 writes fb 3ff0000000000000, and a
    # ControllerState written that way is discarded by Serum on load (#72).
    import cbor2
    raw = bytes.fromhex("a2") + cbor2.dumps("a") + bytes.fromhex("fa3f800000") \
        + cbor2.dumps("b") + bytes.fromhex("fb3fb999999999999a")
    tree = cbor2.loads(raw)
    assert tree == {"a": 1.0, "b": 0.1}
    assert sc.dumps(tree) == raw


def test_dumps_covers_every_cbor_type_serum_uses():
    import cbor2
    tree = {"i": [0, 23, 24, 255, 256, 65536, 2 ** 33, -1, -1000], "s": "x" * 30,
            "b": b"\x00\x01", "n": None, "t": True, "f": False, "e": {}, "l": [],
            "nan": float("nan"), "big": 1e300}
    out = cbor2.loads(sc.dumps(tree))
    assert out["nan"] != out["nan"]
    out.pop("nan"), tree.pop("nan")
    assert out == tree
    assert sc.dumps(cbor2.loads(sc.dumps(tree))) == sc.dumps(tree)


def test_encode_reproduces_serum_bytes():
    import cbor2
    raw = bytes.fromhex("a1") + cbor2.dumps("Macro0") + bytes.fromhex("a1") \
        + cbor2.dumps("name") + cbor2.dumps("CUTOFF")
    blob = _blob({"component": "controller", "product": "Serum2"}, None, raw)
    st = sc.decode(blob)
    assert sc.encode(st, st.tree) == blob


@pytest.mark.skipif(not glob.glob(FACTORY + "/**/*.SerumPreset", recursive=True),
                    reason="factory presets absent")
def test_factory_presets_reencode_byte_for_byte():
    import zstandard
    files = sorted(glob.glob(FACTORY + "/**/*.SerumPreset", recursive=True))[:200]
    for f in files:
        blob = open(f, "rb").read()
        st = sc.decode(blob)
        jlen = int.from_bytes(blob[9:17], "little")
        z = blob.find(b"\x28\xb5\x2f\xfd", 17 + jlen)
        raw = zstandard.ZstdDecompressor().decompress(blob[z:], max_output_size=1 << 27)
        assert sc.dumps(st.tree) == raw, f
