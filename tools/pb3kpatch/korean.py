"""Korean rendering support: Hangul glyph atlas, glyph map and settings blob.

The game's FE atlas (Data/Additional/FE.amct, 2048x2048 RGBA4444) is extended
downwards with Hangul glyphs rendered from Noto Sans KR.  The engine
normalises sprite UVs by the real texture size when it loads FE.dat, so the
existing sprites keep working in the taller texture.  libpb3ko.so gets a
glyph map (code point -> rectangle) and swaps the glyphs in per draw call.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

from .formats.amct import Amct, AmctError, FMT_RGBA4444

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FONT = ROOT / "fonts" / "NotoSansKR-ExtraBold-subset.ttf"
DEFAULT_LIB = ROOT / "native" / "pb3ko" / "prebuilt" / "arm64-v8a" / "libpb3ko.so"

FE_AMCT = "assets/Data/Additional/FE.amct"
FE_DAT = "assets/Data/Additional/FE.dat"
NUM_SPRITES = 0x311
FONT0_BASE = 0x211
REF_A = (21, 21, 0, 2024, 988)   # font-0 'A' in FE.dat: w, h, yoff, x, y

GLYPH_CAPACITY = 12000
MAP_MAGIC = b"PB3KOGM1"
CFG_MAGIC = b"PB3KOCF1"
CAT_NAMES = {"shoot": 1, "hit": 2, "crash": 3, "ui": 4}


class KoreanError(Exception):
    pass


# ---------------------------------------------------------------- charsets
def ksx1001_hangul() -> list[str]:
    """The 2,350 precomposed syllables of KS X 1001 (EUC-KR B0A1..C8FE)."""
    out = []
    for hi in range(0xB0, 0xC9):
        for lo in range(0xA1, 0xFF):
            out.append(bytes([hi, lo]).decode("euc_kr"))
    return out


def all_hangul() -> list[str]:
    return [chr(c) for c in range(0xAC00, 0xD7A4)]


COMPAT_JAMO = [chr(c) for c in range(0x3131, 0x3164)]
EXTRA_SYMBOLS = list("·※★☆○●◎◇◆□■△▲▽▼→←↑↓〈〉《》「」『』【】〔〕、。～！？")


def needs_atlas(ch: str) -> bool:
    try:
        ch.encode("cp1252")
        return False
    except UnicodeEncodeError:
        return True


def charset(name: str, texts: list[str]) -> list[str]:
    base = {"ksx1001": ksx1001_hangul, "full": all_hangul, "used": lambda: []}
    if name not in base:
        raise KoreanError(f"unknown Hangul set {name!r}")
    chars = set(base[name]()) | set(COMPAT_JAMO) | set(EXTRA_SYMBOLS)
    for t in texts:
        chars.update(c for c in t if needs_atlas(c) and ord(c) >= 0x100)
    return sorted(chars)


def encode_phrase(text: str) -> tuple[bytes, str]:
    """Bytes for a phrase: CP1252 when possible (unchanged engine path),
    UTF-8 otherwise (handled by libpb3ko)."""
    from . import translations as tr
    try:
        return tr.text_to_bytes(text, "cp1252"), "cp1252"
    except UnicodeEncodeError:
        return tr.text_to_bytes(text, "utf-8"), "utf-8"


# ---------------------------------------------------------------- FE.dat
def parse_fe_dat(data: bytes) -> list[tuple]:
    p, ents = 0, []
    for _ in range(NUM_SPRITES):
        w, h = struct.unpack_from("<HH", data, p)
        p += 4
        if w == 0xFFFF:
            ents.append(("alias", h))
        elif w > 0 and h > 0:
            yo, x, y = struct.unpack_from("<bHH", data, p)
            p += 5
            ents.append((w, h, yo, x, y))
        else:
            ents.append((w, h))
    return ents


# ---------------------------------------------------------------- atlas
@dataclass
class AtlasResult:
    amct: bytes
    glyph_map: bytes
    chars: list[str]
    missing: list[str]
    width: int
    height: int
    info: dict = field(default_factory=dict)


def _render_glyphs(chars: list[str], font_path: Path, size: int):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:  # pragma: no cover
        raise KoreanError("Pillow is required for the Korean atlas: pip install pillow") from exc
    font = ImageFont.truetype(str(font_path), size)
    ascent, descent = font.getmetrics()
    ref = font.getbbox("한")
    # one common baseline for every glyph; cell covers the Hangul ink box
    top = ref[1] - 1
    cell_h = (ref[3] + 1) - top
    adv = round(font.getlength("한"))
    cell_w = adv + 2             # 1 px spacing on both sides
    glyphs, missing = {}, []
    for ch in chars:
        bb = font.getbbox(ch)
        if bb[2] <= bb[0] or bb[3] <= bb[1]:
            missing.append(ch)
            continue
        w = max(cell_w, round(font.getlength(ch)) + 2) if ord(ch) < 0x1100 else cell_w
        img = Image.new("L", (w, cell_h), 0)
        d = ImageDraw.Draw(img)
        d.text(((w - font.getlength(ch)) / 2, -top), ch, font=font, fill=255)
        glyphs[ch] = img
    ink_center = ((ref[1] + ref[3]) / 2) - top      # edge coordinates from cell top
    return glyphs, missing, cell_w, cell_h, ink_center, (ref[3] - ref[1])


def build_atlas(fe_amct: bytes, fe_dat: bytes, chars: list[str], font_path: Path = DEFAULT_FONT,
                size: int = 30, ink_target: float = 24.0) -> AtlasResult:
    ents = parse_fe_dat(fe_dat)
    if ents[FONT0_BASE + ord("A")] != REF_A:
        raise KoreanError(f"FE.dat font metrics differ from 3.0.3 ({ents[FONT0_BASE + ord('A')]})")
    tex = Amct.parse(fe_amct)
    if tex.fmt != FMT_RGBA4444 or tex.mips != 1 or (tex.width, tex.height) != (2048, 2048):
        raise KoreanError(f"unexpected FE.amct ({tex.width}x{tex.height}, format {tex.fmt}); already patched?")
    glyphs, missing, cell_w, cell_h, ink_center, ink_h = _render_glyphs(chars, font_path, size)
    W = tex.width
    pitch_y = cell_h + 2
    x = y = 0
    rects = {}
    for ch in sorted(glyphs, key=ord):
        g = glyphs[ch]
        if x + g.width + 2 > W:
            x, y = 0, y + pitch_y
        rects[ch] = (x + 1, y + 1, g.width, g.height)
        x += g.width + 2
    ext_h = y + pitch_y
    ext_h = (ext_h + 255) // 256 * 256
    H = tex.height + ext_h
    if H > 8192:
        raise KoreanError(f"atlas would be {W}x{H}; use a smaller Hangul set")
    if len(rects) > GLYPH_CAPACITY:
        raise KoreanError("too many glyphs for the glyph map")
    # RGBA4444 little-endian words, R in the top nibble.  White, alpha = coverage.
    ext = bytearray(b"\xf0\xff" * (W * ext_h))
    for ch, (gx, gy, gw, gh) in rects.items():
        px = glyphs[ch].tobytes()
        for r in range(gh):
            row = px[r * gw:(r + 1) * gw]
            o = ((gy + r) * W + gx) * 2
            for c, v in enumerate(row):
                if v:
                    ext[o + 2 * c] = 0xF0 | (v * 15 + 127) // 255
    tex2 = Amct(tex.header, tex.fmt, 1, W, H, tex.pixels + bytes(ext))
    k = ink_target / ink_h
    entries = []
    for ch, (gx, gy, gw, gh) in sorted(rects.items(), key=lambda kv: ord(kv[0])):
        # stored h is one less than the rows drawn (engine draws h+1 rows)
        entries.append(struct.pack("<IHHHH", ord(ch), gx, gy + tex.height, gw, gh - 1))
    header = struct.pack("<8sIIHHffffI24s", MAP_MAGIC, 1, len(entries), W, H, k,
                         ink_center + 0.5, 11.0, 22.0, 0, b"")
    # The engine's quad starts half a row above the rectangle (v0 = y - 0.5),
    # so the quad-relative ink centre is ink_center + 0.5; the font-0 'A'
    # (rows 0..20) likewise has its centre at 11.0 and a quad height of 22.
    gm = header + b"".join(entries)
    return AtlasResult(tex2.to_bytes(), gm, sorted(rects, key=ord), missing, W, H,
                       {"cell": [cell_w, cell_h], "font_px": size, "k": k, "glyphs": len(rects),
                        "ink_height_px": ink_h})


# ---------------------------------------------------------------- settings
TOUCH_MODES = {"off": 0, "buttons": 1, "all": 2, 0: 0, 1: 1, 2: 2}

@dataclass
class HapticsConfig:
    text: bool = True
    haptics: bool = True
    touch: object = "buttons"   # "off" | "buttons" (UI buttons only) | "all" (every touch)
    events: bool = True
    strength: int = 50
    log_sounds: bool = False
    min_vol3d: int = 30
    touch_ms: int = 12
    shoot_ms: int = 25
    hit_ms: int = 45
    crash_ms: int = 70
    ui_ms: int = 12
    min_interval_ms: int = 40
    samples: dict = field(default_factory=dict)   # {"shoot": [ids], ...}

    def pack(self) -> bytes:
        cats = bytearray(128)
        for name, ids in self.samples.items():
            if name not in CAT_NAMES:
                raise KoreanError(f"unknown haptic category {name!r}")
            for i in ids:
                if not 0 <= int(i) < 128:
                    raise KoreanError(f"sample id {i} out of range")
                cats[int(i)] = CAT_NAMES[name]
        st = max(0, min(100, int(self.strength)))
        touch = TOUCH_MODES.get(self.touch, None) if not isinstance(self.touch, bool) else int(self.touch)
        if touch is None:
            raise KoreanError("touch must be off, buttons or all")
        return struct.pack("<8s8B5HH4x128s", CFG_MAGIC, int(self.text), int(self.haptics),
                           touch, int(self.events), st, int(self.log_sounds),
                           max(0, min(100, int(self.min_vol3d))), 0,
                           self.touch_ms, self.shoot_ms, self.hit_ms, self.crash_ms, self.ui_ms,
                           self.min_interval_ms, bytes(cats))


def build_lib(lib: bytes, glyph_map: bytes, cfg: HapticsConfig) -> bytes:
    from . import elfpatch
    lib = elfpatch.patch_blob(lib, elfpatch.GLYPH_MARKER, 32, glyph_map, 64 + 12 * GLYPH_CAPACITY)
    lib = elfpatch.patch_blob(lib, elfpatch.CONFIG_MARKER, 16, cfg.pack(), 160)
    return lib


__all__ = ["AmctError", "KoreanError", "build_atlas", "build_lib", "charset", "encode_phrase",
           "HapticsConfig", "ksx1001_hangul", "DEFAULT_FONT", "DEFAULT_LIB"]
