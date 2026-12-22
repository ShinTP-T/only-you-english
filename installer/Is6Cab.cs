// Reads the InstallShield 6 cabinets on the game's disc (data1.hdr + data1.cab, data2.cab). C# 5.
// The same format notes as tools/extract/is6cab.py. Only what Setup needs: the packed files as a list, and their
// expanded bytes checked against the MD5 in the header. Files the header lists as unpacked at offset 0 lie loose on the
// disc (the game's program is one), so Setup meets them as ordinary files and they are left out here.
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;

namespace OnlyYouSetup
{
    public class CabEntry { public string Path; public long Size, Packed, Offset; public int Volume; public byte[] Md5; }

    public sealed class Is6Cab
    {
        const int DescriptorSize = 0x57;
        readonly byte[] d;
        public readonly List<CabEntry> Files = new List<CabEntry>();

        Is6Cab(byte[] header) { d = header; }

        /// <summary>null if the bytes are not a version 6 cabinet header.</summary>
        public static Is6Cab Open(byte[] header)
        {
            try
            {
                if (header == null || header.Length < 0x400 || Encoding.ASCII.GetString(header, 0, 4) != "ISc(") return null;
                Is6Cab c = new Is6Cab(header);
                if ((c.U32(4) >> 12 & 0xF) != 6) return null;
                c.ReadFiles();
                return c;
            }
            catch (Exception) { return null; }      // damaged: offsets outside the header
        }

        long U32(long o) { return BitConverter.ToUInt32(d, checked((int)o)); }

        string Str(long o)
        {
            int e = Array.IndexOf(d, (byte)0, checked((int)o));
            return Encoding.ASCII.GetString(d, (int)o, e - (int)o);     // names are only shown, never used to write
        }

        void ReadFiles()
        {
            long cd = U32(12), ft = cd + U32(cd + 0x0C), dirs = U32(cd + 0x1C), count = U32(cd + 0x28);
            long table = ft + U32(cd + 0x2C);
            for (long i = 0; i < count; i++)
            {
                int o = checked((int)(table + i * DescriptorSize));
                int flags = BitConverter.ToUInt16(d, o);
                // 1 split over volumes, 2 obfuscated, 8 unused entry: not on this disc or no file
                if ((flags & 11) != 0 || (flags & 4) == 0) continue;
                long name = U32(o + 58);
                int dir = BitConverter.ToUInt16(d, o + 62);
                CabEntry e = new CabEntry
                {
                    Size = BitConverter.ToInt64(d, o + 2), Packed = BitConverter.ToInt64(d, o + 10),
                    Offset = BitConverter.ToInt64(d, o + 18), Volume = BitConverter.ToUInt16(d, o + 0x55), Md5 = new byte[16]
                };
                if (name == 0 || dir >= dirs || e.Size <= 0) continue;
                Buffer.BlockCopy(d, o + 26, e.Md5, 0, 16);
                string folder = Str(ft + U32(ft + 4 * dir));
                e.Path = (folder.Length > 0 ? folder + "\\" : "") + Str(ft + name);
                Files.Add(e);
            }
        }

        /// <summary>The expanded file, or null if the volume is damaged. volume: the bytes of data(e.Volume).cab.</summary>
        public static byte[] Expand(CabEntry e, byte[] volume)
        {
            if (volume == null || e.Offset < 0 || e.Packed < 0 || e.Offset > volume.Length - e.Packed || e.Size > 256 << 20) return null;
            byte[] res = new byte[e.Size];
            int at = 0, p = (int)e.Offset, end = (int)(e.Offset + e.Packed);
            try
            {
                while (p < end)         // runs of (u16 length, raw-deflate block)
                {
                    int n = volume[p] | volume[p + 1] << 8;
                    if (n == 0 || p + 2 + n > end) return null;
                    using (DeflateStream z = new DeflateStream(new MemoryStream(volume, p + 2, n), CompressionMode.Decompress))
                    {
                        int r;
                        while (at < res.Length && (r = z.Read(res, at, res.Length - at)) > 0) at += r;
                    }
                    p += 2 + n;
                }
            }
            catch (Exception) { return null; }
            if (at != res.Length) return null;
            using (MD5 md5 = MD5.Create())
            {
                byte[] h = md5.ComputeHash(res);
                for (int i = 0; i < 16; i++) if (h[i] != e.Md5[i]) return null;
            }
            return res;
        }
    }
}
