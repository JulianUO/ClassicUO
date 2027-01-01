// SPDX-License-Identifier: BSD-2-Clause

// Paints a material with colours taken from the game's own sprites. A ramp is a list of colours
// from dark to light (the quantiles of an original sprite's pixels); the light that falls on the
// model only picks the place in the list, so tones and spread are the original's. It is measured
// once, on the model standing, so that every frame is painted alike and nothing flickers.

using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Numerics;

namespace UoAnim
{
    public sealed class Ramp
    {
        private Vector3[] _colors;
        private List<float> _seen = new();
        private float[] _sorted;

        public bool Measuring => _sorted == null;
        public void See(float value) => _seen.Add(value);

        public Vector3 At(float value)
        {
            int i = Array.BinarySearch(_sorted, value);
            if (i < 0) i = ~i;
            float rank = _sorted.Length > 1 ? Math.Clamp(i / (float)(_sorted.Length - 1), 0f, 1f) : 0.5f;
            return _colors[(int)(rank * (_colors.Length - 1) + 0.5f)];
        }

        // A stable number from 0 to 1 for the cell of the model, at rest, that a point is in.
        public static float Grain(Vector3 p, float cells)
        {
            unchecked
            {
                uint n = (uint)((int)MathF.Floor(p.X * cells) * 374761393 + (int)MathF.Floor(p.Y * cells) * 668265263
                                + (int)MathF.Floor(p.Z * cells) * 1274126177);
                n = (n ^ (n >> 13)) * 1103515245u;
                return ((n ^ (n >> 16)) & 1023) / 1023f;
            }
        }

        public static void Prepare(Model model, Settings s)
        {
            if (s.Ramps == null) return;
            s.Painted = s.Ramps.ToDictionary(kv => kv.Key, kv => new Ramp
            {
                _colors = kv.Value.Select(hex =>
                {
                    int c = int.Parse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture);
                    return new Vector3((c >> 16) & 255, (c >> 8) & 255, c & 255) / 255f;
                }).ToArray()
            });

            var clipName = s.ActionFor("Stand")?.Clip ?? (model.FindClip("Stand") != null ? "Stand" : s.Fallback);
            var clip = clipName == null ? null : model.FindClip(clipName);
            var pose = model.Pose(clip, s.ActionFor("Stand")?.Start ?? 0);
            for (int d = 0; d < UoFormat.Directions; d++)
                Renderer.Render(pose, d, s, Vector3.Zero);
            foreach (var r in s.Painted.Values)
            {
                r._sorted = r._seen.OrderBy(v => v).ToArray();
                if (r._sorted.Length == 0) r._sorted = new[] { 0f };
                r._seen = null;
            }
        }
    }
}
