// SPDX-License-Identifier: BSD-2-Clause

using Microsoft.Xna.Framework;

namespace ClassicUO.Renderer
{
    /// <summary>
    /// Colour grade of an area. Values at their neutral point leave the picture unchanged.
    /// </summary>
    public struct MoodGrade
    {
        public float Exposure;
        public float Saturation;
        public float Contrast;
        public Vector3 Tint;
        public Vector3 Shadow;
        public Vector3 Mist;
        public float MistAmount;
        public float Lamp;
        public float Vignette;

        public static MoodGrade Neutral => new MoodGrade
        {
            Exposure = 1f,
            Saturation = 1f,
            Contrast = 1f,
            Tint = Vector3.One,
            Lamp = 1f
        };

        public static MoodGrade Lerp(in MoodGrade a, in MoodGrade b, float t) => new MoodGrade
        {
            Exposure = MathHelper.Lerp(a.Exposure, b.Exposure, t),
            Saturation = MathHelper.Lerp(a.Saturation, b.Saturation, t),
            Contrast = MathHelper.Lerp(a.Contrast, b.Contrast, t),
            Tint = Vector3.Lerp(a.Tint, b.Tint, t),
            Shadow = Vector3.Lerp(a.Shadow, b.Shadow, t),
            Mist = Vector3.Lerp(a.Mist, b.Mist, t),
            MistAmount = MathHelper.Lerp(a.MistAmount, b.MistAmount, t),
            Lamp = MathHelper.Lerp(a.Lamp, b.Lamp, t),
            Vignette = MathHelper.Lerp(a.Vignette, b.Vignette, t)
        };
    }

    /// <summary>
    /// What the mood pass needs to draw one frame.
    /// </summary>
    public struct MoodFrame
    {
        public MoodGrade Grade;

        /// <summary>User strength, 1 = as authored.</summary>
        public float Amount;

        /// <summary>0 by day, 1 in full darkness. Eases the darkening of the grade at night.</summary>
        public float Night;

        /// <summary>Ground position, in world pixels, of the top left corner of the game window.</summary>
        public Vector2 MistOrigin;

        /// <summary>Size of the game window in world pixels.</summary>
        public Vector2 MistScale;

        /// <summary>Seconds, drives the drifting mist.</summary>
        public float Time;
    }
}
