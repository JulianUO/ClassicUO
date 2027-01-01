// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using ClassicUO.Configuration;
using ClassicUO.Renderer;
using ClassicUO.Utility.Logging;
using Microsoft.Xna.Framework;

namespace ClassicUO.Game.Managers
{
    /// <summary>
    /// Gives each area its own colour grade. The areas and moods come from
    /// Data/Client/regionmoods.json; the server can say what kind of place the player is in
    /// (packet 0xFE, command 0x20), which wins over the file. Walking up to an area its mood
    /// builds over many tiles (the feather of the region); walking away it goes in a few.
    /// Sinking into a gloomy place takes several seconds; every other change is quick.
    /// </summary>
    internal sealed class RegionMoodManager
    {
        private const int TELEPORT_TILES = 32;
        private const uint SETTLE_MS = 1500;
        private const float GLOOMY_EXPOSURE = 0.85f;
        private const float MIST_PERIOD_X = 64 * 280f;
        private const float MIST_PERIOD_Y = 64 * 140f;

        private sealed class Region
        {
            public string Name;
            public MoodGrade Grade;
            public float Feather;
            /// <summary>The player has been inside and has not yet walked out of reach.</summary>
            public bool Visited;
            public readonly List<Rectangle> Rects = new();
            /// <summary>The place itself, when <see cref="Rects"/> reaches past it to start the mood early.</summary>
            public readonly List<Rectangle> Core = new();
            public readonly List<Vector3> Circles = new();
        }

        private readonly World _world;

        private readonly Dictionary<string, MoodGrade> _moods = new(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, string> _types = new(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<int, string> _typeIds = new();
        private readonly List<Region> _regions = new();
        private readonly HashSet<int> _maps = new();
        private MoodGrade _defaultGrade = MoodGrade.Neutral;
        private float _defaultSeconds = 10f;
        private float _leaveSeconds = 3f;
        private float _leaveReach = 10f;
        private bool _sinking;
        private bool _loaded;

        private MoodGrade _current = MoodGrade.Neutral;
        private string _serverMood;
        private float _serverSeconds;
        private string _testMood;
        private uint _lastTicks;
        private uint _settleUntil;
        private int _lastMap = -1;
        private int _lastX, _lastY;

        public RegionMoodManager(World world)
        {
            _world = world;
        }

        /// <summary>Name of the area or mood in effect, for the -mood command.</summary>
        public string Source { get; private set; } = "none";

        public float LampBoost => _current.Lamp;

        public IEnumerable<string> Moods
        {
            get
            {
                EnsureLoaded();

                return _moods.Keys;
            }
        }

        public void Reset()
        {
            _serverMood = null;
            _testMood = null;
            _serverSeconds = 0;
            _lastMap = -1;
        }

        public void Reload()
        {
            _loaded = false;
            EnsureLoaded();
            _lastMap = -1;
        }

        /// <summary>
        /// The server says what kind of place this is. A type name or mood id; empty,
        /// "auto" or "none" hands the choice back to the file.
        /// </summary>
        public bool SetServerMood(string type, float seconds = 0)
        {
            EnsureLoaded();

            if (IsAuto(type))
            {
                _serverMood = null;
                _serverSeconds = seconds;

                return true;
            }

            if (!TryResolve(type, out string mood))
            {
                Log.Warn($"Unknown region mood from server: {type}");

                return false;
            }

            _serverMood = mood;
            _serverSeconds = seconds;

            return true;
        }

        public bool SetServerMood(int typeId, float seconds = 0)
        {
            EnsureLoaded();

            if (typeId == 0)
            {
                return SetServerMood("auto", seconds);
            }

            if (!_typeIds.TryGetValue(typeId, out string mood))
            {
                Log.Warn($"Unknown region mood id from server: {typeId}");

                return false;
            }

            return SetServerMood(mood, seconds);
        }

        /// <summary>Local override to try a mood out (-mood command).</summary>
        public bool SetTestMood(string type)
        {
            EnsureLoaded();

            if (IsAuto(type))
            {
                _testMood = null;

                return true;
            }

            if (!TryResolve(type, out string mood))
            {
                return false;
            }

            _testMood = mood;

            return true;
        }

        /// <summary>
        /// Advances the transition and returns what to draw this frame, or null to leave the picture alone.
        /// </summary>
        public MoodFrame? Update(Camera camera, float night)
        {
            Profile profile = ProfileManager.CurrentProfile;
            var player = _world.Player;

            if (player == null || profile == null)
            {
                return null;
            }

            EnsureLoaded();

            uint now = Time.Ticks;
            int map = _world.MapIndex;

            // Arriving somewhere (login, gate, teleport) shows its mood at once; walking eases into it.
            if (map != _lastMap || Math.Abs(player.X - _lastX) > TELEPORT_TILES || Math.Abs(player.Y - _lastY) > TELEPORT_TILES)
            {
                _settleUntil = now + SETTLE_MS;
                _regions.ForEach(r => r.Visited = false);
            }

            _lastMap = map;
            _lastX = player.X;
            _lastY = player.Y;

            MoodGrade target = Target(map, player.X, player.Y);
            bool slow = _sinking && target.Exposure < _current.Exposure;
            float seconds = _serverSeconds > 0 ? _serverSeconds : slow ? _defaultSeconds : _leaveSeconds;
            float elapsed = Math.Min((now - _lastTicks) / 1000f, 0.25f);
            _lastTicks = now;

            // Exponential ease that covers 95% of the way in `seconds`.
            float step = now < _settleUntil || seconds <= 0 ? 1f : 1f - MathF.Exp(-3f * elapsed / seconds);
            _current = MoodGrade.Lerp(in _current, in target, step);

            if (!profile.EnableRegionMood || profile.RegionMoodStrength <= 0 || _moods.Count == 0)
            {
                return null;
            }

            if (player.IsDead && profile.EnableBlackWhiteEffect)
            {
                return null;
            }

            float isoX = (player.X - player.Y) * 22 + player.Offset.X;
            float isoY = (player.X + player.Y) * 22 - (player.Z << 2) + player.Offset.Y - player.Offset.Z;
            var scale = new Vector2(camera.Bounds.Width * camera.Zoom, camera.Bounds.Height * camera.Zoom);

            return new MoodFrame
            {
                Grade = _current,
                Amount = profile.RegionMoodStrength / 100f,
                Night = MathHelper.Clamp(night, 0f, 1f),
                MistOrigin = new Vector2(Wrap(isoX - scale.X * 0.5f, MIST_PERIOD_X), Wrap(isoY - scale.Y * 0.5f, MIST_PERIOD_Y)),
                MistScale = scale,
                Time = now % 6_400_000 / 1000f
            };
        }

        internal MoodGrade Target(int map, int x, int y)
        {
            EnsureLoaded();

            string forced = _testMood ?? _serverMood;

            _sinking = false;

            if (forced != null && _moods.TryGetValue(forced, out MoodGrade grade))
            {
                _sinking = grade.Exposure < GLOOMY_EXPOSURE;
                Source = _testMood != null ? $"{forced} (test)" : $"{forced} (server)";

                return grade;
            }

            if (!_maps.Contains(map))
            {
                Source = "none";

                return MoodGrade.Neutral;
            }

            MoodGrade result = _defaultGrade;
            Source = "countryside";

            // Later regions sit on top of earlier ones.
            foreach (Region region in _regions)
            {
                float weight = Weight(region, x, y);

                if (weight <= 0f)
                {
                    continue;
                }

                _sinking |= !region.Visited && region.Grade.Exposure < GLOOMY_EXPOSURE;

                result = MoodGrade.Lerp(in result, in region.Grade, weight);

                if (weight >= 0.5f)
                {
                    Source = region.Name;
                }
            }

            return result;
        }

        // 0..1 on the way in: 0.5 on the edge of the region, fading over `feather` tiles centred
        // on it. Once the player has been in the place itself, walking out of it drops the
        // mood within `leaveReach` tiles.
        private float Weight(Region region, int x, int y)
        {
            float distance = Distance(region.Rects, region.Circles, x, y);

            if (region.Feather <= 0)
            {
                return distance <= 0 ? 1f : 0f;
            }

            float weight = Smooth(0.5f - distance / region.Feather);

            if (weight <= 0f)
            {
                region.Visited = false;

                return 0f;
            }

            float outside = region.Core.Count > 0 ? Distance(region.Core, null, x, y) : distance;

            if (outside <= 0)
            {
                region.Visited = true;
            }
            else if (region.Visited)
            {
                weight *= Smooth(1f - outside / Math.Max(_leaveReach, 1f));
            }

            return weight;
        }

        // Tiles to the nearest shape, negative inside it.
        private static float Distance(List<Rectangle> rects, List<Vector3> circles, int x, int y)
        {
            float distance = float.MaxValue;

            foreach (Rectangle r in rects)
            {
                float qx = Math.Abs(x - (r.X + r.Width * 0.5f)) - r.Width * 0.5f;
                float qy = Math.Abs(y - (r.Y + r.Height * 0.5f)) - r.Height * 0.5f;
                float outside = new Vector2(Math.Max(qx, 0), Math.Max(qy, 0)).Length();

                distance = Math.Min(distance, outside + Math.Min(Math.Max(qx, qy), 0));
            }

            if (circles != null)
            {
                foreach (Vector3 c in circles)
                {
                    distance = Math.Min(distance, new Vector2(x - c.X, y - c.Y).Length() - c.Z);
                }
            }

            return distance;
        }

        private static float Smooth(float t)
        {
            t = MathHelper.Clamp(t, 0f, 1f);

            return t * t * (3f - 2f * t);
        }

        private static float Wrap(float value, float period) => value - MathF.Floor(value / period) * period;

        private static bool IsAuto(string type) =>
            string.IsNullOrWhiteSpace(type)
            || type.Equals("auto", StringComparison.OrdinalIgnoreCase)
            || type.Equals("none", StringComparison.OrdinalIgnoreCase);

        private bool TryResolve(string type, out string mood)
        {
            if (_types.TryGetValue(type, out mood))
            {
                return true;
            }

            mood = type;

            return _moods.ContainsKey(type);
        }

        private void EnsureLoaded()
        {
            if (_loaded)
            {
                return;
            }

            _loaded = true;
            _moods.Clear();
            _types.Clear();
            _typeIds.Clear();
            _regions.Clear();
            _maps.Clear();
            _defaultGrade = MoodGrade.Neutral;

            string path = Path.Combine(CUOEnviroment.ExecutablePath, "Data", "Client", "regionmoods.json");

            if (!File.Exists(path))
            {
                Log.Warn($"Regional moods off, file not found: {path}");

                return;
            }

            try
            {
                Load(File.ReadAllText(path));
            }
            catch (Exception ex)
            {
                // A typo in the file must not take the client down.
                Log.Error($"Regional moods off, could not read {path}: {ex.Message}");
                _moods.Clear();
                _regions.Clear();
                _maps.Clear();
            }
        }

        private void Load(string text)
        {
            using JsonDocument document = JsonDocument.Parse
            (
                text,
                new JsonDocumentOptions { AllowTrailingCommas = true, CommentHandling = JsonCommentHandling.Skip }
            );

            JsonElement root = document.RootElement;

            foreach (JsonProperty mood in root.GetProperty("moods").EnumerateObject())
            {
                JsonElement m = mood.Value;

                _moods[mood.Name] = new MoodGrade
                {
                    Exposure = Number(m, "exposure", 1f),
                    Saturation = Number(m, "saturation", 1f),
                    Contrast = Number(m, "contrast", 1f),
                    Tint = Color(m, "tint", Vector3.One),
                    Shadow = Color(m, "shadow", Vector3.Zero),
                    Mist = Color(m, "mist", Vector3.Zero),
                    MistAmount = Number(m, "mistAmount", 0f),
                    Lamp = Number(m, "lamp", 1f),
                    Vignette = Number(m, "vignette", 0f)
                };
            }

            if (root.TryGetProperty("types", out JsonElement types))
            {
                foreach (JsonElement type in types.EnumerateArray())
                {
                    string mood = type.GetProperty("mood").GetString();
                    _types[type.GetProperty("name").GetString()] = mood;

                    if (type.TryGetProperty("id", out JsonElement id))
                    {
                        _typeIds[id.GetInt32()] = mood;
                    }

                    if (type.TryGetProperty("aliases", out JsonElement aliases))
                    {
                        foreach (JsonElement alias in aliases.EnumerateArray())
                        {
                            _types[alias.GetString()] = mood;
                        }
                    }
                }
            }

            foreach (JsonElement map in root.GetProperty("maps").EnumerateArray())
            {
                _maps.Add(map.GetInt32());
            }

            _defaultSeconds = Number(root, "transitionSeconds", 10f);
            _leaveSeconds = Number(root, "leaveSeconds", 3f);
            _leaveReach = Number(root, "leaveReach", 10f);

            if (root.TryGetProperty("default", out JsonElement def) && _moods.TryGetValue(def.GetString(), out MoodGrade grade))
            {
                _defaultGrade = grade;
            }

            foreach (JsonElement r in root.GetProperty("regions").EnumerateArray())
            {
                if (!_moods.TryGetValue(r.GetProperty("mood").GetString(), out MoodGrade regionGrade))
                {
                    continue;
                }

                var region = new Region
                {
                    Name = r.GetProperty("name").GetString(),
                    Grade = regionGrade,
                    Feather = Number(r, "feather", 96f)
                };

                if (r.TryGetProperty("rects", out JsonElement rects))
                {
                    foreach (JsonElement a in rects.EnumerateArray())
                    {
                        region.Rects.Add(new Rectangle(a[0].GetInt32(), a[1].GetInt32(), a[2].GetInt32(), a[3].GetInt32()));
                    }
                }

                if (r.TryGetProperty("core", out JsonElement core))
                {
                    foreach (JsonElement a in core.EnumerateArray())
                    {
                        region.Core.Add(new Rectangle(a[0].GetInt32(), a[1].GetInt32(), a[2].GetInt32(), a[3].GetInt32()));
                    }
                }

                if (r.TryGetProperty("circles", out JsonElement circles))
                {
                    foreach (JsonElement a in circles.EnumerateArray())
                    {
                        region.Circles.Add(new Vector3(a[0].GetSingle(), a[1].GetSingle(), a[2].GetSingle()));
                    }
                }

                _regions.Add(region);
            }
        }

        private static float Number(JsonElement element, string name, float fallback) =>
            element.TryGetProperty(name, out JsonElement value) ? value.GetSingle() : fallback;

        private static Vector3 Color(JsonElement element, string name, Vector3 fallback) =>
            element.TryGetProperty(name, out JsonElement value)
                ? new Vector3(value[0].GetSingle(), value[1].GetSingle(), value[2].GetSingle())
                : fallback;
    }
}
