"""Build the English Only You game folder.

usage: <venv python with pefile> -I tools/oy/build.py <clean game folder> <new folder>
The clean folder comes from tools/oy/prepare.py; the texts from translation/oy/*.tsv (id, sha1, en). A text whose hash no
longer matches the original, or that is not ASCII (+ yen sign), is an error.
"""
import csv
import hashlib
import re
import shutil
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "exe")]
import currency  # noqa: E402
import display  # noqa: E402
import dlgfit  # noqa: E402
import exe_patches  # noqa: E402
import game  # noqa: E402
import images  # noqa: E402
import layout  # noqa: E402
import samples  # noqa: E402
import pepatch  # noqa: E402
import resfmt  # noqa: E402
import units  # noqa: E402
from extract_text import data_strings  # noqa: E402

DIALOG_FACE, DIALOG_PT = "Segoe UI", 9
dlgfit.set_font(DIALOG_FACE, DIALOG_PT)
FIXED_STRINGS = {400: "Arial"}                     # font of the text in the game picture (was PMingLiU)

MANIFEST = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity type="win32" name="OnlyYou.English" version="1.0.0.0" processorArchitecture="x86"/>
  <dependency>
    <dependentAssembly>
      <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0"
                        processorArchitecture="x86" publicKeyToken="6595b64144ccf1df" language="*"/>
    </dependentAssembly>
  </dependency>
</assembly>
"""


class Text:
    """Lookup of the English text; keeps count of what was used and what is missing."""

    def __init__(self):
        self.t, self.used, self.missing, self.errors = {}, set(), [], []
        for p in sorted((ROOT / "translation" / "oy").glob("*.tsv")):
            if p.stem == "overrides":
                continue
            with open(p, encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
                    if self.t.setdefault(r["id"], r)["en"] != r["en"]:
                        sys.exit(f"two texts for {r['id']}")

    def __call__(self, uid, src_hash, fallback):
        r = self.t.get(uid)
        if not r:
            self.missing.append(uid)
            return fallback
        if r["sha1"] != src_hash:
            self.errors.append(f"{uid}: the original text is a different one")
            return fallback
        self.used.add(uid)
        try:
            return currency.encode_text(uid, r["en"].replace("\\n", "\n").replace("\\t", "\t"))
        except ValueError as e:
            self.errors.append(str(e))
            return fallback


def build_scripts(base, out, text):
    files = {}
    for rel, ln0, n, (s, e), src, _ in units.iter_units(str(base)):
        files.setdefault(rel, []).append((ln0, n, s, e, src))
    for rel, spans in files.items():
        lines = (base / rel).read_bytes().split(b"\r\n")
        for ln0, n, s, e, src in sorted(spans, key=lambda x: (x[0], -x[2])):      # right to left within a line
            en = text(units.uid(rel, ln0, n), units.h(src), None)
            if en is None:
                continue
            if re.search(r"%(?![n%])", en.replace("%%", "")) or '"' in re.sub(r'^\*name"|"$', "", en):
                text.errors.append(f"{units.uid(rel, ln0, n)}: stray % or quote: {en!r}")
            b, line = en.encode("ascii"), lines[ln0]
            glued = re.match(rb'\*([a-z]+)"?(?=[\x81-\xfe])', src)
            if glued:                                   # typo in the original: no space after the key
                b = b"*" + glued.group(1) + b' "' + re.sub(rb'^\*[a-z]+"?', b"", b).strip(b'"') + b'"'
            elif units.scripts.split_comment(line)[0][max(s - 1, 0):s] != b'"':
                b = b'"' + b + b'"'                      # quoted text keeps its case and spaces (exe_patches.keep_case)
            lines[ln0] = line[:s] + b + line[e:]
        (out / rel).write_bytes(b"\r\n".join(lines))


def build_exe(base, out, text, log):
    raw = (base / game.EXE).read_bytes()
    if hashlib.sha256(raw).hexdigest() != game.EXE_SHA256:
        sys.exit(f"{game.EXE} is not the original Taiwanese file")
    p = pepatch.PE(raw)
    bitmaps = images.bitmap_patches(raw)                 # pictures with lettering: same size, written in place
    for t in p.pe.DIRECTORY_ENTRY_RESOURCE.entries:
        for e in t.directory.entries if t.id == 2 else ():
            for lang in e.directory.entries:
                new = bitmaps.pop((2, e.id, lang.id), None)
                if new is not None:
                    o = p.off(lang.data.struct.OffsetToData)
                    p.b[o:o + len(new)] = new
                    log.append(f"bitmap {e.id}")
    assert not bitmaps, "bitmaps not found"

    def tr(uid, s):
        if not isinstance(s, str) or not s or s.isascii():
            return s
        h = hashlib.sha1(s.encode("utf-16le")).hexdigest()[:12]
        return text(uid, h, s)

    for t in p.pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id not in (4, 5, 6, 240):
            continue
        for e in t.directory.entries:
            for lang in e.directory.entries:
                ds = lang.data.struct
                orig = p.pe.get_data(ds.OffsetToData, ds.Size)
                if t.id == 240 and e.id == 173:
                    continue  # loan amounts: rewritten by currency.patch_dlginit
                if t.id == 240:  # RT_DLGINIT: combo/list box start-up items
                    recs, q = [], 0
                    while q + 8 <= len(orig) and struct.unpack_from("<H", orig, q)[0]:
                        ctl, msg, n = struct.unpack_from("<HHI", orig, q)
                        recs.append([ctl, msg, orig[q + 8:q + 8 + n]])
                        q += 8 + n
                    for i, r in enumerate(recs):
                        b = r[2].split(bytes(1))[0]
                        try:
                            src = b.decode("big5")
                        except UnicodeDecodeError:
                            src = b.decode("shift_jis", "replace")  # Japanese leftovers
                        en = tr(f"dlginit:{e.id}:{i}", src)
                        if en != src:
                            r[2] = en.encode("ascii") + bytes(1)
                    new = b"".join(struct.pack("<HHI", c, m, len(b)) + b for c, m, b in recs) + bytes(2)
                    if new[:-2] == orig[:len(new) - 2] and len(orig) >= len(new):
                        new = orig
                elif t.id == 4:
                    m = resfmt.parse_menu(orig)
                    for path_, it in resfmt.walk_menu(m["items"]):
                        it.text = tr(f"menu:{e.id}:{'.'.join(map(str, path_))}", it.text)
                    new = resfmt.build_menu(m)
                elif t.id == 5:
                    d = resfmt.parse_dialog(orig)
                    d.title = tr(f"dlg:{e.id}:title", d.title)
                    for i, it in enumerate(d.items):
                        it.title = tr(f"dlg:{e.id}:{i}:{it.id}", it.title)
                    if d.font and (not d.font[4].isascii() or "MingLiU" in d.font[4]):
                        ps, wt, ital, cs, _face = d.font
                        d.font = (DIALOG_PT if ps == 9 else ps, wt, ital, 0 if cs is not None else None, DIALOG_FACE)
                    page = d.style & 0x40000000 and e.id != 155      # tab pages get the tab window's 8-point font
                    dlgfit.set_font(DIALOG_FACE, 8 if page else DIALOG_PT)
                    dlgfit.EXTRA = 3 if page else 0
                    log.extend(dlgfit.widen(d, f"D{e.id}"))
                    layout.dialog(d, f"D{e.id}", log)
                    new = resfmt.build_dialog(d)
                else:
                    lst = resfmt.parse_strings(orig)
                    for i in range(16):
                        sid = (e.id - 1) * 16 + i
                        if sid == 57344:
                            lst[i] = game.APP_NAME
                        elif sid in FIXED_STRINGS:
                            lst[i] = FIXED_STRINGS[sid]
                        elif lst[i]:
                            lst[i] = tr(f"str:{sid}", lst[i])
                    new = resfmt.build_strings(lst)
                if new != orig:
                    if len(new) <= ds.Size:
                        o = p.off(ds.OffsetToData)
                        p.b[o:o + ds.Size] = new + b"\0" * (ds.Size - len(new))
                    else:
                        rva = p.alloc(new)
                        struct.pack_into("<I", p.b, ds.get_file_offset(), rva)
                    struct.pack_into("<I", p.b, ds.get_file_offset() + 4, len(new))
                    log.append(f"res {t.id}/{e.id}: {ds.Size} -> {len(new)}")

    for r in data_strings(p.pe):
        h = hashlib.sha1(r["raw"]).hexdigest()[:12]
        en = text(f"data:{h}", h, None)
        if en is None:
            continue
        b, o = en.encode("ascii"), p.off(r["va"] - pepatch.BASE)
        if len(b) < r["room"]:
            p.b[o:o + r["room"]] = b.ljust(r["room"], b"\0")
        else:
            struct.pack_into("<I", p.b, p.off(r["refs"][0] - pepatch.BASE), pepatch.BASE + p.alloc(b + b"\0"))
            log.append(f"data {r['va']:06X}: moved")

    for patch in exe_patches.ALL:
        patch(p, log)
    currency.patch_exe(p, log)
    display.patch_display(p, log)
    (out / game.EXE).write_bytes(p.finish())


def main(base, out):
    base, out = Path(base), Path(out)
    if out.exists():
        sys.exit(f"{out} exists")
    shutil.copytree(base, out)
    text, log = Text(), []
    build_scripts(base, out, text)
    samples.build(base, out, log)
    text.errors += images.build(str(base), str(out), log=log)
    build_exe(base, out, text, log)
    (out / (game.EXE + ".manifest")).write_bytes(MANIFEST.replace("\n", "\r\n").encode("ascii"))
    unused = [u for u in text.t if u not in text.used and u != "str:400"]
    Path(str(out) + "_log.txt").write_text("\n".join(log + ["missing: " + m for m in text.missing]
                                                     + ["unused: " + u for u in unused]), encoding="utf-8")
    print(f"{len(text.used)} texts written, {len(text.missing)} missing, {len(unused)} unused, {len(text.errors)} errors")
    for e in text.errors:
        print("ERROR", e)
    sys.exit(bool(text.errors))


if __name__ == "__main__":
    main(*sys.argv[1:3])
