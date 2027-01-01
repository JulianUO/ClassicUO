// SPDX-License-Identifier: BSD-2-Clause

using System;
using Microsoft.Xna.Framework;

namespace ClassicUO.Game.Auras
{
    /// <summary>
    /// What an aura is painted around: the silhouettes of one pose, on a canvas of game pixels.
    /// </summary>
    internal sealed class AuraCanvas
    {
        public int Width { get; private set; }
        public int Height { get; private set; }

        /// <summary>Where the mobile stands, in canvas pixels.</summary>
        public int AnchorX { get; private set; }
        public int AnchorY { get; private set; }

        /// <summary>The figure that has the aura (the mount, or the whole creature): RGBA as the client packs it.</summary>
        public uint[] Subject = Array.Empty<uint>();

        /// <summary>Who rides it. Never tinted, only lit along the edges.</summary>
        public uint[] Rider = Array.Empty<uint>();

        /// <summary>Earlier poses of the figure, for after-images. Index 0 is one frame ago.</summary>
        public readonly uint[][] Previous = { Array.Empty<uint>(), Array.Empty<uint>(), Array.Empty<uint>(), Array.Empty<uint>() };

        /// <summary>The result: premultiplied RGBA to draw over the scene.</summary>
        public uint[] Pixels = Array.Empty<uint>();

        internal byte[] Distance = Array.Empty<byte>();
        internal int[] Scratch = Array.Empty<int>();

        public int Length => Width * Height;

        public void Resize(int width, int height, int anchorX, int anchorY)
        {
            Width = width;
            Height = height;
            AnchorX = anchorX;
            AnchorY = anchorY;

            if (Subject.Length < Length)
            {
                Subject = new uint[Length];
                Rider = new uint[Length];
                Pixels = new uint[Length];
                Distance = new byte[Length];
                Scratch = new int[Length];

                for (int i = 0; i < Previous.Length; i++)
                {
                    Previous[i] = new uint[Length];
                }
            }

            Array.Clear(Subject, 0, Length);
            Array.Clear(Rider, 0, Length);

            for (int i = 0; i < Previous.Length; i++)
            {
                Array.Clear(Previous[i], 0, Length);
            }
        }

        /// <summary>Stamps one frame with its top-left corner relative to the anchor.</summary>
        public void Stamp(uint[] layer, uint[] frame, int frameWidth, int frameHeight, int x, int y, bool mirror)
        {
            x += AnchorX;
            y += AnchorY;

            for (int row = Math.Max(0, -y); row < frameHeight && row + y < Height; row++)
            {
                for (int col = Math.Max(0, -x); col < frameWidth && col + x < Width; col++)
                {
                    uint pixel = frame[row * frameWidth + (mirror ? frameWidth - 1 - col : col)];

                    if (pixel >> 24 != 0)
                    {
                        layer[(row + y) * Width + col + x] = pixel;
                    }
                }
            }
        }
    }

    /// <summary>
    /// Paints an aura around a silhouette, pixel by pixel, on the game-pixel grid. No art of its own and
    /// no GPU: the same input always gives the same pixels, and it works for any body in any pose.
    /// </summary>
    internal static class AuraPainter
    {
        /// <summary>Steps in one loop of the animation, and how long each lasts.</summary>
        public const int STEPS = 20;
        public const int STEP_MS = 100;

        /// <summary>Length of the charge that plays when an aura gathers on a mount.</summary>
        public const int GATHER_MS = 1400;

        // [level] for levels 0 to 5: 4 is the look that was first approved, 5 is a boss.
        private static readonly float[] TINT = { 0, 0.7f, 0.85f, 0.95f, 1, 1 };
        private static readonly float[] REACH = { 0, 0, 0.6f, 0.75f, 1, 1.6f };
        private static readonly float[] STRENGTH = { 0, 0, 0.75f, 0.9f, 1, 1.1f };
        private static readonly float[] COUNT = { 0, 0, 0.25f, 0.5f, 1, 2.2f };
        private static readonly float[] GROUND = { 0, 0, 0.8f, 0.9f, 1, 1.35f };
        private static readonly int[] MARGIN = { 8, 10, 26, 34, 46, 66 };

        /// <summary>Room the canvas needs around the figure for a given level.</summary>
        public static int Margin(int level) => MARGIN[Math.Clamp(level, 0, AuraCatalog.MAX_LEVEL)];

        /// <summary>How far to the sides of the anchor, and below it, what lies on the ground can reach.</summary>
        public static (int Side, int Below) GroundReach(AuraDefinition aura, int level, int figureWidth, int figureHeight)
        {
            level = Math.Clamp(level, 1, AuraCatalog.MAX_LEVEL);
            float side = 0, below = 0;

            foreach (AuraEffect e in aura.Effects)
            {
                if (level < e.Level)
                {
                    continue;
                }

                if (e.Type == AuraEffectType.Ground)
                {
                    float scale = GroundScale(level, figureWidth) * (e.Pulse == AuraPulse.Heartbeat ? 1.27f : 1);
                    side = Math.Max(side, e.Rx * scale * 1.4f);
                    below = Math.Max(below, e.Ry * scale * 1.4f - 7);
                }
                else if (e.Type == AuraEffectType.Mist)
                {
                    float scale = GroundScale(Math.Max(level, 3), figureWidth);
                    side = Math.Max(side, 44 * scale * 1.5f);
                    below = Math.Max(below, 13 * scale * 1.5f);
                }
            }

            if (level >= 5)
            {
                float ring = 18 + 52 * SizeOf(figureHeight) + 4;
                side = Math.Max(side, ring);
                below = Math.Max(below, ring / 2.2f - 7);
            }

            return ((int)MathF.Ceiling(side), (int)MathF.Ceiling(below));
        }

        // the ground grows with the figure, but not without end
        private static float GroundScale(int level, int figureWidth) => GROUND[Math.Max(level, 4)] * Math.Clamp(figureWidth / 80f, 1f, 1.8f);

        private static float SizeOf(int figureHeight) => Math.Clamp(figureHeight / 75f, 0.75f, 2f);

        private struct Box
        {
            public int X0, Y0, X1, Y1;
            public int Width => X1 - X0 + 1;
            public int Height => Y1 - Y0 + 1;
        }

        private readonly struct Context
        {
            public readonly AuraCanvas C;
            public readonly AuraDefinition Aura;
            public readonly int Level, Step, TrailX, TrailY;
            public readonly float T, Size;
            public readonly Box Box;

            public Context(AuraCanvas c, AuraDefinition aura, int level, int step, int trailX, int trailY, Box box)
            {
                C = c;
                Aura = aura;
                Level = level;
                Step = step;
                T = step / (float)STEPS;
                TrailX = trailX;
                TrailY = trailY;
                Box = box;
                Size = SizeOf(box.Height);
            }

            public bool In(int x, int y) => x >= 0 && y >= 0 && x < C.Width && y < C.Height;

            public bool Subject(int x, int y) => In(x, y) && C.Subject[y * C.Width + x] >> 24 != 0;

            public bool Rider(int x, int y) => In(x, y) && C.Rider[y * C.Width + x] >> 24 != 0;

            public bool Free(int x, int y) => C.Subject[y * C.Width + x] >> 24 == 0 && C.Rider[y * C.Width + x] >> 24 == 0;

            // noise and dither are pinned to the anchor, so they do not jump when the canvas changes size
            public float U(int x) => x - C.AnchorX + 256;
            public float V(int y) => y - C.AnchorY + 256;
            public float Dither(int x, int y) => Bayer((x - C.AnchorX) & 1, (y - C.AnchorY) & 1);
        }

        /// <param name="trailX">Screen direction behind the figure (-1, 0 or 1).</param>
        /// <param name="trailY">Screen direction behind the figure (-1, 0 or 1).</param>
        /// <param name="gather">Progress of the charge from 0 to 1, or negative when none is playing.</param>
        public static void Paint(AuraCanvas c, AuraDefinition aura, int level, int step, int trailX, int trailY, float gather = -1)
        {
            Array.Clear(c.Pixels, 0, c.Length);
            level = Math.Clamp(level, 1, AuraCatalog.MAX_LEVEL);
            step = ((step % STEPS) + STEPS) % STEPS;

            if (!FindBox(c, out Box box))
            {
                return;
            }

            var k = new Context(c, aura, level, step, trailX, trailY, box);
            Distances(c);

            // before the charge bursts, only the motes falling in are seen
            if (gather >= 0 && gather < 0.6f)
            {
                GatherMotes(k, gather / 0.6f);

                return;
            }

            foreach (AuraEffect e in aura.Effects)
            {
                if (level >= e.Level)
                {
                    Behind(k, e);
                }
            }

            if (level >= 5)
            {
                Columns(k);
                Shockwave(k);
            }

            Body(k);

            foreach (AuraEffect e in aura.Effects)
            {
                if (level >= e.Level)
                {
                    Front(k, e);
                }
            }

            if (gather >= 0.6f)
            {
                GatherBurst(k, (gather - 0.6f) / 0.4f);
            }
        }

        // ------------------------------------------------------------ behind the figure

        private static void Behind(in Context k, AuraEffect e)
        {
            switch (e.Type)
            {
                case AuraEffectType.Ground: Ground(k, e); break;
                case AuraEffectType.Halo: Halo(k, e); break;
                case AuraEffectType.Flames: Flames(k, e); break;
                case AuraEffectType.Rays: Rays(k, e); break;
                case AuraEffectType.Cloud: Cloud(k, e); break;
                case AuraEffectType.Smoke: Smoke(k, e); break;
                case AuraEffectType.Ghosts: Ghosts(k, e); break;
            }
        }

        private static float Beat(float t)
        {
            float x = t * 2 % 1;

            return Math.Max(Gauss((x - 0.12f) / 0.07f), 0.7f * Gauss((x - 0.38f) / 0.08f));
        }

        private static float Gauss(float x) => MathF.Exp(-x * x);

        private static void Ground(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            float beat = e.Pulse == AuraPulse.Heartbeat ? Beat(k.T) : 0;
            float alpha = (e.Alpha + 0.2f * beat) * GROUND[k.Level];
            alpha = Math.Min(alpha, 0.85f);

            float scale = GroundScale(k.Level, k.Box.Width);
            float rx = e.Rx * scale * (1 + 0.27f * beat);
            float ry = e.Ry * scale * (1 + 0.23f * beat);
            int cy = c.AnchorY - 7;

            for (int y = Math.Max(0, (int)(cy - ry * 1.4f)); y < Math.Min(c.Height, cy + ry * 1.4f); y++)
            {
                for (int x = Math.Max(0, (int)(c.AnchorX - rx * 1.4f)); x < Math.Min(c.Width, c.AnchorX + rx * 1.4f); x++)
                {
                    float dx = (x - c.AnchorX) / rx, dy = (y - cy) / ry;
                    float v = 1 - MathF.Sqrt(dx * dx + dy * dy) - (Noise(k.U(x), k.V(y) + k.T * 24, 6, 4) - 0.5f) * 0.35f;
                    v += k.Dither(x, y) * 0.18f;

                    if (v >= 0 && k.Free(x, y))
                    {
                        Blend(c, x, y, e.Color(0), alpha * (v >= 0.5f ? 1 : v >= 0.25f ? 0.65f : 0.35f));
                    }
                }
            }
        }

        private static void Halo(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            float reach = k.Level >= 5 ? REACH[5] : REACH[k.Level];
            float pulse = 1;

            if (e.Pulse == AuraPulse.Flicker && k.Step % 7 < 2)
            {
                pulse = 1.35f;
            }
            else if (e.Pulse == AuraPulse.Heartbeat)
            {
                reach *= 0.4f + 0.75f * Beat(k.T);
            }

            int bands = Math.Min(e.Radii.Length, e.Alphas.Length);

            if (bands == 0)
            {
                return;
            }

            float last = e.Radii[bands - 1] * reach;

            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    int d = c.Distance[y * c.Width + x];

                    if (d == 0 || d > last + 3 || !k.Free(x, y))
                    {
                        continue;
                    }

                    float dd = d + (Noise(k.U(x), k.V(y) + k.T * 40, 5, 8) - 0.5f) * 1.6f + k.Dither(x, y) * 1.2f;
                    float previous = 0;

                    for (int i = 0; i < bands; i++)
                    {
                        float r = e.Radii[i] * reach;

                        if (dd > previous && dd <= r)
                        {
                            Blend(c, x, y, e.Color(0), Math.Min(1, e.Alphas[i] * pulse * STRENGTH[k.Level]));
                        }

                        previous = r;
                    }
                }
            }
        }

        private static void Flames(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            int height = Math.Max(1, (int)(e.Height * REACH[k.Level] * k.Size));
            Span<int> sway = height <= 96 ? stackalloc int[height] : new int[height];

            for (int i = 0; i < height; i++)
            {
                sway[i] = (int)MathF.Round(MathF.Sin(i * 0.45f - k.T * MathF.Tau * 2) * Math.Min(i / 6f, 1.6f));
            }

            for (int y = Math.Max(0, k.Box.Y0 - height); y <= Math.Min(c.Height - 1, k.Box.Y1); y++)
            {
                for (int x = Math.Max(0, k.Box.X0 - 3); x <= Math.Min(c.Width - 1, k.Box.X1 + 3); x++)
                {
                    if (!k.Free(x, y))
                    {
                        continue;
                    }

                    float heat = 0;

                    for (int i = 0; i < height; i++)
                    {
                        if (k.Subject(x - sway[i], y + i))
                        {
                            heat = 1 - i / (float)height;

                            break;
                        }
                    }

                    if (heat <= 0)
                    {
                        continue;
                    }

                    float v = heat + (Noise(k.U(x), k.V(y) + k.T * 5 * STEPS, 5, STEPS) - 0.55f) * 0.95f + k.Dither(x, y) * 0.1f;

                    if (v >= 0.76f) Blend(c, x, y, e.Color(3), 0.95f);
                    else if (v >= 0.55f) Blend(c, x, y, e.Color(2), 0.9f);
                    else if (v >= 0.34f) Blend(c, x, y, e.Color(1), 0.8f);
                    else if (v >= 0.16f) Blend(c, x, y, e.Color(0), 0.55f);
                }
            }
        }

        private static void Rays(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            int cx = c.AnchorX, cy = c.AnchorY - (int)(k.Box.Height * 0.55f);
            float length = 60 * REACH[k.Level] * k.Size * (k.Level < 4 ? 0.8f : 1);

            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    float dx = x - cx, dy = (y - cy) * 1.1f;
                    float angle = MathF.Atan2(y - cy, dx);
                    float r2 = dx * dx + dy * dy;

                    if (angle >= 0.45f || r2 >= length * length || !k.Free(x, y))
                    {
                        continue;
                    }

                    float beam = Math.Max(0, MathF.Cos(angle * e.Count + MathF.Sin(k.T * MathF.Tau) * 0.5f));
                    float v = beam * beam * beam * (1 - MathF.Sqrt(r2) / length) * 1.9f + k.Dither(x, y) * 0.12f;

                    if (v >= 0.75f) Blend(c, x, y, e.Color(2), 0.55f);
                    else if (v >= 0.42f) Blend(c, x, y, e.Color(1), 0.42f);
                    else if (v >= 0.18f) Blend(c, x, y, e.Color(0), 0.25f);
                }
            }
        }

        private static void Cloud(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            float radius = e.Radius * REACH[Math.Max(k.Level, 3)];

            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    int d = c.Distance[y * c.Width + x];

                    if (d > radius || !k.Free(x, y))
                    {
                        continue;
                    }

                    float n = Noise(k.U(x), k.V(y) + k.T * 3 * STEPS, 5, 12) * 0.7f
                              + Noise(k.U(x) + 31, k.V(y) + k.T * 2 * STEPS, 3, 0) * 0.3f;
                    float v = 1 - d / (radius + 1) + (n - 0.6f) * 2.2f + (y - c.AnchorY + 36) / 130f + k.Dither(x, y) * 0.18f;

                    if (k.Level < 3) v -= 0.15f;

                    if (v >= 0.86f) Blend(c, x, y, e.Color(2), 0.65f);
                    else if (v >= 0.58f) Blend(c, x, y, e.Color(1), 0.6f);
                    else if (v >= 0.34f) Blend(c, x, y, e.Color(0), 0.5f);
                }
            }
        }

        private static void Smoke(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            float radius = e.Radius * REACH[Math.Max(k.Level, 3)];
            int tail = k.Level >= 4 ? (int)(11 * REACH[k.Level]) : 5;

            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    if (!k.Free(x, y))
                    {
                        continue;
                    }

                    int d = c.Distance[y * c.Width + x];
                    bool trail = false;

                    for (int i = 1; i <= tail && !trail; i++)
                    {
                        trail = k.Subject(x - i * k.TrailX, y - i * k.TrailY / 2);
                    }

                    if (d > radius && !trail)
                    {
                        continue;
                    }

                    float v = Math.Max(d <= radius ? 1 - d / (radius + 1) : 0, trail ? 0.55f : 0);
                    v += (Noise(k.U(x), k.V(y) + k.T * 4 * STEPS, 5, 16) - 0.55f) * 1.3f + k.Dither(x, y) * 0.1f;

                    if (v >= 0.8f) Blend(c, x, y, e.Color(2), 0.85f);
                    else if (v >= 0.52f) Blend(c, x, y, e.Color(1), 0.72f);
                    else if (v >= 0.3f) Blend(c, x, y, e.Color(0), 0.5f);
                }
            }
        }

        private static void Ghosts(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            int copies = k.Level >= 5 ? 4 : k.Level == 4 ? 3 : 1;

            // farthest first, so the nearer copies cover it
            for (int copy = copies; copy >= 1; copy--)
            {
                uint[] pose = c.Previous[copy - 1];
                float alpha = copy == 1 ? 0.66f : copy == 2 ? 0.46f : 0.3f;
                int dx = 9 * copy * k.TrailX, dy = 4 * copy * k.TrailY;

                // straight up or down there is no sideways room, so stretch that axis instead
                if (k.TrailX == 0) dy *= 2;

                for (int y = 0; y < c.Height; y++)
                {
                    for (int x = 0; x < c.Width; x++)
                    {
                        if (!k.In(x - dx, y - dy) || pose[(y - dy) * c.Width + x - dx] >> 24 == 0 || !k.Free(x, y))
                        {
                            continue;
                        }

                        Blend(c, x, y, e.Color(copy - 1), ((x + y) & 1) == 0 ? Math.Min(1, alpha * 1.7f) : alpha * 0.6f);
                    }
                }
            }
        }

        // level 5 only: the "ki" rising off the figure
        private static void Columns(in Context k)
        {
            AuraCanvas c = k.C;

            for (int x = Math.Max(0, k.Box.X0 - 4); x <= Math.Min(c.Width - 1, k.Box.X1 + 4); x++)
            {
                int top = -1;

                for (int y = k.Box.Y0; y <= k.Box.Y1 && top < 0; y++)
                {
                    if (k.Subject(x, y)) top = y;
                }

                if (top < 0)
                {
                    continue;
                }

                for (int y = Math.Max(0, top - 44); y < top; y++)
                {
                    float fade = 1 - (top - y) / 44f;
                    float n = Noise(k.U(x) * 2.2f, k.V(y) + k.T * 9 * STEPS, 6, 30);
                    float v = (n - 0.62f) * 3 * fade + k.Dither(x, y) * 0.15f;

                    if (v > 0.18f && k.Free(x, y))
                    {
                        Blend(c, x, y, k.Aura.Rim, Math.Min(0.75f, v));
                    }
                }
            }
        }

        // level 5 only: a ring that runs out along the ground twice a loop
        private static void Shockwave(in Context k)
        {
            AuraCanvas c = k.C;
            float p = k.T * 2 % 1;
            float radius = 18 + p * 52 * k.Size;

            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    float dx = x - c.AnchorX, dy = (y - c.AnchorY + 7) * 2.2f;
                    float r = MathF.Sqrt(dx * dx + dy * dy) + k.Dither(x, y) * 3;

                    if (MathF.Abs(r - radius) < 2.6f - p * 1.6f && k.Free(x, y))
                    {
                        Blend(c, x, y, k.Aura.Rim, 0.75f * (1 - p));
                    }
                }
            }
        }

        // ------------------------------------------------------------ on the figure

        private static void Body(in Context k)
        {
            AuraCanvas c = k.C;
            AuraDefinition aura = k.Aura;
            float amount = Math.Min(1, aura.TintAmount * TINT[k.Level]);

            for (int y = k.Box.Y0; y <= k.Box.Y1; y++)
            {
                for (int x = k.Box.X0; x <= k.Box.X1; x++)
                {
                    uint pixel = c.Subject[y * c.Width + x];

                    if (pixel >> 24 == 0 || k.Rider(x, y))
                    {
                        continue;
                    }

                    // gradient map: the aura's colours, with the shading of the original
                    float lum = (pixel & 0xFF) * 0.3f + ((pixel >> 8) & 0xFF) * 0.59f + ((pixel >> 16) & 0xFF) * 0.11f;
                    float t = Math.Clamp(lum / 120f, 0, 1);
                    Color color = t < 0.5f
                        ? Color.Lerp(aura.TintDark, aura.TintMid, t * 2)
                        : Color.Lerp(aura.TintMid, aura.TintLight, t * 2 - 1);

                    Blend(c, x, y, color, amount);

                    if (!k.Subject(x, y - 1) && !k.Rider(x, y - 1)) Blend(c, x, y, aura.Rim, 0.75f);
                    if (!k.Subject(x, y + 1) && !k.Rider(x, y + 1)) Blend(c, x, y, aura.Rim, 0.25f);
                }
            }

            foreach (AuraEffect e in aura.Effects)
            {
                if (e.Type == AuraEffectType.Veins && k.Level >= e.Level)
                {
                    Veins(k, e);
                }
            }

            if (k.Level < 2)
            {
                return;
            }

            // light thrown up by the aura on the rider
            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    if (k.Rider(x, y) && (!k.Rider(x, y + 1) || !k.Rider(x - 1, y) || !k.Rider(x + 1, y)))
                    {
                        Blend(c, x, y, aura.Rim, 0.35f);
                    }
                }
            }
        }

        private static void Veins(in Context k, AuraEffect e)
        {
            float alpha = 0.25f + 0.65f * Beat(k.T);

            for (int y = k.Box.Y0; y <= k.Box.Y1; y++)
            {
                for (int x = k.Box.X0; x <= k.Box.X1; x++)
                {
                    if (k.Subject(x, y) && !k.Rider(x, y) && MathF.Abs(Noise(k.U(x), k.V(y), 4, 0) - 0.5f) < 0.045f)
                    {
                        Blend(k.C, x, y, e.Color(0), alpha);
                    }
                }
            }
        }

        // ------------------------------------------------------------ in front of everything

        private static void Front(in Context k, AuraEffect e)
        {
            int count = (int)MathF.Round(e.Count * COUNT[k.Level] * Math.Clamp(k.Box.Width * k.Box.Height / 6000f, 0.7f, 2.5f));
            Box box = k.Box;
            float t = k.T;

            switch (e.Type)
            {
                case AuraEffectType.Mist:
                    Mist(k, e);

                    break;

                case AuraEffectType.Bolts:
                    Bolts(k, e);

                    break;

                case AuraEffectType.Embers:
                    for (int i = 0; i < count; i++)
                    {
                        float p = (t * (1 + i % 2) + Random(i, 0)) % 1;
                        float x = box.X0 - 2 + Random(i, 1) * (box.Width + 4) + MathF.Sin(p * 7 + i) * 3;
                        float y = box.Y1 - 8 - Random(i, 2) * box.Height * 0.7f - p * 30;
                        Dot(k.C, x, y, e.Color(p < 0.5f ? 0 : 1), 0.95f - p * 0.6f, p < 0.25f ? 2 : 1);
                    }

                    break;

                case AuraEffectType.Snow:
                    for (int i = 0; i < count; i++)
                    {
                        float p = (t + Random(i, 0)) % 1;
                        float x = box.X0 - 14 + Random(i, 1) * (box.Width + 28) + MathF.Sin(p * 6.28f + i) * 3;
                        float y = box.Y0 - 26 + p * (box.Height + 24);
                        Dot(k.C, x, y, e.Color(0), 0.9f);

                        if (i % 5 == 0) Cross(k.C, x, y, 1, e.Color(0), 0.5f);
                    }

                    break;

                case AuraEffectType.Bubbles:
                    for (int i = 0; i < count; i++)
                    {
                        float p = (t + Random(i, 0)) % 1;
                        float x = box.X0 - 4 + Random(i, 1) * (box.Width + 8) + MathF.Sin(p * 9 + i) * 1.5f;
                        float y = box.Y1 - 4 - Random(i, 2) * 14 - p * 30;

                        if (p > 0.85f)
                        {
                            Cross(k.C, x, y, 2, e.Color(0), 0.8f);
                        }
                        else if (i % 3 == 0)
                        {
                            Ring(k.C, x, y, e.Color(0), 0.9f);
                            Dot(k.C, x, y, e.Color(1), 0.9f);
                        }
                        else
                        {
                            Dot(k.C, x, y, e.Color(0), 0.9f, 2);
                        }
                    }

                    break;

                case AuraEffectType.Sparks:
                    for (int i = 0; i < count; i++)
                    {
                        float p = (t + Random(i, 0)) % 1;
                        float x = box.X0 + Random(i, 1) * box.Width + p * 18 * k.TrailX;
                        float y = box.Y1 - 6 - Random(i, 2) * box.Height * 0.6f - p * 18;
                        Dot(k.C, x, y, e.Color(0), 0.9f * (1 - p), i % 3 == 0 ? 2 : 1);
                    }

                    break;

                case AuraEffectType.Motes:
                    for (int i = 0; i < count; i++)
                    {
                        float p = (t + Random(i, 0)) % 1;
                        float x = box.X0 - 6 + Random(i, 1) * (box.Width + 12);
                        float y = box.Y1 - 2 - Random(i, 2) * box.Height * 0.5f - p * 34;
                        float alpha = MathF.Sin(p * MathF.PI);
                        Dot(k.C, x, y, e.Color(0), alpha);

                        if (i % 4 == 0 && p > 0.3f && p < 0.7f) Cross(k.C, x, y, 1, e.Color(1), alpha * 0.7f);
                    }

                    break;

                case AuraEffectType.Drips:
                    for (int i = 0; i < count; i++)
                    {
                        float p = (t + Random(i, 0)) % 1;
                        float x = box.X0 + 4 + Random(i, 1) * Math.Max(1, box.Width - 8);
                        float y = box.Y0 + box.Height * (0.45f + 0.25f * Random(i, 2)) + p * p * 24;

                        if (y > box.Y1 - 1)
                        {
                            Dot(k.C, x - 1, box.Y1 - 1, e.Color(1), 0.8f, 2);

                            continue;
                        }

                        Dot(k.C, x, y, e.Color(0), 0.95f);
                        Dot(k.C, x, y - 1, e.Color(1), 0.6f);
                    }

                    break;
            }
        }

        // mist rolling around the feet, drawn over the legs
        private static void Mist(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            float spread = GroundScale(Math.Max(k.Level, 3), k.Box.Width);
            float rx = 44 * spread, ry = 13 * spread;
            int cy = k.Box.Y1 - 6;

            for (int y = Math.Max(0, (int)(cy - ry * 1.7f)); y < Math.Min(c.Height, cy + ry * 1.7f); y++)
            {
                for (int x = Math.Max(0, (int)(c.AnchorX - rx * 1.7f)); x < Math.Min(c.Width, c.AnchorX + rx * 1.7f); x++)
                {
                    float dx = (x - c.AnchorX) / rx, dy = (y - cy) / ry;
                    float t = k.T;
                    float n = Noise(k.U(x) + t * STEPS * 2, k.V(y) * 2, 8, 0) * (1 - t)
                              + Noise(k.U(x) + (t - 1) * STEPS * 2, k.V(y) * 2, 8, 0) * t;
                    float v = 1 - MathF.Sqrt(dx * dx + dy * dy) + (n - 0.5f) * 1.3f + k.Dither(x, y) * 0.15f;

                    if (v >= 0.75f) Blend(c, x, y, e.Color(2), 0.65f);
                    else if (v >= 0.48f) Blend(c, x, y, e.Color(1), 0.55f);
                    else if (v >= 0.25f) Blend(c, x, y, e.Color(0), 0.35f);
                }
            }
        }

        private static void Bolts(in Context k, AuraEffect e)
        {
            AuraCanvas c = k.C;
            int edge = 0;

            for (int i = 0; i < c.Length; i++)
            {
                if (c.Distance[i] == 3) edge++;
            }

            if (edge == 0)
            {
                return;
            }

            int bolts = k.Level >= 5 ? e.Count * 2 : k.Level == 4 ? e.Count : 1;

            for (int a = 0; a < bolts; a++)
            {
                int key = k.Step / 2 * 11 + a;

                if (Random(key, 5) < 0.25f)
                {
                    continue;
                }

                int pick = (int)(Random(key, 1) * edge);
                float x = 0, y = 0;

                for (int i = 0; i < c.Length; i++)
                {
                    if (c.Distance[i] == 3 && pick-- == 0)
                    {
                        x = i % c.Width;
                        y = i / c.Width;

                        break;
                    }
                }

                float angle = Random(key, 2) * MathF.Tau;

                for (int s = 0; s < 15; s++)
                {
                    angle += (Random(key * 17 + s, 3) - 0.5f) * 2.6f;
                    x += MathF.Cos(angle) * 1.3f;
                    y += MathF.Sin(angle) * 1.3f;
                    Cross(c, x, y, 1, e.Color(1), 0.32f);
                    Dot(c, x, y, e.Color(0), 0.95f);
                }
            }

            // a short strike from above every so often
            if (k.Level >= 4 && k.Step % 10 is 3 or 4)
            {
                float x = c.AnchorX - 26 + k.Step / 10 * 44;

                for (int y = Math.Max(0, k.Box.Y0 - 24); y < c.AnchorY - 8; y++)
                {
                    x += (int)(Random(y - c.AnchorY + 300, 9) * 3) - 1;
                    Dot(c, x, y, e.Color(0), 0.95f);
                    Dot(c, x + 1, y, e.Color(1), 0.5f);
                }
            }
        }

        // ------------------------------------------------------------ mounting

        private static void GatherMotes(in Context k, float q)
        {
            AuraCanvas c = k.C;
            int total = 0;

            for (int i = 0; i < c.Length; i++)
            {
                if (c.Subject[i] >> 24 != 0) total++;
            }

            for (int n = 0; n < 90; n++)
            {
                float along = Math.Clamp(q * 1.5f - Random(n, 4) * 0.5f, 0, 1);

                if (along <= 0 || along >= 1 || total == 0)
                {
                    continue;
                }

                int pick = (int)(Random(n, 2) * total), tx = 0, ty = 0;

                for (int i = 0; i < c.Length; i++)
                {
                    if (c.Subject[i] >> 24 != 0 && pick-- == 0)
                    {
                        tx = i % c.Width;
                        ty = i / c.Width;

                        break;
                    }
                }

                float angle = Random(n, 1) * MathF.Tau;
                float from = 26 + Random(n, 3) * 34;

                for (int tail = 0; tail < 3; tail++)
                {
                    float a = MathF.Pow(Math.Max(0, along - tail * 0.05f), 1.6f);
                    float x = tx + MathF.Cos(angle) * from * (1 - a);
                    float y = ty + MathF.Sin(angle) * from * 0.75f * (1 - a);
                    Dot(c, x, y, k.Aura.Rim, (tail == 0 ? 1f : tail == 1 ? 0.6f : 0.3f) * Math.Min(1, along * 3));
                }
            }
        }

        private static void GatherBurst(in Context k, float q)
        {
            AuraCanvas c = k.C;
            float cx = (k.Box.X0 + k.Box.X1) / 2f, cy = (k.Box.Y0 + k.Box.Y1) / 2f;

            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    float dx = (x - cx) / 1.25f, dy = y - cy;
                    float r = MathF.Sqrt(dx * dx + dy * dy) + k.Dither(x, y) * 3;

                    if (MathF.Abs(r - (8 + q * 52)) < 2.6f - q * 1.6f)
                    {
                        Blend(c, x, y, k.Aura.Rim, 0.9f * (1 - q));
                    }

                    int d = c.Distance[y * c.Width + x];

                    if (d is > 0 and <= 2)
                    {
                        Blend(c, x, y, k.Aura.Rim, 0.9f * (1 - q));
                    }
                    else if (d == 0)
                    {
                        Blend(c, x, y, k.Aura.Rim, 0.75f * (1 - q) * (1 - q));
                    }
                }
            }
        }

        // ------------------------------------------------------------ pixels

        private static bool FindBox(AuraCanvas c, out Box box)
        {
            box = new Box { X0 = c.Width, Y0 = c.Height, X1 = -1, Y1 = -1 };

            for (int y = 0; y < c.Height; y++)
            {
                for (int x = 0; x < c.Width; x++)
                {
                    if (c.Subject[y * c.Width + x] >> 24 == 0)
                    {
                        continue;
                    }

                    box.X0 = Math.Min(box.X0, x);
                    box.X1 = Math.Max(box.X1, x);
                    box.Y0 = Math.Min(box.Y0, y);
                    box.Y1 = Math.Max(box.Y1, y);
                }
            }

            return box.X1 >= 0;
        }

        // Two-pass chamfer distance to the figure, in whole pixels, capped at 255.
        private static void Distances(AuraCanvas c)
        {
            int w = c.Width, h = c.Height;
            Span<int> d = c.Scratch.AsSpan(0, c.Length);

            for (int i = 0; i < d.Length; i++)
            {
                d[i] = c.Subject[i] >> 24 != 0 ? 0 : 100_000;
            }

            for (int y = 0; y < h; y++)
            {
                for (int x = 0; x < w; x++)
                {
                    int i = y * w + x;
                    if (x > 0) d[i] = Math.Min(d[i], d[i - 1] + 3);
                    if (y > 0) d[i] = Math.Min(d[i], d[i - w] + 3);
                    if (x > 0 && y > 0) d[i] = Math.Min(d[i], d[i - w - 1] + 4);
                    if (x < w - 1 && y > 0) d[i] = Math.Min(d[i], d[i - w + 1] + 4);
                }
            }

            for (int y = h - 1; y >= 0; y--)
            {
                for (int x = w - 1; x >= 0; x--)
                {
                    int i = y * w + x;
                    if (x < w - 1) d[i] = Math.Min(d[i], d[i + 1] + 3);
                    if (y < h - 1) d[i] = Math.Min(d[i], d[i + w] + 3);
                    if (x < w - 1 && y < h - 1) d[i] = Math.Min(d[i], d[i + w + 1] + 4);
                    if (x > 0 && y < h - 1) d[i] = Math.Min(d[i], d[i + w - 1] + 4);
                    c.Distance[i] = (byte)Math.Min(255, (d[i] + 2) / 3);
                }
            }
        }

        private static void Blend(AuraCanvas c, int x, int y, Color color, float alpha)
        {
            if (alpha <= 0)
            {
                return;
            }

            if (alpha > 1) alpha = 1;

            ref uint pixel = ref c.Pixels[y * c.Width + x];
            float keep = 1 - alpha;
            uint r = (uint)(color.R * alpha + (pixel & 0xFF) * keep + 0.5f);
            uint g = (uint)(color.G * alpha + ((pixel >> 8) & 0xFF) * keep + 0.5f);
            uint b = (uint)(color.B * alpha + ((pixel >> 16) & 0xFF) * keep + 0.5f);
            uint a = (uint)(255 * alpha + (pixel >> 24) * keep + 0.5f);
            pixel = r | (g << 8) | (b << 16) | (a << 24);
        }

        private static void Dot(AuraCanvas c, float x, float y, Color color, float alpha, int size = 1)
        {
            int px = (int)MathF.Round(x), py = (int)MathF.Round(y);

            for (int dy = 0; dy < size; dy++)
            {
                for (int dx = 0; dx < size; dx++)
                {
                    if (px + dx >= 0 && py + dy >= 0 && px + dx < c.Width && py + dy < c.Height)
                    {
                        Blend(c, px + dx, py + dy, color, alpha);
                    }
                }
            }
        }

        private static void Cross(AuraCanvas c, float x, float y, int reach, Color color, float alpha)
        {
            Dot(c, x + reach, y, color, alpha);
            Dot(c, x - reach, y, color, alpha);
            Dot(c, x, y + reach, color, alpha);
            Dot(c, x, y - reach, color, alpha);
        }

        private static void Ring(AuraCanvas c, float x, float y, Color color, float alpha)
        {
            Dot(c, x + 1, y - 1, color, alpha);
            Dot(c, x + 2, y, color, alpha);
            Dot(c, x + 2, y + 1, color, alpha);
            Dot(c, x + 1, y + 2, color, alpha);
            Dot(c, x, y + 2, color, alpha);
            Dot(c, x - 1, y + 1, color, alpha);
            Dot(c, x - 1, y, color, alpha);
            Dot(c, x, y - 1, color, alpha);
        }

        private static float Bayer(int x, int y) => (y == 0 ? (x == 0 ? 0f : 0.5f) : (x == 0 ? 0.75f : 0.25f)) - 0.375f;

        private static float Random(int i, int k) => Hash(i * 37 + k * 101, i * 91 + k * 13);

        private static float Hash(int x, int y)
        {
            unchecked
            {
                uint h = (uint)x * 374761393u + (uint)y * 668265263u + 1274126177u;
                h = (h ^ (h >> 13)) * 1103515245u;
                h ^= h >> 16;

                return (h & 0xFFFFFF) / 16777216f;
            }
        }

        // Smooth value noise. periodY (in cells) makes a vertical scroll repeat without a seam.
        private static float Noise(float x, float y, float cell, int periodY)
        {
            float gx = x / cell, gy = y / cell;
            int x0 = (int)MathF.Floor(gx), y0 = (int)MathF.Floor(gy);
            float fx = gx - x0, fy = gy - y0;
            fx = fx * fx * (3 - 2 * fx);
            fy = fy * fy * (3 - 2 * fy);

            int y1 = y0 + 1;

            if (periodY > 0)
            {
                y0 = ((y0 % periodY) + periodY) % periodY;
                y1 = ((y1 % periodY) + periodY) % periodY;
            }

            float a = Hash(x0, y0), b = Hash(x0 + 1, y0), c = Hash(x0, y1), d = Hash(x0 + 1, y1);

            return (a + (b - a) * fx) * (1 - fy) + (c + (d - c) * fx) * fy;
        }
    }
}
