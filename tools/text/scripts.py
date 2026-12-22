"""Bistro script text: dump translatable strings and rebuild files with English.

Script files (.men .evt .psn .itm .cln .spt .mag .mcl .bcl .fig ...) are CRLF text.
Values are Big5 (TW builds) or Shift-JIS (JP builds); comments after ';' are
developer notes in Shift-JIS and are never shown in game.

A "unit" is one translatable span on one line:
  * quoted value  : *key "TEXT"
  * bare value    : *key TEXT            (name/comment keys only)
  * free line     : TEXT                 (lines inside [comment] or text-list files)
Each unit id = <file>:<line>:<n>, plus sha1 of the source bytes (so translation files
can store the hash instead of the source text).

usage:
  python -I scripts.py dump <gamedir> <encoding> <out.tsv>
"""
import hashlib
import os
import re
import sys

TEXT_EXTS = {"MEN", "EVT", "PSN", "ITM", "CLN", "SPT", "MAG", "MCL", "BCL", "FIG", "UNI", "VIS", "BIF", "LST"}
BARE_KEYS = {b"name", b"comment"}


def is_lead(b):
    return 0x81 <= b <= 0xFE


def split_comment(line):
    """Return (code, comment) splitting at the first ';' outside quotes, DBCS-aware."""
    q = False
    i = 0
    while i < len(line):
        c = line[i]
        if is_lead(c) and i + 1 < len(line):
            i += 2
            continue
        if c == 0x22:
            q = not q
        elif c == 0x3B and not q:
            return line[:i], line[i:]
        i += 1
    return line, b""


def has_dbcs(b):
    return any(is_lead(c) for c in b)


def units_in_line(code, section):
    """Yield (start, end) byte spans of translatable text within `code`."""
    m = re.match(rb"(\s*)\*(\w+)(\s+)(.*?)(\s*)$", code)
    if m:
        key, val = m.group(2), m.group(4)
        vstart = m.start(4)
        quoted = list(re.finditer(rb'"([^"]*)"', val))
        if quoted:
            for q in quoted:
                if has_dbcs(q.group(1)) or key in BARE_KEYS:
                    yield vstart + q.start(1), vstart + q.end(1)
        elif key in BARE_KEYS and val:
            yield vstart, vstart + len(val)
        return
    if code.lstrip().startswith((b"[", b"@")):
        return
    stripped = code.strip()
    if stripped and has_dbcs(stripped):
        s = code.index(stripped)
        # list lines "LABEL<2+ spaces>TOKEN" (e.g. "Lazy1  Music03.wav", "Burgers  J1"): only LABEL is text
        m2 = re.match(rb"(.*?\S)\s{2,}([\x21-\x7e]+)$", stripped)
        if m2 and has_dbcs(m2.group(1)) and not has_dbcs(m2.group(2)):
            yield s, s + len(m2.group(1))
        else:
            yield s, s + len(stripped)


def iter_units(path):
    data = open(path, "rb").read()
    lines = data.split(b"\r\n")
    section = None
    for ln, raw in enumerate(lines, 1):
        code, _ = split_comment(raw)
        m = re.match(rb"\s*\[(\w+)\]", code)
        if m:
            section = m.group(1).decode()
            continue
        for n, (s, e) in enumerate(units_in_line(code, section)):
            yield ln, n, section, raw[s:e]


def game_files(root):
    for dp, dn, fn in os.walk(root):
        dn.sort()
        for f in sorted(fn):
            if f.rsplit(".", 1)[-1].upper() in TEXT_EXTS:
                p = os.path.join(dp, f)
                yield os.path.relpath(p, root).replace(os.sep, "/"), p


def dump(root, enc, out):
    n = 0
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("id\tsection\tsha1\tsource\n")
        for rel, p in game_files(root):
            for ln, k, sec, b in iter_units(p):
                txt = b.decode(enc, "replace").replace("\t", " ")
                fh.write(f"{rel}:{ln}:{k}\t{sec or ''}\t{hashlib.sha1(b).hexdigest()[:12]}\t{txt}\n")
                n += 1
    print(f"{n} units -> {out}", file=sys.stderr)


if __name__ == "__main__":
    if sys.argv[1] == "dump":
        dump(sys.argv[2], sys.argv[3], sys.argv[4])
