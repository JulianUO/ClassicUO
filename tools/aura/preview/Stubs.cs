// The two things the aura sources use from the client: a colour and the log.
namespace Microsoft.Xna.Framework
{
    internal readonly struct Color
    {
        public readonly byte R, G, B;

        public Color(byte r, byte g, byte b) => (R, G, B) = (r, g, b);

        public static Color Lerp(Color a, Color b, float t)
        {
            t = System.Math.Clamp(t, 0, 1);

            return new Color((byte)(a.R + (b.R - a.R) * t), (byte)(a.G + (b.G - a.G) * t), (byte)(a.B + (b.B - a.B) * t));
        }
    }
}

namespace ClassicUO.Utility.Logging
{
    internal static class Log
    {
        public static void Warn(string text) => System.Console.Error.WriteLine(text);
    }
}
