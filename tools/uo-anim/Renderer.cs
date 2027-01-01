// SPDX-License-Identifier: BSD-2-Clause

// A small CPU rasterizer: orthographic camera, one fixed light, supersampling and
// hard edges. It runs on the CPU on purpose, so that a GPU or driver can never
// change the output.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Numerics;

namespace UoAnim
{
    public sealed class Sprite
    {
        public int Width, Height, CenterX, CenterY;
        public int[] Colors; // RGB555, or -1 where transparent

        // Both pictures on one canvas, placed by their anchors, the top one covering the other.
        public static Sprite Stack(Sprite bottom, Sprite top)
        {
            var layers = new[] { bottom, top };
            int Left(Sprite s) => -s.CenterX;
            int Top(Sprite s) => -s.Height - s.CenterY;
            var drawn = layers.Where(s => s.Colors.Any(c => c >= 0)).ToArray();
            if (drawn.Length == 0) return bottom;

            int left = drawn.Min(Left), up = drawn.Min(Top);
            var result = new Sprite
            {
                Width = drawn.Max(s => Left(s) + s.Width) - left,
                Height = drawn.Max(s => Top(s) + s.Height) - up
            };
            result.CenterX = -left;
            result.CenterY = -up - result.Height;
            result.Colors = new int[result.Width * result.Height];
            Array.Fill(result.Colors, -1);

            foreach (var s in drawn)
                for (int y = 0; y < s.Height; y++)
                    for (int x = 0; x < s.Width; x++)
                        if (s.Colors[y * s.Width + x] >= 0)
                            result.Colors[(y + Top(s) - up) * result.Width + x + Left(s) - left] = s.Colors[y * s.Width + x];
            return result;
        }
    }

    public static class Renderer
    {
        private const int Nothing = -1, Hidden = -2;

        // Stored direction d faces, on screen: 0 down, 1 down-left, 2 left, 3 up-left, 4 up.
        // The client mirrors 1, 2 and 3 to get down-right, right and up-right.
        public static Sprite Render(IReadOnlyList<Triangle> triangles, int direction, Settings s, Vector3 shift)
        {
            float yaw = (s.Camera.Yaw - 45f * direction) * MathF.PI / 180f;
            float elevation = s.Camera.Elevation * MathF.PI / 180f;
            float cy = MathF.Cos(yaw), sy = MathF.Sin(yaw), ce = MathF.Cos(elevation), se = MathF.Sin(elevation);
            float ppu = s.Camera.PixelsPerUnit;
            int ss = s.Supersample;

            // View space: x to the right and y down in pixels from the anchor, z towards the camera.
            Vector3 View(Vector3 p)
            {
                p -= shift;
                float x = p.X * cy + p.Z * sy;
                float z = -p.X * sy + p.Z * cy;
                return new Vector3(x * ppu, -(p.Y * ce - z * se) * ppu, p.Y * se + z * ce);
            }

            Vector3 Turn(Vector3 n)
            {
                float x = n.X * cy + n.Z * sy;
                float z = -n.X * sy + n.Z * cy;
                return new Vector3(x, n.Y * ce - z * se, n.Y * se + z * ce);
            }

            var view = new Vector3[triangles.Count * 3];
            float minX = float.MaxValue, minY = float.MaxValue, maxX = float.MinValue, maxY = float.MinValue;
            for (int i = 0; i < triangles.Count; i++)
            {
                var t = triangles[i];
                view[i * 3] = View(t.P0);
                view[i * 3 + 1] = View(t.P1);
                view[i * 3 + 2] = View(t.P2);
                if (t.Part.Occluder) continue;
                for (int k = 0; k < 3; k++)
                {
                    var v = view[i * 3 + k];
                    minX = MathF.Min(minX, v.X); maxX = MathF.Max(maxX, v.X);
                    minY = MathF.Min(minY, v.Y); maxY = MathF.Max(maxY, v.Y);
                }
            }

            if (minX > maxX) return Empty();

            // One spare pixel around, so that an occluder next to the target is seen.
            int left = (int)MathF.Floor(minX) - 1, top = (int)MathF.Floor(minY) - 1;
            int width = (int)MathF.Ceiling(maxX) - left + 1, height = (int)MathF.Ceiling(maxY) - top + 1;
            if (width > 1023 || height > 1023)
                throw new InvalidOperationException($"A frame would be {width}x{height} pixels. Lower camera.pixelsPerUnit.");

            int W = width * ss, H = height * ss;
            var depth = new float[W * H];
            var rgb = new int[W * H];
            Array.Fill(depth, float.MinValue);
            Array.Fill(rgb, Nothing);

            var light = Vector3.Normalize(new Vector3(s.Light.Direction[0], s.Light.Direction[1], s.Light.Direction[2]));
            var shadows = s.Shadow > 0 ? ShadowMap.Build(view, ppu, s.ShadowLight) : null;
            var (far, near) = s.Depth > 0 ? DepthRange(triangles, view) : (0f, 0f);

            for (int i = 0; i < triangles.Count; i++)
            {
                var t = triangles[i];
                var part = t.Part;
                var a = view[i * 3]; var b = view[i * 3 + 1]; var c = view[i * 3 + 2];
                float ax = (a.X - left) * ss, ay = (a.Y - top) * ss;
                float bx = (b.X - left) * ss, by = (b.Y - top) * ss;
                float cx = (c.X - left) * ss, cyy = (c.Y - top) * ss;

                float area = (bx - ax) * (cyy - ay) - (by - ay) * (cx - ax);
                if (MathF.Abs(area) < 1e-8f) continue;

                var n0 = Turn(t.N0); var n1 = Turn(t.N1); var n2 = Turn(t.N2);
                float bias = part.Occluder ? -s.OcclusionBias : 0;

                int x0 = Math.Max(0, (int)MathF.Floor(MathF.Min(ax, MathF.Min(bx, cx))));
                int x1 = Math.Min(W - 1, (int)MathF.Ceiling(MathF.Max(ax, MathF.Max(bx, cx))));
                int y0 = Math.Max(0, (int)MathF.Floor(MathF.Min(ay, MathF.Min(by, cyy))));
                int y1 = Math.Min(H - 1, (int)MathF.Ceiling(MathF.Max(ay, MathF.Max(by, cyy))));

                for (int y = y0; y <= y1; y++)
                {
                    float py = y + 0.5f;
                    for (int x = x0; x <= x1; x++)
                    {
                        float px = x + 0.5f;
                        float wa = ((bx - px) * (cyy - py) - (by - py) * (cx - px)) / area;
                        float wb = ((cx - px) * (ay - py) - (cyy - py) * (ax - px)) / area;
                        float wc = 1f - wa - wb;
                        if (wa < 0 || wb < 0 || wc < 0) continue;

                        float z = wa * a.Z + wb * b.Z + wc * c.Z + bias;
                        int at = y * W + x;
                        if (z <= depth[at]) continue;

                        var color = part.Color;
                        if (part.Colors != null)
                            color *= wa * t.C0 + wb * t.C1 + wc * t.C2;
                        if (part.Texture != null)
                            color *= Sample(part.Texture, wa * t.T0 + wb * t.T1 + wc * t.T2);
                        if (part.AlphaCutoff > 0 && color.W < part.AlphaCutoff) continue;

                        depth[at] = z;
                        if (part.Occluder) { rgb[at] = Hidden; continue; }

                        var n = wa * n0 + wb * n1 + wc * n2;
                        float length = n.Length();
                        n = length > 0 ? n / length : Vector3.UnitZ;
                        if (n.Z < 0) n = -n;

                        float shade = s.Light.Ambient + s.Light.Diffuse * MathF.Max(0, Vector3.Dot(n, light));
                        if (shadows != null && shadows.Covers(left + px / ss, top + py / ss, z))
                            shade *= 1 - s.Shadow;
                        if (near > far)
                            shade *= 1 - s.Depth * (1 - Math.Clamp((z - far) / (near - far), 0f, 1f));
                        if (s.Painted != null && part.Material != null && s.Painted.TryGetValue(part.Material, out var ramp))
                        {
                            float value = (color.X * 0.299f + color.Y * 0.587f + color.Z * 0.114f) * shade;
                            var rest = wa * t.R0 + wb * t.R1 + wc * t.R2;
                            if (s.Gloss > 0)
                                value += s.Gloss * MathF.Pow(MathF.Max(0, Vector3.Dot(n, Vector3.Normalize(light + Vector3.UnitZ))), 14);
                            value *= 1 + s.Grain * (Ramp.Grain(rest, s.GrainSize) - 0.5f) * 2;
                            if (ramp.Measuring) ramp.See(value);
                            else
                            {
                                var painted = ramp.At(value);
                                color = new Vector4(painted, 1);
                                shade = 1;
                            }
                        }
                        int r = ToByte(color.X * shade), g = ToByte(color.Y * shade), bl = ToByte(color.Z * shade);
                        if (s.Gray) r = g = bl = (r * 299 + g * 587 + bl * 114 + 500) / 1000;
                        rgb[at] = (r << 16) | (g << 8) | bl;
                    }
                }
            }

            var colors = new int[width * height];
            Array.Fill(colors, -1);
            int cropLeft = width, cropTop = height, cropRight = -1, cropBottom = -1;
            int needed = Math.Max(1, (int)MathF.Ceiling(s.Coverage * ss * ss));
            var solid = new bool[width * height]; // something is there, drawn or hiding
            var drawn = new int[width * height];
            Array.Fill(drawn, -1);
            var front = new float[width * height]; // nearest drawn depth of each pixel

            for (int y = 0; y < height; y++)
            {
                for (int x = 0; x < width; x++)
                {
                    int hits = 0, hidden = 0, r = 0, g = 0, b = 0;
                    float nearest = float.MinValue;
                    int one = 0, best = int.MaxValue;
                    for (int v = 0; v < ss; v++)
                    {
                        for (int u = 0; u < ss; u++)
                        {
                            int p = rgb[(y * ss + v) * W + x * ss + u];
                            if (p == Hidden) hidden++;
                            if (p < 0) continue;
                            nearest = MathF.Max(nearest, depth[(y * ss + v) * W + x * ss + u]);
                            hits++;
                            int off = Math.Abs(2 * u + 1 - ss) + Math.Abs(2 * v + 1 - ss);
                            if (off < best) { best = off; one = p; }
                            r += (p >> 16) & 255; g += (p >> 8) & 255; b += p & 255;
                        }
                    }
                    solid[y * width + x] = hits + hidden >= needed;
                    if (hits < needed) continue;

                    front[y * width + x] = nearest;
                    drawn[y * width + x] = s.Crisp ? one : (((r + hits / 2) / hits) << 16) | (((g + hits / 2) / hits) << 8) | ((b + hits / 2) / hits);
                    cropLeft = Math.Min(cropLeft, x); cropRight = Math.Max(cropRight, x);
                    cropTop = Math.Min(cropTop, y); cropBottom = Math.Max(cropBottom, y);
                }
            }

            if (cropRight < 0) return Empty();

            bool Open(int x, int y) => x < 0 || y < 0 || x >= width || y >= height || !solid[y * width + x];

            if (s.Soften > 0) drawn = Soften(drawn, width, height, Math.Min(s.Soften, 1f));

            bool Behind(int x, int y, float z) =>
                s.CreaseDepth > 0 && !Open(x, y) && drawn[y * width + x] >= 0 && front[y * width + x] - z > s.CreaseDepth;

            // 1 for the outline and the inner lines, then 2 and 3 for the pixels next inwards
            var ring = new byte[width * height];
            if (s.Round > 0)
            {
                for (int y = cropTop; y <= cropBottom; y++)
                    for (int x = cropLeft; x <= cropRight; x++)
                    {
                        float z = front[y * width + x];
                        if (drawn[y * width + x] >= 0 &&
                            (Open(x - 1, y) || Open(x + 1, y) || Open(x, y - 1) || Open(x, y + 1) ||
                             Behind(x - 1, y, z) || Behind(x + 1, y, z) || Behind(x, y - 1, z) || Behind(x, y + 1, z)))
                            ring[y * width + x] = 1;
                    }
                for (byte next = 2; next <= 3; next++)
                    for (int y = cropTop; y <= cropBottom; y++)
                        for (int x = cropLeft; x <= cropRight; x++)
                        {
                            int at = y * width + x;
                            if (drawn[at] < 0 || ring[at] != 0) continue;
                            bool Reached(int i, int j) => i >= 0 && j >= 0 && i < width && j < height && ring[j * width + i] == next - 1;
                            if (Reached(x - 1, y) || Reached(x + 1, y) || Reached(x, y - 1) || Reached(x, y + 1))
                                ring[at] = next;
                        }
            }

            for (int y = cropTop; y <= cropBottom; y++)
            {
                for (int x = cropLeft; x <= cropRight; x++)
                {
                    int p = drawn[y * width + x];
                    if (p < 0) continue;
                    float z = front[y * width + x];
                    float k = Open(x - 1, y) || Open(x + 1, y) || Open(x, y - 1) || Open(x, y + 1) ? s.Edge
                        : Behind(x - 1, y, z) || Behind(x + 1, y, z) || Behind(x, y - 1, z) || Behind(x, y + 1, z) ? s.Crease
                        : 1f;
                    if (ring[y * width + x] == 2) k *= 1 - s.Round;
                    else if (ring[y * width + x] == 3) k *= 1 - s.Round * 0.45f;
                    colors[y * width + x] = Palette.To555(Scale(p >> 16, k), Scale(p >> 8, k), Scale(p, k));
                }
            }

            var sprite = new Sprite { Width = cropRight - cropLeft + 1, Height = cropBottom - cropTop + 1 };
            sprite.Colors = new int[sprite.Width * sprite.Height];
            for (int y = 0; y < sprite.Height; y++)
                Array.Copy(colors, (y + cropTop) * width + cropLeft, sprite.Colors, y * sprite.Width, sprite.Width);

            // The client draws at x = anchor - CenterX and y = anchor - Height - CenterY.
            sprite.CenterX = -(left + cropLeft) + s.Camera.AnchorX;
            sprite.CenterY = -(top + cropTop + sprite.Height) + s.Camera.AnchorY;
            return sprite;
        }

        // The depths that bound nearly all of the model, leaving out its furthest and nearest tips.
        // The body under a wearable counts too, so the garment is shaded as a part of the whole.
        private static (float Far, float Near) DepthRange(IReadOnlyList<Triangle> triangles, Vector3[] view)
        {
            var depths = new List<float>();
            for (int i = 0; i < triangles.Count; i++)
                depths.Add((view[i * 3].Z + view[i * 3 + 1].Z + view[i * 3 + 2].Z) / 3);
            depths.Sort();
            return (depths[(int)(0.05f * (depths.Count - 1))], depths[(int)(0.95f * (depths.Count - 1))]);
        }

        // Blends every drawn pixel with the drawn pixels around it, corners counting half.
        private static int[] Soften(int[] drawn, int width, int height, float amount)
        {
            var result = (int[])drawn.Clone();
            for (int y = 0; y < height; y++)
            {
                for (int x = 0; x < width; x++)
                {
                    int p = drawn[y * width + x];
                    if (p < 0) continue;

                    float r = 0, g = 0, b = 0, total = 0;
                    for (int j = -1; j <= 1; j++)
                    {
                        for (int i = -1; i <= 1; i++)
                        {
                            if ((i == 0 && j == 0) || x + i < 0 || y + j < 0 || x + i >= width || y + j >= height) continue;
                            int q = drawn[(y + j) * width + x + i];
                            if (q < 0) continue;
                            float w = i == 0 || j == 0 ? 1f : 0.5f;
                            r += w * ((q >> 16) & 255); g += w * ((q >> 8) & 255); b += w * (q & 255);
                            total += w;
                        }
                    }
                    if (total == 0) continue;

                    int Mix(int own, float around) => (int)(own + (around / total - own) * amount + 0.5f);
                    result[y * width + x] = (Mix((p >> 16) & 255, r) << 16) | (Mix((p >> 8) & 255, g) << 8) | Mix(p & 255, b);
                }
            }
            return result;
        }

        private static byte Scale(int channel, float k) => (byte)Math.Clamp((channel & 255) * k + 0.5f, 0f, 255f);

        private static Sprite Empty() => new() { Width = 1, Height = 1, Colors = new[] { -1 } };

        private static int ToByte(float v) => (int)(Math.Clamp(v, 0f, 1f) * 255f + 0.5f);

        private static Vector4 Sample(Texture t, Vector2 uv)
        {
            float u = (uv.X - MathF.Floor(uv.X)) * t.Width - 0.5f;
            float v = (uv.Y - MathF.Floor(uv.Y)) * t.Height - 0.5f;
            int x = (int)MathF.Floor(u), y = (int)MathF.Floor(v);
            float fx = u - x, fy = v - y;

            Vector4 Texel(int i, int j)
            {
                i = ((i % t.Width) + t.Width) % t.Width;
                j = ((j % t.Height) + t.Height) % t.Height;
                int p = (j * t.Width + i) * 4;
                return new Vector4(t.Rgba[p], t.Rgba[p + 1], t.Rgba[p + 2], t.Rgba[p + 3]) / 255f;
            }

            return Vector4.Lerp(Vector4.Lerp(Texel(x, y), Texel(x + 1, y), fx), Vector4.Lerp(Texel(x, y + 1), Texel(x + 1, y + 1), fx), fy);
        }
    }
}
