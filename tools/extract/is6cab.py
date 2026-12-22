"""InstallShield 6 cabinet reader (dataN.hdr + dataN.cab volumes), stdlib only. Format per the unshield project.

What the Only You disc needs (header version 0x0100600C):
  * file descriptors are 0x57 bytes with 64-bit sizes and an MD5 of the expanded file;
  * packed files are runs of (u16 length, raw-deflate block); every block starts afresh;
  * several entries may share the same data (link fields), each with its own valid offset, so links need no handling;
  * unpacked files with offset 0 are NOT in the cabinets: they lie loose on the disc (Program/OnlyYou.exe ...). They
    are looked up by size + MD5 among the disc's other files. Reading offset 0 instead gives a copy of the cabinet
    header (starts with "ISc("), which is how an earlier unpacking went wrong.
Files split over two volumes and obfuscated files are not used by this disc and are refused.

usage: python -I is6cab.py DISC_FOLDER OUTDIR [--list] [--all]
DISC_FOLDER holds data1.hdr, data1.cab ... (loose files are searched below it). Without --all only the game's own
file groups are written; --all adds the installer's support files. Output lines: size<TAB>ok|BAD|LOOSE?<TAB>group<TAB>path
"""
import hashlib
import struct
import sys
import zlib
from collections import namedtuple
from pathlib import Path

SPLIT, OBFUSCATED, COMPRESSED, INVALID = 1, 2, 4, 8
MAGIC = b"ISc("
Entry = namedtuple("Entry", "index path flags size packed offset md5 volume group")


class CabError(ValueError):
    pass


class Cab:
    """hdr: bytes of data1.hdr. volume(n) -> bytes of data<n>.cab. loose(size, md5) -> bytes, or None if not found."""

    def __init__(self, hdr, volume, loose=lambda size, md5: None):
        if hdr[:4] != MAGIC:
            raise CabError("not an InstallShield cabinet header")
        self.d, self._volume, self._loose, self._vols = hdr, volume, loose, {}
        self.version = self._u32(4)
        if self.version >> 12 & 0xF != 6:
            raise CabError("InstallShield version is not 6: 0x%08X" % self.version)
        self.cd = cd = self._u32(12)
        self.ft = cd + self._u32(cd + 0x0C)
        ndirs, nfiles, ft2 = self._u32(cd + 0x1C), self._u32(cd + 0x28), self._u32(cd + 0x2C)
        self.dirs = [self._str(self.ft + self._u32(self.ft + 4 * i)) for i in range(ndirs)]
        self.groups = self._groups()
        self.entries = []
        for i in range(nfiles):
            o = self.ft + ft2 + i * 0x57
            flags, size, packed, offset = struct.unpack_from("<HQQQ", hdr, o)
            name, folder = struct.unpack_from("<IH", hdr, o + 58)
            volume_no = struct.unpack_from("<H", hdr, o + 0x55)[0]
            path = ""
            if not flags & INVALID and name:
                path = "/".join(x for x in (self.dirs[folder].replace("\\", "/"), self._str(self.ft + name)) if x)
            group = next((g for g, a, b in self.groups if a <= i <= b), "")
            self.entries.append(Entry(i, path, flags, size, packed, offset, hdr[o + 26:o + 42], volume_no, group))

    def _u32(self, o):
        return struct.unpack_from("<I", self.d, o)[0]

    def _str(self, o):
        return self.d[o:self.d.index(b"\0", o)].decode("cp950", "replace")

    def _groups(self):
        """[(name, first file, last file)]: 71 linked lists of file groups, offsets relative to the descriptor."""
        out = []
        for i in range(71):
            o = self._u32(self.cd + 0x3E + 4 * i)
            while o:
                name, desc, o = struct.unpack_from("<III", self.d, self.cd + o)
                first, last = struct.unpack_from("<II", self.d, self.cd + desc + 4 + 0x12)
                out.append((self._str(self.cd + name), first, last))
        return sorted(out, key=lambda g: g[1:])

    def files(self):
        return [e for e in self.entries if e.path]

    def is_loose(self, e):
        return not e.flags & COMPRESSED and e.offset == 0 and e.size > 0

    def read(self, e):
        """The expanded, MD5-checked bytes of an entry. None: a loose file that was not found."""
        if e.flags & (SPLIT | OBFUSCATED | INVALID):
            raise CabError("%s: unsupported flags %d" % (e.path, e.flags))
        if e.size == 0:
            return b""
        if self.is_loose(e):
            body = self._loose(e.size, e.md5)
            if body is None:
                return None
        else:
            if e.volume not in self._vols:
                self._vols[e.volume] = self._volume(e.volume)
            raw = self._vols[e.volume][e.offset:e.offset + e.packed]
            if len(raw) != e.packed:
                raise CabError("%s: data outside volume %d" % (e.path, e.volume))
            body = self._inflate(raw) if e.flags & COMPRESSED else raw
        if len(body) != e.size or hashlib.md5(body).digest() != e.md5:
            raise CabError("%s: wrong size or MD5" % e.path)
        return body

    @staticmethod
    def _inflate(raw):
        out, p = [], 0
        while p < len(raw):
            n = struct.unpack_from("<H", raw, p)[0]
            out.append(zlib.decompressobj(-15).decompress(raw[p + 2:p + 2 + n]))
            p += 2 + n
        return b"".join(out)


def open_folder(folder):
    """A Cab for an unpacked or mounted disc."""
    folder = Path(folder)
    by_name = {p.name.lower(): p for p in folder.iterdir() if p.is_file()}
    others = None

    def loose(size, md5):
        nonlocal others
        if others is None:
            others = {}
            for p in sorted(q for q in folder.rglob("*") if q.is_file()):
                others.setdefault(p.stat().st_size, []).append(p)
        for p in others.get(size, []):
            b = p.read_bytes()
            if hashlib.md5(b).digest() == md5:
                return b
        return None

    return Cab(by_name["data1.hdr"].read_bytes(), lambda n: by_name["data%d.cab" % n].read_bytes(), loose)


def is_game(e):
    """Installer support files sit in groups whose names start with '<' (<Support>..., <Disk1>...)."""
    return not e.group.startswith("<") and e.group != ""


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in argv if not a.startswith("--")]
    cab, out = open_folder(args[0]), Path(args[1])
    print("# version 0x%08x dirs %d files %d" % (cab.version, len(cab.dirs), len(cab.entries)))
    for g in cab.groups:
        print("# group %s: files %d-%d" % g)
    bad = 0
    for e in cab.files():
        if "--all" not in argv and not is_game(e):
            continue
        try:
            body = cab.read(e)
            state = "LOOSE?" if body is None else "ok"
        except (CabError, zlib.error):
            body, state = None, "BAD"
        bad += body is None
        print("%d\t%s\t%s\t%s" % (e.size, state, e.group, e.path))
        if body is not None and "--list" not in argv:
            dst = out.joinpath(*e.path.split("/"))
            dst.parent.mkdir(parents=True, exist_ok=True)
            with open(dst, "xb") as fh:          # never overwrite
                fh.write(body)
    print("# bad", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
