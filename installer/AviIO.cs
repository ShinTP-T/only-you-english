/*
 * AviIO.cs - minimal AVI 1.0 (RIFF 'AVI ') reader/writer for the installer.
 * Part of the Only You English Edition (unofficial fan translation). C# 5, .NET Framework 4, no dependencies.
 *
 * Reads hdrl (avih + strl/strh/strf/...), the movi chunk sequence (LIST 'rec ' flattened)
 * and idx1 flags. Writes a single-RIFF AVI 1.0 file with idx1. Files must stay below 1 GB.
 */
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace BistroEnglish.Video
{
    /// <summary>One data chunk of the movi list (e.g. '00dc', '01wb').</summary>
    public sealed class AviChunk
    {
        public string FourCC;   // 4 ASCII chars
        public byte[] Data;
        public uint IndexFlags; // idx1 dwFlags (AVIIF_KEYFRAME = 0x10)
        public int StreamIndex  // parsed from the first two chars ("00".."99"), -1 if not a stream chunk
        {
            get
            {
                if (FourCC == null || FourCC.Length != 4) return -1;
                char a = FourCC[0], b = FourCC[1];
                if (a < '0' || a > '9' || b < '0' || b > '9') return -1;
                return (a - '0') * 10 + (b - '0');
            }
        }
    }

    /// <summary>One stream header list (strl).</summary>
    public sealed class AviStream
    {
        public byte[] Strh;                 // 56 (or more) byte AVISTREAMHEADER body
        public byte[] Strf;                 // format: BITMAPINFOHEADER or WAVEFORMAT(EX)
        public List<KeyValuePair<string, byte[]>> Extra = new List<KeyValuePair<string, byte[]>>(); // strd, strn, ...

        public string FccType { get { return Encoding.ASCII.GetString(Strh, 0, 4); } }
        public string FccHandler { get { return Encoding.ASCII.GetString(Strh, 4, 4); } }
    }

    public sealed class AviFile
    {
        public const uint AVIIF_KEYFRAME = 0x10;
        public const uint AVIF_HASINDEX = 0x10;

        public byte[] Avih;                                   // 56 byte MainAVIHeader body
        public List<AviStream> Streams = new List<AviStream>();
        public List<AviChunk> Chunks = new List<AviChunk>(); // movi chunks in file order

        // ------------------------------------------------------------ helpers
        public static uint RdU32(byte[] b, int o) { return (uint)(b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)); }
        public static void WrU32(byte[] b, int o, uint v) { b[o] = (byte)v; b[o + 1] = (byte)(v >> 8); b[o + 2] = (byte)(v >> 16); b[o + 3] = (byte)(v >> 24); }
        static string Id(byte[] b, int o) { return Encoding.ASCII.GetString(b, o, 4); }

        public int Width { get { return (int)RdU32(Avih, 32); } }
        public int Height { get { return (int)RdU32(Avih, 36); } }
        public uint MicroSecPerFrame { get { return RdU32(Avih, 0); } }

        /// <summary>Index of the first stream with the given fccType ("vids"/"auds"), or -1.</summary>
        public int FindStream(string fccType)
        {
            for (int i = 0; i < Streams.Count; i++) if (Streams[i].FccType == fccType) return i;
            return -1;
        }

        // ------------------------------------------------------------ reading
        public static AviFile Read(string path)
        {
            return Parse(File.ReadAllBytes(path));
        }

        public static AviFile Parse(byte[] d)
        {
            if (d.Length < 12 || Id(d, 0) != "RIFF" || Id(d, 8) != "AVI ")
                throw new InvalidDataException("not a RIFF AVI file");
            AviFile f = new AviFile();
            long riffEnd = Math.Min((long)d.Length, 8L + RdU32(d, 4));
            int moviData = -1;      // offset of the 'movi' fourcc
            List<int> chunkOffsets = new List<int>();
            byte[] idx1 = null;
            int p = 12;
            while (p + 8 <= riffEnd)
            {
                string id = Id(d, p);
                int size = (int)RdU32(d, p + 4);
                if (p + 8L + size > d.Length) size = d.Length - p - 8; // tolerate truncation
                if (id == "LIST")
                {
                    string lt = Id(d, p + 8);
                    if (lt == "hdrl") ParseHdrl(f, d, p + 12, p + 8 + size);
                    else if (lt == "movi")
                    {
                        moviData = p + 8;
                        ParseMovi(f, d, p + 12, p + 8 + size, chunkOffsets);
                    }
                }
                else if (id == "idx1")
                {
                    idx1 = new byte[size];
                    Buffer.BlockCopy(d, p + 8, idx1, 0, size);
                }
                p += 8 + size + (size & 1);
            }
            if (f.Avih == null) throw new InvalidDataException("AVI has no avih header");
            if (moviData < 0) throw new InvalidDataException("AVI has no movi list");

            // idx1 flags: match entries to chunks by offset (relative to 'movi' or absolute)
            if (idx1 != null && idx1.Length >= 16)
            {
                Dictionary<int, int> byPos = new Dictionary<int, int>();
                for (int i = 0; i < chunkOffsets.Count; i++) byPos[chunkOffsets[i]] = i;
                int n = idx1.Length / 16;
                uint firstOff = RdU32(idx1, 8);
                int bas = byPos.ContainsKey((int)firstOff) ? 0 : moviData; // absolute vs relative offsets
                for (int i = 0; i < n; i++)
                {
                    int pos = (int)RdU32(idx1, i * 16 + 8) + bas;
                    int ci;
                    if (byPos.TryGetValue(pos, out ci)) f.Chunks[ci].IndexFlags = RdU32(idx1, i * 16 + 4);
                }
            }
            else
            {
                foreach (AviChunk c in f.Chunks) c.IndexFlags = AVIIF_KEYFRAME;
            }
            return f;
        }

        static void ParseHdrl(AviFile f, byte[] d, int p, int end)
        {
            while (p + 8 <= end)
            {
                string id = Id(d, p);
                int size = (int)RdU32(d, p + 4);
                if (id == "avih") f.Avih = Sub(d, p + 8, size);
                else if (id == "LIST" && Id(d, p + 8) == "strl")
                {
                    AviStream s = new AviStream();
                    int q = p + 12, qe = p + 8 + size;
                    while (q + 8 <= qe)
                    {
                        string cid = Id(d, q);
                        int cs = (int)RdU32(d, q + 4);
                        byte[] body = Sub(d, q + 8, cs);
                        if (cid == "strh") s.Strh = body;
                        else if (cid == "strf") s.Strf = body;
                        else if (cid != "JUNK") s.Extra.Add(new KeyValuePair<string, byte[]>(cid, body));
                        q += 8 + cs + (cs & 1);
                    }
                    if (s.Strh == null || s.Strh.Length < 48) throw new InvalidDataException("bad strh");
                    f.Streams.Add(s);
                }
                p += 8 + size + (size & 1);
            }
        }

        static void ParseMovi(AviFile f, byte[] d, int p, int end, List<int> offsets)
        {
            while (p + 8 <= end)
            {
                string id = Id(d, p);
                int size = (int)RdU32(d, p + 4);
                if (p + 8L + size > end) size = Math.Max(0, end - p - 8);
                if (id == "LIST")
                {
                    ParseMovi(f, d, p + 12, p + 8 + size, offsets); // 'rec ' lists
                }
                else if (id != "JUNK")
                {
                    AviChunk c = new AviChunk();
                    c.FourCC = id;
                    c.Data = Sub(d, p + 8, size);
                    f.Chunks.Add(c);
                    offsets.Add(p);
                }
                p += 8 + size + (size & 1);
            }
        }

        static byte[] Sub(byte[] d, int o, int n)
        {
            byte[] r = new byte[n];
            Buffer.BlockCopy(d, o, r, 0, n);
            return r;
        }

        // ------------------------------------------------------------ writing
        /// <summary>
        /// Write as AVI 1.0: RIFF('AVI ' LIST('hdrl' avih strl*) LIST('movi' chunks) idx1).
        /// avih fields dwTotalFrames, dwSuggestedBufferSize, dwMaxBytesPerSec and the video stream's
        /// dwSuggestedBufferSize are recomputed; everything else is written as given.
        /// </summary>
        public void Write(string path)
        {
            using (FileStream fs = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 16))
                Write(fs);
        }

        public void Write(Stream output)
        {
            // recompute sizes
            uint maxChunk = 0;
            uint[] maxPerStream = new uint[Streams.Count];
            long[] bytesPerStream = new long[Streams.Count];
            int videoFrames = 0;
            int vids = FindStream("vids");
            foreach (AviChunk c in Chunks)
            {
                uint n = (uint)c.Data.Length;
                if (n > maxChunk) maxChunk = n;
                int si = c.StreamIndex;
                if (si >= 0 && si < Streams.Count)
                {
                    if (n > maxPerStream[si]) maxPerStream[si] = n;
                    bytesPerStream[si] += n;
                    if (si == vids) videoFrames++;
                }
            }
            byte[] avih = (byte[])Avih.Clone();
            double seconds = MicroSecPerFrame * (double)Math.Max(1, videoFrames) / 1e6;
            long total = 0; foreach (long b in bytesPerStream) total += b;
            WrU32(avih, 4, (uint)Math.Min(uint.MaxValue, Math.Ceiling(total / Math.Max(seconds, 1e-3))));
            WrU32(avih, 12, RdU32(avih, 12) | AVIF_HASINDEX);
            if (vids >= 0) WrU32(avih, 16, (uint)videoFrames);
            WrU32(avih, 24, (uint)Streams.Count);
            WrU32(avih, 28, maxChunk);

            MemoryStream hdrl = new MemoryStream();
            WriteChunk(hdrl, "avih", avih);
            for (int i = 0; i < Streams.Count; i++)
            {
                AviStream s = Streams[i];
                byte[] strh = (byte[])s.Strh.Clone();
                if (i == vids) WrU32(strh, 36, maxPerStream[i]); // other stream headers stay byte-identical
                MemoryStream strl = new MemoryStream();
                WriteChunk(strl, "strh", strh);
                WriteChunk(strl, "strf", s.Strf);
                foreach (KeyValuePair<string, byte[]> kv in s.Extra) WriteChunk(strl, kv.Key, kv.Value);
                WriteList(hdrl, "strl", strl.ToArray());
            }

            long moviSize = 4;
            foreach (AviChunk c in Chunks) moviSize += 8 + c.Data.Length + (c.Data.Length & 1);
            long idxSize = 16L * Chunks.Count;
            long riffSize = 4 + (8 + hdrl.Length + 4) + (8 + moviSize) + (8 + idxSize);
            if (riffSize > 0x40000000L)
                throw new IOException("output would exceed 1 GB; AVI 1.0 writer refuses (lower the quality)");

            BinaryWriter w = new BinaryWriter(output);
            w.Write(Encoding.ASCII.GetBytes("RIFF")); w.Write((uint)riffSize); w.Write(Encoding.ASCII.GetBytes("AVI "));
            WriteList(output, "hdrl", hdrl.ToArray());
            w.Write(Encoding.ASCII.GetBytes("LIST")); w.Write((uint)moviSize); w.Write(Encoding.ASCII.GetBytes("movi"));
            byte[] idx = new byte[idxSize];
            uint rel = 4; // offset relative to the 'movi' fourcc
            for (int i = 0; i < Chunks.Count; i++)
            {
                AviChunk c = Chunks[i];
                byte[] id = Encoding.ASCII.GetBytes(c.FourCC);
                w.Write(id); w.Write((uint)c.Data.Length); w.Write(c.Data);
                if ((c.Data.Length & 1) != 0) w.Write((byte)0);
                Buffer.BlockCopy(id, 0, idx, i * 16, 4);
                WrU32(idx, i * 16 + 4, c.IndexFlags);
                WrU32(idx, i * 16 + 8, rel);
                WrU32(idx, i * 16 + 12, (uint)c.Data.Length);
                rel += (uint)(8 + c.Data.Length + (c.Data.Length & 1));
            }
            w.Write(Encoding.ASCII.GetBytes("idx1")); w.Write((uint)idxSize); w.Write(idx);
            w.Flush();
        }

        static void WriteChunk(Stream s, string id, byte[] body)
        {
            BinaryWriter w = new BinaryWriter(s);
            w.Write(Encoding.ASCII.GetBytes(id)); w.Write((uint)body.Length); w.Write(body);
            if ((body.Length & 1) != 0) w.Write((byte)0);
            w.Flush();
        }

        static void WriteList(Stream s, string type, byte[] body)
        {
            BinaryWriter w = new BinaryWriter(s);
            w.Write(Encoding.ASCII.GetBytes("LIST")); w.Write((uint)(body.Length + 4)); w.Write(Encoding.ASCII.GetBytes(type));
            w.Write(body);
            w.Flush();
        }
    }
}
