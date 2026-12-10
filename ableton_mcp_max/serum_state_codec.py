"""Codec for Serum 2's XferJson plugin-state container (as found in .SerumPreset
files and inside an .als <ProcessorState>/<ControllerState> blob).

Framing (verified): b"XferJson" + b"\\x00" + uint64-LE meta-json-len + meta-json
+ 8-byte header (<II = uint32 uncompressed-cbor-len, uint32 flags=2) + zstd-frame.
meta["hash"] = md5(zstd_blob).hexdigest() (32 hex chars).

Serum writes floats as 32-bit CBOR (0xfa) and cbor2 writes them back as 64-bit.
The ProcessorState tolerates that; a ControllerState re-encoded that way is
discarded by Serum on load (macro names vanished, #72). `dumps` therefore writes
a float as 32-bit whenever that is exact, which reproduces Serum's own bytes.
"""
import binascii
import hashlib
import json
import struct

import cbor2
import zstandard as zstd

_MAGIC = b"XferJson"
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


def _head(major, n):
    if n < 24:
        return struct.pack(">B", (major << 5) | n)
    if n < 0x100:
        return struct.pack(">BB", (major << 5) | 24, n)
    if n < 0x10000:
        return struct.pack(">BH", (major << 5) | 25, n)
    if n < 0x100000000:
        return struct.pack(">BI", (major << 5) | 26, n)
    return struct.pack(">BQ", (major << 5) | 27, n)


def _enc(o, out):
    if o is None:
        out.append(b"\xf6")
    elif o is True:
        out.append(b"\xf5")
    elif o is False:
        out.append(b"\xf4")
    elif isinstance(o, int):
        out.append(_head(0, o) if o >= 0 else _head(1, -1 - o))
    elif isinstance(o, float):
        f32 = struct.pack(">f", o) if (o != o or abs(o) <= 3.4028234663852886e38) else None
        if f32 is not None and (o != o or struct.unpack(">f", f32)[0] == o):
            out.append(b"\xfa" + f32)
        else:
            out.append(b"\xfb" + struct.pack(">d", o))
    elif isinstance(o, str):
        raw = o.encode("utf-8")
        out.append(_head(3, len(raw)))
        out.append(raw)
    elif isinstance(o, (bytes, bytearray)):
        out.append(_head(2, len(o)))
        out.append(bytes(o))
    elif isinstance(o, (list, tuple)):
        out.append(_head(4, len(o)))
        for v in o:
            _enc(v, out)
    elif isinstance(o, dict):
        out.append(_head(5, len(o)))
        for k, v in o.items():
            _enc(k, out)
            _enc(v, out)
    elif isinstance(o, cbor2.CBORTag):
        out.append(_head(6, o.tag))
        _enc(o.value, out)
    else:
        raise TypeError("cannot encode %r in Serum state" % type(o).__name__)


def dumps(tree):
    """CBOR-encode a decoded Serum tree the way Serum does (see module doc)."""
    out = []
    _enc(tree, out)
    return b"".join(out)


class DecodedState(object):
    __slots__ = ("meta", "meta_bytes", "tree")

    def __init__(self, meta, meta_bytes, tree):
        self.meta = meta
        self.meta_bytes = meta_bytes
        self.tree = tree


def from_hex(hexstr):
    h = "".join(hexstr.split())
    return binascii.unhexlify(h[: len(h) // 2 * 2])


def to_hex(blob):
    return binascii.hexlify(blob).decode("ascii").upper()


def decode(blob):
    if blob[:8] != _MAGIC:
        raise ValueError("not an XferJson container")
    jlen = struct.unpack("<Q", blob[9:17])[0]
    meta_bytes = blob[17:17 + jlen]
    meta = json.loads(meta_bytes.decode("utf-8"))
    z = blob.find(_ZSTD_MAGIC, 17 + jlen)
    if z < 0:
        raise ValueError("no zstd blob found")
    cbor = zstd.ZstdDecompressor().decompress(blob[z:], max_output_size=64 * 1024 * 1024)
    tree = cbor2.loads(cbor)
    return DecodedState(meta, meta_bytes, tree)


def encode(state, tree):
    cbor = dumps(tree)
    zblob = zstd.ZstdCompressor().compress(cbor)
    new_hash = hashlib.md5(zblob).hexdigest()
    old_hash = state.meta["hash"]
    if len(new_hash) != len(old_hash):
        raise ValueError("hash length mismatch")
    meta_bytes = state.meta_bytes.replace(old_hash.encode("ascii"),
                                          new_hash.encode("ascii"), 1)
    header = struct.pack("<II", len(cbor), 2)
    return (_MAGIC + b"\x00" + struct.pack("<Q", len(meta_bytes))
            + meta_bytes + header + zblob)
