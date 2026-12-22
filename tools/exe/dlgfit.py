"""Widen dialog static labels whose English text is wider than the control, using free space only.

English is often wider than the Japanese it replaces (e.g. a 1-character unit label in an 8-dlu box). For each static
text control that is too narrow, grow it into empty space (right for left/centre aligned text, left for right
aligned text), never overlapping another control and staying inside its group box and the dialog. Text is measured
with GDI in the dialog font (Microsoft Sans Serif 7 = 6x12 px dialog base units).
"""
import ctypes as C
import math
import re

STATIC, BUTTON = 0x82, 0x80
SS_TYPEMASK, SS_CENTER, SS_RIGHT = 0x1F, 0x1, 0x2
BS_TYPEMASK, BS_GROUPBOX = 0xF, 0x7
BASE_X = 6  # px per 4 horizontal dlu (dialog base unit); set_font() recomputes it
FONT = ("Microsoft Sans Serif", 7)

g, u = C.windll.gdi32, C.windll.user32
g.CreateFontW.restype = C.c_void_p
g.CreateFontW.argtypes = [C.c_int] * 5 + [C.c_uint] * 8 + [C.c_wchar_p]
u.GetDC.restype = C.c_void_p
g.SelectObject.restype = C.c_void_p
g.SelectObject.argtypes = [C.c_void_p, C.c_void_p]
g.GetTextExtentPoint32W.argtypes = [C.c_void_p, C.c_wchar_p, C.c_int, C.c_void_p]


class _SIZE(C.Structure):
    _fields_ = [("cx", C.c_long), ("cy", C.c_long)]


_dc = None


def set_font(face: str, pt: int):
    """Measure in this dialog font; BASE_X = the dialog base unit Windows derives from it (GdiGetCharDimensions:
    average width of A-Z a-z, rounded) at 96 dpi."""
    global FONT, _dc, BASE_X
    FONT, _dc = (face, pt), None
    alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    BASE_X = (text_px(alpha) // 26 + 1) // 2
    return BASE_X


def text_px(text: str) -> int:
    global _dc
    if _dc is None:
        _dc = u.GetDC(None)
        g.SelectObject(_dc, g.CreateFontW(-round(FONT[1] * 96 / 72), 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 0, 0, FONT[0]))
    t = text.replace("&&", "\0").replace("&", "").replace("\0", "&")
    s = _SIZE()
    g.GetTextExtentPoint32W(_dc, t, len(t), C.byref(s))
    return s.cx


def _is_group(it):
    return it.cls == BUTTON and (it.style & BS_TYPEMASK) == BS_GROUPBOX


# Hand-measured geometry changes (dlu) for controls the generic pass does not handle (buttons/radios):
# found in game screenshots, applied after the generic widening.
OVERRIDES = {}  # per-game geometry fixes: {"D<id>": {item_index | "dialog": {attr: value}}}


EXTRA = 0  # dlu added to every measured label (tab pages: Windows draws them in a slightly wider font)
UNITS = {"yen", "days", "weeks", "ppl", "%", "cases", "years", "months"}
UNIT_GAP = 3  # dlu between a value and its unit (Japanese units sat flush against the number)


def _span(d, it):
    """Free horizontal span (lo, hi) around control it: inside its group box, between row neighbours."""
    lo, hi = 2, d.cx - 2
    for o in d.items:
        if o is it:
            continue
        if _is_group(o):
            if o.x <= it.x and it.x + it.cx <= o.x + o.cx and o.y <= it.y and it.y + it.cy <= o.y + o.cy:
                lo, hi = max(lo, o.x + 2), min(hi, o.x + o.cx - 2)
            continue
        if o.y < it.y + it.cy and it.y < o.y + o.cy:
            if o.x >= it.x + it.cx:
                hi = min(hi, o.x - 1)
            elif o.x + o.cx <= it.x:
                lo = max(lo, o.x + o.cx + 1)
    return lo, hi


def space_units(d, ident=""):
    """Move unit labels (yen, days...) right so they don't touch the value to their left; widen to fit."""
    log = []
    for u_ in d.items:
        if u_.cls != STATIC or not isinstance(u_.title, str) or u_.title.strip() not in UNITS:
            continue
        vals = [v for v in d.items if v is not u_ and v.cls == STATIC and abs(v.y - u_.y) <= 2 and v.x < u_.x
                and -2 <= u_.x - (v.x + v.cx) < UNIT_GAP]
        if not vals:
            continue
        v = max(vals, key=lambda o: o.x + o.cx)
        need_x = v.x + v.cx + UNIT_GAP
        need_cx = max(u_.cx, math.ceil((text_px(u_.title) + 1) * 4 / BASE_X))
        _, hi = _span(d, u_)
        new_x = min(need_x, hi - need_cx) if hi - need_cx > u_.x else u_.x
        if new_x > u_.x or need_cx > u_.cx:
            u_.cx = min(need_cx, hi - new_x)
            log.append(f"{ident} unit '{u_.title}' moved {new_x - u_.x} dlu")
            u_.x = new_x
    return log


# Wildlife lists: rows were space-padded printf columns for a fixed-width font. The build formats them with
# tabs and sends LB_SETTABSTOPS with these stops (dlu of the list font, = dialog font); the column header
# static is rebuilt with spaces so its labels start at the same columns. Widest species name: 136 px.
FOUND_TABS = (100, 130)            # Wildlife Found (D10523): Name | Found | Status
LIST_TABS = (100, 124, 160, 200)   # Wildlife List (D10140): Name | Count | Prev. count | Found | Last seen
SURVEY_TABS = (198,)               # Survey Results (D10519): Opinion | Count (header "Count" at x 205, list at x 5)
TAB_LISTS = {}  # {"D<id>": (listbox item, header item, header labels, stops)}


def tab_header(labels, stops):
    sp = text_px(" ")
    out = labels[0]
    for label, stop in zip(labels[1:], stops):
        n = max(1, round((stop * BASE_X / 4 - text_px(out)) / sp))
        out += " " * n + label
    return out


PLACEHOLDER = re.compile(r"[x\-]{1,3}(?:,[x\-]{3})+( \w+)?")


def run_time_text(title):
    """Widest text the game writes into a value placeholder such as 'xxx,xxx,xxx yen'. The Japanese placeholders were
    sized for compact amounts (3000oku-en); English amounts are exact, up to 12 digits ('999,999,999,999 yen').
    Right-aligned statics word-wrap, so a too-narrow box silently drops the unit onto a hidden second line
    (text wider than its box is cut off without a warning)."""
    m = PLACEHOLDER.fullmatch(title)
    if m:
        return "999,999,999,999" + (m.group(1) or "")
    return title


def widen(d, ident="") -> list:
    """Mutates dialog d; returns log lines (and 'still too narrow' notes)."""
    log = []
    for it in d.items:
        if it.cls != STATIC or not isinstance(it.title, str) or not it.title or "\n" in it.title:
            continue
        if it.cy >= 16:  # multi-line, word-wrapped
            continue
        if (it.style & SS_TYPEMASK) not in (0, SS_CENTER, SS_RIGHT):  # icons, frames, simple, etc.
            continue
        need = math.ceil((text_px(run_time_text(it.title)) + 1) * 4 / BASE_X) + EXTRA
        if need <= it.cx:
            continue
        right_aligned = (it.style & SS_TYPEMASK) == SS_RIGHT
        lo, hi = 2, d.cx - 2  # allowed horizontal span
        for o in d.items:
            if o is it:
                continue
            if _is_group(o):
                inside = o.x <= it.x and it.x + it.cx <= o.x + o.cx and o.y <= it.y and it.y + it.cy <= o.y + o.cy
                if inside:
                    lo, hi = max(lo, o.x + 2), min(hi, o.x + o.cx - 2)
                continue
            if o.y < it.y + it.cy and it.y < o.y + o.cy:  # same row band
                if o.x >= it.x + it.cx:
                    hi = min(hi, o.x - 1)
                elif o.x + o.cx <= it.x:
                    lo = max(lo, o.x + o.cx + 1)
        if right_aligned:
            new_x = max(lo, it.x + it.cx - need)
            gained = it.x - new_x
            it.cx += gained
            it.x = new_x
        else:
            new_cx = min(need, hi - it.x)
            gained = max(0, new_cx - it.cx)
            it.cx = max(it.cx, new_cx)
            if it.cx < need and (it.style & SS_TYPEMASK) == 0:
                # still short: a left-aligned box may also grow left into free space (value boxes next to a
                # group-box edge); its text then starts a little further left
                shift = min(need - it.cx, it.x - lo)
                if shift > 0:
                    it.x -= shift
                    it.cx += shift
                    gained += shift
        if gained > 0:
            log.append(f"{ident} widened '{it.title}' by {gained} dlu")
        if it.cx < need:
            log.append(f"{ident} still too narrow: '{it.title}' needs {need} dlu, has {it.cx}")
    if ident in TAB_LISTS:
        lb, hd, labels, stops = TAB_LISTS[ident]
        d.items[lb].style |= 0x80  # LBS_USETABSTOPS
        d.items[hd].title = tab_header(labels, stops)
    for n, geo in OVERRIDES.get(ident, {}).items():
        for k, v in geo.items():
            setattr(d if n == "dialog" else d.items[n], k, v)
        log.append(f"{ident}.{n}: override {geo}")
    log += space_units(d, ident)
    return log
