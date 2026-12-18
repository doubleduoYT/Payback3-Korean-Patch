"""Static model of the game's text metrics with the Korean layer (for checks
and previews; NOT a substitute for testing on a device).

Widths follow the engine: advance = sprite w (FE.dat w x UI scale) per byte,
bytes >= 0x80 without a glyph fall back to an ASCII look-alike, Hangul and
other atlas glyphs advance by glyph w x k (libpb3ko's formula).  The wrap
model mirrors FUN_0040d414: append byte by byte, measure, and break at the
last space once the line is wider than the box.
"""
from __future__ import annotations

import ctypes
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from pb3kpatch.korean import parse_fe_dat  # noqa: E402

FONT_BASE = (0x212, 0x5E)
ASCII_FALLBACK = (b"E?,f\".++^%S<O?Z??''\"\"---~?s>o?zY !cLoY|S\"cA<--R-o+23'uP.,1o>????AAAAAAACEEEE"
                  b"IIIIDNOOOOOxOUUUUYTsaaaaaaaceeeeiiiidnooooo/ouuuuyty")


class Metrics:
    def __init__(self, fe_dat: bytes, glyph_map: bytes | None = None):
        ents = parse_fe_dat(fe_dat)
        resolved = []
        for e in ents:
            while e and e[0] == "alias":
                e = ents[e[1]]
            resolved.append(e)
        self.w = [e[0] if e and e[0] != "alias" else 0 for e in resolved]
        self.glyphs: dict[int, int] = {}
        self.k = 1.0
        self.ref_h = 22.0
        if glyph_map:
            magic, ver, count, tw, th, k, gc, cc, rh = struct.unpack_from("<8sIIHHffff", glyph_map)
            assert magic == b"PB3KOGM1"
            self.k, self.ref_h = k, rh
            for i in range(count):
                cp, x, y, w, h = struct.unpack_from("<IHHHH", glyph_map, 64 + 12 * i)
                self.glyphs[cp] = w
        a0 = resolved[FONT_BASE[0] - 1 + ord("A")]
        a1 = resolved[FONT_BASE[1] - 1 + ord("A")]
        self.ratio = (1.0, (a1[1] + 1) / (a0[1] + 1))  # font-1 'A' height relative to font 0

    def byte_w(self, font: int, b: int) -> float:
        idx = FONT_BASE[font] - 1 + b
        w = self.w[idx] if idx < len(self.w) else 0
        if w <= 0 and b >= 0x80:
            idx = FONT_BASE[font] - 1 + ASCII_FALLBACK[b - 0x80]
            w = self.w[idx]
        return float(max(w, 0))

    def char_w(self, font: int, ch: str) -> float | None:
        """Advance of one character, None if it has no glyph ('?')."""
        if ch in "\n\r":
            return 0.0
        try:
            raw = ch.encode("cp1252")
            return self.byte_w(font, raw[0])
        except UnicodeEncodeError:
            pass
        w = self.glyphs.get(ord(ch))
        if w is None:
            return None
        return w * self.k * self.ratio[font]

    def width(self, font: int, text: str) -> float:
        total = 0.0
        for ch in text:
            if 1 <= ord(ch) <= 0x15 and ch != "\n":
                continue  # colour codes (icons are rare and counted as 0)
            w = self.char_w(font, ch)
            total += self.byte_w(font, ord("?")) if w is None else w
        return total

    def wrap(self, font: int, text: str, box: float) -> list[str]:
        lines = []
        for para in text.split("\n"):
            line = ""
            for word in para.split(" "):
                cand = word if not line else line + " " + word
                if line and self.width(font, cand) > box:
                    lines.append(line)
                    line = word
                else:
                    line = cand
            lines.append(line)
        return lines


def host_kotext() -> ctypes.CDLL:
    """Compile native/pb3ko/src/kotext.c for the host (needs cc)."""
    tmp = Path(tempfile.mkdtemp(prefix="kotext"))
    so = tmp / "kotext.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-o", str(so),
                    str(ROOT / "native/pb3ko/src/kotext.c")], check=True)
    lib = ctypes.CDLL(str(so))
    lib.ko_needs_conversion.argtypes = [ctypes.c_char_p]
    lib.ko_conv_output.restype = ctypes.c_void_p
    return lib


class _Ctx(ctypes.Structure):
    _fields_ = [("sprites", ctypes.POINTER(ctypes.c_float)), ("nsprites", ctypes.c_int),
                ("font_base", ctypes.POINTER(ctypes.c_int32)), ("upper", ctypes.c_char_p),
                ("lower", ctypes.c_char_p), ("map", ctypes.c_void_p), ("glyphs", ctypes.c_void_p)]


def _sprite_table(ents, tw, th, scale=1.0):
    t = [0.0] * (len(ents) * 7)
    for i, e in enumerate(ents):
        if e[0] == "alias":
            t[7 * i:7 * i + 7] = t[7 * e[1]:7 * e[1] + 7]
        elif len(e) == 5:
            w, h, yo, x, y = e
            t[7 * i:7 * i + 7] = [scale * yo, x / tw, (y - 0.5) / th, (x + w) / tw,
                                  (y + h + 0.5) / th, scale * w, scale * (h + 1)]
        else:
            t[7 * i + 5], t[7 * i + 6] = scale * e[0], scale * e[1]
    return t


def render(amct: bytes, fe_dat: bytes, glyph_map: bytes, lines: list[tuple[int, str]], out: Path,
           lib: ctypes.CDLL | None = None) -> None:
    """Draw (font, text) lines the way the engine would, through the real
    kotext.c conversion; ASCII fallback for glyph-less bytes like the engine."""
    import numpy as np
    from PIL import Image
    from pb3kpatch.formats.amct import Amct
    tex = Amct.parse(amct)
    words = np.frombuffer(tex.pixels, dtype="<u2").reshape(tex.height, tex.width)
    alpha = (words & 15).astype(np.float32) / 15.0
    ents = parse_fe_dat(fe_dat)
    table = (ctypes.c_float * (len(ents) * 7))(*_sprite_table(ents, tex.width, tex.height))
    base = (ctypes.c_int32 * 2)(*FONT_BASE)
    ident = bytes(range(256))
    gm_buf = ctypes.create_string_buffer(glyph_map, len(glyph_map))
    lib = lib or host_kotext()
    ctx = _Ctx(ctypes.cast(table, ctypes.POINTER(ctypes.c_float)), len(ents),
               ctypes.cast(base, ctypes.POINTER(ctypes.c_int32)), ident, ident,
               ctypes.addressof(gm_buf), ctypes.addressof(gm_buf) + 64)
    conv = ctypes.create_string_buffer(64 * 1024)
    rows = []
    for font, text in lines:
        raw = text.encode("utf-8")
        quads, x = [], 0.0
        if not lib.ko_needs_conversion(raw):
            raw = text.encode("cp1252", "replace")
        lib.ko_conv_init(conv, ctypes.byref(ctx), raw, 0)
        while lib.ko_conv_chunk(conv):
            out_bytes = ctypes.string_at(lib.ko_conv_output(conv))
            lib.ko_apply(conv, font)
            for b in out_bytes:
                idx = base[font] - 1 + b
                e = list(table[7 * idx:7 * idx + 7])
                if e[5] <= 0 and b >= 0x80:
                    idx = base[font] - 1 + ASCII_FALLBACK[b - 0x80]
                    e = list(table[7 * idx:7 * idx + 7])
                if b >= 0x16:
                    quads.append((x, e))
                x += e[5] if b >= 0x16 else 0
            lib.ko_restore(conv)
        rows.append((x, quads, 46 if font == 0 else 84))
    W = int(max([r[0] for r in rows] + [100])) + 20
    H = sum(r[2] for r in rows) + 10
    img = np.zeros((H, W), np.float32)
    y0 = 5
    for _w, quads, rh in rows:
        for qx, (yo, u0, v0, u1, v1, w, h) in quads:
            if w <= 0 or h <= 0:
                continue
            sx0, sx1 = int(u0 * tex.width), int(round(u1 * tex.width))
            sy0, sy1 = int(v0 * tex.height + 0.5), int(round(v1 * tex.height - 0.5))
            src = alpha[sy0:sy1, sx0:sx1]
            if src.size == 0:
                continue
            g = Image.fromarray((src * 255).astype(np.uint8)).resize(
                (max(1, int(round(w))), max(1, int(round(h)))), Image.BILINEAR)
            ga = np.asarray(g, np.float32) / 255
            ox, oy = int(10 + qx), int(y0 + yo)
            hh, ww = min(ga.shape[0], H - oy), min(ga.shape[1], W - ox)
            if hh > 0 and ww > 0:
                img[oy:oy + hh, ox:ox + ww] = np.maximum(img[oy:oy + hh, ox:ox + ww], ga[:hh, :ww])
        y0 += rh
    Image.fromarray((img * 255).astype(np.uint8)).save(out)
