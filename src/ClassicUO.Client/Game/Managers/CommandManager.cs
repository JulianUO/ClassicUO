// SPDX-License-Identifier: BSD-2-Clause

using ClassicUO.Configuration;
using System;
using System.Collections.Generic;
using System.Linq;
using ClassicUO.Game.Auras;
using ClassicUO.Game.Data;
using ClassicUO.Game.GameObjects;
using ClassicUO.Game.Scenes;
using ClassicUO.Input;
using ClassicUO.Resources;
using ClassicUO.Utility.Logging;

namespace ClassicUO.Game.Managers
{
    internal sealed class CommandManager
    {
        private readonly Dictionary<string, Action<string[]>> _commands = new Dictionary<string, Action<string[]>>();
        private readonly World _world;

        public CommandManager(World world)
        {
            _world = world;
        }

        public void Initialize()
        {
            Register
            (
                "info",
                s =>
                {
                    if (_world.TargetManager.IsTargeting)
                    {
                        _world.TargetManager.CancelTarget();
                    }

                    _world.TargetManager.SetTargeting(CursorTarget.SetTargetClientSide, CursorType.Target, TargetType.Neutral);
                }
            );

            Register
            (
                "datetime",
                s =>
                {
                    if (_world.Player != null)
                    {
                        GameActions.Print(_world, string.Format(ResGeneral.CurrentDateTimeNowIs0, DateTime.Now));
                    }
                }
            );

            Register
            (
                "hue",
                s =>
                {
                    if (_world.TargetManager.IsTargeting)
                    {
                        _world.TargetManager.CancelTarget();
                    }

                    _world.TargetManager.SetTargeting(CursorTarget.HueCommandTarget, CursorType.Target, TargetType.Neutral);
                }
            );


            Register
            (
                "debug",
                s =>
                {
                    CUOEnviroment.Debug = !CUOEnviroment.Debug;

                }
            );

            Register
            (
                "mood",
                s =>
                {
                    if (_world.Player == null)
                    {
                        return;
                    }

                    Profile profile = ProfileManager.CurrentProfile;
                    string arg = s.Length > 1 ? s[1].ToLowerInvariant() : string.Empty;

                    switch (arg)
                    {
                        case "":
                            GameActions.Print(_world, $"Mood: {_world.RegionMood.Source}, {(profile.EnableRegionMood ? $"{profile.RegionMoodStrength}%" : "off")}. Use -mood on|off|auto|list|reload|<type>", 1154);
                            break;
                        case "on":
                        case "off":
                            profile.EnableRegionMood = arg == "on";
                            GameActions.Print(_world, $"Regional mood {arg}.", 1154);
                            break;
                        case "list":
                            GameActions.Print(_world, "Moods: " + string.Join(", ", _world.RegionMood.Moods), 1154);
                            break;
                        case "reload":
                            _world.RegionMood.Reload();
                            GameActions.Print(_world, "Regional moods reloaded.", 1154);
                            break;
                        default:
                            GameActions.Print(_world, _world.RegionMood.SetTestMood(arg) ? $"Mood: {arg}." : $"Unknown mood '{arg}'. Try -mood list.", 1154);
                            break;
                    }
                }
            );

            Register
            (
                "aura",
                s =>
                {
                    if (_world.Player != null)
                    {
                        AuraCommand(s);
                    }
                }
            );

            Register
            (
                "weather",
                s =>
                {
                    if (_world.Player == null)
                    {
                        return;
                    }

                    string arg = s.Length > 1 ? s[1].ToLowerInvariant() : "help";
                    byte count = s.Length > 2 && byte.TryParse(s[2], out byte parsedCount) ? parsedCount : (byte)55;
                    byte temp = s.Length > 3 && byte.TryParse(s[3], out byte parsedTemp) ? parsedTemp : (byte)16;

                    switch (arg)
                    {
                        case "clear":
                        case "dry":
                        case "off":
                        case "none":
                            _world.Weather.Generate(WeatherType.WT_INVALID_1, 0, 0);
                            GameActions.Print(_world, "Weather cleared.", 1154);
                            break;
                        case "lightning":
                        case "thunder":
                            _world.Weather.TriggerLightning(0.92f, -1, true);
                            break;
                        case "lightrain":
                        case "drizzle":
                            _world.Weather.Generate(WeatherType.WT_LIGHT_RAIN, s.Length > 2 ? count : (byte)22, temp);
                            break;
                        case "rain":
                            _world.Weather.Generate(WeatherType.WT_RAIN, count, temp);
                            break;
                        case "storm":
                        case "thunderstorm":
                            _world.Weather.Generate(WeatherType.WT_STORM_APPROACH, s.Length > 2 ? count : (byte)70, temp);
                            break;
                        case "snow":
                        case "blizzard":
                            _world.Weather.Generate(WeatherType.WT_SNOW, count, 0);
                            break;
                        case "cloudy":
                        case "overcast":
                            _world.Weather.Generate(WeatherType.WT_STORM_BREWING, count, temp);
                            break;
                        case "ice":
                        case "icedrop":
                        case "sleet":
                        case "hail":
                            _world.Weather.Generate(WeatherType.WT_ICE_DROP, count, 2);
                            break;
                        case "fog":
                        case "mist":
                            _world.Weather.Generate(WeatherType.WT_DENSE_FOG, count, temp);
                            break;
                        case "lava":
                        case "ash":
                        case "ember":
                            _world.Weather.Generate(WeatherType.WT_ASH_EMBER, count, 45);
                            break;
                        case "hell":
                        case "hellstorm":
                        case "brimstone":
                            _world.Weather.Generate(WeatherType.WT_HELLSTORM, s.Length > 2 ? count : (byte)70, 50);
                            break;
                        case "poison":
                        case "spores":
                        case "miasma":
                            _world.Weather.Generate(WeatherType.WT_TOXIC_SPORES, count, temp);
                            break;
                        case "acid":
                        case "acidrain":
                            _world.Weather.Generate(WeatherType.WT_ACID_RAIN, count, temp);
                            break;
                        case "sand":
                        case "sandstorm":
                        case "desert":
                            _world.Weather.Generate(WeatherType.WT_SANDSTORM, s.Length > 2 ? count : (byte)70, 40);
                            break;
                        case "blood":
                        case "bloodrain":
                            _world.Weather.Generate(WeatherType.WT_BLOOD_RAIN, count, temp);
                            break;
                        case "soul":
                        case "soulmist":
                        case "graveyard":
                            _world.Weather.Generate(WeatherType.WT_SOUL_MIST, count, temp);
                            break;
                        case "arcane":
                        case "starfall":
                        case "magic":
                            _world.Weather.Generate(WeatherType.WT_ARCANE_DUST, count, temp);
                            break;
                        case "swamp":
                        case "pantano":
                        case "bog":
                        case "marsh":
                        case "cienaga":
                        case "ciénaga":
                            _world.Weather.Generate(WeatherType.WT_SWAMP, count, temp);
                            break;
                        default:
                            if (byte.TryParse(arg, out byte rawType))
                            {
                                _world.Weather.Generate((WeatherType)rawType, count, temp);
                            }
                            else
                            {
                                GameActions.Print(_world, "Usage: -weather <lightrain|rain|storm|snow|cloudy|icedrop|fog|lava|hell|poison|acid|sandstorm|blood|soul|arcane|swamp|lightning|clear> [count] [temp]", 1154);
                            }
                            break;
                    }
                }
            );
        }


        public void Register(string name, Action<string[]> callback)
        {
            name = name.ToLower();

            if (!_commands.ContainsKey(name))
            {
                _commands.Add(name, callback);
            }
            else
            {
                Log.Error($"Attempted to register command: '{name}' twice.");
            }
        }

        public void UnRegister(string name)
        {
            name = name.ToLower();

            if (_commands.ContainsKey(name))
            {
                _commands.Remove(name);
            }
        }

        public void UnRegisterAll()
        {
            _commands.Clear();
        }

        public void Execute(string name, params string[] args)
        {
            name = name.ToLower();

            if (_commands.TryGetValue(name, out Action<string[]> action))
            {
                action.Invoke(args);
            }
            else
            {
                Log.Warn($"Command: '{name}' not exists");
            }
        }

        // -aura <name> [1-5] [last] | off-list-reload. "last" is the last target, to try it on a creature.
        private void AuraCommand(string[] s)
        {
            Profile profile = ProfileManager.CurrentProfile;
            string arg = s.Length > 1 ? s[1].ToLowerInvariant() : string.Empty;

            switch (arg)
            {
                case "":
                    GameActions.Print(_world, "Use -aura <name> [1-5] [last] | -aura no [last] | -aura list|reload|on|off", 1154);

                    return;

                case "on":
                case "off":
                    profile.ShowMobileAuras = arg == "on";
                    GameActions.Print(_world, $"Auras {arg}.", 1154);

                    return;

                case "list":
                    GameActions.Print(_world, "Auras: " + string.Join(", ", _world.Auras.Catalog.All.Select(a => a.Name)), 1154);

                    return;

                case "reload":
                    _world.Auras.Reload();
                    GameActions.Print(_world, $"Auras reloaded: {_world.Auras.Catalog.All.Count()}.", 1154);

                    foreach (string problem in _world.Auras.Catalog.Problems)
                    {
                        GameActions.Print(_world, problem, 33);
                    }

                    return;
            }

            bool last = s.Length > 2 && s[s.Length - 1].Equals("last", StringComparison.OrdinalIgnoreCase);
            Mobile target = last ? _world.Mobiles.Get(_world.TargetManager.LastTargetInfo.Serial) : _world.Player;

            if (target == null)
            {
                GameActions.Print(_world, "Target a creature first, then repeat the command with \"last\".", 33);

                return;
            }

            if (arg is "no" or "auto")
            {
                _world.Auras.ClearLocal(target.Serial);
                GameActions.Print(_world, "Aura removed.", 1154);

                return;
            }

            AuraDefinition aura = _world.Auras.Catalog.Find(arg);

            if (aura == null)
            {
                GameActions.Print(_world, $"Unknown aura '{arg}'. Try -aura list.", 33);

                return;
            }

            int level = s.Length > 2 && int.TryParse(s[2], out int parsed) ? Math.Clamp(parsed, 1, AuraCatalog.MAX_LEVEL) : 4;
            bool mounted = target.FindItemByLayer(Layer.Mount) != null;

            profile.ShowMobileAuras = true;
            _world.Auras.SetLocal(target.Serial, aura, level, mounted);
            GameActions.Print(_world, $"Aura {aura.Name} level {level}{(mounted ? " on the mount" : string.Empty)}.", 1154);
        }

        public void OnHueTarget(Entity entity)
        {
            if (entity != null)
            {
                _world.TargetManager.Target(entity);
                Mouse.LastLeftButtonClickTime = 0;
                GameActions.Print(_world, string.Format(ResGeneral.ItemID0Hue1, entity.Graphic, entity.Hue));
            }
            else
            {
                Mouse.LastLeftButtonClickTime = 0;
            }
        }
    }
}