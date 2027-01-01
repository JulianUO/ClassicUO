// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using System.IO;
using ClassicUO.Assets;
using ClassicUO.Configuration;
using ClassicUO.Renderer;
using ClassicUO.Renderer.Animations;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Game.Auras
{
    /// <summary>One sprite of a mobile, placed relative to where the mobile stands (unscaled pixels).</summary>
    internal readonly record struct AuraPiece(
        ushort Body, byte Group, byte Direction, byte Frame, bool IsEquip, bool Mirror, int X, int Y, bool IsMount);

    /// <summary>The aura a mobile has right now.</summary>
    internal readonly record struct ActiveAura(AuraDefinition Definition, int Level, bool FromCommand);

    /// <summary>
    /// Which mobiles have an aura, and the drawing of it. The server says so (packet 0xFE, command 0x21,
    /// repeated while it lasts); "-aura" does the same locally for trying them out.
    ///
    /// An aura on a mobile that rides is the aura of its mount. It is painted on the CPU from the very
    /// frames that are on screen, so it needs no art and no change to the animation.
    /// </summary>
    internal sealed class MobileAuraManager
    {
        /// <summary>The server repeats what it says; without that an aura fades out after this long.</summary>
        public const int SERVER_TTL_MS = 6000;

        /// <summary>Flag of the server message: only while the mobile is mounted.</summary>
        public const byte FLAG_MOUNT_ONLY = 1;

        private readonly record struct Server(byte Id, byte Level, bool MountOnly, uint Expires);

        private readonly record struct Local(string Name, byte Level, bool MountOnly);

        private sealed class Sprite
        {
            public readonly AuraCanvas Canvas = new AuraCanvas();
            public Texture2D Texture;
            public int Left, Top;
            public long Key;
            public uint LastUsed;
            public byte AuraId;
            public uint GatherStart, GatheredMount;
            public bool Gathering;
        }

        private readonly Dictionary<uint, Server> _server = new Dictionary<uint, Server>();
        private readonly Dictionary<uint, Local> _local = new Dictionary<uint, Local>();
        private readonly Dictionary<uint, Sprite> _sprites = new Dictionary<uint, Sprite>();
        private readonly Dictionary<long, Animations.FramePixels[]> _frames = new Dictionary<long, Animations.FramePixels[]>();
        private readonly HashSet<uint> _gatherNext = new HashSet<uint>();
        private readonly List<AuraPiece> _pieces = new List<AuraPiece>(16);
        private readonly Func<AuraCatalog> _loadCatalog;
        private readonly Func<ushort, byte, byte, bool, Animations.FramePixels[]> _readFrames;
        private AuraCatalog _catalog;
        private uint _nextSweep;

        public MobileAuraManager()
            : this(
                LoadCatalog,
                (body, group, direction, equip) => Client.Game.UO.Animations.ReadFramePixels(body, group, direction, equip)
            )
        {
        }

        /// <summary>For tests: the auras and the animation frames come from the caller.</summary>
        internal MobileAuraManager(Func<AuraCatalog> loadCatalog, Func<ushort, byte, byte, bool, Animations.FramePixels[]> readFrames)
        {
            _loadCatalog = loadCatalog;
            _readFrames = readFrames;
        }

        /// <summary>True while a mobile with an aura is being drawn and wants its sprites noted.</summary>
        public bool Capturing { get; private set; }

        /// <summary>Screen point the sprites of the captured mobile are measured from.</summary>
        public int AnchorX { get; private set; }

        public int AnchorY { get; private set; }

        public AuraCatalog Catalog => _catalog ??= _loadCatalog();

        private static AuraCatalog LoadCatalog()
        {
            string basePath = Client.Game.UO.FileManager.BasePath;

            return AuraCatalog.Load(
                Path.Combine(CUOEnviroment.ExecutablePath, "Data", "Client", "auras.json"),
                string.IsNullOrEmpty(basePath) ? null : Path.Combine(basePath, CustomContent.FOLDER_NAME)
            );
        }

        public void Reload()
        {
            _catalog = null;
            ClearSprites();
        }

        public void Reset()
        {
            _server.Clear();
            _local.Clear();
            _gatherNext.Clear();
            _frames.Clear();
            ClearSprites();
        }

        public void SetServer(uint serial, byte auraId, byte level, byte flags)
        {
            if (auraId == 0 || level == 0)
            {
                _server.Remove(serial);

                return;
            }

            _server[serial] = new Server(
                auraId,
                Math.Min(level, (byte)AuraCatalog.MAX_LEVEL),
                (flags & FLAG_MOUNT_ONLY) != 0,
                Time.Ticks + SERVER_TTL_MS
            );
        }

        /// <summary>A local aura, shown instead of whatever the server says until it is cleared.</summary>
        public void SetLocal(uint serial, AuraDefinition aura, int level, bool mountOnly)
        {
            _local[serial] = new Local(aura.Name, (byte)Math.Clamp(level, 1, AuraCatalog.MAX_LEVEL), mountOnly);
            _gatherNext.Add(serial);
        }

        /// <summary>Forgets the local aura; what the server says applies again.</summary>
        public void ClearLocal(uint serial) => _local.Remove(serial);

        public bool TryGet(uint serial, bool mounted, out ActiveAura aura)
        {
            aura = default;

            if (_local.TryGetValue(serial, out Local local))
            {
                AuraDefinition chosen = Catalog.Find(local.Name);

                if (chosen == null || local.MountOnly && !mounted)
                {
                    return false;
                }

                aura = new ActiveAura(chosen, local.Level, true);

                return true;
            }

            if (!_server.TryGetValue(serial, out Server server))
            {
                return false;
            }

            if ((int)(Time.Ticks - server.Expires) > 0)
            {
                _server.Remove(serial);

                return false;
            }

            AuraDefinition definition = Catalog.Find(server.Id);

            if (definition == null || server.MountOnly && !mounted)
            {
                return false;
            }

            aura = new ActiveAura(definition, server.Level, false);

            return true;
        }

        public void BeginCapture(int anchorX, int anchorY)
        {
            _pieces.Clear();
            AnchorX = anchorX;
            AnchorY = anchorY;
            Capturing = true;
        }

        public void Capture(in AuraPiece piece) => _pieces.Add(piece);

        /// <summary>Paints and draws the aura around the sprites captured since <see cref="BeginCapture"/>.</summary>
        public void EndCapture(
            UltimaBatcher2D batcher,
            uint serial,
            in ActiveAura aura,
            byte facing,
            uint mountedAt,
            Vector2 scale,
            float alpha,
            float depth
        )
        {
            Capturing = false;

            if (_pieces.Count == 0)
            {
                return;
            }

            Sweep();

            if (!_sprites.TryGetValue(serial, out Sprite sprite))
            {
                _sprites[serial] = sprite = new Sprite();
            }

            float gather = Gather(sprite, serial, aura, mountedAt);
            int step = (int)(Time.Ticks / AuraPainter.STEP_MS % AuraPainter.STEPS);
            bool mounted = false;
            var hash = new HashCode();

            foreach (AuraPiece piece in _pieces)
            {
                mounted |= piece.IsMount;
                hash.Add(piece);
            }

            hash.Add(step);
            hash.Add(aura.Definition);
            hash.Add(aura.Level);
            hash.Add(facing);
            hash.Add(gather < 0 ? -1 : (int)(gather * 28));
            long key = hash.ToHashCode();

            // repainted ten times a second, or when the pose changes; the rest of the frames reuse it
            if (key != sprite.Key || sprite.Texture == null || sprite.Texture.IsDisposed)
            {
                if (!Paint(batcher.GraphicsDevice, sprite, aura, mounted, facing, step, gather))
                {
                    return;
                }

                sprite.Key = key;
            }

            sprite.LastUsed = Time.Ticks;
            Draw(batcher, sprite, scale, alpha, depth);
        }

        private float Gather(Sprite sprite, uint serial, in ActiveAura aura, uint mountedAt)
        {
            uint now = Time.Ticks;
            bool justMounted = mountedAt != 0 && mountedAt != sprite.GatheredMount && now - mountedAt < 4000;

            if (_gatherNext.Remove(serial) || justMounted)
            {
                sprite.GatherStart = now;
                sprite.GatheredMount = mountedAt;
                sprite.Gathering = true;
            }

            sprite.AuraId = aura.Definition.Id;

            if (!sprite.Gathering)
            {
                return -1;
            }

            float progress = (now - sprite.GatherStart) / (float)AuraPainter.GATHER_MS;

            if (progress >= 1)
            {
                sprite.Gathering = false;

                return -1;
            }

            return progress;
        }

        private bool Paint(GraphicsDevice device, Sprite sprite, in ActiveAura aura, bool mounted, byte facing, int step, float gather)
        {
            int minX = 0, minY = 0, maxX = 0, maxY = 0;
            bool any = false;

            foreach (AuraPiece piece in _pieces)
            {
                if (!TryFrame(piece, 0, out Animations.FramePixels frame))
                {
                    continue;
                }

                minX = Math.Min(minX, piece.X);
                minY = Math.Min(minY, piece.Y);
                maxX = Math.Max(maxX, piece.X + frame.Width);
                maxY = Math.Max(maxY, piece.Y + frame.Height);
                any = true;
            }

            if (!any)
            {
                return false;
            }

            int margin = AuraPainter.Margin(aura.Level);
            AuraCanvas canvas = sprite.Canvas;

            (int side, int below) = AuraPainter.GroundReach(aura.Definition, aura.Level, maxX - minX, maxY - minY);

            sprite.Left = Math.Min(minX - margin, -side);
            sprite.Top = minY - margin - 10;
            int width = Math.Min(Math.Max(maxX + margin, side) - sprite.Left, 640);
            int height = Math.Min(Math.Max(maxY + margin / 2 + 12, below) - sprite.Top, 640);
            canvas.Resize(width, height, -sprite.Left, -sprite.Top);

            bool ghosts = false;

            foreach (AuraEffect effect in aura.Definition.Effects)
            {
                ghosts |= effect.Type == AuraEffectType.Ghosts && aura.Level >= effect.Level;
            }

            foreach (AuraPiece piece in _pieces)
            {
                bool subject = !mounted || piece.IsMount;

                if (TryFrame(piece, 0, out Animations.FramePixels frame))
                {
                    canvas.Stamp(subject ? canvas.Subject : canvas.Rider, frame.Pixels, frame.Width, frame.Height, piece.X, piece.Y, piece.Mirror);
                }

                if (!ghosts || !subject)
                {
                    continue;
                }

                for (int back = 1; back <= canvas.Previous.Length; back++)
                {
                    if (TryFrame(piece, back, out frame))
                    {
                        canvas.Stamp(canvas.Previous[back - 1], frame.Pixels, frame.Width, frame.Height, piece.X, piece.Y, piece.Mirror);
                    }
                }
            }

            (int trailX, int trailY) = Behind(facing);
            AuraPainter.Paint(canvas, aura.Definition, aura.Level, step, trailX, trailY, gather);

            if (sprite.Texture == null || sprite.Texture.IsDisposed || sprite.Texture.Width < width || sprite.Texture.Height < height)
            {
                sprite.Texture?.Dispose();
                sprite.Texture = new Texture2D(device, (width + 63) & ~63, (height + 63) & ~63, false, SurfaceFormat.Color);
            }

            sprite.Texture.SetData(0, new Rectangle(0, 0, width, height), canvas.Pixels, 0, canvas.Length);

            return true;
        }

        /// <summary>The screen direction behind a mobile that faces <paramref name="facing"/> (0 = north).</summary>
        internal static (int X, int Y) Behind(byte facing)
        {
            return (facing & 7) switch
            {
                0 => (-1, 1),
                1 => (-1, 0),
                2 => (-1, -1),
                3 => (0, -1),
                4 => (1, -1),
                5 => (1, 0),
                6 => (1, 1),
                _ => (0, 1)
            };
        }

        private bool TryFrame(in AuraPiece piece, int back, out Animations.FramePixels frame)
        {
            frame = default;
            long key = piece.Body | ((long)piece.Group << 16) | ((long)piece.Direction << 24) | (piece.IsEquip ? 1L << 32 : 0);

            if (!_frames.TryGetValue(key, out Animations.FramePixels[] frames))
            {
                if (_frames.Count > 600)
                {
                    _frames.Clear();
                }

                _frames[key] = frames = _readFrames(piece.Body, piece.Group, piece.Direction, piece.IsEquip);
            }

            if (frames.Length == 0)
            {
                return false;
            }

            int index = (piece.Frame - back) % frames.Length;
            frame = frames[index < 0 ? index + frames.Length : index];

            return frame.Pixels != null;
        }

        // Tested against the depth of the world but not written to it, and split at the feet like the
        // sprites themselves, so walls in front hide the aura and floor tiles do not cut it off.
        private void Draw(UltimaBatcher2D batcher, Sprite sprite, Vector2 scale, float alpha, float depth)
        {
            int width = sprite.Canvas.Width, height = sprite.Canvas.Height;
            int feet = Math.Clamp(sprite.Canvas.AnchorY, 0, height);
            var position = new Vector2(
                (float)Math.Round(AnchorX + sprite.Left * scale.X),
                (float)Math.Round(AnchorY + sprite.Top * scale.Y)
            );
            Vector3 hue = ShaderHueTranslator.GetHueVector(0, false, alpha);

            batcher.SetStencil(DepthStencilState.DepthRead);

            batcher.Draw(sprite.Texture, position, new Rectangle(0, 0, width, feet), hue, 0f, Vector2.Zero, scale, SpriteEffects.None, depth + 1f);

            if (height > feet)
            {
                position.Y += feet * scale.Y;
                batcher.Draw(sprite.Texture, position, new Rectangle(0, feet, width, height - feet), hue, 0f, Vector2.Zero, scale, SpriteEffects.None, depth + 3f);
            }

            batcher.SetStencil(DepthStencilState.Default);
        }

        private void Sweep()
        {
            uint now = Time.Ticks;

            if (now < _nextSweep)
            {
                return;
            }

            _nextSweep = now + 5000;
            List<uint> old = null;

            foreach ((uint serial, Sprite sprite) in _sprites)
            {
                if (now - sprite.LastUsed > 10000)
                {
                    (old ??= new List<uint>()).Add(serial);
                }
            }

            if (old == null)
            {
                return;
            }

            foreach (uint serial in old)
            {
                _sprites[serial].Texture?.Dispose();
                _sprites.Remove(serial);
            }
        }

        private void ClearSprites()
        {
            foreach (Sprite sprite in _sprites.Values)
            {
                sprite.Texture?.Dispose();
            }

            _sprites.Clear();
        }
    }
}
