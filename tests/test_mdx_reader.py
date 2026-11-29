from __future__ import annotations

import os
import struct
import zlib
from pathlib import Path

import pytest

from anki_auto.corpus.adapters._ripemd128 import ripemd128
from anki_auto.corpus.adapters.mdx_reader import MdxReader, _decode_block
from anki_auto.corpus.models import CorpusError

REAL_MDX = os.environ.get("ANKI_AUTO_TEST_MDX", "")


def test_ripemd128_vectors():
    vectors = {
        b"": "cdf26213a150dc3ecb610f18f6b38b46",
        b"a": "86be7afa339d0fc7cfc785e72f578d33",
        b"abc": "c14a12199c66e4ba84636b0f69144c77",
        b"message digest": "9e327b3d6e523062afc1132d7df9d1b8",
    }
    for message, expected in vectors.items():
        assert ripemd128(message).hex() == expected


def _block(compression: int, payload: bytes, decompressed: bytes) -> bytes:
    info = struct.pack("<I", compression)
    adler = struct.pack(">I", zlib.adler32(decompressed) & 0xFFFFFFFF)
    return info + adler + payload


def test_decode_block_supports_raw_and_zlib():
    raw = b"hello mdx"
    assert _decode_block(_block(0, raw, raw), len(raw)) == raw
    compressed = zlib.compress(raw)
    assert _decode_block(_block(2, compressed, raw), len(raw)) == raw


def test_decode_block_rejects_lzo_and_bad_adler():
    with pytest.raises(CorpusError):
        _decode_block(_block(1, b"x", b"x"), 1)
    bad = _block(0, b"hello", b"hello")
    bad = bad[:4] + b"\x00\x00\x00\x00" + bad[8:]
    with pytest.raises(CorpusError):
        _decode_block(bad, 5)


@pytest.mark.skipif(
    not REAL_MDX or not Path(REAL_MDX).exists(),
    reason="set ANKI_AUTO_TEST_MDX to run the real-file integration test",
)
def test_mdx_reader_real_file():
    reader = MdxReader(Path(REAL_MDX))
    assert reader.entry_count == 34414
    found = {}
    for key, html in reader.iter_entries():
        if key.lower() in {"implicit", "shallow", "spell"}:
            found[key.lower()] = html
        if len(found) == 3:
            break
    assert set(found) == {"implicit", "shallow", "spell"}
    assert len(found["implicit"]) > 1000
