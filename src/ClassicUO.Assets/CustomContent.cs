// SPDX-License-Identifier: BSD-2-Clause

using ClassicUO.Utility.Logging;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace ClassicUO.Assets
{
    /// <summary>
    /// The shard's own creatures, items and races, added at start-up from &lt;UO&gt;/uoa-custom
    /// without touching any .mul file.
    ///
    /// Every *.json in that folder and in its subfolders is a manifest. Paths in a manifest are
    /// relative to the folder the manifest is in. What a manifest names replaces whatever the
    /// client files (or files_override) have under the same number. See docs/custom-content.md.
    ///
    /// Nothing here can stop the client from starting: a broken entry is reported and skipped.
    /// </summary>
    public sealed class CustomContent
    {
        public const string FOLDER_NAME = "uoa-custom";
        public const string LOG_NAME = "uoa-custom.log";

        public readonly record struct Race(ushort ServerBody, ushort Hue, ushort Body, ushort Gump);

        private readonly List<Race> _races = new List<Race>();
        private readonly List<string> _problems = new List<string>();
        private readonly Dictionary<string, string> _owners = new Dictionary<string, string>();

        private int _animations, _items, _gumps, _hues;

        public IReadOnlyList<Race> Races => _races;

        public IReadOnlyList<string> Problems => _problems;

        public string Summary =>
            $"{_animations} animation(s), {_items} item(s), {_gumps} gump(s), {_hues} hue(s), {_races.Count} race(s)";

        public static CustomContent Load(UOFileManager files, string folder)
        {
            var content = new CustomContent();

            if (!Directory.Exists(folder))
            {
                return content;
            }

            foreach (string manifest in FindManifests(folder))
            {
                content.Read(files, folder, manifest);
            }

            Log.Trace($"{FOLDER_NAME}: {content.Summary}");
            content.WriteLog(folder);

            return content;
        }

        // Sorted, so that when two manifests claim the same number the winner does not depend on the disk.
        private static IEnumerable<string> FindManifests(string folder)
        {
            return Directory.GetDirectories(folder)
                .Prepend(folder)
                .SelectMany(d => Directory.GetFiles(d, "*.json"))
                .OrderBy(p => p, StringComparer.OrdinalIgnoreCase);
        }

        private void Read(UOFileManager files, string root, string path)
        {
            string name = Path.GetRelativePath(root, path);
            JsonDocument document;

            try
            {
                document = JsonDocument.Parse(
                    File.ReadAllText(path),
                    new JsonDocumentOptions { AllowTrailingCommas = true, CommentHandling = JsonCommentHandling.Skip }
                );
            }
            catch (Exception e) when (e is JsonException || e is IOException || e is UnauthorizedAccessException)
            {
                Problem($"{name}: {e.Message}");

                return;
            }

            using (document)
            {
                if (document.RootElement.ValueKind != JsonValueKind.Object)
                {
                    Problem($"{name}: a manifest is a JSON object");

                    return;
                }

                string directory = Path.GetDirectoryName(path);

                ForEach(document, "animations", name, e => AddAnimation(files, directory, name, e));
                ForEach(document, "items", name, e => AddItem(files, directory, name, e));
                ForEach(document, "gumps", name, e => AddGump(files, directory, name, e));
                ForEach(document, "hues", name, e => AddHue(files, name, e));
                ForEach(document, "races", name, e => AddRace(name, e));
            }
        }

        private void ForEach(JsonDocument document, string section, string manifest, Action<JsonElement> add)
        {
            if (!document.RootElement.TryGetProperty(section, out JsonElement list))
            {
                return;
            }

            if (list.ValueKind != JsonValueKind.Array)
            {
                Problem($"{manifest}: \"{section}\" must be a list");

                return;
            }

            int position = 0;

            foreach (JsonElement entry in list.EnumerateArray())
            {
                ++position;

                try
                {
                    add(entry);
                }
                catch (Exception e) when (e is InvalidDataException || e is IOException || e is UnauthorizedAccessException
                                          || e is InvalidOperationException || e is FormatException || e is OverflowException)
                {
                    Problem($"{manifest}: {section} #{position}: {e.Message}");
                }
            }
        }

        private void AddAnimation(UOFileManager files, string directory, string manifest, JsonElement entry)
        {
            int body = (int)Required(entry, "body", 1, ushort.MaxValue - 1);
            string vd = RequiredFile(entry, directory, "vd");

            AnimationGroupsType? type = null;

            if (entry.TryGetProperty("type", out JsonElement typeName))
            {
                type = typeName.GetString()?.ToLowerInvariant() switch
                {
                    "monster" => AnimationGroupsType.Monster,
                    "sea_monster" => AnimationGroupsType.SeaMonster,
                    "animal" => AnimationGroupsType.Animal,
                    "human" => AnimationGroupsType.Human,
                    "equipment" => AnimationGroupsType.Equipment,
                    var other => throw new InvalidDataException($"unknown type \"{other}\"")
                };
            }

            AnimationFlags? flags = null;

            if (entry.TryGetProperty("flags", out JsonElement value))
            {
                flags = (AnimationFlags)Number(value, "flags", 0, uint.MaxValue);
            }

            files.Animations.AddCustomAnimation(body, File.ReadAllBytes(vd), type, flags);
            Claim("body", body, manifest);
            ++_animations;
        }

        private void AddItem(UOFileManager files, string directory, string manifest, JsonElement entry)
        {
            TileDataLoader tileData = files.TileData;
            int last = tileData.StaticData.Length - 1;
            int id = (int)Required(entry, "id", 0, last);

            // What the manifest leaves out stays as the id (or the item it copies) had it.
            StaticTiles tile = tileData.StaticData[Optional(entry, "copy", 0, last) is long source ? source : id];

            if (entry.TryGetProperty("flags", out JsonElement flags))
            {
                tile.Flags = Flags(flags);
            }

            tile.Weight = (byte)(Optional(entry, "weight", 0, byte.MaxValue) ?? tile.Weight);
            tile.Layer = (byte)(Optional(entry, "layer", 0, byte.MaxValue) ?? tile.Layer);
            tile.Count = (int)(Optional(entry, "count", int.MinValue, int.MaxValue) ?? tile.Count);
            tile.AnimID = (ushort)(Optional(entry, "anim", 0, ushort.MaxValue) ?? tile.AnimID);
            tile.Hue = (ushort)(Optional(entry, "hue", 0, ushort.MaxValue) ?? tile.Hue);
            tile.LightIndex = (ushort)(Optional(entry, "light", 0, ushort.MaxValue) ?? tile.LightIndex);
            tile.Height = (byte)(Optional(entry, "height", 0, byte.MaxValue) ?? tile.Height);

            if (entry.TryGetProperty("name", out JsonElement name))
            {
                tile.Name = name.GetString();
            }

            tile.Name ??= string.Empty;

            string art = entry.TryGetProperty("art", out _) ? RequiredFile(entry, directory, "art") : null;

            tileData.StaticData[id] = tile;

            if (art != null)
            {
                files.Arts.AddStatic(id, art);
            }

            Claim("item", id, manifest);
            ++_items;
        }

        private void AddGump(UOFileManager files, string directory, string manifest, JsonElement entry)
        {
            int id = (int)Required(entry, "id", 0, GumpsLoader.MAX_GUMP_DATA_INDEX_COUNT - 1);

            files.Gumps.AddGump(id, RequiredFile(entry, directory, "file"));
            Claim("gump", id, manifest);
            ++_gumps;
        }

        private void AddHue(UOFileManager files, string manifest, JsonElement entry)
        {
            int id = (int)Required(entry, "id", 1, files.Hues.HuesCount);

            if (!entry.TryGetProperty("colors", out JsonElement list) || list.ValueKind != JsonValueKind.Array
                || list.GetArrayLength() != 32)
            {
                throw new InvalidDataException("\"colors\" must be a list of 32 colours");
            }

            var colors = new ushort[32];
            int i = 0;

            foreach (JsonElement color in list.EnumerateArray())
            {
                colors[i++] = Color(color);
            }

            files.Hues.SetHue(id, colors);
            Claim("hue", id, manifest);
            ++_hues;
        }

        private void AddRace(string manifest, JsonElement entry)
        {
            var race = new Race
            (
                (ushort)(Optional(entry, "serverBody", 1, ushort.MaxValue) ?? 400),
                (ushort)Required(entry, "hue", 1, 0x3FFF),
                (ushort)Required(entry, "body", 1, ushort.MaxValue),
                (ushort)Required(entry, "gump", 1, ushort.MaxValue)
            );

            _races.Add(race);
            Claim("race hue", race.Hue, manifest);
        }

        private void Claim(string kind, int id, string manifest)
        {
            string key = $"{kind} {id}";

            if (_owners.TryGetValue(key, out string other))
            {
                Problem($"{manifest}: {key} is also in {other}; {manifest} is used");
            }

            _owners[key] = manifest;
        }

        private void Problem(string text)
        {
            _problems.Add(text);
            Log.Warn($"{FOLDER_NAME}: {text}");
        }

        private void WriteLog(string folder)
        {
            try
            {
                var lines = new List<string> { $"{DateTime.Now:yyyy-MM-dd HH:mm:ss}  {Summary}" };
                lines.AddRange(_owners.Select(o => $"  {o.Key}  <- {o.Value}"));
                lines.AddRange(_problems.Select(p => $"PROBLEM  {p}"));
                File.WriteAllLines(Path.Combine(folder, LOG_NAME), lines);
            }
            catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
            {
                Log.Warn($"could not write {LOG_NAME}: {e.Message}");
            }
        }

        private static string RequiredFile(JsonElement entry, string directory, string property)
        {
            if (!entry.TryGetProperty(property, out JsonElement value) || string.IsNullOrWhiteSpace(value.GetString()))
            {
                throw new InvalidDataException($"\"{property}\" is missing");
            }

            string path = Path.GetFullPath(Path.Combine(directory, value.GetString()));

            if (!File.Exists(path))
            {
                throw new InvalidDataException($"there is no file {value.GetString()}");
            }

            return path;
        }

        private static long Required(JsonElement entry, string property, long min, long max)
        {
            return Optional(entry, property, min, max) ?? throw new InvalidDataException($"\"{property}\" is missing");
        }

        private static long? Optional(JsonElement entry, string property, long min, long max)
        {
            return entry.TryGetProperty(property, out JsonElement value) ? Number(value, property, min, max) : null;
        }

        // 13314 and "0x3402" are the same number.
        private static long Number(JsonElement value, string property, long min, long max)
        {
            long number;

            if (value.ValueKind == JsonValueKind.String)
            {
                string text = value.GetString().Trim();

                number = text.StartsWith("0x", StringComparison.OrdinalIgnoreCase)
                    ? long.Parse(text.AsSpan(2), NumberStyles.HexNumber, CultureInfo.InvariantCulture)
                    : long.Parse(text, NumberStyles.Integer, CultureInfo.InvariantCulture);
            }
            else
            {
                number = value.GetInt64();
            }

            if (number < min || number > max)
            {
                throw new InvalidDataException($"\"{property}\" is {number}, outside {min}..{max}");
            }

            return number;
        }

        // A number, or names: ["Wearable", "Weapon"].
        private static TileFlag Flags(JsonElement value)
        {
            if (value.ValueKind != JsonValueKind.Array)
            {
                return (TileFlag)Number(value, "flags", 0, long.MaxValue);
            }

            TileFlag flags = TileFlag.None;

            foreach (JsonElement item in value.EnumerateArray())
            {
                if (!Enum.TryParse(item.GetString(), true, out TileFlag flag))
                {
                    throw new InvalidDataException($"unknown flag \"{item.GetString()}\"");
                }

                flags |= flag;
            }

            return flags;
        }

        // "#rrggbb", or the client's own 15 bit number.
        private static ushort Color(JsonElement value)
        {
            if (value.ValueKind == JsonValueKind.String && value.GetString().StartsWith('#'))
            {
                string text = value.GetString();

                if (text.Length != 7)
                {
                    throw new InvalidDataException($"\"{text}\" is not #rrggbb");
                }

                int rgb = int.Parse(text.AsSpan(1), NumberStyles.HexNumber, CultureInfo.InvariantCulture);
                int r = (((rgb >> 16) & 0xFF) * 31 + 127) / 255;
                int g = (((rgb >> 8) & 0xFF) * 31 + 127) / 255;
                int b = ((rgb & 0xFF) * 31 + 127) / 255;

                // zero means transparent to the client, so black is the darkest blue
                return (ushort)Math.Max((r << 10) | (g << 5) | b, 1);
            }

            return (ushort)Number(value, "colors", 0, 0x7FFF);
        }
    }
}
