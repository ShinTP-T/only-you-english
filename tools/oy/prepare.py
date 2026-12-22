"""Build a clean, verified Only You game folder from your own copy of the Taiwanese release.

usage: python -I tools/oy/prepare.py <out-dir> <input> [<input> ...]

Inputs: a disc image (.iso, or .img/.bin with raw 2352-byte sectors), or a folder that is searched recursively (the
disc, an unpacked or an installed copy). Most of the disc's files are packed in InstallShield cabinets (data1.hdr +
data1/2.cab), which are read directly. Files are recognised by size + SHA-256 alone and written under the names in
manifests/oy_tw.csv. (The three sample saves have Chinese file names; the manifest gives them English ones.)
"""
import csv
import hashlib
import importlib.util
import io
import os
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "manifests" / "oy_tw.csv"
_spec = importlib.util.spec_from_file_location("is6cab", ROOT / "tools" / "extract" / "is6cab.py")
is6cab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(is6cab)


def load_manifest():
    with open(MANIFEST, encoding="utf-8") as fh:
        return {r["path"]: (int(r["size"]), r["sha256"]) for r in csv.DictReader(fh)}


class Image:
    """The primary ISO 9660 tree of a disc image. Entries that don't fit in the image are skipped."""

    def __init__(self, path):
        self.f = open(path, "rb")
        head = self.f.read(16)
        sync = head[:12] == b"\0" + b"\xff" * 10 + b"\0"
        self.raw, self.skip = (2352, 24 if head[15] == 2 else 16) if sync else (2048, 0)
        self.sectors = os.path.getsize(path) // self.raw
        vd = self.read(16, 2048)
        if not vd or vd[:6] != b"\x01CD001":
            raise ValueError("not a CD image")
        self.files = []
        self._walk(*struct.unpack_from("<I4xI", vd, 158), "")

    def read(self, sector, size):
        n = -(-size // 2048)
        if sector + n > self.sectors:
            return None
        self.f.seek(sector * self.raw)
        b = self.f.read(n * self.raw)
        out = io.BytesIO()
        for i in range(n):
            out.write(b[i * self.raw + self.skip:i * self.raw + self.skip + 2048])
        return out.getvalue()[:size]

    def _walk(self, sector, size, prefix):
        d = self.read(sector, size) if size <= 4 << 20 else None
        p = 0
        while d and p < len(d):
            n = d[p]
            if n == 0:
                p = (p // 2048 + 1) * 2048
                continue
            s, z = struct.unpack_from("<I4xI", d, p + 2)
            nl = d[p + 32]
            name = d[p + 33:p + 33 + nl]
            if name not in (b"\0", b"\x01"):
                if d[p + 25] & 2:
                    self._walk(s, z, prefix + name.decode("latin-1") + "/")
                elif s + -(-z // 2048) <= self.sectors:
                    self.files.append((prefix + name.decode("latin-1"), s, z))
            p += n


def main():
    out, inputs = Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]
    man = load_manifest()
    want = {}
    for rel, (size, sha) in man.items():
        want.setdefault(sha, []).append(rel)
    sizes = {s for s, _ in man.values()}
    got = set()
    if out.exists() and any(out.iterdir()):
        sys.exit("refusing to write into a folder that is not empty")

    def take(data):
        sha = hashlib.sha256(data).hexdigest()
        if sha in got or sha not in want:
            return
        got.add(sha)
        for rel in want[sha]:
            dst = out.joinpath(*rel.split("/"))
            dst.parent.mkdir(parents=True, exist_ok=True)
            with open(dst, "xb") as fh:
                fh.write(data)

    def take_cabs(names):
        """names: {lower-case file name: function that returns its bytes} of one folder."""
        if "data1.hdr" not in names:
            return
        try:
            cab = is6cab.Cab(names["data1.hdr"](), lambda n: names["data%d.cab" % n]())
        except ValueError:
            return
        for e in cab.files():
            if e.size in sizes and not cab.is_loose(e):      # loose files are met as ordinary files
                try:
                    take(cab.read(e))
                except (ValueError, KeyError, zlib.error):
                    continue

    for inp in inputs:
        if inp.is_dir():
            for hdr in sorted(q for q in inp.rglob("*") if q.name.lower() == "data1.hdr"):
                take_cabs({q.name.lower(): q.read_bytes for q in hdr.parent.iterdir() if q.is_file()})
        for p in ([inp] if inp.is_file() else sorted(q for q in inp.rglob("*") if q.is_file())):
            size = p.stat().st_size
            if size in sizes:
                take(p.read_bytes())
            elif p.suffix.lower() in (".img", ".bin", ".iso", ".mdf") and size > 20_000_000:
                try:
                    img = Image(p)
                except ValueError:
                    continue
                names = {}
                for name, s, z in img.files:
                    if z in sizes:
                        take(img.read(s, z))
                    if "/" not in name:
                        names[name.split(";")[0].lower()] = lambda s=s, z=z: img.read(s, z)
                take_cabs(names)
    missing = sorted(rel for rel, (_, sha) in man.items() if sha not in got)
    if missing:
        print(f"ERROR: {len(missing)} of {len(man)} files missing or different, e.g. {missing[:5]}")
        sys.exit(1)
    print(f"OK: {len(man)} verified files")


if __name__ == "__main__":
    main()
