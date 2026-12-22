"""Only You display patch: resizable/maximizable window, borderless full screen, scaling, smoother frame pacing.

Same engine and same method as our Bistro 1 and 2 editions. build.py calls patch_display(p, log) with p = pepatch.PE of
OnlyYou.exe 1.0.0.0, after the other EXE patches. Addresses are for that file and were checked by disassembly:
- CMainFrame::PreCreateWindow (0x47D9D8) sets style 0x00CA8000. OnCreate (0x47DA69, [ebp-0x18] = CMainFrame*) ends with a
  SetWindowLongA call at 0x47DB57: our init runs right after it. The save-position routine (0x47DB65) calls a
  GetWindowRect wrapper (thiscall 0x402630) at 0x47DB82.
- The picture library stores its blit in 0x505844; mode 2 (DIB section) is 0x49C86A.
- The frame limiter reads GetTickCount at 0x41FBB1 (seed), 0x474F76, 0x474FA0 and 0x474FE3.

Notes on the engine, from Bistro 1 (addresses there are Bistro 1's):

How the game draws (from the disassembly of The Bistro):
- CBistroView (vtable 0x4B7FE8) owns a 640x480 8-bit "WinGL" buffer at view+0x50. A worker thread (0x454DB0) runs the
  game: per frame 0x454E10 updates the buffer, GetDC(view), blits the whole 640x480 picture through the library
  function pointer [0x4D4330], ReleaseDC, then waits with a frame limiter (0x434DE0, 30 ms, GetTickCount + SleepEx).
  CView::OnDraw (0x454A10) blits through the same pointer, so every picture that reaches the view passes [0x4D4330].
- The library (0x478D50-0x47CA00) picks a back end at start (0x4792C0): mode 2 = CreateDIBSection, always taken on
  Windows NT/10/11; its blit is 0x4796C0 = BitBlt(hdc, x, y, w, h, memDC [obj+0x44C], sx, sy, SRCCOPY) when the zoom
  field [obj+0x470] is 1 (it always is: its only other writer is the DirectDraw path 0x47A5E0, reached only from the
  library init 0x478F60 with a window handle, and the game calls that init with hwnd 0 (0x479920) -> dead code).
- Mouse: the view handles only WM_LBUTTONDOWN (0x454EB0, client coords -> game) and WM_KEYDOWN (F5); the rest of the
  game polls GetCursorPos + ScreenToClient(view) and uses ClientToScreen.
- CMainFrame::PreCreateWindow (0x43CC00) sets style 0x00CA8000 (no thick frame / maximize box); OnCreate (0x43CC80)
  sizes the window for a 640x480 client with AdjustWindowRectEx (so a thick frame keeps the 640x480 client);
  WM_GETMINMAXINFO (0x43CC20) caps the size.

What this patch does:
- frame style + WS_THICKFRAME | WS_MAXIMIZEBOX; the frame is subclassed: minimum size = the original window,
  "Full Screen" command (Options menu, also Alt+Enter / F11, Esc leaves), display mode saved in
  HKCU\\Software\\PSD\\<game name>\\Window "Display" (0 window, 1 maximized, 2 full screen) and restored at start.
- full screen = borderless window over the monitor (menu bar kept; no display-mode change, no DirectDraw).
- the view is subclassed: when it is larger than 640x480 the picture fills it at the correct 4:3 shape, centred
  (bars only on the two sides that are too long). Whole-number zoom: COLORONCOLOR (crisp pixels); any other zoom:
  HALFTONE (filtered, no uneven pixel widths). Mouse messages, ScreenToClient, ClientToScreen
  and GetClientRect for the view are mapped back to 640x480 game coordinates (IAT hooks; only the view is touched).
- timing: timeBeginPeriod(1) at start and the frame limiter's three GetTickCount calls read timeGetTime instead, so
  the 30 ms frame wait is honoured (with the default 15.6 ms timer the wait rounds up: see FPS notes in the log).
"""
import struct

import game

BASE = 0x400000

PRECREATE_STYLE = 0x47D9E5          # mov [eax+0x20], 0x00CA8000 (imm32)
ONCREATE_LAST_CALL = 0x47DB57       # call [SetWindowLongA], 6 bytes; the next instruction is the success return
SAVE_POS_CALL = 0x47DB82            # call 0x402630: GetWindowRect(this->m_hWnd, rect), thiscall, ret 4
RECT_WRAPPER = 0x402630
BLIT_MODE2_IMM = 0x49C41A           # mov [0x505844], 0x49C86A (imm32)
BLIT_MODE2 = 0x49C86A
BLIT_PTR = 0x505844
TICK_CALLS = (0x41FBB1, 0x474F76, 0x474FA0, 0x474FE3)  # call [GetTickCount]: limiter + its seed

IAT = {}                            # import name -> slot address; filled by patch_display
DYNAMIC = [("USER32.dll", ["WindowFromDC", "GetWindowPlacement", "SetWindowPlacement", "MonitorFromWindow",
                           "GetMonitorInfoA"]),
           ("WINMM.dll", ["timeBeginPeriod"]), ("GDI32.dll", ["SetBrushOrgEx"])]

ID_FULLSCREEN = 0x8F10              # new menu command (game commands are 0x80xx)
WM_APP_MODE = 0x81B0                # posted to the frame at start: restore saved display mode
MENU_TEXT = "Full Screen\tAlt+Enter"
REG_KEY = f"Software\\PSD\\{game.APP_NAME}\\Window"
REG_VALUE = "Display"
W, H = 640, 480
TIMING = True                       # False: leave the original timer behaviour (for before/after FPS measurements)

EAX, ECX, EDX, EBX, ESP, EBP, ESI, EDI = range(8)
CC = {"e": 4, "ne": 5, "l": 0xC, "ge": 0xD, "le": 0xE, "g": 0xF, "b": 2, "a": 7, "ae": 3, "be": 6}


class Asm:
    """Tiny fixed-size x86 encoder (always disp32/imm32/rel32) with labels. Memory operands: int = absolute
    address, (reg, disp) = [reg+disp]."""

    def __init__(self, va):
        self.va, self.b, self.labels, self.fix = va, bytearray(), {}, []

    def here(self):
        return self.va + len(self.b)

    def label(self, name):
        assert name not in self.labels, name
        self.labels[name] = self.here()

    def _m(self, reg, m):
        if isinstance(m, int):
            return bytes([reg << 3 | 5]) + struct.pack("<I", m & 0xFFFFFFFF)
        base, disp = m
        sib = b"\x24" if base == ESP else b""
        return bytes([0x80 | reg << 3 | base]) + sib + struct.pack("<i", disp)

    def raw(self, *bs):
        for x in bs:
            self.b += bytes(x) if not isinstance(x, int) else bytes([x])

    def _rel(self, op, target):
        self.b += op
        if isinstance(target, str):
            self.fix.append((len(self.b), target))
            self.b += b"\0\0\0\0"
        else:
            self.b += struct.pack("<i", target - (self.here() + 4))

    def call(self, t): self._rel(b"\xE8", t)
    def jmp(self, t): self._rel(b"\xE9", t)
    def j(self, cc, t): self._rel(bytes([0x0F, 0x80 | CC[cc]]), t)
    def call_m(self, m): self.raw(b"\xFF", self._m(2, m))
    def jmp_m(self, m): self.raw(b"\xFF", self._m(4, m))
    def push_m(self, m): self.raw(b"\xFF", self._m(6, m))
    def inc_m(self, m): self.raw(b"\xFF", self._m(0, m))
    def push_i(self, v): self.raw(b"\x68", struct.pack("<I", v & 0xFFFFFFFF))
    def push(self, r): self.raw(0x50 + r)
    def pop(self, r): self.raw(0x58 + r)
    def mov_rm(self, r, m): self.raw(b"\x8B", self._m(r, m))
    def mov_mr(self, m, r): self.raw(b"\x89", self._m(r, m))
    def mov_ri(self, r, v): self.raw(0xB8 + r, struct.pack("<I", v & 0xFFFFFFFF))
    def mov_mi(self, m, v): self.raw(b"\xC7", self._m(0, m), struct.pack("<I", v & 0xFFFFFFFF))
    def mov_rr(self, d, s): self.raw(0x8B, 0xC0 | d << 3 | s)
    def lea(self, r, m): self.raw(b"\x8D", self._m(r, m))
    def add_rm(self, r, m): self.raw(b"\x03", self._m(r, m))
    def sub_rm(self, r, m): self.raw(b"\x2B", self._m(r, m))
    def or_rm(self, r, m): self.raw(b"\x0B", self._m(r, m))
    def cmp_rm(self, r, m): self.raw(b"\x3B", self._m(r, m))
    def sub_rr(self, d, s): self.raw(0x2B, 0xC0 | d << 3 | s)
    def add_rr(self, d, s): self.raw(0x03, 0xC0 | d << 3 | s)
    def or_rr(self, d, s): self.raw(0x0B, 0xC0 | d << 3 | s)
    def xor_rr(self, d, s): self.raw(0x33, 0xC0 | d << 3 | s)
    def test_rr(self, d, s): self.raw(0x85, 0xC0 | s << 3 | d)
    def _alu_i(self, ext, r, v): self.raw(0x81, 0xC0 | ext << 3 | r, struct.pack("<I", v & 0xFFFFFFFF))
    def add_ri(self, r, v): self._alu_i(0, r, v)
    def or_ri(self, r, v): self._alu_i(1, r, v)
    def and_ri(self, r, v): self._alu_i(4, r, v)
    def sub_ri(self, r, v): self._alu_i(5, r, v)
    def cmp_ri(self, r, v): self._alu_i(7, r, v)
    def cmp_mi(self, m, v): self.raw(b"\x81", self._m(7, m), struct.pack("<I", v & 0xFFFFFFFF))
    def test_mi(self, m, v): self.raw(b"\xF7", self._m(0, m), struct.pack("<I", v & 0xFFFFFFFF))
    def test_ri(self, r, v): self.raw(0xF7, 0xC0 | r, struct.pack("<I", v & 0xFFFFFFFF))
    def imul_rr(self, d, s): self.raw(0x0F, 0xAF, 0xC0 | d << 3 | s)
    def imul_ri(self, d, s, v): self.raw(0x69, 0xC0 | d << 3 | s, struct.pack("<i", v))
    def cdq(self): self.raw(0x99)
    def idiv(self, r): self.raw(0xF7, 0xF8 | r)
    def sar1(self, r): self.raw(0xD1, 0xF8 | r)
    def shl_i(self, r, n): self.raw(0xC1, 0xE0 | r, n)
    def movsx_w(self, r, m): self.raw(b"\x0F\xBF", self._m(r, m))
    def movzx_w(self, r, m): self.raw(b"\x0F\xB7", self._m(r, m))
    def movzx_rw(self, d, s): self.raw(0x0F, 0xB7, 0xC0 | d << 3 | s)
    def movsd(self): self.raw(0xA5)
    def ret(self, n=0): self.raw(b"\xC3" if not n else b"\xC2" + struct.pack("<H", n))
    def enter(self): self.raw(0x55, 0x8B, 0xEC, 0x53, 0x56, 0x57)        # push ebp; mov ebp,esp; push ebx/esi/edi
    def leave(self, n): self.raw(0x5F, 0x5E, 0x5B, 0x5D); self.ret(n)    # pop edi/esi/ebx/ebp; ret n

    def finish(self):
        for at, name in self.fix:
            struct.pack_into("<i", self.b, at, self.labels[name] - (self.va + at + 4))
        return bytes(self.b)


def _data(p):
    """Globals + strings in our section. Returns dict name -> VA."""
    dwords = ["frame", "view", "oldFrame", "oldView", "pw", "ph", "smode", "ox", "oy", "active", "fs", "minW", "minH", "style",
              "cw", "ch", "frames", "hook", "mode", "hkey", "size", "realGCR", "realS2C", "realC2S", "pNormalRect",
              "lastMouse"]  # frames/lastMouse: test aids (frames shown, last mapped mouse point), read from outside
    for _dll, names in DYNAMIC:
        dwords += ["p" + n for n in names]
    blocks = [("wp", 44), ("wp2", 44), ("mi", 40)]
    strings = [("s_" + d, d) for d, _ in DYNAMIC] + [("s_" + n, n) for _, ns in DYNAMIC for n in ns]
    strings += [("s_key", REG_KEY), ("s_val", REG_VALUE)]
    lay, off = {}, 0
    for n in dwords:
        lay[n] = off
        off += 4
    for n, size in blocks:
        lay[n] = off
        off += size
    blob = bytearray(off)
    for n, s in strings:
        lay[n] = len(blob)
        blob += s.encode("ascii") + b"\0"
    struct.pack_into("<I", blob, lay["pw"], W)
    struct.pack_into("<I", blob, lay["ph"], H)
    struct.pack_into("<I", blob, lay["smode"], 3)
    va = BASE + p.alloc(bytes(blob))
    return {n: va + o for n, o in lay.items()}


def _code(p, g):
    I = IAT

    def build(va):
        a = Asm(va)

        # ---- tx: eax = floor((eax - ecx) * W / pw), or -1 left of/above the picture; clobbers ecx, edx
        #      (one scale for x and y: ph = pw * H / W)
        a.label("tx")
        a.sub_rr(EAX, ECX)
        a.test_rr(EAX, EAX); a.j("ge", "tx1"); a.mov_ri(EAX, -1); a.ret()
        a.label("tx1")
        a.imul_ri(EAX, EAX, W); a.cdq(); a.mov_rm(ECX, g["pw"]); a.idiv(ECX)
        a.ret()

        # ---- gx: eax = eax * pw / W (game -> client distance); clobbers ecx, edx
        a.label("gx")
        a.mov_rm(ECX, g["pw"]); a.imul_rr(EAX, ECX); a.cdq(); a.mov_ri(ECX, W); a.idiv(ECX)
        a.ret()

        # ---- zoom_update(cw, ch) stdcall: the biggest 4:3 picture that fits (pw x ph), centred
        a.label("zoom_update")
        a.enter()
        a.mov_mi(g["active"], 0)
        a.mov_rm(ECX, (EBP, 8)); a.mov_mr(g["cw"], ECX)
        a.mov_rm(EBX, (EBP, 12)); a.mov_mr(g["ch"], EBX)
        a.imul_ri(EAX, ECX, H); a.imul_ri(EDX, EBX, W)
        a.raw(0x3B, 0xC2)                     # cmp eax, edx: cw*H <= ch*W -> width-limited
        a.j("g", "zuh")
        a.mov_rr(ESI, ECX)                    # pw = cw, ph = cw*H/W
        a.imul_ri(EAX, ECX, H); a.cdq(); a.mov_ri(EDI, W); a.idiv(EDI); a.mov_rr(EDI, EAX)
        a.jmp("zu1")
        a.label("zuh")                        # pw = ch*W/H, ph = ch
        a.mov_rr(EDI, EBX)
        a.imul_ri(EAX, EBX, W); a.cdq(); a.mov_ri(ESI, H); a.idiv(ESI); a.mov_rr(ESI, EAX)
        a.label("zu1")
        a.cmp_ri(ESI, W); a.j("ge", "zu2"); a.mov_ri(ESI, W); a.mov_ri(EDI, H); a.label("zu2")
        a.mov_mr(g["pw"], ESI); a.mov_mr(g["ph"], EDI)
        a.mov_rr(EDX, ECX); a.sub_rr(EDX, ESI); a.sar1(EDX)
        a.test_rr(EDX, EDX); a.j("ge", "zu3"); a.xor_rr(EDX, EDX); a.label("zu3")
        a.mov_mr(g["ox"], EDX)
        a.mov_rr(EDX, EBX); a.sub_rr(EDX, EDI); a.sar1(EDX)
        a.test_rr(EDX, EDX); a.j("ge", "zu4"); a.xor_rr(EDX, EDX); a.label("zu4")
        a.mov_mr(g["oy"], EDX)
        # stretch mode: whole-number zoom -> COLORONCOLOR (3, crisp pixels); otherwise HALFTONE (4, filtered)
        a.mov_rr(EAX, ESI); a.cdq(); a.mov_ri(ECX, W); a.idiv(ECX)
        a.mov_mi(g["smode"], 3); a.test_rr(EDX, EDX); a.j("e", "zu6"); a.mov_mi(g["smode"], 4); a.label("zu6")
        a.mov_rm(EAX, g["ox"]); a.or_rm(EAX, g["oy"])
        a.cmp_ri(ESI, W); a.j("e", "zu5"); a.or_ri(EAX, 1); a.label("zu5")
        a.mov_mr(g["active"], EAX)
        a.leave(8)

        # ---- blit(hdc, x, y, w, h, obj, sx, sy) stdcall: replaces the library's mode-2 blit 0x4796C0
        a.label("blit")
        a.cmp_mi((ESP, 0x10), W); a.j("ne", "b0"); a.cmp_mi((ESP, 0x14), H); a.j("ne", "b0")
        a.inc_m(g["frames"])                  # full-picture blits = frames shown (test counter)
        a.label("b0")
        a.cmp_mi(g["active"], 0); a.j("e", "borig")
        a.mov_rm(EAX, (ESP, 0x18)); a.cmp_mi((EAX, 0x470), 1); a.j("ne", "borig")
        a.push_m((ESP, 4)); a.call_m(g["pWindowFromDC"]); a.cmp_rm(EAX, g["view"]); a.j("ne", "borig")
        a.raw(0x53, 0x56, 0x57, 0x55)         # push ebx/esi/edi/ebp
        a.mov_rr(EBX, ESP)                    # [ebx+0x14..0x30] = hdc, x, y, w, h, obj, sx, sy
        a.push_m(g["smode"]); a.push_m((EBX, 0x14)); a.call_m(I["SetStretchBltMode"])
        a.push_i(0); a.push_i(0); a.push_i(0); a.push_m((EBX, 0x14)); a.call_m(g["pSetBrushOrgEx"])  # for HALFTONE
        # destination edges scaled separately so neighbouring partial blits meet without gaps
        a.mov_rm(EAX, (EBX, 0x18)); a.call("gx"); a.add_rm(EAX, g["ox"]); a.mov_rr(ESI, EAX)        # x0
        a.mov_rm(EAX, (EBX, 0x1C)); a.call("gx"); a.add_rm(EAX, g["oy"]); a.mov_rr(EDI, EAX)        # y0
        a.push_i(0xCC0020)
        a.push_m((EBX, 0x24)); a.push_m((EBX, 0x20)); a.push_m((EBX, 0x30)); a.push_m((EBX, 0x2C))
        a.mov_rm(EAX, (EBX, 0x28)); a.push_m((EAX, 0x44C))
        a.mov_rm(EAX, (EBX, 0x1C)); a.add_rm(EAX, (EBX, 0x24)); a.call("gx"); a.add_rm(EAX, g["oy"])
        a.sub_rr(EAX, EDI); a.push(EAX)                                                            # y1 - y0
        a.mov_rm(EAX, (EBX, 0x18)); a.add_rm(EAX, (EBX, 0x20)); a.call("gx"); a.add_rm(EAX, g["ox"])
        a.sub_rr(EAX, ESI); a.push(EAX)                                                            # x1 - x0
        a.push(EDI); a.push(ESI)
        a.push_m((EBX, 0x14))
        a.call_m(I["StretchBlt"])
        a.raw(0x5D, 0x5F, 0x5E, 0x5B)         # pop ebp/edi/esi/ebx
        a.ret(0x20)
        a.label("borig")
        a.jmp(BLIT_MODE2)

        # ---- bars(hdc) stdcall: black around the picture
        a.label("bars")
        a.enter()
        a.mov_rm(EBX, (EBP, 8))
        a.mov_rm(ESI, g["pw"]); a.mov_rm(EDI, g["ph"])                         # esi = pic w, edi = pic h

        def patblt(x, y, w, h):               # each arg: callable that leaves the value in eax
            a.push_i(0x42)                    # BLACKNESS
            for f in (h, w, y, x):
                f(); a.push(EAX)
            a.push(EBX); a.call_m(I["PatBlt"])
        zero = lambda: a.xor_rr(EAX, EAX)
        cw = lambda: a.mov_rm(EAX, g["cw"])
        oy = lambda: a.mov_rm(EAX, g["oy"])
        ox = lambda: a.mov_rm(EAX, g["ox"])
        ph = lambda: a.mov_rr(EAX, EDI)
        def bot_y(): a.mov_rm(EAX, g["oy"]); a.add_rr(EAX, EDI)
        def bot_h(): a.mov_rm(EAX, g["ch"]); a.sub_rm(EAX, g["oy"]); a.sub_rr(EAX, EDI)
        def right_x(): a.mov_rm(EAX, g["ox"]); a.add_rr(EAX, ESI)
        def right_w(): a.mov_rm(EAX, g["cw"]); a.sub_rm(EAX, g["ox"]); a.sub_rr(EAX, ESI)
        patblt(zero, zero, cw, oy)
        patblt(zero, bot_y, cw, bot_h)
        patblt(zero, oy, ox, ph)
        patblt(right_x, oy, right_w, ph)
        a.leave(4)

        # ---- view_proc(hwnd, msg, wp, lp)
        a.label("view_proc")
        a.enter()
        a.mov_rm(EAX, (EBP, 12))
        a.cmp_ri(EAX, 5); a.j("ne", "v1")                                   # WM_SIZE
        a.movzx_w(EDX, (EBP, 0x16)); a.movzx_w(ECX, (EBP, 0x14)); a.push(EDX); a.push(ECX); a.call("zoom_update")
        a.push_i(1); a.push_i(0); a.push_m((EBP, 8)); a.call_m(I["InvalidateRect"])
        a.jmp("vpass")
        a.label("v1")
        a.cmp_ri(EAX, 0x14); a.j("ne", "v2")                                # WM_ERASEBKGND
        a.cmp_mi(g["active"], 0); a.j("e", "vpass")
        a.push_m((EBP, 0x10)); a.call("bars")
        a.mov_ri(EAX, 1); a.jmp("vret")
        a.label("v2")
        a.cmp_ri(EAX, 0x200); a.j("b", "vpass"); a.cmp_ri(EAX, 0x20D); a.j("a", "vpass")
        a.cmp_ri(EAX, 0x20A); a.j("e", "vpass")                             # wheel: screen coords
        a.cmp_mi(g["active"], 0); a.j("e", "vpass")
        a.movsx_w(EAX, (EBP, 0x14)); a.mov_rm(ECX, g["ox"]); a.call("tx"); a.mov_rr(ESI, EAX)
        a.movsx_w(EAX, (EBP, 0x16)); a.mov_rm(ECX, g["oy"]); a.call("tx"); a.mov_rr(EDI, EAX)
        a.cmp_ri(ESI, W); a.j("ae", "vout")                                 # unsigned: also < 0
        a.cmp_ri(EDI, H); a.j("ae", "vout")
        a.label("vin")
        a.mov_rr(EAX, EDI); a.shl_i(EAX, 16); a.movzx_rw(ESI, ESI); a.or_rr(EAX, ESI)
        a.mov_mr((EBP, 0x14), EAX); a.mov_mr(g["lastMouse"], EAX)            # (test aid: last mapped point)
        a.jmp("vpass")
        a.label("vout")                                                     # in the black bars
        a.call_m(I["GetCapture"]); a.cmp_rm(EAX, (EBP, 8)); a.j("e", "vin")
        a.xor_rr(EAX, EAX); a.jmp("vret")
        a.label("vpass")
        a.push_m((EBP, 0x14)); a.push_m((EBP, 0x10)); a.push_m((EBP, 12)); a.push_m((EBP, 8))
        a.push_m(g["oldView"]); a.call_m(I["CallWindowProcA"])
        a.label("vret")
        a.leave(0x10)

        # ---- view_edge(on) stdcall: the view's sunken WS_EX_CLIENTEDGE border (shown windowed, hidden full screen)
        a.label("view_edge")
        a.enter()
        a.mov_rm(EBX, g["view"])
        a.push_i(-20); a.push(EBX); a.call_m(I["GetWindowLongA"])
        a.and_ri(EAX, ~0x200); a.cmp_mi((EBP, 8), 0); a.j("e", "ve1"); a.or_ri(EAX, 0x200); a.label("ve1")
        a.push(EAX); a.push_i(-20); a.push(EBX); a.call_m(I["SetWindowLongA"])
        a.push_i(0x37)                                  # FRAMECHANGED|NOACTIVATE|NOZORDER|NOMOVE|NOSIZE
        for _ in range(5):
            a.push_i(0)
        a.push(EBX); a.call_m(I["SetWindowPos"])
        a.leave(4)

        # ---- fs_toggle(): borderless full screen on the frame's monitor <-> saved placement
        a.label("fs_toggle")
        a.raw(0x53)                                                         # push ebx
        a.mov_rm(EBX, g["frame"])
        a.cmp_mi(g["fs"], 0); a.j("ne", "fsleave")
        a.mov_mi(g["wp"], 44); a.push_i(g["wp"]); a.push(EBX); a.call_m(g["pGetWindowPlacement"])
        a.push_i(-16); a.push(EBX); a.call_m(I["GetWindowLongA"])
        a.mov_rr(ECX, EAX); a.and_ri(ECX, 0x01C40000); a.mov_mr(g["style"], ECX)   # remember only what we remove:
        a.and_ri(EAX, ~0x01C40000)                                          # WS_MAXIMIZE|WS_CAPTION|WS_THICKFRAME
        a.push(EAX); a.push_i(-16); a.push(EBX); a.call_m(I["SetWindowLongA"])
        a.push_i(0); a.call("view_edge")
        a.push_i(2); a.push(EBX); a.call_m(g["pMonitorFromWindow"])
        a.mov_mi(g["mi"], 40); a.push_i(g["mi"]); a.push(EAX); a.call_m(g["pGetMonitorInfoA"])
        a.push_i(0x74)                                  # SWP_FRAMECHANGED|SWP_SHOWWINDOW|SWP_NOACTIVATE|SWP_NOZORDER
        a.mov_rm(EAX, g["mi"] + 16); a.sub_rm(EAX, g["mi"] + 8); a.push(EAX)
        a.mov_rm(EAX, g["mi"] + 12); a.sub_rm(EAX, g["mi"] + 4); a.push(EAX)
        a.push_m(g["mi"] + 8); a.push_m(g["mi"] + 4); a.push_i(0); a.push(EBX); a.call_m(I["SetWindowPos"])
        a.mov_mi(g["fs"], 1)
        a.raw(0x5B); a.ret()
        a.label("fsleave")
        a.mov_mi(g["fs"], 0)
        a.push_i(-16); a.push(EBX); a.call_m(I["GetWindowLongA"]); a.or_rm(EAX, g["style"])  # (WS_DISABLED may
        a.push(EAX); a.push_i(-16); a.push(EBX); a.call_m(I["SetWindowLongA"])            # have changed meanwhile)
        a.push_i(0x27)                                                      # NOSIZE|NOMOVE|NOZORDER|FRAMECHANGED
        for _ in range(5):
            a.push_i(0)
        a.push(EBX); a.call_m(I["SetWindowPos"])
        a.push_i(1); a.call("view_edge")
        a.push_i(g["wp"]); a.push(EBX); a.call_m(g["pSetWindowPlacement"])
        a.raw(0x5B); a.ret()

        # ---- frame_proc(hwnd, msg, wp, lp)
        a.label("frame_proc")
        a.enter()
        a.mov_rm(EAX, (EBP, 12))
        a.cmp_ri(EAX, 0x24); a.j("ne", "f1")                                # WM_GETMINMAXINFO: min = original
        a.mov_rm(EAX, (EBP, 0x14))
        a.mov_rm(ECX, g["minW"]); a.mov_mr((EAX, 0x18), ECX)
        a.mov_rm(ECX, g["minH"]); a.mov_mr((EAX, 0x1C), ECX)
        a.xor_rr(EAX, EAX); a.jmp("fret")
        a.label("f1")
        a.cmp_ri(EAX, 0x111); a.j("ne", "f2")                               # WM_COMMAND
        a.movzx_w(ECX, (EBP, 0x10)); a.cmp_ri(ECX, ID_FULLSCREEN); a.j("ne", "fpass")
        a.call("fs_toggle"); a.xor_rr(EAX, EAX); a.jmp("fret")
        a.label("f2")
        a.cmp_ri(EAX, WM_APP_MODE); a.j("ne", "f3")                         # restore saved mode
        a.mov_rm(EAX, (EBP, 0x10))
        a.cmp_ri(EAX, 1); a.j("ne", "f2b")
        a.push_i(3); a.push_m((EBP, 8)); a.call_m(I["ShowWindow"]); a.jmp("f2z")   # SW_MAXIMIZE
        a.label("f2b")
        a.cmp_ri(EAX, 2); a.j("ne", "f2z"); a.cmp_mi(g["fs"], 0); a.j("ne", "f2z"); a.call("fs_toggle")
        a.label("f2z")
        a.xor_rr(EAX, EAX); a.jmp("fret")
        a.label("f3")
        a.cmp_ri(EAX, 2); a.j("ne", "fpass")                                # WM_DESTROY: remember mode
        a.mov_ri(EAX, 2); a.cmp_mi(g["fs"], 0); a.j("ne", "f3b")
        a.push_m((EBP, 8)); a.call_m(I["IsZoomed"]); a.test_rr(EAX, EAX); a.j("e", "f3b")
        a.mov_ri(EAX, 1)
        a.label("f3b")
        a.mov_mr(g["mode"], EAX)
        a.push_i(0); a.push_i(g["hkey"]); a.push_i(0); a.push_i(0x20006); a.push_i(0); a.push_i(0); a.push_i(0)
        a.push_i(g["s_key"]); a.push_i(0x80000001); a.call_m(I["RegCreateKeyExA"])
        a.test_rr(EAX, EAX); a.j("ne", "fpass")
        a.push_i(4); a.push_i(g["mode"]); a.push_i(4); a.push_i(0); a.push_i(g["s_val"]); a.push_m(g["hkey"])
        a.call_m(I["RegSetValueExA"])
        a.push_m(g["hkey"]); a.call_m(I["RegCloseKey"])
        a.label("fpass")
        a.push_m((EBP, 0x14)); a.push_m((EBP, 0x10)); a.push_m((EBP, 12)); a.push_m((EBP, 8))
        a.push_m(g["oldFrame"]); a.call_m(I["CallWindowProcA"])
        a.cmp_mi((EBP, 12), 0x117); a.j("ne", "fret")                       # WM_INITMENUPOPUP: after MFC
        a.mov_rr(ESI, EAX)
        a.push_i(0); a.push_i(ID_FULLSCREEN); a.push_m((EBP, 0x10)); a.call_m(I["EnableMenuItem"])
        a.mov_rm(EAX, g["fs"]); a.shl_i(EAX, 3)                             # MF_CHECKED = 8
        a.push(EAX); a.push_i(ID_FULLSCREEN); a.push_m((EBP, 0x10)); a.call_m(I["CheckMenuItem"])
        a.mov_rr(EAX, ESI)
        a.label("fret")
        a.leave(0x10)

        # ---- hook_proc(code, wp, lp): WH_GETMESSAGE on the UI thread: Alt+Enter / F11 toggle, Esc leaves
        a.label("hook_proc")
        a.enter()
        a.cmp_mi((EBP, 8), 0); a.j("l", "hnext")
        a.cmp_mi((EBP, 12), 1); a.j("ne", "hnext")                          # PM_REMOVE only
        a.mov_rm(ESI, (EBP, 0x10))
        a.mov_rm(EAX, (ESI, 4)); a.mov_rm(ECX, (ESI, 8))
        a.cmp_ri(EAX, 0x104); a.j("ne", "h1")                               # WM_SYSKEYDOWN
        a.cmp_ri(ECX, 0x0D); a.j("ne", "hnext"); a.jmp("hgo")               # Alt+Enter
        a.label("h1")
        a.cmp_ri(EAX, 0x100); a.j("ne", "hnext")                            # WM_KEYDOWN
        a.cmp_ri(ECX, 0x7A); a.j("e", "hgo")                                # F11
        a.cmp_ri(ECX, 0x1B); a.j("ne", "hnext")                             # Esc: only in full screen
        a.cmp_mi(g["fs"], 0); a.j("e", "hnext")
        a.label("hgo")
        a.push_i(-16); a.push_m(g["frame"]); a.call_m(I["GetWindowLongA"])
        a.test_ri(EAX, 0x08000000); a.j("ne", "hnext")                      # frame disabled: a modal dialog
        a.test_mi((ESI, 12), 0x40000000); a.j("ne", "heat")                 # auto-repeat
        a.call("fs_toggle")
        a.label("heat")
        a.mov_mi((ESI, 4), 0)                                               # -> WM_NULL
        a.label("hnext")
        a.push_m((EBP, 0x10)); a.push_m((EBP, 12)); a.push_m((EBP, 8)); a.push_m(g["hook"])
        a.call_m(I["CallNextHookEx"])
        a.leave(12)

        # ---- IAT hooks (only the view is changed)
        a.label("my_s2c")                                                   # ScreenToClient
        a.push_m((ESP, 8)); a.push_m((ESP, 8)); a.call_m(g["realS2C"])
        a.push(EAX)
        a.mov_rm(EAX, (ESP, 8)); a.cmp_rm(EAX, g["view"]); a.j("ne", "s2cr")
        a.cmp_mi(g["active"], 0); a.j("e", "s2cr")
        a.push(ESI); a.mov_rm(ESI, (ESP, 0x10))
        a.mov_rm(EAX, (ESI, 0)); a.mov_rm(ECX, g["ox"]); a.call("tx"); a.mov_mr((ESI, 0), EAX)
        a.mov_rm(EAX, (ESI, 4)); a.mov_rm(ECX, g["oy"]); a.call("tx"); a.mov_mr((ESI, 4), EAX)
        a.pop(ESI)
        a.label("s2cr")
        a.pop(EAX); a.ret(8)

        a.label("my_c2s")                                                   # ClientToScreen
        a.mov_rm(EAX, (ESP, 4)); a.cmp_rm(EAX, g["view"]); a.j("ne", "c2sr")
        a.cmp_mi(g["active"], 0); a.j("e", "c2sr")
        a.mov_rm(ECX, (ESP, 8))
        a.push(ESI); a.mov_rr(ESI, ECX)
        a.mov_rm(EAX, (ESI, 0)); a.call("gx"); a.add_rm(EAX, g["ox"]); a.mov_mr((ESI, 0), EAX)
        a.mov_rm(EAX, (ESI, 4)); a.call("gx"); a.add_rm(EAX, g["oy"]); a.mov_mr((ESI, 4), EAX)
        a.pop(ESI)
        a.label("c2sr")
        a.jmp_m(g["realC2S"])

        a.label("my_gcr")                                                   # GetClientRect: view = 640x480
        a.mov_rm(EAX, (ESP, 4)); a.cmp_rm(EAX, g["view"]); a.j("ne", "gcrr")
        a.cmp_mi(g["active"], 0); a.j("e", "gcrr")
        a.mov_rm(ECX, (ESP, 8))
        a.mov_mi((ECX, 0), 0); a.mov_mi((ECX, 4), 0); a.mov_mi((ECX, 8), W); a.mov_mi((ECX, 12), H)
        a.mov_ri(EAX, 1); a.ret(8)
        a.label("gcrr")
        a.jmp_m(g["realGCR"])

        # ---- normal_rect(hwnd, lprc): replaces GetWindowRect when the frame saves WinPosX/Y
        a.label("normal_rect")
        a.raw(0x56, 0x57)                                                   # push esi, edi
        a.mov_ri(ESI, g["wp"] + 28)
        a.cmp_mi(g["fs"], 0); a.j("ne", "nrc")
        a.mov_mi(g["wp2"], 44); a.push_i(g["wp2"]); a.push_m((ESP, 0x10)); a.call_m(g["pGetWindowPlacement"])
        a.mov_ri(ESI, g["wp2"] + 28)
        a.label("nrc")
        a.mov_rm(EDI, (ESP, 0x10)); a.movsd(); a.movsd(); a.movsd(); a.movsd()
        a.raw(0x5F, 0x5E); a.mov_ri(EAX, 1); a.ret(8)

        # ---- init(CMainFrame*) stdcall, called at the end of CMainFrame::OnCreate
        a.label("init")
        a.enter()
        a.mov_rm(EAX, (EBP, 8)); a.mov_rm(EAX, (EAX, 0x1C)); a.mov_mr(g["frame"], EAX)
        for dll, names in DYNAMIC:
            a.push_i(g["s_" + dll]); a.call_m(I["GetModuleHandleA"]); a.mov_rr(EBX, EAX)
            for n in names:
                a.push_i(g["s_" + n]); a.push(EBX); a.call_m(I["GetProcAddress"]); a.mov_mr(g["p" + n], EAX)
        if TIMING:
            a.mov_rm(EAX, g["ptimeBeginPeriod"]); a.test_rr(EAX, EAX); a.j("e", "i1")
            a.push_i(1); a.call_m(g["ptimeBeginPeriod"])
            a.label("i1")
        for n in ("pWindowFromDC", "pGetWindowPlacement", "pSetWindowPlacement", "pMonitorFromWindow",
                  "pGetMonitorInfoA", "pSetBrushOrgEx"):
            a.cmp_mi(g[n], 0); a.j("e", "iend")
        a.push_i(g["wp2"]); a.push_m(g["frame"]); a.call_m(I["GetWindowRect"])   # original window size = minimum
        a.mov_rm(EAX, g["wp2"] + 8); a.sub_rm(EAX, g["wp2"]); a.mov_mr(g["minW"], EAX)
        a.mov_rm(EAX, g["wp2"] + 12); a.sub_rm(EAX, g["wp2"] + 4); a.mov_mr(g["minH"], EAX)
        a.push_i(0xE900); a.push_m(g["frame"]); a.call_m(I["GetDlgItem"])     # AFX_IDW_PANE_FIRST = the view
        a.mov_mr(g["view"], EAX); a.test_rr(EAX, EAX); a.j("e", "iend")
        for real, iat, mine in (("realGCR", "GetClientRect", "my_gcr"), ("realS2C", "ScreenToClient", "my_s2c"),
                                ("realC2S", "ClientToScreen", "my_c2s")):
            a.mov_rm(EAX, I[iat]); a.mov_mr(g[real], EAX)
            a.mov_ri(EAX, 0); a.fix.append((len(a.b) - 4, ("abs", mine)))
            a.mov_mr(I[iat], EAX)
        a.mov_ri(EAX, 0); a.fix.append((len(a.b) - 4, ("abs", "view_proc")))
        a.push(EAX); a.push_i(-4); a.push_m(g["view"]); a.call_m(I["SetWindowLongA"]); a.mov_mr(g["oldView"], EAX)
        a.mov_ri(EAX, 0); a.fix.append((len(a.b) - 4, ("abs", "frame_proc")))
        a.push(EAX); a.push_i(-4); a.push_m(g["frame"]); a.call_m(I["SetWindowLongA"]); a.mov_mr(g["oldFrame"], EAX)
        a.call_m(I["GetCurrentThreadId"])
        a.push(EAX); a.push_i(0)
        a.mov_ri(EAX, 0); a.fix.append((len(a.b) - 4, ("abs", "hook_proc")))
        a.push(EAX); a.push_i(3); a.call_m(I["SetWindowsHookExA"]); a.mov_mr(g["hook"], EAX)   # WH_GETMESSAGE
        # saved display mode -> posted to the frame (handled once the window is shown)
        a.push_i(g["hkey"]); a.push_i(0x20019); a.push_i(0); a.push_i(g["s_key"]); a.push_i(0x80000001)
        a.call_m(I["RegOpenKeyExA"]); a.test_rr(EAX, EAX); a.j("ne", "iend")
        a.mov_mi(g["size"], 4); a.mov_mi(g["mode"], 0)
        a.push_i(g["size"]); a.push_i(g["mode"]); a.push_i(0); a.push_i(0); a.push_i(g["s_val"]); a.push_m(g["hkey"])
        a.call_m(I["RegQueryValueExA"])
        a.push_m(g["hkey"]); a.call_m(I["RegCloseKey"])
        a.mov_rm(EAX, g["mode"]); a.cmp_ri(EAX, 1); a.j("e", "ipost"); a.cmp_ri(EAX, 2); a.j("ne", "iend")
        a.label("ipost")
        a.push_i(0); a.push(EAX); a.push_i(WM_APP_MODE); a.push_m(g["frame"]); a.call_m(I["PostMessageA"])
        a.label("iend")
        a.leave(4)

        # resolve: rel32 fixups use names, absolute fixups use ("abs", name)
        rel = [(at, n) for at, n in a.fix if isinstance(n, str)]
        ab = [(at, n[1]) for at, n in a.fix if not isinstance(n, str)]
        a.fix = rel
        out = bytearray(a.finish())
        for at, n in ab:
            struct.pack_into("<I", out, at, a.labels[n])
        build.labels = a.labels
        return bytes(out)

    p.alloc_code(build)
    return build.labels


def _expect(p, va, want: bytes, what):
    o = p.off(va - BASE)
    got = bytes(p.b[o:o + len(want)])
    assert got == want, f"display: unexpected bytes at {va:X} ({what}): {got.hex()}"
    return o


def _read_res(p, ds):
    """Current bytes of a resource (build.py may already have moved it into our section)."""
    fo = ds.get_file_offset()
    rva, size = struct.unpack_from("<II", p.b, fo)
    if rva >= p.sect_rva:
        return bytes(p.extra[rva - p.sect_rva:rva - p.sect_rva + size])
    return bytes(p.b[p.off(rva):p.off(rva) + size])


def _patch_menu(p, log):
    import resfmt
    for t in p.pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id != 4:
            continue
        for e in t.directory.entries:
            if e.id != 128:
                continue
            for lang in e.directory.entries:
                ds = lang.data.struct
                m = resfmt.parse_menu(_read_res(p, ds))
                opts = m["items"][2]
                assert opts.flags & resfmt.MF_POPUP and [c.id for c in opts.children][:3] == [32786, 32787, 0], \
                    "display: Options menu changed"
                last = opts.children[-1]
                last.flags &= ~resfmt.MF_END
                opts.children += [resfmt.MenuItem(0, 0, ""),
                                  resfmt.MenuItem(resfmt.MF_END, ID_FULLSCREEN, MENU_TEXT)]
                new = resfmt.build_menu(m)
                rva = p.alloc(new)
                struct.pack_into("<II", p.b, ds.get_file_offset(), rva, len(new))
                log.append("display: Options menu + Full Screen")


def patch_display(p, log):
    IAT.update({i.name.decode(): i.address for e in p.pe.DIRECTORY_ENTRY_IMPORT for i in e.imports if i.name})
    # the init code redirects three imports: their table lies in a read-only section here
    for sec in p.pe.sections:
        if sec.contains_rva(IAT["GetClientRect"] - BASE):
            struct.pack_into("<I", p.b, sec.get_file_offset() + 36, sec.Characteristics | 0x80000000)

    # 1. frame style: + WS_THICKFRAME | WS_MAXIMIZEBOX
    o = _expect(p, PRECREATE_STYLE, struct.pack("<I", 0x00CA8000), "PreCreateWindow style")
    struct.pack_into("<I", p.b, o, 0x00CF8000)

    g = _data(p)
    labels = _code(p, g)

    # 2. save-position: thiscall(rect) stub around normal_rect(hwnd, rect)
    def rect_stub(va):
        s = Asm(va)
        s.push_m((ESP, 4)); s.push_m((ECX, 0x1C)); s.call(labels["normal_rect"]); s.ret(4)
        return s.finish()
    stub = p.alloc_code(rect_stub)
    o = _expect(p, SAVE_POS_CALL, b"\xE8" + struct.pack("<i", RECT_WRAPPER - (SAVE_POS_CALL + 5)), "save-position call")
    struct.pack_into("<i", p.b, o + 1, stub - (SAVE_POS_CALL + 5))

    # 3. end of OnCreate: the replaced SetWindowLongA call, then init(this)
    def tail(va):
        s = Asm(va)
        s.call_m(IAT["SetWindowLongA"]); s.push_m((EBP, -0x18)); s.call(labels["init"]); s.jmp(ONCREATE_LAST_CALL + 6)
        return s.finish()
    cave = p.alloc_code(tail)
    o = _expect(p, ONCREATE_LAST_CALL, b"\xFF\x15" + struct.pack("<I", IAT["SetWindowLongA"]), "end of OnCreate")
    p.b[o:o + 6] = b"\xE9" + struct.pack("<i", cave - (ONCREATE_LAST_CALL + 5)) + b"\x90"

    # 4. library mode-2 blit -> our scaling wrapper
    o = _expect(p, BLIT_MODE2_IMM - 6, b"\xC7\x05" + struct.pack("<II", BLIT_PTR, BLIT_MODE2), "mode-2 blit")
    struct.pack_into("<I", p.b, o + 6, labels["blit"])

    # 5. frame limiter: GetTickCount (15.6 ms steps) -> timeGetTime (1 ms with timeBeginPeriod(1))
    for at in TICK_CALLS if TIMING else ():
        o = _expect(p, at, b"\xFF\x15" + struct.pack("<I", IAT["GetTickCount"]), "limiter GetTickCount")
        struct.pack_into("<I", p.b, o + 2, IAT["timeGetTime"])

    _patch_menu(p, log)
    log.append(f"display: scaling/full screen/timing patch; frame counter at {g['frames']:X}, "
               f"picture width at {g['pw']:X}, last mouse at {g['lastMouse']:X}, code {labels['tx']:X}-{labels['init']:X}")

