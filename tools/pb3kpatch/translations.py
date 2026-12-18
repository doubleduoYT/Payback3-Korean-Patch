"""Translation data model, lint and progress reporting.

``translations/ko-KR.json`` layout::

    {
      "meta": {...},
      "entries": [
        {"id": 0, "source": "Play", "target": "플레이", "context": "main_menu",
         "status": "translated", "max_width": null, "notes": ""}
      ]
    }

Engine control bytes are written as tokens so they survive editing:
``{01}``..``{06}`` colour codes (``{01}`` = reset), ``{07}``..``{15}`` inline
icons.  ``\\n`` is a normal newline.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

SOURCE_CODEC = "cp1252"
STATUSES = ("untranslated", "translated", "reviewed", "skip")
TOKEN_RE = re.compile(r"\{([0-9A-F]{2})\}")
FORMAT_RE = re.compile(r"%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?[diouxXeEfgGcs%]")


def bytes_to_text(raw: bytes) -> str:
    out = []
    for b in raw:
        if b < 0x20 and b != 0x0A:
            out.append("{%02X}" % b)
        else:
            out.append(bytes([b]).decode(SOURCE_CODEC, errors="strict"))
    return "".join(out)


def split_tokens(text: str) -> list[str | int]:
    """Split text into literal chunks and control byte ints."""
    parts: list[str | int] = []
    pos = 0
    for m in TOKEN_RE.finditer(text):
        if m.start() > pos:
            parts.append(text[pos:m.start()])
        parts.append(int(m.group(1), 16))
        pos = m.end()
    if pos < len(text):
        parts.append(text[pos:])
    return parts


def text_to_bytes(text: str, codec: str = SOURCE_CODEC) -> bytes:
    out = bytearray()
    for p in split_tokens(text):
        if isinstance(p, int):
            out.append(p)
        else:
            out += p.encode(codec)
    if 0 in out:
        raise ValueError("NUL byte in phrase")
    return bytes(out)


def placeholders(text: str) -> list[str]:
    """Format specifiers and control tokens that must survive translation."""
    fm = [m.group(0) for m in FORMAT_RE.finditer(text)]
    tk = [m.group(0) for m in TOKEN_RE.finditer(text)]
    return sorted(fm) + sorted(tk)


def display_width(text: str) -> int:
    """Rough width: East Asian wide/fullwidth characters count as 2."""
    text = TOKEN_RE.sub("", text)
    w = 0
    for ch in text:
        if ch == "\n":
            continue
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


@dataclass
class Entry:
    id: int
    source: str
    target: str = ""
    context: str = ""
    status: str = "untranslated"
    max_width: int | None = None
    notes: str = ""
    source_us: str | None = None

    def to_json(self) -> dict:
        d = {"id": self.id, "source": self.source}
        if self.source_us is not None:
            d["source_us"] = self.source_us
        d.update({"target": self.target, "context": self.context, "status": self.status})
        if self.max_width is not None:
            d["max_width"] = self.max_width
        if self.notes:
            d["notes"] = self.notes
        return d


@dataclass
class TranslationFile:
    meta: dict
    entries: list[Entry] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "TranslationFile":
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        entries = [Entry(**e) for e in doc["entries"]]
        return cls(doc.get("meta", {}), entries)

    def dump(self) -> str:
        doc = {"meta": self.meta, "entries": [e.to_json() for e in self.entries]}
        return json.dumps(doc, ensure_ascii=False, indent=1) + "\n"

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.dump(), encoding="utf-8", newline="\n")

    def by_id(self) -> dict[int, Entry]:
        return {e.id: e for e in self.entries}


@dataclass
class Issue:
    level: str  # "error" | "warning"
    id: int | None
    message: str

    def __str__(self) -> str:
        where = f"#{self.id}" if self.id is not None else "file"
        return f"{self.level.upper()} {where}: {self.message}"


def lint(tf: TranslationFile, glossary: dict | None = None, encodable=None) -> list[Issue]:
    """Validate a translation file.

    ``encodable`` is an optional callable(str) -> list[str] that returns the
    characters the current font/encoding cannot represent.
    """
    issues: list[Issue] = []
    seen: set[int] = set()
    for e in tf.entries:
        if e.id in seen:
            issues.append(Issue("error", e.id, "duplicate id"))
        seen.add(e.id)
        if e.status not in STATUSES:
            issues.append(Issue("error", e.id, f"invalid status {e.status!r}"))
        has_target = bool(e.target)
        if e.status in ("translated", "reviewed") and not has_target:
            issues.append(Issue("error", e.id, f"status {e.status} but target is empty"))
        if e.status == "untranslated" and has_target:
            issues.append(Issue("warning", e.id, "target present but status is untranslated"))
        if not has_target:
            continue
        if placeholders(e.source) != placeholders(e.target):
            issues.append(Issue("error", e.id, f"placeholder mismatch: source {placeholders(e.source)}"
                                               f" target {placeholders(e.target)}"))
        if re.search(r"\{[^}]*\}", TOKEN_RE.sub("", e.target)):
            issues.append(Issue("error", e.id, "malformed control token (use {01}..{15})"))
        if "\x00" in e.target:
            issues.append(Issue("error", e.id, "NUL character in target"))
        if e.source.count("\n") == 0 and e.target.count("\n") > 0 and e.max_width is None:
            issues.append(Issue("warning", e.id, "target adds a line break not in the source"))
        if e.max_width is not None and display_width(e.target) > e.max_width:
            issues.append(Issue("warning", e.id, f"target width {display_width(e.target)}"
                                                 f" exceeds max_width {e.max_width}"))
        if encodable is not None:
            bad = encodable(e.target)
            if bad:
                issues.append(Issue("error", e.id, "characters not in font/charset: " + "".join(sorted(set(bad)))))
        if glossary:
            src_l = e.source.lower()
            for term, ko in glossary.items():
                if re.search(r"\b" + re.escape(term.lower()) + r"\b", src_l) and ko not in e.target:
                    issues.append(Issue("warning", e.id, f"glossary: '{term}' is usually '{ko}'"))
    return issues


def progress(tf: TranslationFile) -> dict:
    total = [e for e in tf.entries if e.status != "skip"]
    done = [e for e in total if e.status in ("translated", "reviewed") and e.target]
    by_ctx: dict[str, list[int]] = {}
    for e in total:
        c = by_ctx.setdefault(e.context or "uncategorized", [0, 0])
        c[1] += 1
        if e in done:
            c[0] += 1
    return {
        "total": len(total),
        "translated": len(done),
        "reviewed": sum(1 for e in done if e.status == "reviewed"),
        "skipped": sum(1 for e in tf.entries if e.status == "skip"),
        "percent": round(100.0 * len(done) / len(total), 2) if total else 0.0,
        "by_context": {k: {"translated": v[0], "total": v[1]} for k, v in sorted(by_ctx.items())},
    }


def progress_markdown(tf: TranslationFile) -> str:
    p = progress(tf)
    lines = [
        "# 번역 진행률 (자동 생성)",
        "",
        "`python -m pb3kpatch progress` 로 생성됩니다. 직접 편집하지 마세요.",
        "",
        f"- 전체: **{p['translated']} / {p['total']}** ({p['percent']}%)",
        f"- 검수 완료: {p['reviewed']}",
        f"- 번역 제외(skip): {p['skipped']}",
        "",
        "| 분류 | 번역 | 전체 | % |",
        "|---|---:|---:|---:|",
    ]
    for ctx, v in p["by_context"].items():
        pct = round(100.0 * v["translated"] / v["total"], 1) if v["total"] else 0
        lines.append(f"| {ctx} | {v['translated']} | {v['total']} | {pct} |")
    return "\n".join(lines) + "\n"


def untranslated_csv(tf: TranslationFile) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["id", "context", "source"])
    for e in tf.entries:
        if e.status == "untranslated" or (e.status != "skip" and not e.target):
            w.writerow([e.id, e.context, e.source])
    return buf.getvalue()
