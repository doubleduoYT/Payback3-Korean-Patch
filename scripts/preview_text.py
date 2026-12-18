#!/usr/bin/env python3
"""Offline preview of the Korean text layer (static check, NOT a device test).

Builds the host version of native/pb3ko/src/kotext.c, fills a sprite table
the way the game's FE.dat loader does (UVs normalised by the patched texture
size), runs the real conversion + sprite swap code, and draws the glyph
quads like the engine's glyph routine (advance = sprite w, quad at
y + yoff).  Output: a PNG to eyeball baseline, size and spacing.

usage: preview_text.py FE.amct FE.dat glyphmap.bin out.png "text" ["text" ...]
FE.amct / glyphmap.bin are the *patched* files (pb3kpatch patch --korean
--keep-work writes them), FE.dat is the game's original.
"""
import ctypes
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from pb3kpatch.formats.amct import Amct  # noqa: E402
from pb3kpatch.korean import parse_fe_dat  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402


class Ctx(ctypes.Structure):
    _fields_ = [("sprites", ctypes.POINTER(ctypes.c_float)), ("nsprites", ctypes.c_int),
                ("font_base", ctypes.POINTER(ctypes.c_int32)), ("upper", ctypes.c_char_p),
                ("lower", ctypes.c_char_p), ("map", ctypes.c_void_p), ("glyphs", ctypes.c_void_p)]


def build_host_lib(tmp: Path) -> ctypes.CDLL:
    so = tmp / "kotext.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-O1", "-o", str(so),
                    str(ROOT / "native/pb3ko/src/kotext.c")], check=True)
    return ctypes.CDLL(str(so))


def sprite_table(ents, tw, th, scale):
    t = [0.0] * (len(ents) * 7)
    for i, e in enumerate(ents):
        if e[0] == "alias":
            t[7 * i:7 * i + 7] = t[7 * e[1]:7 * e[1] + 7]
            continue
        if len(e) == 5:
            w, h, yo, x, y = e
            t[7 * i:7 * i + 7] = [scale * yo, x / tw, (y - 0.5) / th, (x + w) / tw,
                                  (y + h + 0.5) / th, scale * w, scale * (h + 1)]
        else:
            w, h = e
            t[7 * i + 5], t[7 * i + 6] = scale * w, scale * h
    return t


def main():
    amct, fedat, gmap, out, *texts = sys.argv[1:]
    tex = Amct.parse(Path(amct).read_bytes())
    words = np.frombuffer(tex.pixels, dtype="<u2").reshape(tex.height, tex.width)
    alpha = (words & 15).astype(np.float32) / 15.0
    ents = parse_fe_dat(Path(fedat).read_bytes())
    scale = 1.0
    table = (ctypes.c_float * (len(ents) * 7))(*sprite_table(ents, tex.width, tex.height, scale))
    base = (ctypes.c_int32 * 2)(0x212, 0x5E)
    ident = bytes(range(256))
    gm = Path(gmap).read_bytes()
    gm_buf = ctypes.create_string_buffer(gm, len(gm))
    with tempfile.TemporaryDirectory() as tmp:
        lib = build_host_lib(Path(tmp))
        lib.ko_conv_output.restype = ctypes.c_void_p
        ctx = Ctx(ctypes.cast(table, ctypes.POINTER(ctypes.c_float)), len(ents),
                  ctypes.cast(base, ctypes.POINTER(ctypes.c_int32)), ident, ident,
                  ctypes.addressof(gm_buf), ctypes.addressof(gm_buf) + 64)
        conv = ctypes.create_string_buffer(64 * 1024)
        lines = []
        for font in (0, 1):
            for text in texts:
                raw = text.encode("utf-8")
                lib.ko_conv_init(conv, ctypes.byref(ctx), raw, 0)
                quads = []
                x = 0.0
                while lib.ko_conv_chunk(conv):
                    out_bytes = ctypes.string_at(lib.ko_conv_output(conv))
                    lib.ko_apply(conv, font)
                    for b in out_bytes:
                        idx = base[font] - 1 + b
                        e = table[7 * idx:7 * idx + 7]
                        quads.append((x, e))
                        x += e[5]
                    lib.ko_restore(conv)
                lines.append((x, quads))
        W = int(max(l[0] for l in lines)) + 20
        H = sum(int(max([q[1][0] + q[1][6] for q in l[1]] + [30])) + 12 for l in lines) + 10
        img = np.zeros((H, W), np.float32)
        y0 = 6
        for width, quads in lines:
            img[y0, :] = 0.25  # reference line = text origin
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
                hh, ww = ga.shape
                hh = min(hh, H - oy)
                ww = min(ww, W - ox)
                img[oy:oy + hh, ox:ox + ww] = np.maximum(img[oy:oy + hh, ox:ox + ww], ga[:hh, :ww])
            y0 += int(max([q[1][0] + q[1][6] for q in quads] + [30])) + 12
        Image.fromarray((img * 255).astype(np.uint8)).save(out)
        print("wrote", out)


if __name__ == "__main__":
    main()
