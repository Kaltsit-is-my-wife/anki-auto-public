"""Minimal independent reader for MDict MDX engine 2.0 files.

This is not a general MDX implementation: it supports the unencrypted engine
2.0 dictionary used by the project's Collins source. It deliberately avoids the
GPL-licensed mdict-utils reader. The RIPEMD-128 helper is the MIT-licensed
writemdict implementation (see `_ripemd128.py`).
"""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Iterator
from pathlib import Path

from ..models import CorpusError
from ._ripemd128 import ripemd128

HEADER_TAG_PAT = re.compile(r'(\w+)="(.*?)"', re.DOTALL)


def _u16be(data: bytes, offset: int) -> int:
    return struct.unpack_from(">H", data, offset)[0]


def _u32be(data: bytes, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def _u64be(data: bytes, offset: int) -> int:
    return struct.unpack_from(">Q", data, offset)[0]


def _read_exact(handle, size: int) -> bytes:
    data = handle.read(size)
    if len(data) != size:
        raise CorpusError("MDX 文件不完整")
    return data


def _fast_decrypt(data: bytes, key: bytes) -> bytes:
    """MDX key-info XOR obfuscation."""
    out = bytearray(len(data))
    previous = 0x36
    for index, value in enumerate(data):
        mixed = ((value >> 4) | (value << 4)) & 0xFF
        mixed ^= previous ^ (index & 0xFF) ^ key[index % len(key)]
        previous = value
        out[index] = mixed
    return bytes(out)


def _decode_block(data: bytes, decompressed_size: int) -> bytes:
    if len(data) < 8:
        raise CorpusError("MDX 压缩块过短")
    info = struct.unpack_from("<I", data, 0)[0]
    compression = info & 0xF
    encryption = (info >> 4) & 0xF
    if encryption:
        raise CorpusError("暂不支持加密的 MDX 数据块")
    stored_adler = _u32be(data, 4)
    payload = data[8:]
    if compression == 0:
        output = payload
    elif compression == 1:
        raise CorpusError("暂不支持 LZO 压缩的 MDX 块")
    elif compression == 2:
        try:
            output = zlib.decompress(payload)
        except zlib.error as exc:
            raise CorpusError(f"MDX zlib 解压失败：{exc}") from exc
    else:
        raise CorpusError(f"暂不支持 MDX 压缩方式 {compression}")
    if len(output) != decompressed_size:
        raise CorpusError(
            f"MDX 块长度不符：期望 {decompressed_size}，实际 {len(output)}"
        )
    if zlib.adler32(output) & 0xFFFFFFFF != stored_adler:
        raise CorpusError("MDX 块 adler32 校验失败")
    return output


def _parse_header(handle) -> tuple[dict[str, str], str, float, int]:
    header_size = struct.unpack(">I", _read_exact(handle, 4))[0]
    header_bytes = _read_exact(handle, header_size)
    stored_adler = struct.unpack("<I", _read_exact(handle, 4))[0]
    if zlib.adler32(header_bytes) & 0xFFFFFFFF != stored_adler:
        raise CorpusError("MDX 头部 adler32 校验失败")
    payload = header_bytes[:-2] if header_bytes.endswith(b"\x00\x00") else header_bytes
    try:
        text = payload.decode("utf-16")
    except UnicodeError:
        text = payload.decode("utf-16-le")
    attrs = {key: value for key, value in HEADER_TAG_PAT.findall(text)}
    version_text = attrs.get("GeneratedByEngineVersion")
    if version_text is None:
        raise CorpusError("MDX 头部缺少 GeneratedByEngineVersion")
    version = float(version_text)
    if version < 2.0 or version >= 3.0:
        raise CorpusError(f"暂只支持 MDX engine 2.x，实际 {version_text}")
    encoding = attrs.get("Encoding", "UTF-8")
    if encoding.upper() in ("GBK", "GB2312"):
        encoding = "GB18030"
    encrypted_text = attrs.get("Encrypted", "0")
    if encrypted_text == "Yes":
        encrypted = 1
    elif encrypted_text == "No":
        encrypted = 0
    else:
        encrypted = int(encrypted_text)
    return attrs, encoding, version, encrypted


def _decode_key_info(data: bytes, encrypted: int, encoding: str) -> list[tuple[int, int]]:
    if data[:4] != b"\x02\x00\x00\x00":
        raise CorpusError("MDX key block info 标记不正确")
    if encrypted & 0x02:
        key = ripemd128(data[4:8] + struct.pack("<L", 0x3695))
        data = data[:8] + _fast_decrypt(data[8:], key)
    stored_adler = _u32be(data, 4)
    try:
        info = zlib.decompress(data[8:])
    except zlib.error as exc:
        raise CorpusError(f"MDX key block info 解压失败：{exc}") from exc
    if zlib.adler32(info) & 0xFFFFFFFF != stored_adler:
        raise CorpusError("MDX key block info adler32 校验失败")

    unit = 2 if encoding.upper().startswith("UTF-16") else 1
    blocks: list[tuple[int, int]] = []
    index = 0
    while index < len(info):
        try:
            index += 8  # number of entries in this key block
            head_size = _u16be(info, index)
            index += 2 + (head_size + 1) * unit
            tail_size = _u16be(info, index)
            index += 2 + (tail_size + 1) * unit
            compressed_size = _u64be(info, index)
            index += 8
            decompressed_size = _u64be(info, index)
            index += 8
        except struct.error as exc:
            raise CorpusError("MDX key block info 结构损坏") from exc
        blocks.append((compressed_size, decompressed_size))
    return blocks


def _split_key_block(
    block: bytes, encoding: str
) -> list[tuple[int, str]]:
    utf16 = encoding.upper().startswith("UTF-16")
    delimiter = b"\x00\x00" if utf16 else b"\x00"
    width = 2 if utf16 else 1
    keys: list[tuple[int, str]] = []
    position = 0
    while position < len(block):
        if position + 8 > len(block):
            raise CorpusError("MDX key block 结构损坏")
        record_start = _u64be(block, position)
        position += 8
        end = block.find(delimiter, position)
        if end < 0:
            raise CorpusError("MDX key block 缺少词头终止符")
        raw = block[position:end]
        if utf16:
            key = raw.decode("utf-16-le", errors="ignore").strip()
        else:
            key = raw.decode(encoding, errors="ignore").strip()
        position = end + width
        keys.append((record_start, key))
    return keys


def _read_keys(
    handle,
    *,
    key_block_offset: int,
    encrypted: int,
    encoding: str,
) -> tuple[list[tuple[int, str]], int, int]:
    handle.seek(key_block_offset)
    header = _read_exact(handle, 40)
    if encrypted & 0x01:
        raise CorpusError("暂不支持加密的 MDX key block 头")
    # The five numbers are followed by a separate 4-byte adler32 checksum.
    numbers = [_u64be(header, index) for index in range(0, 40, 8)]
    adler = _u32be(_read_exact(handle, 4), 0)
    if zlib.adler32(header) & 0xFFFFFFFF != adler:
        raise CorpusError("MDX key block 头 adler32 校验失败")
    num_key_blocks, num_entries, _, key_info_size, key_block_size = numbers

    key_info = _read_exact(handle, key_info_size)
    blocks = _decode_key_info(key_info, encrypted, encoding)
    if len(blocks) != num_key_blocks:
        raise CorpusError(
            f"MDX key block 数量不符：{num_key_blocks} != {len(blocks)}"
        )
    compressed = _read_exact(handle, key_block_size)
    keys: list[tuple[int, str]] = []
    position = 0
    for compressed_size, decompressed_size in blocks:
        chunk = compressed[position : position + compressed_size]
        position += compressed_size
        block = _decode_block(chunk, decompressed_size)
        keys.extend(_split_key_block(block, encoding))
    if len(keys) != num_entries:
        raise CorpusError(f"MDX 词条数不符：{num_entries} != {len(keys)}")
    return keys, handle.tell(), num_entries


class MdxReader:
    """Read keys and entries from an unencrypted MDX engine 2.x file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with path.open("rb") as handle:
            self.header, self.encoding, self.version, self.encrypted = _parse_header(
                handle
            )
            key_block_offset = handle.tell()
            self._keys, self._record_offset, self.entry_count = _read_keys(
                handle,
                key_block_offset=key_block_offset,
                encrypted=self.encrypted,
                encoding=self.encoding,
            )

    def iter_entries(self) -> Iterator[tuple[str, str]]:
        with self.path.open("rb") as handle:
            handle.seek(self._record_offset)
            num_blocks = _u64be(_read_exact(handle, 8), 0)
            num_entries = _u64be(_read_exact(handle, 8), 0)
            info_size = _u64be(_read_exact(handle, 8), 0)
            _block_size = _u64be(_read_exact(handle, 8), 0)
            if num_entries != self.entry_count:
                raise CorpusError("MDX record 词条数与 key 不一致")
            if info_size != num_blocks * 16:
                raise CorpusError("MDX record block info 长度不符")
            infos = [
                (
                    _u64be(_read_exact(handle, 8), 0),
                    _u64be(_read_exact(handle, 8), 0),
                )
                for _ in range(num_blocks)
            ]
            offset = 0
            key_index = 0
            for compressed_size, decompressed_size in infos:
                block = _decode_block(
                    _read_exact(handle, compressed_size), decompressed_size
                )
                while key_index < len(self._keys):
                    record_start, key = self._keys[key_index]
                    if record_start - offset >= len(block):
                        break
                    if key_index + 1 < len(self._keys):
                        record_end = self._keys[key_index + 1][0]
                    else:
                        record_end = offset + len(block)
                    raw = block[record_start - offset : record_end - offset]
                    text = raw.decode(self.encoding, errors="ignore").rstrip("\x00")
                    yield key, text
                    key_index += 1
                offset += len(block)
            if key_index != len(self._keys):
                raise CorpusError("MDX record 未覆盖全部词条")
