"""Only You script units: tools/text/scripts.py plus this game's file quirks.

  * BCountry.lst (loaded by the EXE): only the last column (district display name) is text, on every line.
  * SOUNDS/bgm/*.BCL: 'LABEL file.wav' with ONE space: only LABEL is text.
  * menu/*/menu1.mcl: 'LABEL J10': only LABEL is text.
  * All text is Big5. A few lines hold leftover Shift-JIS characters (mostly the full stop 0x81 0x42): decode() reads
    those one by one. Ids and hashes are always over the raw bytes, and the English replaces the bytes.

usage: python -I units.py dump <gamedir> <out.tsv>
"""
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "text"))
import scripts  # noqa: E402


def units_in_line(rel, code):
    up = rel.upper()
    if up.endswith(".LST"):
        if code.lstrip().startswith(b";"):
            return
        m = re.search(rb"\s(\S+)\s*$", code)
        if m and scripts.has_dbcs(m.group(1)):
            yield m.start(1), m.end(1)
        return
    if up.endswith(".BCL"):
        m = re.match(rb"(\s*)(.*?\S)\s+([\x21-\x7e]+\.wav)\s*$", code, re.I)
        if m and scripts.has_dbcs(m.group(2)):
            yield m.start(2), m.end(2)
            return
    if up.endswith(".MCL"):
        m = re.match(rb"\s*(\S+)\s+J\d+\s*$", code, re.I)
        if m and scripts.has_dbcs(m.group(1)):
            yield m.span(1)
            return
    yield from scripts.units_in_line(code, None)


def decode(b):
    out, i = [], 0
    while i < len(b):
        n = 2 if scripts.is_lead(b[i]) and i + 1 < len(b) else 1
        for enc in ("big5", "cp950", "shift_jis"):
            try:
                out.append(b[i:i + n].decode(enc))
                break
            except UnicodeDecodeError:
                pass
        else:
            out.append("\ufffd")
        i += n
    return "".join(out)


def iter_units(root):
    for rel, p in scripts.game_files(root):
        lines = open(p, "rb").read().split(b"\r\n")
        for ln0, raw in enumerate(lines):
            code, _ = scripts.split_comment(raw.replace(b"\x1a", b" "))   # DOS end-of-file mark, glued to the last word
            for n, sp in enumerate(units_in_line(rel, code)):
                b = code[sp[0]:sp[1]]
                yield rel, ln0, n, sp, b, decode(b)


def uid(rel, ln0, n):
    return f"{rel}:{ln0 + 1}:{n}"


def h(b):
    return hashlib.sha1(b).hexdigest()[:12]


if __name__ == "__main__":
    if sys.argv[1] == "dump":
        with open(sys.argv[3], "w", encoding="utf-8", newline="\n") as fh:
            fh.write("id\tkind\tsha1\tsource\n")
            k = 0
            for rel, ln0, n, sp, b, t in iter_units(sys.argv[2]):
                fh.write(f"{uid(rel, ln0, n)}\tscript\t{h(b)}\t{t.replace(chr(9), ' ')}\n")
                k += 1
        print(f"{k} units -> {sys.argv[3]}", file=sys.stderr)
