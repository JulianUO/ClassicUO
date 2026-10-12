// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using ClassicUO.Assets;
using ClassicUO.Game.Data;
using ClassicUO.Game.GameObjects;
using ClassicUO.Renderer.Water;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Game.Map
{
    /// <summary>
    /// Builds the realistic-water mesh of a chunk:
    ///  - collects every water tile (wet land and flat wet statics),
    ///  - computes a per-corner distance-to-coast field (shared between tiles, so the
    ///    transparent/shallow -> deep merge is continuous like in Minoc),
    ///  - approximates shadows cast on the water by nearby statics (trees, rocks, walls...).
    /// Main thread only (uses shared scratch buffers).
    /// </summary>
    internal static class WaterMeshBuilder
    {
        /// <summary>Radius (in tiles) of the shore distance field. Must match SHORE_RADIUS_TILES in Water.fx.</summary>
        private const int R = 8;
        private const int N = 8 + 2 * R;

        // Shadow direction: light comes from the upper-left of the screen, shadow falls towards +x (+ a bit of +y).
        private const float SHADOW_DY_PER_DX = 0.6f;
        private const float SHADOW_STRENGTH = 0.60f;

        private static readonly bool[] _isWater = new bool[N * N];
        private static readonly float[] _clearWater = new float[N * N];
        private static readonly float[] _shadow = new float[N * N];
        private static readonly Dictionary<ushort, bool> _flatWaterCache = new();

        /// <summary>
        /// True for flat water statics (the classic water tiles, including coastlines and borders).
        /// Statics with non-zero height (fountains, waterfalls...) keep their normal 3D/sprite representation.
        /// </summary>
        public static bool IsFlatWaterStatic(ushort graphic, ref StaticTiles itemData)
        {
            if (itemData.IsBridge || itemData.Height > 0 || itemData.IsWall || itemData.IsDoor)
                return false;

            // Clear water statics and shore corners/edges (0x3190 - 0x31EF, including 0x31C9)
            if (graphic >= 0x3190 && graphic <= 0x31EF)
                return true;

            // Traditional ocean / lake / swamp water statics
            if ((graphic >= 0x1796 && graphic <= 0x17B2) ||
                (graphic >= 0x346E && graphic <= 0x3485) ||
                (graphic >= 0x3FF8 && graphic <= 0x3FFF))
                return true;

            // All standard water statics in UO named "water"
            if (string.Equals(itemData.Name, "water", StringComparison.OrdinalIgnoreCase))
                return true;

            if (!itemData.IsWet)
                return false;

            if (_flatWaterCache.TryGetValue(graphic, out bool cached))
                return cached;

            ref readonly var art = ref Client.Game.UO.Arts.GetArt(graphic);
            if (art.Texture == null)
                return false; // not loaded yet, do not cache

            bool flat = art.DrawWidth == 44 && art.DrawHeight <= 44;
            _flatWaterCache[graphic] = flat;
            return flat;
        }

        public static bool IsClearWaterStatic(ushort graphic, ref StaticTiles itemData)
        {
            if (!itemData.IsWet)
                return false;

            if (graphic >= 0x3190 && graphic <= 0x31EF)
                return true;

            return itemData.IsTranslucent;
        }

        public static bool IsWaterAnimationStatic(ushort graphic, ref StaticTiles itemData)
        {
            return itemData.IsWet && itemData.IsAnimated;
        }

        public static bool IsWaterStatic(ushort graphic, ref StaticTiles itemData)
        {
            if (!itemData.IsWet)
                return false;

            if (itemData.IsBridge || itemData.IsWall || itemData.IsDoor)
                return false;

            // Animated water items (waves, ripples, foam, splashes) remain independent sprites
            // drawn dynamically on top of the water surface.
            if (IsWaterAnimationStatic(graphic, ref itemData))
                return false;

            return IsFlatWaterStatic(graphic, ref itemData);
        }

        public static void Build(WaterChunkMesh mesh, Chunk chunk, World world, GraphicsDevice device)
        {
            mesh.Reset();

            var map = world.Map;
            if (map == null)
                return;

            int baseX = chunk.X * 8;
            int baseY = chunk.Y * 8;
            int originX = baseX - R;
            int originY = baseY - R;

            int mapBlocksX = Client.Game.UO.FileManager.Maps.MapBlocksSize[map.Index, 0];
            int mapBlocksY = Client.Game.UO.FileManager.Maps.MapBlocksSize[map.Index, 1];
            int mapTilesX = mapBlocksX << 3;
            int mapTilesY = mapBlocksY << 3;

            Array.Clear(_shadow, 0, _shadow.Length);
            Array.Clear(_clearWater, 0, _clearWater.Length);

            // 1) Classify the (8 + 2R)^2 neighbourhood and collect shadow casters.
            for (int my = 0; my < N; my++)
            {
                for (int mx = 0; mx < N; mx++)
                {
                    int tx = originX + mx;
                    int ty = originY + my;
                    bool water = true; // outside the map / unloaded: behave like open ocean
                    float clear = 0f;

                    if (tx >= 0 && ty >= 0 && tx < mapTilesX && ty < mapTilesY)
                    {
                        Chunk c = map.GetChunk(tx, ty, true);
                        if (c != null && !c.IsDestroyed)
                            water = ScanTile(c.GetHeadObject(tx & 7, ty & 7), tx, ty, originX, originY, out clear);
                    }

                    _isWater[my * N + mx] = water;
                    _clearWater[my * N + mx] = clear;
                }
            }

            // 2) Emit one quad per water tile of this chunk.
            for (int ly = 0; ly < 8; ly++)
            {
                for (int lx = 0; lx < 8; lx++)
                {
                    int tx = baseX + lx;
                    int ty = baseY + ly;

                    if (!_isWater[(ly + R) * N + (lx + R)])
                        continue;

                    if (!GetWaterSurface(chunk.GetHeadObject(lx, ly), out GameObject surface, out bool hasFloor))
                        continue;

                    int waterZ = surface.Z;
                    if (surface is Land && !hasFloor && waterZ >= -5)
                    {
                        // En oceano abierto de mapa (Land wet sin estaticas arriba), simular fondo a -15
                        // para evitar el corte abrupto con el lecho marino de las estaticas
                        waterZ = -15;
                    }

                    int boxX = (tx - ty) * 22 - 22;
                    int boxY = (tx + ty) * 22 - (waterZ << 2) - 22;
                    float depth = (tx + ty) + (127 + waterZ) * 0.01f + 0.5f;

                    var shore = new Vector4(
                        ShoreAtCorner(tx, ty, originX, originY),
                        ShoreAtCorner(tx + 1, ty, originX, originY),
                        ShoreAtCorner(tx + 1, ty + 1, originX, originY),
                        ShoreAtCorner(tx, ty + 1, originX, originY)
                    );

                    var clearWater = new Vector4(
                        ClearWaterAtCorner(tx, ty, originX, originY),
                        ClearWaterAtCorner(tx + 1, ty, originX, originY),
                        ClearWaterAtCorner(tx + 1, ty + 1, originX, originY),
                        ClearWaterAtCorner(tx, ty + 1, originX, originY)
                    );

                    var shadow = new Vector4(
                        ShadowAtCorner(tx, ty, originX, originY),
                        ShadowAtCorner(tx + 1, ty, originX, originY),
                        ShadowAtCorner(tx + 1, ty + 1, originX, originY),
                        ShadowAtCorner(tx, ty + 1, originX, originY)
                    );

                    int offTop = 0, offRight = 0, offBottom = 0, offLeft = 0;
                    if (surface is Land landSurface && landSurface.IsStretched)
                    {
                        offTop = landSurface.YOffsets.Top;
                        offRight = landSurface.YOffsets.Right;
                        offBottom = landSurface.YOffsets.Bottom;
                        offLeft = landSurface.YOffsets.Left;
                    }

                    mesh.AddTile(tx, ty, boxX, boxY, depth, shore, clearWater, shadow, hasFloor, offTop, offRight, offBottom, offLeft);
                }
            }

            mesh.Upload(device);
        }

        /// <summary>Returns true if the tile contains water. Also registers shadow casters and clear water flag.</summary>
        private static bool ScanTile(GameObject head, int tx, int ty, int originX, int originY, out float clearWater)
        {
            bool water = false;
            clearWater = 0f;

            Static topWaterStatic = null;

            for (var obj = head; obj != null; obj = obj.TNext)
            {
                if (obj.IsDestroyed)
                    continue;

                switch (obj)
                {
                    case Land land:
                        if (land.TileData.IsWet)
                            water = true;
                        break;

                    case Static st:
                        if (IsWaterStatic(st.Graphic, ref st.ItemData))
                        {
                            if (topWaterStatic == null || st.Z >= topWaterStatic.Z)
                                topWaterStatic = st;
                        }
                        else
                            AddShadowCaster(tx, ty, st.Graphic, ref st.ItemData, originX, originY);
                        break;

                    case Multi multi:
                        if (multi.State == 0)
                            AddShadowCaster(tx, ty, multi.Graphic, ref multi.ItemData, originX, originY);
                        break;
                }
            }

            if (topWaterStatic != null)
            {
                water = true;
                if (IsClearWaterStatic(topWaterStatic.Graphic, ref topWaterStatic.ItemData))
                    clearWater = 1.0f; // Categoría 1: Clear water (Minoc / ríos cristalinos)
                else
                    clearWater = 0.5f; // Categoría 2: Statics de agua tradicional (puertos, lagos, bahías)
            }
            // Categoría 3: Agua de mapa base (Land.TileData.IsWet) queda con clearWater = 0.0f (mar / océano)

            return water;
        }

        /// <summary>
        /// <summary>
        /// Picks the visible water surface of a tile (highest flat wet static, otherwise the wet land).
        /// hasFloor = real, non-wet ground exists under the water (rivers/lakes drawn with statics over land).
        /// Also marks ALL water statics on this tile as InChunkMesh so they are completely subsumed by the 3D water mesh.
        /// </summary>
        private static bool GetWaterSurface(GameObject head, out GameObject surface, out bool hasFloor)
        {
            surface = null;
            hasFloor = false;

            Land tileLand = null;
            Static topStatic = null;

            for (var obj = head; obj != null; obj = obj.TNext)
            {
                if (obj.IsDestroyed)
                    continue;

                switch (obj)
                {
                    case Land land:
                        tileLand = land;
                        break;

                    case Static st:
                        if (st.AllowedToDraw && IsWaterStatic(st.Graphic, ref st.ItemData))
                        {
                            st.InChunkMesh = true;
                            if (topStatic == null || st.Z >= topStatic.Z)
                                topStatic = st;
                        }
                        break;
                }
            }

            if (topStatic != null)
            {
                surface = topStatic;
                hasFloor = tileLand != null && !tileLand.TileData.IsWet;
                return true;
            }

            if (tileLand != null && tileLand.TileData.IsWet && tileLand.AllowedToDraw)
            {
                surface = tileLand;
                tileLand.InChunkMesh = true;
                return true;
            }

            return false;
        }

        private static void AddShadowCaster(int tx, int ty, ushort graphic, ref StaticTiles itemData, int originX, int originY)
        {
            if (itemData.IsInternal)
                return;

            bool organic = itemData.IsFoliage || StaticFilters.IsTree(graphic, out _) || StaticFilters.IsRock(graphic);
            bool architecture = itemData.IsWall || itemData.IsBridge || itemData.IsRoof;

            if (!organic && !architecture && itemData.Height < 4)
                return;

            float length = organic ? 3.0f : (architecture ? Math.Clamp(Math.Max((int)itemData.Height, 8) / 8f, 1.5f, 4.0f) : Math.Clamp(itemData.Height / 10f, 1f, 3f));
            int steps = (int)MathF.Ceiling(length);

            for (int k = 0; k <= steps; k++)
            {
                int dx = tx + k - originX;
                int dy = ty + (int)MathF.Round(k * SHADOW_DY_PER_DX) - originY;

                if ((uint)dx >= N || (uint)dy >= N)
                    continue;

                float strength = SHADOW_STRENGTH * (1f - k / (length + 1f));
                ref float s = ref _shadow[dy * N + dx];
                if (strength > s)
                    s = strength;
            }
        }

        /// <summary>Shore factor in [0, 1]: Euclidean distance (in tiles) from a tile corner to the nearest dry tile / R.</summary>
        private static float ShoreAtCorner(int cx, int cy, int originX, int originY)
        {
            float minDist = R;

            for (int dy = -R; dy <= R; dy++)
            {
                int my = cy + dy - originY;
                if ((uint)my >= N)
                    continue;

                for (int dx = -R; dx <= R; dx++)
                {
                    int mx = cx + dx - originX;
                    if ((uint)mx >= N || _isWater[my * N + mx])
                        continue;

                    // distance from the corner to the dry tile's square [tx, tx+1] x [ty, ty+1]
                    float ex = dx >= 0 ? dx : (-dx - 1); // tile spans [dx, dx+1] relative to the corner
                    float ey = dy >= 0 ? dy : (-dy - 1);
                    float d = MathF.Sqrt(ex * ex + ey * ey);

                    if (d < minDist)
                        minDist = d;
                }
            }

            return minDist / R;
        }

        /// <summary>Clear water factor at a corner: smooth distance blend over 8.0 tiles for seamless water type transition.</summary>
        private static float ClearWaterAtCorner(int cx, int cy, int originX, int originY)
        {
            float weightedSum = 0f;
            float totalWeight = 0f;
            const float maxDist = 8.0f;
            const float maxDistSq = maxDist * maxDist;

            for (int oy = -8; oy <= 7; oy++)
            {
                for (int ox = -8; ox <= 7; ox++)
                {
                    int mx = cx + ox - originX;
                    int my = cy + oy - originY;
                    if ((uint)mx < N && (uint)my < N && _isWater[my * N + mx])
                    {
                        float fx = ox + 0.5f;
                        float fy = oy + 0.5f;
                        float distSq = fx * fx + fy * fy;
                        if (distSq <= maxDistSq)
                        {
                            float d = MathF.Sqrt(distSq);
                            float w = 1f - (d / maxDist);
                            float weight = w * w * (3f - 2f * w); // smoothstep
                            weightedSum += _clearWater[my * N + mx] * weight;
                            totalWeight += weight;
                        }
                    }
                }
            }

            return totalWeight > 0f ? (weightedSum / totalWeight) : 0f;
        }

        /// <summary>Average of the 4 tiles that share this corner.</summary>
        private static float ShadowAtCorner(int cx, int cy, int originX, int originY)
        {
            float sum = 0f;

            for (int oy = -1; oy <= 0; oy++)
            {
                for (int ox = -1; ox <= 0; ox++)
                {
                    int mx = cx + ox - originX;
                    int my = cy + oy - originY;
                    if ((uint)mx < N && (uint)my < N)
                        sum += _shadow[my * N + mx];
                }
            }

            return sum * 0.25f;
        }
    }
}
