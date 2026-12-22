"""Render text to a coverage mask with Windows GDI (ctypes, stdlib only).

Used by tools/b1/images.py to draw English onto the game's pictures at build time.

render(text, face, px, ...) -> Glyphs: w, h, cov (list of floats 0..1, row-major), baseline y, cap-top y.
  * px is the character height in pixels (CreateFont with a negative height).
  * ss=1 draws with NONANTIALIASED_QUALITY: crisp hinted pixels, best for small text.
    ss>1 draws at ss times the size and box-filters down, giving smooth edges for big display text.
  * width (0 = font default) condenses/expands letters; spacing adds pixels between letters.
  * angle (degrees, counter-clockwise) rotates the finished mask.
The font must really exist: GDI silently substitutes missing faces, so the selected face is checked.
"""
import ctypes as C
import math
import struct

_g = C.windll.gdi32
_g.CreateFontW.restype = C.c_void_p
_g.CreateFontW.argtypes = [C.c_int] * 5 + [C.c_uint] * 8 + [C.c_wchar_p]
_g.CreateCompatibleDC.restype = C.c_void_p
_g.CreateCompatibleDC.argtypes = [C.c_void_p]
_g.CreateDIBSection.restype = C.c_void_p
_g.CreateDIBSection.argtypes = [C.c_void_p, C.c_char_p, C.c_uint, C.c_void_p, C.c_void_p, C.c_uint]
_g.SelectObject.restype = C.c_void_p
_g.SelectObject.argtypes = [C.c_void_p, C.c_void_p]
_g.DeleteObject.argtypes = [C.c_void_p]
_g.DeleteDC.argtypes = [C.c_void_p]
_g.SetBkMode.argtypes = [C.c_void_p, C.c_int]
_g.SetTextColor.argtypes = [C.c_void_p, C.c_uint]
_g.SetTextCharacterExtra.argtypes = [C.c_void_p, C.c_int]
_g.TextOutW.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_wchar_p, C.c_int]
_g.GetTextExtentPoint32W.argtypes = [C.c_void_p, C.c_wchar_p, C.c_int, C.c_void_p]
_g.GetTextFaceW.argtypes = [C.c_void_p, C.c_int, C.c_wchar_p]
_g.GetTextMetricsW.argtypes = [C.c_void_p, C.c_void_p]

NONANTIALIASED_QUALITY = 3


class _SIZE(C.Structure):
    _fields_ = [("cx", C.c_long), ("cy", C.c_long)]


class Glyphs:
    def __init__(self, w, h, cov, base, cap, cx=None):
        self.w, self.h, self.cov, self.base, self.cap = w, h, cov, base, cap
        self.cx = w / 2 if cx is None else cx  # horizontal centre of the text's advance box

    def ink(self, t=0.02):
        """Bounding box (x0, y0, x1, y1) of coverage >= t, or None."""
        xs = [i % self.w for i, c in enumerate(self.cov) if c >= t]
        ys = [i // self.w for i, c in enumerate(self.cov) if c >= t]
        return (min(xs), min(ys), max(xs) + 1, max(ys) + 1) if xs else None


def _raw(text, face, px, weight, italic, width, spacing):
    """Draw text at 1:1 with GDI, non-antialiased. Returns (w, h, bits 0/1, ascent, cap_top)."""
    dc = _g.CreateCompatibleDC(None)
    font = _g.CreateFontW(-px, width, 0, 0, weight, 1 if italic else 0, 0, 0, 1, 0, 0,
                          NONANTIALIASED_QUALITY, 0, face)
    old = _g.SelectObject(dc, font)
    try:
        buf = C.create_unicode_buffer(64)
        _g.GetTextFaceW(dc, 64, buf)
        if buf.value.lower() != face.lower():
            raise ValueError(f"font {face!r} not installed (GDI chose {buf.value!r})")
        tm = (C.c_long * 15)()
        _g.GetTextMetricsW(dc, tm)
        ascent = tm[1]
        _g.SetTextCharacterExtra(dc, spacing)
        sz = _SIZE()
        _g.GetTextExtentPoint32W(dc, text, len(text), C.byref(sz))
        pad = px // 2 + 2  # italic overhang and negative side bearings
        w, h = sz.cx + 2 * pad, sz.cy + 2
        bmi = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = C.c_void_p()
        hb = _g.CreateDIBSection(dc, bmi, 0, C.byref(bits), None, 0)
        ob = _g.SelectObject(dc, hb)
        C.memset(bits, 0xFF, w * h * 4)
        _g.SetBkMode(dc, 1)
        _g.SetTextColor(dc, 0)
        _g.TextOutW(dc, pad, 0, text, len(text))
        _g.GdiFlush()
        raw = C.string_at(bits, w * h * 4)
        _g.SelectObject(dc, ob)
        _g.DeleteObject(hb)
        out = [1 if raw[4 * i] < 128 else 0 for i in range(w * h)]
    finally:
        _g.SelectObject(dc, old)
        _g.DeleteObject(font)
        _g.DeleteDC(dc)
    return w, h, out, ascent


_cap_cache = {}


def _cap_top(face, px, weight, ss):
    k = (face, px, weight, ss)
    if k not in _cap_cache:
        w, h, bits, _ = _raw("H", face, px * ss, weight, False, 0, 0)
        _cap_cache[k] = next((i // w for i, b in enumerate(bits) if b), 0) / ss
    return _cap_cache[k]


def render(text, face, px, weight=400, italic=False, ss=1, width=0, spacing=0, angle=0.0):
    w, h, bits, ascent = _raw(text, face, px * ss, weight, italic, width * ss, spacing * ss)
    cap = _cap_top(face, px, weight, ss)
    if ss > 1:  # box-filter down
        W, H = -(-w // ss), -(-h // ss)
        cov = [0.0] * (W * H)
        n = ss * ss
        for y in range(h):
            row = y * w
            o = (y // ss) * W
            for x in range(w):
                if bits[row + x]:
                    cov[o + x // ss] += 1.0 / n
        g = Glyphs(W, H, cov, ascent / ss, cap, w / 2 / ss)
    else:
        g = Glyphs(w, h, [float(b) for b in bits], float(ascent), cap)
    if angle:
        g = rotate(g, angle)
    return g


def rotate(g, angle):
    """Rotate a coverage mask counter-clockwise about its baseline centre (bilinear)."""
    cx, cy = g.cx, (g.cap + g.base) / 2
    half = (g.base - g.cap) / 2
    if angle % 90 == 0:  # exact pixel transpose, no resampling (keeps crisp small fonts crisp)
        q = int(angle // 90) % 4
        W, H = (g.w, g.h) if q % 2 == 0 else (g.h, g.w)
        cov = [0.0] * (W * H)
        for y in range(g.h):
            for x in range(g.w):
                X, Y = ((x, y), (y, g.w - 1 - x), (g.w - 1 - x, g.h - 1 - y), (g.h - 1 - y, x))[q]
                cov[Y * W + X] = g.cov[y * g.w + x]
        ncx, ncy = ((cx, cy), (cy, g.w - cx), (g.w - cx, g.h - cy), (g.h - cy, cx))[q]
        return Glyphs(W, H, cov, ncy + half, ncy - half, ncx)
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    corners = [(x - cx, y - cy) for x in (0, g.w) for y in (0, g.h)]
    rx = [ca * x + sa * y for x, y in corners]
    ry = [-sa * x + ca * y for x, y in corners]
    x0, y0 = math.floor(min(rx)), math.floor(min(ry))
    W, H = math.ceil(max(rx)) - x0, math.ceil(max(ry)) - y0
    cov = [0.0] * (W * H)

    def at(x, y):
        if 0 <= x < g.w and 0 <= y < g.h:
            return g.cov[y * g.w + x]
        return 0.0
    for Y in range(H):
        for X in range(W):
            u, v = X + x0 + 0.5, Y + y0 + 0.5
            sx = ca * u - sa * v + cx - 0.5
            sy = sa * u + ca * v + cy - 0.5
            ix, iy = math.floor(sx), math.floor(sy)
            fx, fy = sx - ix, sy - iy
            cov[Y * W + X] = (at(ix, iy) * (1 - fx) * (1 - fy) + at(ix + 1, iy) * fx * (1 - fy)
                              + at(ix, iy + 1) * (1 - fx) * fy + at(ix + 1, iy + 1) * fx * fy)
    # keep the vertical-centre reference: cap/base map to the rotated centre line
    mid = -y0
    return Glyphs(W, H, cov, mid + half, mid - half, -x0)
