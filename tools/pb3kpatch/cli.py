"""pb3kpatch command line interface.

Run ``python -m pb3kpatch --help`` from the ``tools`` directory (or install
with ``pip install -e .``).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import sys
from pathlib import Path

from . import __version__, apkzip, axml, elfpatch, korean, signing, translations as tr
from .formats import phrases as ph

log = logging.getLogger("pb3kpatch")

PHRASES_MAIN = "assets/Data/Additional/Phrases_main.dat"
PHRASES_DATA = "assets/Data/Additional/Phrases_data.dat"
LIBPAYBACK = "lib/arm64-v8a/libpayback3.so"
LIBKO = "lib/arm64-v8a/libpb3ko.so"
DEFAULT_PROFILE = Path(__file__).resolve().parent / "profiles" / "payback3-3.0.3.json"

# Credits lines and single symbols that should not be translated.
CREDIT_PREFIXES = ("@", "*", "#", "$")


class CliError(Exception):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_profile(path: Path | None) -> dict:
    return json.loads(Path(path or DEFAULT_PROFILE).read_text(encoding="utf-8"))


def entry_map(entries: list[apkzip.Entry]) -> dict[str, apkzip.Entry]:
    return {e.name: e for e in entries}


def check_input(apk: Path, profile: dict, allow_unknown: bool) -> tuple[list[apkzip.Entry], dict]:
    """Version + checksum checks. Returns (entries, report)."""
    digest = sha256_file(apk)
    entries = apkzip.read_apk(apk)
    em = entry_map(entries)
    if "AndroidManifest.xml" not in em:
        raise CliError("AndroidManifest.xml missing - not an APK?")
    info = axml.manifest_info(em["AndroidManifest.xml"].data)
    report = {"apk": str(apk), "sha256": digest, "manifest": {k: info.get(k) for k in
              ("package", "versionName", "versionCode", "minSdk", "targetSdk")}}
    if info.get("package") != profile["package"]:
        raise CliError(f"package {info.get('package')!r} is not {profile['package']!r}")
    if info.get("versionName") != profile["versionName"]:
        raise CliError(f"version {info.get('versionName')!r} is not supported "
                       f"(profile expects {profile['versionName']})")
    for name in (PHRASES_MAIN, PHRASES_DATA):
        if name not in em:
            raise CliError(f"{name} missing from APK")
    known = {k["sha256"]: k["name"] for k in profile.get("known_apks", [])}
    report["known_apk"] = known.get(digest)
    pm = hashlib.sha256(em[PHRASES_MAIN].data).hexdigest()
    pd = hashlib.sha256(em[PHRASES_DATA].data).hexdigest()
    report["phrases_sha256"] = {"main": pm, "data": pd}
    phrases_ok = (pm == profile["phrases_sha256"]["main"] and pd == profile["phrases_sha256"]["data"])
    report["phrases_match_profile"] = phrases_ok
    if not phrases_ok and not allow_unknown:
        raise CliError("Phrases files differ from the verified v3.0.3 data; "
                       "use --allow-unknown to continue at your own risk")
    if report["known_apk"] is None:
        log.warning("APK SHA-256 %s is not in the profile's known list (phrases %s)",
                    digest, "match" if phrases_ok else "DIFFER")
    return entries, report


def load_table(em: dict[str, apkzip.Entry], expected: int | None = None) -> ph.PhraseTable:
    t = ph.PhraseTable.decode(em[PHRASES_MAIN].data, em[PHRASES_DATA].data)
    if expected is not None and t.phrases != expected:
        raise CliError(f"Phrases_main holds {t.phrases} phrases, profile expects {expected}")
    return t


# ---------------------------------------------------------------- commands

def cmd_info(a) -> int:
    profile = load_profile(a.profile)
    entries, report = check_input(Path(a.apk), profile, allow_unknown=True)
    t = load_table(entry_map(entries))
    report["phrases"] = {"ids": t.phrases, "slots": {ph.SLOT_LANGS[i]: sum(b is not None for b in r)
                                                    for i, r in enumerate(t.slots)}}
    report["native_libs"] = sorted(e.name for e in entries if e.name.startswith("lib/"))
    report["signature_files"] = sorted(e.name for e in entries if apkzip.is_signature_file(e.name))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def _context_for(pid: int, text: str) -> tuple[str, str]:
    """(context, status) defaults for a freshly extracted phrase."""
    stripped = tr.TOKEN_RE.sub("", text).strip()
    if text.startswith(CREDIT_PREFIXES) or stripped == "" or (len(stripped) <= 1 and not stripped.isalnum()):
        return "credits_or_symbol", "skip"
    return "", "untranslated"


def build_source_file(t: ph.PhraseTable, old: tr.TranslationFile | None, meta: dict) -> tr.TranslationFile:
    old_by = old.by_id() if old else {}
    entries = []
    for pid in range(t.phrases):
        raw = t.slots[ph.ENGLISH][pid]
        if raw is None:
            continue
        src = tr.bytes_to_text(raw)
        us_raw = t.slots[ph.EN_US][pid]
        ctx, status = _context_for(pid, src)
        e = tr.Entry(id=pid, source=src, context=ctx, status=status,
                     source_us=tr.bytes_to_text(us_raw) if us_raw is not None else None)
        prev = old_by.get(pid)
        if prev:
            e.target, e.notes, e.max_width = prev.target, prev.notes, prev.max_width
            e.context = prev.context or e.context
            e.status = prev.status
            if prev.source != src and prev.target:
                e.status = "untranslated"
                e.notes = (e.notes + " " if e.notes else "") + f"[source changed; old: {prev.source!r}]"
        entries.append(e)
    return tr.TranslationFile(meta, entries)


def cmd_extract_text(a) -> int:
    profile = load_profile(a.profile)
    entries, report = check_input(Path(a.apk), profile, a.allow_unknown)
    t = load_table(entry_map(entries))
    out = Path(a.output)
    old = tr.TranslationFile.load(out) if out.exists() else None
    meta = {
        "language": "ko-KR", "game": "Payback 3", "game_version": profile["versionName"],
        "source_slot": "en (UK English, slot 1)", "format": 1,
        "phrases_sha256": report["phrases_sha256"],
        "token_help": "{01}=colour reset, {02}-{06}=colours, {07}-{15}=inline icons; keep them",
    }
    tf = build_source_file(t, old, meta)
    tf.save(out)
    print(f"wrote {out}: {len(tf.entries)} phrases")
    if a.csv:
        Path(a.csv).write_text(to_csv(tf), encoding="utf-8-sig", newline="")
        print(f"wrote {a.csv}")
    return 0


def to_csv(tf: tr.TranslationFile) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["id", "status", "context", "source", "target", "notes", "source_us"])
    for e in tf.entries:
        w.writerow([e.id, e.status, e.context, e.source, e.target, e.notes, e.source_us or ""])
    return buf.getvalue()


def cmd_export_csv(a) -> int:
    tf = tr.TranslationFile.load(a.translations)
    Path(a.output).write_text(to_csv(tf), encoding="utf-8-sig", newline="")
    print(f"wrote {a.output}")
    return 0


def cmd_import_csv(a) -> int:
    tf = tr.TranslationFile.load(a.translations)
    by = tf.by_id()
    n = 0
    with open(a.csv, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            e = by.get(int(row["id"]))
            if e is None:
                raise CliError(f"CSV id {row['id']} not in translation file")
            if row.get("source") and row["source"] != e.source:
                raise CliError(f"CSV id {e.id}: source text differs from JSON (stale CSV?)")
            target = row.get("target", "")
            status = row.get("status") or e.status
            if target and status == "untranslated":
                status = "translated"
            if (target, status, row.get("notes", "")) != (e.target, e.status, e.notes):
                e.target, e.status, e.notes = target, status, row.get("notes", "")
                n += 1
    tf.save(a.translations)
    print(f"updated {n} entries in {a.translations}")
    return 0


def load_glossary(path: str | None) -> dict:
    if not path or not Path(path).exists():
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8")).get("terms", {})


def cmd_lint(a) -> int:
    tf = tr.TranslationFile.load(a.translations)
    issues = tr.lint(tf, load_glossary(a.glossary))
    for i in issues:
        print(i)
    errors = sum(1 for i in issues if i.level == "error")
    print(f"{len(tf.entries)} entries, {errors} errors, {len(issues) - errors} warnings")
    return 1 if errors else 0


def cmd_progress(a) -> int:
    tf = tr.TranslationFile.load(a.translations)
    md = tr.progress_markdown(tf)
    csv_text = tr.untranslated_csv(tf)
    if a.check:
        stale = [p for p, txt in ((a.markdown, md), (a.untranslated, csv_text))
                 if not Path(p).exists() or Path(p).read_text(encoding="utf-8") != txt]
        if stale:
            print("out of date: " + ", ".join(stale))
            return 1
        print("progress reports are up to date")
        return 0
    Path(a.markdown).write_text(md, encoding="utf-8", newline="\n")
    Path(a.untranslated).write_text(csv_text, encoding="utf-8", newline="\n")
    print(json.dumps(tr.progress(tf), ensure_ascii=False))
    return 0


def selected_texts(tf: tr.TranslationFile, pseudo: bool = False,
                   extra: dict[int, str] | None = None) -> dict[int, str]:
    """id -> text that goes into the game (translations, then test strings)."""
    out: dict[int, str] = {}
    for e in tf.entries:
        if pseudo:
            if e.status != "skip":
                out[e.id] = "[" + e.source + "]"
        elif e.status in ("translated", "reviewed") and e.target:
            out[e.id] = e.target
    for pid, text in (extra or {}).items():
        out[int(pid)] = text
    return out


def apply_translations(t: ph.PhraseTable, tf: tr.TranslationFile, slot: int, codec: str,
                       pseudo: bool = False, extra: dict[int, str] | None = None) -> dict:
    """Write translated targets into ``slot`` of the phrase table.

    codec "auto": CP1252 where possible, UTF-8 for text that needs the
    Korean text layer (libpb3ko)."""
    applied, failed, utf8 = 0, [], 0
    for pid, text in sorted(selected_texts(tf, pseudo, extra).items()):
        if not 0 <= pid < t.phrases:
            failed.append((pid, "phrase id out of range"))
            continue
        try:
            if codec == "auto":
                raw, used = korean.encode_phrase(text)
                utf8 += used == "utf-8"
            else:
                raw = tr.text_to_bytes(text, codec)
        except (UnicodeEncodeError, ValueError) as exc:
            failed.append((pid, str(exc)))
            continue
        t.slots[slot][pid] = raw
        if slot == ph.ENGLISH:
            # en-US overrides would otherwise win on US-English devices.
            t.slots[ph.EN_US][pid] = None
        applied += 1
    return {"applied": applied, "failed": failed, "utf8": utf8}


def korean_haptics_config(a) -> korean.HapticsConfig:
    cfg = korean.HapticsConfig()
    if a.haptics_config:
        data = json.loads(Path(a.haptics_config).read_text(encoding="utf-8"))
        for k, v in data.items():
            if not hasattr(cfg, k):
                raise CliError(f"unknown haptics setting {k!r}")
            setattr(cfg, k, v)
    if a.haptics is not None:
        cfg.haptics = a.haptics == "on"
    if a.touch_haptics is not None:
        cfg.touch = {"on": "buttons", "off": "off"}.get(a.touch_haptics, a.touch_haptics)
    if a.event_haptics is not None:
        cfg.events = a.event_haptics == "on"
    if a.haptic_strength is not None:
        cfg.strength = a.haptic_strength
    return cfg


def build_korean_files(em: dict, texts: list[str], a, profile: dict) -> tuple[dict[str, bytes], dict]:
    """Patched FE.amct, libpayback3.so and the new libpb3ko.so."""
    for name in (korean.FE_AMCT, korean.FE_DAT, LIBPAYBACK):
        if name not in em:
            raise CliError(f"{name} missing from the APK")
    if LIBKO in em:
        raise CliError("APK already contains libpb3ko.so (already patched?)")
    libpb = em[LIBPAYBACK].data
    want = profile.get("libpayback3_sha256")
    if want and hashlib.sha256(libpb).hexdigest() != want:
        msg = "libpayback3.so differs from the analysed 3.0.3 build"
        if not a.allow_unknown:
            raise CliError(msg + " (the native hooks are address-specific; --allow-unknown to force)")
        log.warning("%s; libpb3ko verifies every hook site at run time", msg)
    chars = korean.charset(a.hangul_set, texts)
    font = Path(a.font) if a.font else korean.DEFAULT_FONT
    atlas = korean.build_atlas(em[korean.FE_AMCT].data, em[korean.FE_DAT].data, chars, font)
    lib_path = Path(a.lib) if a.lib else korean.DEFAULT_LIB
    if not lib_path.is_file():
        raise CliError(f"{lib_path} not found; build it with native/pb3ko/build.sh")
    ko_lib = korean.build_lib(lib_path.read_bytes(), atlas.glyph_map, korean_haptics_config(a))
    new_pb = elfpatch.replace_needed(libpb, "libOpenSLES.so", "libpb3ko.so")
    used = sorted({c for t in texts for c in t if korean.needs_atlas(c) and ord(c) >= 0x100})
    no_glyph = [c for c in used if c not in set(atlas.chars)]
    info = {"atlas": f"{atlas.width}x{atlas.height}", "glyphs": len(atlas.chars),
            "hangul_set": a.hangul_set, "font": font.name, "chars_without_glyph": "".join(no_glyph),
            "libpb3ko_sha256": hashlib.sha256(ko_lib).hexdigest(), **atlas.info}
    if no_glyph:
        log.warning("characters without glyph (drawn as '?'): %s", "".join(no_glyph))
    files = {korean.FE_AMCT: atlas.amct, LIBPAYBACK: new_pb, LIBKO: ko_lib}
    if a.keep_work:
        wd = Path(a.keep_work)
        wd.mkdir(parents=True, exist_ok=True)
        (wd / "FE.amct").write_bytes(atlas.amct)
        (wd / "glyphmap.bin").write_bytes(atlas.glyph_map)
        (wd / "libpb3ko.so").write_bytes(ko_lib)
        (wd / "libpayback3.so").write_bytes(new_pb)
    return files, info


def resolve_key(a) -> signing.SigningKey:
    if a.p12:
        pw = a.p12_pass.encode() if a.p12_pass else None
        return signing.load_pkcs12(Path(a.p12), pw)
    if a.key or a.cert:
        if not (a.key and a.cert):
            raise CliError("--key and --cert must be given together")
        return signing.load_pem_key(Path(a.key), Path(a.cert))
    return signing.ensure_test_key(Path(a.key_dir) if a.key_dir else None)


def verify_output(data: bytes) -> dict:
    res = {"alignment_problems": apkzip.check_alignment(data)}
    res["v2"] = signing.v2_verify(data)
    res["v1"] = signing.v1_verify(data)
    return res


def cmd_patch(a) -> int:
    profile = load_profile(a.profile)
    apk = Path(a.apk)
    entries, report = check_input(apk, profile, a.allow_unknown)
    em = entry_map(entries)
    t = load_table(em, profile.get("phrase_count"))
    tf = tr.TranslationFile.load(a.translations)
    if not a.pseudo:
        errors = [i for i in tr.lint(tf) if i.level == "error"]
        if errors:
            for i in errors[:50]:
                log.error("%s", i)
            raise CliError(f"translation file has {len(errors)} errors; run 'lint'")
    slot = ph.SLOT_BY_LANG[a.slot]
    codec = "auto" if a.korean and a.codec == "cp1252" else a.codec
    extra = {}
    if a.test_strings:
        extra = {int(k): v for k, v in json.loads(Path(a.test_strings).read_text(encoding="utf-8")).items()
                 if not k.startswith("_")}
    result = apply_translations(t, tf, slot, codec, a.pseudo, extra)
    for pid, msg in result["failed"][:30]:
        log.error("phrase %d cannot be encoded with %s: %s", pid, a.codec, msg)
    if result["failed"] and not a.skip_unencodable:
        raise CliError(f"{len(result['failed'])} phrases cannot be encoded with {codec}. "
                       "Korean text needs --korean (font + UTF-8 text layer); "
                       "use --skip-unencodable to build anyway")
    replaced: dict[str, bytes] = {}
    ko_info = None
    if a.korean:
        replaced, ko_info = build_korean_files(em, list(selected_texts(tf, a.pseudo, extra).values()),
                                               a, profile)
    new_main, new_data = t.encode()
    # sanity: decode what we are about to write
    check = ph.PhraseTable.decode(new_main, new_data)
    if check.slots != t.slots:
        raise CliError("internal error: phrase table does not round-trip")
    # The engine memcpy()s Phrases_main with a fixed size (0x17D40 for 3050 ids).
    if len(ph.lzma_alone_decompress(new_main)) != ph.SLOTS * 4 * t.phrases:
        raise CliError("internal error: Phrases_main size changed")
    out_entries = []
    for e in entries:
        if apkzip.is_signature_file(e.name):
            continue
        if e.name == PHRASES_MAIN:
            e = apkzip.Entry.from_bytes(e.name, new_main, compress=e.method == 8)
        elif e.name == PHRASES_DATA:
            e = apkzip.Entry.from_bytes(e.name, new_data, compress=e.method == 8)
        elif e.name in replaced:
            e = apkzip.Entry.from_bytes(e.name, replaced[e.name], compress=e.method == 8)
        out_entries.append(e)
        if e.name == LIBPAYBACK and LIBKO in replaced:
            out_entries.append(apkzip.Entry.from_bytes(LIBKO, replaced[LIBKO],
                                                       compress=e.method == 8))
    key = resolve_key(a)
    data = signing.sign_entries(out_entries, key)
    ver = verify_output(data)
    if ver["alignment_problems"]:
        raise CliError("alignment check failed: " + "; ".join(ver["alignment_problems"][:5]))
    out = Path(a.output)
    out.write_bytes(data)
    summary = {
        "input": report, "output": str(out), "output_sha256": hashlib.sha256(data).hexdigest(),
        "output_size": len(data), "input_size": apk.stat().st_size,
        "size_delta": len(data) - apk.stat().st_size, "slot": a.slot, "codec": codec,
        "utf8_phrases": result["utf8"], "test_strings": len(extra), "korean": ko_info,
        "pseudo": a.pseudo, "applied": result["applied"], "unencodable": len(result["failed"]),
        "signer_cert_sha256": key.sha256_fingerprint(), "verify": ver,
    }
    if a.report:
        Path(a.report).write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("output", "output_sha256", "output_size", "size_delta",
                                               "applied", "utf8_phrases", "unencodable", "korean")},
                     indent=2, ensure_ascii=False))
    return 0


def cmd_sign(a) -> int:
    entries = apkzip.read_apk(Path(a.apk))
    data = signing.sign_entries(entries, resolve_key(a))
    verify_output(data)
    Path(a.output).write_bytes(data)
    print(f"signed {a.output} sha256={hashlib.sha256(data).hexdigest()}")
    return 0


def cmd_verify(a) -> int:
    data = Path(a.apk).read_bytes()
    print(json.dumps(verify_output(data), indent=2))
    return 0


def cmd_dump_phrases(a) -> int:
    entries = apkzip.read_apk(Path(a.apk))
    t = load_table(entry_map(entries))
    rows = []
    for pid in range(t.phrases):
        row = {"id": pid}
        for s, lang in enumerate(ph.SLOT_LANGS):
            b = t.slots[s][pid]
            row[lang] = None if b is None else tr.bytes_to_text(b)
        rows.append(row)
    Path(a.output).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {a.output}")
    return 0


# ----------------------------------------------------------------- parser

def add_key_args(p):
    p.add_argument("--key", help="PEM private key (RSA)")
    p.add_argument("--cert", help="PEM certificate")
    p.add_argument("--p12", help="PKCS#12 keystore")
    p.add_argument("--p12-pass", help="PKCS#12 password")
    p.add_argument("--key-dir", help="directory for the auto-generated local test key")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pb3kpatch", description="Payback 3 Korean patch tool")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--profile", type=Path, help="game profile JSON (default: bundled v3.0.3)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("info", help="check an APK and print version/checksum/phrase summary")
    s.add_argument("apk")
    s.set_defaults(func=cmd_info)

    s = sub.add_parser("extract-text", help="extract English phrases into a translation file")
    s.add_argument("apk")
    s.add_argument("-o", "--output", default="translations/ko-KR.json")
    s.add_argument("--csv", help="also write a spreadsheet-friendly CSV")
    s.add_argument("--allow-unknown", action="store_true")
    s.set_defaults(func=cmd_extract_text)

    s = sub.add_parser("export-csv", help="JSON -> CSV for spreadsheet editing")
    s.add_argument("translations")
    s.add_argument("-o", "--output", required=True)
    s.set_defaults(func=cmd_export_csv)

    s = sub.add_parser("import-csv", help="merge an edited CSV back into the JSON")
    s.add_argument("translations")
    s.add_argument("csv")
    s.set_defaults(func=cmd_import_csv)

    s = sub.add_parser("lint", help="validate translation data")
    s.add_argument("translations")
    s.add_argument("--glossary", default="translations/glossary.json")
    s.set_defaults(func=cmd_lint)

    s = sub.add_parser("progress", help="generate progress report and untranslated list")
    s.add_argument("translations")
    s.add_argument("--markdown", default="translations/PROGRESS.md")
    s.add_argument("--untranslated", default="translations/untranslated.csv")
    s.add_argument("--check", action="store_true", help="fail if reports are stale")
    s.set_defaults(func=cmd_progress)

    s = sub.add_parser("patch", help="apply translations and build a signed APK")
    s.add_argument("apk")
    s.add_argument("-t", "--translations", default="translations/ko-KR.json")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("--slot", default="en", choices=ph.SLOT_LANGS,
                   help="language slot to overwrite (default en: used by Korean-locale devices)")
    s.add_argument("--codec", default="cp1252", help="byte encoding for phrase text")
    s.add_argument("--pseudo", action="store_true",
                   help="pseudo-localisation test build: wraps every phrase in [ ]")
    s.add_argument("--skip-unencodable", action="store_true")
    s.add_argument("--allow-unknown", action="store_true")
    s.add_argument("--report", help="write a JSON build report")
    g = s.add_argument_group("Korean text layer (libpb3ko.so + Hangul atlas)")
    g.add_argument("--korean", action="store_true",
                   help="add the Hangul atlas and libpb3ko.so; Korean phrases are stored as UTF-8")
    g.add_argument("--test-strings", help="JSON {phrase id: text} applied on top (rendering tests)")
    g.add_argument("--hangul-set", default="ksx1001", choices=("ksx1001", "full", "used"),
                   help="syllables in the atlas besides those used (default: KS X 1001, 2,350)")
    g.add_argument("--font", help="TTF/OTF for the atlas (default: bundled Noto Sans KR ExtraBold)")
    g.add_argument("--lib", help="libpb3ko.so to embed (default: native/pb3ko/prebuilt)")
    g.add_argument("--keep-work", help="directory to keep FE.amct / glyphmap.bin / libs for inspection")
    h = s.add_argument_group("haptics (needs --korean; settings can also be changed in pb3ko.ini)")
    h.add_argument("--haptics", choices=("on", "off"))
    h.add_argument("--touch-haptics", choices=("on", "off", "buttons", "all"),
                   help="buttons/on: vibrate on menu buttons only (default); all: every touch")
    h.add_argument("--event-haptics", choices=("on", "off"))
    h.add_argument("--haptic-strength", type=int, metavar="0-100")
    h.add_argument("--haptics-config", help="JSON with HapticsConfig fields (sample id lists etc.)")
    add_key_args(s)
    s.set_defaults(func=cmd_patch)

    s = sub.add_parser("sign", help="re-align and sign an APK with v1+v2 signatures")
    s.add_argument("apk")
    s.add_argument("-o", "--output", required=True)
    add_key_args(s)
    s.set_defaults(func=cmd_sign)

    s = sub.add_parser("verify", help="verify alignment and v1/v2 signatures")
    s.add_argument("apk")
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("dump-phrases", help="dump all 8 language slots to JSON (analysis)")
    s.add_argument("apk")
    s.add_argument("-o", "--output", required=True)
    s.set_defaults(func=cmd_dump_phrases)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s: %(message)s")
    try:
        return args.func(args)
    except (CliError, apkzip.ApkError, signing.SigningError, ph.PhrasesError, korean.KoreanError,
            korean.AmctError, elfpatch.ElfError) as exc:
        log.error("%s", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
