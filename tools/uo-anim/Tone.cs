// SPDX-License-Identifier: BSD-2-Clause

// Limits the contrast of a body. It is measured once, on the model standing, so that
// every frame is changed alike and nothing flickers.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Numerics;

namespace UoAnim
{
    public sealed class Tone
    {
        private float _middle, _keep;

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
            float spread = At(0.95f) - At(0.05f);
            return spread <= s.Contrast ? null : new Tone { _middle = At(0.5f), _keep = s.Contrast / spread };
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
                float k = (_middle + (level - _middle) * _keep) / MathF.Max(level, 1f);
                byte Channel(int shift) => (byte)Math.Clamp(((c >> shift) & 31) * 255 / 31 * k + 0.5f, 0f, 255f);
                sprite.Colors[i] = Palette.To555(Channel(10), Channel(5), Channel(0));
            }
        }

        // Brightness of an RGB555 colour, 0 to 255.
        private static float Level(int c) =>
            (0.299f * ((c >> 10) & 31) + 0.587f * ((c >> 5) & 31) + 0.114f * (c & 31)) * 255f / 31f;
    }
}
