"""Codec for Payback 3 ``Phrases_main.dat`` / ``Phrases_data.dat``.

Format (verified against v3.0.3, see docs/RESOURCE_FORMAT.md):

* Both files are LZMA-"alone" streams (13-byte header: props byte 0x5D,
  uint32 dictionary size 0x01000000, uint64 uncompressed size).
* ``Phrases_main`` (decompressed) is an array of little-endian uint32 offsets,
  ``SLOTS x PHRASES`` entries, slot-major.  0xFFFFFFFF = no string (the engine
  falls back to the English slot).
* ``Phrases_data`` (decompressed) is a pool of NUL-terminated 8-bit strings.
  Offsets may point into the middle of another string (suffix sharing).
* Text is single-byte: Latin-1 for the shipped languages.  Bytes 0x01-0x06 are
  inline colour codes, 0x0A is a line break.
"""

from __future__ import annotations

import lzma
import struct
from dataclasses import dataclass

SLOTS = 8
NONE = 0xFFFFFFFF
LZMA_DICT = 0x01000000

# Slot order as observed in v3.0.3 data (cross-checked with ANDROID_getLanguage()).
SLOT_LANGS = ["de", "en", "es", "fr", "it", "pt", "id", "en-US"]
SLOT_BY_LANG = {lang: i for i, lang in enumerate(SLOT_LANGS)}
ENGLISH = SLOT_BY_LANG["en"]
EN_US = SLOT_BY_LANG["en-US"]


class PhrasesError(Exception):
    pass


def lzma_alone_decompress(blob: bytes) -> bytes:
    if len(blob) < 13 or blob[0] != 0x5D:
        raise PhrasesError("not an LZMA-alone stream with the expected properties")
    size, = struct.unpack_from("<Q", blob, 5)
    if size == 0xFFFFFFFFFFFFFFFF:
        return lzma.decompress(blob, format=lzma.FORMAT_ALONE)
    # Decode like the engine does (LzmaDecode with LZMA_FINISH_ANY): stop after
    # `size` bytes and ignore an optional end marker.  A raw decoder is used
    # because some liblzma builds reject "known size + end marker" in .lzma files.
    props = blob[0]
    lc, rem = props % 9, props // 9
    lp, pb = rem % 5, rem // 5
    dict_size, = struct.unpack_from("<I", blob, 1)
    dec = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[
        {"id": lzma.FILTER_LZMA1, "dict_size": max(dict_size, 4096), "lc": lc, "lp": lp, "pb": pb}])
    try:
        data = dec.decompress(blob[13:], max_length=size)
    except lzma.LZMAError as exc:
        raise PhrasesError(f"corrupt LZMA stream: {exc}") from exc
    if len(data) != size:
        raise PhrasesError(f"LZMA size mismatch: header {size}, got {len(data)}")
    return data


def lzma_alone_compress(data: bytes) -> bytes:
    """Compress with the same properties as the original and an explicit size.

    liblzma writes "unknown size" (all 0xFF) plus an end marker; the engine's
    LZMA SDK decoder accepts a known size followed by an end marker, so the
    size field is filled in to match the original files' layout.
    """
    filt = [{"id": lzma.FILTER_LZMA1, "dict_size": LZMA_DICT, "lc": 3, "lp": 0, "pb": 2,
             "preset": 9 | lzma.PRESET_EXTREME}]
    out = bytearray(lzma.compress(data, format=lzma.FORMAT_ALONE, filters=filt))
    if out[0] != 0x5D or struct.unpack_from("<I", out, 1)[0] != LZMA_DICT:
        raise PhrasesError("unexpected LZMA header produced by liblzma")
    struct.pack_into("<Q", out, 5, len(data))
    return bytes(out)


@dataclass
class PhraseTable:
    phrases: int
    slots: list[list[bytes | None]]  # [slot][phrase_id] -> raw bytes or None

    # ------------------------------------------------------------------ decode
    @classmethod
    def decode(cls, main_raw: bytes, data_raw: bytes, *, compressed: bool = True) -> "PhraseTable":
        main = lzma_alone_decompress(main_raw) if compressed else main_raw
        data = lzma_alone_decompress(data_raw) if compressed else data_raw
        if len(main) % (4 * SLOTS):
            raise PhrasesError(f"Phrases_main size {len(main)} is not a multiple of {4 * SLOTS}")
        n = len(main) // (4 * SLOTS)
        offs = struct.unpack(f"<{SLOTS * n}I", main)
        slots: list[list[bytes | None]] = []
        for s in range(SLOTS):
            row: list[bytes | None] = []
            for i in range(n):
                o = offs[s * n + i]
                if o == NONE:
                    row.append(None)
                    continue
                if o >= len(data):
                    raise PhrasesError(f"slot {s} phrase {i}: offset {o} outside data pool")
                end = data.find(b"\0", o)
                if end < 0:
                    raise PhrasesError(f"slot {s} phrase {i}: unterminated string")
                row.append(data[o:end])
            slots.append(row)
        return cls(n, slots)

    # ------------------------------------------------------------------ encode
    def encode_raw(self) -> tuple[bytes, bytes]:
        """Build uncompressed (main, data). Identical strings are stored once and
        strings that are suffixes of an already stored string reuse its tail."""
        pool = bytearray()
        index: dict[bytes, int] = {}
        # Longest strings first so shorter suffixes can point into them.
        unique = sorted({b for row in self.slots for b in row if b is not None},
                        key=lambda b: (-len(b), b))
        for b in unique:
            if b in index:
                continue
            if b"\0" in b:
                raise PhrasesError("phrase contains a NUL byte")
            start = len(pool)
            pool += b + b"\0"
            for k in range(len(b) + 1):
                index.setdefault(b[k:], start + k)
        offs = []
        for row in self.slots:
            if len(row) != self.phrases:
                raise PhrasesError("slot length mismatch")
            offs.extend(NONE if b is None else index[b] for b in row)
        return struct.pack(f"<{len(offs)}I", *offs), bytes(pool)

    def encode(self) -> tuple[bytes, bytes]:
        main, data = self.encode_raw()
        return lzma_alone_compress(main), lzma_alone_compress(data)

    # ----------------------------------------------------------------- helpers
    def text(self, slot: int, pid: int, encoding: str = "latin-1") -> str | None:
        b = self.slots[slot][pid]
        return None if b is None else b.decode(encoding)

    def effective(self, slot: int, pid: int) -> bytes | None:
        """What the engine is expected to show: slot text, else English."""
        b = self.slots[slot][pid]
        return b if b is not None else self.slots[ENGLISH][pid]
