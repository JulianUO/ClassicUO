// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using ClassicUO.Utility.Logging;
using Microsoft.Xna.Framework;

namespace ClassicUO.Game.Auras
{
    internal enum AuraEffectType
    {
        Ground, Halo, Flames, Rays, Mist, Cloud, Smoke, Ghosts, Bolts, Veins,
        Embers, Snow, Bubbles, Sparks, Motes, Drips
    }

    internal enum AuraPulse { None, Flicker, Heartbeat }

    internal sealed class AuraEffect
    {
        public AuraEffectType Type;

        /// <summary>First level (1-5) that shows the effect.</summary>
        public int Level;

        public Color[] Colors;
        public float[] Radii = { 1, 3, 5 };
        public float[] Alphas = { 0.75f, 0.4f, 0.18f };
        public float Alpha = 0.5f;
        public float Rx = 34, Ry = 15;
        public float Height = 16;
        public float Radius = 12;
        public int Count = 12;
        public AuraPulse Pulse;

        public Color Color(int i) => Colors[Math.Min(i, Colors.Length - 1)];
    }

    internal sealed class AuraDefinition
    {
        public byte Id;
        public string Name;
        public Color TintDark, TintMid, TintLight, Rim;
        public float TintAmount;
        public AuraEffect[] Effects = Array.Empty<AuraEffect>();
    }

    /// <summary>
    /// The auras the client knows: Data/Client/auras.json, then the "auras" lists of the manifests in
    /// &lt;UO&gt;/uoa-custom, which replace by name whatever came before.
    /// </summary>
    internal sealed class AuraCatalog
    {
        public const int MAX_LEVEL = 5;

        private readonly Dictionary<string, AuraDefinition> _byName = new Dictionary<string, AuraDefinition>(StringComparer.OrdinalIgnoreCase);
        private readonly List<string> _problems = new List<string>();

        public IReadOnlyList<string> Problems => _problems;

        public IEnumerable<AuraDefinition> All => _byName.Values.OrderBy(a => a.Id);

        public AuraDefinition Find(byte id) => _byName.Values.FirstOrDefault(a => a.Id == id);

        public AuraDefinition Find(string nameOrId)
        {
            if (string.IsNullOrEmpty(nameOrId))
            {
                return null;
            }

            if (_byName.TryGetValue(nameOrId, out AuraDefinition found))
            {
                return found;
            }

            return byte.TryParse(nameOrId, out byte id) ? Find(id) : null;
        }

        public static AuraCatalog Load(string builtInFile, string customFolder)
        {
            var catalog = new AuraCatalog();

            if (File.Exists(builtInFile))
            {
                catalog.ReadFile(builtInFile);
            }

            if (!string.IsNullOrEmpty(customFolder) && Directory.Exists(customFolder))
            {
                IEnumerable<string> manifests = Directory.GetDirectories(customFolder)
                    .Prepend(customFolder)
                    .SelectMany(d => Directory.GetFiles(d, "*.json"))
                    .OrderBy(p => p, StringComparer.OrdinalIgnoreCase);

                foreach (string manifest in manifests)
                {
                    catalog.ReadFile(manifest);
                }
            }

            return catalog;
        }

        private void ReadFile(string path)
        {
            try
            {
                Read(File.ReadAllText(path), Path.GetFileName(path));
            }
            catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
            {
                Problem($"{Path.GetFileName(path)}: {e.Message}");
            }
        }

        /// <summary>Adds the auras of one JSON document. A broken entry is reported and skipped.</summary>
        public void Read(string json, string origin)
        {
            try
            {
                using JsonDocument document = JsonDocument.Parse(
                    json,
                    new JsonDocumentOptions { AllowTrailingCommas = true, CommentHandling = JsonCommentHandling.Skip }
                );

                if (document.RootElement.ValueKind != JsonValueKind.Object
                    || !document.RootElement.TryGetProperty("auras", out JsonElement list)
                    || list.ValueKind != JsonValueKind.Array)
                {
                    return;
                }

                foreach (JsonElement entry in list.EnumerateArray())
                {
                    try
                    {
                        AuraDefinition aura = Parse(entry);
                        _byName[aura.Name] = aura;
                    }
                    catch (Exception e) when (e is InvalidDataException || e is InvalidOperationException
                                              || e is FormatException || e is KeyNotFoundException)
                    {
                        Problem($"{origin}: {e.Message}");
                    }
                }
            }
            catch (JsonException e)
            {
                Problem($"{origin}: {e.Message}");
            }
        }

        private void Problem(string text)
        {
            _problems.Add(text);
            Log.Warn($"auras: {text}");
        }

        private static AuraDefinition Parse(JsonElement e)
        {
            var aura = new AuraDefinition
            {
                Id = e.GetProperty("id").GetByte(),
                Name = e.GetProperty("name").GetString(),
                Rim = ParseColor(e.GetProperty("rim").GetString()),
                TintAmount = e.TryGetProperty("amount", out JsonElement amount) ? amount.GetSingle() : 0.6f
            };

            Color[] tint = Colors(e.GetProperty("tint"));

            if (string.IsNullOrEmpty(aura.Name) || aura.Id == 0 || tint.Length != 3)
            {
                throw new InvalidDataException("an aura needs an id (1-255), a name and three tint colours");
            }

            (aura.TintDark, aura.TintMid, aura.TintLight) = (tint[0], tint[1], tint[2]);

            if (e.TryGetProperty("effects", out JsonElement effects))
            {
                aura.Effects = effects.EnumerateArray().Select(ParseEffect).ToArray();
            }

            return aura;
        }

        private static AuraEffect ParseEffect(JsonElement e)
        {
            string typeName = e.GetProperty("type").GetString();

            if (!Enum.TryParse(typeName, true, out AuraEffectType type))
            {
                throw new InvalidDataException($"unknown effect \"{typeName}\"");
            }

            var effect = new AuraEffect { Type = type, Level = DefaultLevel(type) };

            effect.Colors = e.TryGetProperty("colors", out JsonElement colors)
                ? Colors(colors)
                : new[] { ParseColor(e.GetProperty("color").GetString()) };

            if (effect.Colors.Length == 0)
            {
                throw new InvalidDataException($"effect \"{typeName}\" has no colour");
            }

            if (e.TryGetProperty("level", out JsonElement level)) effect.Level = level.GetInt32();
            if (e.TryGetProperty("alpha", out JsonElement alpha)) effect.Alpha = alpha.GetSingle();
            if (e.TryGetProperty("rx", out JsonElement rx)) effect.Rx = Math.Clamp(rx.GetSingle(), 1, 120);
            if (e.TryGetProperty("ry", out JsonElement ry)) effect.Ry = Math.Clamp(ry.GetSingle(), 1, 60);
            if (e.TryGetProperty("height", out JsonElement height)) effect.Height = Math.Clamp(height.GetSingle(), 1, 40);
            if (e.TryGetProperty("radius", out JsonElement radius)) effect.Radius = Math.Clamp(radius.GetSingle(), 1, 24);
            if (e.TryGetProperty("count", out JsonElement count)) effect.Count = Math.Clamp(count.GetInt32(), 0, 100);

            if (e.TryGetProperty("radii", out JsonElement radii))
            {
                effect.Radii = radii.EnumerateArray().Select(v => Math.Clamp(v.GetSingle(), 0, 24)).ToArray();
            }

            if (e.TryGetProperty("alphas", out JsonElement alphas))
            {
                effect.Alphas = alphas.EnumerateArray().Select(v => v.GetSingle()).ToArray();
            }

            if (e.TryGetProperty("pulse", out JsonElement pulse) && Enum.TryParse(pulse.GetString(), true, out AuraPulse kind))
            {
                effect.Pulse = kind;
            }

            return effect;
        }

        private static int DefaultLevel(AuraEffectType type)
        {
            return type switch
            {
                AuraEffectType.Ground or AuraEffectType.Halo or AuraEffectType.Smoke or AuraEffectType.Cloud => 2,
                _ => 3
            };
        }

        private static Color[] Colors(JsonElement list) => list.EnumerateArray().Select(c => ParseColor(c.GetString())).ToArray();

        private static Color ParseColor(string text)
        {
            if (text == null || text.Length != 7 || text[0] != '#'
                || !uint.TryParse(text.AsSpan(1), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out uint rgb))
            {
                throw new InvalidDataException($"\"{text}\" is not a colour like #a0b0c0");
            }

            return new Color((byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb);
        }
    }
}
