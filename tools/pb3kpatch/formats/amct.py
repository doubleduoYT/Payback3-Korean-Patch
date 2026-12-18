"""AMCT texture container ("TCMA") used by the Payback 3 engine.

Layout (little endian)::

    0   "TCMA" magic
    4   u32  0
    8   u32  payload size (bytes after the 20-byte header)
    12  u8   pixel format (3 = RGBA4444 / VK_FORMAT_R4G4B4A4_UNORM_PACK16)
    13  u8   ?
    14  u8   ?
    15  u8   mip count
    16  u16  width
    18  u16  height
    20  payload: LZMA-alone stream (13-byte header + data)

Only what the Korean patch needs is implemented: reading any texture and
writing a single-mip RGBA4444 texture.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

from .. import lzmadec
from .phrases import lzma_alone_compress, lzma_alone_decompress, PhrasesError

MAGIC = b"TCMA"
FMT_RGBA4444 = 3


class AmctError(Exception):
    pass


@dataclass
class Amct:
    header: bytes          # the original 20 bytes
    fmt: int
    mips: int
    width: int
    height: int
    pixels: bytes          # decompressed payload

    @classmethod
    def parse(cls, blob: bytes) -> "Amct":
        if len(blob) < 33 or blob[:4] != MAGIC:
            raise AmctError("not an AMCT texture")
        size, = struct.unpack_from("<I", blob, 8)
        if 20 + size != len(blob):
            raise AmctError(f"payload size {size} does not match file size {len(blob)}")
        fmt, mips = blob[12], blob[15]
        w, h = struct.unpack_from("<HH", blob, 16)
        payload = blob[20:]
        try:
            pixels = lzma_alone_decompress(payload)
        except PhrasesError:
            # props such as 0x3B (lc=5) are valid for the LZMA SDK but not liblzma
            pixels = lzmadec.decode_alone(payload)
        return cls(blob[:20], fmt, mips, w, h, pixels)

    def to_bytes(self) -> bytes:
        if self.fmt != FMT_RGBA4444 or self.mips != 1:
            raise AmctError("only single-mip RGBA4444 textures can be written")
        if len(self.pixels) != self.width * self.height * 2:
            raise AmctError("pixel data size does not match dimensions")
        payload = lzma_alone_compress(self.pixels)
        hdr = bytearray(self.header)
        struct.pack_into("<I", hdr, 8, len(payload))
        struct.pack_into("<HH", hdr, 16, self.width, self.height)
        return bytes(hdr) + payload
