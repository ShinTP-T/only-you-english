/*
 * MovieEdits.cs - redraws the Japanese lettering in the movies in English while MovieConvert.cs converts them.
 * Part of Only You English (unofficial fan translation). C# 5, .NET Framework 4.
 *
 * The edits (translation/oy/movies.dat, made by tools/oy/movies.py) hold only our own drawings and coordinates:
 * backgrounds behind erased lettering are copied from other places or frames of the player's own movie.
 * Format, gzip-compressed, little-endian:
 *   "BMV2", u16 movies; per movie: u8 length + ASCII file name, u16 width, u16 height, u16 frames,
 *   u16 bitmaps (u16 w, u16 h, w*h RGBA), u16 maps (u32 runs: u16 x, y, u8 length, u16 source x, y),
 *   u32 ops (u16 frame, u8 kind, ...), sorted by frame:
 *     1 copy   u32 runs: u16 x, y, u8 length, u16 source frame, u16 source x, y
 *     2 blend  u16 bitmap, i16 x, y, u8 alpha, u8 tint   (255 = the bitmap's colours, 0 = white: a fade from white)
 *     3 swap   u16 bitmap, i16 x, y, u8 alpha, u16 ref   (frame + alpha * (bitmap - frame "ref"): keeps overlays)
 *     4 heal   u16 x0, y0, x1, y1                        (each column: straight line between the rows above and below)
 *     5 under  u16 bitmap, i16 x, y, u8 level, u8 lo, u8 hi  (bitmap * level / 255, but white lettering over it stays:
 *              picture pixels whose darkest channel is lo..hi and above are kept 0..100 %; lo 255: nothing is kept)
 *     6 map    u16 map, u16 source frame, u8 k, u16 cx, cy   (the map's copies, on a picture enlarged 1 + k/16 times about cx, cy)
 *   A copy from the frame itself takes the picture as it was before that frame's edits.
 */
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Text;

namespace BistroEnglish.Video
{
    public sealed class MovieEdit
    {
        public string Name;
        public int Width, Height, Frames;

        sealed class Bitmap { public int W, H; public byte[] Rgba; }
        sealed class Op { public int Kind, X, Y, X1, Y1, Alpha, Tint, Ref, Lo, Hi, Frame, Zoom; public int[] Map; public Bitmap Bmp; public ushort[] Runs; }

        readonly Dictionary<int, List<Op>> ops = new Dictionary<int, List<Op>>();
        readonly Dictionary<int, byte[]> sources = new Dictionary<int, byte[]>();   // frame -> RGB, null until decoded

        /// <summary>All movies of an edit file, by upper-case file name.</summary>
        public static Dictionary<string, MovieEdit> Load(Stream gz)
        {
            Dictionary<string, MovieEdit> all = new Dictionary<string, MovieEdit>();
            using (GZipStream z = new GZipStream(gz, CompressionMode.Decompress))
            using (BinaryReader r = new BinaryReader(z))
            {
                if (Encoding.ASCII.GetString(r.ReadBytes(4)) != "BMV2") throw new InvalidDataException("not a movie edit file");
                int movies = r.ReadUInt16();
                for (int i = 0; i < movies; i++)
                {
                    MovieEdit m = new MovieEdit();
                    m.Name = Encoding.ASCII.GetString(r.ReadBytes(r.ReadByte()));
                    m.Width = r.ReadUInt16(); m.Height = r.ReadUInt16(); m.Frames = r.ReadUInt16();
                    m.ReadOps(r);
                    all[m.Name.ToUpperInvariant()] = m;
                }
            }
            return all;
        }

        void ReadOps(BinaryReader r)
        {
            Bitmap[] bmps = new Bitmap[r.ReadUInt16()];
            for (int i = 0; i < bmps.Length; i++)
            {
                Bitmap b = new Bitmap { W = r.ReadUInt16(), H = r.ReadUInt16() };
                b.Rgba = r.ReadBytes(b.W * b.H * 4);
                if (b.Rgba.Length != b.W * b.H * 4) throw new InvalidDataException("the movie edit file is cut short");
                bmps[i] = b;
            }
            int[][] maps = new int[r.ReadUInt16()][];           // per pixel: 1 + source pixel, or 0
            for (int i = 0; i < maps.Length; i++)
            {
                maps[i] = new int[Width * Height];
                for (uint runs = r.ReadUInt32(); runs > 0; runs--)
                {
                    int x = r.ReadUInt16(), y = r.ReadUInt16(), l = r.ReadByte(), sx = r.ReadUInt16(), sy = r.ReadUInt16();
                    if (x + l > Width || sx + l > Width || y >= Height || sy >= Height) throw new InvalidDataException("bad map in the movie edit file");
                    for (int q = 0; q < l; q++) maps[i][y * Width + x + q] = 1 + sy * Width + sx + q;
                }
            }
            uint n = r.ReadUInt32();
            for (uint i = 0; i < n; i++)
            {
                int frame = r.ReadUInt16();
                Op o = new Op { Kind = r.ReadByte() };
                if (o.Kind == 1)
                {
                    int runs = (int)r.ReadUInt32();
                    o.Runs = new ushort[runs * 6];
                    for (int k = 0; k < runs; k++)
                    {
                        int q = k * 6;
                        o.Runs[q] = r.ReadUInt16(); o.Runs[q + 1] = r.ReadUInt16(); o.Runs[q + 2] = r.ReadByte();
                        o.Runs[q + 3] = r.ReadUInt16(); o.Runs[q + 4] = r.ReadUInt16(); o.Runs[q + 5] = r.ReadUInt16();
                        if (o.Runs[q] + o.Runs[q + 2] > Width || o.Runs[q + 4] + o.Runs[q + 2] > Width ||
                            o.Runs[q + 1] >= Height || o.Runs[q + 5] >= Height) throw new InvalidDataException("bad copy in the movie edit file");
                        if (o.Runs[q + 3] != frame) sources[o.Runs[q + 3]] = null;
                    }
                }
                else if (o.Kind == 2 || o.Kind == 3)
                {
                    o.Bmp = bmps[r.ReadUInt16()]; o.X = r.ReadInt16(); o.Y = r.ReadInt16(); o.Alpha = r.ReadByte();
                    if (o.Kind == 2) o.Tint = r.ReadByte();
                    else { o.Ref = r.ReadUInt16(); sources[o.Ref] = null; }
                }
                else if (o.Kind == 4)
                {
                    o.X = r.ReadUInt16(); o.Y = r.ReadUInt16(); o.X1 = r.ReadUInt16(); o.Y1 = r.ReadUInt16();
                    if (o.X1 > Width || o.Y1 > Height) throw new InvalidDataException("bad heal in the movie edit file");
                }
                else if (o.Kind == 5)
                {
                    o.Bmp = bmps[r.ReadUInt16()]; o.X = r.ReadInt16(); o.Y = r.ReadInt16();
                    o.Alpha = r.ReadByte(); o.Lo = r.ReadByte(); o.Hi = r.ReadByte();
                    if (o.Hi <= o.Lo && o.Lo != 255) throw new InvalidDataException("bad level in the movie edit file");
                }
                else if (o.Kind == 6)
                {
                    o.Map = maps[r.ReadUInt16()]; o.Ref = r.ReadUInt16(); o.Zoom = r.ReadByte();
                    o.X = r.ReadUInt16(); o.Y = r.ReadUInt16();
                    if (o.Ref != frame) sources[o.Ref] = null;
                }
                else throw new InvalidDataException("unknown movie edit " + o.Kind);
                o.Frame = frame;
                List<Op> l;
                if (!ops.TryGetValue(frame, out l)) ops[frame] = l = new List<Op>();
                l.Add(o);
            }
        }

        public bool NeedsSource(int frame) { return sources.ContainsKey(frame); }
        public void SetSource(int frame, byte[] rgb) { sources[frame] = (byte[])rgb.Clone(); }

        /// <summary>Apply this frame's edits to rgb (top-down RGB24, changed in place).</summary>
        public void Apply(int frame, byte[] rgb)
        {
            List<Op> l;
            if (!ops.TryGetValue(frame, out l)) return;
            byte[] before = (byte[])rgb.Clone();
            foreach (Op o in l)
            {
                if (o.Kind == 1) Copy(o, rgb, before);
                else if (o.Kind == 6) MapCopy(o, rgb, o.Ref == frame ? before : sources[o.Ref]);
                else if (o.Kind == 4) Heal(o, rgb);
                else if (o.Kind == 5) Under(o, rgb);
                else Draw(o, rgb);
            }
        }

        void MapCopy(Op o, byte[] rgb, byte[] src)
        {
            for (int y = 0; y < Height; y++)
            {
                int row = Unzoom(y, o.Y, o.Zoom, Height) * Width;
                for (int x = 0; x < Width; x++)
                {
                    int s = (o.Map[row + Unzoom(x, o.X, o.Zoom, Width)] - 1) * 3, d = (y * Width + x) * 3;
                    if (s < 0) continue;
                    rgb[d] = src[s]; rgb[d + 1] = src[s + 1]; rgb[d + 2] = src[s + 2];
                }
            }
        }

        static int Unzoom(int p, int c, int k, int size)
        {
            int d = 16 + k, v = c + (int)Math.Floor(((p - c) * 32 + d) / (2.0 * d));
            return v < 0 ? 0 : v >= size ? size - 1 : v;
        }

        void Copy(Op o, byte[] rgb, byte[] before)
        {
            for (int q = 0; q < o.Runs.Length; q += 6)
                Buffer.BlockCopy(o.Runs[q + 3] == o.Frame ? before : sources[o.Runs[q + 3]], (o.Runs[q + 5] * Width + o.Runs[q + 4]) * 3,
                                 rgb, (o.Runs[q + 1] * Width + o.Runs[q]) * 3, o.Runs[q + 2] * 3);
        }

        void Draw(Op o, byte[] rgb)
        {
            byte[] refRgb = o.Kind == 3 ? sources[o.Ref] : null;
            for (int y = 0; y < o.Bmp.H; y++)
            {
                int Y = y + o.Y;
                if (Y < 0 || Y >= Height) continue;
                for (int x = 0; x < o.Bmp.W; x++)
                {
                    int X = x + o.X;
                    if (X < 0 || X >= Width) continue;
                    int s = (y * o.Bmp.W + x) * 4, d = (Y * Width + X) * 3, a = o.Bmp.Rgba[s + 3] * o.Alpha;
                    if (a == 0) continue;
                    for (int c = 0; c < 3; c++)
                    {
                        int e = o.Bmp.Rgba[s + c], v;
                        if (refRgb != null) v = rgb[d + c] + Round(a * (e - refRgb[d + c]));
                        else
                        {
                            e = 255 + (e - 255) * o.Tint / 255;
                            v = rgb[d + c] + Round(a * (e - rgb[d + c]));
                        }
                        rgb[d + c] = (byte)(v < 0 ? 0 : v > 255 ? 255 : v);
                    }
                }
            }
        }

        void Under(Op o, byte[] rgb)
        {
            for (int y = Math.Max(0, -o.Y); y < o.Bmp.H && y + o.Y < Height; y++)
                for (int x = Math.Max(0, -o.X); x < o.Bmp.W && x + o.X < Width; x++)
                {
                    int s = (y * o.Bmp.W + x) * 4, d = ((y + o.Y) * Width + x + o.X) * 3, a = o.Bmp.Rgba[s + 3];
                    if (a == 0) continue;
                    int min = Math.Min(rgb[d], Math.Min(rgb[d + 1], rgb[d + 2]));
                    int keep = o.Lo == 255 ? 0 : Math.Max(0, Math.Min(255, (min - o.Lo) * 255 / (o.Hi - o.Lo)));
                    a = a * (255 - keep) / 255;
                    for (int c = 0; c < 3; c++)
                        rgb[d + c] = (byte)((rgb[d + c] * (255 - a) + o.Bmp.Rgba[s + c] * o.Alpha / 255 * a + 127) / 255);
                }
        }

        static int Round(int v) { return (v >= 0 ? v + 32512 : v - 32512) / 65025; }

        void Heal(Op o, byte[] rgb)
        {
            int top = o.Y - 1, bottom = o.Y1;
            if (top < 0) top = bottom;
            if (bottom >= Height) bottom = top;
            if (top < 0 || top >= Height) return;
            for (int x = o.X; x < o.X1; x++)
                for (int y = o.Y; y < o.Y1; y++)
                    for (int c = 0; c < 3; c++)
                    {
                        int a = rgb[(top * Width + x) * 3 + c], b = rgb[(bottom * Width + x) * 3 + c];
                        rgb[(y * Width + x) * 3 + c] = (byte)(a + (b - a) * (y - o.Y + 1) / (o.Y1 - o.Y + 1));
                    }
        }
    }
}
