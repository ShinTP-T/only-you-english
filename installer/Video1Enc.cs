/*
 * Video1Enc.cs - Microsoft Video 1 ('CRAM'/'MSVC') 16-bit encoder for the installer.
 * Part of the Only You English Edition (unofficial fan translation). Original code; C# 5, .NET Framework 4.
 *
 * Bitstream (16-bit RGB555 variant), as decoded by msvidc32.dll and FFmpeg's msvideo1.c:
 *   The frame is a sequence of 4x4 blocks, block rows bottom-up, blocks left to right; inside a
 *   block pixel 0 is the bottom-left pixel and pixel 15 the top-right (rows bottom-up).
 *   Each block starts with a 16-bit little-endian word W = (byte_b << 8) | byte_a:
 *     byte_b in 0x84..0x87      skip: ((byte_b - 0x84) << 8 | byte_a) blocks (1..1023) unchanged
 *     byte_b <  0x80            W = 16 flag bits, then colour A, colour B (RGB555 words).
 *                               If bit 15 of A is set: 8-colour block, 6 more colours follow
 *                               (two per 2x2 quadrant: BL, BR, TL, TR); flag set = first colour
 *                               of the pair, clear = second.
 *     otherwise                 1-colour block, colour = W & 0x7FFF.
 *   Because byte_b must be < 0x80 for flag blocks, flag bit 15 must be clear (encoder swaps the
 *   pair and inverts the bits when needed). 1-colour colours whose high byte is 4..7 collide with
 *   the skip code and are sent as a 2-colour block instead.
 *
 * Mode decision is rate-distortion: cost = SSE (8-bit RGB) + Lambda * bytes, exact with pruning.
 */
using System;
using System.IO;

namespace BistroEnglish.Video
{
    public sealed class Video1Options
    {
        /// <summary>Rate-distortion trade-off: SSE units per output byte. Lower = higher quality, bigger file.</summary>
        public double Lambda = 40;
        /// <summary>Force a keyframe (no skip blocks) every N frames; 0 = only the first frame.</summary>
        public int KeyframeInterval = 50;
    }

    public sealed class Video1Encoder
    {
        readonly int width, height, bw, bh;
        readonly Video1Options opt;
        readonly ushort[] recon;   // top-down RGB555 reconstruction (what the decoder shows)
        bool haveRecon;
        int frameCount;

        static readonly byte[] Exp5 = new byte[32];   // 5-bit -> 8-bit
        static readonly byte[] Q5 = new byte[256];    // 8-bit -> nearest 5-bit

        static Video1Encoder()
        {
            for (int i = 0; i < 32; i++) Exp5[i] = (byte)((i << 3) | (i >> 2));
            for (int v = 0; v < 256; v++)
            {
                int best = 0, bd = int.MaxValue;
                for (int i = 0; i < 32; i++) { int d = Math.Abs(Exp5[i] - v); if (d < bd) { bd = d; best = i; } }
                Q5[v] = (byte)best;
            }
        }

        public int Width { get { return width; } }
        public int Height { get { return height; } }

        /// <summary>Top-down RGB555 image of the last encoded frame, exactly as a decoder reproduces it.</summary>
        public ushort[] Reconstruction { get { return recon; } }

        public Video1Encoder(int width, int height, Video1Options options)
        {
            if (width <= 0 || height <= 0 || (width & 3) != 0 || (height & 3) != 0)
                throw new ArgumentException("Video 1 needs dimensions that are multiples of 4");
            this.width = width; this.height = height;
            bw = width / 4; bh = height / 4;
            opt = options ?? new Video1Options();
            recon = new ushort[width * height];
        }

        /// <summary>Expand an RGB555 word to 8-bit R, G, B (bit replication).</summary>
        public static void Expand555(int c, out int r, out int g, out int b)
        {
            r = Exp5[(c >> 10) & 31]; g = Exp5[(c >> 5) & 31]; b = Exp5[c & 31];
        }

        // per-block scratch
        readonly int[] pr = new int[16], pg = new int[16], pb = new int[16];

        /// <summary>
        /// Encode one frame. rgb = top-down packed R,G,B bytes (width*height*3).
        /// Returns the compressed chunk; isKey tells whether the frame is independently decodable.
        /// </summary>
        public byte[] EncodeFrame(byte[] rgb, bool forceKey, out bool isKey)
        {
            if (rgb == null || rgb.Length < width * height * 3) throw new ArgumentException("rgb buffer too small");
            isKey = forceKey || !haveRecon ||
                    (opt.KeyframeInterval > 0 && frameCount % opt.KeyframeInterval == 0);
            frameCount++;
            double lambda = opt.Lambda;
            MemoryStream ms = new MemoryStream(bw * bh * 6);
            int skipRun = 0;

            int[] mask8 = new int[1];
            ushort[] col8 = new ushort[8];

            for (int br = 0; br < bh; br++)
            {
                for (int bx = 0; bx < bw; bx++)
                {
                    // gather pixels in bitstream order
                    for (int j = 0; j < 4; j++)
                    {
                        int y = height - 1 - (br * 4 + j);
                        int o = (y * width + bx * 4) * 3;
                        for (int i = 0; i < 4; i++, o += 3)
                        {
                            int k = j * 4 + i;
                            pr[k] = rgb[o]; pg[k] = rgb[o + 1]; pb[k] = rgb[o + 2];
                        }
                    }

                    double bestCost = double.MaxValue;
                    int mode = -1; // 0 skip, 1 one colour, 2 two colours, 8 eight colours
                    int c1 = 0, ca2 = 0, cb2 = 0, m2 = 0;

                    if (!isKey)
                    {
                        long e = 0;
                        for (int j = 0; j < 4; j++)
                        {
                            int ro = (height - 1 - (br * 4 + j)) * width + bx * 4;
                            for (int i = 0; i < 4; i++)
                            {
                                int c = recon[ro + i], k = j * 4 + i;
                                int dr = Exp5[(c >> 10) & 31] - pr[k], dg = Exp5[(c >> 5) & 31] - pg[k], db = Exp5[c & 31] - pb[k];
                                e += dr * dr + dg * dg + db * db;
                            }
                        }
                        bestCost = e + lambda * 0.05; mode = 0;
                        if (bestCost <= 2 * lambda) goto decided;
                    }

                    // one colour
                    int sr = 0, sg = 0, sb = 0;
                    for (int k = 0; k < 16; k++) { sr += pr[k]; sg += pg[k]; sb += pb[k]; }
                    c1 = Pack((sr + 8) >> 4, (sg + 8) >> 4, (sb + 8) >> 4);
                    long e1 = ErrOne(c1, 0, 16);
                    bool c1Collides = ((c1 >> 8) & 0x7C) == 0x04; // high byte 4..7 -> needs a 6-byte block
                    double cost1 = e1 + lambda * (c1Collides ? 6 : 2);
                    if (cost1 < bestCost) { bestCost = cost1; mode = 1; }
                    if (bestCost <= 6 * lambda) goto decided;

                    // two colours
                    long e2 = TwoMeans(0xFFFF, out ca2, out cb2, out m2);
                    double cost2 = e2 + lambda * 6;
                    if (cost2 < bestCost) { bestCost = cost2; mode = 2; }
                    if (bestCost <= 18 * lambda) goto decided;

                    // eight colours: quadrants BL, BR, TL, TR
                    {
                        long e8 = 0; int m8 = 0;
                        for (int q = 0; q < 4; q++)
                        {
                            int qm = QuadMask(q);
                            int a, b, m;
                            e8 += TwoMeans(qm, out a, out b, out m);
                            col8[q * 2] = (ushort)a; col8[q * 2 + 1] = (ushort)b;
                            m8 |= m;
                        }
                        double cost8 = e8 + lambda * 18;
                        if (cost8 < bestCost) { bestCost = cost8; mode = 8; mask8[0] = m8; }
                    }

                decided:
                    if (mode == 0)
                    {
                        skipRun++;
                        if (skipRun == 1023) { FlushSkip(ms, skipRun); skipRun = 0; }
                        continue;
                    }
                    if (skipRun > 0) { FlushSkip(ms, skipRun); skipRun = 0; }

                    if (mode == 1)
                    {
                        int hi = (c1 >> 8) & 0x7F;
                        if ((hi & 0x7C) == 0x04)
                        {
                            // collides with the skip code: send as 2-colour block with both colours equal
                            WriteU16(ms, 0); WriteU16(ms, c1); WriteU16(ms, c1);
                        }
                        else WriteU16(ms, c1 | 0x8000);
                        StoreSolid(br, bx, c1);
                    }
                    else if (mode == 2)
                    {
                        // flag bit set = colour A
                        int flags = m2, a = ca2, b = cb2;
                        if ((flags & 0x8000) != 0) { flags ^= 0xFFFF; int t = a; a = b; b = t; }
                        WriteU16(ms, flags); WriteU16(ms, a & 0x7FFF); WriteU16(ms, b & 0x7FFF);
                        StoreTwo(br, bx, flags, a, b);
                    }
                    else
                    {
                        int flags = mask8[0];
                        if ((flags & 0x8000) != 0)
                        {
                            flags ^= QuadMask(3);
                            ushort t = col8[6]; col8[6] = col8[7]; col8[7] = t;
                        }
                        WriteU16(ms, flags);
                        WriteU16(ms, (col8[0] & 0x7FFF) | 0x8000);
                        for (int i = 1; i < 8; i++) WriteU16(ms, col8[i] & 0x7FFF);
                        StoreEight(br, bx, flags, col8);
                    }
                }
            }
            if (skipRun > 0) FlushSkip(ms, skipRun);
            haveRecon = true;
            return ms.ToArray();
        }

        static int Pack(int r, int g, int b)
        {
            return (Q5[Clamp(r)] << 10) | (Q5[Clamp(g)] << 5) | Q5[Clamp(b)];
        }
        static int Clamp(int v) { return v < 0 ? 0 : (v > 255 ? 255 : v); }

        /// <summary>Pixel mask of quadrant q (0 BL, 1 BR, 2 TL, 3 TR) in bitstream pixel order.</summary>
        static int QuadMask(int q)
        {
            int x0 = (q & 1) * 2, y0 = (q >> 1) * 2, m = 0;
            for (int j = y0; j < y0 + 2; j++)
                for (int i = x0; i < x0 + 2; i++) m |= 1 << (j * 4 + i);
            return m;
        }

        long ErrOne(int c, int first, int count)
        {
            int r = Exp5[(c >> 10) & 31], g = Exp5[(c >> 5) & 31], b = Exp5[c & 31];
            long e = 0;
            for (int k = first; k < first + count; k++)
            {
                int dr = pr[k] - r, dg = pg[k] - g, db = pb[k] - b;
                e += dr * dr + dg * dg + db * db;
            }
            return e;
        }

        /// <summary>
        /// 2-means over the pixels in 'set' (bit mask). Returns SSE with quantized colours; mask has
        /// a bit set for pixels that use colour A.
        /// </summary>
        long TwoMeans(int set, out int colA, out int colB, out int mask)
        {
            // init: pixel farthest from the mean, then the pixel farthest from that one
            int n = 0, sr = 0, sg = 0, sb = 0;
            for (int k = 0; k < 16; k++) if ((set >> k & 1) != 0) { n++; sr += pr[k]; sg += pg[k]; sb += pb[k]; }
            double mr = (double)sr / n, mg = (double)sg / n, mb = (double)sb / n;
            int pA = -1; double dBest = -1;
            for (int k = 0; k < 16; k++)
            {
                if ((set >> k & 1) == 0) continue;
                double d = (pr[k] - mr) * (pr[k] - mr) + (pg[k] - mg) * (pg[k] - mg) + (pb[k] - mb) * (pb[k] - mb);
                if (d > dBest) { dBest = d; pA = k; }
            }
            int pB = pA; int dB = -1;
            for (int k = 0; k < 16; k++)
            {
                if ((set >> k & 1) == 0) continue;
                int dr = pr[k] - pr[pA], dg = pg[k] - pg[pA], db = pb[k] - pb[pA];
                int d = dr * dr + dg * dg + db * db;
                if (d > dB) { dB = d; pB = k; }
            }
            double ar = pr[pA], ag = pg[pA], ab = pb[pA];
            double br_ = pr[pB], bg = pg[pB], bb = pb[pB];
            int m = 0;
            for (int it = 0; it < 4; it++)
            {
                int nm = 0, na = 0, nb = 0;
                double tar = 0, tag = 0, tab = 0, tbr = 0, tbg = 0, tbb = 0;
                for (int k = 0; k < 16; k++)
                {
                    if ((set >> k & 1) == 0) continue;
                    double da = (pr[k] - ar) * (pr[k] - ar) + (pg[k] - ag) * (pg[k] - ag) + (pb[k] - ab) * (pb[k] - ab);
                    double db = (pr[k] - br_) * (pr[k] - br_) + (pg[k] - bg) * (pg[k] - bg) + (pb[k] - bb) * (pb[k] - bb);
                    if (da <= db) { nm |= 1 << k; na++; tar += pr[k]; tag += pg[k]; tab += pb[k]; }
                    else { nb++; tbr += pr[k]; tbg += pg[k]; tbb += pb[k]; }
                }
                if (na > 0) { ar = tar / na; ag = tag / na; ab = tab / na; }
                if (nb > 0) { br_ = tbr / nb; bg = tbg / nb; bb = tbb / nb; }
                if (nm == m && it > 0) break;
                m = nm;
            }
            colA = Pack((int)Math.Round(ar), (int)Math.Round(ag), (int)Math.Round(ab));
            colB = Pack((int)Math.Round(br_), (int)Math.Round(bg), (int)Math.Round(bb));
            // final assignment with the quantized colours
            int qar = Exp5[(colA >> 10) & 31], qag = Exp5[(colA >> 5) & 31], qab = Exp5[colA & 31];
            int qbr = Exp5[(colB >> 10) & 31], qbg = Exp5[(colB >> 5) & 31], qbb = Exp5[colB & 31];
            long e = 0; mask = 0;
            for (int k = 0; k < 16; k++)
            {
                if ((set >> k & 1) == 0) continue;
                int d1r = pr[k] - qar, d1g = pg[k] - qag, d1b = pb[k] - qab;
                int d2r = pr[k] - qbr, d2g = pg[k] - qbg, d2b = pb[k] - qbb;
                int ea = d1r * d1r + d1g * d1g + d1b * d1b, eb = d2r * d2r + d2g * d2g + d2b * d2b;
                if (ea <= eb) { mask |= 1 << k; e += ea; } else e += eb;
            }
            return e;
        }

        static void WriteU16(MemoryStream ms, int v) { ms.WriteByte((byte)v); ms.WriteByte((byte)(v >> 8)); }

        static void FlushSkip(MemoryStream ms, int n)
        {
            // n in 1..1023
            ms.WriteByte((byte)(n & 0xFF));
            ms.WriteByte((byte)(0x84 + (n >> 8)));
        }

        int PixIndex(int br, int bx, int k) // bitstream pixel k -> recon index
        {
            int j = k >> 2, i = k & 3;
            return (height - 1 - (br * 4 + j)) * width + bx * 4 + i;
        }

        void StoreSolid(int br, int bx, int c)
        {
            for (int k = 0; k < 16; k++) recon[PixIndex(br, bx, k)] = (ushort)(c & 0x7FFF);
        }

        void StoreTwo(int br, int bx, int flags, int a, int b)
        {
            for (int k = 0; k < 16; k++) recon[PixIndex(br, bx, k)] = (ushort)(((flags >> k & 1) != 0 ? a : b) & 0x7FFF);
        }

        void StoreEight(int br, int bx, int flags, ushort[] col)
        {
            for (int k = 0; k < 16; k++)
            {
                int j = k >> 2, i = k & 3;
                int q = ((j & 2) << 1) + (i & 2);
                recon[PixIndex(br, bx, k)] = (ushort)(col[q + ((flags >> k & 1) != 0 ? 0 : 1)] & 0x7FFF);
            }
        }

        // ------------------------------------------------------------ format helpers
        /// <summary>BITMAPINFOHEADER (40 bytes) for a 16-bit Video 1 stream.</summary>
        public static byte[] MakeBitmapInfoHeader(int width, int height)
        {
            byte[] b = new byte[40];
            AviFile.WrU32(b, 0, 40);
            AviFile.WrU32(b, 4, (uint)width);
            AviFile.WrU32(b, 8, (uint)height);
            b[12] = 1;            // planes
            b[14] = 16;           // bit count
            b[16] = (byte)'C'; b[17] = (byte)'R'; b[18] = (byte)'A'; b[19] = (byte)'M';
            AviFile.WrU32(b, 20, (uint)(width * height * 2));
            return b;
        }
    }
}
