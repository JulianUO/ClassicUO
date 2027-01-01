// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Runtime.CompilerServices;
using ClassicUO.Game.Managers;
using ClassicUO.Assets;
using ClassicUO.Renderer;
using ClassicUO.Utility;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Game.GameObjects
{
    internal sealed partial class Land : GameObject
    {
        //private static readonly QueuedPool<Land> _pool = new QueuedPool<Land>
        //(
        //    Constants.PREDICTABLE_TILE_COUNT,
        //    l =>
        //    {
        //        l.IsDestroyed = false;
        //        l.AlphaHue = 255;
        //        l.NormalTop = l.NormalRight = l.NormalLeft = l.NormalBottom = Vector3.Zero;
        //        l.YOffsets.Top = l.YOffsets.Right = l.YOffsets.Left = l.YOffsets.Bottom = 0;
        //        l.MinZ = l.AverageZ = 0;
        //    }
        //);

        public ref LandTiles TileData
        {
            [MethodImpl(MethodImplOptions.AggressiveInlining)]
            get => ref Client.Game.UO.FileManager.TileData.LandData[Graphic];
        }
        public sbyte AverageZ;
        public bool IsStretched;
        public sbyte MinZ;
        public Vector3 NormalTop, NormalRight, NormalLeft, NormalBottom;
        public float AOTop = 1f, AORight = 1f, AOLeft = 1f, AOBottom = 1f;
        public float ConcavityTop, ConcavityRight, ConcavityLeft, ConcavityBottom;
        public bool BorderTop, BorderRight, BorderLeft, BorderBottom;
        public Vector2 SlopeTop, SlopeRight, SlopeLeft, SlopeBottom;
        public bool HasCurvature;
        public byte MeshSpriteCount = 1;
        public ushort OriginalGraphic;
        public UltimaBatcher2D.YOffsets YOffsets;
        public int MeshBlend0 = -1, MeshBlend1 = -1, MeshBlend2 = -1, MeshBlend3 = -1;
        public Vector4 MeshBlendAlpha0, MeshBlendAlpha1, MeshBlendAlpha2, MeshBlendAlpha3;

        private Land(World world) : base(world) { }

        public static Land Create(World world, ushort graphic)
        {
            Land land = new Land(world); // _pool.GetOne();
            land.AlphaHue = 0xFF;
            land.Graphic = graphic;
            land.OriginalGraphic = graphic;
            land.IsStretched = land.TileData.TexID == 0 && land.TileData.IsWet;
            land.AllowedToDraw = CheckAllowedToDraw(graphic, ref land.TileData);
            land.UpdateGraphicBySeason();

            return land;
        }

        private static bool CheckAllowedToDraw(ushort graphic, ref LandTiles tileData)
        {
            if (graphic <= 2)
                return false;

            if (!string.IsNullOrEmpty(tileData.Name) && tileData.Name.StartsWith("nodraw", StringComparison.OrdinalIgnoreCase))
                return false;

            return true;
        }

        public override void Destroy()
        {
            if (IsDestroyed)
            {
                return;
            }

            base.Destroy();
            //_pool.ReturnOne(this);
        }

        public override void UpdateGraphicBySeason()
        {
            Graphic = SeasonManager.GetLandSeasonGraphic(World.Season, OriginalGraphic);
            AllowedToDraw = CheckAllowedToDraw(Graphic, ref TileData);
        }

        public int CalculateCurrentAverageZ(int direction)
        {
            int result = GetDirectionZ(((byte) (direction >> 1) + 1) & 3);

            if ((direction & 1) != 0)
            {
                return result;
            }

            return (result + GetDirectionZ(direction >> 1)) >> 1;
        }

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        private int GetDirectionZ(int direction)
        {
            switch (direction)
            {
                case 1: return YOffsets.Right >> 2;
                case 2: return YOffsets.Bottom >> 2;
                case 3: return YOffsets.Left >> 2;
                default: return Z;
            }
        }

        public void ApplyStretch(Map.Map map, int x, int y, sbyte z)
        {
            if (IsStretched || Client.Game.UO.FileManager.Texmaps.File.GetValidRefEntry(TileData.TexID).Length <= 0)
            {
                IsStretched = false;
                HasCurvature = false;
                AverageZ = z;
                MinZ = z;

                return;
            }

            /*  _____ _____
             * | top | rig |
             * |_____|_____|
             * | lef | bot |
             * |_____|_____|
             */
            sbyte zTop = z;
            sbyte zRight = map.GetTileZ(x + 1, y);
            sbyte zLeft = map.GetTileZ(x, y + 1);
            sbyte zBottom = map.GetTileZ(x + 1, y + 1);

            YOffsets.Top = zTop * 4;
            YOffsets.Right = zRight * 4;
            YOffsets.Left = zLeft * 4;
            YOffsets.Bottom = zBottom * 4;

            if (Math.Abs(zTop - zBottom) <= Math.Abs(zLeft - zRight))
            {
                AverageZ = (sbyte) ((zTop + zBottom) >> 1);
            }
            else
            {
                AverageZ = (sbyte) ((zLeft + zRight) >> 1);
            }

            MinZ = Math.Min(zTop, Math.Min(zRight, Math.Min(zLeft, zBottom)));


            /*  _____ _____ _____ _____
             * |     | t10 | t20 |     |
             * |_____|_____|_____|_____|
             * | t01 |  z  | t21 | t31 |
             * |_____|_____|_____|_____|
             * | t02 | t12 | t22 | t32 |
             * |_____|_____|_____|_____|
             * |     | t13 | t23 |     |
             * |_____|_____|_____|_____|
             */
            sbyte t10 = map.GetTileZ(x, y - 1);
            sbyte t20 = map.GetTileZ(x + 1, y - 1);
            sbyte t01 = map.GetTileZ(x - 1, y);
            sbyte t21 = zRight;
            sbyte t31 = map.GetTileZ(x + 2, y);
            sbyte t02 = map.GetTileZ(x - 1, y + 1);
            sbyte t12 = zLeft;
            sbyte t22 = zBottom;
            sbyte t32 = map.GetTileZ(x + 2, y + 1);
            sbyte t13 = map.GetTileZ(x, y + 2);
            sbyte t23 = map.GetTileZ(x + 1, y + 2);

            BorderTop = IsMaterialTransitionCorner(map, x, y);
            BorderRight = IsMaterialTransitionCorner(map, x + 1, y);
            BorderBottom = IsMaterialTransitionCorner(map, x + 1, y + 1);
            BorderLeft = IsMaterialTransitionCorner(map, x, y + 1);

            IsStretched |= CalculateNormal(z, t10, t21, t12, t01, 1.0f, out NormalTop);
            IsStretched |= CalculateNormal(t21, t20, t31, t22, z, 1.0f, out NormalRight);
            IsStretched |= CalculateNormal(t22, t21, t32, t23, t12, 1.0f, out NormalBottom);
            IsStretched |= CalculateNormal(t12, z, t22, t13, t02, 1.0f, out NormalLeft);

            ConcavityTop = Math.Max(0f, (t10 + t21 + t12 + t01) * 0.25f - z);
            ConcavityRight = Math.Max(0f, (t20 + t31 + t22 + z) * 0.25f - t21);
            ConcavityBottom = Math.Max(0f, (t21 + t32 + t23 + t12) * 0.25f - t22);
            ConcavityLeft = Math.Max(0f, (z + t22 + t13 + t02) * 0.25f - t12);

            AOTop = EvalCornerAO(ConcavityTop, BorderTop, 0.45f, 0.75f);
            AORight = EvalCornerAO(ConcavityRight, BorderRight, 0.45f, 0.75f);
            AOBottom = EvalCornerAO(ConcavityBottom, BorderBottom, 0.45f, 0.75f);
            AOLeft = EvalCornerAO(ConcavityLeft, BorderLeft, 0.45f, 0.75f);

            // Central finite-difference slopes (in YOffset units = Z * 4) at the 4 corners.
            // Clamp extreme cliff jumps so Hermite tangents never overshoot ("dimples/craters" on mountain tops).
            SlopeTop = new Vector2(ClampSlope((t21 - t01) * 2.0f), ClampSlope((t12 - t10) * 2.0f));
            SlopeRight = new Vector2(ClampSlope((t31 - z) * 2.0f), ClampSlope((t22 - t20) * 2.0f));
            SlopeLeft = new Vector2(ClampSlope((t22 - t02) * 2.0f), ClampSlope((t13 - z) * 2.0f));
            SlopeBottom = new Vector2(ClampSlope((t32 - t12) * 2.0f), ClampSlope((t23 - t21) * 2.0f));

            // Adaptive subdivision check: subdivide if any corner has elevation difference or non-zero slope
            HasCurvature = IsStretched
                || zTop != zRight || zTop != zLeft || zTop != zBottom
                || SlopeTop != Vector2.Zero || SlopeRight != Vector2.Zero
                || SlopeLeft != Vector2.Zero || SlopeBottom != Vector2.Zero;
        }

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        private static float ClampSlope(float s) => Math.Clamp(s, -28f, 28f);

        /// <summary>
        /// Returns true if the 4 tiles meeting at vertex corner (cx, cy) do not all share the same texture.
        /// </summary>
        private static bool IsMaterialTransitionCorner(Map.Map map, int cx, int cy)
        {
            Land l00 = FindLand(map, cx - 1, cy - 1);
            Land l10 = FindLand(map, cx, cy - 1);
            Land l01 = FindLand(map, cx - 1, cy);
            Land l11 = FindLand(map, cx, cy);

            ushort tex = l11 != null ? l11.TileData.TexID : (ushort)0;
            if (tex == 0 && l00 != null) tex = l00.TileData.TexID;
            if (tex == 0) return false;

            return (l00 != null && l00.TileData.TexID != 0 && l00.TileData.TexID != tex) ||
                   (l10 != null && l10.TileData.TexID != 0 && l10.TileData.TexID != tex) ||
                   (l01 != null && l01.TileData.TexID != 0 && l01.TileData.TexID != tex);
        }

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        public static Vector3 EvalCornerNormal(ref Vector3 rawNormal, bool isTransitionBorder, float reliefScale, float transitionSoftness)
        {
            // reliefScale: 1.0 = normal relief, >1.0 = stronger mountain shadows, <1.0 = flatter lighting.
            // transitionSoftness: 0..1 extra flattening when different terrain types meet (e.g. mountain -> grass).
            float xyScale = reliefScale;
            if (isTransitionBorder)
                xyScale *= (1f - transitionSoftness * 0.78f);

            Vector3 n = new Vector3(rawNormal.X * xyScale, rawNormal.Y * xyScale, Math.Max(rawNormal.Z, 0.05f));
            n.Normalize();
            return n;
        }

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        public static float EvalCornerAO(float concavity, bool isTransitionBorder, float aoStrength01, float transitionSoftness)
        {
            if (concavity <= 0.5f || aoStrength01 <= 0.001f)
                return 1f;

            float effStrength = aoStrength01 * 0.065f;
            float minFloor = 1f - aoStrength01 * 0.48f;
            if (isTransitionBorder)
            {
                effStrength *= (1f - transitionSoftness * 0.85f);
                minFloor += (0.96f - minFloor) * transitionSoftness;
            }

            return Math.Clamp(1.0f - (concavity - 0.5f) * effStrength, minFloor, 1.0f);
        }

        private static bool CalculateNormal(sbyte tile, sbyte top, sbyte right, sbyte bottom, sbyte left, float smoothness, out Vector3 normal)
        {
            if (tile == top && tile == right && tile == bottom && tile == left)
            {
                normal.X = 0;
                normal.Y = 0;
                normal.Z = 1f;

                return false;
            }

            Vector3 u = new Vector3();
            Vector3 v = new Vector3();
            Vector3 ret = new Vector3();


            // ==========================
            u.X = -22;
            u.Y = -22;
            u.Z = (left - tile) * 4;

            v.X = -22;
            v.Y = 22;
            v.Z = (bottom - tile) * 4;

            Vector3.Cross(ref v, ref u, out ret);
            // ==========================


            // ==========================
            u.X = -22;
            u.Y = 22;
            u.Z = (bottom - tile) * 4;

            v.X = 22;
            v.Y = 22;
            v.Z = (right - tile) * 4;

            Vector3.Cross(ref v, ref u, out normal);
            Vector3.Add(ref ret, ref normal, out ret);
            // ==========================


            // ==========================
            u.X = 22;
            u.Y = 22;
            u.Z = (right - tile) * 4;

            v.X = 22;
            v.Y = -22;
            v.Z = (top - tile) * 4;

            Vector3.Cross(ref v, ref u, out normal);
            Vector3.Add(ref ret, ref normal, out ret);
            // ==========================


            // ==========================
            u.X = 22;
            u.Y = -22;
            u.Z = (top - tile) * 4;

            v.X = -22;
            v.Y = -22;
            v.Z = (left - tile) * 4;

            Vector3.Cross(ref v, ref u, out normal);
            Vector3.Add(ref ret, ref normal, out ret);
            // ==========================

            // Boost upward Z component to soften harsh per-vertex shading and prevent black holes on steep slopes
            ret.Z *= smoothness;
            Vector3.Normalize(ref ret, out normal);

            return true;
        }

        public static bool IsCoastline(ushort graphic)
        {
            return (graphic >= 0x001A && graphic <= 0x0032) || (graphic >= 0x0044 && graphic <= 0x0066);
        }

        public bool ShouldDrawTexmap(bool smoothTerrain, bool terrain3D = false)
        {
            if (TileData.TexID == 0)
                return false;

            // Wet tiles keep classic art diamonds; forcing texmaps on water causes seams and ghost quads.
            // Coastline tiles (like 0x0021 dry shore and 0x004E shallow water shore) are meant to blend smoothly.
            if (TileData.IsWet && !IsCoastline(Graphic))
                return IsStretched;

            if (IsStretched)
                return true;

            return (smoothTerrain || terrain3D) && Client.Game.UO.Texmaps.GetTexmap(TileData.TexID).Texture != null;
        }

        public void ResetMeshBlends()
        {
            MeshBlend0 = MeshBlend1 = MeshBlend2 = MeshBlend3 = -1;
        }

        public void MarkLandVisible(MeshLayer layer, MeshLayer blendLayer, byte alphaHue)
        {
            int count = MeshSpriteCount;
            if (MeshSpriteIndex >= 0)
            {
                for (int i = 0; i < count; i++)
                    layer.SetVisible(MeshSpriteIndex + i, alphaHue);
            }

            MarkBlend(blendLayer, MeshBlend0, count, alphaHue, MeshBlendAlpha0);
            MarkBlend(blendLayer, MeshBlend1, count, alphaHue, MeshBlendAlpha1);
            MarkBlend(blendLayer, MeshBlend2, count, alphaHue, MeshBlendAlpha2);
            MarkBlend(blendLayer, MeshBlend3, count, alphaHue, MeshBlendAlpha3);
        }

        private static void MarkBlend(MeshLayer layer, int baseIndex, int count, byte alphaHue, Vector4 alpha)
        {
            if (layer == null || baseIndex < 0)
                return;

            if (count <= 1)
            {
                layer.SetVisibleCorners(baseIndex, alphaHue, alpha.X, alpha.Y, alpha.Z, alpha.W);
                return;
            }

            int n = count switch
            {
                4 => 2,
                9 => 3,
                16 => 4,
                _ => (int)Math.Sqrt(count)
            };
            float invN = 1f / n;
            int subIdx = 0;

            for (int sy = 0; sy < n; sy++)
            {
                float v0 = sy * invN;
                float v1 = (sy + 1) * invN;

                for (int sx = 0; sx < n; sx++)
                {
                    float u0 = sx * invN;
                    float u1 = (sx + 1) * invN;

                    float a0 = EvalBlendAlpha(ref alpha, u0, v0);
                    float a1 = EvalBlendAlpha(ref alpha, u1, v0);
                    float a2 = EvalBlendAlpha(ref alpha, u0, v1);
                    float a3 = EvalBlendAlpha(ref alpha, u1, v1);

                    layer.SetVisibleCorners(baseIndex + subIdx, alphaHue, a0, a1, a2, a3);
                    subIdx++;
                }
            }
        }

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        public static float EvalBlendAlpha(ref Vector4 alpha, float u, float v)
        {
            // Smoothstep falloff on u and v for organic coast/grass transitions across subdivided quads
            float su = u * u * (3f - 2f * u);
            float sv = v * v * (3f - 2f * v);
            float top = alpha.X + (alpha.Y - alpha.X) * su;
            float bot = alpha.Z + (alpha.W - alpha.Z) * su;
            return top + (bot - top) * sv;
        }

        /// <summary>
        /// Evaluates the bicubic Hermite height offset (in screen Y pixels = Z*4), smoothed normal,
        /// and ambient occlusion at normalized tile coordinates (u, v) in [0, 1].
        /// Guarantees C^1 continuity across all tile and chunk boundaries.
        /// </summary>
        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        public void EvaluateHermiteSubVertex(
            float u,
            float v,
            float tension,
            ref Vector3 cNormTop,
            ref Vector3 cNormRight,
            ref Vector3 cNormLeft,
            ref Vector3 cNormBottom,
            float cAoTop,
            float cAoRight,
            float cAoLeft,
            float cAoBottom,
            out float yOffset,
            out Vector3 normal,
            out float ao)
        {
            // 1D Hermite basis functions for u
            float u2 = u * u;
            float u3 = u2 * u;
            float h00u = 2f * u3 - 3f * u2 + 1f;
            float h01u = -2f * u3 + 3f * u2;
            float h10u = (u3 - 2f * u2 + u) * tension;
            float h11u = (u3 - u2) * tension;

            // 1D Hermite basis functions for v
            float v2 = v * v;
            float v3 = v2 * v;
            float h00v = 2f * v3 - 3f * v2 + 1f;
            float h01v = -2f * v3 + 3f * v2;
            float h10v = (v3 - 2f * v2 + v) * tension;
            float h11v = (v3 - v2) * tension;

            // Interpolate along u for top edge (v=0) and bottom edge (v=1)
            float pTop = h00u * YOffsets.Top + h01u * YOffsets.Right + h10u * SlopeTop.X + h11u * SlopeRight.X;
            float pBot = h00u * YOffsets.Left + h01u * YOffsets.Bottom + h10u * SlopeLeft.X + h11u * SlopeBottom.X;

            // Interpolate v-tangents along u (linear blend of corner v-slopes keeps zero twist needed)
            float dvTop = (1f - u) * SlopeTop.Y + u * SlopeRight.Y;
            float dvBot = (1f - u) * SlopeLeft.Y + u * SlopeBottom.Y;

            // Final bicubic Hermite elevation offset (in screen Y pixels = Z * 4)
            yOffset = h00v * pTop + h01v * pBot + h10v * dvTop + h11v * dvBot;

            // Bilinear + smoothstep normal interpolation
            Vector3 nTop = Vector3.Lerp(cNormTop, cNormRight, h01u);
            Vector3 nBot = Vector3.Lerp(cNormLeft, cNormBottom, h01u);
            normal = Vector3.Lerp(nTop, nBot, h01v);
            if (normal.LengthSquared() > 0.0001f)
                normal.Normalize();
            else
                normal = new Vector3(0f, 0f, 1f);

            // Smooth AO interpolation
            float aoT = cAoTop + (cAoRight - cAoTop) * h01u;
            float aoB = cAoLeft + (cAoBottom - cAoLeft) * h01u;
            ao = aoT + (aoB - aoT) * h01v;
        }

        public int CollectNeighborBlends(bool smoothTerrain, LandNeighborBlend[] buffer, float blendStrength01 = 0.36f)
        {
            // Keep blends subtle. Skip if smoothTerrain is disabled, no TexID, or if the tile itself is wet land (unless coastline or under static water).
            if (!smoothTerrain || buffer.Length == 0 || blendStrength01 <= 0.001f || TileData.TexID == 0 || (TileData.IsWet && !IsCoastline(Graphic)))
                return 0;

            ref readonly var selfTex = ref Client.Game.UO.Texmaps.GetTexmap(TileData.TexID);
            if (selfTex.Texture == null)
                return 0;

            var map = World.Map;
            if (map == null)
                return 0;

            bool underWater = HasWaterStaticOver(map, X, Y);
            // Edge weight: configurable via blendStrength01 (default 0.36f), slightly boosted under water or on slopes.
            float e = underWater ? Math.Min(blendStrength01 * 1.15f, 0.85f) : (IsCoastline(Graphic) || IsStretched ? blendStrength01 : blendStrength01 * 0.82f);
            float c = e * 0.75f; // Diagonal corner weight prevents sharp V-tips at corners

            int count = 0;
            // 4 Direct edge neighbors:
            // Corners are: a0=Top(0,0), a1=Right(1,0), a2=Left(0,1), a3=Bottom(1,1)
            TryAddBlend(map, X + 1, Y, TileData.TexID, underWater, 0f, e, 0f, e, buffer, ref count);     // +X (Right-Bottom edge)
            TryAddBlend(map, X, Y + 1, TileData.TexID, underWater, 0f, 0f, e, e, buffer, ref count);     // +Y (Left-Bottom edge)
            TryAddBlend(map, X - 1, Y, TileData.TexID, underWater, e, 0f, e, 0f, buffer, ref count);     // -X (Top-Left edge)
            TryAddBlend(map, X, Y - 1, TileData.TexID, underWater, e, e, 0f, 0f, buffer, ref count);     // -Y (Top-Right edge)

            // 4 Diagonal corner neighbors (accumulated into matching texture entries so corner transitions are rounded, not spiky):
            TryAddBlend(map, X - 1, Y - 1, TileData.TexID, underWater, c, 0f, 0f, 0f, buffer, ref count); // Top corner (0,0)
            TryAddBlend(map, X + 1, Y - 1, TileData.TexID, underWater, 0f, c, 0f, 0f, buffer, ref count); // Right corner (1,0)
            TryAddBlend(map, X - 1, Y + 1, TileData.TexID, underWater, 0f, 0f, c, 0f, buffer, ref count); // Left corner (0,1)
            TryAddBlend(map, X + 1, Y + 1, TileData.TexID, underWater, 0f, 0f, 0f, c, buffer, ref count); // Bottom corner (1,1)

            return count;
        }

        private static void TryAddBlend(
            Map.Map map,
            int x,
            int y,
            ushort selfTexId,
            bool selfUnderWater,
            float a0,
            float a1,
            float a2,
            float a3,
            LandNeighborBlend[] buffer,
            ref int count)
        {
            Land neighbor = FindLand(map, x, y);
            if (neighbor == null
                || neighbor.TileData.TexID == 0
                || neighbor.TileData.TexID == selfTexId)
            {
                return;
            }

            // If the neighbor is wet land, we only blend towards it if we are under water, or if neighbor/self is a coastline
            if (neighbor.TileData.IsWet && !selfUnderWater && !IsCoastline(neighbor.Graphic))
            {
                return;
            }

            ref readonly var tex = ref Client.Game.UO.Texmaps.GetTexmap(neighbor.TileData.TexID);
            if (tex.Texture == null)
                return;

            // Merge with existing entry if the same neighbor texture is already present on another edge/corner
            for (int i = 0; i < count; i++)
            {
                if (buffer[i].Texture == tex.Texture && buffer[i].UV == tex.UV)
                {
                    buffer[i] = new LandNeighborBlend(
                        tex.Texture,
                        tex.UV,
                        Math.Max(buffer[i].A0, a0),
                        Math.Max(buffer[i].A1, a1),
                        Math.Max(buffer[i].A2, a2),
                        Math.Max(buffer[i].A3, a3)
                    );
                    return;
                }
            }

            if (count >= buffer.Length)
                return;

            buffer[count++] = new LandNeighborBlend(tex.Texture, tex.UV, a0, a1, a2, a3);
        }

        public static bool HasWaterStaticOver(Map.Map map, int x, int y)
        {
            GameObject obj = map.GetTile(x, y, false);
            while (obj != null)
            {
                if (obj is Static st && ClassicUO.Game.Map.WaterMeshBuilder.IsWaterStatic(st.Graphic, ref st.ItemData))
                    return true;

                obj = obj.TNext;
            }

            return false;
        }

        private static Land FindLand(Map.Map map, int x, int y)
        {
            GameObject obj = map.GetTile(x, y, false);
            while (obj != null)
            {
                if (obj is Land land)
                    return land;

                obj = obj.TNext;
            }

            return null;
        }
    }

    internal readonly struct LandNeighborBlend
    {
        public readonly Texture2D Texture;
        public readonly Rectangle UV;
        public readonly float A0;
        public readonly float A1;
        public readonly float A2;
        public readonly float A3;

        public LandNeighborBlend(Texture2D texture, Rectangle uv, float a0, float a1, float a2, float a3)
        {
            Texture = texture;
            UV = uv;
            A0 = a0;
            A1 = a1;
            A2 = a2;
            A3 = a3;
        }
    }
}
