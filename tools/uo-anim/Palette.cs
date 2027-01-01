// SPDX-License-Identifier: BSD-2-Clause

// Turns the rendered colours of one (action, direction) block into a 256 entry
// RGB555 palette. Median cut with every tie broken by colour value, so the same
// pixels always give the same palette.

using System;
using System.Collections.Generic;

namespace UoAnim
{
    public static class Palette
    {
        // Pure black and pure white are never drawn: 0 means "transparent" to most UO tools, and the
        // game's art stops short of both.
        private const ushort White = 0x7FFF, NearBlack = 0x0421, NearWhite = 0x7BDE;

        public static ushort To555(byte r, byte g, byte b)
        {
            int c = ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3);
            return c == 0 ? NearBlack : (ushort)c;
        }

        public static List<IndexedFrame> Index(IReadOnlyList<Sprite> sprites, out ushort[] palette)
        {
            var histogram = new SortedDictionary<ushort, int>();
            foreach (var s in sprites)
                foreach (int c in s.Colors)
                    if (c >= 0)
                        histogram[(ushort)c] = histogram.GetValueOrDefault((ushort)c) + 1;

            var colors = new List<(ushort C, int N)>();
            foreach (var kv in histogram) colors.Add((kv.Key, kv.Value));

            var entries = colors.Count <= UoFormat.PaletteSize ? colors.ConvertAll(x => x.C) : MedianCut(colors, UoFormat.PaletteSize);
            palette = entries.ToArray();
            for (int i = 0; i < palette.Length; i++)
                if (palette[i] == 0) palette[i] = NearBlack;
                else if (palette[i] == White) palette[i] = NearWhite;

            var lookup = new Dictionary<ushort, short>();
            foreach (var (c, _) in colors) lookup[c] = Nearest(palette, c);

            var frames = new List<IndexedFrame>(sprites.Count);
            foreach (var s in sprites)
            {
                var f = new IndexedFrame
                {
                    CenterX = s.CenterX, CenterY = s.CenterY, Width = s.Width, Height = s.Height,
                    Pixels = new short[s.Colors.Length]
                };
                for (int i = 0; i < s.Colors.Length; i++)
                    f.Pixels[i] = s.Colors[i] < 0 ? (short)-1 : lookup[(ushort)s.Colors[i]];
                frames.Add(f);
            }
            return frames;
        }

        private static int Channel(ushort c, int ch) => (c >> (ch * 5)) & 31;

        private static List<ushort> MedianCut(List<(ushort C, int N)> colors, int count)
        {
            var boxes = new List<List<(ushort C, int N)>> { colors };

            while (boxes.Count < count)
            {
                int best = -1, bestChannel = 0;
                long bestScore = 0;
                for (int i = 0; i < boxes.Count; i++)
                {
                    if (boxes[i].Count < 2) continue;
                    long population = 0;
                    foreach (var x in boxes[i]) population += x.N;
                    for (int ch = 0; ch < 3; ch++)
                    {
                        int lo = 31, hi = 0;
                        foreach (var x in boxes[i])
                        {
                            lo = Math.Min(lo, Channel(x.C, ch));
                            hi = Math.Max(hi, Channel(x.C, ch));
                        }
                        long score = (hi - lo) * population;
                        if (score > bestScore) { bestScore = score; best = i; bestChannel = ch; }
                    }
                }
                if (best < 0) break;

                var box = boxes[best];
                int c0 = bestChannel;
                box.Sort((a, b) => Channel(a.C, c0) != Channel(b.C, c0) ? Channel(a.C, c0) - Channel(b.C, c0) : a.C - b.C);

                long total = 0, seen = 0;
                foreach (var x in box) total += x.N;
                int cut = 1;
                for (int i = 0; i < box.Count - 1; i++)
                {
                    seen += box[i].N;
                    cut = i + 1;
                    if (seen * 2 >= total) break;
                }

                boxes[best] = box.GetRange(0, cut);
                boxes.Add(box.GetRange(cut, box.Count - cut));
            }

            var result = new List<ushort>(boxes.Count);
            foreach (var box in boxes)
            {
                long r = 0, g = 0, b = 0, n = 0;
                foreach (var x in box)
                {
                    r += (long)Channel(x.C, 2) * x.N;
                    g += (long)Channel(x.C, 1) * x.N;
                    b += (long)Channel(x.C, 0) * x.N;
                    n += x.N;
                }
                ushort c = (ushort)((((r + n / 2) / n) << 10) | (((g + n / 2) / n) << 5) | ((b + n / 2) / n));
                result.Add(c == 0 ? (ushort)0x0421 : c);
            }
            return result;
        }

        private static short Nearest(ushort[] palette, ushort c)
        {
            int best = 0, bestDistance = int.MaxValue;
            for (int i = 0; i < palette.Length; i++)
            {
                int d = 0;
                for (int ch = 0; ch < 3; ch++)
                {
                    int diff = Channel(palette[i], ch) - Channel(c, ch);
                    d += diff * diff;
                }
                if (d < bestDistance) { bestDistance = d; best = i; }
            }
            return (short)best;
        }
    }
}
