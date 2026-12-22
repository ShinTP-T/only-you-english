"""Write manifests/oy_tw.csv: every file of the clean Taiwanese Only You (path, size, sha256), as its own installer
would install it. Paths use '/' and the disc's capitalisation; the three sample saves have Chinese file names on the
disc and get English ones here.

usage: python -I tools/oy/make_manifest.py <unpacked disc folder> <out.csv>
"""
import csv
import hashlib
import importlib.util
import sys
from pathlib import Path

# told apart by size, so that no Chinese text is needed here
SAMPLES = {53390: "SAMPLE/Osaka.ONL", 58471: "SAMPLE/Nagoya.ONL", 57434: "SAMPLE/Fukuoka.ONL"}


def load_is6cab():
    p = Path(__file__).resolve().parents[1] / "extract" / "is6cab.py"
    spec = importlib.util.spec_from_file_location("is6cab", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main(disc, out):
    is6 = load_is6cab()
    cab = is6.open_folder(disc)
    rows = {}
    for e in filter(is6.is_game, cab.files()):
        body = cab.read(e)
        if body is None:
            sys.exit("missing on the disc: " + e.path)
        path = e.path if e.path.isascii() else SAMPLES[e.size]
        if path.lower() in rows:
            sys.exit("two files with the name " + path)
        rows[path.lower()] = (path, e.size, hashlib.sha256(body).hexdigest())
    with open(out, "w", encoding="ascii", newline="\n") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["path", "size", "sha256"])
        w.writerows(rows[k] for k in sorted(rows))
    print(f"{len(rows)} files -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
