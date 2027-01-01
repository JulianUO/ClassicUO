// SPDX-License-Identifier: BSD-2-Clause

using System.Collections.Generic;
using System.Globalization;
using System.IO;

namespace ClassicUO.Game.Data
{
    internal readonly record struct RaceLook(ushort Body, ushort Gump);

    /// <summary>
    /// Races the server knows as humans and the client draws differently. The skin hue tells them
    /// apart, so they move, fight and wear equipment exactly as a human does.
    ///
    /// races.def, one per line: server body, skin hue, body to draw, paperdoll gump.
    /// It can be replaced through files_override. Without it nothing changes.
    /// </summary>
    internal static class RaceLooks
    {
        private static readonly Dictionary<uint, RaceLook> _looks = new();

        public static void Load(string path)
        {
            _looks.Clear();

            if (!File.Exists(path))
            {
                return;
            }

            foreach (string line in File.ReadLines(path))
            {
                int comment = line.IndexOf('#');
                string[] parts = (comment < 0 ? line : line.Substring(0, comment)).Split(
                    (char[])null,
                    System.StringSplitOptions.RemoveEmptyEntries
                );

                if (
                    parts.Length == 4
                    && TryParse(parts[0], out ushort serverBody)
                    && TryParse(parts[1], out ushort hue)
                    && TryParse(parts[2], out ushort body)
                    && TryParse(parts[3], out ushort gump)
                )
                {
                    _looks[Key(serverBody, hue)] = new RaceLook(body, gump);
                }
            }
        }

        /// <summary>One more race, from a uoa-custom manifest. It wins over races.def.</summary>
        public static void Add(ushort serverBody, ushort hue, ushort body, ushort gump) =>
            _looks[Key(serverBody, hue)] = new RaceLook(body, gump);

        public static bool TryGet(ushort serverBody, ushort hue, out RaceLook look)
        {
            if (_looks.Count == 0)
            {
                look = default;

                return false;
            }

            return _looks.TryGetValue(Key(serverBody, hue), out look);
        }

        // the two high bits of a hue are flags (partial hue, translucent), not part of the colour
        private static uint Key(ushort body, ushort hue) => (uint)(body << 16 | (hue & 0x3FFF));

        private static bool TryParse(string text, out ushort value) =>
            ushort.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }
}
