#!/usr/bin/env python3
"""Full static check of a Korean build (NOT a device test).

usage: check_korean.py ORIGINAL.apk BUILT.apk translations/ko-KR.json OUTDIR
       [--box 900] [--no-preview]

Writes OUTDIR/check.json, OUTDIR/check.md and (unless --no-preview)
preview PNGs.  The previews contain the game's own Latin glyphs, so keep them
out of the repository.

Checks
 1. every translated phrase is stored exactly (decoded bytes == target),
    skip/untranslated phrases and the other 7 language slots are unchanged,
    en-US overrides are cleared only for translated ids
 2. format specifiers and {xx} control tokens are preserved (multiset)
 3. every character has a glyph (CP1252 game font or Korean atlas)
 4. English/European compatibility: no original phrase in any slot triggers
    the Korean conversion (kotext.c ko_needs_conversion via ctypes)
 5. lengths: UTF-8 byte length vs known fixed engine buffers, words longer than
    the engine's wrap buffers (127 / 254 bytes), distinct atlas characters per
    phrase vs borrowable byte slots (78 with case flags / 138)
 6. width model: width ratio Korean/English (font 0) and wrapped line count at
    a reference box width
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kosim  # noqa: E402
from pb3kpatch import elfpatch, korean  # noqa: E402
from pb3kpatch import translations as tr  # noqa: E402
from pb3kpatch.formats import phrases as ph  # noqa: E402

PM, PD = "assets/Data/Additional/Phrases_main.dat", "assets/Data/Additional/Phrases_data.dat"

# Fixed-size engine buffers that receive phrase text without a size limit
# (static analysis, docs/KOREAN_RENDERING.md section 6): phrase id -> max bytes.
FIXED_BUFFERS = {1513: 31, 1514: 31, 2600: 50, 2601: 50, 1517: 240, 2196: 240, 3016: 240}
TOKEN_FIND = re.compile(r"\{[0-9A-F]{2}\}|%[-+ #0]*\d*(?:\.\d+)?(?:ll|l|h)?[diouxXeEfgGcsp%]")


def load_table(z: zipfile.ZipFile) -> ph.PhraseTable:
    return ph.PhraseTable.decode(z.read(PM), z.read(PD))


def glyph_map_from_apk(z: zipfile.ZipFile) -> bytes:
    lib = z.read("lib/arm64-v8a/libpb3ko.so")
    i = elfpatch.blob_region(lib, elfpatch.GLYPH_MARKER) + 32
    count = int.from_bytes(lib[i + 12:i + 16], "little")
    return lib[i:i + 64 + 12 * count]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("original")
    ap.add_argument("built")
    ap.add_argument("translations")
    ap.add_argument("outdir")
    ap.add_argument("--box", type=float, default=900.0, help="reference wrap width (font-0 px)")
    ap.add_argument("--no-preview", action="store_true")
    a = ap.parse_args()
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)

    zo, zb = zipfile.ZipFile(a.original), zipfile.ZipFile(a.built)
    to, tb = load_table(zo), load_table(zb)
    tf = tr.TranslationFile.load(a.translations)
    fe_dat = zo.read(korean.FE_DAT)
    gm = glyph_map_from_apk(zb)
    met = kosim.Metrics(fe_dat, gm)
    lib = kosim.host_kotext()
    res: dict = {"errors": [], "warnings": []}
    err, warn = res["errors"].append, res["warnings"].append

    # 1. storage
    translated = {e.id: e for e in tf.entries if e.status in ("translated", "reviewed") and e.target}
    stored_ok = 0
    for pid in range(to.phrases):
        for slot in range(ph.SLOTS):
            o, b = to.slots[slot][pid], tb.slots[slot][pid]
            if slot == ph.ENGLISH and pid in translated:
                want = korean.encode_phrase(translated[pid].target)[0]
                if b != want:
                    err(f"#{pid}: stored bytes differ from the translation")
                else:
                    stored_ok += 1
            elif slot == ph.EN_US and pid in translated:
                if b is not None:
                    err(f"#{pid}: en-US override not cleared")
            elif o != b:
                err(f"#{pid} slot {slot}: changed although not translated")
    skips = [e for e in tf.entries if e.status == "skip"]
    res["storage"] = {"translated_stored": stored_ok, "translated_expected": len(translated),
                      "skip_entries_unchanged": sum(1 for e in skips
                                                    if to.slots[1][e.id] == tb.slots[1][e.id]),
                      "skip_entries": len(skips)}

    # 2. tokens
    tok_bad = []
    for e in translated.values():
        if collections.Counter(TOKEN_FIND.findall(e.source)) != collections.Counter(TOKEN_FIND.findall(e.target)):
            tok_bad.append(e.id)
    for pid in tok_bad:
        err(f"#{pid}: format/control tokens differ")
    res["tokens"] = {"checked": len(translated), "mismatch": tok_bad}

    # 3. glyphs
    missing = collections.Counter()
    for e in translated.values():
        for ch in tr.TOKEN_RE.sub("", e.target):
            if met.char_w(0, ch) is None:
                missing[ch] += 1
    for ch, n in missing.items():
        err(f"no glyph for {ch!r} (U+{ord(ch):04X}), {n} uses")
    res["glyphs"] = {"atlas_glyphs": len(met.glyphs), "missing": "".join(sorted(missing))}

    # 4. English / European compatibility
    triggered = []
    total = 0
    for slot in range(ph.SLOTS):
        for pid, raw in enumerate(to.slots[slot]):
            if raw is None:
                continue
            total += 1
            if lib.ko_needs_conversion(raw):
                triggered.append((slot, pid))
    for slot, pid in triggered:
        err(f"original phrase #{pid} slot {slot} would be converted (compatibility)")
    untranslated_utf8 = [pid for pid in range(tb.phrases) if pid not in translated and tb.slots[1][pid]
                         and lib.ko_needs_conversion(tb.slots[1][pid])]
    res["compat"] = {"original_phrases_checked": total, "would_convert": len(triggered),
                     "non_korean_entries_converted": len(untranslated_utf8)}

    # 5. lengths
    rows = []
    for pid, e in sorted(translated.items()):
        raw = korean.encode_phrase(e.target)[0]
        src = tr.text_to_bytes(e.source, "cp1252")
        longest_word = max((len(w.encode()) for w in re.split(r"[ \n]", e.target)), default=0)
        distinct = len({c for c in e.target if korean.needs_atlas(c) and ord(c) >= 0x100})
        wsrc, wtgt = met.width(0, e.source.replace("\n", " ")), met.width(0, e.target.replace("\n", " "))
        lines_src = len(met.wrap(0, tr.TOKEN_RE.sub("", e.source), a.box))
        lines_tgt = len(met.wrap(0, tr.TOKEN_RE.sub("", e.target), a.box))
        rows.append({"id": pid, "src_bytes": len(src), "bytes": len(raw), "longest_word": longest_word,
                     "distinct": distinct, "w_src": round(wsrc, 1), "w_tgt": round(wtgt, 1),
                     "ratio": round(wtgt / wsrc, 2) if wsrc else None,
                     "lines_src": lines_src, "lines_tgt": lines_tgt})
        lim = FIXED_BUFFERS.get(pid)
        if lim is not None and len(raw) > lim:
            err(f"#{pid}: {len(raw)} bytes > fixed engine buffer {lim}")
        if longest_word > 254:
            err(f"#{pid}: a run without spaces is {longest_word} bytes (> wrap buffer 254)")
        elif longest_word > 127:
            warn(f"#{pid}: a run without spaces is {longest_word} bytes (> 127-byte wrap in some boxes)")
        if distinct > 138:
            warn(f"#{pid}: {distinct} distinct Korean characters (drawn in pieces)")
    res["lengths"] = {
        "max_bytes": max(r["bytes"] for r in rows),
        "over_256_bytes": [r["id"] for r in rows if r["bytes"] > 255],
        "max_distinct": max(r["distinct"] for r in rows),
        "over_78_distinct": [r["id"] for r in rows if r["distinct"] > 78],
        "fixed_buffers_checked": sorted(FIXED_BUFFERS),
    }
    wide = sorted((r for r in rows if r["ratio"] and r["ratio"] > 1.25 and r["w_tgt"] > 150),
                  key=lambda r: -r["ratio"])
    more_lines = [r for r in rows if r["lines_tgt"] > r["lines_src"]]
    ratios = sorted(r["ratio"] for r in rows if r["ratio"])
    res["width"] = {"box": a.box, "wider_than_125pct": len(wide),
                    "top_wider": [(r["id"], r["ratio"], r["w_src"], r["w_tgt"]) for r in wide[:25]],
                    "more_wrapped_lines": len(more_lines),
                    "more_lines_ids": [(r["id"], r["lines_src"], r["lines_tgt"]) for r in more_lines[:40]],
                    "median_ratio": ratios[len(ratios) // 2] if ratios else None}
    (out / "check.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    # previews
    if not a.no_preview:
        amct = zb.read(korean.FE_AMCT)
        menu_ids = [i for i in (0, 2, 9, 13, 249, 742, 748, 1105, 1149, 1425, 1741) if i in translated]
        lines = [(1, translated[menu_ids[0]].target)] + [(0, f"{translated[i].source}  →  {translated[i].target}")
                                                         for i in menu_ids]
        kosim.render(amct, fe_dat, gm, lines, out / "preview_menu.png", lib)
        longest = sorted(rows, key=lambda r: -r["bytes"])[:6]
        for n, r in enumerate(longest):
            e = translated[r["id"]]
            wrapped = met.wrap(0, tr.TOKEN_RE.sub("", e.target), a.box)
            kosim.render(amct, fe_dat, gm, [(0, f"#{e.id}")] + [(0, ln) for ln in wrapped],
                         out / f"preview_long_{n + 1}_{e.id}.png", lib)
        eng = [(0, "Play  Options  Controls  Multiplayer"), (0, "Caf\u00e9 \u00fcber \u00e7a \u2026 \u20ac 100%"),
               (1, "PAYBACK 3")]
        kosim.render(amct, fe_dat, gm, eng, out / "preview_english.png", lib)

    md = [f"# Korean build check\n", f"- errors: {len(res['errors'])}, warnings: {len(res['warnings'])}"]
    for k in ("storage", "tokens", "glyphs", "compat", "lengths", "width"):
        md.append(f"\n## {k}\n```\n{json.dumps(res[k], ensure_ascii=False, indent=1)}\n```")
    if res["errors"]:
        md.append("\n## errors\n" + "\n".join(f"- {x}" for x in res["errors"][:200]))
    if res["warnings"]:
        md.append("\n## warnings\n" + "\n".join(f"- {x}" for x in res["warnings"][:200]))
    (out / "check.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"errors": len(res["errors"]), "warnings": len(res["warnings"]),
                      **{k: res[k] for k in ("storage", "compat", "glyphs")}}, ensure_ascii=False, indent=1))
    return 1 if res["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
