"""Minimal PE patcher: in-place writes plus a new section for grown data."""
import struct

import pefile

BASE = 0x400000
NEW_SECTION = b".rtxt"


class PE:
    def __init__(self, data: bytes):
        self.b = bytearray(data)
        self.pe = pefile.PE(data=bytes(data))
        self.extra = bytearray()  # content of the new section
        self.has_code = False      # set by alloc_code: the section is then also executable
        oh = self.pe.OPTIONAL_HEADER
        last = self.pe.sections[-1]
        self.sect_rva = (last.VirtualAddress + last.Misc_VirtualSize + oh.SectionAlignment - 1) & ~(oh.SectionAlignment - 1)

    def alloc(self, data: bytes, align=4) -> int:
        """Place bytes in the new section, return their RVA."""
        while len(self.extra) % align:
            self.extra += b"\0"
        rva = self.sect_rva + len(self.extra)
        self.extra += data
        return rva

    def alloc_code(self, build) -> int:
        """Place code in the new section; build(va) -> bytes (so rel32 operands can be computed). Returns the VA."""
        while len(self.extra) % 16:
            self.extra += b"\xcc"
        va = BASE + self.sect_rva + len(self.extra)
        self.extra += build(va)
        self.has_code = True
        return va

    def off(self, rva):
        return self.pe.get_offset_from_rva(rva)

    def finish(self) -> bytes:
        pe, oh = self.pe, self.pe.OPTIONAL_HEADER
        fa, sa = oh.FileAlignment, oh.SectionAlignment
        if not self.extra:
            return bytes(self.b)
        hdr_off = pe.sections[-1].get_file_offset() + 40
        if hdr_off + 40 > pe.sections[0].PointerToRawData:
            raise SystemExit("no room for a section header")
        raw_ptr = (len(self.b) + fa - 1) & ~(fa - 1)
        raw = bytes(self.extra) + b"\0" * (-len(self.extra) % fa)
        hdr = struct.pack("<8sIIIIIIHHI", NEW_SECTION, len(self.extra), self.sect_rva, len(raw), raw_ptr,
                          0, 0, 0, 0, 0xE0000060 if self.has_code else 0xC0000040)  # (code,) data, r/w(/x)
        self.b[hdr_off:hdr_off + 40] = hdr
        self.b += b"\0" * (raw_ptr - len(self.b)) + raw
        fh = pe.FILE_HEADER.get_file_offset()
        struct.pack_into("<H", self.b, fh + 2, pe.FILE_HEADER.NumberOfSections + 1)
        size_image = (self.sect_rva + len(self.extra) + sa - 1) & ~(sa - 1)
        struct.pack_into("<I", self.b, oh.get_file_offset() + 56, size_image)
        return bytes(self.b)
