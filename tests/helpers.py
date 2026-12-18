"""Helpers that build a tiny synthetic APK (no game data) for tests."""

from __future__ import annotations

import io
import struct
import zipfile

from pb3kpatch.formats import phrases as ph

ATTR_IDS = {"versionCode": 0x0101021B, "versionName": 0x0101021C,
            "minSdkVersion": 0x0101020C, "targetSdkVersion": 0x01010270}


def _pool(strings: list[str]) -> bytes:
    data = b""
    offs = []
    for s in strings:
        offs.append(len(data))
        enc = s.encode("utf-16-le")
        data += struct.pack("<H", len(s)) + enc + b"\0\0"
    while len(data) % 4:
        data += b"\0"
    hsize = 28
    str_start = hsize + 4 * len(strings)
    body = b"".join(struct.pack("<I", o) for o in offs) + data
    return struct.pack("<HHIIIIII", 1, hsize, hsize + len(body), len(strings), 0, 0, str_start, 0) + body


def make_manifest(package="net.apex_designs.pb3", version_name="3.0.3", version_code=20) -> bytes:
    # string indices: attribute names first (they map to the resource map)
    strings = ["versionCode", "versionName", "minSdkVersion", "targetSdkVersion",
               "package", "manifest", "uses-sdk", version_name, package]
    resmap = [ATTR_IDS[s] for s in strings[:4]]
    pool = _pool(strings)
    rm = struct.pack("<HHI", 0x0180, 8, 8 + 4 * len(resmap)) + b"".join(struct.pack("<I", r) for r in resmap)

    def element(name_idx, attrs):
        ext = struct.pack("<iiHHHHHH", -1, name_idx, 20, 20, len(attrs), 0, 0, 0)
        ab = b""
        for nidx, raw, dtype, data in attrs:
            ab += struct.pack("<iiiHBBI", -1, nidx, raw, 8, 0, dtype, data)
        body = struct.pack("<Ii", 1, -1) + ext + ab
        return struct.pack("<HHI", 0x0102, 16, 8 + len(body)) + body

    man = element(5, [(0, -1, 0x10, version_code), (1, 7, 0x03, 7), (4, 8, 0x03, 8)])
    sdk = element(6, [(2, -1, 0x10, 28), (3, -1, 0x10, 36)])
    body = pool + rm + man + sdk
    return struct.pack("<HHI", 3, 8, 8 + len(body)) + body


def make_phrases(n: int = 12) -> tuple[bytes, bytes]:
    slots = [[None] * n for _ in range(ph.SLOTS)]
    slots[ph.ENGLISH][0] = b"Play"
    slots[ph.ENGLISH][1] = b"Options"
    slots[ph.ENGLISH][2] = b"%d%% complete"
    slots[ph.ENGLISH][3] = b"\x05Colour\x01 text"
    slots[ph.ENGLISH][4] = b"Mr Tuesday"
    slots[ph.EN_US][4] = b"Mr. Tuesday"
    slots[ph.ENGLISH][5] = b"@James Daniels"
    slots[0][0] = b"Spielen"
    slots[0][1] = b"Optionen"
    return ph.PhraseTable(n, slots).encode()


def make_apk(extra: dict[str, bytes] | None = None, **manifest_kw) -> bytes:
    main, data = make_phrases()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("AndroidManifest.xml", make_manifest(**manifest_kw), zipfile.ZIP_DEFLATED)
        z.writestr("classes.dex", b"dex\n035\0" + b"\0" * 100, zipfile.ZIP_DEFLATED)
        z.writestr(zipfile.ZipInfo("resources.arsc"), b"\x02\x00\x0c\x00" + b"\0" * 60)
        z.writestr(zipfile.ZipInfo("lib/arm64-v8a/libgame.so"), b"\x7fELF" + b"\0" * 5000)
        z.writestr(zipfile.ZipInfo("assets/Data/Additional/Phrases_main.dat"), main)
        z.writestr(zipfile.ZipInfo("assets/Data/Additional/Phrases_data.dat"), data)
        z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\n\r\n")
        z.writestr("META-INF/OLD.SF", b"x")
        z.writestr("META-INF/OLD.RSA", b"x")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


def make_profile(apk_bytes: bytes) -> dict:
    import hashlib
    with zipfile.ZipFile(io.BytesIO(apk_bytes)) as z:
        m = z.read("assets/Data/Additional/Phrases_main.dat")
        d = z.read("assets/Data/Additional/Phrases_data.dat")
    return {"package": "net.apex_designs.pb3", "versionName": "3.0.3", "versionCode": 20,
            "phrases_sha256": {"main": hashlib.sha256(m).hexdigest(),
                               "data": hashlib.sha256(d).hexdigest()},
            "known_apks": []}
