/*
 * MovieConvert.cs - converts the game's movies (Indeo 3, or Microsoft Video 1) into a Microsoft Video 1
 * AVI that stock Windows (msvidc32.dll) can play. Audio and all other chunks are copied unchanged.
 * Part of Bistro 2 English (unofficial fan translation). C# 5, .NET Framework 4.
 *
 * Needs: Indeo3.cs (LGPL-2.1, port of FFmpeg), Video1Enc.cs, Video1Dec.cs, AviIO.cs, MovieEdits.cs.
 */
using System;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace BistroEnglish.Video
{
    public sealed class MovieConvertResult
    {
        public int VideoFrames;
        public int KeyFrames;
        public int NullFrames;        // empty / sync Indeo frames (previous picture repeated)
        public long InputBytes;
        public long OutputBytes;
        public TimeSpan Elapsed;
    }

    public static class IndeoMovieConverter
    {
        /// <summary>True if the AVI's first video stream is Indeo 3 (IV31/IV32).</summary>
        public static bool IsIndeo3(string aviPath)
        {
            AviFile f = AviFile.Read(aviPath);
            int v = f.FindStream("vids");
            return v >= 0 && IsIndeo3Format(f.Streams[v].Strf);
        }

        internal static bool IsIndeo3Format(byte[] bih)
        {
            if (bih == null || bih.Length < 20) return false;
            string c = Encoding.ASCII.GetString(bih, 16, 4).ToUpperInvariant();
            return c == "IV31" || c == "IV32";
        }

        /// <summary>
        /// Convert inPath (Indeo 3 or Video 1 AVI) to outPath (Video 1 AVI). The output is written to a temporary
        /// file next to outPath and renamed at the end, so outPath is never left half-written.
        /// progress(frameDone, frameTotal) may be null.
        /// </summary>
        public static MovieConvertResult Convert(string inPath, string outPath, Video1Options options,
                                                 Action<int, int> progress)
        {
            return Convert(inPath, outPath, options, null, progress);
        }

        /// <summary>The same, with English lettering drawn into the frames (edit may be null).</summary>
        public static MovieConvertResult Convert(string inPath, string outPath, Video1Options options, MovieEdit edit,
                                                 Action<int, int> progress)
        {
            Stopwatch sw = Stopwatch.StartNew();
            MovieConvertResult res = new MovieConvertResult();
            res.InputBytes = new FileInfo(inPath).Length;
            AviFile avi = AviFile.Read(inPath);
            int vs = avi.FindStream("vids");
            if (vs < 0) throw new InvalidDataException("no video stream");
            AviStream vstr = avi.Streams[vs];
            FrameReader dec = new FrameReader(vstr.Strf);
            int w = dec.Width, h = dec.Height;
            Video1Encoder enc = new Video1Encoder(w, h, options);
            byte[] rgb = new byte[w * h * 3];
            int total = 0;
            foreach (AviChunk c in avi.Chunks) if (c.StreamIndex == vs) total++;

            if (edit != null)
            {
                if (edit.Width != w || edit.Height != h || edit.Frames != total)
                    throw new InvalidDataException("the movie is not the expected one");
                // first pass: keep the frames that backgrounds are copied from
                FrameReader first = new FrameReader(vstr.Strf);
                int k = 0;
                foreach (AviChunk c in avi.Chunks)
                {
                    if (c.StreamIndex != vs) continue;
                    first.Read(c.Data, rgb);
                    if (edit.NeedsSource(k)) edit.SetSource(k, rgb);
                    k++;
                }
                Array.Clear(rgb, 0, rgb.Length);
            }
            byte[] shown = rgb;

            int done = 0;
            foreach (AviChunk c in avi.Chunks)
            {
                if (c.StreamIndex != vs) continue; // audio etc.: byte-identical
                if (!dec.Read(c.Data, rgb)) res.NullFrames++;
                if (edit != null)
                {
                    shown = (byte[])rgb.Clone();
                    edit.Apply(done, shown);
                }
                bool key;
                c.Data = enc.EncodeFrame(shown, false, out key);
                c.IndexFlags = key ? AviFile.AVIIF_KEYFRAME : 0;
                if (key) res.KeyFrames++;
                done++;
                if (progress != null) progress(done, total);
            }
            res.VideoFrames = done;

            // stream header: handler 'msvc' (the Drivers32 key of msvidc32.dll), quality default
            byte[] strh = vstr.Strh;
            Encoding.ASCII.GetBytes("msvc", 0, 4, strh, 4);
            AviFile.WrU32(strh, 40, 0xFFFFFFFF);  // dwQuality
            AviFile.WrU32(strh, 44, 0);           // dwSampleSize
            vstr.Strf = Video1Encoder.MakeBitmapInfoHeader(w, h);
            vstr.Extra.RemoveAll(kv => kv.Key == "strd"); // Indeo codec-private data, if any

            string tmp = outPath + ".tmp";
            avi.Write(tmp);
            if (File.Exists(outPath)) File.Delete(outPath);
            File.Move(tmp, outPath);
            res.OutputBytes = new FileInfo(outPath).Length;
            res.Elapsed = sw.Elapsed;
            return res;
        }

        // ------------------------------------------------------------ colour conversion
        /// <summary>
        /// YUV 4:1:0 (BT.601, limited range) -> top-down packed RGB24 with bilinear chroma
        /// upsampling (chroma sited at the centre of each 4x4 block).
        /// </summary>
        public static void YuvToRgb24(Indeo3Decoder dec, byte[] rgb)
        {
            int w = dec.Width, h = dec.Height, cw = dec.ChromaWidth, ch = dec.ChromaHeight;
            byte[] Y = dec.Y, U = dec.U, V = dec.V;
            int[] x0 = new int[w], x1 = new int[w], xf = new int[w];
            for (int x = 0; x < w; x++) Weights(x, cw, out x0[x], out x1[x], out xf[x]);
            int[] urow = new int[w], vrow = new int[w];
            for (int y = 0; y < h; y++)
            {
                int y0, y1, yf;
                Weights(y, ch, out y0, out y1, out yf);
                int r0 = y0 * cw, r1 = y1 * cw;
                for (int x = 0; x < w; x++)
                {
                    // 8.8 fixed point weights -> value * 65536
                    int a = x0[x], b = x1[x], fx = xf[x];
                    int ut = U[r0 + a] * (256 - fx) + U[r0 + b] * fx;
                    int ub = U[r1 + a] * (256 - fx) + U[r1 + b] * fx;
                    int vt = V[r0 + a] * (256 - fx) + V[r0 + b] * fx;
                    int vb = V[r1 + a] * (256 - fx) + V[r1 + b] * fx;
                    urow[x] = ut * (256 - yf) + ub * yf;  // U * 65536
                    vrow[x] = vt * (256 - yf) + vb * yf;
                }
                int o = y * w * 3, yo = y * w;
                for (int x = 0; x < w; x++)
                {
                    double yy = 1.164383 * (Y[yo + x] - 16);
                    double u = urow[x] / 65536.0 - 128, v = vrow[x] / 65536.0 - 128;
                    rgb[o++] = Sat(yy + 1.596027 * v);
                    rgb[o++] = Sat(yy - 0.391762 * u - 0.812968 * v);
                    rgb[o++] = Sat(yy + 2.017232 * u);
                }
            }
        }

        static void Weights(int p, int n, out int i0, out int i1, out int f)
        {
            // chroma sample i is centred at luma position 4*i + 1.5
            double c = (p - 1.5) / 4.0;
            int fl = (int)Math.Floor(c);
            f = (int)Math.Round((c - fl) * 256);
            i0 = Math.Max(0, Math.Min(n - 1, fl));
            i1 = Math.Max(0, Math.Min(n - 1, fl + 1));
            if (f == 256) { f = 0; i0 = i1; }
        }

        static byte Sat(double v)
        {
            int i = (int)Math.Round(v);
            return (byte)(i < 0 ? 0 : (i > 255 ? 255 : i));
        }
    }
}
