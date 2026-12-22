"""Engine patches for OnlyYou.exe 1.0.0.0 (addresses are for that file only). Each patch checks the bytes it replaces.
p: tools/exe/pepatch.PE; log: list of one-line notes for the build report."""
import struct

import game

BASE = 0x400000


def swap(p, va, old, new, what):
    o = p.off(va - BASE)
    old, new = bytes.fromhex(old), bytes.fromhex(new)
    got = bytes(p.b[o:o + len(old)])
    if got != old or len(new) != len(old):
        raise SystemExit(f"{what}: unexpected bytes at {va:X}: {got.hex()}")
    p.b[o:o + len(new)] = new


def no_cd(p, log):
    """CD check (0x413880): looks for Option\\CD-ROM and a file on the disc, else 'insert the disc'. Setup installs all
    data, so go straight to the success exit at 0x413A17 with result 1; it destroys the three CStrings alive here."""
    jmp = 0x413A17 - (0x41394E + 15)
    swap(p, 0x41394E, "8d8da8feffffe897ebfeff85c07550", "c78594feffff01000000e9" + struct.pack("<i", jmp).hex(), "disc check")
    log.append("disc check skipped (all data is installed)")


def key_disk(p, log):
    """The publisher's 'Key-Disk' copy check. At start-up (0x40E1A7) the game computes a number, stores it at 0x503310
    and compares it with a random seed (0x50C4C0) + 0x12D687; 11 more places all over the game compare it again and quit
    without a word. Store the right number instead of calling the check, and every comparison holds."""
    new = "a1c0c45000" "0587d61200" + "eb0d" + "cc" * 13          # mov eax,[seed]; add eax,0x12D687; jmp 0x40E1C0
    swap(p, 0x40E1A7, "8b15c0c4500052686506000068610200 00e85361000083c40c".replace(" ", ""), new, "Key-Disk check")
    log.append("Key-Disk check answered")


def asm(va, parts):
    """Tiny assembler: parts are bytes, ('label', name) or (opcode_byte, name) for a short jump/jcc to a label,
    or ('call', target_va)."""
    def size(x):
        return 0 if x[0] == "label" else 5 if x[0] == "call" else 2
    pos, labels = 0, {}
    for x in parts:
        if isinstance(x, bytes):
            pos += len(x)
        else:
            if x[0] == "label":
                labels[x[1]] = pos
            pos += size(x)
    out = bytearray()
    for x in parts:
        if isinstance(x, bytes):
            out += x
        elif x[0] == "label":
            continue
        elif x[0] == "call":
            out += b"\xe8" + struct.pack("<i", x[1] - (va + len(out) + 5))
        else:
            rel = labels[x[1]] - (len(out) + 2)
            assert -128 <= rel <= 127, x
            out += bytes([x[0]]) + struct.pack("<b", rel)
    return bytes(out)


def jump(p, at, old, code, what):
    """Replace the bytes at `at` with a jump to new code; code(va) -> bytes. Rest of the old bytes: nop."""
    va = p.alloc_code(code)
    swap(p, at, old, (b"\xe9" + struct.pack("<i", va - (at + 5))).ljust(len(bytes.fromhex(old)), b"\x90").hex(), what)


def back(va, code, target):
    return code + b"\xe9" + struct.pack("<i", target - (va + len(code) + 5))


def keep_case(p, log):
    """The script line reader (0x422DA3) lower-cases every line (CString::MakeLower) so that keywords match. New version:
    a line that is one quoted text loses its quotes and keeps its case; otherwise only text outside quotes is lowered."""
    at = 0x422E47
    o = p.off(at - BASE)
    old = struct.unpack_from("<i", p.b, o + 1)[0] + at + 5
    assert p.b[o] == 0xE8 and old == 0x4C0016, "lowercase: unexpected call"
    h = bytes.fromhex
    JE, JNE, JB, JBE, JA, JMP = 0x74, 0x75, 0x72, 0x76, 0x77, 0xEB

    def cave(va):
        return asm(va, [
            h("56"), h("8bf1"), ("call", 0x4BFB5D), h("8b36"),        # push esi; esi=this; CopyBeforeWrite; esi=data
            h("803e22"), (JNE, "low"),                                # first char '"'?
            h("8bc6"), ("label", "f"), h("803800"), (JE, "fe"), h("40"), (JMP, "f"),
            ("label", "fe"), h("48"), h("3bc6"), (JBE, "low"),        # eax = last char, len >= 2
            h("803822"), (JNE, "low"),
            h("c60000"),                                              # drop closing quote
            h("8bd6"), ("label", "m"), h("8a4201"), h("8802"), h("42"), h("84c0"), (JNE, "m"),  # shift left 1
            h("836ef802"), h("5e"), h("c3"),                          # nDataLength -= 2
            ("label", "low"), h("33d2"),
            ("label", "l"), h("8a06"), h("84c0"), (JE, "done"),
            h("3c22"), (JNE, "n1"), h("80f201"), (JMP, "next"),
            ("label", "n1"), h("3c81"), (JB, "n2"), h("807e0100"), (JE, "next"), h("46"), (JMP, "next"),
            ("label", "n2"), h("84d2"), (JNE, "next"),
            h("3c41"), (JB, "next"), h("3c5a"), (JA, "next"), h("0c20"), h("8806"),
            ("label", "next"), h("46"), (JMP, "l"),
            ("label", "done"), h("5e"), h("c3"),
        ])
    va = p.alloc_code(cave)
    struct.pack_into("<i", p.b, o + 1, va - (at + 5))
    log.append("script reader: keeps quoted text's case")


def outline_font(p, log):
    """Outlined text asks for a Shift-JIS font without a name (its two face buffers are never filled). Ask for Arial."""
    face = struct.pack("<I", BASE + p.alloc(b"Arial\0"))
    for at, old in ((0x473CB9, "68f8c85000"), (0x473F14, "68fcc85000")):
        swap(p, at, old, "68" + face.hex(), "outline font")
        swap(p, at + 13, "6880000000", "6800000000", "outline font charset")
    log.append("outline font: Arial")


def morning_check(p, log):
    """0x450ACF decides if the club may open; it compares the age of three installations (this+0x1C4/1C8/1CC) without
    checking that they exist (the same code crashed Bistro 2 when one was missing). Missing: answer 'may not open'."""
    h = bytes.fromhex

    def cave(va):
        c = asm(va, [(0xEB, "chk"), ("label", "bad"), h("32c0c3"), ("label", "chk"),
                     h("8b81c401000085c0"), (0x74, "bad"), h("8b81c801000085c0"), (0x74, "bad"),
                     h("8b81cc01000085c0"), (0x74, "bad"), h("558bec6aff")])
        return back(va, c, 0x450AD4)
    jump(p, 0x450ACF, "558bec6aff", cave, "morning check")
    log.append("morning check: no crash when an installation is missing")


def floating_frame(p, log):
    """Status panel frame (MFC CMiniDockFrameWnd::Create, 0x4CA85F): without WS_SYSMENU Windows draws no close button,
    which would lose the panel for good. Then there is no system menu to edit: skip both blocks that do."""
    for at in (0x4CA868, 0x4CA87F):
        lo = "3b" if at == 0x4CA868 else "33"
        swap(p, at, f"b800{lo}c880", f"b800{lo}c080", "floating frame style")
    swap(p, 0x4CA8CE, "ff156c464e00", "83c408eb3f90", "floating frame menu")      # drop 2 args, go to 0x4CA912
    swap(p, 0x4CA92D, "741f", "eb1f", "floating frame 'Hide'")
    log.append("status panel: no close button")


def panel_title(p, log):
    """The panel's caption is empty. After it is floated, 0x47DC87 stores its frame (eax); set the frame's title and the
    dock bar's (MFC copies that one to the frame on later updates)."""
    imp = {i.name: struct.pack("<I", i.address) for e in p.pe.DIRECTORY_ENTRY_IMPORT for i in e.imports if i.name}
    h, title = bytes.fromhex, struct.pack("<I", BASE + p.alloc(b"Status\0"))

    def cave(va):
        c = h("8945d4") + b"\x68" + title + h("ff701c") + b"\xff\x15" + imp[b"SetWindowTextA"]     # frame
        c += h("8b45c4ffb0d8000000") + b"\xff\x15" + imp[b"GetParent"]                           # bar = this+0xBC
        c += b"\x68" + title + h("50") + b"\xff\x15" + imp[b"SetWindowTextA"] + h("6a00")
        return back(va, c, 0x47DC8C)
    jump(p, 0x47DC87, "8945d46a00", cave, "panel title")
    log.append("status panel title: Status")


def title_separator(p, log):
    """Main window title: 'app name' + ' ' + 'file' -> ' - '."""
    swap(p, 0x47DDB0, "681c4f5000", "68" + struct.pack("<I", BASE + p.alloc(b" - \0")).hex(), "title separator")
    log.append("window title: name - file")


def empty_reservations(p, log):
    """Rows without a reservation grey out their unit labels (EnableWindow); hide them (ShowWindow) instead."""
    for at in (0x430508, 0x433AB7, 0x485B85):
        swap(p, at, "e8" + struct.pack("<i", 0x4BF288 - (at + 5)).hex(), "e8" + struct.pack("<i", 0x4BF246 - (at + 5)).hex(),
             "empty reservations")
    log.append("reservations: empty rows hide their labels")


def chart_legend(p, log):
    """Guest charts: the legend starts 65 pixels from the right edge, too narrow for English. Make it 115."""
    swap(p, 0x40B0A7, "83ea41", "83ea73", "chart legend")
    log.append("charts: wider legend")


def second_start(p, log):
    """Started again while it runs, the game looks for its own window and brings it to the front. The original treats
    every window's private data as a pointer (0x411BE8, called by EnumWindows), which crashes today. Compare the window's
    class and title instead."""
    imp = {i.name: struct.pack("<I", i.address) for e in p.pe.DIRECTORY_ENTRY_IMPORT for i in e.imports if i.name}
    h, name = bytes.fromhex, game.APP_NAME.encode("ascii")[:8]
    ask = h("6a5a8d45a050ff7508ff15")                              # f(hwnd, buffer at ebp-0x60, 90)

    def cave(va):
        return asm(va, [
            h("558bec83ec60"),
            ask, imp[b"GetClassNameA"], h("817da0") + b"Afx:", (0x75, "no"),
            ask, imp[b"GetWindowTextA"], h("817da0") + name[:4], (0x75, "no"), h("817da4") + name[4:], (0x75, "no"),
            h("8b45088b4d0c890133c0"), (0xEB, "end"),                 # found: *result = hwnd, stop
            ("label", "no"), h("b801000000"), ("label", "end"), h("c9c20800")])
    jump(p, 0x411BE8, "558bec516aeb", cave, "second start")
    log.append("second start: shows the running game instead of crashing")


def club_name_spaces(p, log):
    """New Club refuses names with any of the characters in this list. Take the space out (it becomes a second '?')."""
    swap(p, 0x5037DC, "7c3a223f2023", "7c3a223f3f23", "club name spaces")
    log.append("club name: spaces allowed")


def costume_prices(p, log):
    """Costume pages: six prices are set with SetDlgItemInt (0x4BF00A). Show them with thousands commas: format with the
    game's money function (0x4238EF) and leave out its first character, as the pages have their own yen sign. The page
    classes copy the shown text into strings (DDX_Text), which nothing reads."""
    imp = {i.name: struct.pack("<I", i.address) for e in p.pe.DIRECTORY_ENTRY_IMPORT for i in e.imports if i.name}
    h = bytes.fromhex
    new = p.alloc_code(lambda va: asm(va, [                      # thiscall f(control id, value, signed)
        h("558bec83ec08894df8"), h("6a00ff750c8d4dfc51"), ("call", 0x4238EF), h("83c40c"),
        h("8b45fc4050ff75088b4df8ff711cff15"), imp[b"SetDlgItemTextA"], h("8d4dfc"), ("call", 0x4BFBB4), h("c9c20c00")]))
    for at in (0x434A87, 0x434AA0, 0x434AB9, 0x435489, 0x4354A2, 0x4354BB):
        swap(p, at, "e8" + struct.pack("<i", 0x4BF00A - (at + 5)).hex(), "e8" + struct.pack("<i", new - (at + 5)).hex(),
             "costume prices")
    log.append("costume prices: thousands commas")


ALL = (no_cd, key_disk, keep_case, outline_font, morning_check, floating_frame, panel_title, title_separator,
       empty_reservations, chart_legend, second_start, club_name_spaces, costume_prices)
