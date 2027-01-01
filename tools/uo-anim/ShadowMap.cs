// SPDX-License-Identifier: BSD-2-Clause

// What the model looks like from a light: for every spot, how near to the light the
// nearest surface is. A point further from it than that is in shadow.

using System;
using System.Numerics;

namespace UoAnim
{
    public sealed class ShadowMap
    {
        private const float Texels = 2f; // per sprite pixel
        private const float Bias = 3f;   // pixels, so a surface does not shade itself

        private Vector3 _light, _across, _up;
        private float _ppu, _left, _bottom;
        private int _width, _height;
        private float[] _nearest;

        // view holds triangle corners: x right and y down in pixels, z towards the camera in model units.
        public static ShadowMap Build(Vector3[] view, float ppu, float[] direction)
        {
            var light = Vector3.Normalize(new Vector3(direction[0], direction[1], direction[2]));
            var reference = MathF.Abs(light.Y) > 0.99f ? Vector3.UnitZ : Vector3.UnitY;
            var across = Vector3.Normalize(Vector3.Cross(reference, light));
            var map = new ShadowMap { _light = light, _across = across, _up = Vector3.Cross(light, across), _ppu = ppu };

            var seen = new Vector3[view.Length];
            float minX = float.MaxValue, minY = float.MaxValue, maxX = float.MinValue, maxY = float.MinValue;
            for (int i = 0; i < view.Length; i++)
            {
                seen[i] = map.FromLight(view[i].X, view[i].Y, view[i].Z);
                minX = MathF.Min(minX, seen[i].X); maxX = MathF.Max(maxX, seen[i].X);
                minY = MathF.Min(minY, seen[i].Y); maxY = MathF.Max(maxY, seen[i].Y);
            }
            map._left = minX - 1;
            map._bottom = minY - 1;
            map._width = (int)((maxX - minX + 2) * Texels) + 1;
            map._height = (int)((maxY - minY + 2) * Texels) + 1;
            map._nearest = new float[map._width * map._height];
            Array.Fill(map._nearest, float.MinValue);

            for (int i = 0; i + 2 < seen.Length; i += 3) map.Draw(seen[i], seen[i + 1], seen[i + 2]);
            return map;
        }

        // The point seen from the light: across, up and towards it, all in pixels.
        private Vector3 FromLight(float x, float y, float z)
        {
            var p = new Vector3(x, -y, z * _ppu);
            return new Vector3(Vector3.Dot(p, _across), Vector3.Dot(p, _up), Vector3.Dot(p, _light));
        }

        private void Draw(Vector3 a, Vector3 b, Vector3 c)
        {
            float ax = (a.X - _left) * Texels, ay = (a.Y - _bottom) * Texels;
            float bx = (b.X - _left) * Texels, by = (b.Y - _bottom) * Texels;
            float cx = (c.X - _left) * Texels, cy = (c.Y - _bottom) * Texels;
            float area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
            if (MathF.Abs(area) < 1e-8f) return;

            int x0 = Math.Max(0, (int)MathF.Floor(MathF.Min(ax, MathF.Min(bx, cx))));
            int x1 = Math.Min(_width - 1, (int)MathF.Ceiling(MathF.Max(ax, MathF.Max(bx, cx))));
            int y0 = Math.Max(0, (int)MathF.Floor(MathF.Min(ay, MathF.Min(by, cy))));
            int y1 = Math.Min(_height - 1, (int)MathF.Ceiling(MathF.Max(ay, MathF.Max(by, cy))));
            for (int y = y0; y <= y1; y++)
            {
                float py = y + 0.5f;
                for (int x = x0; x <= x1; x++)
                {
                    float px = x + 0.5f;
                    float wa = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / area;
                    float wb = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / area;
                    float wc = 1f - wa - wb;
                    if (wa < 0 || wb < 0 || wc < 0) continue;
                    float depth = wa * a.Z + wb * b.Z + wc * c.Z;
                    int at = y * _width + x;
                    if (depth > _nearest[at]) _nearest[at] = depth;
                }
            }
        }

        // Is the surface drawn at (x, y, z) of the view hidden from the light?
        public bool Covers(float x, float y, float z)
        {
            var p = FromLight(x, y, z);
            int u = (int)((p.X - _left) * Texels), v = (int)((p.Y - _bottom) * Texels);
            if (u < 0 || v < 0 || u >= _width || v >= _height) return false;
            return _nearest[v * _width + u] > p.Z + Bias;
        }
    }
}
