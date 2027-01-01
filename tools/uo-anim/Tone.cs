// SPDX-License-Identifier: BSD-2-Clause

// Limits the contrast of a body, or moves its brightness into a given range. It is measured
// once, on the model standing, so that every frame is changed alike and nothing flickers.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Numerics;

namespace UoAnim
{
    public sealed class Tone
    {
        // Brightness before and after, in rising order; the curve between the points is straight.
        private float[] _from, _to;

        public static Tone Measure(Model model, Settings s)
        {
            var clipName = s.ActionFor("Stand")?.Clip ?? (model.FindClip("Stand") != null ? "Stand" : s.Fallback);
            var clip = clipName == null ? null : model.FindClip(clipName);
            var pose = model.Pose(clip, s.ActionFor("Stand")?.Start ?? 0);

            var levels = new List<float>();
            for (int d = 0; d < UoFormat.Directions; d++)
                levels.AddRange(Inside(Renderer.Render(pose, d, s, Vector3.Zero)).Select(Level));
            if (levels.Count == 0) return null;
            levels.Sort();

            float At(float p) => levels[(int)(p * (levels.Count - 1))];
            float dark = At(0.05f), middle = At(0.5f), light = At(0.95f);

            if (s.Levels != null)
            {
                if (s.Levels.Length != 3 || !(s.Levels[0] > 0 && s.Levels[1] > s.Levels[0] && s.Levels[2] > s.Levels[1] && s.Levels[2] < 255))
                    throw new InvalidOperationException("levels must be three rising numbers between 0 and 255");
                if (!(middle > dark && light > middle)) return null; // a single flat tone has no range to move

                // Above the lightest 5% the curve goes on as it came, so highlights stay apart.
                float slope = (s.Levels[2] - s.Levels[1]) / (light - middle);
                float top = MathF.Min(255f, s.Levels[2] + (255f - light) * slope);
                return new Tone { _from = new[] { 0f, dark, middle, light, 255f }, _to = new[] { 0f, s.Levels[0], s.Levels[1], s.Levels[2], top } };
            }

            if (light - dark <= s.Contrast) return null;
            float keep = s.Contrast / (light - dark);
            return new Tone { _from = new[] { 0f, 255f }, _to = new[] { middle * (1 - keep), middle + (255f - middle) * keep } };
        }

        // The colours away from the silhouette, whose rim is dark on purpose.
        private static IEnumerable<int> Inside(Sprite s)
        {
            for (int y = 1; y < s.Height - 1; y++)
                for (int x = 1; x < s.Width - 1; x++)
                {
                    int at = y * s.Width + x;
                    if (s.Colors[at] >= 0 && s.Colors[at - 1] >= 0 && s.Colors[at + 1] >= 0 &&
                        s.Colors[at - s.Width] >= 0 && s.Colors[at + s.Width] >= 0)
                        yield return s.Colors[at];
                }
        }

        public void Apply(Sprite sprite)
        {
            for (int i = 0; i < sprite.Colors.Length; i++)
            {
                int c = sprite.Colors[i];
                if (c < 0) continue;

                float level = Level(c);
                float k = Map(level) / MathF.Max(level, 1f);
                byte Channel(int shift) => (byte)Math.Clamp(((c >> shift) & 31) * 255 / 31 * k + 0.5f, 0f, 255f);
                sprite.Colors[i] = Palette.To555(Channel(10), Channel(5), Channel(0));
            }
        }

        private float Map(float level)
        {
            int i = 1;
            while (i < _from.Length - 1 && level > _from[i]) i++;
            return _to[i - 1] + (level - _from[i - 1]) * (_to[i] - _to[i - 1]) / (_from[i] - _from[i - 1]);
        }

        // Brightness of an RGB555 colour, 0 to 255.
        private static float Level(int c) =>
            (0.299f * ((c >> 10) & 31) + 0.587f * ((c >> 5) & 31) + 0.114f * (c & 31)) * 255f / 31f;
    }
}
