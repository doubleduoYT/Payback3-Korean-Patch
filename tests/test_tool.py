import hashlib
import io
import json
import struct
import zipfile
from pathlib import Path

import pytest

from pb3kpatch import apkzip, axml, cli, signing
from pb3kpatch import translations as tr
from pb3kpatch.formats import phrases as ph

from helpers import make_apk, make_manifest, make_profile


@pytest.fixture()
def workspace(tmp_path):
    apk = make_apk()
    (tmp_path / "in.apk").write_bytes(apk)
    (tmp_path / "profile.json").write_text(json.dumps(make_profile(apk)))
    return tmp_path


def run(*args):
    return cli.main([str(a) for a in args])


# ------------------------------------------------------------------ phrases

def test_lzma_roundtrip_keeps_header_layout():
    raw = b"hello world" * 100
    blob = ph.lzma_alone_compress(raw)
    assert blob[0] == 0x5D
    assert struct.unpack_from("<I", blob, 1)[0] == ph.LZMA_DICT
    assert struct.unpack_from("<Q", blob, 5)[0] == len(raw)
    assert ph.lzma_alone_decompress(blob) == raw


def test_phrase_table_roundtrip_and_suffix_sharing():
    slots = [[None] * 4 for _ in range(ph.SLOTS)]
    slots[1][0] = b"Distance travelled"
    slots[1][1] = b"travelled"
    slots[1][2] = b"Distance travelled"
    slots[0][3] = b"x"
    t = ph.PhraseTable(4, slots)
    main, data = t.encode_raw()
    assert data.count(b"travelled") == 1  # suffix shared
    t2 = ph.PhraseTable.decode(main, data, compressed=False)
    assert t2.slots == slots


def test_phrase_table_rejects_bad_offsets():
    main = struct.pack("<8I", *([0xFFFFFFFF] * 7 + [99]))
    with pytest.raises(ph.PhrasesError):
        ph.PhraseTable.decode(main, b"abc\0", compressed=False)


# -------------------------------------------------------------- translations

def test_tokens_roundtrip():
    raw = b"\x05Kill\x01 the \x0fboss\x01\nnow %d"
    text = tr.bytes_to_text(raw)
    assert text == "{05}Kill{01} the {0F}boss{01}\nnow %d"
    assert tr.text_to_bytes(text) == raw


def test_lint_detects_placeholder_mismatch_and_status():
    tf = tr.TranslationFile({}, [
        tr.Entry(1, "%d%% complete", "완료", status="translated"),
        tr.Entry(2, "{05}Boss{01}", "보스", status="translated"),
        tr.Entry(3, "Play", "", status="translated"),
        tr.Entry(4, "Play", "플레이", status="translated"),
        tr.Entry(4, "Dup", "", status="untranslated"),
    ])
    msgs = [str(i) for i in tr.lint(tf)]
    assert any("#1" in m and "placeholder" in m for m in msgs)
    assert any("#2" in m and "placeholder" in m for m in msgs)
    assert any("#3" in m and "empty" in m for m in msgs)
    assert any("duplicate" in m for m in msgs)
    assert not any("#4: placeholder" in m for m in msgs)


def test_progress_counts():
    tf = tr.TranslationFile({}, [tr.Entry(1, "a", "가", status="translated"),
                                 tr.Entry(2, "b"), tr.Entry(3, "@c", status="skip")])
    p = tr.progress(tf)
    assert (p["translated"], p["total"], p["skipped"]) == (1, 2, 1)
    assert "id,context,source" in tr.untranslated_csv(tf)


# ------------------------------------------------------------------- axml

def test_manifest_parser():
    info = axml.manifest_info(make_manifest(version_name="9.9.9", version_code=7))
    assert info["package"] == "net.apex_designs.pb3"
    assert info["versionName"] == "9.9.9"
    assert info["versionCode"] == 7
    assert info["minSdk"] == 28


# ---------------------------------------------------------------- zip/sign

def test_zip_alignment_and_signing(tmp_path):
    entries = apkzip.read_apk(_write(tmp_path, make_apk()))
    key = signing.ensure_test_key(tmp_path / "k")
    data = signing.sign_entries(entries, key)
    assert apkzip.check_alignment(data) == []
    assert signing.v2_verify(data)["cert_sha256"] == key.sha256_fingerprint()
    assert signing.v1_verify(data)["scheme"] == "v1"
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        assert "META-INF/OLD.SF" not in names
        so = z.getinfo("lib/arm64-v8a/libgame.so")
        assert so.compress_type == 0
    # tampering is detected
    bad = bytearray(data)
    bad[100] ^= 0xFF
    with pytest.raises(signing.SigningError):
        signing.v2_verify(bytes(bad))


def test_zip_slip_rejected(tmp_path):
    apk = make_apk(extra={"../evil.txt": b"x"})
    with pytest.raises(apkzip.ApkError):
        apkzip.read_apk(_write(tmp_path, apk))


def _write(tmp_path: Path, data: bytes) -> Path:
    p = tmp_path / "x.apk"
    p.write_bytes(data)
    return p


# -------------------------------------------------------------------- cli

def test_extract_patch_is_reproducible(workspace):
    w = workspace
    prof = w / "profile.json"
    assert run("--profile", prof, "extract-text", w / "in.apk", "-o", w / "ko.json", "--csv", w / "ko.csv") == 0
    tf = tr.TranslationFile.load(w / "ko.json")
    by = tf.by_id()
    assert by[0].source == "Play" and by[4].source_us == "Mr. Tuesday"
    assert by[5].status == "skip"  # credits line
    # fill in translations via the CSV path (latin-only so cp1252 can encode it)
    rows = (w / "ko.csv").read_text(encoding="utf-8-sig").splitlines()
    rows = [r.replace("0,untranslated,,Play,,", "0,translated,,Play,PLAY-KO,") for r in rows]
    (w / "ko.csv").write_text("\r\n".join(rows) + "\r\n", encoding="utf-8-sig")
    assert run("import-csv", w / "ko.json", w / "ko.csv") == 0
    assert tr.TranslationFile.load(w / "ko.json").by_id()[0].target == "PLAY-KO"

    args = ["--profile", prof, "patch", w / "in.apk", "-t", w / "ko.json", "--key-dir", w / "key"]
    assert run(*args, "-o", w / "a.apk", "--report", w / "r.json") == 0
    assert run(*args, "-o", w / "b.apk") == 0
    a, b = (w / "a.apk").read_bytes(), (w / "b.apk").read_bytes()
    assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()
    with zipfile.ZipFile(io.BytesIO(a)) as z:
        t = ph.PhraseTable.decode(z.read(cli.PHRASES_MAIN), z.read(cli.PHRASES_DATA))
    assert t.slots[ph.ENGLISH][0] == b"PLAY-KO"
    assert t.slots[0][0] == b"Spielen"  # other languages untouched
    rep = json.loads((w / "r.json").read_text())
    assert rep["applied"] == 1 and rep["verify"]["v2"]["scheme"] == "v2"


def test_patch_refuses_unencodable_korean(workspace):
    w = workspace
    prof = w / "profile.json"
    run("--profile", prof, "extract-text", w / "in.apk", "-o", w / "ko.json")
    tf = tr.TranslationFile.load(w / "ko.json")
    tf.by_id()[0].target, tf.by_id()[0].status = "플레이", "translated"
    tf.save(w / "ko.json")
    rc = run("--profile", prof, "patch", w / "in.apk", "-t", w / "ko.json", "-o", w / "o.apk",
             "--key-dir", w / "key")
    assert rc == 2 and not (w / "o.apk").exists()


def test_version_check(tmp_path):
    apk = make_apk(version_name="3.0.2")
    (tmp_path / "in.apk").write_bytes(apk)
    prof = make_profile(apk)
    (tmp_path / "p.json").write_text(json.dumps(prof))
    assert run("--profile", tmp_path / "p.json", "info", tmp_path / "in.apk") == 2


def test_pseudo_build(workspace):
    w = workspace
    prof = w / "profile.json"
    run("--profile", prof, "extract-text", w / "in.apk", "-o", w / "ko.json")
    assert run("--profile", prof, "patch", w / "in.apk", "-t", w / "ko.json", "--pseudo",
               "-o", w / "p.apk", "--key-dir", w / "key") == 0
    with zipfile.ZipFile(w / "p.apk") as z:
        t = ph.PhraseTable.decode(z.read(cli.PHRASES_MAIN), z.read(cli.PHRASES_DATA))
    assert t.slots[ph.ENGLISH][1] == b"[Options]"
    assert t.slots[ph.ENGLISH][5] == b"@James Daniels"  # skipped credit untouched
    assert t.slots[ph.EN_US][4] is None
