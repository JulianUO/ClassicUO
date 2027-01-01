// SPDX-License-Identifier: BSD-2-Clause

// A PNG to look at a .vd the way the client draws it: one row per facing on
// screen (all 8, with the client's mirroring), one column per frame.

using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;

namespace UoAnim
{
    public static class Sheet
    {
        // Rows go clockwise on screen from "facing the camera".
        private static readonly (int Stored, bool Mirror)[] Facings =
        {
            (0, false), (1, false), (2, false), (3, false), (4, false), (3, true), (2, true), (1, true)
        };

        public static void Write(string path, byte[][] blocks, int action, int scale = 1)
        {
            var decoded = new DecodedBlock[UoFormat.Directions];
            int frames = 0, left = 1, right = 1, up = 1, down = 1;
            for (int d = 0; d < UoFormat.Directions; d++)
            {
                var block = blocks[action * UoFormat.Directions + d];
                if (block == null) continue;
                decoded[d] = UoFormat.DecodeBlock(block);
                frames = Math.Max(frames, decoded[d].Frames.Length);
                foreach (var f in decoded[d].Frames)
                {
                    int reach = Math.Max(f.CenterX, f.Width - f.CenterX); // mirroring swaps the sides
                    left = Math.Max(left, reach);
                    right = Math.Max(right, reach);
                    up = Math.Max(up, f.Height + f.CenterY);
                    down = Math.Max(down, -f.CenterY);
                }
            }
            if (frames == 0) throw new InvalidOperationException("That action has no frames");

            int cw = left + right + 4, ch = up + down + 4;
            int width = cw * frames, height = ch * Facings.Length;
            var rgb = new byte[width * height * 3];

            for (int i = 0; i < rgb.Length; i += 3)
            {
                rgb[i] = 70; rgb[i + 1] = 82; rgb[i + 2] = 60;
            }

            void Put(int x, int y, int r, int g, int b)
            {
                if (x < 0 || y < 0 || x >= width || y >= height) return;
                int p = (y * width + x) * 3;
                rgb[p] = (byte)r; rgb[p + 1] = (byte)g; rgb[p + 2] = (byte)b;
            }

            for (int row = 0; row < Facings.Length; row++)
            {
                var (stored, mirror) = Facings[row];
                if (decoded[stored] == null) continue;

                for (int column = 0; column < decoded[stored].Frames.Length; column++)
                {
                    var f = decoded[stored].Frames[column];
                    int anchorX = column * cw + 2 + left, anchorY = row * ch + 2 + up;

                    // The anchor is the tile centre: a 44x44 diamond, drawn under the sprite.
                    for (int dx = -22; dx <= 22; dx++)
                    {
                        Put(anchorX + dx, anchorY + (22 - Math.Abs(dx)), 100, 112, 88);
                        Put(anchorX + dx, anchorY - (22 - Math.Abs(dx)), 100, 112, 88);
                    }

                    for (int y = 0; y < f.Height; y++)
                    {
                        for (int x = 0; x < f.Width; x++)
                        {
                            int index = f.Pixels[y * f.Width + x];
                            if (index < 0) continue;
                            int c = decoded[stored].Palette[index];
                            int sx = mirror ? anchorX + f.CenterX - 1 - x : anchorX - f.CenterX + x;
                            int sy = anchorY - f.Height - f.CenterY + y;
                            Put(sx, sy, Expand(c >> 10), Expand(c >> 5), Expand(c));
                        }
                    }
                }
            }

            WritePng(path, width, height, rgb, scale);
        }

        private static int Expand(int v) => (v & 31) * 255 / 31;

        private static void WritePng(string path, int width, int height, byte[] rgb, int scale)
        {
            int w = width * scale, h = height * scale;
            var raw = new MemoryStream();
            using (var z = new ZLibStream(raw, CompressionLevel.Optimal, true))
            {
                var line = new byte[1 + w * 3];
                for (int y = 0; y < h; y++)
                {
                    for (int x = 0; x < w; x++)
                        Array.Copy(rgb, (y / scale * width + x / scale) * 3, line, 1 + x * 3, 3);
                    z.Write(line);
                }
            }

            using var file = File.Create(path);
            file.Write(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 });

            var header = new byte[13];
            WriteBigEndian(header, 0, (uint)w);
            WriteBigEndian(header, 4, (uint)h);
            header[8] = 8;
            header[9] = 2;
            Chunk(file, "IHDR", header);
            Chunk(file, "IDAT", raw.ToArray());
            Chunk(file, "IEND", Array.Empty<byte>());
        }

        private static void Chunk(Stream s, string type, byte[] data)
        {
            var buffer = new byte[12 + data.Length];
            WriteBigEndian(buffer, 0, (uint)data.Length);
            for (int i = 0; i < 4; i++) buffer[4 + i] = (byte)type[i];
            data.CopyTo(buffer, 8);

            uint crc = 0xFFFFFFFF;
            for (int i = 4; i < 8 + data.Length; i++)
            {
                crc ^= buffer[i];
                for (int k = 0; k < 8; k++) crc = (crc & 1) != 0 ? (crc >> 1) ^ 0xEDB88320 : crc >> 1;
            }
            WriteBigEndian(buffer, 8 + data.Length, ~crc);
            s.Write(buffer);
        }

        private static void WriteBigEndian(byte[] b, int at, uint v)
        {
            b[at] = (byte)(v >> 24); b[at + 1] = (byte)(v >> 16); b[at + 2] = (byte)(v >> 8); b[at + 3] = (byte)v;
        }
    }
}
