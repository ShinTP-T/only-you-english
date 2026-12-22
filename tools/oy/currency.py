"""Money in the English Only You reads '¥1,234' / '-¥1,234'. Same method as our Bistro 1 and 2 editions.

The game is ANSI, and English must work under every Windows code page, so the yen sign never travels as a code-page byte:
  * dialog and menu resources are UTF-16 and hold the sign itself;
  * all other text (scripts, string table, .data, the money formatter) carries the marker byte 0x7F (YEN_MARK), which
    survives sprintf, FormatMessage, the script reader and every code page;
  * the places where ANSI text enters a window are hooked: text with the marker is converted to UTF-16, the marker
    becomes U+00A5 and the W function is called. Other text goes to the original A function.

OnlyYou.exe 1.0.0.0 (checked by disassembly):
  FMT_MONEY   cdecl CString* (CString* ret, int value, int): used GetCurrencyFormatA with the user's locale.
  ANSI doors  SITES are the only references to these imports. CWnd::ExecuteDlgInit loads SendDlgItemMessageA into edi
              first (DLGINIT_LOAD), so there the loaded slot is replaced.
  Loan (D173) shows the credit limit divided by 10,000; the division is removed. The amounts in its list are fixed text
              (RT_DLGINIT 173); the code reads only the selected row.
"""
import struct

import pepatch

YEN = "¥"
YEN_MARK = "\x7f"
BASE = pepatch.BASE

FMT_MONEY = 0x4238EF
CSTRING_FROM_SZ = 0x4BFC22          # CString::CString(LPCSTR), thiscall, ret 4
CREDIT_CDQ, CREDIT_IDIV = 0x48D8AD, 0x48D8B3
DLGINIT_LOAD = 0x4BE7AE             # mov edi, [SendDlgItemMessageA]
SITES = {  # call [IAT] sites: A import, W name, number of stack args, index of the string arg, message filter
    0x4BF051: ("SetDlgItemTextA", "SetDlgItemTextW", 3, 2, None),
    0x4BF145: ("SetWindowTextA", "SetWindowTextW", 2, 1, None),
    0x4C65BC: ("SetWindowTextA", "SetWindowTextW", 2, 1, None),
    DLGINIT_LOAD: ("SendDlgItemMessageA", "SendDlgItemMessageW", 5, 4, (0x143, 0x180)),  # CB_/LB_ADDSTRING
}
MAX_LEN = 1998                      # longer strings pass through unconverted (stack buffer stays < 4 KB)
LOAN_AMOUNTS = [f"{YEN_MARK}{n * 1000000:,}" for n in range(1, 11)]


# ------------------------------------------------------------------ translation text
def encode_text(uid, en):
    """English text as the game stores it: the yen sign stays in dialogs and menus, elsewhere it is the marker."""
    if YEN_MARK in en or not en.replace(YEN, "").isascii():
        raise ValueError(f"{uid}: not plain ASCII + yen sign: {en!r}")
    return en if uid.startswith(("dlg:", "menu:")) else en.replace(YEN, YEN_MARK)


# ------------------------------------------------------------------ EXE code
def _asm_fmt(va):
    """cdecl CString* fmt(CString* ret, int v, int): '-'? YEN_MARK digits with ',' every 3."""
    h = bytes.fromhex
    c = bytearray()
    c += h("55 8BEC 83EC20 53 57 56")                 # push ebp; mov ebp,esp; sub esp,32; push ebx/edi/esi
    c += h("8B450C 8D7DFF C60700 8BD8")                # eax=v; edi=ebp-1; [edi]=0; ebx=v
    c += h("85C0 7D02 F7D8")                           # test; jge +2; neg eax
    c += h("33C9 BE0A000000")                          # ecx=0 (digits in group); esi=10
    loop = len(c)
    c += h("83F903 7506 4F C6072C 33C9")               # cmp ecx,3; jne +6; dec edi; mov [edi],','; xor ecx,ecx
    c += h("33D2 F7F6 80C230 4F 8817 41 85C0")         # xor edx; div esi; add dl,'0'; dec edi; [edi]=dl; inc ecx; test
    c += b"\x75" + bytes([(loop - (len(c) + 2)) & 0xFF])  # jnz loop
    c += h("4F C6077F")                                # dec edi; [edi]=0x7F
    c += h("85DB 7D04 4F C6072D")                      # test ebx; jge +4; dec edi; [edi]='-'
    c += h("57 8B4D08")                                # push edi; ecx=ret
    c += b"\xE8" + struct.pack("<i", CSTRING_FROM_SZ - (va + len(c) + 5))
    c += h("8B4508 5E 5F 5B 8BE5 5D C3")               # eax=ret; pop; leave; ret
    return bytes(c)


class Code:
    def __init__(self, va):
        self.va, self.b, self.fix = va, bytearray(), []

    def here(self):
        return self.va + len(self.b)

    def raw(self, hx):
        self.b += bytes.fromhex(hx)

    def imm(self, v):
        self.b += struct.pack("<I", v & 0xFFFFFFFF)

    def rel(self, op, target):                      # target: int VA or label name (fixed later)
        self.raw(op)
        self.fix.append((len(self.b), target))
        self.b += b"\0\0\0\0"

    def done(self, labels):
        for at, t in self.fix:
            t = labels[t] if isinstance(t, str) else t
            struct.pack_into("<i", self.b, at, t - (self.va + at + 4))
        return bytes(self.b)


def patch_exe(p, log):
    """build.py hook (after resources are rewritten): formatter, ANSI doors, Loan credit limit and combo."""
    h = bytes.fromhex
    imp = {i.name.decode(): i.address for e in p.pe.DIRECTORY_ENTRY_IMPORT for i in e.imports if i.name}

    def at(va, n):
        o = p.off(va - BASE)
        return o, bytes(p.b[o:o + n])

    # 1. money formatter
    o, old = at(FMT_MONEY, 5)
    assert old == h("558BEC6AFF"), "currency: unexpected formatter head"
    new_fmt = p.alloc_code(_asm_fmt)
    p.b[o:o + 5] = b"\xE9" + struct.pack("<i", new_fmt - (FMT_MONEY + 5))
    log.append(f"money formatter 0x{FMT_MONEY:X} -> 0x{new_fmt:X} (sign + grouped digits, locale-free)")

    # 2. data: W-function slots (resolved on first use), their names, 'USER32.dll'
    wnames = sorted({s[1] for s in SITES.values()})
    slots = BASE + p.alloc(bytes(4 * len(wnames)))
    names = [BASE + p.alloc(n.encode("ascii") + b"\0") for n in wnames]
    name_tab = BASE + p.alloc(b"".join(struct.pack("<I", n) for n in names))
    user32 = BASE + p.alloc(b"USER32.dll\0")

    def helpers(va):
        a = Code(va); L = {}
        # getfn: in eax = index; out eax = function or 0. Keeps ebx/esi/edi.
        L["getfn"] = a.here()
        a.raw("53 8D1C85"); a.imm(slots)                         # push ebx; lea ebx,[eax*4+slots]
        a.raw("8B03 85C0"); a.rel("0F85", "g_done")              # mov eax,[ebx]; test; jnz done
        a.raw("68"); a.imm(user32); a.raw("FF15"); a.imm(imp["GetModuleHandleA"])
        a.raw("85C0"); a.rel("0F84", "g_done")
        a.raw("8BCB 81E9"); a.imm(slots)                         # ecx = ebx - slots (= 4*index)
        a.raw("FFB1"); a.imm(name_tab)                           # push [ecx+name_tab]
        a.raw("50 FF15"); a.imm(imp["GetProcAddress"])
        a.raw("8903")                                            # mov [ebx],eax
        L["g_done"] = a.here()
        a.raw("5B C3")
        # scan: esi = string; out eax = length if it holds 0x7F and is short enough, else -1. Uses ecx/edx.
        L["scan"] = a.here()
        a.raw("81FE00000100"); a.rel("0F82", "s_no")             # cmp esi,0x10000; jb no (NULL / resource id)
        a.raw("33C0 33D2")
        L["s_loop"] = a.here()
        a.raw("8A0C06 84C9"); a.rel("0F84", "s_end")             # mov cl,[esi+eax]; test; jz end
        a.raw("80F97F 7501 42 40")                               # cmp cl,7F; jne +1; inc edx; inc eax
        a.raw("3D"); a.imm(MAX_LEN); a.rel("0F87", "s_no")
        a.rel("E9", "s_loop")
        L["s_end"] = a.here()
        a.raw("85D2"); a.rel("0F84", "s_no"); a.raw("C3")
        L["s_no"] = a.here()
        a.raw("83C8FF C3")
        # conv: esi = src, edi = dst, ecx = chars incl. NUL. MultiByteToWideChar(CP_ACP), then U+007F -> U+00A5.
        L["conv"] = a.here()
        a.raw("66C70700 00")                                     # mov word [edi],0
        a.raw("51 57 6AFF 56 6A00 6A00 FF15"); a.imm(imp["MultiByteToWideChar"])
        a.raw("8BD7")
        L["c_loop"] = a.here()
        a.raw("668B02 6685C0"); a.rel("0F84", "c_end")
        a.raw("6683F87F 7505 66C702A500 83C202"); a.rel("E9", "c_loop")
        L["c_end"] = a.here()
        a.raw("C3")
        return a, L

    box = {}

    def build_helpers(va):
        a, box["L"] = helpers(va)
        return a.done(box["L"])
    p.alloc_code(build_helpers)
    getfn, scan, conv = box["L"]["getfn"], box["L"]["scan"], box["L"]["conv"]

    stubs = {}
    for site, (aname, wname, nargs, si, msgs) in sorted(SITES.items()):
        key = (aname, wname, nargs, si, msgs)
        if key not in stubs:
            def stub(va, aname=aname, wname=wname, nargs=nargs, si=si, msgs=msgs):
                s = Code(va); arg = lambda i: f"{8 + 4 * i:02X}"
                s.raw("55 8BEC 56 57")
                if msgs:
                    s.raw("8B45" + arg(2))                       # mov eax,[ebp+msg]
                    for m in msgs:
                        s.raw("3D"); s.imm(m); s.rel("0F84", "go")
                    s.rel("E9", "pass")
                    s.labels = {"go": s.here()}
                else:
                    s.labels = {}
                s.raw("8B75" + arg(si))                          # mov esi,[ebp+str]
                s.rel("E8", scan)
                s.raw("83F8FF"); s.rel("0F84", "pass")
                s.raw("8D4801 8D044D03000000 83E0FC 2BE0 8BFC")   # ecx=len+1; eax=(2ecx+3)&~3; sub esp; edi=esp
                s.rel("E8", conv)
                s.raw("B8"); s.imm(wnames.index(wname)); s.rel("E8", getfn)
                s.raw("85C0"); s.rel("0F84", "pass")
                for i in reversed(range(nargs)):
                    s.raw("57" if i == si else "FF75" + arg(i))
                s.raw("FFD0 8D65F8 5F 5E 5D C2"); s.b += struct.pack("<H", 4 * nargs)
                s.labels["pass"] = s.here()
                s.raw("8D65F8 5F 5E 5D FF25"); s.imm(imp[aname])
                return s.done(s.labels)
            sva = p.alloc_code(stub)
            stubs[key] = BASE + p.alloc(struct.pack("<I", sva))  # pointer slot for 'call [slot]'
        o, old = at(site, 6)
        assert old == (b"\x8B\x3D" if site == DLGINIT_LOAD else b"\xFF\x15") + struct.pack("<I", imp[aname]), f"currency: unexpected call at {site:X}"
        struct.pack_into("<I", p.b, o + 2, stubs[key])
        log.append(f"0x{site:X}: {aname} -> yen-aware stub ({wname} when the text holds the yen marker)")

    # 3. Loan: credit limit in full yen
    for va, want in ((CREDIT_CDQ, "99"), (CREDIT_IDIV, "F7F9")):
        o, old = at(va, len(want) // 2)
        assert old == h(want), "currency: unexpected credit-limit division"
        p.b[o:o + len(old)] = b"\x90" * len(old)
    log.append("D173 credit limit: full amount (no /10000)")

    # 4. Loan combo strings (RT_DLGINIT 173)
    patch_dlginit(p, log)


def patch_dlginit(p, log):
    for t in p.pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id != 240:
            continue
        for e in t.directory.entries:
            if e.id != 173:
                continue
            for lang in e.directory.entries:
                ds = lang.data.struct
                old = p.pe.get_data(ds.OffsetToData, ds.Size)
                recs, q = [], 0
                while q + 2 <= len(old) and struct.unpack_from("<H", old, q)[0]:
                    ctl, msg, n = struct.unpack_from("<HHI", old, q)
                    recs.append((ctl, msg, old[q + 8:q + 8 + n])); q += 8 + n
                assert len(recs) == 10 and all(r[0] == 0x522 for r in recs), "D173 DLGINIT: unexpected layout"
                new = b"".join(struct.pack("<HHI", c, m, len(s) + 1) + s.encode("ascii") + b"\0"
                               for (c, m, _), s in zip(recs, LOAN_AMOUNTS)) + b"\0\0"
                if len(new) <= ds.Size:
                    o = p.off(ds.OffsetToData)
                    p.b[o:o + ds.Size] = new + bytes(ds.Size - len(new))
                else:
                    struct.pack_into("<I", p.b, ds.get_file_offset(), p.alloc(new))
                struct.pack_into("<I", p.b, ds.get_file_offset() + 4, len(new))
                log.append("D173 loan amounts: yen sign + full amount")
