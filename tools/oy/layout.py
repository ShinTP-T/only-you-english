"""Dialog layout of the English edition: changes the generic widening (tools/exe/dlgfit.py) can't make.

Item numbers and positions: OnlyYou.exe 1.0.0.0 dialog templates (dialog units). Checked with an off-screen gallery of
all 65 dialogs. The money formatter already writes the yen sign, so the unit labels after such values are hidden; the
wage boxes are plain numbers and get the sign in front."""
import copy

LEFT, CENTER, RIGHT = 0, 1, 2
WS_VISIBLE = 0x10000000
YEN = "¥"

# {dialog: {item: {attribute: value}}}; "align" sets the static's text alignment
GEOMETRY = {
    "D134": {5: {"x": 247, "cx": 25}, 10: {"x": 247, "cx": 25}},                    # Build
    "D135": {5: {"cx": 23}, 10: {"cx": 23}},
    "D137": {24: {"x": 111, "cx": 36}},                                             # Remove
    "D133": {31: {"x": 203, "cx": 7}, 27: {"x": 176}, 28: {"x": 191}, 29: {"x": 212}, 30: {"x": 227},
             32: {"x": 239, "cx": 18, "title": "min"}, 50: {"x": 176, "y": 38}, 51: {"x": 191, "y": 38},
             52: {"x": 203, "y": 40, "title": "min"}, 53: {"x": 154, "y": 55, "cx": 112, "cy": 9},
             0: {"cx": 77}, 15: {"x": 133, "cx": 73}, 13: {"x": 209, "cx": 60}, 14: {"x": 212, "cx": 54}},
    "D139": {4: {"align": RIGHT}},
    "D141": {5: {"cx": 36}},
    "D143": {0: {"x": 36, "align": LEFT}, 1: {"x": 11, "cx": 25}, 55: {"cx": 30}},           # Month 3
    "D175": {2: {"x": 35, "align": LEFT}, 3: {"x": 10, "cx": 25}, 57: {"cx": 30}},
    "D149": {24: {"x": 196}, 25: {"x": 208, "cx": 12, "title": "mo"}, 1: {"x": 11, "cx": 82}, 11: {"x": 205, "cx": 13}},
    "D150": {23: {"x": 199}, 24: {"title": "mo"}, 32: {"x": 11, "cx": 82}},
    "D151": {1: {"x": 11, "cx": 82}},
    "D152": {19: {"x": 11, "cx": 82}},
    "D153": {1: {"x": 122, "cx": 90}, 16: {"x": 150}, 11: {"x": 88, "cx": 28, "align": RIGHT, "title": "Filthy"},
             15: {"x": 89, "cx": 28, "align": RIGHT, "title": "Filthy"}, 18: {"title": "min"}},
    # Status panel: the template's sample values show until the club opens
    "D154": {5: {"cx": 95}},
    "D155": {3: {"title": ""}, 8: {"cx": 74, "title": ""}, 9: {"cx": 46, "title": ""}, 10: {"cx": 59, "title": ""}},
    "D170": {2: {"x": 58, "cx": 12, "align": RIGHT}, 3: {"x": 70, "cx": 4}, 4: {"x": 74, "cx": 10, "align": LEFT},
             5: {"x": 84, "cx": 1, "title": ""}, 6: {"x": 87, "cx": 48}, 7: {"x": 138, "cx": 60}},      # 4/3 Wednesday
    "D171": {31: {"x": 195, "cx": 79}, 32: {"x": 195, "cx": 36}, 34: {"x": 195, "cx": 36},
             33: {"x": 231, "cx": 43}, 35: {"x": 231, "cx": 43}},
    "D173": {1: {"cx": 75, "align": LEFT}, 6: {"x": 62, "cx": 78}},
    "D178": {n: {"cy": 8} for n in (46, 49, 52, 55, 58, 61, 64)},
    "D179": {n: {"cy": 8} for n in (46, 49, 52, 55, 58, 61, 64, 67)},
    "D182": {10: {"cx": 36}, 32: {"cx": 35}},
    "D183": {10: {"cx": 36}, 32: {"cx": 35}},
    "D192": {11: {"cx": 51}},
    "D211": {18: {"x": 14, "cx": 84}},
}
HIDDEN_UNITS = {  # after money, or blank
    "D151": (12,), "D152": (9,), "D155": (12, 13, 14), "D170": (13,), "D171": (13, 14, 15, 16),
    "D173": (2, 10, 18, 19, 20), "D211": (9,)}
PLAIN_COSTS = {"D192": range(16, 23), "D174": (17,)}
YEN_BEFORE = {"D149": (16, 14, 13), "D150": (5, 3, 2)}      # sign, wage box, label
NEW_LABELS = {"D133": ((31, 154, 28, "Every"), (31, 154, 40, "For")),   # shows: 'Every [h] h [min] min / For [min] min'
              "D153": ((17, 112, 135, "Every"),)}                       # copied static, x, y, text
TITLES = {"D162": "Only You", "D172": "Only You", "D191": "Only You"}   # event pictures had empty title bars


def align(it, how):
    it.style = it.style & ~0x1F | how


def dialog(d, ident, log):
    items = d.items
    for n, geo in GEOMETRY.get(ident, {}).items():
        for k, v in geo.items():
            if k == "align":
                align(items[n], v)
            else:
                setattr(items[n], k, v)
    for n in HIDDEN_UNITS.get(ident, ()):
        assert items[n].title.strip() in ("", YEN, YEN + "10k"), (ident, n, items[n].title)
        items[n].style &= ~WS_VISIBLE
        items[n].title = ""
    if ident in PLAIN_COSTS:                                # fixed texts '1,500,000'
        for n in PLAIN_COSTS[ident]:
            items[n].title = YEN + items[n].title.lstrip("$")
    if ident in YEN_BEFORE:
        sign, box, label = (items[n] for n in YEN_BEFORE[ident])
        assert sign.title == YEN, (ident, sign.title)
        align(sign, RIGHT)
        sign.x, sign.y, sign.cx = box.x - 9, box.y + 2, 8
        label.cx = min(label.cx, sign.x - label.x)
    if ident in ("D209", "D228"):                           # costume prices: plain text, 'set ¥50,000'
        for n in (7, 10, 13):
            value, sign = items[n], items[n + 1]
            assert sign.title == YEN, (ident, sign.title)
            align(value, LEFT)
            align(sign, RIGHT)
            sign.x, sign.y, sign.cx, value.x = value.x, value.y, 7, value.x + 7
    for n, x, y, title in NEW_LABELS.get(ident, ()):
        new = copy.copy(items[n])
        new.title, new.x, new.y, new.cx = title, x, y, 21
        align(new, LEFT)
        items.append(new)
    if ident in TITLES:
        d.title = d.title or TITLES[ident]
    if any(ident in t for t in (GEOMETRY, HIDDEN_UNITS, YEN_BEFORE, NEW_LABELS, TITLES)) or ident in ("D209", "D228"):
        log.append(f"{ident}: layout adjusted")
