"""Minimal Android binary XML (AXML) reader for AndroidManifest.xml.

Only what the patch tool needs: element names and attribute values, with
attribute names resolved through the resource-id map for ``android:`` attrs.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

RES_STRING_POOL = 0x0001
RES_XML = 0x0003
RES_XML_START_ELEMENT = 0x0102
RES_XML_RESOURCE_MAP = 0x0180

ANDROID_ATTRS = {
    0x0101021B: "versionCode",
    0x0101021C: "versionName",
    0x0101020C: "minSdkVersion",
    0x01010270: "targetSdkVersion",
    0x01010003: "name",
    0x010104EA: "extractNativeLibs",
    0x0101000F: "debuggable",
}


class AxmlError(Exception):
    pass


@dataclass
class Element:
    name: str
    attrs: dict[str, object] = field(default_factory=dict)


def _string_pool(buf: bytes, off: int) -> list[str]:
    _t, hsize, _size, count, _styles, flags, str_start, _style_start = struct.unpack_from("<HHIIIIII", buf, off)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from(f"<{count}I", buf, off + hsize)
    base = off + str_start
    out = []
    for o in offsets:
        p = base + o
        if utf8:
            n = buf[p]
            p += 2 if n & 0x80 else 1
            n = buf[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | buf[p + 1]
                p += 2
            else:
                p += 1
            out.append(buf[p:p + n].decode("utf-8", errors="replace"))
        else:
            n, = struct.unpack_from("<H", buf, p)
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", buf, p)[0]
                p += 2
            out.append(buf[p:p + 2 * n].decode("utf-16-le", errors="replace"))
    return out


def parse(buf: bytes) -> list[Element]:
    if len(buf) < 8 or struct.unpack_from("<H", buf, 0)[0] != RES_XML:
        raise AxmlError("not a binary XML document")
    strings: list[str] = []
    resmap: list[int] = []
    elements: list[Element] = []
    off = struct.unpack_from("<H", buf, 2)[0]
    while off + 8 <= len(buf):
        ctype, hsize, csize = struct.unpack_from("<HHI", buf, off)
        if csize < 8:
            raise AxmlError("corrupt chunk size")
        if ctype == RES_STRING_POOL:
            strings = _string_pool(buf, off)
        elif ctype == RES_XML_RESOURCE_MAP:
            resmap = list(struct.unpack_from(f"<{(csize - hsize) // 4}I", buf, off + hsize))
        elif ctype == RES_XML_START_ELEMENT:
            ext = off + hsize
            _ns, name_i, attr_start, attr_size, attr_count = struct.unpack_from("<iiHHH", buf, ext)
            el = Element(strings[name_i] if name_i >= 0 else "")
            a = ext + attr_start
            for _ in range(attr_count):
                _ans, aname, araw, _vs, _res0, dtype, data = struct.unpack_from("<iiiHBBI", buf, a)
                key = strings[aname] if 0 <= aname < len(strings) else ""
                if 0 <= aname < len(resmap) and resmap[aname] in ANDROID_ATTRS:
                    key = ANDROID_ATTRS[resmap[aname]]
                if dtype == 0x03:
                    val: object = strings[data] if data < len(strings) else ""
                elif dtype == 0x12:
                    val = data != 0
                elif dtype in (0x10, 0x11):
                    val = struct.unpack("<i", struct.pack("<I", data))[0]
                elif araw >= 0:
                    val = strings[araw]
                else:
                    val = data
                el.attrs[key] = val
                a += attr_size
            elements.append(el)
        off += csize
    return elements


def manifest_info(buf: bytes) -> dict:
    els = parse(buf)
    info: dict = {}
    for el in els:
        if el.name == "manifest":
            info["package"] = el.attrs.get("package")
            info["versionCode"] = el.attrs.get("versionCode")
            info["versionName"] = el.attrs.get("versionName")
        elif el.name == "uses-sdk":
            info["minSdk"] = el.attrs.get("minSdkVersion")
            info["targetSdk"] = el.attrs.get("targetSdkVersion")
        elif el.name == "application":
            info["extractNativeLibs"] = el.attrs.get("extractNativeLibs")
        elif el.name == "uses-permission":
            info.setdefault("permissions", []).append(el.attrs.get("name"))
        elif el.name == "activity" and "launcher_candidates" not in info:
            info.setdefault("activities", []).append(el.attrs.get("name"))
    return info
