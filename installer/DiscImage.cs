// Reads the files of a CD image (raw 2352-byte sectors: .img, .bin; or plain 2048-byte sectors: .iso). C# 5.
// Only what Setup needs: the primary ISO 9660 tree as a list of (path, first sector, size). Nothing here
// trusts the volume size, and entries that don't fit in the image are left out.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace OnlyYouSetup
{
    public class DiscEntry { public string Path; public long Sector; public long Size; }

    public sealed class DiscImage : IDisposable
    {
        readonly FileStream fs;
        readonly int raw, skip;
        readonly long sectors;
        public readonly List<DiscEntry> Files = new List<DiscEntry>();

        DiscImage(FileStream f, int sectorSize, int dataOffset)
        {
            fs = f; raw = sectorSize; skip = dataOffset; sectors = f.Length / sectorSize;
        }

        public void Dispose() { fs.Dispose(); }

        /// <summary>null if the file is not a readable CD image.</summary>
        public static DiscImage Open(string path)
        {
            FileStream f = null;
            try
            {
                f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
                byte[] head = new byte[16];
                if (f.Length < 2352 * 20 || f.Read(head, 0, 16) != 16) { f.Dispose(); return null; }
                bool sync = head[0] == 0 && head[11] == 0;
                for (int i = 1; i < 11 && sync; i++) sync = head[i] == 0xFF;
                DiscImage d = sync ? new DiscImage(f, 2352, head[15] == 2 ? 24 : 16) : new DiscImage(f, 2048, 0);
                byte[] vd = d.Read(16, 2048);
                if (vd == null || vd[0] != 1 || Encoding.ASCII.GetString(vd, 1, 5) != "CD001") { f.Dispose(); return null; }
                d.Walk(Le(vd, 156 + 2), Le(vd, 156 + 10), "", 0);
                return d;
            }
            catch (Exception) { if (f != null) f.Dispose(); return null; }
        }

        static long Le(byte[] b, int o) { return (uint)(b[o] | b[o + 1] << 8 | b[o + 2] << 16 | b[o + 3] << 24); }

        void Walk(long sector, long size, string prefix, int depth)
        {
            if (depth > 10 || size > 4 << 20) return;
            byte[] d = Read(sector, size);
            if (d == null) return;
            int p = 0;
            while (p < d.Length)
            {
                int len = d[p];
                if (len == 0) { p = (p / 2048 + 1) * 2048; continue; }
                if (len < 34 || p + len > d.Length) return;
                int nl = d[p + 32];
                long s = Le(d, p + 2), z = Le(d, p + 10);
                bool self = nl == 1 && d[p + 33] <= 1;
                string name = Encoding.ASCII.GetString(d, p + 33, Math.Min(nl, len - 33)).Split(';')[0];
                if (!self)
                {
                    if ((d[p + 25] & 2) != 0) Walk(s, z, prefix + name + "\\", depth + 1);
                    else if (s + (z + 2047) / 2048 <= sectors) Files.Add(new DiscEntry { Path = prefix + name, Sector = s, Size = z });
                }
                p += len;
            }
        }

        /// <summary>size bytes from the start of a sector, or null if they are not all in the image.</summary>
        public byte[] Read(long sector, long size)
        {
            if (sector < 0 || size < 0 || sector + (size + 2047) / 2048 > sectors) return null;
            byte[] res = new byte[size];
            int n = (int)((size + 2047) / 2048);
            lock (fs)
            {
                byte[] buf = new byte[(long)n * raw];
                fs.Position = sector * raw;
                int got = 0;
                while (got < buf.Length)
                {
                    int r = fs.Read(buf, got, buf.Length - got);
                    if (r <= 0) return null;
                    got += r;
                }
                for (int i = 0; i < n; i++)
                    Buffer.BlockCopy(buf, i * raw + skip, res, i * 2048, (int)Math.Min(2048, size - (long)i * 2048));
            }
            return res;
        }
    }
}
