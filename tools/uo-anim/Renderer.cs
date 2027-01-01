// SPDX-License-Identifier: BSD-2-Clause

// A small CPU rasterizer: orthographic camera, one fixed light, supersampling and
// hard edges. It runs on the CPU on purpose, so that a GPU or driver can never
// change the output.

using System;
using System.Collections.Generic;
using System.Numerics;

namespace UoAnim
{
    public sealed class Sprite
    {
        public int Width, Height, CenterX, CenterY;
        public int[] Colors; // RGB555, or -1 where transparent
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
                    for (int v = 0; v < ss; v++)
                    {
                        for (int u = 0; u < ss; u++)
                        {
                            int p = rgb[(y * ss + v) * W + x * ss + u];
                            if (p == Hidden) hidden++;
                            if (p < 0) continue;
                            nearest = MathF.Max(nearest, depth[(y * ss + v) * W + x * ss + u]);
                            hits++;
                            r += (p >> 16) & 255; g += (p >> 8) & 255; b += p & 255;
                        }
                    }
                    solid[y * width + x] = hits + hidden >= needed;
                    if (hits < needed) continue;

                    front[y * width + x] = nearest;
                    drawn[y * width + x] = (((r + hits / 2) / hits) << 16) | (((g + hits / 2) / hits) << 8) | ((b + hits / 2) / hits);
                    cropLeft = Math.Min(cropLeft, x); cropRight = Math.Max(cropRight, x);
                    cropTop = Math.Min(cropTop, y); cropBottom = Math.Max(cropBottom, y);
                }
            }

            if (cropRight < 0) return Empty();

            bool Open(int x, int y) => x < 0 || y < 0 || x >= width || y >= height || !solid[y * width + x];

            bool Behind(int x, int y, float z) =>
                s.CreaseDepth > 0 && !Open(x, y) && drawn[y * width + x] >= 0 && front[y * width + x] - z > s.CreaseDepth;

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
