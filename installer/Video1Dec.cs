/*
 * Video1Dec.cs - Microsoft Video 1 ('CRAM'/'MSVC') 16-bit decoder, and one reader for both of the game's movie formats.
 * Part of Only You English (unofficial fan translation). Original code; C# 5, .NET Framework 4.
 * The bitstream is described in Video1Enc.cs.
 */
using System;
using System.IO;
using System.Text;

namespace BistroEnglish.Video
{
    public sealed class Video1Decoder
    {
        readonly int w, h, bw, bh;
        readonly ushort[] pix;                  // top-down RGB555

        public Video1Decoder(int width, int height)
        {
            if (width <= 0 || height <= 0 || width % 4 != 0 || height % 4 != 0) throw new InvalidDataException("unexpected Video 1 size");
            w = width; h = height; bw = w / 4; bh = h / 4; pix = new ushort[w * h];
        }

        /// <summary>Decode one frame over the previous one; false if the data is empty or cut short.</summary>
        public bool Decode(byte[] d)
        {
            if (d.Length < 2) return false;
            int p = 0, skip = 0;
            ushort[] c = new ushort[8];
            for (int by = 0; by < bh; by++)
                for (int bx = 0; bx < bw; bx++)
                {
                    if (skip > 0) { skip--; continue; }
                    if (p + 2 > d.Length) return false;
                    int lo = d[p], hi = d[p + 1];
                    p += 2;
                    if ((hi & 0xFC) == 0x84) { skip = ((hi - 0x84) << 8 | lo) - 1; continue; }
                    int bottom = h - 1 - by * 4, flags = hi << 8 | lo, n = 0;
                    if (hi < 0x80)
                    {
                        n = 2;
                        for (int i = 0; i < n; i++)
                        {
                            if (p + 2 > d.Length) return false;
                            c[i] = (ushort)(d[p] | d[p + 1] << 8);
                            p += 2;
                            if (i == 0 && (c[0] & 0x8000) != 0) n = 8;
                        }
                    }
                    for (int y = 0; y < 4; y++)
                        for (int x = 0; x < 4; x++, flags >>= 1)
                        {
                            int k = 1 - (flags & 1);
                            pix[(bottom - y) * w + bx * 4 + x] = n == 0 ? (ushort)(hi << 8 | lo) : n == 2 ? c[k] : c[((y & 2) << 1) + (x & 2) + k];
                        }
                }
            return true;
        }

        public void ToRgb24(byte[] rgb)
        {
            for (int i = 0, o = 0; i < pix.Length; i++)
            {
                int r, g, b;
                Video1Encoder.Expand555(pix[i] & 0x7FFF, out r, out g, out b);
                rgb[o++] = (byte)r; rgb[o++] = (byte)g; rgb[o++] = (byte)b;
            }
        }
    }

    /// <summary>Decodes the frames of an Indeo 3 or a 16-bit Video 1 stream to top-down RGB24.</summary>
    public sealed class FrameReader
    {
        readonly Indeo3Decoder indeo;
        readonly Video1Decoder video1;
        public readonly int Width, Height;

        public FrameReader(byte[] strf)
        {
            Width = (int)AviFile.RdU32(strf, 4);
            Height = Math.Abs((int)AviFile.RdU32(strf, 8));
            if (IndeoMovieConverter.IsIndeo3Format(strf)) indeo = new Indeo3Decoder(Width, Height);
            else if (IsVideo1(strf)) video1 = new Video1Decoder(Width, Height);
            else throw new InvalidDataException("the movie is neither Indeo 3 nor Video 1");
        }

        static bool IsVideo1(byte[] strf)
        {
            string c = strf.Length < 20 ? "" : Encoding.ASCII.GetString(strf, 16, 4).ToUpperInvariant();
            return (c == "CRAM" || c == "MSVC") && strf[14] == 16;
        }

        /// <summary>False: an empty frame, which repeats the picture before it (rgb is not changed).</summary>
        public bool Read(byte[] data, byte[] rgb)
        {
            if (data.Length == 0) return false;
            if (indeo != null)
            {
                if (!indeo.Decode(data, 0, data.Length)) return false;
                IndeoMovieConverter.YuvToRgb24(indeo, rgb);
                return true;
            }
            if (!video1.Decode(data)) return false;
            video1.ToRgb24(rgb);
            return true;
        }
    }
}
