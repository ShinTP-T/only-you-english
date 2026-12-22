"""PSD .DAR sprite container (The Bistro 1, 1997) -- decoder / encoder / PNG export.

All 709 TW Gold DARs and all 172 JP-trial DARs parse to exactly EOF and
re-encode byte-identically.

File:   "DAR:" u16 0x0138  u16 frame_count  u16 4  u16 0      (12 bytes)
        palette 256 x (B,G,R,F)                                  (1024 bytes, 0x0C..0x40B)
        frames from 0x40C, back to back, no index/padding.
Frame:  u16 hl (header bytes after this field: 10 = short, 14+L = long/named)
        u16 w, u16 h, u16 stride (bytes per encoded row), u8 0xFF, u8 opaque(0xFF)/keyed(0x00), u16 0
        long only: u16 0, u16 h, u8 L, (L-1) bytes name NUL-padded, L = roundup4(len(name)+2)
        then h rows of exactly `stride` bytes each, stored BOTTOM-UP (first stored row = bottom line):
            segments (u16 skip, u16 count, count palette indices, zero-pad to 4) until x == w,
            then zero fill up to stride.  stride = max encoded row length in the frame.

usage: python -I dar.py info  <file.dar>...
       python -I dar.py png   <outdir> <file.dar>...   (one RGBA PNG per frame, refuses overwrite)
       python -I dar.py check <file.dar>...            (decode + re-encode, report mismatches)
"""
import os
import struct
import sys
import zlib

MAGIC = b"DAR:"


class Frame:
    """One sprite.  px: bytearray w*h palette indices; mask: bytearray w*h (1 = opaque, 0 = transparent).

    Transparent pixels have px == 0.  opaque_flag True -> header byte +9 == 0xFF (frame is stored as one
    full-width segment per row, no transparency)."""

    def __init__(self, w, h, px, mask, name=None, opaque_flag=False, key=0xFF):
        self.w, self.h, self.px, self.mask = w, h, px, mask
        self.name = name  # bytes or None (None -> short 10-byte header)
        self.opaque_flag = opaque_flag
        self.key = key  # header byte +8; always 0xFF in every known file

    def rows_segments(self, y):
        """Return the list of (skip, bytes) segments for row y, in the game's canonical form."""
        w = self.w
        m = self.mask[y * w:(y + 1) * w]
        p = self.px[y * w:(y + 1) * w]
        segs = []
        x = 0
        while x < w:
            s = x
            while x < w and not m[x]:
                x += 1
            skip = x - s
            s = x
            while x < w and m[x]:
                x += 1
            segs.append((skip, bytes(p[s:x])))
        if not segs:  # w == 0
            segs.append((0, b""))
        return segs


class Dar:
    def __init__(self, palette, frames, version=0x0138, u8=4, u10=0, palflags=bytes(256)):
        self.palette = palette  # list of 256 (r, g, b)
        self.palflags = palflags  # 4th byte of each palette entry (usually 0; see spec)
        self.frames = frames
        self.version, self.u8, self.u10 = version, u8, u10


def _padname_len(n):
    return (n + 2 + 3) & ~3


def decode(d):
    if d[:4] != MAGIC:
        raise ValueError("not a DAR")
    version, nframes, u8, u10 = struct.unpack_from("<HHHH", d, 4)
    pal = [(d[12 + 4 * i + 2], d[12 + 4 * i + 1], d[12 + 4 * i]) for i in range(256)]
    palflags = bytes(d[15 + 4 * i] for i in range(256))
    off = 0x40C
    frames = []
    for fi in range(nframes):
        hl, w, h, stride, key, opq, z = struct.unpack_from("<HHHHBBH", d, off)
        if opq not in (0x00, 0xFF) or z != 0:  # key: 0xFF everywhere except Bistro 2 world/waei.DAR (0xF5)
            raise ValueError(f"frame {fi}: unexpected header bytes")
        name = None
        if hl != 10:
            z2, h2, L = struct.unpack_from("<HHB", d, off + 12)
            if z2 != 0 or h2 != h or hl != 14 + L:
                raise ValueError(f"frame {fi}: unexpected long header")
            raw = d[off + 17:off + 16 + L]
            name = raw.split(b"\0")[0]
            if L != _padname_len(len(name)) or any(raw[len(name):]):
                raise ValueError(f"frame {fi}: unexpected name padding")
        p0 = off + 2 + hl
        if p0 + h * stride > len(d):
            raise ValueError(f"frame {fi}: truncated")
        px = bytearray(w * h)
        mask = bytearray(w * h)
        for y in range(h):  # rows are stored bottom-up (like a BMP); px/mask are top-down
            r = p0 + (h - 1 - y) * stride
            p = r
            x = 0
            while True:
                skip, cnt = struct.unpack_from("<HH", d, p)
                p += 4
                x += skip
                if x + cnt > w:
                    raise ValueError(f"frame {fi} y={y}: row overflow")
                px[y * w + x:y * w + x + cnt] = d[p:p + cnt]
                mask[y * w + x:y * w + x + cnt] = b"\1" * cnt
                p += (cnt + 3) & ~3
                x += cnt
                if x >= w:
                    break
            if p > r + stride:
                raise ValueError(f"frame {fi} y={y}: row longer than stride")
        frames.append(Frame(w, h, px, mask, name, opq == 0xFF, key))
        off = p0 + h * stride
    if off != len(d):
        raise ValueError(f"trailing data: ended at {off} of {len(d)}")
    return Dar(pal, frames, version, u8, u10, palflags)


def encode(dar):
    out = bytearray(MAGIC + struct.pack("<HHHH", dar.version, len(dar.frames), dar.u8, dar.u10))
    for (r, g, b), fl in zip(dar.palette, dar.palflags):
        out += bytes((b, g, r, fl))
    for fi, f in enumerate(dar.frames):
        rows = []
        for y in range(f.h - 1, -1, -1):  # stored bottom-up
            segs = f.rows_segments(y)
            if f.opaque_flag and (len(segs) != 1 or segs[0][0] != 0):
                raise ValueError(f"frame {fi}: opaque frame has transparent pixels")
            row = bytearray()
            for skip, pix in segs:
                row += struct.pack("<HH", skip, len(pix)) + pix + b"\0" * ((-len(pix)) % 4)
            rows.append(row)
        stride = max((len(r) for r in rows), default=0)
        hdr = struct.pack("<HHHBBH", f.w, f.h, stride, f.key, 0xFF if f.opaque_flag else 0, 0)
        if f.name is not None:
            L = _padname_len(len(f.name))
            hdr += struct.pack("<HHB", 0, f.h, L) + f.name.ljust(L - 1, b"\0")
        out += struct.pack("<H", len(hdr)) + hdr
        for r in rows:
            out += r + b"\0" * (stride - len(r))
    return bytes(out)


def frame_rgba(dar, f):
    out = bytearray(f.w * f.h * 4)
    pal = dar.palette
    for i, (c, m) in enumerate(zip(f.px, f.mask)):
        if m:
            r, g, b = pal[c]
            out[4 * i:4 * i + 4] = bytes((r, g, b, 255))
    return bytes(out)


def write_png(path, w, h, rgba, overwrite=False):
    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    raw = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    with open(path, "wb" if overwrite else "xb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def read_png_rgba(path):
    """Minimal reader for 8-bit RGB/RGBA non-interlaced PNGs (as written by write_png / common editors)."""
    d = open(path, "rb").read()
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    p = 8
    idat = b""
    while p < len(d):
        n, t = struct.unpack_from(">I4s", d, p)
        body = d[p + 8:p + 8 + n]
        if t == b"IHDR":
            w, h, bd, ct, _, _, il = struct.unpack(">IIBBBBB", body)
            if bd != 8 or ct not in (2, 6) or il:
                raise ValueError("only 8-bit RGB/RGBA non-interlaced PNG supported")
        elif t == b"IDAT":
            idat += body
        p += 12 + n
    bpp = 4 if ct == 6 else 3
    raw = zlib.decompress(idat)
    stride = w * bpp
    out = bytearray()
    prev = bytearray(stride)
    q = 0
    for _ in range(h):
        ft = raw[q]
        line = bytearray(raw[q + 1:q + 1 + stride])
        q += 1 + stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 255
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        if bpp == 4:
            out += line
        else:
            for i in range(w):
                out += line[3 * i:3 * i + 3] + b"\xff"
    return w, h, bytes(out)


def frame_from_rgba(dar, f, rgba):
    """Replace frame f's pixels from RGBA (same size); colours must match palette entries exactly
    (alpha < 128 -> transparent).  Where a palette colour occurs at several indices, an unchanged pixel keeps
    its original index; new pixels get the lowest matching index.  Clears opaque_flag if transparency appears."""
    lut = {}
    for i, c in enumerate(dar.palette):
        lut.setdefault(c, i)
    px = bytearray(f.w * f.h)
    mask = bytearray(f.w * f.h)
    for i in range(f.w * f.h):
        r, g, b, a = rgba[4 * i:4 * i + 4]
        if a < 128:
            continue
        if (r, g, b) not in lut:
            raise ValueError(f"pixel {i % f.w},{i // f.w}: colour {r},{g},{b} not in palette")
        px[i] = f.px[i] if f.mask[i] and dar.palette[f.px[i]] == (r, g, b) else lut[(r, g, b)]
        mask[i] = 1
    f.px, f.mask = px, mask
    if not all(mask):
        f.opaque_flag = False


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    rc = 0
    if cmd == "info":
        for fn in sys.argv[2:]:
            try:
                dar = decode(open(fn, "rb").read())
                print(f"{os.path.basename(fn)}: {len(dar.frames)} frames "
                      + " ".join(f"{(f.name or b'-').decode('latin-1')}:{f.w}x{f.h}{'' if f.opaque_flag else 't'}"
                                 for f in dar.frames[:8]))
            except Exception as e:  # noqa: BLE001
                print(f"{os.path.basename(fn)}: FAIL {e}")
                rc = 1
    elif cmd == "check":
        bad = 0
        for fn in sys.argv[2:]:
            d = open(fn, "rb").read()
            try:
                ok = encode(decode(d)) == d
            except Exception as e:  # noqa: BLE001
                ok = False
                print(f"{fn}: {e}")
            if not ok:
                bad += 1
                print(f"MISMATCH {fn}")
        print(f"{len(sys.argv) - 2 - bad}/{len(sys.argv) - 2} byte-identical")
        rc = 1 if bad else 0
    elif cmd == "png":
        outdir = sys.argv[2]
        os.makedirs(outdir, exist_ok=True)
        for fn in sys.argv[3:]:
            dar = decode(open(fn, "rb").read())
            base = os.path.splitext(os.path.basename(fn))[0]
            for i, f in enumerate(dar.frames):
                if f.w and f.h:
                    write_png(os.path.join(outdir, f"{base}_{i:03d}.png"), f.w, f.h, frame_rgba(dar, f))
    else:
        print(__doc__)
        rc = 2
    return rc


if __name__ == "__main__":
    sys.exit(main())
