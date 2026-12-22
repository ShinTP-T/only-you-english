/*
 * Indeo3.cs - Intel Indeo Video 3 (IV31/IV32) decoder for the installer.
 *
 * C# port of FFmpeg's libavcodec/indeo3.c and indeo3data.h
 *   Copyright (c) 2009 - 2011 Maxim Poliakovski
 *   Port (c) 2026 JWS.
 *
 * This file is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 *
 * This file is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public
 * License along with this file; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA
 *
 * Output is bit-exact with FFmpeg's decoder (YUV 4:1:0 planes).
 * Language level: C# 5 (.NET Framework 4 csc), no unsafe code.
 */
using System;
using System.IO;

namespace BistroEnglish.Video
{
    /// <summary>Decoder for Indeo Video 3 frames. Output: 8-bit YUV 4:1:0 planes.</summary>
    public sealed class Indeo3Decoder
    {
        // ---------------------------------------------------------------- tables
        sealed class VqEntry
        {
            public ushort[] Deltas;   // packed 2-pixel deltas (little-endian pixel order)
            public uint[] DeltasM10;  // packed 4-pixel deltas (a,a,b,b)
            public int NumDyads;
            public int QuadExp;
        }

        static readonly VqEntry[] VqTab;
        static readonly byte[,] RequantTab = new byte[8, 128];

        // Compressed tables: sequence of (kind, a, b) with kind 0=PD, 2=E2, 4=E4.
        static readonly short[] T1_1 = {
            0,0,0, 2,2,2, 4,-1,3, 2,4,4, 4,1,5, 2,-4,4, 4,-2,6, 4,4,9, 2,9,9, 4,1,10,
            4,-5,8, 4,9,15, 4,-3,12, 4,4,16, 2,16,16, 4,0,18, 2,-12,12, 4,-9,16, 4,11,27, 4,19,28,
            4,-6,22, 4,4,29, 2,30,30, 4,-2,33, 4,-18,23, 4,-15,30, 4,22,46, 4,13,47, 4,35,49, 4,-11,41,
            4,4,51, 2,54,54, 2,-34,34, 4,-29,42, 4,-6,60, 4,27,76, 4,43,77, 4,-24,55, 4,14,79, 4,63,83,
            4,-20,74, 4,2,88, 2,93,93, 4,-52,61, 4,52,120, 4,-45,75, 4,75,125, 4,33,122, 4,-13,103, 4,-40,96,
            4,-34,127, 2,-89,89, 4,-78,105, 2,12,12, 2,23,23, 2,42,42, 2,73,73 };
        static readonly short[] T1_2 = {
            0,0,0, 2,3,3, 4,-1,4, 2,7,7, 4,2,8, 4,-2,9, 2,-6,6, 4,6,13, 2,13,13, 4,1,14,
            4,-8,12, 4,14,23, 4,-5,18, 4,6,24, 2,24,24, 4,-1,27, 2,-17,17, 4,-13,23, 4,16,40, 4,28,41,
            4,-9,33, 4,6,43, 2,46,46, 4,-4,50, 4,-27,34, 4,-22,45, 4,34,69, 4,19,70, 4,53,73, 4,-17,62,
            4,5,77, 2,82,82, 2,-51,51, 4,-43,64, 4,-10,90, 4,41,114, 4,64,116, 4,-37,82, 4,22,119, 4,95,124,
            4,-30,111, 4,-78,92, 4,-68,113, 2,18,18, 2,34,34, 2,63,63, 2,109,109 };
        static readonly short[] T1_3 = {
            0,0,0, 2,4,4, 4,-1,5, 4,3,10, 2,9,9, 2,-7,7, 4,-3,12, 4,8,17, 2,17,17, 4,1,19,
            4,-11,16, 4,-6,23, 4,18,31, 4,8,32, 2,33,33, 4,-1,36, 2,-23,23, 4,-17,31, 4,21,54, 4,37,55,
            4,-12,44, 4,8,57, 2,61,61, 4,-5,66, 4,-36,45, 4,-29,60, 4,45,92, 4,25,93, 4,71,97, 4,-22,83,
            4,7,102, 2,109,109, 2,-68,68, 4,-57,85, 4,-13,120, 4,-49,110, 4,-104,123, 2,24,24, 2,46,46, 2,84,84 };
        static readonly short[] T1_4 = {
            0,0,0, 2,5,5, 4,-2,7, 2,11,11, 4,3,13, 2,-9,9, 4,-4,15, 4,11,22, 2,21,21, 4,2,24,
            4,-14,20, 4,23,38, 4,-8,29, 4,11,39, 2,41,41, 4,-1,45, 2,-29,29, 4,-22,39, 4,27,67, 4,47,69,
            4,-15,56, 4,11,71, 2,76,76, 4,-6,83, 4,-45,57, 4,-36,75, 4,56,115, 4,31,117, 4,88,122, 4,-28,104,
            2,-85,85, 4,-72,106, 2,30,30, 2,58,58, 2,105,105 };
        static readonly short[] T1_5 = {
            0,0,0, 2,6,6, 4,-2,8, 2,13,13, 4,4,15, 2,-11,11, 4,-5,18, 4,13,26, 2,26,26, 4,2,29,
            4,-16,24, 4,28,46, 4,-9,35, 4,13,47, 2,49,49, 4,-1,54, 2,-35,35, 4,-26,47, 4,32,81, 4,56,83,
            4,-18,67, 4,13,86, 2,91,91, 4,-7,99, 4,-54,68, 4,-44,90, 4,-33,124, 2,-103,103, 4,-86,127, 2,37,37,
            2,69,69 };
        static readonly short[] T1_6 = {
            0,0,0, 2,7,7, 4,-3,10, 2,16,16, 4,5,18, 2,-13,13, 4,-6,21, 4,15,30, 2,30,30, 4,2,34,
            4,-19,28, 4,32,54, 4,-11,41, 4,15,55, 2,57,57, 4,-1,63, 2,-40,40, 4,-30,55, 4,37,94, 4,65,96,
            4,-21,78, 4,15,100, 2,106,106, 4,-8,116, 4,-63,79, 4,-51,105, 2,-120,120, 2,43,43, 2,80,80 };
        static readonly short[] T1_7 = {
            0,0,0, 2,8,8, 4,-3,11, 2,18,18, 4,5,20, 2,-15,15, 4,-7,24, 4,17,35, 2,34,34, 4,3,38,
            4,-22,32, 4,37,61, 4,-13,47, 4,17,63, 2,65,65, 4,-1,72, 2,-46,46, 4,-35,63, 4,43,107, 4,75,110,
            4,-24,89, 4,17,114, 2,121,121, 4,-72,91, 4,-58,120, 2,49,49, 2,92,92 };
        static readonly short[] T1_8 = {
            0,0,0, 2,9,9, 4,-3,12, 2,20,20, 4,6,23, 2,-17,17, 4,-7,27, 4,19,39, 2,39,39, 4,3,43,
            4,-24,36, 4,42,69, 4,-14,53, 4,19,71, 2,73,73, 4,-2,80, 2,-52,52, 4,-39,70, 4,48,121, 4,84,124,
            4,-27,100, 4,-81,102, 2,55,55, 2,104,104 };
        static readonly short[] T2_1 = {
            0,0,0, 2,2,2, 4,0,2, 2,4,4, 4,0,4, 2,-4,4, 4,-2,6, 4,4,8, 2,8,8, 4,0,10,
            4,-4,8, 4,8,14, 4,-2,12, 4,4,16, 2,16,16, 4,0,18, 2,-12,12, 4,-8,16, 4,10,26, 4,18,28,
            4,-6,22, 4,4,28, 2,30,30, 4,-2,32, 4,-18,22, 4,-14,30, 4,22,46, 4,12,46, 4,34,48, 4,-10,40,
            4,4,50, 2,54,54, 2,-34,34, 4,-28,42, 4,-6,60, 4,26,76, 4,42,76, 4,-24,54, 4,14,78, 4,62,82,
            4,-20,74, 4,2,88, 2,92,92, 4,-52,60, 4,52,118, 4,-44,74, 4,74,118, 4,32,118, 4,-12,102, 4,-40,96,
            4,-34,118, 2,-88,88, 4,-78,104, 2,12,12, 2,22,22, 2,42,42, 2,72,72 };
        static readonly short[] T2_2 = {
            0,0,0, 2,3,3, 4,0,3, 2,6,6, 4,3,9, 4,-3,9, 2,-6,6, 4,6,12, 2,12,12, 4,0,15,
            4,-9,12, 4,15,24, 4,-6,18, 4,6,24, 2,24,24, 4,0,27, 2,-18,18, 4,-12,24, 4,15,39, 4,27,42,
            4,-9,33, 4,6,42, 2,45,45, 4,-3,51, 4,-27,33, 4,-21,45, 4,33,69, 4,18,69, 4,54,72, 4,-18,63,
            4,6,78, 2,81,81, 2,-51,51, 4,-42,63, 4,-9,90, 4,42,114, 4,63,117, 4,-36,81, 4,21,120, 4,96,123,
            4,-30,111, 4,-78,93, 4,-69,114, 2,18,18, 2,33,33, 2,63,63, 2,108,108 };
        static readonly short[] T2_3 = {
            0,0,0, 2,4,4, 4,0,4, 4,4,8, 2,8,8, 2,-8,8, 4,-4,12, 4,8,16, 2,16,16, 4,0,20,
            4,-12,16, 4,-4,24, 4,16,32, 4,8,32, 2,32,32, 4,0,36, 2,-24,24, 4,-16,32, 4,20,52, 4,36,56,
            4,-12,44, 4,8,56, 2,60,60, 4,-4,64, 4,-36,44, 4,-28,60, 4,44,92, 4,24,92, 4,72,96, 4,-20,84,
            4,8,100, 2,108,108, 2,-68,68, 4,-56,84, 4,-12,120, 4,-48,108, 4,-104,124, 2,24,24, 2,44,44, 2,84,84 };
        static readonly short[] T2_4 = {
            0,0,0, 2,5,5, 4,0,5, 2,10,10, 4,5,15, 2,-10,10, 4,-5,15, 4,10,20, 2,20,20, 4,0,25,
            4,-15,20, 4,25,40, 4,-10,30, 4,10,40, 2,40,40, 4,0,45, 2,-30,30, 4,-20,40, 4,25,65, 4,45,70,
            4,-15,55, 4,10,70, 2,75,75, 4,-5,85, 4,-45,55, 4,-35,75, 4,55,115, 4,30,115, 4,90,120, 4,-30,105,
            2,-85,85, 4,-70,105, 2,30,30, 2,60,60, 2,105,105 };
        static readonly short[] T2_5 = {
            0,0,0, 2,6,6, 4,0,6, 2,12,12, 4,6,12, 2,-12,12, 4,-6,18, 4,12,24, 2,24,24, 4,0,30,
            4,-18,24, 4,30,48, 4,-6,36, 4,12,48, 2,48,48, 4,0,54, 2,-36,36, 4,-24,48, 4,30,78, 4,54,84,
            4,-18,66, 4,12,84, 2,90,90, 4,-6,96, 4,-54,66, 4,-42,90, 4,-30,126, 2,-102,102, 4,-84,126, 2,36,36,
            2,66,66 };
        static readonly short[] T2_6 = {
            0,0,0, 2,7,7, 4,0,7, 2,14,14, 4,7,21, 2,-14,14, 4,-7,21, 4,14,28, 2,28,28, 4,0,35,
            4,-21,28, 4,35,56, 4,-14,42, 4,14,56, 2,56,56, 4,0,63, 2,-42,42, 4,-28,56, 4,35,91, 4,63,98,
            4,-21,77, 4,14,98, 2,105,105, 4,-7,119, 4,-63,77, 4,-49,105, 2,-119,119, 2,42,42, 2,77,77 };
        static readonly short[] T2_7 = {
            0,0,0, 2,8,8, 4,0,8, 2,16,16, 4,8,16, 2,-16,16, 4,-8,24, 4,16,32, 2,32,32, 4,0,40,
            4,-24,32, 4,40,64, 4,-16,48, 4,16,64, 2,64,64, 4,0,72, 2,-48,48, 4,-32,64, 4,40,104, 4,72,112,
            4,-24,88, 4,16,112, 2,120,120, 4,-72,88, 4,-56,120, 2,48,48, 2,88,88 };
        static readonly short[] T2_8 = {
            0,0,0, 2,9,9, 4,0,9, 2,18,18, 4,9,27, 2,-18,18, 4,-9,27, 4,18,36, 2,36,36, 4,0,45,
            4,-27,36, 4,45,72, 4,-18,54, 4,18,72, 2,72,72, 4,0,81, 2,-54,54, 4,-36,72, 4,45,117, 4,81,126,
            4,-27,99, 4,-81,99, 2,54,54, 2,108,108 };
        static readonly short[] T3_1 = {
            0,0,0, 2,2,2, 4,0,3, 2,6,6, 4,0,7, 2,-5,5, 2,5,-5, 4,6,11, 4,0,8, 2,11,11,
            4,0,12, 4,12,17, 2,17,17, 4,6,18, 4,-8,11, 4,0,15, 4,0,20, 4,18,25, 4,11,25, 2,25,25,
            2,-14,14, 2,14,-14, 4,0,26, 4,-11,18, 4,-7,22, 4,26,34, 4,18,34, 2,34,34, 4,11,35, 4,0,29,
            4,-19,22, 4,-15,26, 4,0,37, 4,27,44, 4,36,44, 4,18,44, 4,-10,33, 2,45,45 };
        static readonly short[] T3_2 = {
            0,0,0, 4,0,2, 2,2,2, 2,6,6, 4,0,6, 2,-4,4, 2,10,-6, 2,0,-12, 0,-6,-12, 2,6,-12,
            0,6,12, 2,-14,0, 2,12,12, 2,0,-18, 2,14,-12, 0,-18,-6, 2,18,-6, 0,18,6, 0,-10,-18, 2,10,-18,
            0,10,18, 2,-22,0, 2,0,-24, 0,-22,-12, 2,22,-12, 0,22,12, 0,-8,-24, 2,8,-24, 0,8,24, 0,-26,-6,
            2,26,-6, 0,26,6, 2,-28,0, 2,20,20, 2,-14,-26, 2,-30,-12, 2,-10,-32, 2,-18,-32, 2,-26,-26, 2,-34,-20,
            2,-38,-12, 2,-32,-32, 0,32,32, 0,-22,-40, 2,-34,-34 };
        static readonly short[] T3_3 = {
            0,0,0, 4,0,2, 2,4,4, 2,10,10, 4,0,10, 2,-6,6, 2,14,-8, 2,-18,0, 2,10,-16, 2,0,-24,
            0,-24,-8, 2,24,-8, 0,24,8, 2,18,18, 2,20,-16, 0,-14,-26, 2,14,-26, 0,14,26, 2,-30,0, 2,0,-34,
            0,-34,-8, 2,34,-8, 0,34,8, 0,-30,-18, 2,30,-18, 0,30,18, 0,-10,-34, 2,10,-34, 0,10,34, 2,-20,-34,
            2,-40,0, 2,30,30, 2,-40,-18, 2,0,-44, 2,-16,-44, 0,-36,-36, 2,-36,-36, 2,-26,-44, 2,-46,-26, 2,-52,-18,
            0,-20,-54, 2,-44,-44, 0,-32,-54, 0,-46,-46, 2,-46,-46 };
        static readonly short[] T3_4 = {
            0,0,0, 4,0,4, 2,4,4, 2,12,12, 4,0,12, 2,-8,8, 2,8,-16, 2,0,-24, 0,-24,-8, 2,24,-8,
            0,24,8, 2,20,-16, 2,-28,0, 0,-16,-24, 2,16,-24, 0,16,24, 2,0,-32, 0,-28,-16, 2,28,-16, 0,28,16,
            0,-8,-32, 0,8,-32, 0,-32,-8, 2,32,-8, 0,32,8, 0,-8,32, 0,8,32, 2,24,24, 2,24,-24, 2,-20,-32,
            2,-40,0, 2,-40,-16, 0,0,-44, 0,0,-44, 2,-44,0, 0,0,44, 0,0,44, 2,-32,-32, 2,-16,-44, 0,-24,-44,
            2,-44,-24, 0,24,44, 2,-48,-16, 0,-36,-36, 2,-36,-36, 0,36,36, 0,-20,-52, 2,40,40, 0,-32,-52 };
        static readonly short[] T3_5 = {
            0,0,0, 2,2,2, 2,6,6, 2,12,12, 2,20,20, 2,32,32, 2,46,46 };

        static VqEntry MakeEntry(short[] comp, int declaredSize, int numDyads, int quadExp)
        {
            int[] a = new int[declaredSize], b = new int[declaredSize]; // zero padded like C
            int n = 0;
            for (int i = 0; i < comp.Length; i += 3)
            {
                int k = comp[i], x = comp[i + 1], y = comp[i + 2];
                a[n] = x; b[n] = y; n++;
                if (k >= 2) { a[n] = -x; b[n] = -y; n++; }
                if (k == 4) { a[n] = y; b[n] = x; n++; a[n] = -y; b[n] = -x; n++; }
            }
            if (n > declaredSize) throw new InvalidOperationException("indeo3 table size");
            VqEntry e = new VqEntry();
            e.Deltas = new ushort[declaredSize];
            e.DeltasM10 = new uint[declaredSize];
            for (int i = 0; i < declaredSize; i++)
            {
                // little-endian PD(a,b): first pixel gets a
                e.Deltas[i] = unchecked((ushort)(b[i] * 256 + a[i]));
                e.DeltasM10[i] = unchecked((uint)(b[i] * (1 << 24) + b[i] * (1 << 16) + a[i] * (1 << 8) + a[i]));
            }
            e.NumDyads = numDyads;
            e.QuadExp = quadExp;
            return e;
        }

        static Indeo3Decoder()
        {
            VqEntry t35 = MakeEntry(T3_5, 79, 79, 13);
            VqTab = new VqEntry[] {
                MakeEntry(T1_1, 195, 195, 7), MakeEntry(T1_2, 159, 159, 9), MakeEntry(T1_3, 133, 133, 10),
                MakeEntry(T1_4, 115, 115, 11), MakeEntry(T1_5, 101, 101, 12), MakeEntry(T1_6, 93, 93, 12),
                MakeEntry(T1_7, 87, 87, 12), MakeEntry(T1_8, 77, 77, 13),
                MakeEntry(T2_1, 195, 195, 7), MakeEntry(T2_2, 159, 159, 9), MakeEntry(T2_3, 133, 133, 10),
                MakeEntry(T2_4, 115, 115, 11), MakeEntry(T2_5, 101, 101, 12), MakeEntry(T2_6, 93, 93, 12),
                MakeEntry(T2_7, 87, 87, 12), MakeEntry(T2_8, 77, 77, 13),
                MakeEntry(T3_1, 128, 128, 11), MakeEntry(T3_2, 79, 79, 13), MakeEntry(T3_3, 79, 79, 13),
                MakeEntry(T3_4, 79, 79, 13), t35, t35, t35, t35 };

            int[] offsets = { 1, 1, 2, -3, -3, 3, 4, 4 };
            int[] deltas = { 0, 1, 0, 4, 4, 1, 0, 1 };
            for (int i = 0; i < 8; i++)
            {
                int step = i + 2;
                for (int j = 0; j < 128; j++)
                    RequantTab[i, j] = unchecked((byte)((j + offsets[i]) / step * step + deltas[i]));
            }
            RequantTab[0, 127] = 126;
            RequantTab[1, 119] = 118; RequantTab[1, 120] = 118;
            RequantTab[2, 126] = 124; RequantTab[2, 127] = 124;
            RequantTab[6, 124] = 120; RequantTab[6, 125] = 120;
            RequantTab[6, 126] = 120; RequantTab[6, 127] = 120;
            RequantTab[1, 7] = 10;
            RequantTab[4, 8] = 10;
        }

        // ---------------------------------------------------------------- state
        sealed class Plane
        {
            public byte[][] Buffers = new byte[2][]; // each includes one INTRA prediction line on top
            public int Width, Height, Pitch;
        }

        struct Cell
        {
            public int XPos, YPos, Width, Height; // in 4x4 blocks
            public int Tree;                       // 0 = MC tree, 1 = VQ tree
            public int Mv;                         // byte offset of the motion vector in packet, -1 = none
        }

        const int RLE_ESC_F9 = 249, RLE_ESC_FA = 250, RLE_ESC_FB = 251, RLE_ESC_FC = 252, RLE_ESC_FD = 253;
        const int BS_8BIT_PEL = 1 << 1, BS_MV_Y_HALF = 1 << 4, BS_MV_X_HALF = 1 << 5, BS_BUFFER = 9;
        const int CELL_STACK_MAX = 20;
        const uint OS_HDR_ID = 0x46524D48; // MKBETAG('F','R','M','H')

        readonly Plane[] planes = new Plane[3];
        int width, height;
        int bufSel;
        int cbOffset;
        int frameFlags;
        int altQuant;               // offset of the alt quant table in pkt

        // current packet + bit reader state
        byte[] pkt;
        int pktEnd;
        int gbStart, gbSizeBits, gbIndex;
        bool needResync;
        int skipBits;
        int nextCellData;
        int lastByte;
        int mcVectors;
        int numVectors;

        /// <summary>Luma plane, Width x Height bytes (8-bit, top-down).</summary>
        public byte[] Y { get; private set; }
        /// <summary>Cb plane, ChromaWidth x ChromaHeight bytes.</summary>
        public byte[] U { get; private set; }
        /// <summary>Cr plane, ChromaWidth x ChromaHeight bytes.</summary>
        public byte[] V { get; private set; }
        public int Width { get { return width; } }
        public int Height { get { return height; } }
        public int ChromaWidth { get { return planes[1].Width; } }
        public int ChromaHeight { get { return (height + 3) >> 2; } }
        /// <summary>Zero-based frame number of the last decoded frame (from the stream header).</summary>
        public uint FrameNumber { get; private set; }

        public Indeo3Decoder(int width, int height)
        {
            Allocate(width, height);
        }

        void Allocate(int w, int h)
        {
            w = (w + 1) & ~1; h = (h + 1) & ~1;
            if (w < 16 || w > 640 || h < 16 || h > 480)
                throw new InvalidDataException("Indeo3: invalid picture dimensions " + w + "x" + h);
            width = w; height = h;
            int cw = ((w >> 2) + 3) & ~3, ch = ((h >> 2) + 3) & ~3;
            for (int p = 0; p < 3; p++)
            {
                Plane pl = new Plane();
                pl.Width = p == 0 ? w : cw;
                pl.Height = p == 0 ? h : ch;
                pl.Pitch = (pl.Width + 15) & ~15;
                for (int b = 0; b < 2; b++)
                {
                    pl.Buffers[b] = new byte[pl.Pitch * (pl.Height + 1)];
                    for (int i = 0; i < pl.Pitch; i++) pl.Buffers[b][i] = 0x40;
                }
                planes[p] = pl;
            }
            Y = new byte[w * h];
            U = new byte[cw * ((h + 3) >> 2)];
            V = new byte[cw * ((h + 3) >> 2)];
        }

        /// <summary>
        /// Decode one compressed frame. Returns true if a new picture is available in Y/U/V,
        /// false for null/sync frames (caller should repeat the previous picture).
        /// Throws InvalidDataException on corrupt data.
        /// </summary>
        public bool Decode(byte[] data, int offset, int length)
        {
            if (length == 0) return false;
            // work on a private copy so that offsets are zero based and reads past the end
            // behave like FFmpeg's zero padding
            pkt = new byte[length + 64];
            Buffer.BlockCopy(data, offset, pkt, 0, length);
            pktEnd = length;

            int yOff, uOff, vOff, ySize, uSize, vSize;
            if (!ParseHeaders(length, out yOff, out vOff, out uOff, out ySize, out vSize, out uSize))
                return false;

            bufSel = (frameFlags >> BS_BUFFER) & 1;
            DecodePlane(planes[0], yOff, ySize, 40);
            DecodePlane(planes[1], uOff, uSize, 10);
            DecodePlane(planes[2], vOff, vSize, 10);

            OutputPlane(planes[0], Y, width, height);
            OutputPlane(planes[1], U, planes[1].Width, (height + 3) >> 2);
            OutputPlane(planes[2], V, planes[2].Width, (height + 3) >> 2);
            return true;
        }

        static uint RL32(byte[] b, int o) { return (uint)(b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)); }
        static int RL16(byte[] b, int o) { return b[o] | (b[o + 1] << 8); }

        bool ParseHeaders(int bufSize, out int yOff, out int vOff, out int uOff,
                          out int ySize, out int vSize, out int uSize)
        {
            yOff = vOff = uOff = ySize = vSize = uSize = 0;
            if (bufSize < 48) throw new InvalidDataException("Indeo3: frame too short");
            uint frameNum = RL32(pkt, 0), word2 = RL32(pkt, 4), checkSum = RL32(pkt, 8), dataSize = RL32(pkt, 12);
            if ((frameNum ^ word2 ^ dataSize ^ OS_HDR_ID) != checkSum)
                throw new InvalidDataException("Indeo3: OS header checksum mismatch");
            const int bs = 16; // bitstream header
            if (RL16(pkt, bs) != 32) throw new InvalidDataException("Indeo3: unsupported codec version");
            FrameNumber = frameNum;
            frameFlags = RL16(pkt, bs + 2);
            long ds = ((long)RL32(pkt, bs + 4) + 7) >> 3;
            cbOffset = pkt[bs + 8];
            if (ds == 16) return false; // sync frame
            ds = Math.Min(ds, bufSize - 16);
            int h = RL16(pkt, bs + 12), w = RL16(pkt, bs + 14);
            if (w != width || h != height)
            {
                if (w < 16 || w > 640 || h < 16 || h > 480 || (w & 3) != 0 || (h & 3) != 0)
                    throw new InvalidDataException("Indeo3: invalid picture dimensions");
                Allocate(w, h);
            }
            long[] starts = { (int)RL32(pkt, bs + 16), (int)RL32(pkt, bs + 20), (int)RL32(pkt, bs + 24) }; // y, v, u
            long[] ends = new long[3];
            for (int j = 0; j < 3; j++)
            {
                ends[j] = ds;
                for (int i = 2; i >= 0; i--)
                    if ((uint)starts[i] < ends[j] && (uint)starts[i] > (uint)starts[j]) ends[j] = starts[i];
            }
            long minO = Math.Min(starts[0], Math.Min(starts[1], starts[2]));
            long maxO = Math.Max(starts[0], Math.Max(starts[1], starts[2]));
            long minS = Math.Min(ends[0] - starts[0], Math.Min(ends[1] - starts[1], ends[2] - starts[2]));
            if (minO < 0 || maxO >= ds - 16 || minO < 32 + 16 || minS <= 0)
                throw new InvalidDataException("Indeo3: one of the y/u/v offsets is invalid");
            yOff = bs + (int)starts[0]; vOff = bs + (int)starts[1]; uOff = bs + (int)starts[2];
            ySize = (int)(ends[0] - starts[0]); vSize = (int)(ends[1] - starts[1]); uSize = (int)(ends[2] - starts[2]);
            altQuant = bs + 32;
            if ((frameFlags & BS_8BIT_PEL) != 0) throw new NotSupportedException("Indeo3: 8-bit pixel format");
            if ((frameFlags & (BS_MV_X_HALF | BS_MV_Y_HALF)) != 0) throw new NotSupportedException("Indeo3: halfpel motion vectors");
            return true;
        }

        /// <summary>Convert 7-bit internal pixels to 8-bit output (shift left by one).</summary>
        void OutputPlane(Plane plane, byte[] dst, int dstPitch, int dstHeight)
        {
            byte[] src = plane.Buffers[bufSel];
            dstHeight = Math.Min(dstHeight, plane.Height);
            for (int y = 0; y < dstHeight; y++)
            {
                int s = plane.Pitch + y * plane.Pitch, d = y * dstPitch;
                for (int x = 0; x < plane.Width; x++)
                    dst[d + x] = (byte)((src[s + x] & 0x7F) << 1);
            }
        }

        // ---------------------------------------------------------------- bit reader
        int GetBits2()
        {
            int idx = gbIndex;
            int bytePos = gbStart + (idx >> 3);
            int v = (bytePos < pkt.Length ? pkt[bytePos] : 0) << 8;
            if (bytePos + 1 < pkt.Length) v |= pkt[bytePos + 1];
            gbIndex += 2;
            return (v >> (14 - (idx & 7))) & 3;
        }

        int BitsLeft { get { return gbSizeBits - gbIndex; } }

        void Resync()
        {
            if (needResync && (gbIndex & 7) == 0)
            {
                gbIndex += skipBits;
                if (gbIndex > gbSizeBits + 8) gbIndex = gbSizeBits + 8; // FFmpeg clamps (size_in_bits_plus8)
                skipBits = 0;
                needResync = false;
            }
        }

        // ---------------------------------------------------------------- plane / tree
        void DecodePlane(Plane plane, int data, int dataSize, int stripWidth)
        {
            uint nv = RL32(pkt, data); data += 4; dataSize -= 4;
            if (nv > 256) throw new InvalidDataException("Indeo3: invalid number of motion vectors");
            if (nv * 2 > dataSize) throw new InvalidDataException("Indeo3: motion vectors out of data");
            numVectors = (int)nv;
            mcVectors = data;
            gbStart = data + (int)nv * 2;
            gbSizeBits = (dataSize - (int)nv * 2) << 3;
            gbIndex = 0;
            skipBits = 0;
            needResync = false;
            lastByte = data + dataSize;

            Cell c = new Cell();
            c.XPos = 0; c.YPos = 0;
            c.Width = plane.Width >> 2; c.Height = plane.Height >> 2;
            c.Tree = 0; c.Mv = -1;
            ParseBintree(plane, 2 /*INTRA_NULL*/, ref c, CELL_STACK_MAX, stripWidth);
        }

        static int SplitCell(int size) { return size > 2 ? (((size + 2) >> 2) << 1) : 1; }

        static InvalidDataException Bad(string m) { return new InvalidDataException("Indeo3: " + m); }

        void CheckCell(Plane plane, ref Cell c)
        {
            if (c.XPos + c.Width > (plane.Width >> 2) || c.YPos + c.Height > (plane.Height >> 2))
                throw Bad("invalid cell");
        }

        void ParseBintree(Plane plane, int code, ref Cell refCell, int depth, int stripWidth)
        {
            if (depth <= 0) throw Bad("stack overflow (corrupted binary tree)");
            Cell cur = refCell;
            if (code == 0) // H_SPLIT
            {
                cur.Height = SplitCell(refCell.Height);
                refCell.YPos += cur.Height;
                refCell.Height -= cur.Height;
                if (refCell.Height <= 0 || cur.Height <= 0) throw Bad("bad H split");
            }
            else if (code == 1) // V_SPLIT
            {
                if (cur.Width > stripWidth)
                    cur.Width = (cur.Width <= (stripWidth << 1) ? 1 : 2) * stripWidth;
                else
                    cur.Width = SplitCell(refCell.Width);
                refCell.XPos += cur.Width;
                refCell.Width -= cur.Width;
                if (refCell.Width <= 0 || cur.Width <= 0) throw Bad("bad V split");
            }

            while (BitsLeft >= 2)
            {
                Resync();
                code = GetBits2();
                switch (code)
                {
                    case 0:
                    case 1:
                        ParseBintree(plane, code, ref cur, depth - 1, stripWidth);
                        break;
                    case 2: // INTRA_NULL
                        if (cur.Tree == 0)
                        {
                            cur.Mv = -1;
                            cur.Tree = 1;
                        }
                        else
                        {
                            Resync();
                            code = GetBits2();
                            if (code >= 2) throw Bad("invalid VQ_NULL code");
                            CheckCell(plane, ref cur);
                            if (cur.Mv < 0) throw Bad("VQ_NULL in intra cell");
                            CopyCell(plane, ref cur);
                            return;
                        }
                        break;
                    case 3: // INTER_DATA
                        if (cur.Tree == 0)
                        {
                            if (!needResync) nextCellData = gbStart + ((gbIndex + 7) >> 3);
                            if (nextCellData >= lastByte) throw Bad("motion vector out of array");
                            int mvIdx = pkt[nextCellData++];
                            if (mvIdx >= numVectors) throw Bad("motion vector index out of range");
                            cur.Mv = mcVectors + (mvIdx << 1);
                            cur.Tree = 1;
                            skipBits += 8; needResync = true;
                        }
                        else
                        {
                            if (!needResync) nextCellData = gbStart + ((gbIndex + 7) >> 3);
                            CheckCell(plane, ref cur);
                            int used = DecodeCell(plane, ref cur, nextCellData, lastByte);
                            skipBits += used << 3; needResync = true;
                            nextCellData += used;
                            return;
                        }
                        break;
                }
            }
            throw Bad("unexpected end of tree data");
        }

        // ---------------------------------------------------------------- pixel helpers
        static ulong RN64(byte[] b, int o)
        {
            return (ulong)RL32(b, o) | ((ulong)RL32(b, o + 4) << 32);
        }
        static void WN64(byte[] b, int o, ulong v)
        {
            for (int i = 0; i < 8; i++) { b[o + i] = (byte)v; v >>= 8; }
        }
        static void WN32(byte[] b, int o, uint v)
        {
            b[o] = (byte)v; b[o + 1] = (byte)(v >> 8); b[o + 2] = (byte)(v >> 16); b[o + 3] = (byte)(v >> 24);
        }
        static void WN16(byte[] b, int o, int v) { b[o] = (byte)v; b[o + 1] = (byte)(v >> 8); }
        static ulong Replicate64(ulong a) { a &= 0x00FF00FF00FF00FFUL; return a | (a << 8); }
        static uint Replicate32(uint a) { a &= 0x00FF00FFU; return a | (a << 8); }

        static void Fill64(byte[] b, int dst, ulong pix, int n, int rowOffset)
        {
            for (; n > 0; dst += rowOffset, n--) WN64(b, dst, pix);
        }
        static void CopyBlock(byte[] db, int dst, byte[] sb, int src, int w, int pitch, int h)
        {
            for (int i = 0; i < h; i++, dst += pitch, src += pitch)
                Buffer.BlockCopy(sb, src, db, dst, w);
        }
        static void Avg32(byte[] db, int dst, byte[] sb, int src, int refo)
        {
            uint v = unchecked(((RL32(sb, src) + RL32(db, refo)) >> 1) & 0x7F7F7F7FU);
            WN32(db, dst, v);
        }
        static void Avg64(byte[] db, int dst, byte[] sb, int src, int refo)
        {
            ulong v = unchecked(((RN64(sb, src) + RN64(db, refo)) >> 1) & 0x7F7F7F7F7F7F7F7FUL);
            WN64(db, dst, v);
        }

        void MvOf(ref Cell c, out int mvX, out int mvY)
        {
            if (c.Mv >= 0) { mvY = (sbyte)pkt[c.Mv]; mvX = (sbyte)pkt[c.Mv + 1]; }
            else { mvX = mvY = 0; }
        }

        void CopyCell(Plane plane, ref Cell c)
        {
            int offDst = (c.YPos << 2) * plane.Pitch + (c.XPos << 2) + plane.Pitch;
            int mvX, mvY;
            MvOf(ref c, out mvX, out mvY);
            if ((c.YPos << 2) + mvY < -1 || (c.XPos << 2) + mvX < 0 ||
                ((c.YPos + c.Height) << 2) + mvY > plane.Height ||
                ((c.XPos + c.Width) << 2) + mvX > plane.Width)
                throw Bad("motion vectors point out of the frame");
            int src = offDst + mvY * plane.Pitch + mvX;
            CopyBlock(plane.Buffers[bufSel], offDst, plane.Buffers[bufSel ^ 1], src, c.Width << 2, plane.Pitch, c.Height << 2);
        }

        // ---------------------------------------------------------------- cell decoding
        int DecodeCell(Plane plane, ref Cell cell, int dataPtr, int lastPtr)
        {
            int dataStart = dataPtr;
            if (dataPtr >= lastPtr) throw Bad("attempt to read past end of buffer");
            int code = pkt[dataPtr++];
            int mode = code >> 4, vqIndex = code & 0xF;

            byte[] cur = plane.Buffers[bufSel];
            int block = (cell.YPos << 2) * plane.Pitch + (cell.XPos << 2) + plane.Pitch;
            byte[] refBuf = null;
            int refBlock = 0;

            if (cell.Mv < 0)
            {
                refBuf = cur; refBlock = block - plane.Pitch;
            }
            else if (mode >= 10)
            {
                CopyCell(plane, ref cell);
            }
            else
            {
                int mvX, mvY;
                MvOf(ref cell, out mvX, out mvY);
                if ((cell.YPos << 2) + mvY < -1 || (cell.XPos << 2) + mvX < 0 ||
                    ((cell.YPos + cell.Height) << 2) + mvY > plane.Height ||
                    ((cell.XPos + cell.Width) << 2) + mvX > plane.Width)
                    throw Bad("motion vectors point out of the frame");
                refBuf = plane.Buffers[bufSel ^ 1];
                refBlock = block + mvY * plane.Pitch + mvX;
            }

            int primIndx, secondIndx;
            if (mode == 1 || mode == 4)
            {
                int aq = pkt[altQuant + vqIndex];
                primIndx = (aq >> 4) + cbOffset;
                secondIndx = (aq & 0xF) + cbOffset;
            }
            else
            {
                vqIndex += cbOffset;
                primIndx = secondIndx = vqIndex;
            }
            if (primIndx >= 24 || secondIndx >= 24) throw Bad("invalid VQ table indexes");

            VqEntry[] delta = { VqTab[secondIndx], VqTab[primIndx] };
            bool[] swapQuads = { secondIndx >= 16, primIndx >= 16 };

            if (vqIndex >= 8 && refBuf != null)
            {
                int q = vqIndex & 7;
                for (int x = 0; x < cell.Width << 2; x++)
                    refBuf[refBlock + x] = RequantTab[q, refBuf[refBlock + x] & 127];
            }

            switch (mode)
            {
                case 0: case 1: case 3: case 4:
                    if (mode >= 3 && cell.Mv >= 0) throw Bad("mode 3/4 applied to an INTER cell");
                    DecodeCellData(ref cell, cur, block, refBuf, refBlock, plane.Pitch, 0, mode >= 3 ? 1 : 0,
                                   mode, delta, swapQuads, ref dataPtr, lastPtr);
                    break;
                case 10: case 11:
                    if (mode == 10 && cell.Mv < 0)
                    {
                        DecodeCellData(ref cell, cur, block, refBuf, refBlock, plane.Pitch, 1, 1,
                                       mode, delta, swapQuads, ref dataPtr, lastPtr);
                    }
                    else
                    {
                        if (mode == 11 && cell.Mv < 0) throw Bad("mode 11 used for an INTRA cell");
                        DecodeCellData(ref cell, cur, block, cur, block, plane.Pitch, mode == 10 ? 1 : 0, 1,
                                       mode, delta, swapQuads, ref dataPtr, lastPtr);
                    }
                    break;
                default:
                    throw Bad("unsupported coding mode " + mode);
            }
            return dataPtr - dataStart;
        }

        void DecodeCellData(ref Cell cell, byte[] buf, int block, byte[] rbuf, int refBlock,
                            int rowOffset, int hZoom, int vZoom, int mode, VqEntry[] delta, bool[] swapQuads,
                            ref int dataPtr, int lastPtr)
        {
            int rleBlocks = 0;
            bool skipFlag = false, isFirstRow = true;
            bool hasMv = cell.Mv >= 0;
            int blkRowOffset = (rowOffset << (2 + vZoom)) - (cell.Width << 2);
            int lineOffset = vZoom != 0 ? rowOffset : 0;

            if ((cell.Height & vZoom) != 0 || (cell.Width & hZoom) != 0) throw Bad("invalid VQ data");

            for (int y = 0; y < cell.Height; isFirstRow = false, y += 1 + vZoom)
            {
                for (int x = 0; x < cell.Width; x += 1 + hZoom)
                {
                    int rf = refBlock;
                    int dst = block;

                    if (rleBlocks > 0)
                    {
                        if (mode <= 4)
                        {
                            if (hasMv || !skipFlag) CopyBlock(buf, dst, rbuf, rf, 4, rowOffset, 4 << vZoom);
                        }
                        else if (mode == 10 && !hasMv)
                        {
                            ulong pix64 = RN64(rbuf, rf);
                            if (isFirstRow)
                            {
                                pix64 = Replicate64(pix64);
                                Fill64(buf, dst + rowOffset, pix64, 7, rowOffset);
                                Avg64(buf, dst, rbuf, rf, dst + rowOffset);
                            }
                            else Fill64(buf, dst, pix64, 8, rowOffset);
                        }
                        rleBlocks--;
                    }
                    else
                    {
                        for (int line = 0; line < 4; )
                        {
                            int numLines = 1;
                            bool isTopOfCell = isFirstRow && line == 0;
                            VqEntry dt = mode <= 4 ? delta[line & 1] : delta[1];
                            if (dataPtr >= lastPtr) throw Bad("mode " + mode + ": attempt to read past end of buffer");
                            int code = pkt[dataPtr++];
                            if (code < 248)
                            {
                                int dyad1, dyad2;
                                if (code < dt.NumDyads)
                                {
                                    if (dataPtr >= lastPtr) throw Bad("mode " + mode + ": attempt to read past end of buffer");
                                    dyad1 = pkt[dataPtr++];
                                    dyad2 = code;
                                    if (dyad1 >= dt.NumDyads || dyad1 >= 248) throw Bad("invalid VQ data");
                                }
                                else
                                {
                                    code -= dt.NumDyads;
                                    dyad1 = code / dt.QuadExp;
                                    dyad2 = code % dt.QuadExp;
                                    if (swapQuads[line & 1]) { int t = dyad1; dyad1 = dyad2; dyad2 = t; }
                                }
                                if (mode <= 4)
                                {
                                    WN16(buf, dst + lineOffset, (RL16(rbuf, rf) + dt.Deltas[dyad1]) & 0x7F7F);
                                    WN16(buf, dst + lineOffset + 2, (RL16(rbuf, rf + 2) + dt.Deltas[dyad2]) & 0x7F7F);
                                    if (mode >= 3)
                                    {
                                        if (isTopOfCell && cell.YPos == 0)
                                            Buffer.BlockCopy(buf, dst + rowOffset, buf, dst, 4);
                                        else
                                            Avg32(buf, dst, rbuf, rf, dst + rowOffset);
                                    }
                                }
                                else if (mode == 10 && !hasMv)
                                {
                                    if (isTopOfCell)
                                    {
                                        WN32(buf, dst + rowOffset, unchecked((Replicate32(RL32(rbuf, rf)) + dt.DeltasM10[dyad1]) & 0x7F7F7F7FU));
                                        WN32(buf, dst + rowOffset + 4, unchecked((Replicate32(RL32(rbuf, rf + 4)) + dt.DeltasM10[dyad2]) & 0x7F7F7F7FU));
                                    }
                                    else
                                    {
                                        WN32(buf, dst + rowOffset, unchecked((RL32(rbuf, rf) + dt.DeltasM10[dyad1]) & 0x7F7F7F7FU));
                                        WN32(buf, dst + rowOffset + 4, unchecked((RL32(rbuf, rf + 4) + dt.DeltasM10[dyad2]) & 0x7F7F7F7FU));
                                    }
                                    if (isTopOfCell && cell.YPos == 0)
                                        Buffer.BlockCopy(buf, dst + rowOffset, buf, dst, 8);
                                    else
                                        Avg64(buf, dst, rbuf, rf, dst + rowOffset);
                                }
                                else
                                {
                                    if (mode == 10)
                                    {
                                        WN32(buf, dst, unchecked((RL32(buf, dst) + dt.DeltasM10[dyad1]) & 0x7F7F7F7FU));
                                        WN32(buf, dst + 4, unchecked((RL32(buf, dst + 4) + dt.DeltasM10[dyad2]) & 0x7F7F7F7FU));
                                        WN32(buf, dst + rowOffset, unchecked((RL32(buf, dst + rowOffset) + dt.DeltasM10[dyad1]) & 0x7F7F7F7FU));
                                        WN32(buf, dst + rowOffset + 4, unchecked((RL32(buf, dst + rowOffset + 4) + dt.DeltasM10[dyad2]) & 0x7F7F7F7FU));
                                    }
                                    else
                                    {
                                        WN16(buf, dst, (RL16(buf, dst) + dt.Deltas[dyad1]) & 0x7F7F);
                                        WN16(buf, dst + 2, (RL16(buf, dst + 2) + dt.Deltas[dyad2]) & 0x7F7F);
                                        WN16(buf, dst + rowOffset, (RL16(buf, dst + rowOffset) + dt.Deltas[dyad1]) & 0x7F7F);
                                        WN16(buf, dst + rowOffset + 2, (RL16(buf, dst + rowOffset + 2) + dt.Deltas[dyad2]) & 0x7F7F);
                                    }
                                }
                            }
                            else
                            {
                                switch (code)
                                {
                                    case RLE_ESC_FC:
                                    case 255:
                                    case 254:
                                    case RLE_ESC_FD:
                                        if (code == RLE_ESC_FC) { skipFlag = false; rleBlocks = 1; code = 253; }
                                        numLines = 257 - code - line;
                                        if (numLines <= 0) throw Bad("RLE code not allowed at the current line");
                                        if (mode <= 4) CopyBlock(buf, dst, rbuf, rf, 4, rowOffset, numLines << vZoom);
                                        else if (mode == 10 && !hasMv) LinesCopyM10(buf, dst, rbuf, rf, rowOffset, numLines, isTopOfCell);
                                        break;
                                    case RLE_ESC_FB:
                                        {
                                            if (dataPtr >= lastPtr) throw Bad("mode " + mode + ": attempt to read past end of buffer");
                                            code = pkt[dataPtr++];
                                            rleBlocks = (code & 0x1F) - 1;
                                            if (code >= 64 || rleBlocks < 0) throw Bad("RLE-FB invalid counter");
                                            skipFlag = (code & 0x20) != 0;
                                            numLines = 4 - line;
                                            if (mode >= 10 || (hasMv || !skipFlag))
                                            {
                                                if (mode <= 4) CopyBlock(buf, dst, rbuf, rf, 4, rowOffset, numLines << vZoom);
                                                else if (mode == 10 && !hasMv) LinesCopyM10(buf, dst, rbuf, rf, rowOffset, numLines, isTopOfCell);
                                            }
                                        }
                                        break;
                                    case RLE_ESC_F9:
                                    case RLE_ESC_FA:
                                        if (code == RLE_ESC_F9) { skipFlag = true; rleBlocks = 1; }
                                        if (line != 0) throw Bad("RLE code not allowed at the current line");
                                        numLines = 4;
                                        if (hasMv && mode <= 4)
                                            CopyBlock(buf, dst, rbuf, rf, 4, rowOffset, numLines << vZoom);
                                        break;
                                    default:
                                        throw Bad("unsupported RLE code");
                                }
                            }
                            line += numLines;
                            rf += rowOffset * (numLines << vZoom);
                            dst += rowOffset * (numLines << vZoom);
                        }
                    }
                    block += 4 << hZoom;
                    refBlock += 4 << hZoom;
                }
                refBlock += blkRowOffset;
                block += blkRowOffset;
            }
        }

        static void LinesCopyM10(byte[] buf, int dst, byte[] rbuf, int rf, int rowOffset, int numLines, bool isTopOfCell)
        {
            ulong pix64 = RN64(rbuf, rf);
            if (isTopOfCell)
            {
                pix64 = Replicate64(pix64);
                Fill64(buf, dst + rowOffset, pix64, (numLines << 1) - 1, rowOffset);
                Avg64(buf, dst, rbuf, rf, dst + rowOffset);
            }
            else Fill64(buf, dst, pix64, numLines << 1, rowOffset);
        }
    }
}
