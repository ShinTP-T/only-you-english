"""Dump translatable text from the game EXE: MENU, DIALOG, STRINGTABLE resources.

Checks that every parsed resource rebuilds byte-identically (round-trip), then writes
a TSV: id, kind, sha1(source utf-16), source text. Needs pefile.

usage: python -I dump_res.py <exe> <out.tsv>
"""
import hashlib
import os
import sys

import pefile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import resfmt  # noqa: E402

RT_MENU, RT_DIALOG, RT_STRING = 4, 5, 6


def resources(pe):
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id not in (RT_MENU, RT_DIALOG, RT_STRING):
            continue
        for e in t.directory.entries:
            for lang in e.directory.entries:
                d = lang.data.struct
                yield t.id, e.id if e.id is not None else str(e.name), lang.id, pe.get_data(d.OffsetToData, d.Size)


def has_text(s):
    return isinstance(s, str) and any(ord(c) > 0x7F or c.isalpha() for c in s)


def main(exe, out):
    pe = pefile.PE(exe)
    rows, bad = [], []
    for typ, rid, lang, data in resources(pe):
        if typ == RT_MENU:
            m = resfmt.parse_menu(data)
            if resfmt.build_menu(m) != data:
                bad.append(f"menu {rid}")
            for path, it in resfmt.walk_menu(m["items"]):
                if has_text(it.text):
                    rows.append((f"menu:{rid}:{'.'.join(map(str, path))}", "menu", it.text))
        elif typ == RT_DIALOG:
            d = resfmt.parse_dialog(data)
            if resfmt.build_dialog(d) != data:
                bad.append(f"dialog {rid}")
            if has_text(d.title):
                rows.append((f"dlg:{rid}:title", "dlg-title", d.title))
            if d.font:
                rows.append((f"dlg:{rid}:font", "dlg-font", f"{d.font[0]}pt {d.font[-1]}"))
            for i, it in enumerate(d.items):
                if has_text(it.title):
                    rows.append((f"dlg:{rid}:{i}:{it.id}", f"dlg-item:{it.cx}x{it.cy}", it.title))
        else:
            strs = resfmt.parse_strings(data)
            if resfmt.build_strings(strs) != data:
                bad.append(f"strings {rid}")
            for i, s in enumerate(strs):
                if s and has_text(s):
                    rows.append((f"str:{(rid - 1) * 16 + i}", "string", s))
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("id\tkind\tsha1\tsource\n")
        for rid, kind, s in rows:
            h = hashlib.sha1(s.encode("utf-16le")).hexdigest()[:12]
            fh.write(f"{rid}\t{kind}\t{h}\t{s.replace(chr(9), ' ').replace(chr(13), '').replace(chr(10), ' / ')}\n")
    print(f"{len(rows)} rows -> {out}; round-trip failures: {bad or 'none'}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
