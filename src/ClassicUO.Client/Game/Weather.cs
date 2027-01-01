// SPDX-License-Identifier: BSD-2-Clause

using ClassicUO.Game.Data;
using ClassicUO.Renderer;
using ClassicUO.Resources;
using ClassicUO.Utility;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using System;
using MathHelper = Microsoft.Xna.Framework.MathHelper;

namespace ClassicUO.Game
{
    enum WeatherType : byte
    {
        WT_RAIN = 0,
        WT_STORM_APPROACH = 1,
        WT_SNOW = 2,
        WT_STORM_BREWING = 3,
        WT_LIGHT_RAIN = 4,
        WT_ICE_DROP = 5,
        WT_DENSE_FOG = 6,
        WT_ASH_EMBER = 7,
        WT_HELLSTORM = 8,
        WT_TOXIC_SPORES = 9,
        WT_ACID_RAIN = 10,
        WT_SANDSTORM = 11,
        WT_BLOOD_RAIN = 12,
        WT_SOUL_MIST = 13,
        WT_ARCANE_DUST = 14,
        WT_SWAMP = 15,

        WT_INVALID_0 = 0xFE,
        WT_INVALID_1 = 0xFF
    }

    internal sealed class Weather
    {
        private const int MAX_WEATHER_EFFECT = 70;
        private const int PARTICLE_POOL_SIZE = 512;
        private const int IMPACT_POOL_SIZE = 128;
        private const int CLOUD_POOL_SIZE = 20;
        private const int MAX_BOLT_SEGMENTS = 24;
        private const float SIMULATION_TIME = 37.0f;

        // Atlas color columns (0..15), each 16px wide
        private const int COL_WHITE = 0;
        private const int COL_ICE_CYAN = 1;
        private const int COL_RAIN_LIGHT = 2;
        private const int COL_RAIN_SLATE = 3;
        private const int COL_STORM_ELECTRIC = 4;
        private const int COL_ASH_GREY = 5;
        private const int COL_EMBER_ORANGE = 6;
        private const int COL_GOLD_CORE = 7;
        private const int COL_HELL_CRIMSON = 8;
        private const int COL_SPORE_NEON = 9;
        private const int COL_ACID_GREEN = 10;
        private const int COL_SAND_OCHRE = 11;
        private const int COL_BLOOD_DARK = 12;
        private const int COL_BLOOD_BRIGHT = 13;
        private const int COL_SOUL_CYAN = 14;
        private const int COL_ARCANE_VIOLET = 15;

        // Atlas shape rows (0..4), each 16px high (Y = row * 16)
        private const int SHAPE_ORB = 0;      // Y: 0..15   (soft Gaussian disc / flake)
        private const int SHAPE_STREAK = 1;   // Y: 16..31  (tapered raindrop / needle streak)
        private const int SHAPE_RING = 2;     // Y: 32..47  (isometric 2:1 splash ring)
        private const int SHAPE_STAR = 3;     // Y: 48..63  (4-point diamond star / crystal)
        private const int SHAPE_SOLID = 4;    // Y: 64..79  (uniform solid color swatch)

        private static Texture2D _atlas;

        private readonly WeatherEffect[] _effects = new WeatherEffect[PARTICLE_POOL_SIZE];
        private readonly WeatherImpact[] _impacts = new WeatherImpact[IMPACT_POOL_SIZE];
        private readonly WeatherCloud[] _clouds = new WeatherCloud[CLOUD_POOL_SIZE];
        private readonly BoltSegment[] _boltSegments = new BoltSegment[MAX_BOLT_SEGMENTS];

        private int _impactWriteIndex;
        private int _boltSegmentCount;
        private uint _timer, _windTimer, _lastTick;
        private uint _nextLightningTick, _pendingThunderTick, _nextAmbientSfxTick;
        private uint _lightningStartTick, _lightningDuration;
        private float _lightningPeakIntensity;
        private int _lightningColorCol = COL_STORM_ELECTRIC;
        private float _currentWind, _targetWind;
        private float _indoorVisibility = 1.0f;
        private float _fadeMultiplier = 0.0f;
        private int _lastPlayerWorldX, _lastPlayerWorldY;
        private bool _hasLastPlayerPos;
        private bool _cloudsInitialized;
        private readonly World _world;

        public Weather(World world)
        {
            _world = world;
        }

        public WeatherType? CurrentWeather { get; private set; }
        public WeatherType Type { get; private set; }
        public WeatherType EffectiveType { get; private set; }
        public byte Count { get; private set; }
        public ushort ScaledCount { get; private set; }
        public ushort CurrentCount { get; private set; }
        public byte Temperature { get; private set; }
        public sbyte Wind { get; private set; }

        public void Reset()
        {
            Type = 0;
            EffectiveType = 0;
            Count = Temperature = 0;
            ScaledCount = CurrentCount = 0;
            Wind = 0;
            _currentWind = _targetWind = 0f;
            _windTimer = _timer = 0;
            _nextLightningTick = _pendingThunderTick = _nextAmbientSfxTick = 0;
            _lightningDuration = 0;
            _boltSegmentCount = 0;
            _fadeMultiplier = 0f;
            _hasLastPlayerPos = false;
            CurrentWeather = null;

            Array.Clear(_impacts, 0, _impacts.Length);
        }

        private static WeatherType ResolveEffectiveType(WeatherType type, byte count, byte temp)
        {
            if (type == WeatherType.WT_RAIN)
            {
                // Freezing temperatures turn rain into Sleet / Ice Drops
                if (temp > 0 && temp <= 5)
                {
                    return WeatherType.WT_ICE_DROP;
                }

                // Low particle count turns standard rain into gentle Light Rain / Drizzle
                if (count > 0 && count <= 25)
                {
                    return WeatherType.WT_LIGHT_RAIN;
                }
            }
            else if (type == WeatherType.WT_STORM_APPROACH)
            {
                if (temp > 0 && temp <= 5)
                {
                    return WeatherType.WT_ICE_DROP;
                }
            }

            return type;
        }

        public void Generate(WeatherType type, byte count, byte temp)
        {
            if (type == WeatherType.WT_INVALID_0 || type == WeatherType.WT_INVALID_1 || (count == 0 && type != WeatherType.WT_STORM_BREWING && type != WeatherType.WT_DENSE_FOG))
            {
                // Trigger graceful fade-out rather than hard-cutting immediately
                _timer = 0;
                CurrentWeather = null;
                return;
            }

            WeatherType resolved = ResolveEffectiveType(type, count, temp);
            bool sameEffectiveWeather = CurrentWeather.HasValue && EffectiveType == resolved;

            if (!sameEffectiveWeather && CurrentCount == 0)
            {
                Reset();
            }

            Type = type;
            EffectiveType = resolved;
            Count = (byte)Math.Clamp((int)count, 1, MAX_WEATHER_EFFECT);
            Temperature = temp;
            _timer = Time.Ticks + Constants.WEATHER_TIMER;
            _lastTick = Time.Ticks;

            CurrentWeather = type;
            PrintWeatherAnnouncement(resolved, type);

            _windTimer = 0;

            int winW = Client.Game.Scene?.Camera?.Bounds.Width ?? 800;
            int winH = Client.Game.Scene?.Camera?.Bounds.Height ?? 600;

            ScaledCount = CalculateScaledCount(Count, resolved, winW, winH);
            CurrentCount = ScaledCount;
            _fadeMultiplier = 1.0f;

            for (int i = 0; i < PARTICLE_POOL_SIZE; i++)
            {
                InitializeParticle(ref _effects[i], i, 0, 0, winW, winH, true);
            }

            InitializeClouds(winW, winH);
            ScheduleInitialAtmospherics(resolved);
        }

        private void PrintWeatherAnnouncement(WeatherType resolved, WeatherType rawType)
        {
            switch (resolved)
            {
                case WeatherType.WT_LIGHT_RAIN:
                    GameActions.Print(_world, rawType == WeatherType.WT_RAIN ? ResGeneral.ItBeginsToRain : "A gentle drizzle begins to fall.", 1154, MessageType.System, 3, false);
                    PlayRainAmbience();
                    break;

                case WeatherType.WT_RAIN:
                    GameActions.Print(_world, ResGeneral.ItBeginsToRain, 1154, MessageType.System, 3, false);
                    PlayRainAmbience();
                    break;

                case WeatherType.WT_STORM_APPROACH:
                    GameActions.Print(_world, ResGeneral.AFierceStormApproaches, 1154, MessageType.System, 3, false);
                    TriggerLightning(0.85f, COL_STORM_ELECTRIC, true);
                    PlayThunder();
                    break;

                case WeatherType.WT_SNOW:
                    GameActions.Print(_world, ResGeneral.ItBeginsToSnow, 1154, MessageType.System, 3, false);
                    PlayWind();
                    break;

                case WeatherType.WT_STORM_BREWING:
                    GameActions.Print(_world, ResGeneral.AStormIsBrewing, 1154, MessageType.System, 3, false);
                    PlayWind();
                    break;

                case WeatherType.WT_ICE_DROP:
                    GameActions.Print(_world, "Freezing sleet and ice drops pelt the land!", 1154, MessageType.System, 3, false);
                    PlayWind();
                    if (rawType == WeatherType.WT_STORM_APPROACH)
                    {
                        TriggerLightning(0.75f, COL_STORM_ELECTRIC, true);
                        PlayThunder();
                    }
                    break;

                case WeatherType.WT_DENSE_FOG:
                    GameActions.Print(_world, "A dense mist rolls across the land.", 1154, MessageType.System, 3, false);
                    break;

                case WeatherType.WT_ASH_EMBER:
                    GameActions.Print(_world, "Volcanic ash and glowing embers fill the air.", 1154, MessageType.System, 3, false);
                    PlayFireAmbience();
                    break;

                case WeatherType.WT_HELLSTORM:
                    GameActions.Print(_world, "A hellish storm of fire and brimstone erupts!", 1154, MessageType.System, 3, false);
                    TriggerLightning(0.90f, COL_HELL_CRIMSON, true);
                    PlayHellThunder();
                    break;

                case WeatherType.WT_TOXIC_SPORES:
                    GameActions.Print(_world, "Noxious spores and toxic miasma drift through the air.", 1154, MessageType.System, 3, false);
                    break;

                case WeatherType.WT_ACID_RAIN:
                    GameActions.Print(_world, "Corrosive acid rain begins to pour!", 1154, MessageType.System, 3, false);
                    TriggerLightning(0.60f, COL_SPORE_NEON, false);
                    PlayRainAmbience();
                    break;

                case WeatherType.WT_SANDSTORM:
                    GameActions.Print(_world, "A fierce sandstorm sweeps across the land!", 1154, MessageType.System, 3, false);
                    PlayWind();
                    break;

                case WeatherType.WT_BLOOD_RAIN:
                    GameActions.Print(_world, "The sky weeps a chilling rain of blood...", 1154, MessageType.System, 3, false);
                    TriggerLightning(0.75f, COL_BLOOD_BRIGHT, true);
                    PlayThunder();
                    break;

                case WeatherType.WT_SOUL_MIST:
                    GameActions.Print(_world, "An eerie spectral mist rises from the ground...", 1154, MessageType.System, 3, false);
                    PlaySpiritAmbience();
                    break;

                case WeatherType.WT_ARCANE_DUST:
                    GameActions.Print(_world, "Shimmering arcane starlight drifts through the air.", 1154, MessageType.System, 3, false);
                    PlayArcaneAmbience();
                    break;

                case WeatherType.WT_SWAMP:
                    GameActions.Print(_world, "Humid marsh mist rises as fireflies and swamp gas drift across the bog.", 1154, MessageType.System, 3, false);
                    PlaySwampAmbience();
                    break;
            }
        }

        private void ScheduleInitialAtmospherics(WeatherType resolved)
        {
            if (resolved == WeatherType.WT_STORM_APPROACH || resolved == WeatherType.WT_HELLSTORM || resolved == WeatherType.WT_BLOOD_RAIN || resolved == WeatherType.WT_ACID_RAIN || (resolved == WeatherType.WT_ICE_DROP && Type == WeatherType.WT_STORM_APPROACH))
            {
                _nextLightningTick = Time.Ticks + (uint)RandomHelper.GetValue(3500, 8500);
            }
            else if (resolved == WeatherType.WT_RAIN && Count >= 50)
            {
                _nextLightningTick = Time.Ticks + (uint)RandomHelper.GetValue(12000, 24000);
            }
            else
            {
                _nextLightningTick = 0;
            }

            _nextAmbientSfxTick = Time.Ticks + (uint)RandomHelper.GetValue(6000, 12000);
        }

        private static ushort CalculateScaledCount(byte count, WeatherType resolved, int width, int height)
        {
            if (resolved == WeatherType.WT_STORM_BREWING && count < 35)
            {
                return 0; // Pure overcast clouds without particles
            }

            if (count <= 0)
            {
                return 0;
            }

            float legacyArea = 640f * 480f;
            float areaRatio = Math.Max(1.0f, (width * height) / legacyArea);

            float modeMultiplier = resolved switch
            {
                WeatherType.WT_LIGHT_RAIN => 0.75f,
                WeatherType.WT_RAIN => 1.35f,
                WeatherType.WT_STORM_APPROACH => 2.10f,
                WeatherType.WT_ICE_DROP => 1.65f,
                WeatherType.WT_SNOW => 1.50f,
                WeatherType.WT_DENSE_FOG => 0.45f,
                WeatherType.WT_ASH_EMBER => 1.25f,
                WeatherType.WT_HELLSTORM => 1.80f,
                WeatherType.WT_TOXIC_SPORES => 1.10f,
                WeatherType.WT_ACID_RAIN => 1.45f,
                WeatherType.WT_SANDSTORM => 2.20f,
                WeatherType.WT_BLOOD_RAIN => 1.40f,
                WeatherType.WT_SOUL_MIST => 0.85f,
                WeatherType.WT_ARCANE_DUST => 1.00f,
                WeatherType.WT_SWAMP => 1.30f,
                _ => 0.50f
            };

            int scaled = (int)(count * areaRatio * modeMultiplier);
            return (ushort)Math.Clamp(scaled, 8, PARTICLE_POOL_SIZE);
        }

        private void InitializeParticle(ref WeatherEffect effect, int index, int viewX, int viewY, int width, int height, bool randomInitialY)
        {
            effect.ID = (uint)(index * 2654435761u) ^ (uint)RandomHelper.GetValue(1, 0xFFFF);
            // Depth scale ratio: 0.45 (distant background) to 1.40 (close foreground)
            effect.ScaleRatio = 0.45f + (index % 20) * 0.05f;
            effect.Variant = (byte)(index % 10);
            effect.Phase = (effect.ID % 628) * 0.01f;

            int padX = 120;
            effect.X = viewX + RandomHelper.GetValue(-padX, width + padX);

            bool isRising = IsRisingParticle(EffectiveType, effect.Variant);
            bool isHorizontal = EffectiveType == WeatherType.WT_SANDSTORM;

            if (randomInitialY)
            {
                effect.Y = viewY + RandomHelper.GetValue(0, Math.Max(1, height));
            }
            else if (isRising)
            {
                effect.Y = viewY + RandomHelper.GetValue((int)(height * 0.35f), height + 20);
            }
            else if (isHorizontal)
            {
                effect.Y = viewY + RandomHelper.GetValue(-40, height + 20);
                effect.X = _currentWind >= 0
                    ? viewX - RandomHelper.GetValue(10, padX)
                    : viewX + width + RandomHelper.GetValue(10, padX);
            }
            else
            {
                effect.Y = viewY - RandomHelper.GetValue(8, 90);
            }

            if (isRising)
            {
                // Rising particles fade out after climbing 140..320 pixels
                effect.TargetLifeY = effect.Y - RandomHelper.GetValue(140, 320);
            }
            else
            {
                // Falling particles impact the ground at a depth-biased Y coordinate across the screen
                int minImpactY = viewY + (int)(height * 0.15f);
                int maxImpactY = viewY + height + 10;
                effect.TargetLifeY = RandomHelper.GetValue(minImpactY, Math.Max(minImpactY + 1, maxImpactY));
            }

            effect.Age = 0f;
            effect.MaxAge = RandomHelper.GetValue(90, 220);
        }

        private static bool IsRisingParticle(WeatherType mode, byte variant)
        {
            return mode switch
            {
                WeatherType.WT_ASH_EMBER => variant >= 5, // 50% falling ash, 50% rising embers
                WeatherType.WT_HELLSTORM => variant >= 7, // 70% magma rain, 30% rising cinders
                WeatherType.WT_SOUL_MIST => true,         // All soul wisps rise
                WeatherType.WT_SWAMP => variant < 3,      // 30% rising marsh gas globules
                _ => false
            };
        }

        private static bool IsFloatingParticle(WeatherType mode)
        {
            return mode == WeatherType.WT_TOXIC_SPORES
                || mode == WeatherType.WT_ARCANE_DUST
                || mode == WeatherType.WT_DENSE_FOG
                || mode == WeatherType.WT_STORM_BREWING
                || mode == WeatherType.WT_SWAMP;
        }

        private void InitializeClouds(int width, int height)
        {
            int margin = 360;
            for (int i = 0; i < CLOUD_POOL_SIZE; i++)
            {
                ref WeatherCloud c = ref _clouds[i];
                c.X = RandomHelper.GetValue(-margin, width + margin);
                c.Y = RandomHelper.GetValue(-margin / 2, height + margin / 2);
                c.Width = RandomHelper.GetValue(280, 540);
                c.Height = (int)(c.Width * 0.65f);
                c.SpeedFactor = 0.55f + (i % 7) * 0.14f;
                c.AlphaBase = 0.70f + (i % 5) * 0.08f;
                c.Phase = i * 1.17f;
            }
            _cloudsInitialized = true;
        }

        public void TriggerLightning(float intensity = 0.85f, int colorCol = -1, bool withBolt = true)
        {
            _lightningStartTick = Time.Ticks;
            _lightningDuration = (uint)RandomHelper.GetValue(320, 480);
            _lightningPeakIntensity = Math.Clamp(intensity, 0.15f, 1.0f);

            if (colorCol < 0)
            {
                colorCol = EffectiveType switch
                {
                    WeatherType.WT_HELLSTORM => COL_HELL_CRIMSON,
                    WeatherType.WT_ACID_RAIN => COL_SPORE_NEON,
                    WeatherType.WT_BLOOD_RAIN => COL_BLOOD_BRIGHT,
                    _ => COL_STORM_ELECTRIC
                };
            }
            _lightningColorCol = colorCol;

            _boltSegmentCount = 0;
            if (withBolt && Client.Game.Scene?.Camera != null)
            {
                int w = Client.Game.Scene.Camera.Bounds.Width;
                int h = Client.Game.Scene.Camera.Bounds.Height;
                GenerateProceduralBolt(w, h);
            }
        }

        private void GenerateProceduralBolt(int screenW, int screenH)
        {
            _boltSegmentCount = 0;
            float curX = RandomHelper.GetValue((int)(screenW * 0.15f), (int)(screenW * 0.85f));
            float curY = -10f;
            float endY = screenH * RandomHelper.GetValue(45, 78) * 0.01f;
            int mainSteps = 10;
            float stepY = (endY - curY) / mainSteps;

            for (int i = 0; i < mainSteps && _boltSegmentCount < MAX_BOLT_SEGMENTS; i++)
            {
                float nextX = curX + RandomHelper.GetValue(-42, 42) + _currentWind * 4f;
                float nextY = curY + stepY * (0.8f + RandomHelper.GetValue(0, 40) * 0.01f);
                float thickness = MathHelper.Lerp(3.2f, 1.2f, i / (float)mainSteps);

                _boltSegments[_boltSegmentCount++] = new BoltSegment
                {
                    Start = new Vector2(curX, curY),
                    End = new Vector2(nextX, nextY),
                    Thickness = thickness,
                    IsBranch = false
                };

                // Fork a secondary branch occasionally
                if ((i == 2 || i == 5 || i == 7) && _boltSegmentCount + 3 <= MAX_BOLT_SEGMENTS && RandomHelper.RandomBool())
                {
                    float bx = nextX;
                    float by = nextY;
                    float dir = RandomHelper.RandomBool() ? 1f : -1f;
                    for (int b = 0; b < 3 && _boltSegmentCount < MAX_BOLT_SEGMENTS; b++)
                    {
                        float nbx = bx + dir * RandomHelper.GetValue(18, 45);
                        float nby = by + stepY * 0.85f;
                        _boltSegments[_boltSegmentCount++] = new BoltSegment
                        {
                            Start = new Vector2(bx, by),
                            End = new Vector2(nbx, nby),
                            Thickness = 1.1f - b * 0.25f,
                            IsBranch = true
                        };
                        bx = nbx;
                        by = nby;
                    }
                }

                curX = nextX;
                curY = nextY;
            }
        }

        private void SpawnImpact(float x, float y, WeatherType mode, byte variant)
        {
            ImpactType impactType = mode switch
            {
                WeatherType.WT_LIGHT_RAIN => ImpactType.RippleRing,
                WeatherType.WT_RAIN => ImpactType.RainSplash,
                WeatherType.WT_STORM_APPROACH => ImpactType.RainSplash,
                WeatherType.WT_ICE_DROP => ImpactType.IceBounce,
                WeatherType.WT_SNOW => ImpactType.SettleFlake,
                WeatherType.WT_ASH_EMBER => variant < 5 ? ImpactType.SettleAsh : ImpactType.EmberPop,
                WeatherType.WT_HELLSTORM => variant < 7 ? ImpactType.LavaSizzle : ImpactType.EmberPop,
                WeatherType.WT_TOXIC_SPORES => ImpactType.PoisonBubble,
                WeatherType.WT_ACID_RAIN => ImpactType.AcidSizzle,
                WeatherType.WT_BLOOD_RAIN => ImpactType.BloodSplash,
                WeatherType.WT_SWAMP => ImpactType.SwampBubble,
                _ => ImpactType.None
            };

            if (impactType == ImpactType.None)
            {
                return;
            }

            ref WeatherImpact imp = ref _impacts[_impactWriteIndex];
            _impactWriteIndex = (_impactWriteIndex + 1) % IMPACT_POOL_SIZE;

            imp.Active = true;
            imp.Type = impactType;
            imp.X = x;
            imp.Y = y;
            imp.StartTick = Time.Ticks;

            switch (impactType)
            {
                case ImpactType.RippleRing:
                    imp.Duration = 200;
                    imp.ColorCol = COL_RAIN_LIGHT;
                    imp.Scale = 0.7f;
                    break;

                case ImpactType.RainSplash:
                    imp.Duration = 160;
                    imp.ColorCol = COL_RAIN_LIGHT;
                    imp.Scale = 1.0f;
                    break;

                case ImpactType.IceBounce:
                    imp.Duration = 240;
                    imp.ColorCol = COL_ICE_CYAN;
                    imp.VelX = RandomHelper.GetValue(-18, 18) * 0.1f + _currentWind * 0.3f;
                    imp.VelY = -RandomHelper.GetValue(18, 30) * 0.1f;
                    imp.Scale = 1.0f;
                    break;

                case ImpactType.SettleFlake:
                    imp.Duration = 450;
                    imp.ColorCol = COL_WHITE;
                    imp.Scale = 0.85f;
                    break;

                case ImpactType.SettleAsh:
                    imp.Duration = 380;
                    imp.ColorCol = COL_ASH_GREY;
                    imp.Scale = 0.8f;
                    break;

                case ImpactType.EmberPop:
                    imp.Duration = 180;
                    imp.ColorCol = COL_GOLD_CORE;
                    imp.VelX = RandomHelper.GetValue(-15, 15) * 0.1f;
                    imp.VelY = -1.2f;
                    imp.Scale = 0.9f;
                    break;

                case ImpactType.LavaSizzle:
                    imp.Duration = 280;
                    imp.ColorCol = COL_EMBER_ORANGE;
                    imp.VelX = _currentWind * 0.3f;
                    imp.VelY = -1.4f;
                    imp.Scale = 1.1f;
                    break;

                case ImpactType.PoisonBubble:
                    imp.Duration = 280;
                    imp.ColorCol = COL_SPORE_NEON;
                    imp.Scale = 0.9f;
                    break;

                case ImpactType.AcidSizzle:
                    imp.Duration = 260;
                    imp.ColorCol = COL_ACID_GREEN;
                    imp.VelX = _currentWind * 0.25f;
                    imp.VelY = -1.3f;
                    imp.Scale = 1.0f;
                    break;

                case ImpactType.BloodSplash:
                    imp.Duration = 220;
                    imp.ColorCol = COL_BLOOD_DARK;
                    imp.Scale = 1.05f;
                    break;

                case ImpactType.SwampBubble:
                    imp.Duration = 440;
                    imp.ColorCol = COL_ACID_GREEN;
                    imp.Scale = 1.0f;
                    break;
            }
        }

        private void PlayWind()
        {
            PlaySound(RandomHelper.RandomList(0x014, 0x015, 0x016));
        }

        private void PlayRainAmbience()
        {
            PlaySound(RandomHelper.RandomList(0x010, 0x011));
        }

        private void PlayThunder()
        {
            PlaySound(RandomHelper.RandomList(0x028, 0x029, 0x206));
        }

        private void PlayHellThunder()
        {
            PlaySound(RandomHelper.RandomList(0x028, 0x11B, 0x207));
        }

        private void PlayFireAmbience()
        {
            PlaySound(RandomHelper.RandomList(0x054, 0x1DD));
        }

        private void PlaySpiritAmbience()
        {
            PlaySound(RandomHelper.RandomList(0x17F, 0x180, 0x182));
        }

        private void PlayArcaneAmbience()
        {
            PlaySound(RandomHelper.RandomList(0x0F5, 0x1E9));
        }

        private void PlaySwampAmbience()
        {
            PlaySound(RandomHelper.RandomList(0x00A, 0x00B, 0x026, 0x027));
        }

        private void PlaySound(int sound)
        {
            if (_world?.Player == null || _indoorVisibility < 0.25f)
            {
                return;
            }

            int randX = RandomHelper.GetValue(8, 16);
            if (RandomHelper.RandomBool())
            {
                randX *= -1;
            }

            int randY = RandomHelper.GetValue(8, 16);
            if (RandomHelper.RandomBool())
            {
                randY *= -1;
            }

            Client.Game.Audio.PlaySoundWithDistance(_world, sound, _world.Player.X + randX, _world.Player.Y + randY);
        }

        public void Draw(UltimaBatcher2D batcher, int x, int y, float layerDepth, bool isIndoors = false)
        {
            bool stopping = _timer < Time.Ticks || Type == WeatherType.WT_INVALID_0 || Type == WeatherType.WT_INVALID_1;

            if (stopping)
            {
                _fadeMultiplier = Math.Max(0f, _fadeMultiplier - 0.015f);
                if (_fadeMultiplier <= 0.001f && _lightningDuration == 0)
                {
                    if (CurrentWeather.HasValue || CurrentCount > 0)
                    {
                        Reset();
                    }
                    return;
                }
            }
            else
            {
                _fadeMultiplier = Math.Min(1.0f, _fadeMultiplier + 0.04f);
            }

            EnsureAtlas(batcher.GraphicsDevice);

            _indoorVisibility = 1.0f;
            float masterAlpha = _fadeMultiplier;
            if (masterAlpha <= 0.005f)
            {
                _lastTick = Time.Ticks;
                return;
            }

            Point winsize = new Point(Client.Game.Scene.Camera.Bounds.Width, Client.Game.Scene.Camera.Bounds.Height);
            if (!_cloudsInitialized)
            {
                InitializeClouds(winsize.X, winsize.Y);
            }

            // Rescale particle count if viewport size changed
            if (!stopping)
            {
                ushort newScaled = CalculateScaledCount(Count, EffectiveType, winsize.X, winsize.Y);
                if (newScaled != ScaledCount)
                {
                    ScaledCount = newScaled;
                    CurrentCount = newScaled;
                }
            }

            uint passed = Time.Ticks - _lastTick;
            if (passed > 7000)
            {
                _lastTick = Time.Ticks;
                passed = 25;
            }
            float dt = Math.Clamp(passed / SIMULATION_TIME, 0.1f, 3.5f);

            // Camera-space world compensation when player walks
            float camShiftX = 0f;
            float camShiftY = 0f;
            if (_world.Player != null)
            {
                int px = _world.Player.X;
                int py = _world.Player.Y;
                if (_hasLastPlayerPos)
                {
                    int dx = px - _lastPlayerWorldX;
                    int dy = py - _lastPlayerWorldY;
                    if (dx != 0 || dy != 0 && Math.Abs(dx) <= 8 && Math.Abs(dy) <= 8)
                    {
                        // Isometric tile delta to screen pixel delta:
                        // screenX = (dx - dy) * 22, screenY = (dx + dy) * 22
                        camShiftX = -(dx - dy) * 22f;
                        camShiftY = -(dx + dy) * 22f;
                    }
                }
                _lastPlayerWorldX = px;
                _lastPlayerWorldY = py;
                _hasLastPlayerPos = true;
            }

            UpdateWindAndAtmospherics(dt, stopping);

            // 1. Draw Ground Impacts (splashes, ripples, bouncing ice, sizzle puffs, settled snow)
            DrawImpacts(batcher, x, y, camShiftX, camShiftY, dt, masterAlpha, layerDepth);

            // 2. Update & Draw Active Weather Particles
            DrawParticles(batcher, x, y, winsize, camShiftX, camShiftY, dt, masterAlpha, layerDepth);

            // 3. Draw Rolling Atmospheric Cloud / Mist / Miasma / Dust Puffs
            DrawAtmosphericClouds(batcher, x, y, winsize, camShiftX, camShiftY, dt, masterAlpha, layerDepth);

            // 4. Draw Lightning Sky Bolts & Multi-Pulse Screen Flash
            DrawLightningEffects(batcher, x, y, winsize, masterAlpha, layerDepth);

            _lastTick = Time.Ticks;
        }

        private void UpdateWindAndAtmospherics(float dt, bool stopping)
        {
            if (_windTimer < Time.Ticks)
            {
                _windTimer = Time.Ticks + (uint)(RandomHelper.GetValue(9, 16) * 1000);

                int maxWind = EffectiveType switch
                {
                    WeatherType.WT_STORM_APPROACH => 6,
                    WeatherType.WT_SANDSTORM => 8,
                    WeatherType.WT_HELLSTORM => 5,
                    WeatherType.WT_ICE_DROP => 5,
                    WeatherType.WT_LIGHT_RAIN => 2,
                    _ => 4
                };

                sbyte nextWind = (sbyte)RandomHelper.GetValue(1, maxWind + 1);
                if (RandomHelper.RandomBool())
                {
                    nextWind *= -1;
                }

                Wind = nextWind;
                _targetWind = nextWind;
            }

            _currentWind = MathHelper.Lerp(_currentWind, _targetWind, 0.025f * dt);

            if (stopping)
            {
                return;
            }

            // Trigger delayed thunder from distant lightning
            if (_pendingThunderTick != 0 && Time.Ticks >= _pendingThunderTick)
            {
                _pendingThunderTick = 0;
                if (EffectiveType == WeatherType.WT_HELLSTORM)
                {
                    PlayHellThunder();
                }
                else
                {
                    PlayThunder();
                }
            }

            // Automatic periodic lightning during storm modes
            if (_nextLightningTick != 0 && Time.Ticks >= _nextLightningTick)
            {
                bool closeStrike = RandomHelper.GetValue(0, 100) < 42;
                if (closeStrike)
                {
                    TriggerLightning(RandomHelper.GetValue(75, 96) * 0.01f, -1, true);
                    if (EffectiveType == WeatherType.WT_HELLSTORM)
                    {
                        PlayHellThunder();
                    }
                    else
                    {
                        PlayThunder();
                    }
                }
                else
                {
                    // Sheet lightning followed by delayed distant rumble
                    TriggerLightning(RandomHelper.GetValue(32, 55) * 0.01f, -1, false);
                    _pendingThunderTick = Time.Ticks + (uint)RandomHelper.GetValue(450, 1100);
                }

                int minInterval = EffectiveType == WeatherType.WT_STORM_APPROACH || EffectiveType == WeatherType.WT_HELLSTORM ? 4500 : 9000;
                int maxInterval = EffectiveType == WeatherType.WT_STORM_APPROACH || EffectiveType == WeatherType.WT_HELLSTORM ? 11500 : 20000;
                _nextLightningTick = Time.Ticks + (uint)RandomHelper.GetValue(minInterval, maxInterval);
            }

            // Periodic ambient weather sounds
            if (_nextAmbientSfxTick != 0 && Time.Ticks >= _nextAmbientSfxTick)
            {
                switch (EffectiveType)
                {
                    case WeatherType.WT_LIGHT_RAIN:
                    case WeatherType.WT_RAIN:
                    case WeatherType.WT_ACID_RAIN:
                    case WeatherType.WT_BLOOD_RAIN:
                        PlayRainAmbience();
                        break;
                    case WeatherType.WT_SNOW:
                    case WeatherType.WT_ICE_DROP:
                    case WeatherType.WT_SANDSTORM:
                    case WeatherType.WT_STORM_BREWING:
                        PlayWind();
                        break;
                    case WeatherType.WT_ASH_EMBER:
                    case WeatherType.WT_HELLSTORM:
                        PlayFireAmbience();
                        break;
                    case WeatherType.WT_SOUL_MIST:
                        PlaySpiritAmbience();
                        break;
                    case WeatherType.WT_ARCANE_DUST:
                        PlayArcaneAmbience();
                        break;
                    case WeatherType.WT_SWAMP:
                        PlaySwampAmbience();
                        break;
                }
                _nextAmbientSfxTick = Time.Ticks + (uint)RandomHelper.GetValue(9000, 17000);
            }
        }

        private void DrawParticles(UltimaBatcher2D batcher, int x, int y, Point winsize, float camShiftX, float camShiftY, float dt, float masterAlpha, float layerDepth)
        {
            if (CurrentCount == 0)
            {
                return;
            }

            int padX = 120;
            int padY = 100;
            bool usesAdditivePass = EffectiveType == WeatherType.WT_ASH_EMBER
                                 || EffectiveType == WeatherType.WT_HELLSTORM
                                 || EffectiveType == WeatherType.WT_TOXIC_SPORES
                                 || EffectiveType == WeatherType.WT_SOUL_MIST
                                 || EffectiveType == WeatherType.WT_ARCANE_DUST
                                 || EffectiveType == WeatherType.WT_SWAMP;

            for (int i = 0; i < CurrentCount; i++)
            {
                ref WeatherEffect effect = ref _effects[i];

                effect.X += camShiftX * effect.ScaleRatio;
                effect.Y += camShiftY * effect.ScaleRatio;
                effect.TargetLifeY += camShiftY * effect.ScaleRatio;
                effect.Age += dt;

                bool isRising = IsRisingParticle(EffectiveType, effect.Variant);
                bool isFloating = IsFloatingParticle(EffectiveType);

                // Check ground impact or lifetime completion
                bool reachedGround = !isRising && !isFloating && EffectiveType != WeatherType.WT_SANDSTORM && effect.Y >= effect.TargetLifeY;
                bool reachedCeiling = isRising && (effect.Y <= effect.TargetLifeY || effect.Age >= effect.MaxAge);
                bool expiredFloat = (isFloating || EffectiveType == WeatherType.WT_SANDSTORM) && effect.Age >= effect.MaxAge;
                bool outOfBounds = effect.X < x - padX || effect.X > x + winsize.X + padX || effect.Y < y - padY || effect.Y > y + winsize.Y + padY;

                if (reachedGround)
                {
                    if (effect.X >= x && effect.X <= x + winsize.X && effect.Y >= y && effect.Y <= y + winsize.Y && (i % 2 == 0))
                    {
                        SpawnImpact(effect.X, effect.Y, EffectiveType, effect.Variant);
                    }
                    InitializeParticle(ref effect, i, x, y, winsize.X, winsize.Y, false);
                }
                else if (reachedCeiling)
                {
                    if (EffectiveType == WeatherType.WT_ASH_EMBER || EffectiveType == WeatherType.WT_HELLSTORM)
                    {
                        SpawnImpact(effect.X, effect.Y, EffectiveType, effect.Variant);
                    }
                    InitializeParticle(ref effect, i, x, y, winsize.X, winsize.Y, false);
                }
                else if (expiredFloat || outOfBounds)
                {
                    if (expiredFloat && EffectiveType == WeatherType.WT_TOXIC_SPORES && (i % 4 == 0))
                    {
                        SpawnImpact(effect.X, effect.Y, EffectiveType, effect.Variant);
                    }
                    InitializeParticle(ref effect, i, x, y, winsize.X, winsize.Y, expiredFloat);
                }

                float scale = effect.ScaleRatio;
                float osc = MathF.Sin(Time.Ticks * 0.0028f + effect.Phase);
                float fastOsc = MathF.Sin(Time.Ticks * 0.0075f + effect.Phase * 2.3f);

                // Compute velocity per weather archetype
                switch (EffectiveType)
                {
                    case WeatherType.WT_LIGHT_RAIN:
                        effect.SpeedX = (-1.6f + _currentWind * 0.65f) * scale;
                        effect.SpeedY = 6.2f * scale;
                        break;

                    case WeatherType.WT_RAIN:
                        effect.SpeedX = (-2.8f + _currentWind * 0.95f) * scale;
                        effect.SpeedY = 8.8f * scale;
                        break;

                    case WeatherType.WT_STORM_APPROACH:
                        effect.SpeedX = (-4.2f + _currentWind * 1.45f + osc * 0.6f) * scale;
                        effect.SpeedY = 11.8f * scale;
                        break;

                    case WeatherType.WT_ICE_DROP:
                        effect.SpeedX = (-2.2f + _currentWind * 1.15f) * scale;
                        effect.SpeedY = (effect.Variant < 6 ? 12.2f : 9.8f) * scale;
                        break;

                    case WeatherType.WT_SNOW:
                        effect.SpeedX = (_currentWind * 0.75f + osc * 1.25f) * scale;
                        effect.SpeedY = (1.35f + MathF.Abs(osc) * 0.35f) * scale;
                        break;

                    case WeatherType.WT_DENSE_FOG:
                    case WeatherType.WT_STORM_BREWING:
                        effect.SpeedX = (_currentWind * 0.55f + osc * 0.4f) * scale;
                        effect.SpeedY = 0.25f * fastOsc;
                        break;

                    case WeatherType.WT_ASH_EMBER:
                        if (isRising)
                        {
                            // Rising glowing lava embers
                            effect.SpeedX = (_currentWind * 0.5f + fastOsc * 1.6f) * scale;
                            effect.SpeedY = -(1.8f + (effect.Variant - 4) * 0.45f) * scale;
                        }
                        else
                        {
                            // Falling volcanic soot/ash
                            effect.SpeedX = (_currentWind * 0.65f + osc * 1.1f) * scale;
                            effect.SpeedY = 1.45f * scale;
                        }
                        break;

                    case WeatherType.WT_HELLSTORM:
                        if (isRising)
                        {
                            effect.SpeedX = (_currentWind * 0.8f + fastOsc * 2.1f) * scale;
                            effect.SpeedY = -2.8f * scale;
                        }
                        else
                        {
                            effect.SpeedX = (-3.2f + _currentWind * 1.25f) * scale;
                            effect.SpeedY = 10.6f * scale;
                        }
                        break;

                    case WeatherType.WT_TOXIC_SPORES:
                        effect.SpeedX = (_currentWind * 0.45f + osc * 1.15f) * scale;
                        effect.SpeedY = (0.25f + fastOsc * 0.85f) * scale;
                        break;

                    case WeatherType.WT_ACID_RAIN:
                        effect.SpeedX = (-2.4f + _currentWind * 0.9f) * scale;
                        effect.SpeedY = 8.4f * scale;
                        break;

                    case WeatherType.WT_SANDSTORM:
                    {
                        float galeDir = _currentWind >= 0f ? 1f : -1f;
                        float galeStrength = Math.Max(3.5f, MathF.Abs(_currentWind));
                        effect.SpeedX = galeDir * (8.5f + galeStrength * 1.4f) * scale;
                        effect.SpeedY = (1.6f + fastOsc * 1.4f) * scale;
                        break;
                    }

                    case WeatherType.WT_BLOOD_RAIN:
                        effect.SpeedX = (-2.0f + _currentWind * 0.8f) * scale;
                        effect.SpeedY = 8.2f * scale;
                        break;

                    case WeatherType.WT_SOUL_MIST:
                        effect.SpeedX = (_currentWind * 0.35f + osc * 1.45f) * scale;
                        effect.SpeedY = -(1.05f + MathF.Abs(fastOsc) * 0.55f) * scale;
                        break;

                    case WeatherType.WT_ARCANE_DUST:
                        effect.SpeedX = (_currentWind * 0.3f + osc * 0.95f) * scale;
                        effect.SpeedY = (0.35f + fastOsc * 0.65f) * scale;
                        break;

                    case WeatherType.WT_SWAMP:
                        if (isRising)
                        {
                            // Rising marsh gas bubbles
                            effect.SpeedX = (_currentWind * 0.3f + osc * 0.85f) * scale;
                            effect.SpeedY = -(0.9f + effect.Variant * 0.35f) * scale;
                        }
                        else if (effect.Variant < 6)
                        {
                            // Swamp gnats / midges jittering
                            effect.SpeedX = (_currentWind * 0.35f + MathF.Cos(Time.Ticks * 0.012f + effect.Phase * 3.5f) * 2.8f) * scale;
                            effect.SpeedY = MathF.Sin(Time.Ticks * 0.015f + effect.Phase * 2.5f) * 2.2f * scale;
                        }
                        else
                        {
                            // Bioluminescent hovering fireflies
                            effect.SpeedX = (_currentWind * 0.25f + osc * 1.4f) * scale;
                            effect.SpeedY = (fastOsc * 0.85f - 0.2f) * scale;
                        }
                        break;
                }

                float dx = effect.SpeedX * dt;
                float dy = effect.SpeedY * dt;
                effect.X += dx;
                effect.Y += dy;

                RenderParticle(batcher, ref effect, x, y, osc, fastOsc, masterAlpha, layerDepth);
            }

            if (usesAdditivePass)
            {
                batcher.SetBlendState(null);
            }
        }

        private void RenderParticle(UltimaBatcher2D batcher, ref WeatherEffect effect, int viewX, int viewY, float osc, float fastOsc, float masterAlpha, float layerDepth)
        {
            float scale = effect.ScaleRatio;
            float depthAlpha = MathHelper.Clamp(0.50f + (scale - 0.45f) * 0.55f, 0.45f, 1.0f) * masterAlpha;
            Vector2 pos = new Vector2(viewX + effect.X, viewY + effect.Y);

            switch (EffectiveType)
            {
                case WeatherType.WT_LIGHT_RAIN:
                case WeatherType.WT_RAIN:
                case WeatherType.WT_STORM_APPROACH:
                {
                    int col = EffectiveType == WeatherType.WT_LIGHT_RAIN
                        ? COL_RAIN_LIGHT
                        : (scale > 0.95f ? COL_RAIN_LIGHT : COL_RAIN_SLATE);

                    float lengthMult = EffectiveType == WeatherType.WT_LIGHT_RAIN ? 1.85f : (EffectiveType == WeatherType.WT_STORM_APPROACH ? 2.85f : 2.35f);
                    Vector2 tail = new Vector2(pos.X - effect.SpeedX * lengthMult, pos.Y - effect.SpeedY * lengthMult);
                    float thickness = EffectiveType == WeatherType.WT_LIGHT_RAIN ? 1.8f : MathHelper.Lerp(1.8f, 3.2f, (scale - 0.45f));
                    float alpha = EffectiveType == WeatherType.WT_LIGHT_RAIN ? depthAlpha * 0.78f : depthAlpha * 0.94f;

                    DrawAtlasStreak(batcher, col, tail, pos, thickness, alpha, layerDepth);
                    break;
                }

                case WeatherType.WT_ICE_DROP:
                {
                    if (effect.Variant < 6)
                    {
                        // Sharp crystalline ice needle
                        Vector2 tail = new Vector2(pos.X - effect.SpeedX * 2.4f, pos.Y - effect.SpeedY * 2.4f);
                        DrawAtlasStreak(batcher, COL_ICE_CYAN, tail, pos, 2.4f * scale, depthAlpha * 0.95f, layerDepth);
                    }
                    else
                    {
                        // Solid diamond hailstone
                        float size = Math.Clamp(4.5f * scale, 3.0f, 7.2f);
                        DrawAtlasSprite(batcher, COL_WHITE, SHAPE_STAR, pos, size, size, depthAlpha * 0.98f, layerDepth);
                    }
                    break;
                }

                case WeatherType.WT_SNOW:
                {
                    int col = (effect.Variant & 1) == 0 ? COL_WHITE : COL_ICE_CYAN;
                    int shape = effect.Variant >= 7 ? SHAPE_STAR : SHAPE_ORB;
                    float size = Math.Clamp(4.6f * scale + (effect.Variant % 3) * 0.9f, 2.8f, 8.2f);
                    DrawAtlasSprite(batcher, col, shape, pos, size, size, depthAlpha * 0.96f, layerDepth);
                    break;
                }

                case WeatherType.WT_DENSE_FOG:
                case WeatherType.WT_STORM_BREWING:
                {
                    float lifeRatio = Math.Clamp(effect.Age / Math.Max(1f, effect.MaxAge), 0f, 1f);
                    float env = MathF.Sin(lifeRatio * MathF.PI);
                    float size = 10f * scale;
                    DrawAtlasSprite(batcher, COL_ICE_CYAN, SHAPE_ORB, pos, size, size * 0.6f, depthAlpha * 0.22f * env, layerDepth);
                    break;
                }

                case WeatherType.WT_ASH_EMBER:
                {
                    if (effect.Variant >= 5)
                    {
                        // Rising glowing ember (soft outer orange halo + hot gold core)
                        float lifeRatio = Math.Clamp(effect.Age / Math.Max(1f, effect.MaxAge), 0f, 1f);
                        float pulse = (0.70f + 0.30f * fastOsc) * MathF.Sin(lifeRatio * MathF.PI);
                        float emberSize = Math.Clamp(4.8f * scale, 3.0f, 7.5f);
                        DrawAtlasSprite(batcher, COL_EMBER_ORANGE, SHAPE_ORB, pos, emberSize * 1.7f, emberSize * 1.7f, depthAlpha * 0.65f * pulse, layerDepth);
                        DrawAtlasSprite(batcher, COL_GOLD_CORE, SHAPE_ORB, pos, emberSize * 0.85f, emberSize * 0.85f, depthAlpha * 0.98f * pulse, layerDepth);
                    }
                    else
                    {
                        // Drifting charcoal volcanic ash flake
                        float ashSize = Math.Clamp(3.6f * scale, 2.2f, 5.5f);
                        DrawAtlasSprite(batcher, COL_ASH_GREY, SHAPE_ORB, pos, ashSize, ashSize * 0.8f, depthAlpha * 0.78f, layerDepth);
                    }
                    break;
                }

                case WeatherType.WT_HELLSTORM:
                {
                    if (effect.Variant >= 7)
                    {
                        float pulse = 0.75f + 0.25f * fastOsc;
                        float size = 4.5f * scale;
                        DrawAtlasSprite(batcher, COL_EMBER_ORANGE, SHAPE_ORB, pos, size * 1.6f, size * 1.6f, depthAlpha * 0.75f * pulse, layerDepth);
                        DrawAtlasSprite(batcher, COL_GOLD_CORE, SHAPE_STAR, pos, size, size, depthAlpha * 0.95f * pulse, layerDepth);
                    }
                    else
                    {
                        Vector2 tail = new Vector2(pos.X - effect.SpeedX * 2.2f, pos.Y - effect.SpeedY * 2.2f);
                        DrawAtlasStreak(batcher, COL_HELL_CRIMSON, tail, pos, 2.6f * scale, depthAlpha * 0.75f, layerDepth);
                        DrawAtlasStreak(batcher, COL_EMBER_ORANGE, Vector2.Lerp(tail, pos, 0.35f), pos, 1.5f * scale, depthAlpha * 0.95f, layerDepth);
                    }
                    break;
                }

                case WeatherType.WT_TOXIC_SPORES:
                {
                    float lifeRatio = Math.Clamp(effect.Age / Math.Max(1f, effect.MaxAge), 0f, 1f);
                    float pulse = (0.65f + 0.35f * osc) * MathF.Sin(lifeRatio * MathF.PI);
                    float size = Math.Clamp(4.6f * scale, 3.0f, 7.8f);
                    int col = (effect.Variant & 1) == 0 ? COL_SPORE_NEON : COL_ACID_GREEN;
                    DrawAtlasSprite(batcher, COL_ACID_GREEN, SHAPE_ORB, pos, size * 1.7f, size * 1.7f, depthAlpha * 0.45f * pulse, layerDepth);
                    DrawAtlasSprite(batcher, col, SHAPE_ORB, pos, size * 0.9f, size * 0.9f, depthAlpha * 0.92f * pulse, layerDepth);
                    break;
                }

                case WeatherType.WT_ACID_RAIN:
                {
                    Vector2 tail = new Vector2(pos.X - effect.SpeedX * 2.0f, pos.Y - effect.SpeedY * 2.0f);
                    int col = scale > 1.0f ? COL_SPORE_NEON : COL_ACID_GREEN;
                    DrawAtlasStreak(batcher, col, tail, pos, 1.7f * scale, depthAlpha * 0.82f, layerDepth);
                    break;
                }

                case WeatherType.WT_SANDSTORM:
                {
                    if (effect.Variant < 6)
                    {
                        Vector2 tail = new Vector2(pos.X - effect.SpeedX * 1.6f, pos.Y - effect.SpeedY * 1.6f);
                        DrawAtlasStreak(batcher, COL_SAND_OCHRE, tail, pos, 1.6f * scale, depthAlpha * 0.65f, layerDepth);
                    }
                    else
                    {
                        float size = 3.2f * scale;
                        DrawAtlasSprite(batcher, COL_SAND_OCHRE, SHAPE_ORB, pos, size, size, depthAlpha * 0.75f, layerDepth);
                    }
                    break;
                }

                case WeatherType.WT_BLOOD_RAIN:
                {
                    Vector2 tail = new Vector2(pos.X - effect.SpeedX * 2.0f, pos.Y - effect.SpeedY * 2.0f);
                    int col = scale > 1.05f ? COL_BLOOD_BRIGHT : COL_BLOOD_DARK;
                    DrawAtlasStreak(batcher, col, tail, pos, 1.85f * scale, depthAlpha * 0.88f, layerDepth);
                    break;
                }

                case WeatherType.WT_SOUL_MIST:
                {
                    float lifeRatio = Math.Clamp(effect.Age / Math.Max(1f, effect.MaxAge), 0f, 1f);
                    float env = MathF.Sin(lifeRatio * MathF.PI);
                    float wispSize = Math.Clamp(6.5f * scale, 4.0f, 11.0f);
                    Vector2 trailPos = new Vector2(pos.X - effect.SpeedX * 2.8f, pos.Y - effect.SpeedY * 2.8f);
                    DrawAtlasSprite(batcher, COL_SOUL_CYAN, SHAPE_ORB, trailPos, wispSize * 0.7f, wispSize * 1.2f, depthAlpha * 0.35f * env, layerDepth);
                    DrawAtlasSprite(batcher, COL_SOUL_CYAN, SHAPE_ORB, pos, wispSize * 1.3f, wispSize * 1.6f, depthAlpha * 0.65f * env, layerDepth);
                    DrawAtlasSprite(batcher, COL_ICE_CYAN, SHAPE_ORB, pos, wispSize * 0.6f, wispSize * 0.8f, depthAlpha * 0.90f * env, layerDepth);
                    break;
                }

                case WeatherType.WT_ARCANE_DUST:
                {
                    float lifeRatio = Math.Clamp(effect.Age / Math.Max(1f, effect.MaxAge), 0f, 1f);
                    float twinkle = (0.55f + 0.45f * fastOsc) * MathF.Sin(lifeRatio * MathF.PI);
                    int col = (effect.Variant % 3) switch
                    {
                        0 => COL_ARCANE_VIOLET,
                        1 => COL_SOUL_CYAN,
                        _ => COL_GOLD_CORE
                    };
                    float starSize = Math.Clamp(5.2f * scale * (0.8f + 0.35f * fastOsc), 3.0f, 8.5f);
                    DrawAtlasSprite(batcher, col, SHAPE_ORB, pos, starSize * 1.5f, starSize * 1.5f, depthAlpha * 0.45f * twinkle, layerDepth);
                    DrawAtlasSprite(batcher, COL_WHITE, SHAPE_STAR, pos, starSize * 0.9f, starSize * 0.9f, depthAlpha * 0.95f * twinkle, layerDepth);
                    break;
                }

                case WeatherType.WT_SWAMP:
                {
                    if (effect.Variant < 3)
                    {
                        // Translucent rising marsh gas globule
                        float size = Math.Clamp(5.2f * scale, 3.5f, 8.5f);
                        DrawAtlasSprite(batcher, COL_ACID_GREEN, SHAPE_ORB, pos, size * 1.4f, size * 1.4f, depthAlpha * 0.40f, layerDepth);
                        DrawAtlasSprite(batcher, COL_SOUL_CYAN, SHAPE_ORB, pos, size * 0.8f, size * 0.8f, depthAlpha * 0.75f, layerDepth);
                    }
                    else if (effect.Variant < 6)
                    {
                        // Darting swamp gnat / midge speck
                        float size = Math.Clamp(2.0f * scale, 1.4f, 3.2f);
                        DrawAtlasSprite(batcher, COL_SAND_OCHRE, SHAPE_ORB, pos, size, size, depthAlpha * 0.85f, layerDepth);
                    }
                    else
                    {
                        // Glowing blinking swamp firefly (intermittent lantern pulse)
                        float rawSin = MathF.Sin(Time.Ticks * 0.0045f + effect.Phase * 4.2f);
                        float blink = MathF.Pow(Math.Max(0f, rawSin), 2.5f);
                        float flySize = Math.Clamp(4.2f * scale, 2.8f, 6.8f);
                        DrawAtlasSprite(batcher, COL_SPORE_NEON, SHAPE_ORB, pos, flySize * 1.8f, flySize * 1.8f, depthAlpha * 0.55f * blink, layerDepth);
                        DrawAtlasSprite(batcher, COL_GOLD_CORE, SHAPE_ORB, pos, flySize, flySize, depthAlpha * 0.95f * blink, layerDepth);
                    }
                    break;
                }
            }
        }

        private void DrawImpacts(UltimaBatcher2D batcher, int viewX, int viewY, float camShiftX, float camShiftY, float dt, float masterAlpha, float layerDepth)
        {
            uint now = Time.Ticks;

            for (int i = 0; i < IMPACT_POOL_SIZE; i++)
            {
                ref WeatherImpact imp = ref _impacts[i];
                if (!imp.Active)
                {
                    continue;
                }

                uint elapsed = now - imp.StartTick;
                if (elapsed >= imp.Duration)
                {
                    imp.Active = false;
                    continue;
                }

                imp.X += camShiftX;
                imp.Y += camShiftY;

                float t = elapsed / (float)Math.Max(1u, imp.Duration);
                float fade = (1.0f - t) * masterAlpha;
                Vector2 pos = new Vector2(viewX + imp.X, viewY + imp.Y);

                switch (imp.Type)
                {
                    case ImpactType.RippleRing:
                    {
                        float w = MathHelper.Lerp(3f, 10f, t) * imp.Scale;
                        float h = w * 0.5f;
                        DrawAtlasSprite(batcher, imp.ColorCol, SHAPE_RING, pos, w, h, fade * 0.55f, layerDepth);
                        break;
                    }

                    case ImpactType.RainSplash:
                    case ImpactType.BloodSplash:
                    {
                        float w = MathHelper.Lerp(4f, 14f, t) * imp.Scale;
                        float h = w * 0.5f;
                        DrawAtlasSprite(batcher, imp.ColorCol, SHAPE_RING, pos, w, h, fade * 0.75f, layerDepth);

                        // Crown splash droplets during first half of impact
                        if (t < 0.65f)
                        {
                            float rise = MathF.Sin(t / 0.65f * MathF.PI) * 4.5f;
                            DrawAtlasSprite(batcher, imp.ColorCol, SHAPE_ORB, new Vector2(pos.X - w * 0.3f, pos.Y - rise), 2.2f, 2.2f, fade * 0.8f, layerDepth);
                            DrawAtlasSprite(batcher, imp.ColorCol, SHAPE_ORB, new Vector2(pos.X + w * 0.3f, pos.Y - rise), 2.2f, 2.2f, fade * 0.8f, layerDepth);
                        }
                        break;
                    }

                    case ImpactType.IceBounce:
                    {
                        imp.X += imp.VelX * dt;
                        imp.Y += imp.VelY * dt;
                        imp.VelY += 0.32f * dt; // Gravity on bouncing ice pellet
                        float size = MathHelper.Lerp(4.2f, 2.0f, t);
                        DrawAtlasSprite(batcher, COL_WHITE, SHAPE_STAR, new Vector2(viewX + imp.X, viewY + imp.Y), size, size, fade * 0.95f, layerDepth);
                        break;
                    }

                    case ImpactType.SettleFlake:
                    case ImpactType.SettleAsh:
                    {
                        float size = imp.Type == ImpactType.SettleFlake ? 3.2f : 2.8f;
                        DrawAtlasSprite(batcher, imp.ColorCol, SHAPE_ORB, pos, size, size * 0.65f, fade * 0.70f, layerDepth);
                        break;
                    }

                    case ImpactType.EmberPop:
                    {
                        float spread = t * 6.5f;
                        DrawAtlasSprite(batcher, COL_EMBER_ORANGE, SHAPE_ORB, new Vector2(pos.X - spread, pos.Y - spread * 0.8f), 2.8f, 2.8f, fade * 0.9f, layerDepth);
                        DrawAtlasSprite(batcher, COL_GOLD_CORE, SHAPE_STAR, new Vector2(pos.X + spread, pos.Y - spread * 0.8f), 2.5f, 2.5f, fade * 0.9f, layerDepth);
                        break;
                    }

                    case ImpactType.LavaSizzle:
                    case ImpactType.AcidSizzle:
                    {
                        float ringW = MathHelper.Lerp(4f, 12f, t);
                        DrawAtlasSprite(batcher, imp.ColorCol, SHAPE_RING, pos, ringW, ringW * 0.5f, fade * 0.8f, layerDepth);

                        // Rising vapor/smoke puff
                        Vector2 smokePos = new Vector2(pos.X + imp.VelX * elapsed * 0.04f, pos.Y + imp.VelY * elapsed * 0.05f);
                        int smokeCol = imp.Type == ImpactType.LavaSizzle ? COL_ASH_GREY : COL_ACID_GREEN;
                        float smokeSize = MathHelper.Lerp(4f, 9f, t);
                        DrawAtlasSprite(batcher, smokeCol, SHAPE_ORB, smokePos, smokeSize, smokeSize, fade * 0.55f, layerDepth);
                        break;
                    }

                    case ImpactType.PoisonBubble:
                    {
                        float bubbleSize = t < 0.8f
                            ? MathHelper.Lerp(2.5f, 8.0f, t / 0.8f)
                            : 10.0f;
                        DrawAtlasSprite(batcher, COL_SPORE_NEON, SHAPE_RING, pos, bubbleSize, bubbleSize * 0.8f, fade * 0.85f, layerDepth);
                        break;
                    }

                    case ImpactType.SwampBubble:
                    {
                        float bubbleSize = t < 0.72f
                            ? MathHelper.Lerp(3f, 9.5f, t / 0.72f)
                            : 11.5f;
                        DrawAtlasSprite(batcher, imp.ColorCol, SHAPE_RING, pos, bubbleSize, bubbleSize * 0.55f, fade * 0.85f, layerDepth);
                        DrawAtlasSprite(batcher, COL_SAND_OCHRE, SHAPE_RING, pos, bubbleSize * 0.65f, bubbleSize * 0.35f, fade * 0.65f, layerDepth);
                        if (t >= 0.72f)
                        {
                            float wispRise = (t - 0.72f) * 18f;
                            DrawAtlasSprite(batcher, COL_SPORE_NEON, SHAPE_ORB, new Vector2(pos.X, pos.Y - wispRise), 3.2f, 3.2f, fade * 0.60f, layerDepth);
                        }
                        break;
                    }
                }
            }
        }

        private void DrawAtmosphericClouds(UltimaBatcher2D batcher, int viewX, int viewY, Point winsize, float camShiftX, float camShiftY, float dt, float masterAlpha, float layerDepth)
        {
            GetCloudConfiguration(EffectiveType, out int patchIndex, out float baseAlpha);
            if (baseAlpha <= 0.001f)
            {
                return;
            }

            // Patch rectangle inside _atlas (8 patches of 64x64 at Y = 128..255)
            int patchX = (patchIndex % 4) * 64;
            int patchY = 128 + (patchIndex / 4) * 64;
            Rectangle srcRect = new Rectangle(patchX + 1, patchY + 1, 62, 62);

            int margin = 380;
            float windSpeed = (_currentWind == 0f ? 0.65f : _currentWind) * 1.15f;

            for (int i = 0; i < CLOUD_POOL_SIZE; i++)
            {
                ref WeatherCloud c = ref _clouds[i];
                c.X += (windSpeed * c.SpeedFactor * dt) + camShiftX * 0.5f;
                c.Y += (0.22f * c.SpeedFactor * dt) + camShiftY * 0.5f;

                if (c.X < -margin - c.Width)
                {
                    c.X = winsize.X + margin;
                    c.Y = RandomHelper.GetValue(-margin / 2, winsize.Y + margin / 2);
                }
                else if (c.X > winsize.X + margin)
                {
                    c.X = -margin - c.Width;
                    c.Y = RandomHelper.GetValue(-margin / 2, winsize.Y + margin / 2);
                }

                if (c.Y < -margin)
                {
                    c.Y = winsize.Y + margin / 2;
                }
                else if (c.Y > winsize.Y + margin)
                {
                    c.Y = -margin / 2;
                }

                float breathe = 0.85f + 0.15f * MathF.Sin(Time.Ticks * 0.0012f + c.Phase);
                float alpha = Math.Clamp(baseAlpha * c.AlphaBase * breathe * masterAlpha, 0f, 0.85f);
                if (alpha <= 0.005f)
                {
                    continue;
                }

                Vector2 pos = new Vector2(viewX + c.X, viewY + c.Y);
                Vector2 scale = new Vector2(c.Width / 62f, c.Height / 62f);
                batcher.Draw(_atlas, pos, srcRect, new Vector3(0, 0, alpha), 0f, Vector2.Zero, scale, SpriteEffects.None, layerDepth);
            }
        }

        private static void GetCloudConfiguration(WeatherType mode, out int patchIndex, out float baseAlpha)
        {
            switch (mode)
            {
                case WeatherType.WT_LIGHT_RAIN:
                    patchIndex = 0;
                    baseAlpha = 0.08f;
                    break;
                case WeatherType.WT_RAIN:
                    patchIndex = 0;
                    baseAlpha = 0.13f;
                    break;
                case WeatherType.WT_STORM_APPROACH:
                    patchIndex = 0;
                    baseAlpha = 0.22f;
                    break;
                case WeatherType.WT_STORM_BREWING:
                    patchIndex = 0;
                    baseAlpha = 0.20f;
                    break;
                case WeatherType.WT_ICE_DROP:
                    patchIndex = 1;
                    baseAlpha = 0.15f;
                    break;
                case WeatherType.WT_SNOW:
                    patchIndex = 1;
                    baseAlpha = 0.14f;
                    break;
                case WeatherType.WT_DENSE_FOG:
                    patchIndex = 1;
                    baseAlpha = 0.36f;
                    break;
                case WeatherType.WT_ASH_EMBER:
                    patchIndex = 2;
                    baseAlpha = 0.16f;
                    break;
                case WeatherType.WT_HELLSTORM:
                    patchIndex = 2;
                    baseAlpha = 0.25f;
                    break;
                case WeatherType.WT_TOXIC_SPORES:
                    patchIndex = 3;
                    baseAlpha = 0.24f;
                    break;
                case WeatherType.WT_ACID_RAIN:
                    patchIndex = 3;
                    baseAlpha = 0.18f;
                    break;
                case WeatherType.WT_SANDSTORM:
                    patchIndex = 4;
                    baseAlpha = 0.32f;
                    break;
                case WeatherType.WT_BLOOD_RAIN:
                    patchIndex = 5;
                    baseAlpha = 0.20f;
                    break;
                case WeatherType.WT_SOUL_MIST:
                    patchIndex = 6;
                    baseAlpha = 0.24f;
                    break;
                case WeatherType.WT_ARCANE_DUST:
                    patchIndex = 7;
                    baseAlpha = 0.11f;
                    break;
                case WeatherType.WT_SWAMP:
                    patchIndex = 3; // Murky emerald/olive bayou mist
                    baseAlpha = 0.26f;
                    break;
                default:
                    patchIndex = 0;
                    baseAlpha = 0f;
                    break;
            }
        }

        private void DrawLightningEffects(UltimaBatcher2D batcher, int viewX, int viewY, Point winsize, float masterAlpha, float layerDepth)
        {
            if (_lightningDuration == 0)
            {
                return;
            }

            uint elapsed = Time.Ticks - _lightningStartTick;
            if (elapsed >= _lightningDuration)
            {
                _lightningDuration = 0;
                _boltSegmentCount = 0;
                return;
            }

            // Realistic double-pulse lightning envelope:
            // Pulse 1: 0.00..0.18 -> spike to 1.0
            // Dip:     0.18..0.32 -> dip to 0.30
            // Pulse 2: 0.32..0.48 -> spike to 0.80
            // Decay:   0.48..1.00 -> smooth exponential decay
            float t = elapsed / (float)_lightningDuration;
            float envelope;
            if (t < 0.18f)
            {
                envelope = t / 0.18f;
            }
            else if (t < 0.32f)
            {
                envelope = MathHelper.Lerp(1.0f, 0.28f, (t - 0.18f) / 0.14f);
            }
            else if (t < 0.48f)
            {
                envelope = MathHelper.Lerp(0.28f, 0.82f, (t - 0.32f) / 0.16f);
            }
            else
            {
                float decayT = (t - 0.48f) / 0.52f;
                envelope = 0.82f * (1.0f - decayT) * (1.0f - decayT);
            }

            float flashAlpha = Math.Clamp(envelope * _lightningPeakIntensity * masterAlpha, 0f, 0.90f);
            if (flashAlpha <= 0.005f)
            {
                return;
            }

            batcher.SetBlendState(BlendState.Additive);

            // 1. Full-screen atmospheric sky flash
            Rectangle solidSrc = new Rectangle(_lightningColorCol * 16 + 4, SHAPE_SOLID * 16 + 4, 8, 8);
            Vector2 screenPos = new Vector2(viewX, viewY);
            Vector2 screenScale = new Vector2(winsize.X / 8f, winsize.Y / 8f);
            batcher.Draw(_atlas, screenPos, solidSrc, new Vector3(0, 0, flashAlpha * 0.42f), 0f, Vector2.Zero, screenScale, SpriteEffects.None, layerDepth);

            // 2. Jagged forked sky lightning bolt (visible during first 65% of strike)
            if (_boltSegmentCount > 0 && t < 0.65f)
            {
                float boltAlpha = Math.Clamp(envelope * masterAlpha, 0f, 1.0f);
                for (int i = 0; i < _boltSegmentCount; i++)
                {
                    ref BoltSegment seg = ref _boltSegments[i];
                    Vector2 s = new Vector2(viewX + seg.Start.X, viewY + seg.Start.Y);
                    Vector2 e = new Vector2(viewX + seg.End.X, viewY + seg.End.Y);

                    // Wide colored outer glow
                    DrawAtlasStreak(batcher, _lightningColorCol, s, e, seg.Thickness * 3.2f, boltAlpha * 0.55f, layerDepth);
                    // Bright white-hot core
                    DrawAtlasStreak(batcher, COL_WHITE, s, e, seg.Thickness, boltAlpha * 0.95f, layerDepth);
                }
            }

            batcher.SetBlendState(null);
        }

        private static void DrawAtlasSprite(UltimaBatcher2D batcher, int colorCol, int shapeRow, Vector2 center, float width, float height, float alpha, float layerDepth)
        {
            if (alpha <= 0.005f)
            {
                return;
            }

            Rectangle src = new Rectangle(colorCol * 16 + 1, shapeRow * 16 + 1, 14, 14);
            Vector2 pos = new Vector2(center.X - width * 0.5f, center.Y - height * 0.5f);
            Vector2 scale = new Vector2(width / 14f, height / 14f);
            batcher.Draw(_atlas, pos, src, new Vector3(0, 0, Math.Clamp(alpha, 0f, 1f)), 0f, Vector2.Zero, scale, SpriteEffects.None, layerDepth);
        }

        private static void DrawAtlasStreak(UltimaBatcher2D batcher, int colorCol, Vector2 start, Vector2 end, float thickness, float alpha, float layerDepth)
        {
            if (alpha <= 0.005f)
            {
                return;
            }

            float radians = ClassicUO.Utility.MathHelper.AngleBetweenVectors(start, end);
            Vector2.Distance(ref start, ref end, out float length);
            if (length < 0.5f)
            {
                return;
            }

            Rectangle src = new Rectangle(colorCol * 16 + 1, SHAPE_STREAK * 16 + 2, 14, 12);
            Vector2 scale = new Vector2(length / 14f, thickness / 12f);
            batcher.Draw(_atlas, start, src, new Vector3(0, 0, Math.Clamp(alpha, 0f, 1f)), radians, Vector2.Zero, scale, SpriteEffects.None, layerDepth);
        }

        private static void EnsureAtlas(GraphicsDevice device)
        {
            if (_atlas != null && !_atlas.IsDisposed)
            {
                return;
            }

            const int W = 256;
            const int H = 256;
            Color[] data = new Color[W * H];

            ReadOnlySpan<Color> palette = stackalloc Color[16]
            {
                new Color(255, 255, 255), // 0: Pure White
                new Color(204, 242, 255), // 1: Frost Ice Cyan
                new Color(172, 206, 242), // 2: Light Rain Silver-Blue
                new Color(110, 156, 214), // 3: Deep Rain Slate-Blue
                new Color(136, 196, 255), // 4: Storm Electric Blue
                new Color(122, 116, 112), // 5: Volcanic Ash Grey
                new Color(255, 98, 20),   // 6: Glowing Ember Orange
                new Color(255, 214, 68),  // 7: Gold Core
                new Color(255, 38, 12),   // 8: Hellfire Crimson
                new Color(124, 255, 44),  // 9: Toxic Spore Neon Green
                new Color(74, 192, 36),   // 10: Acid Chartreuse Green
                new Color(230, 194, 122), // 11: Desert Sand Ochre
                new Color(186, 12, 24),   // 12: Blood Dark Scarlet
                new Color(255, 32, 48),   // 13: Blood Bright Crimson
                new Color(122, 242, 234), // 14: Soul Mist Ectoplasm Cyan
                new Color(204, 116, 255)  // 15: Arcane Violet
            };

            for (int col = 0; col < 16; col++)
            {
                Color baseCol = palette[col];
                int baseX = col * 16;

                for (int py = 0; py < 16; py++)
                {
                    for (int px = 0; px < 16; px++)
                    {
                        float nx = (px - 7.5f) / 6.5f;
                        float ny = (py - 7.5f) / 6.5f;
                        float dist = MathF.Sqrt(nx * nx + ny * ny);

                        // Row 0: Soft Gaussian Orb / Flake
                        float orbAlpha = Math.Clamp(1.0f - dist, 0f, 1f);
                        orbAlpha = orbAlpha * orbAlpha * (3f - 2f * orbAlpha);
                        data[(SHAPE_ORB * 16 + py) * W + (baseX + px)] = Premultiply(baseCol, orbAlpha);

                        // Row 1: Tapered Streak (horizontal gradient from tail px=1 to bright tip px=14)
                        float u = Math.Clamp((px - 1f) / 13f, 0f, 1f);
                        float vDist = MathF.Abs(py - 7.5f) / 5.5f;
                        float streakProfile = Math.Clamp(1.0f - vDist * vDist, 0f, 1f);
                        float streakTail = MathF.Sin(u * MathF.PI * 0.88f);
                        float streakAlpha = Math.Clamp(streakProfile * streakTail, 0f, 1f);
                        data[(SHAPE_STREAK * 16 + py) * W + (baseX + px)] = Premultiply(baseCol, streakAlpha);

                        // Row 2: Splash Ring
                        float ringAlpha = Math.Clamp(1.0f - MathF.Abs(dist - 0.72f) / 0.25f, 0f, 1f);
                        data[(SHAPE_RING * 16 + py) * W + (baseX + px)] = Premultiply(baseCol, ringAlpha * ringAlpha);

                        // Row 3: 4-Point Diamond Star / Crystal
                        float starDist = MathF.Abs(nx) + MathF.Abs(ny);
                        float starCross = MathF.Min(MathF.Abs(nx), MathF.Abs(ny));
                        float starAlpha = Math.Clamp(1.0f - starDist * 0.85f, 0f, 1f) + Math.Clamp(0.45f - starCross * 1.8f, 0f, 0.45f) * Math.Clamp(1.0f - dist, 0f, 1f);
                        data[(SHAPE_STAR * 16 + py) * W + (baseX + px)] = Premultiply(baseCol, Math.Clamp(starAlpha, 0f, 1f));

                        // Row 4: Solid Color Swatch
                        data[(SHAPE_SOLID * 16 + py) * W + (baseX + px)] = Premultiply(baseCol, 1.0f);
                    }
                }
            }

            // Rows Y=128..255: 8 Soft Radial Cloud / Mist / Miasma / Dust Puffs (64x64 each)
            ReadOnlySpan<Color> cloudTints = stackalloc Color[8]
            {
                new Color(74, 86, 104),   // Patch 0: Storm Dark Slate
                new Color(210, 224, 236), // Patch 1: Dense Fog / Snow Mist
                new Color(148, 68, 36),   // Patch 2: Volcanic / Hell Smoke-Amber
                new Color(62, 168, 48),   // Patch 3: Poisoned Lands Emerald Miasma
                new Color(214, 174, 104), // Patch 4: Desert Sandstorm Ochre Dust
                new Color(138, 16, 26),   // Patch 5: Blood Rain Crimson Haze
                new Color(98, 210, 206),  // Patch 6: Soul Mist Ectoplasmic Cyan
                new Color(156, 104, 230)  // Patch 7: Arcane Shimmer Mist
            };

            for (int p = 0; p < 8; p++)
            {
                int ox = (p % 4) * 64;
                int oy = 128 + (p / 4) * 64;
                Color cTint = cloudTints[p];

                for (int y = 0; y < 64; y++)
                {
                    for (int x = 0; x < 64; x++)
                    {
                        float nx = (x - 31.5f) / 29.5f;
                        float ny = (y - 31.5f) / 29.5f;
                        float r = MathF.Sqrt(nx * nx + ny * ny);
                        if (r >= 1.0f)
                        {
                            data[(oy + y) * W + (ox + x)] = Color.Transparent;
                            continue;
                        }

                        // Smooth cosine-squared window to guarantee 0 alpha at border (zero grid seams!)
                        float radialWindow = MathF.Cos(r * MathF.PI * 0.5f);
                        radialWindow *= radialWindow;

                        // Multi-octave procedural cloud turbulence
                        float n1 = ValueNoise(x * 0.12f + p * 7.3f, y * 0.12f + p * 3.1f);
                        float n2 = ValueNoise(x * 0.25f + p * 13.7f, y * 0.25f + p * 5.9f) * 0.5f;
                        float noise = Math.Clamp((n1 + n2) / 1.5f, 0.2f, 1.0f);

                        float cloudAlpha = radialWindow * noise;
                        data[(oy + y) * W + (ox + x)] = Premultiply(cTint, cloudAlpha);
                    }
                }
            }

            _atlas = new Texture2D(device, W, H, false, SurfaceFormat.Color);
            _atlas.SetData(data);
        }

        private static float ValueNoise(float x, float y)
        {
            int xi = (int)MathF.Floor(x);
            int yi = (int)MathF.Floor(y);
            float xf = x - xi;
            float yf = y - yi;

            float u = xf * xf * (3f - 2f * xf);
            float v = yf * yf * (3f - 2f * yf);

            float a = Hash2D(xi, yi);
            float b = Hash2D(xi + 1, yi);
            float c = Hash2D(xi, yi + 1);
            float d = Hash2D(xi + 1, yi + 1);

            return MathHelper.Lerp(MathHelper.Lerp(a, b, u), MathHelper.Lerp(c, d, u), v);
        }

        private static float Hash2D(int x, int y)
        {
            uint h = (uint)(x * 374761393 + y * 668265263);
            h = (h ^ (h >> 13)) * 1274126177u;
            return ((h ^ (h >> 16)) & 0xFFFF) / 65535f;
        }

        private static Color Premultiply(Color c, float alpha)
        {
            alpha = Math.Clamp(alpha, 0f, 1f);
            return new Color(
                (byte)(c.R * alpha),
                (byte)(c.G * alpha),
                (byte)(c.B * alpha),
                (byte)(255f * alpha)
            );
        }

        private struct WeatherEffect
        {
            public float SpeedX, SpeedY, X, Y, ScaleRatio, Phase, TargetLifeY, Age, MaxAge;
            public uint ID;
            public byte Variant;
        }

        private enum ImpactType : byte
        {
            None = 0,
            RippleRing,
            RainSplash,
            IceBounce,
            SettleFlake,
            SettleAsh,
            EmberPop,
            LavaSizzle,
            PoisonBubble,
            AcidSizzle,
            BloodSplash,
            SwampBubble
        }

        private struct WeatherImpact
        {
            public bool Active;
            public ImpactType Type;
            public float X, Y, VelX, VelY, Scale;
            public uint StartTick, Duration;
            public int ColorCol;
        }

        private struct WeatherCloud
        {
            public float X, Y, SpeedFactor, AlphaBase, Phase;
            public int Width, Height;
        }

        private struct BoltSegment
        {
            public Vector2 Start, End;
            public float Thickness;
            public bool IsBranch;
        }
    }
}