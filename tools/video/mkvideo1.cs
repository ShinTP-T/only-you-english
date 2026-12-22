/*
 * mkvideo1.cs - CLI around installer/{Indeo3,Video1Enc,AviIO,MovieConvert}.cs
 * Part of the Only You English Edition (unofficial fan translation).
 *
 * Build:
 *   csc /nologo /optimize /out:work\video\ivconv.exe tools\video\mkvideo1.cs installer\Indeo3.cs
 *       installer\Video1Enc.cs installer\AviIO.cs installer\MovieConvert.cs installer\MovieEdits.cs
 *
 * Usage:
 *   ivconv in.avi out.avi [--edits movies.dat] [--lambda N] [--keyint N]   convert Indeo 3 AVI -> Video 1 AVI
 * Development helpers:
 *   ivconv --dump-yuv in.avi out.raw     decoded frames, yuv410p (Y,U,V planes per frame)
 *   ivconv --dump-rgb in.avi out.raw     decoded frames as rgb24 (our colour conversion)
 *   ivconv --cmp a.raw b.raw             byte compare; prints first difference / PSNR (8-bit samples)
 *   ivconv --cmp555 a.raw b.raw          compare RGB555LE frames ignoring bit 15 (FFmpeg keeps the
 *                                        8-colour marker bit in its output; Windows clears it)
 */
using System;
using System.IO;
using BistroEnglish.Video;

static class MkVideo1
{
    static int Main(string[] args)
    {
        try
        {
            if (args.Length == 3 && (args[0] == "--dump-yuv" || args[0] == "--dump-rgb"))
                return Dump(args[1], args[2], args[0] == "--dump-rgb");
            if (args.Length == 3 && args[0] == "--cmp") return Cmp(args[1], args[2], false);
            if (args.Length == 3 && args[0] == "--cmp555") return Cmp(args[1], args[2], true);
            if (args.Length < 2 || args[0].StartsWith("--")) { Usage(); return 2; }

            Video1Options o = new Video1Options();
            MovieEdit edit = null;
            for (int i = 2; i < args.Length; i++)
            {
                if (args[i] == "--lambda" && i + 1 < args.Length) o.Lambda = double.Parse(args[++i], System.Globalization.CultureInfo.InvariantCulture);
                else if (args[i] == "--keyint" && i + 1 < args.Length) o.KeyframeInterval = int.Parse(args[++i]);
                else if (args[i] == "--edits" && i + 1 < args.Length)
                {
                    using (FileStream fs = File.OpenRead(args[++i]))
                        MovieEdit.Load(fs).TryGetValue(Path.GetFileName(args[0]).ToUpperInvariant(), out edit);
                    if (edit == null) throw new InvalidDataException("no edits for " + Path.GetFileName(args[0]));
                }
                else { Usage(); return 2; }
            }
            MovieConvertResult r = IndeoMovieConverter.Convert(args[0], args[1], o, edit, null);
            Console.WriteLine("frames {0} (key {1}, null {2}), {3} -> {4} bytes, {5:0.00} s",
                r.VideoFrames, r.KeyFrames, r.NullFrames, r.InputBytes, r.OutputBytes, r.Elapsed.TotalSeconds);
            return 0;
        }
        catch (Exception e)
        {
            Console.Error.WriteLine("ivconv: " + e.Message);
            return 1;
        }
    }

    static void Usage()
    {
        Console.Error.WriteLine("usage: ivconv in.avi out.avi [--edits movies.dat] [--lambda N] [--keyint N]");
        Console.Error.WriteLine("       ivconv --dump-yuv|--dump-rgb in.avi out.raw | --cmp|--cmp555 a.raw b.raw");
    }

    static int Dump(string inPath, string outPath, bool rgb)
    {
        AviFile f = AviFile.Read(inPath);
        int vs = f.FindStream("vids");
        int w = (int)AviFile.RdU32(f.Streams[vs].Strf, 4), h = (int)AviFile.RdU32(f.Streams[vs].Strf, 8);
        Indeo3Decoder dec = rgb ? null : new Indeo3Decoder(w, h);
        FrameReader reader = rgb ? new FrameReader(f.Streams[vs].Strf) : null;
        byte[] buf = new byte[w * h * 3];
        int n = 0;
        var sw = System.Diagnostics.Stopwatch.StartNew();
        using (FileStream o = File.Create(outPath))
        {
            foreach (AviChunk c in f.Chunks)
            {
                if (c.StreamIndex != vs) continue;
                if (rgb ? !reader.Read(c.Data, buf) : c.Data.Length == 0 || !dec.Decode(c.Data, 0, c.Data.Length)) Console.WriteLine("null frame " + n);
                if (rgb)
                {
                    o.Write(buf, 0, buf.Length);
                }
                else
                {
                    o.Write(dec.Y, 0, w * h);
                    int cs = dec.ChromaWidth * dec.ChromaHeight;
                    o.Write(dec.U, 0, cs);
                    o.Write(dec.V, 0, cs);
                }
                n++;
            }
        }
        Console.WriteLine("{0} frames in {1:0.00} s", n, sw.Elapsed.TotalSeconds);
        return 0;
    }

    static int Cmp(string a, string b, bool rgb555)
    {
        byte[] x = File.ReadAllBytes(a), y = File.ReadAllBytes(b);
        if (rgb555)
            for (int i = 1; i < x.Length && i < y.Length; i += 2) { x[i] &= 0x7F; y[i] &= 0x7F; }
        if (x.Length != y.Length) Console.WriteLine("size differs: {0} vs {1}", x.Length, y.Length);
        int n = Math.Min(x.Length, y.Length);
        long first = -1, diffs = 0; double sse = 0; int maxd = 0;
        for (int i = 0; i < n; i++)
        {
            int d = x[i] - y[i];
            if (d != 0) { diffs++; if (first < 0) first = i; if (Math.Abs(d) > maxd) maxd = Math.Abs(d); sse += d * d; }
        }
        double mse = sse / n;
        Console.WriteLine("bytes {0}, differing {1}, first diff at {2}, max |d| {3}, PSNR {4}",
            n, diffs, first, maxd, mse == 0 ? "inf" : (10 * Math.Log10(255.0 * 255.0 / mse)).ToString("0.00") + " dB");
        return diffs == 0 && x.Length == y.Length ? 0 : 1;
    }
}
