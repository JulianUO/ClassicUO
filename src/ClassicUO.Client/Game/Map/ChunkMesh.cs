// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Runtime.CompilerServices;
using ClassicUO.Assets;
using ClassicUO.Configuration;
using ClassicUO.Game.Data;
using ClassicUO.Game.GameObjects;
using ClassicUO.Game.Managers;
using ClassicUO.IO;
using ClassicUO.Renderer;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using static ClassicUO.Renderer.UltimaBatcher2D;

namespace ClassicUO.Game.Map
{
    /// <summary>
    /// Tracks per-texture sprite counts and write cursors for bucket-insert building.
    /// Avoids dictionary overhead by using linear search (typically &lt; 20 unique textures per chunk).
    /// </summary>
    internal struct TextureBucketTracker
    {
        private Texture2D[] _textures;
        private int[] _counts;
        private int[] _cursors;
        private int _bucketCount;

        public TextureBucketTracker(int initialCapacity)
        {
            _textures = new Texture2D[initialCapacity];
            _counts = new int[initialCapacity];
            _cursors = new int[initialCapacity];
            _bucketCount = 0;
        }

        public void Clear()
        {
            if (_bucketCount > 0)
                Array.Clear(_textures, 0, _bucketCount);
            _bucketCount = 0;
        }

        /// <summary>
        /// Registers a texture during pass 1 (counting phase).
        /// </summary>
        public void Count(Texture2D texture, int amount = 1)
        {
            for (int i = 0; i < _bucketCount; i++)
            {
                if (_textures[i] == texture)
                {
                    _counts[i] += amount;
                    return;
                }
            }

            if (_bucketCount >= _textures.Length)
            {
                int newSize = _textures.Length * 2;
                Array.Resize(ref _textures, newSize);
                Array.Resize(ref _counts, newSize);
                Array.Resize(ref _cursors, newSize);
            }

            _textures[_bucketCount] = texture;
            _counts[_bucketCount] = amount;
            _bucketCount++;
        }

        /// <summary>
        /// Computes prefix-sum offsets from the counts. Returns total sprite count.
        /// After this, GetNextIndex() can be called during pass 2.
        /// </summary>
        public int ComputeOffsets()
        {
            int offset = 0;
            for (int i = 0; i < _bucketCount; i++)
            {
                _cursors[i] = offset;
                offset += _counts[i];
            }
            return offset;
        }

        /// <summary>
        /// Returns the next write index for this texture and advances its cursor.
        /// </summary>
        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        public int GetNextIndex(Texture2D texture, int amount = 1)
        {
            for (int i = 0; i < _bucketCount; i++)
            {
                if (_textures[i] == texture)
                {
                    int cur = _cursors[i];
                    _cursors[i] = cur + amount;
                    return cur;
                }
            }

            // Should never happen if pass 1 counted correctly
            return -1;
        }
    }

    internal sealed class ChunkMesh
    {
        public readonly MeshLayer Land = new();
        public readonly MeshLayer LandBlends = new();
        public readonly MeshLayer SubmergedStatics = new();
        public readonly MeshLayer Statics = new();
        public readonly ClassicUO.Renderer.Terrain3D.TerrainChunkMesh Terrain3D = new();
        public readonly ClassicUO.Renderer.Water.WaterChunkMesh Water = new();

        public bool IsDirty = true;
        public bool BuiltWithSmoothTerrain;
        public bool BuiltWithWater3D;
        public bool BuiltWithTerrain3D;
        public int BuiltWithSubdivisionLevel = 3;
        public int BuiltWithCurveTension = 85;
        public int BuiltWithNormalRelief = 110;
        public int BuiltWithTransitionSoftness = 75;
        public int BuiltWithAmbientOcclusion = 45;
        public int BuiltWithBlendStrength = 36;

        private bool _animatedWaterEffect;
        private bool _smoothTerrain;
        private bool _water3D;
        private bool _terrain3D;
        private int _subdivisionLevel = 3;
        private float _curveTension = 0.85f;
        private float _normalRelief = 1.10f;
        private float _transitionSoftness = 0.75f;
        private float _ambientOcclusion = 0.45f;
        private float _blendStrength = 0.36f;
        private TextureBucketTracker _landBuckets = new(16);
        private TextureBucketTracker _blendBuckets = new(16);
        private TextureBucketTracker _submergedBuckets = new(16);
        private TextureBucketTracker _staticsBuckets = new(32);
        private readonly LandNeighborBlend[] _blendScratch = new LandNeighborBlend[4];

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        public void MarkDirtyIfNeeded(GameObject obj)
        {
            if (!IsDirty && obj is GameObjects.Land or Static or Multi)
                IsDirty = true;
        }

        public void Build(Chunk chunk, World world, GraphicsDevice graphicsDevice)
        {
            Land.Reset();
            LandBlends.Reset();
            Statics.Reset();
            IsDirty = false;

            var profile = ProfileManager.CurrentProfile;
            if (profile == null)
                return;

            _animatedWaterEffect = profile.AnimatedWaterEffect;
            _smoothTerrain = profile.SmoothTerrain;
            BuiltWithSmoothTerrain = _smoothTerrain;
            _water3D = profile.Water3D && ClassicUO.Renderer.Water.WaterRenderer.EnsureInitialized(graphicsDevice);
            BuiltWithWater3D = _water3D;
            _terrain3D = profile.Terrain3D;
            BuiltWithTerrain3D = _terrain3D;
            _subdivisionLevel = Math.Clamp(profile.TerrainSubdivisionLevel, 1, 4);
            BuiltWithSubdivisionLevel = _subdivisionLevel;
            BuiltWithCurveTension = Math.Clamp(profile.TerrainCurveTension, 0, 100);
            _curveTension = BuiltWithCurveTension * 0.01f;
            BuiltWithNormalRelief = Math.Clamp(profile.TerrainNormalRelief, 0, 250);
            _normalRelief = BuiltWithNormalRelief * 0.01f;
            BuiltWithTransitionSoftness = Math.Clamp(profile.TerrainTransitionSoftness, 0, 100);
            _transitionSoftness = BuiltWithTransitionSoftness * 0.01f;
            BuiltWithAmbientOcclusion = Math.Clamp(profile.TerrainAmbientOcclusion, 0, 100);
            _ambientOcclusion = BuiltWithAmbientOcclusion * 0.01f;
            BuiltWithBlendStrength = Math.Clamp(profile.TerrainBlendStrength, 0, 80);
            _blendStrength = BuiltWithBlendStrength * 0.01f;
            Water.Reset();

            // Pass 1: count sprites per texture
            _landBuckets.Clear();
            _blendBuckets.Clear();
            _submergedBuckets.Clear();
            _staticsBuckets.Clear();

            for (int x = 0; x < 8; x++)
            {
                for (int y = 0; y < 8; y++)
                {
                    for (var obj = chunk.GetHeadObject(x, y); obj != null; obj = obj.TNext)
                    {
                        obj.InChunkMesh = false;
                        obj.InSubmergedMesh = false;
                        obj.MeshSpriteIndex = -1;

                        switch (obj)
                        {
                            case GameObjects.Land land:
                                land.ResetMeshBlends();
                                CountLand(land);
                                break;

                            case Static staticObj:
                                CountStatic(staticObj, chunk, x, y);
                                break;

                            case Multi multi:
                                CountMulti(multi);
                                break;
                        }
                    }
                }
            }

            int landTotal = _landBuckets.ComputeOffsets();
            int blendTotal = _blendBuckets.ComputeOffsets();
            int submergedTotal = _submergedBuckets.ComputeOffsets();
            int staticsTotal = _staticsBuckets.ComputeOffsets();

            Land.EnsureCapacity(landTotal);
            Land.Count = landTotal;
            LandBlends.EnsureCapacity(blendTotal);
            LandBlends.Count = blendTotal;
            SubmergedStatics.EnsureCapacity(submergedTotal);
            SubmergedStatics.Count = submergedTotal;
            Statics.EnsureCapacity(staticsTotal);
            Statics.Count = staticsTotal;

            // Pass 2: write sprites at their final sorted positions
            for (int x = 0; x < 8; x++)
            {
                for (int y = 0; y < 8; y++)
                {
                    for (var obj = chunk.GetHeadObject(x, y); obj != null; obj = obj.TNext)
                    {
                        switch (obj)
                        {
                            case GameObjects.Land land:
                                TryAddLand(land);
                                break;

                            case Static staticObj:
                                TryAddStatic(staticObj, chunk, x, y);
                                break;

                            case Multi multi:
                                TryAddMulti(multi);
                                break;
                        }
                    }
                }
            }

            Land.UploadVertexBuffer(graphicsDevice);
            LandBlends.UploadVertexBuffer(graphicsDevice);
            SubmergedStatics.UploadVertexBuffer(graphicsDevice);
            Statics.UploadVertexBuffer(graphicsDevice);

            if (_water3D)
                WaterMeshBuilder.Build(Water, chunk, world, graphicsDevice);

            Terrain3D.Build(graphicsDevice, chunk.X, chunk.Y, (x, y) => world.Map.GetTileZ(x, y));
        }

        public void Clear()
        {
            Land.Reset();
            Land.Dispose();
            LandBlends.Reset();
            LandBlends.Dispose();
            SubmergedStatics.Reset();
            SubmergedStatics.Dispose();
            Statics.Reset();
            Statics.Dispose();
            Terrain3D.Dispose();
            Water.Dispose();
            IsDirty = true;
        }

        /// <summary>
        /// Resets mesh state for pool reuse. Keeps GPU buffers and arrays allocated.
        /// </summary>
        public void SoftClear()
        {
            Land.SoftReset();
            LandBlends.SoftReset();
            SubmergedStatics.SoftReset();
            Statics.SoftReset();
            _landBuckets.Clear();
            _blendBuckets.Clear();
            _submergedBuckets.Clear();
            _staticsBuckets.Clear();
            Water.Reset();
            IsDirty = true;
        }

        #region Pass 1: Texture counting

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        private int GetAdaptiveSubdivision(GameObjects.Land land, int blendCount)
        {
            if (_subdivisionLevel <= 1)
                return 1;

            // Adaptive: subdivide if the tile has elevation difference / slope curvature, or if it has neighbor blends
            if (land.HasCurvature || blendCount > 0)
                return _subdivisionLevel;

            return 1;
        }

        private void CountLand(GameObjects.Land land)
        {
            if (!land.AllowedToDraw || land.IsDestroyed)
                return;

            if ((_animatedWaterEffect || _water3D) && land.TileData.IsWet)
                return;

            int blendCount = land.CollectNeighborBlends(_smoothTerrain, _blendScratch, _blendStrength);
            int subdiv = 1;

            Texture2D texture;
            if (land.ShouldDrawTexmap(_smoothTerrain, _terrain3D))
            {
                ref readonly var texmapInfo = ref Client.Game.UO.Texmaps.GetTexmap(
                    Client.Game.UO.FileManager.TileData.LandData[land.Graphic].TexID
                );

                if (texmapInfo.Texture != null)
                {
                    texture = texmapInfo.Texture;
                    subdiv = GetAdaptiveSubdivision(land, blendCount);
                }
                else
                {
                    ref readonly var artInfo = ref Client.Game.UO.Arts.GetLand(land.Graphic);
                    if (artInfo.Texture == null)
                        return;
                    texture = artInfo.Texture;
                }
            }
            else
            {
                ref readonly var artInfo = ref Client.Game.UO.Arts.GetLand(land.Graphic);
                if (artInfo.Texture == null)
                    return;
                texture = artInfo.Texture;
            }

            int quadCount = subdiv * subdiv;
            _landBuckets.Count(texture, quadCount);

            for (int i = 0; i < blendCount; i++)
                _blendBuckets.Count(_blendScratch[i].Texture, quadCount);
        }

        private void CountStatic(Static staticObj, Chunk chunk, int lx, int ly)
        {
            if (!staticObj.AllowedToDraw || staticObj.IsDestroyed)
                return;

            if (_water3D && WaterMeshBuilder.IsWaterStatic(staticObj.Graphic, ref staticObj.ItemData))
            {
                staticObj.InChunkMesh = true;
                return;
            }

            bool submerged = _water3D && IsSubmergedStatic(staticObj, chunk, lx, ly);
            CountStaticLike(ref staticObj.ItemData, staticObj.Graphic, submerged);
        }

        private void CountMulti(Multi multi)
        {
            if (!multi.AllowedToDraw || multi.IsDestroyed)
                return;

            if (multi.State != 0)
                return;

            CountStaticLike(ref multi.ItemData, multi.Graphic, false);
        }

        private void CountStaticLike(ref StaticTiles itemData, ushort graphic, bool submerged)
        {
            if (!submerged && IsStaticExcludedFromMesh(graphic, ref itemData))
                return;
            if (submerged && (itemData.IsInternal || itemData.IsAnimated))
                return;

            ref readonly var artInfo = ref Client.Game.UO.Arts.GetArt(graphic);
            if (artInfo.Texture == null)
                return;

            if (submerged)
                _submergedBuckets.Count(artInfo.Texture);
            else
                _staticsBuckets.Count(artInfo.Texture);
        }

        #endregion

        #region Pass 2: Vertex building

        private void TryAddLand(GameObjects.Land land)
        {
            if (!land.AllowedToDraw || land.IsDestroyed)
                return;

            if (_water3D && land.TileData.IsWet)
            {
                land.InChunkMesh = true;
                return;
            }

            if (_animatedWaterEffect && land.TileData.IsWet)
                return;

            bool useTexmap = land.ShouldDrawTexmap(_smoothTerrain, _terrain3D);

            byte landShader = _terrain3D ? ShaderHueTranslator.SHADER_TERRAIN_3D : ShaderHueTranslator.SHADER_LAND;
            byte landHuedShader = _terrain3D ? ShaderHueTranslator.SHADER_TERRAIN_3D_HUED : ShaderHueTranslator.SHADER_LAND_HUED;

            ushort hue = land.Hue;
            Vector3 hueVec;
            if (hue != 0)
            {
                hueVec.X = hue - 1;
                hueVec.Y = useTexmap
                    ? landHuedShader
                    : ShaderHueTranslator.SHADER_HUED;
            }
            else
            {
                hueVec.X = 0;
                hueVec.Y = useTexmap
                    ? landShader
                    : (_terrain3D ? ShaderHueTranslator.SHADER_TERRAIN_3D : ShaderHueTranslator.SHADER_NONE);
            }
            hueVec.Z = 1f;

            float depth = land.CalculateDepthZ() + 0.5f;
            int baseX = (land.X - land.Y) * 22 - 22;
            int baseY = (land.X + land.Y) * 22 - (land.Z << 2) - 22;

            if (useTexmap)
            {
                ref readonly var texmapInfo = ref Client.Game.UO.Texmaps.GetTexmap(
                    Client.Game.UO.FileManager.TileData.LandData[land.Graphic].TexID
                );

                if (texmapInfo.Texture != null)
                {
                    int blendCount = land.CollectNeighborBlends(_smoothTerrain, _blendScratch, _blendStrength);
                    int subdiv = GetAdaptiveSubdivision(land, blendCount);
                    int quadCount = subdiv * subdiv;

                    int idx = _landBuckets.GetNextIndex(texmapInfo.Texture, quadCount);
                    land.MeshSpriteIndex = idx;
                    land.MeshSpriteCount = (byte)quadCount;

                    Vector3 cNormTop = GameObjects.Land.EvalCornerNormal(ref land.NormalTop, land.BorderTop, _normalRelief, _transitionSoftness);
                    Vector3 cNormRight = GameObjects.Land.EvalCornerNormal(ref land.NormalRight, land.BorderRight, _normalRelief, _transitionSoftness);
                    Vector3 cNormLeft = GameObjects.Land.EvalCornerNormal(ref land.NormalLeft, land.BorderLeft, _normalRelief, _transitionSoftness);
                    Vector3 cNormBottom = GameObjects.Land.EvalCornerNormal(ref land.NormalBottom, land.BorderBottom, _normalRelief, _transitionSoftness);

                    float cAoTop = GameObjects.Land.EvalCornerAO(land.ConcavityTop, land.BorderTop, _ambientOcclusion, _transitionSoftness);
                    float cAoRight = GameObjects.Land.EvalCornerAO(land.ConcavityRight, land.BorderRight, _ambientOcclusion, _transitionSoftness);
                    float cAoLeft = GameObjects.Land.EvalCornerAO(land.ConcavityLeft, land.BorderLeft, _ambientOcclusion, _transitionSoftness);
                    float cAoBottom = GameObjects.Land.EvalCornerAO(land.ConcavityBottom, land.BorderBottom, _ambientOcclusion, _transitionSoftness);

                    int posY = baseY + (land.Z << 2);
                    if (subdiv <= 1)
                    {
                        WriteStretchedLand(
                            idx,
                            texmapInfo.Texture,
                            texmapInfo.UV,
                            baseX,
                            posY,
                            ref land.YOffsets,
                            ref cNormTop,
                            ref cNormRight,
                            ref cNormLeft,
                            ref cNormBottom,
                            hueVec,
                            depth,
                            cAoTop,
                            cAoRight,
                            cAoLeft,
                            cAoBottom
                        );
                    }
                    else
                    {
                        WriteSubdividedLandTo(
                            Land,
                            idx,
                            subdiv,
                            _curveTension,
                            land,
                            ref cNormTop,
                            ref cNormRight,
                            ref cNormLeft,
                            ref cNormBottom,
                            cAoTop,
                            cAoRight,
                            cAoLeft,
                            cAoBottom,
                            texmapInfo.Texture,
                            texmapInfo.UV,
                            baseX,
                            posY,
                            hueVec,
                            depth,
                            new Vector4(1f, 1f, 1f, 1f)
                        );
                    }

                    land.InChunkMesh = true;
                    AddLandBlends(
                        land,
                        blendCount,
                        subdiv,
                        ref cNormTop,
                        ref cNormRight,
                        ref cNormLeft,
                        ref cNormBottom,
                        cAoTop,
                        cAoRight,
                        cAoLeft,
                        cAoBottom,
                        hueVec,
                        baseX,
                        posY,
                        depth
                    );
                    return;
                }
            }

            ref readonly var artInfo = ref Client.Game.UO.Arts.GetLand(land.Graphic);
            if (artInfo.Texture != null)
            {
                int idx = _landBuckets.GetNextIndex(artInfo.Texture, 1);
                land.MeshSpriteIndex = idx;
                land.MeshSpriteCount = 1;
                int destY = useTexmap ? baseY + (land.Z << 2) : baseY;
                Land.WriteQuadAt(
                    idx,
                    artInfo.Texture,
                    artInfo.UV,
                    baseX,
                    destY,
                    hueVec,
                    depth,
                    0f,
                    artInfo.DrawWidth,
                    artInfo.DrawHeight
                );
                land.InChunkMesh = true;
            }
        }

        private void AddLandBlends(
            GameObjects.Land land,
            int blendCount,
            int subdiv,
            ref Vector3 cNormTop,
            ref Vector3 cNormRight,
            ref Vector3 cNormLeft,
            ref Vector3 cNormBottom,
            float cAoTop,
            float cAoRight,
            float cAoLeft,
            float cAoBottom,
            Vector3 hueVec,
            int posX,
            int posY,
            float depth)
        {
            int quadCount = subdiv * subdiv;

            for (int i = 0; i < blendCount; i++)
            {
                ref readonly var blend = ref _blendScratch[i];
                int idx = _blendBuckets.GetNextIndex(blend.Texture, quadCount);
                var alpha = new Vector4(blend.A0, blend.A1, blend.A2, blend.A3);
                switch (i)
                {
                    case 0:
                        land.MeshBlend0 = idx;
                        land.MeshBlendAlpha0 = alpha;
                        break;
                    case 1:
                        land.MeshBlend1 = idx;
                        land.MeshBlendAlpha1 = alpha;
                        break;
                    case 2:
                        land.MeshBlend2 = idx;
                        land.MeshBlendAlpha2 = alpha;
                        break;
                    case 3:
                        land.MeshBlend3 = idx;
                        land.MeshBlendAlpha3 = alpha;
                        break;
                }

                if (subdiv <= 1)
                {
                    WriteStretchedLandBlend(
                        idx,
                        blend.Texture,
                        blend.UV,
                        posX,
                        posY,
                        ref land.YOffsets,
                        ref cNormTop,
                        ref cNormRight,
                        ref cNormLeft,
                        ref cNormBottom,
                        hueVec,
                        depth,
                        blend.A0,
                        blend.A1,
                        blend.A2,
                        blend.A3
                    );
                }
                else
                {
                    WriteSubdividedLandTo(
                        LandBlends,
                        idx,
                        subdiv,
                        _curveTension,
                        land,
                        ref cNormTop,
                        ref cNormRight,
                        ref cNormLeft,
                        ref cNormBottom,
                        cAoTop,
                        cAoRight,
                        cAoLeft,
                        cAoBottom,
                        blend.Texture,
                        blend.UV,
                        posX,
                        posY,
                        hueVec,
                        depth,
                        alpha
                    );
                }
            }
        }

        /// <summary>
        /// Checks if a static/multi should be excluded from the chunk mesh.
        /// </summary>
        private static bool IsStaticExcludedFromMesh(ushort graphic, ref StaticTiles itemData)
        {
            if (itemData.IsInternal)
                return true;

            if (itemData.IsAnimated)
                return true;

            if (itemData.IsFoliage)
                return true;

            if (StaticFilters.IsTree(graphic, out _))
                return true;

            if (StaticFilters.IsRock(graphic))
                return true;

            return false;
        }

        private void TryAddStatic(Static staticObj, Chunk chunk, int lx, int ly)
        {
            if (!staticObj.AllowedToDraw || staticObj.IsDestroyed)
                return;

            if (_water3D && WaterMeshBuilder.IsWaterStatic(staticObj.Graphic, ref staticObj.ItemData))
            {
                staticObj.InChunkMesh = true;
                return;
            }

            bool submerged = _water3D && IsSubmergedStatic(staticObj, chunk, lx, ly);
            TryAddStaticLike(staticObj, ref staticObj.ItemData, staticObj.Graphic, staticObj.Hue, submerged);
        }

        private void TryAddMulti(Multi multi)
        {
            if (!multi.AllowedToDraw || multi.IsDestroyed)
                return;

            if (multi.State != 0)
                return;

            TryAddStaticLike(multi, ref multi.ItemData, multi.Graphic, multi.Hue, false);
        }

        private void TryAddStaticLike(GameObject obj, ref StaticTiles itemData, ushort graphic, ushort hue, bool submerged)
        {
            if (!submerged && IsStaticExcludedFromMesh(graphic, ref itemData))
                return;
            if (submerged && (itemData.IsInternal || itemData.IsAnimated))
                return;

            Vector3 hueVec = ShaderHueTranslator.GetHueVector(hue, itemData.IsPartialHue, 1f);

            float depth = obj.CalculateDepthZ() + 0.5f;
            int baseX = (obj.X - obj.Y) * 22 - 22;
            int baseY = (obj.X + obj.Y) * 22 - (obj.Z << 2) - 22;

            ref readonly var artInfo = ref Client.Game.UO.Arts.GetArt(graphic);
            if (artInfo.Texture == null)
                return;

            ref var artIndex = ref Client.Game.UO.FileManager.Arts.File.GetValidRefEntry(graphic + 0x4000);
            artIndex.Width = (short)((artInfo.DrawWidth >> 1) - 22);
            artIndex.Height = (short)(artInfo.DrawHeight - 44);

            int posX = baseX - artIndex.Width;
            int posY = baseY - artIndex.Height;

            if (submerged)
            {
                int idx = _submergedBuckets.GetNextIndex(artInfo.Texture);
                obj.MeshSpriteIndex = idx;
                SubmergedStatics.WriteQuadAt(
                    idx,
                    artInfo.Texture,
                    artInfo.UV,
                    posX,
                    posY,
                    hueVec,
                    depth,
                    0f,
                    artInfo.DrawWidth,
                    artInfo.DrawHeight
                );
                obj.InChunkMesh = true;
                obj.InSubmergedMesh = true;
            }
            else
            {
                int idx = _staticsBuckets.GetNextIndex(artInfo.Texture);
                obj.MeshSpriteIndex = idx;
                Statics.WriteQuadAt(
                    idx,
                    artInfo.Texture,
                    artInfo.UV,
                    posX,
                    posY,
                    hueVec,
                    depth,
                    0f,
                    artInfo.DrawWidth,
                    artInfo.DrawHeight
                );
                obj.InChunkMesh = true;
                obj.InSubmergedMesh = false;
            }
        }

        private static bool IsSubmergedStatic(Static staticObj, Chunk chunk, int lx, int ly)
        {
            ref var itemData = ref staticObj.ItemData;

            // Never treat walkable surfaces, bridges, roofs, doors, or walls as submerged
            if (itemData.IsBridge || itemData.IsSurface || itemData.IsRoof || itemData.IsDoor || itemData.IsWall)
                return false;

            if (GetTileWaterSurfaceZ(chunk, lx, ly, out sbyte waterZ))
            {
                int topZ = staticObj.Z + itemData.Height;
                // An object is submerged if it starts beneath the water surface and does not extend above it (<= waterZ)
                if (staticObj.Z < waterZ && topZ <= waterZ)
                    return true;
            }

            return false;
        }

        private static bool GetTileWaterSurfaceZ(Chunk chunk, int lx, int ly, out sbyte waterZ)
        {
            waterZ = 0;
            sbyte topWaterZ = sbyte.MinValue;
            bool found = false;

            for (var obj = chunk.GetHeadObject(lx, ly); obj != null; obj = obj.TNext)
            {
                if (obj.IsDestroyed)
                    continue;

                switch (obj)
                {
                    case GameObjects.Land land:
                        if (land.TileData.IsWet)
                        {
                            if (land.Z > topWaterZ)
                                topWaterZ = (sbyte)land.Z;
                            found = true;
                        }
                        break;

                    case Static st:
                        if (st.AllowedToDraw && WaterMeshBuilder.IsWaterStatic(st.Graphic, ref st.ItemData))
                        {
                            if (st.Z > topWaterZ)
                                topWaterZ = (sbyte)st.Z;
                            found = true;
                        }
                        break;
                }
            }

            if (found)
            {
                waterZ = topWaterZ;
                return true;
            }

            return false;
        }

        private void WriteStretchedLand(
            int index,
            Texture2D texture, Rectangle sourceRect,
            int posX, int posY,
            ref YOffsets yOffsets,
            ref Vector3 normalTop, ref Vector3 normalRight,
            ref Vector3 normalLeft, ref Vector3 normalBottom,
            Vector3 hue, float depth,
            float aoTop = 1f, float aoRight = 1f, float aoLeft = 1f, float aoBottom = 1f,
            float alphaTop = 1f, float alphaRight = 1f, float alphaLeft = 1f, float alphaBottom = 1f)
        {
            WriteStretchedLandTo(
                Land,
                index,
                texture,
                sourceRect,
                posX,
                posY,
                ref yOffsets,
                ref normalTop,
                ref normalRight,
                ref normalLeft,
                ref normalBottom,
                hue,
                depth,
                aoTop,
                aoRight,
                aoLeft,
                aoBottom,
                alphaTop,
                alphaRight,
                alphaLeft,
                alphaBottom
            );
        }

        private void WriteStretchedLandBlend(
            int index,
            Texture2D texture, Rectangle sourceRect,
            int posX, int posY,
            ref YOffsets yOffsets,
            ref Vector3 normalTop, ref Vector3 normalRight,
            ref Vector3 normalLeft, ref Vector3 normalBottom,
            Vector3 hue, float depth, float alphaTop, float alphaRight, float alphaLeft, float alphaBottom)
        {
            WriteStretchedLandTo(
                LandBlends,
                index,
                texture,
                sourceRect,
                posX,
                posY,
                ref yOffsets,
                ref normalTop,
                ref normalRight,
                ref normalLeft,
                ref normalBottom,
                hue,
                depth,
                alphaTop,
                alphaRight,
                alphaLeft,
                alphaBottom
            );
        }

        private static void WriteStretchedLandTo(
            MeshLayer layer,
            int index,
            Texture2D texture, Rectangle sourceRect,
            int posX, int posY,
            ref YOffsets yOffsets,
            ref Vector3 normalTop, ref Vector3 normalRight,
            ref Vector3 normalLeft, ref Vector3 normalBottom,
            Vector3 hue, float depth,
            float aoTop = 1f, float aoRight = 1f, float aoLeft = 1f, float aoBottom = 1f,
            float alphaTop = 1f, float alphaRight = 1f, float alphaLeft = 1f, float alphaBottom = 1f)
        {
            ref var vertex = ref layer.Vertices[index];

            // Half-pixel inset to prevent texture bleeding at tile seams
            float sourceX = (sourceRect.X + 0.5f) / (float)texture.Width;
            float sourceY = (sourceRect.Y + 0.5f) / (float)texture.Height;
            float sourceW = (sourceRect.Width - 1f) / (float)texture.Width;
            float sourceH = (sourceRect.Height - 1f) / (float)texture.Height;

            vertex.TextureCoordinate0.X = sourceX;
            vertex.TextureCoordinate0.Y = sourceY;
            vertex.TextureCoordinate0.Z = aoTop;
            vertex.TextureCoordinate1.X = sourceW + sourceX;
            vertex.TextureCoordinate1.Y = sourceY;
            vertex.TextureCoordinate1.Z = aoRight;
            vertex.TextureCoordinate2.X = sourceX;
            vertex.TextureCoordinate2.Y = sourceH + sourceY;
            vertex.TextureCoordinate2.Z = aoLeft;
            vertex.TextureCoordinate3.X = sourceW + sourceX;
            vertex.TextureCoordinate3.Y = sourceH + sourceY;
            vertex.TextureCoordinate3.Z = aoBottom;

            vertex.Normal0 = normalTop;
            vertex.Normal1 = normalRight;
            vertex.Normal2 = normalLeft;
            vertex.Normal3 = normalBottom;

            vertex.Position0.X = posX + 22;
            vertex.Position0.Y = posY - yOffsets.Top;
            vertex.Position1.X = posX + 44;
            vertex.Position1.Y = posY + (22 - yOffsets.Right);
            vertex.Position2.X = posX;
            vertex.Position2.Y = posY + (22 - yOffsets.Left);
            vertex.Position3.X = posX + 22;
            vertex.Position3.Y = posY + (44 - yOffsets.Bottom);

            vertex.Position0.Z = vertex.Position1.Z = vertex.Position2.Z = vertex.Position3.Z = depth;

            vertex.Hue0 = hue;
            vertex.Hue1 = hue;
            vertex.Hue2 = hue;
            vertex.Hue3 = hue;
            vertex.Hue0.Z *= alphaTop;
            vertex.Hue1.Z *= alphaRight;
            vertex.Hue2.Z *= alphaLeft;
            vertex.Hue3.Z *= alphaBottom;

            layer.Textures[index] = texture;
        }

        private static void WriteSubdividedLandTo(
            MeshLayer layer,
            int baseIndex,
            int subdiv,
            float tension,
            GameObjects.Land land,
            ref Vector3 cNormTop,
            ref Vector3 cNormRight,
            ref Vector3 cNormLeft,
            ref Vector3 cNormBottom,
            float cAoTop,
            float cAoRight,
            float cAoLeft,
            float cAoBottom,
            Texture2D texture,
            Rectangle sourceRect,
            int posX,
            int posY,
            Vector3 hue,
            float depth,
            Vector4 alphaCorners)
        {
            // Half-pixel inset to prevent texture bleeding at tile seams
            float sourceX = (sourceRect.X + 0.5f) / (float)texture.Width;
            float sourceY = (sourceRect.Y + 0.5f) / (float)texture.Height;
            float sourceW = (sourceRect.Width - 1f) / (float)texture.Width;
            float sourceH = (sourceRect.Height - 1f) / (float)texture.Height;

            float invN = 1f / subdiv;
            int subIdx = 0;

            for (int sy = 0; sy < subdiv; sy++)
            {
                float v0 = sy * invN;
                float v1 = (sy + 1) * invN;

                for (int sx = 0; sx < subdiv; sx++)
                {
                    float u0 = sx * invN;
                    float u1 = (sx + 1) * invN;

                    ref var vertex = ref layer.Vertices[baseIndex + subIdx];

                    // Evaluate 4 corners of this sub-quad on the Hermite bicubic surface:
                    // Corner 0: (u0, v0) [Top]
                    // Corner 1: (u1, v0) [Right]
                    // Corner 2: (u0, v1) [Left]
                    // Corner 3: (u1, v1) [Bottom]
                    land.EvaluateHermiteSubVertex(u0, v0, tension, ref cNormTop, ref cNormRight, ref cNormLeft, ref cNormBottom, cAoTop, cAoRight, cAoLeft, cAoBottom, out float yOff0, out vertex.Normal0, out float ao0);
                    land.EvaluateHermiteSubVertex(u1, v0, tension, ref cNormTop, ref cNormRight, ref cNormLeft, ref cNormBottom, cAoTop, cAoRight, cAoLeft, cAoBottom, out float yOff1, out vertex.Normal1, out float ao1);
                    land.EvaluateHermiteSubVertex(u0, v1, tension, ref cNormTop, ref cNormRight, ref cNormLeft, ref cNormBottom, cAoTop, cAoRight, cAoLeft, cAoBottom, out float yOff2, out vertex.Normal2, out float ao2);
                    land.EvaluateHermiteSubVertex(u1, v1, tension, ref cNormTop, ref cNormRight, ref cNormLeft, ref cNormBottom, cAoTop, cAoRight, cAoLeft, cAoBottom, out float yOff3, out vertex.Normal3, out float ao3);

                    vertex.TextureCoordinate0.X = sourceX + u0 * sourceW;
                    vertex.TextureCoordinate0.Y = sourceY + v0 * sourceH;
                    vertex.TextureCoordinate0.Z = ao0;

                    vertex.TextureCoordinate1.X = sourceX + u1 * sourceW;
                    vertex.TextureCoordinate1.Y = sourceY + v0 * sourceH;
                    vertex.TextureCoordinate1.Z = ao1;

                    vertex.TextureCoordinate2.X = sourceX + u0 * sourceW;
                    vertex.TextureCoordinate2.Y = sourceY + v1 * sourceH;
                    vertex.TextureCoordinate2.Z = ao2;

                    vertex.TextureCoordinate3.X = sourceX + u1 * sourceW;
                    vertex.TextureCoordinate3.Y = sourceY + v1 * sourceH;
                    vertex.TextureCoordinate3.Z = ao3;

                    // Isometric screen coordinates for (u, v) in [0, 1]^2:
                    // X(u, v) = posX + 22 + (u - v) * 22
                    // Y(u, v) = posY + (u + v) * 22 - yOffset(u, v)
                    vertex.Position0.X = posX + 22f + (u0 - v0) * 22f;
                    vertex.Position0.Y = posY + (u0 + v0) * 22f - yOff0;

                    vertex.Position1.X = posX + 22f + (u1 - v0) * 22f;
                    vertex.Position1.Y = posY + (u1 + v0) * 22f - yOff1;

                    vertex.Position2.X = posX + 22f + (u0 - v1) * 22f;
                    vertex.Position2.Y = posY + (u0 + v1) * 22f - yOff2;

                    vertex.Position3.X = posX + 22f + (u1 - v1) * 22f;
                    vertex.Position3.Y = posY + (u1 + v1) * 22f - yOff3;

                    vertex.Position0.Z = vertex.Position1.Z = vertex.Position2.Z = vertex.Position3.Z = depth;

                    vertex.Hue0 = hue;
                    vertex.Hue1 = hue;
                    vertex.Hue2 = hue;
                    vertex.Hue3 = hue;

                    vertex.Hue0.Z *= GameObjects.Land.EvalBlendAlpha(ref alphaCorners, u0, v0);
                    vertex.Hue1.Z *= GameObjects.Land.EvalBlendAlpha(ref alphaCorners, u1, v0);
                    vertex.Hue2.Z *= GameObjects.Land.EvalBlendAlpha(ref alphaCorners, u0, v1);
                    vertex.Hue3.Z *= GameObjects.Land.EvalBlendAlpha(ref alphaCorners, u1, v1);

                    layer.Textures[baseIndex + subIdx] = texture;
                    subIdx++;
                }
            }
        }

        #endregion
    }
}
