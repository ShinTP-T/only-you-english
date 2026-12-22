"""Make translation/oy/movies.dat: the English lettering for the game's movies.

  python -I tools/oy/movies.py <MOVIE folder of a clean copy> <ivconv.exe> [out.dat]     (needs numpy and Pillow)

Only needed to change the lettering; the result is kept in the repository and applied by installer/MovieEdits.cs
(format described there) while the movies are converted to a format today's Windows can play.
The file holds our own drawings and coordinates, no picture data of the movies.
  Open.avi   the publisher's two lines, the title sign (zooming out, then fading in) and the copyright line
  About.avi  the logo behind the credits
Great.avi has no lettering to change. Frames count from 0.
"""
import gzip
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import images  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FONTS = Path(r"C:\Windows\Fonts")
FACES = {"Arial Rounded MT Bold": "ARLRDBD.TTF", "Arial": "arialbd.ttf"}
PUBLISHER = ("Waei International Digital Entertainment Co., Ltd.", "Customer service  080-085-940")


class Movie:
    def __init__(self, name, w, h, frames):
        self.name, self.w, self.h, self.frames, self.bitmaps, self.ops = name, w, h, frames, [], []
        self.maps = []

    def bitmap(self, rgba):
        self.bitmaps.append(np.asarray(rgba, np.uint8))
        return len(self.bitmaps) - 1

    @staticmethod
    def runs(pixels):
        """{(x, y): (source frame, sx, sy)} -> horizontal runs."""
        runs = []
        for (x, y), (f, sx, sy) in sorted(pixels.items(), key=lambda p: (p[0][1], p[0][0])):
            if runs:
                r = runs[-1]
                if r[1] == y and r[0] + r[2] == x and r[2] < 255 and r[3] == f and r[5] == sy and r[4] + r[2] == sx:
                    r[2] += 1
                    continue
            runs.append([x, y, 1, f, sx, sy])
        return runs

    def copy(self, frame, pixels):
        runs = self.runs(pixels)
        if runs:
            self.ops.append((frame, struct.pack("<HBI", frame, 1, len(runs)) + b"".join(struct.pack("<HHBHHH", *r) for r in runs)))

    def blend(self, frame, bmp, x, y, alpha=255, tint=255):
        self.ops.append((frame, struct.pack("<HBHhhBB", frame, 2, bmp, x, y, alpha, tint)))

    def map(self, pixels):
        """{(x, y): (sx, sy)}: a repair used for many frames."""
        self.maps.append([(x, y, n, sx, sy) for x, y, n, _, sx, sy in self.runs({p: (0, *s) for p, s in pixels.items()})])
        return len(self.maps) - 1

    def use_map(self, frame, i, source, k=0, centre=(0, 0)):
        self.ops.append((frame, struct.pack("<HBHHBHH", frame, 6, i, source, k, *centre)))

    def under(self, frame, bmp, x, y, level, lo, hi):
        self.ops.append((frame, struct.pack("<HBHhhBBB", frame, 5, bmp, x, y, level, lo, hi)))

    def pack(self):
        n = self.name.encode("ascii")
        b = bytes([len(n)]) + n + struct.pack("<HHHH", self.w, self.h, self.frames, len(self.bitmaps))
        for m in self.bitmaps:
            b += struct.pack("<HH", m.shape[1], m.shape[0]) + m.tobytes()
        b += struct.pack("<H", len(self.maps))
        for m in self.maps:
            b += struct.pack("<I", len(m)) + b"".join(struct.pack("<HHBHH", *r) for r in m)
        ops = [o for _, o in sorted(self.ops, key=lambda o: o[0])]
        return b + struct.pack("<I", len(ops)) + b"".join(ops)


def dilate(m, r):
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(2 * r + 1))) > 0


def cropped(rgba):
    ys, xs = np.where(rgba[..., 3] > 0)
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    return rgba[y0:y1, x0:x1], int(x0), int(y0)


# ---------------------------------------------------------------- the title screen's English lettering
class Trace(images.Canvas):
    """Runs a title-screen text op without a picture and remembers where its ink lands."""

    def __init__(self):
        super().__init__(640, 480, bytes(640 * 480), b"\1" * (640 * 480), [(0, 0, 0)], [0])
        self.ink = []

    def put(self, x, y, rgb, a=1.0, kind=1):
        self.ink.append((x, y))


SS = 3


def title_lettering():
    """The text ops of the Title.dar recipe, drawn SS times larger on a transparent 640x480 picture."""
    spec = images.load_spec()
    rec = next(r for r in spec["IMAGES"] if r["file"].endswith("Title.dar"))
    big = Image.new("RGBA", (640 * SS, 480 * SS))
    for op in rec["ops"]:
        if op[0] != "text":
            continue
        st = images.style_of(spec, op[3])
        t = Trace()
        plain = {k: v for k, v in st.items() if k != "outline"}
        px = t.op_text(op[1], op[2], plain)
        xs, ys = [p[0] for p in t.ink], [p[1] for p in t.ink]
        f = ImageFont.truetype(str(FONTS / FACES[st["font"]]), px * SS)
        l, u, r, b = f.getbbox(op[2])
        at = ((min(xs) + max(xs) + 1) * SS / 2 - (l + r) / 2, (min(ys) + max(ys) + 1) * SS / 2 - (u + b) / 2)
        for colour, grow in ([(st["outline"][0], st["outline"][1])] if "outline" in st else []) + [(st["color"], 0)]:
            g = Image.new("L", big.size)
            ImageDraw.Draw(g).text(at, op[2], 255, f, stroke_width=grow * SS)
            layer = Image.new("RGBA", big.size, tuple(colour) + (0,))
            layer.putalpha(g)
            big = Image.alpha_composite(big, layer)
    return big, rec


def inside(poly, xx, yy):
    m = np.zeros(xx.shape, bool)
    for (xa, ya), (xb, yb) in zip(poly, poly[1:] + poly[:1]):
        if ya != yb:
            m ^= ((yy < ya) != (yy < yb)) & (xx < (xb - xa) * (yy - ya) / (yb - ya) + xa)
    return m


def inpaint(img, mask, reach=44, r=3):
    """{(x, y): (sx, sy)}: fill the masked pixels with best-matching pixels from nearby in the same picture."""
    img = img.astype(np.float32).copy()
    known = ~mask
    good = ~dilate(mask, r)                                      # sources: the whole window is real background
    H, W = mask.shape
    good[:r], good[-r:], good[:, :r], good[:, -r:] = False, False, False, False
    pad = np.pad(img, ((r, r), (r, r), (0, 0)))
    windows = np.lib.stride_tricks.sliding_window_view(pad.copy(), (2 * r + 1, 2 * r + 1), axis=(0, 1))    # H, W, 3, w, w
    kpad = np.pad(known, r)
    res = {}
    while (mask & ~known).any():
        edge = mask & ~known & dilate(known, 1)
        for y, x in sorted(zip(*np.where(edge)), key=lambda p: -kpad[p[0]:p[0] + 2 * r + 1, p[1]:p[1] + 2 * r + 1].sum()):
            k = kpad[y:y + 2 * r + 1, x:x + 2 * r + 1]
            t = pad[y:y + 2 * r + 1, x:x + 2 * r + 1].transpose(2, 0, 1)
            ya, xa = max(0, y - reach), max(0, x - reach)
            ok = good[ya:y + reach + 1, xa:x + reach + 1]
            if not ok.any():
                raise SystemExit(f"no background found near {x},{y}")
            ys, xs = np.where(ok)
            e = (((windows[ya:y + reach + 1, xa:x + reach + 1][ok] - t) ** 2) * k).sum((1, 2, 3))
            i = int(e.argmin())
            sy, sx = int(ys[i]) + ya, int(xs[i]) + xa
            pad[y + r, x + r] = img[sy, sx]
            known[y, x] = kpad[y + r, x + r] = True
            res[int(x), int(y)] = (sx, sy)
    return res


# ---------------------------------------------------------------- opening movie
LOGO_END = 99                                                  # the publisher's screen: frames 0..98
# zoom of the title picture about the middle of the screen, in sixteenths above 1 (measured)
ZOOM = {317: 20, 318: 20, 319: 18, 320: 18, 321: 17, 322: 16, 323: 15, 324: 14, 325: 14, 326: 13, 327: 12, 328: 11,
        329: 10, 330: 10, 331: 8, 332: 8, 333: 7, 334: 6, 335: 5, 336: 4, 337: 4, 338: 3, 339: 2, 340: 1}
CENTRE = (320, 239)
CREDIT = (380, 400, 640, 480)                                  # and the background around the copyright line


def publisher(m):
    pic = Image.new("RGBA", (400 * 4, 60 * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(pic)
    for text, name, px, y in ((PUBLISHER[0], "arialbd.ttf", 16, 17), (PUBLISHER[1], "arial.ttf", 12, 45)):
        d.text((200 * 4, y * 4), text, (0, 0, 0, 255), ImageFont.truetype(str(FONTS / name), px * 4), anchor="mm")
    bmp, x, y = cropped(np.asarray(pic.resize((400, 60), Image.BOX)))
    b = m.bitmap(bmp)
    for n in range(LOGO_END):
        m.copy(n, {(x, y): (n, x, 316 + y % 8) for y in range(334, 398) for x in range(116, 520)})
        m.blend(n, b, 118 + x, 341 + y)


def unzoom(p, c, k, size):
    """As Unzoom in MovieEdits.cs."""
    d = 16 + k
    return np.clip(c + ((p - c) * 32 + d) // (2 * d), 0, size - 1)


def opening(v):
    last = len(v) - 1
    F = v[last].astype(int)
    m = Movie("Open.avi", 640, 480, len(v))
    publisher(m)
    big, rec = title_lettering()
    yy, xx = np.mgrid[0:480, 0:640]
    # sign lettering: every column is filled from the bare stripes above the letters
    stripe = {}
    for op in rec["ops"]:
        if op[0] == "stripes":
            (x0, y0, x1, y1), ya, yb = op[1:4]
            area = (xx >= x0) & (xx < x1) & (yy >= y0) & (yy < y1)
            if len(op) > 4:
                area &= inside(op[4]["poly"], xx, yy)
            for y, x in zip(*np.where(area)):
                stripe[int(x), int(y)] = (int(x), ya + (int(y) - y0) % (yb - ya))
    # copyright line: black letters with a light edge, always at the same place on the screen
    x0, y0, x1, y1 = CREDIT
    box = F[y0:y1, x0:x1]
    dark = box.max(-1) < 95
    dark[:46] = dark[-1:] = dark[:, :20] = False
    text = dilate(dark, 3)
    fill = {(x + x0, y + y0): (sx + x0, sy + y0) for (x, y), (sx, sy) in inpaint(box, text).items()}
    line = np.asarray(big.resize((640, 480), Image.BOX)).copy()
    sign = line.copy()
    sign[y0 + 40:] = 0
    line[:y0 + 40] = 0
    line, lx, ly = cropped(line)
    sign, sx, sy = cropped(sign)
    lb, sb = m.bitmap(line), m.bitmap(sign)

    repair = m.map({**stripe, **fill})
    d = (255 - F).astype(float)
    for n in range(341, len(v)):                               # fading in from white, then still
        a = float(np.clip(((255 - v[n].astype(float)) * d).sum() / (d * d).sum(), 0, 1))
        if a < 0.03:
            continue
        m.use_map(n, repair, n)
        for b, x, y in ((sb, sx, sy), (lb, lx, ly)):
            m.blend(n, b, x, y, 255, round(a * 255))
    src = np.zeros((480, 640, 2), int)                         # where a pixel of the bare title picture comes from
    src[..., 0], src[..., 1] = xx, yy
    for (x, y), s in {**stripe, **fill}.items():
        src[y, x] = s
    credit = np.zeros((480, 640), bool)
    credit[y0:y1, x0:x1] = text
    sized, signmap = {}, m.map(stripe)
    for n, k in ZOOM.items():
        s = 1 + k / 16
        bx, by = unzoom(xx, CENTRE[0], k, 640), unzoom(yy, CENTRE[1], k, 480)
        m.use_map(n, signmap, last, k, CENTRE)
        at = src[by, bx]
        m.copy(n, {(int(x), int(y)): (last, int(at[y, x, 0]), int(at[y, x, 1])) for y, x in zip(*np.where(credit))})
        if k not in sized:
            hi = big.crop((0, 0, 640 * SS, 400 * SS))
            q = SS / s                                         # screen pixel -> pixel of the large lettering
            pic = hi.transform((640 * 2, 480 * 2), Image.AFFINE,
                               (q / 2, 0, (CENTRE[0] - CENTRE[0] / s) * SS, 0, q / 2, (CENTRE[1] - CENTRE[1] / s) * SS), Image.BICUBIC)
            bmp, x, y = cropped(np.asarray(pic.resize((640, 480), Image.BOX)))
            sized[k] = m.bitmap(bmp), x, y
        m.blend(n, *sized[k])
        m.blend(n, lb, lx, ly)
    return m


# ---------------------------------------------------------------- credits: the logo
def logo():
    """Our own drawing in the place and colours of the original logo, on black (320x240 frame)."""
    K = 4
    pic = Image.new("RGBA", (320 * K, 240 * K), (0, 0, 0, 255))

    def text(s, face, px, centre, angle, layers, squeeze=1.0):
        """layers: [(outline width, colour or (top, bottom) colours)], back to front."""
        nonlocal pic
        f = ImageFont.truetype(str(FONTS / face), px * K)
        for grow, colour in layers:
            g = Image.new("L", pic.size)
            ImageDraw.Draw(g).text((160 * K, 120 * K), s, 255, f, anchor="mm", stroke_width=round(grow * K))
            box = g.getbbox()
            fillpic = Image.new("RGBA", pic.size, colour if isinstance(colour[0], int) else (0, 0, 0, 255))
            if not isinstance(colour[0], int):
                t = np.clip((np.arange(240 * K) - box[1]) / (box[3] - box[1]), 0, 1)[:, None]
                rows = np.array(colour[0]) * (1 - t) + np.array(colour[1]) * t
                fillpic = Image.fromarray(np.broadcast_to(rows[:, None], (240 * K, 320 * K, 3)).astype(np.uint8)).convert("RGBA")
            fillpic.putalpha(g)
            if squeeze != 1:
                w = round(320 * K * squeeze)
                small = fillpic.resize((w, 240 * K), Image.LANCZOS)
                fillpic = Image.new("RGBA", pic.size)
                fillpic.paste(small, ((320 * K - w) // 2, 0))
            fillpic = fillpic.rotate(angle, Image.BICUBIC, translate=((centre[0] - 160) * K, (centre[1] - 120) * K))
            pic = Image.alpha_composite(pic, fillpic)

    white, teal = (250, 250, 250), (0, 146, 130)
    text("KING", "ariblk.ttf", 70, (196, 113), -3, [(4.5, white), (4, (140, 98, 40)), (1, white), (0, ((250, 250, 20), (222, 190, 0)))])
    text("GO FOR IT!", "ARLRDBD.TTF", 28, (98, 36), 7, [(6.5, teal), (5.5, white), (1.6, (122, 102, 170)), (0, (198, 160, 216))])
    text("HOSTESS CLUB", "ARLRDBD.TTF", 33, (156, 78), -3, [(6.5, teal), (5.5, white), (1.6, (136, 112, 214)), (0, (224, 194, 10))])
    d = ImageDraw.Draw(pic)
    d.ellipse([80 * K, 151 * K, 244 * K, 183 * K], fill=(196, 196, 196, 255))
    d.ellipse([80 * K, 150 * K, 243 * K, 182 * K], fill=white + (255,))
    text("Only You", "ARLRDBD.TTF", 25, (162, 162), 0, [(1.3, (150, 140, 0)), (0.6, (240, 236, 0)), (0, (244, 240, 0))])
    text("VIVA! HOSTESS CLUB", "ariblk.ttf", 9, (162, 180), 0, [(1.4, (30, 16, 0)), (0, ((250, 190, 30), (236, 110, 50)))])
    return np.asarray(pic.resize((320, 240), Image.BOX))


def about(v):
    m = Movie("About.avi", 320, 240, len(v))
    first = v[0].astype(float)
    area = first.min(-1) > 240                                 # the white parts show how far the logo has faded
    bare = [n for n in range(len(v)) if n < 24 or n > 552]     # no lettering over it
    level = {n: float(v[n][area].mean() / first[area].mean()) for n in bare}
    dim = level[23]
    x0, y0, x1, y1 = 4, 4, 316, 192
    b = m.bitmap(logo()[y0:y1, x0:x1])
    for n in range(len(v)):
        g = level.get(n, dim)
        if g < 0.03:
            g = 0
        lo = 255 if n < 24 else round(255 * dim) + 26
        m.under(n, b, x0, y0, round(255 * g), lo, 255 if n < 24 else 235)
    return m


def decode(ivconv, avi, w, h, tmp):
    raw = Path(tmp) / (avi.stem + ".rgb")
    subprocess.run([str(ivconv), "--dump-rgb", str(avi), str(raw)], check=True, stdout=subprocess.DEVNULL)
    return np.fromfile(raw, np.uint8).reshape(-1, h, w, 3)


def main():
    src, ivconv = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "translation" / "oy" / "movies.dat"
    movies = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, w, h, make in (("About.avi", 320, 240, about), ("Open.avi", 640, 480, opening)):
            movies.append(make(decode(ivconv, src / name, w, h, tmp)))
            print(name, len(movies[-1].bitmaps), "drawings,", len(movies[-1].ops), "edits", flush=True)
    data = b"BMV2" + struct.pack("<H", len(movies)) + b"".join(m.pack() for m in movies)
    out.write_bytes(gzip.compress(data, 9, mtime=0))
    print(f"{out.name}: {out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
