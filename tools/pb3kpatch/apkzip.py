"""Deterministic APK (ZIP) reading and writing with zipalign-compatible output.

The writer is self-contained so the tool does not depend on the Android SDK
``zipalign`` binary.  Output is byte-for-byte reproducible for identical input:
timestamps are fixed, entry order is preserved and unchanged entries are copied
as raw compressed bytes from the source APK.
"""

from __future__ import annotations

import io
import struct
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

# Fixed DOS timestamp (1981-01-01 01:01:02) as used by reproducible build tools.
DOS_TIME = (1 << 11) | (1 << 5) | 1
DOS_DATE = ((1981 - 1980) << 9) | (1 << 5) | 1

ALIGN_DEFAULT = 4
ALIGN_SO = 16384  # 16 KiB page alignment (Android 15+), also valid for 4 KiB pages
ALIGN_EXTRA_ID = 0xD935  # same extra-field id the AOSP zipalign uses

SIGNATURE_SUFFIXES = (".SF", ".RSA", ".DSA", ".EC")


class ApkError(Exception):
    """Raised for malformed or unsupported APK input."""


@dataclass
class Entry:
    name: str
    method: int  # 0 = stored, 8 = deflated
    crc: int
    raw: bytes  # bytes as stored in the archive (compressed if method == 8)
    uncompressed_size: int
    external_attr: int = 0
    _data: bytes | None = field(default=None, repr=False)

    @property
    def data(self) -> bytes:
        if self._data is None:
            if self.method == 0:
                self._data = self.raw
            elif self.method == 8:
                self._data = zlib.decompress(self.raw, -15)
            else:
                raise ApkError(f"unsupported compression method {self.method} for {self.name}")
        return self._data

    @classmethod
    def from_bytes(cls, name: str, data: bytes, compress: bool) -> "Entry":
        crc = zlib.crc32(data) & 0xFFFFFFFF
        if compress:
            c = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
            raw = c.compress(data) + c.flush()
            return cls(name, 8, crc, raw, len(data), _data=data)
        return cls(name, 0, crc, data, len(data), _data=data)


def is_signature_file(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    base = name[len("META-INF/"):]
    if "/" in base:
        return False
    upper = base.upper()
    return upper == "MANIFEST.MF" or upper.endswith(SIGNATURE_SUFFIXES)


def safe_name(name: str) -> str:
    """Reject absolute paths and traversal sequences (zip-slip)."""
    if name.startswith(("/", "\\")) or "\\" in name or ".." in name.split("/") or ":" in name.split("/")[0]:
        raise ApkError(f"unsafe entry name in archive: {name!r}")
    return name


def read_apk(path: str | Path) -> list[Entry]:
    """Read every entry of an APK, keeping the raw compressed bytes."""
    path = Path(path)
    entries: list[Entry] = []
    with path.open("rb") as fh, zipfile.ZipFile(fh) as zf:
        seen: set[str] = set()
        for info in zf.infolist():
            name = safe_name(info.filename)
            if name in seen:
                raise ApkError(f"duplicate entry {name!r}")
            seen.add(name)
            if info.flag_bits & 0x1:
                raise ApkError(f"encrypted entry {name!r} is not supported")
            fh.seek(info.header_offset)
            hdr = fh.read(30)
            sig, = struct.unpack_from("<I", hdr, 0)
            if sig != 0x04034B50:
                raise ApkError(f"bad local header for {name!r}")
            nlen, xlen = struct.unpack_from("<HH", hdr, 26)
            fh.seek(info.header_offset + 30 + nlen + xlen)
            raw = fh.read(info.compress_size)
            if info.compress_type not in (0, 8):
                raise ApkError(f"unsupported compression method {info.compress_type} for {name!r}")
            entries.append(Entry(name, info.compress_type, info.CRC, raw, info.file_size,
                                 info.external_attr))
    return entries


def _alignment_for(entry: Entry) -> int:
    if entry.method != 0:
        return 0
    if entry.name.endswith(".so"):
        return ALIGN_SO
    return ALIGN_DEFAULT


def write_apk(entries: list[Entry]) -> bytes:
    """Serialise entries into an aligned, deterministic ZIP (no signature)."""
    out = io.BytesIO()
    central = io.BytesIO()
    for e in entries:
        name_b = e.name.encode("utf-8")
        flags = 0x0800 if not e.name.isascii() else 0
        offset = out.tell()
        align = _alignment_for(e)
        extra = b""
        if align:
            # data starts after the 30-byte header, the name and the extra field
            base = offset + 30 + len(name_b)
            pad = (-(base + 6)) % align
            extra = struct.pack("<HHH", ALIGN_EXTRA_ID, 2 + pad, align) + b"\0" * pad
        version = 20 if e.method == 8 else 10
        out.write(struct.pack("<IHHHHHIIIHH", 0x04034B50, version, flags, e.method,
                              DOS_TIME, DOS_DATE, e.crc, len(e.raw), e.uncompressed_size,
                              len(name_b), len(extra)))
        out.write(name_b)
        out.write(extra)
        if align:
            assert out.tell() % align == 0
        out.write(e.raw)
        if offset > 0xFFFFFFFF or len(e.raw) > 0xFFFFFFFF:
            raise ApkError("ZIP64 output is not supported")
        central.write(struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 0x0314, version, flags,
                                  e.method, DOS_TIME, DOS_DATE, e.crc, len(e.raw),
                                  e.uncompressed_size, len(name_b), 0, 0, 0, 0,
                                  e.external_attr & 0xFFFFFFFF, offset))
        central.write(name_b)
    cd_offset = out.tell()
    cd = central.getvalue()
    out.write(cd)
    n = len(entries)
    if n > 0xFFFF:
        raise ApkError("too many entries for a non-ZIP64 archive")
    out.write(struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, n, n, len(cd), cd_offset, 0))
    return out.getvalue()


def check_alignment(apk_bytes: bytes) -> list[str]:
    """Return a list of alignment problems (empty when the APK is aligned)."""
    problems = []
    with zipfile.ZipFile(io.BytesIO(apk_bytes)) as zf:
        for info in zf.infolist():
            if info.compress_type != 0:
                continue
            nlen, xlen = struct.unpack_from("<HH", apk_bytes, info.header_offset + 26)
            data_off = info.header_offset + 30 + nlen + xlen
            need = ALIGN_SO if info.filename.endswith(".so") else ALIGN_DEFAULT
            if data_off % need:
                problems.append(f"{info.filename}: data offset {data_off} not {need}-aligned")
    return problems
