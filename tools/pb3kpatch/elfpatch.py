"""Minimal ELF64 (AArch64 shared object) helpers for the Korean patch.

* ``replace_needed`` renames one DT_NEEDED entry of libpayback3.so in place,
  so the dynamic linker loads libpb3ko.so as a dependency.  The .dynamic
  section has no spare slots, so instead of adding an entry, the
  libOpenSLES.so entry is taken over and libpb3ko.so lists libOpenSLES.so
  as its own dependency (bionic resolves symbols breadth-first over the
  whole dependency tree, so libpayback3 still finds slCreateEngine & co.).
* ``patch_blob`` overwrites a reserved, marker-tagged data block of
  libpb3ko.so (glyph map / default settings).
"""
from __future__ import annotations

import struct

DT_NULL, DT_NEEDED, DT_STRTAB, DT_STRSZ = 0, 1, 5, 10
DT_SONAME, DT_RPATH, DT_RUNPATH = 14, 15, 29
DT_VERNEED, DT_VERNEEDNUM = 0x6FFFFFFE, 0x6FFFFFFF
PT_LOAD, PT_DYNAMIC = 1, 2


class ElfError(Exception):
    pass


class Elf64:
    def __init__(self, data: bytes):
        if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
            raise ElfError("not a little-endian ELF64 file")
        self.data = data
        (self.e_type, self.e_machine) = struct.unpack_from("<HH", data, 16)
        if self.e_machine != 183:
            raise ElfError("not an AArch64 ELF")
        self.phoff, self.shoff = struct.unpack_from("<QQ", data, 32)
        self.phentsize, self.phnum, self.shentsize, self.shnum, self.shstrndx = \
            struct.unpack_from("<HHHHH", data, 54)
        self.phdrs = [struct.unpack_from("<IIQQQQQQ", data, self.phoff + i * self.phentsize)
                      for i in range(self.phnum)]

    def vaddr_to_off(self, va: int) -> int:
        for p_type, _f, off, vaddr, _pa, filesz, _m, _al in self.phdrs:
            if p_type == PT_LOAD and vaddr <= va < vaddr + filesz:
                return off + (va - vaddr)
        raise ElfError(f"address 0x{va:x} is not file-backed")

    def dynamic(self) -> tuple[int, list[tuple[int, int, int]]]:
        """(file offset of .dynamic, [(entry offset, tag, value)])"""
        for p_type, _f, off, _v, _pa, filesz, _m, _al in self.phdrs:
            if p_type == PT_DYNAMIC:
                out = []
                for i in range(filesz // 16):
                    tag, val = struct.unpack_from("<qQ", self.data, off + 16 * i)
                    out.append((off + 16 * i, tag, val))
                    if tag == DT_NULL:
                        break
                return off, out
        raise ElfError("no PT_DYNAMIC")

    def dyn_value(self, tag: int) -> int | None:
        for _o, t, v in self.dynamic()[1]:
            if t == tag:
                return v
        return None

    def cstr(self, off: int) -> bytes:
        end = self.data.index(b"\0", off)
        return self.data[off:end]

    def needed(self) -> list[str]:
        stroff = self.vaddr_to_off(self.dyn_value(DT_STRTAB))
        return [self.cstr(stroff + v).decode() for _o, t, v in self.dynamic()[1] if t == DT_NEEDED]

    def string_refs(self) -> list[int]:
        """All .dynstr offsets referenced by .dynamic, .dynsym and verneed."""
        refs = []
        for _o, t, v in self.dynamic()[1]:
            if t in (DT_NEEDED, DT_SONAME, DT_RPATH, DT_RUNPATH):
                refs.append(v)
        # .dynsym through the section headers (present in the shipped lib)
        if self.shoff and self.shnum:
            for i in range(self.shnum):
                (_n, sh_type, _fl, _a, off, size, _l, _i, _al, entsize) = struct.unpack_from(
                    "<IIQQQQIIQQ", self.data, self.shoff + i * self.shentsize)
                if sh_type == 11 and entsize == 24:  # SHT_DYNSYM
                    for k in range(size // 24):
                        refs.append(struct.unpack_from("<I", self.data, off + 24 * k)[0])
        vn = self.dyn_value(DT_VERNEED)
        if vn is not None:
            off = self.vaddr_to_off(vn)
            for _ in range(self.dyn_value(DT_VERNEEDNUM) or 0):
                _ver, cnt, file_, aux, nxt = struct.unpack_from("<HHIII", self.data, off)
                refs.append(file_)
                a = off + aux
                for _ in range(cnt):
                    _h, _f, _o, name, anext = struct.unpack_from("<IHHII", self.data, a)
                    refs.append(name)
                    if not anext:
                        break
                    a += anext
                if not nxt:
                    break
                off += nxt
        return refs


def replace_needed(data: bytes, old: str, new: str) -> bytes:
    elf = Elf64(data)
    stroff = elf.vaddr_to_off(elf.dyn_value(DT_STRTAB))
    hits = [v for _o, t, v in elf.dynamic()[1] if t == DT_NEEDED and elf.cstr(stroff + v) == old.encode()]
    if len(hits) != 1:
        if new in elf.needed():
            raise ElfError(f"{new} is already a dependency (input already patched?)")
        raise ElfError(f"DT_NEEDED {old} not found")
    start = hits[0]
    if len(new) > len(old):
        raise ElfError("new name is longer than the entry it replaces")
    # nothing else may point into the bytes being rewritten
    refs = elf.string_refs()  # includes the DT_NEEDED entry itself once
    inside = [r for r in refs if start <= r <= start + len(old)]
    if len(inside) != 1:
        raise ElfError(f"{old} string is shared with other references (version needs or symbols);"
                       " refusing to patch")
    out = bytearray(data)
    p = stroff + start
    out[p:p + len(old) + 1] = new.encode().ljust(len(old) + 1, b"\0")
    return bytes(out)


GLYPH_MARKER = b"PB3KO-GLYPHBLOB\0"
CONFIG_MARKER = b"PB3KO-CONFIGBLB\0"


def blob_region(data: bytes, marker: bytes) -> int:
    i = data.find(marker)
    if i < 0 or data.find(marker, i + 1) >= 0:
        raise ElfError(f"marker {marker[:-1].decode()} not found exactly once in libpb3ko.so")
    return i


def patch_blob(data: bytes, marker: bytes, offset: int, payload: bytes, capacity: int) -> bytes:
    i = blob_region(data, marker)
    if len(payload) > capacity:
        raise ElfError(f"{marker[:-1].decode()}: payload {len(payload)} > capacity {capacity}")
    region = data[i + offset:i + offset + capacity]
    if len(region) != capacity or any(region):
        raise ElfError(f"{marker[:-1].decode()}: reserved area is not empty (already patched?)")
    out = bytearray(data)
    out[i + offset:i + offset + len(payload)] = payload
    return bytes(out)
