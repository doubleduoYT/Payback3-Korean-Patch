"""Tests for the Korean text layer tooling (synthetic data only, no game files)."""
import hashlib
import io
import json
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from pb3kpatch import cli, elfpatch, korean
from pb3kpatch import translations as tr
from pb3kpatch.formats import phrases as ph
from pb3kpatch.formats.amct import Amct

from helpers import make_apk, make_profile

ROOT = Path(__file__).resolve().parents[1]
LIB = korean.DEFAULT_LIB


def synthetic_fe() -> tuple[bytes, bytes]:
    """2048x2048 RGBA4444 AMCT (transparent) + FE.dat with the 3.0.3 'A' metrics."""
    pixels = b"\xf0\xff" * (2048 * 2048)
    payload = ph.lzma_alone_compress(pixels)
    hdr = b"TCMA" + struct.pack("<II", 0, len(payload)) + bytes([3, 0, 0, 1]) + struct.pack("<HH", 2048, 2048)
    dat = bytearray()
    for i in range(korean.NUM_SPRITES):
        if i == korean.FONT0_BASE + ord("A"):
            w, h, yo, x, y = korean.REF_A
            dat += struct.pack("<HHbHH", w, h, yo, x, y)
        else:
            dat += struct.pack("<HH", 0, 0)
    dat += struct.pack("<H", 0)
    return hdr + payload, bytes(dat)


def test_charsets():
    ks = korean.ksx1001_hangul()
    assert len(ks) == 2350 and ks[0] == "가" and ks[-1] == "힝"
    cs = korean.charset("used", ["똠방각하 é…", "뷁"])
    assert "똠" in cs and "뷁" in cs and "é" not in cs and "…" not in cs
    assert "ㅋ" in cs  # compatibility jamo always included
    assert len(korean.charset("full", [])) > 11172


def test_encode_phrase_prefers_cp1252():
    assert korean.encode_phrase("Café {05}x") == (b"Caf\xe9 \x05x", "cp1252")
    raw, codec = korean.encode_phrase("설정 {02}é")
    assert codec == "utf-8" and raw == "설정 ".encode() + b"\x02" + "é".encode()


def test_haptics_config_pack():
    cfg = korean.HapticsConfig(strength=150, samples={"shoot": [3, 7], "crash": [9]})
    b = cfg.pack()
    assert len(b) == 160 and b[:8] == b"PB3KOCF1"
    assert b[12] == 100  # strength clamped
    cats = b[32:]
    assert cats[3] == 1 and cats[7] == 1 and cats[9] == 3 and cats[0] == 0
    with pytest.raises(korean.KoreanError):
        korean.HapticsConfig(samples={"jump": [1]}).pack()
    # touch mode: buttons only by default, "all" = every touch, "off"
    assert b[10] == 1
    assert korean.HapticsConfig(touch="all").pack()[10] == 2
    assert korean.HapticsConfig(touch="off").pack()[10] == 0
    assert korean.HapticsConfig(touch=False).pack()[10] == 0
    with pytest.raises(korean.KoreanError):
        korean.HapticsConfig(touch="sometimes").pack()


def test_atlas_and_glyph_map():
    fe_amct, fe_dat = synthetic_fe()
    res = korean.build_atlas(fe_amct, fe_dat, korean.charset("used", ["한글 테스트"]))
    tex = Amct.parse(res.amct)
    assert (tex.width, tex.height) == (2048, res.height) and res.height % 256 == 0
    assert tex.pixels[:2048 * 2048 * 2] == b"\xf0\xff" * (2048 * 2048)  # original part untouched
    magic, ver, count, tw, th, k, gc, cc, rh = struct.unpack_from("<8sIIHHffff", res.glyph_map)
    assert magic == b"PB3KOGM1" and ver == 1 and (tw, th) == (2048, res.height)
    assert count == len(res.chars) and 0.5 < k < 1.2 and cc == 11.0 and rh == 22.0
    cps = [struct.unpack_from("<I", res.glyph_map, 64 + 12 * i)[0] for i in range(count)]
    assert cps == sorted(cps) and ord("한") in cps
    # every glyph rectangle lies in the new area and has ink
    import numpy as np
    words = np.frombuffer(tex.pixels, dtype="<u2").reshape(tex.height, tex.width)
    i = cps.index(ord("한"))
    cp, x, y, w, h = struct.unpack_from("<IHHHH", res.glyph_map, 64 + 12 * i)
    assert y >= 2048 and (words[y:y + h + 1, x:x + w] & 15).max() == 15


def test_atlas_rejects_wrong_fe():
    fe_amct, fe_dat = synthetic_fe()
    bad = bytearray(fe_dat)
    off = 4 * (korean.FONT0_BASE + ord("A"))
    bad[off] = 22
    with pytest.raises(korean.KoreanError):
        korean.build_atlas(fe_amct, bytes(bad), ["한"])


@pytest.mark.skipif(not LIB.exists(), reason="prebuilt libpb3ko.so missing")
def test_elf_needed_rename_and_blobs():
    lib = LIB.read_bytes()
    elf = elfpatch.Elf64(lib)
    assert elf.needed()[0] == "libOpenSLES.so"
    out = elfpatch.replace_needed(lib, "libOpenSLES.so", "libpb3ko.so")
    assert elfpatch.Elf64(out).needed()[0] == "libpb3ko.so" and len(out) == len(lib)
    with pytest.raises(elfpatch.ElfError):
        elfpatch.replace_needed(out, "libOpenSLES.so", "libpb3ko.so")
    with pytest.raises(elfpatch.ElfError):
        elfpatch.replace_needed(lib, "libOpenSLES.so", "libtoolongname12345.so")
    gm = b"PB3KOGM1" + b"\1" * 100
    patched = korean.build_lib(lib, gm, korean.HapticsConfig())
    i = patched.find(elfpatch.GLYPH_MARKER)
    assert patched[i + 32:i + 32 + len(gm)] == gm
    j = patched.find(elfpatch.CONFIG_MARKER)
    assert patched[j + 16:j + 24] == b"PB3KOCF1"
    with pytest.raises(elfpatch.ElfError):  # second patch refused
        korean.build_lib(patched, gm, korean.HapticsConfig())


@pytest.mark.skipif(shutil.which("cc") is None, reason="no host C compiler")
def test_native_kotext_unit(tmp_path):
    exe = tmp_path / "t"
    src = ROOT / "native" / "pb3ko"
    subprocess.run(["cc", "-std=c11", "-Wall", "-I", str(src / "src"), str(src / "tests" / "test_kotext.c"),
                    str(src / "src" / "kotext.c"), "-o", str(exe)], check=True)
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


@pytest.mark.skipif(not LIB.exists(), reason="prebuilt libpb3ko.so missing")
def test_patch_korean_end_to_end(tmp_path):
    fe_amct, fe_dat = synthetic_fe()
    fake_game = LIB.read_bytes()  # any arm64 ELF that needs libOpenSLES.so
    apk = make_apk({korean.FE_AMCT: fe_amct, korean.FE_DAT: fe_dat, cli.LIBPAYBACK: fake_game})
    (tmp_path / "in.apk").write_bytes(apk)
    prof = make_profile(apk)
    prof["libpayback3_sha256"] = hashlib.sha256(fake_game).hexdigest()
    (tmp_path / "p.json").write_text(json.dumps(prof))
    run = lambda *a: cli.main([str(x) for x in a])  # noqa: E731
    assert run("--profile", tmp_path / "p.json", "extract-text", tmp_path / "in.apk", "-o", tmp_path / "ko.json") == 0
    (tmp_path / "ts.json").write_text(json.dumps({"_c": "test", "1": "옵션 테스트"}), encoding="utf-8")
    args = ["--profile", tmp_path / "p.json", "patch", tmp_path / "in.apk", "-t", tmp_path / "ko.json",
            "--korean", "--test-strings", tmp_path / "ts.json", "--key-dir", tmp_path / "key",
            "--hangul-set", "used", "--haptic-strength", "70"]
    assert run(*args, "-o", tmp_path / "a.apk", "--report", tmp_path / "r.json") == 0
    assert run(*args, "-o", tmp_path / "b.apk") == 0
    a = (tmp_path / "a.apk").read_bytes()
    assert a == (tmp_path / "b.apk").read_bytes()  # reproducible
    with zipfile.ZipFile(io.BytesIO(a)) as z:
        t = ph.PhraseTable.decode(z.read(cli.PHRASES_MAIN), z.read(cli.PHRASES_DATA))
        assert t.slots[ph.ENGLISH][1] == "옵션 테스트".encode()
        assert t.slots[ph.ENGLISH][0] == b"Play"
        game = z.read(cli.LIBPAYBACK)
        ko = z.read(cli.LIBKO)
        assert Amct.parse(z.read(korean.FE_AMCT)).height > 2048
    assert elfpatch.Elf64(game).needed()[0] == "libpb3ko.so"
    j = ko.find(elfpatch.CONFIG_MARKER)
    assert ko[j + 16 + 12] == 70
    rep = json.loads((tmp_path / "r.json").read_text())
    assert rep["utf8_phrases"] == 1 and rep["korean"]["chars_without_glyph"] == ""
    # an already patched APK is refused
    (tmp_path / "again.apk").write_bytes(a)
    prof2 = make_profile(a)
    prof2["libpayback3_sha256"] = prof["libpayback3_sha256"]
    (tmp_path / "p2.json").write_text(json.dumps(prof2))
    assert run("--profile", tmp_path / "p2.json", "patch", tmp_path / "again.apk", "-t", tmp_path / "ko.json",
               "--korean", "--key-dir", tmp_path / "key", "-o", tmp_path / "c.apk") == 2


def test_korean_target_without_flag_still_refused(tmp_path):
    apk = make_apk()
    (tmp_path / "in.apk").write_bytes(apk)
    (tmp_path / "p.json").write_text(json.dumps(make_profile(apk)))
    cli.main(["--profile", str(tmp_path / "p.json"), "extract-text", str(tmp_path / "in.apk"),
              "-o", str(tmp_path / "ko.json")])
    tf = tr.TranslationFile.load(tmp_path / "ko.json")
    tf.by_id()[0].target, tf.by_id()[0].status = "플레이", "translated"
    tf.save(tmp_path / "ko.json")
    assert cli.main(["--profile", str(tmp_path / "p.json"), "patch", str(tmp_path / "in.apk"), "-t",
                     str(tmp_path / "ko.json"), "-o", str(tmp_path / "o.apk"),
                     "--key-dir", str(tmp_path / "k")]) == 2


@pytest.mark.skipif(not LIB.exists() or shutil.which("cc") is None, reason="needs prebuilt lib and a C compiler")
def test_check_korean_script(tmp_path):
    """scripts/check_korean.py on a synthetic build: 0 errors, tokens and glyphs checked."""
    fe_amct, fe_dat = synthetic_fe()
    fake_game = LIB.read_bytes()
    apk = make_apk({korean.FE_AMCT: fe_amct, korean.FE_DAT: fe_dat, cli.LIBPAYBACK: fake_game})
    (tmp_path / "in.apk").write_bytes(apk)
    prof = make_profile(apk)
    prof["libpayback3_sha256"] = hashlib.sha256(fake_game).hexdigest()
    (tmp_path / "p.json").write_text(json.dumps(prof))
    run = lambda *a: cli.main([str(x) for x in a])  # noqa: E731
    assert run("--profile", tmp_path / "p.json", "extract-text", tmp_path / "in.apk", "-o", tmp_path / "ko.json") == 0
    tf = tr.TranslationFile.load(tmp_path / "ko.json")
    tf.by_id()[1].target, tf.by_id()[1].status = "옵션 테스트", "translated"
    tf.save(tmp_path / "ko.json")
    assert run("--profile", tmp_path / "p.json", "patch", tmp_path / "in.apk", "-t", tmp_path / "ko.json",
               "--korean", "--hangul-set", "used", "--key-dir", tmp_path / "key", "-o", tmp_path / "a.apk") == 0
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_korean.py"), str(tmp_path / "in.apk"),
                        str(tmp_path / "a.apk"), str(tmp_path / "ko.json"), str(tmp_path / "chk"), "--no-preview"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    res = json.loads((tmp_path / "chk" / "check.json").read_text())
    assert res["errors"] == [] and res["storage"]["translated_stored"] == 1
    assert res["glyphs"]["missing"] == "" and res["tokens"]["mismatch"] == []
