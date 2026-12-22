"""English for the three sample clubs (SAMPLE/*.ONL). Same method as our Bistro 2 edition.

The saves are MFC CArchive streams. Text is stored as CStrings (length byte, or 0xFF + u16, then Big5 bytes), already
processed by the game: '%n' became CRLF, '%%' became '%', a lone '%' was dropped. The saves also hold stale buffer slack
with fragments of script files; those are not CStrings the game reads.

A CString is replaced only when its whole text is a known text of the game's scripts, so a byte run that only looks like
a length prefix is never touched. The club names (waei, STARD, Apple) are ASCII already.

usage: python -I -X utf8 tools/oy/samples.py <game folder> <out folder>
"""
import csv
import hashlib
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools" / "exe"), str(Path(__file__).resolve().parent)]
import currency  # noqa: E402
import units  # noqa: E402

EXTRA = {  # texts of older scripts: sha1[:12] of the bytes. The campaigns are identified by the prices saved with them
    "fb052eda4ead": "TV Ad", "4737ecb2b0b3": "Magazine", "cae76f93874b": "Promo card",
    "371d671a15b6": "Handbills", "4730497eee99": "Tissues", "8e5beaa2fafc": "Signboard", "88767af66a55": "Flyers",
    "54ccad8c8788": "My name is Etsuko Sento. I was a mercenary, then a doctor. An odd career, even to me. Perhaps a life "
                    "full of thrills did it. I doubt I could ever pass for an ordinary office lady.\r\n",
    "4c4436095758": "Oh no, the A/C broke down. Until it's fixed, it'll be the same temperature inside as out,\r\n"
                    "and it'll affect the guests' mood!"}


def processed(s):
    """Text as the game keeps it after reading a script line: %n -> CRLF, %% -> %, other '%' dropped."""
    out, i = [], 0
    while i < len(s):
        if s[i] == "%" and i + 1 < len(s):
            nx = s[i + 1]
            if nx == "n":
                out.append("\r\n")
                i += 2
                continue
            if nx == "%":
                out.append("%")
                i += 2
                continue
            i += 1
            continue
        out.append(s[i])
        i += 1
    return "".join(out)


def text_map(base):
    """Processed source bytes -> processed English, for every script text."""
    en = {}
    for p in (ROOT / "translation" / "oy").glob("scripts_*.tsv"):
        with open(p, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
                en[r["id"]] = r["en"].replace("\\n", "\r\n").replace("\\t", "\t")
    m = {}
    for rel, ln0, n, _, src, _ in units.iter_units(str(base)):
        e = en.get(units.uid(rel, ln0, n))
        if e is None:
            continue
        key = processed(src.decode("latin-1")).encode("latin-1")
        m.setdefault(key, processed(e))
        m.setdefault(key + b"\r\n", processed(e) + "\r\n")     # some texts are kept with a line break at the end
    return m


def cstrings(b):
    """Yield (prefix_offset, text_offset, length) for every length-prefixed byte run of Big5/ASCII text."""
    pat = re.compile(rb"(?:[\x81-\xfe][\x40-\xfe]|[\x20-\x7e\r\n\t])+")
    for i in range(len(b) - 2):
        n, st = b[i], i + 1
        if n == 0xFF:
            n, st = struct.unpack_from("<H", b, i + 1)[0], i + 3
        if n < 2 or st + n > len(b):
            continue
        s = b[st:st + n]
        if re.search(rb"[\x81-\xfe]", s) and pat.fullmatch(s):
            yield i, st, n


def pack(raw):
    return (bytes([len(raw)]) if len(raw) < 0xFF else b"\xff" + struct.pack("<H", len(raw))) + raw


def translate(b, tmap):
    hits = []
    for i, st, n in cstrings(b):
        s = b[st:st + n]
        en = tmap.get(s) or tmap.get(s.rstrip(b"\t ")) or EXTRA.get(hashlib.sha1(s).hexdigest()[:12])
        if en:
            hits.append((i, st, n, en))
    for a, c in zip(hits, hits[1:]):
        if c[0] < a[1] + a[2]:
            raise ValueError(f"sample: overlapping strings at {a[0]:#x} / {c[0]:#x}")
    out = bytearray(b)
    for i, st, n, en in reversed(hits):
        out[i:st + n] = pack(currency.encode_text("sample", en).encode("ascii"))
    return bytes(out), len(hits)


def leftovers(b):
    """Real Big5 texts still in a sample. Pieces of script files in unused buffer space (with "[section]") do not count."""
    end = 0
    for i, st, n in cstrings(b):
        t = b[st:st + n].decode("cp950", "replace")
        han = sum("\u4e00" <= c <= "\u9fff" for c in t)
        if i >= end and han >= 2 and han >= len(t) * 0.35 and "\ufffd" not in t:
            end = st + n
            if "[" not in t and "]" not in t:
                yield f"{hashlib.sha1(b[st:st + n]).hexdigest()[:12]} at {i:#x}"


def build(base, out, log):
    tmap = text_map(base)
    for p in sorted((Path(base) / "SAMPLE").glob("*.ONL")):
        new, n = translate(p.read_bytes(), tmap)
        (Path(out) / "SAMPLE" / p.name).write_bytes(new)
        if left := list(leftovers(new)):
            raise ValueError(f"sample {p.name}: untranslated: {left}")
        log.append(f"sample {p.name}: {n} texts, none left untranslated")


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2], lines := [])
    print("\n".join(lines))
