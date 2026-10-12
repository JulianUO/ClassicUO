// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using System.IO;
using ClassicUO.Utility.Logging;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer.Terrain3D
{
    public enum TerrainCategory
    {
        Grass = 0,
        Dirt = 1,
        Rock = 2,
        Sand = 3,
        Snow = 4,
        Cobblestone = 5,
        Water = 6,
        Swamp = 7,
        Lava = 8,
        Unknown = 9
    }

    /// <summary>
    /// Represents a multi-channel PBR material for realistic terrain rendering:
    /// Albedo (Color), Normal Map (Micro-relief), Height Map (Displacement & Splatting), Roughness.
    /// </summary>
    public sealed class TerrainMaterial : IDisposable
    {
        public string Name { get; set; }
        public TerrainCategory Category { get; set; }
        public Texture2D Albedo { get; set; }
        public Texture2D NormalMap { get; set; }
        public Texture2D HeightMap { get; set; }
        public Texture2D RoughnessMap { get; set; }
        public float TextureScale { get; set; } = 1.0f;
        public float RoughnessDefault { get; set; } = 0.8f;
        public float SpecularIntensity { get; set; } = 0.2f;

        public void Dispose()
        {
            Albedo?.Dispose();
            NormalMap?.Dispose();
            HeightMap?.Dispose();
            RoughnessMap?.Dispose();
        }
    }

    /// <summary>
    /// Manages high-definition PBR terrain textures, mapping classic UO Land Graphic IDs
    /// into physical terrain materials with normal maps and height-based splatting.
    /// </summary>
    public static class TerrainMaterialManager
    {
        private static GraphicsDevice _graphicsDevice;
        private static readonly Dictionary<TerrainCategory, TerrainMaterial> _materials = new();
        private static readonly Dictionary<ushort, TerrainCategory> _graphicCategoryMap = new();
        private static string[] _searchRoots = Array.Empty<string>();

        public static void Initialize(GraphicsDevice device, params string[] searchRoots)
        {
            _graphicsDevice = device;
            _searchRoots = searchRoots ?? Array.Empty<string>();

            BuildDefaultCategoryMappings();
            LoadOrGenerateMaterials();
        }

        /// <summary>
        /// Maps classic UO Land Graphic IDs to semantic terrain categories.
        /// </summary>
        private static void BuildDefaultCategoryMappings()
        {
            _graphicCategoryMap.Clear();

            // Grass tiles (classic UO ranges: 0x0002..0x001B, 0x01AC..0x01DB, etc.)
            for (ushort i = 0x0002; i <= 0x001B; i++) _graphicCategoryMap[i] = TerrainCategory.Grass;
            for (ushort i = 0x01AC; i <= 0x01DB; i++) _graphicCategoryMap[i] = TerrainCategory.Grass;
            for (ushort i = 0x0282; i <= 0x0291; i++) _graphicCategoryMap[i] = TerrainCategory.Grass;

            // Dirt & furrowed ground
            for (ushort i = 0x001C; i <= 0x003A; i++) _graphicCategoryMap[i] = TerrainCategory.Dirt;
            for (ushort i = 0x009C; i <= 0x00A3; i++) _graphicCategoryMap[i] = TerrainCategory.Dirt;
            for (ushort i = 0x011E; i <= 0x0129; i++) _graphicCategoryMap[i] = TerrainCategory.Dirt;

            // Rock / Mountain / Cave
            for (ushort i = 0x00DC; i <= 0x010B; i++) _graphicCategoryMap[i] = TerrainCategory.Rock;
            for (ushort i = 0x021F; i <= 0x0243; i++) _graphicCategoryMap[i] = TerrainCategory.Rock;
            for (ushort i = 0x02F4; i <= 0x0303; i++) _graphicCategoryMap[i] = TerrainCategory.Rock;

            // Sand / Desert / Beach
            for (ushort i = 0x0016; i <= 0x0019; i++) _graphicCategoryMap[i] = TerrainCategory.Sand;
            for (ushort i = 0x0033; i <= 0x003A; i++) _graphicCategoryMap[i] = TerrainCategory.Sand;
            for (ushort i = 0x01A4; i <= 0x01AB; i++) _graphicCategoryMap[i] = TerrainCategory.Sand;

            // Snow & Ice
            for (ushort i = 0x010C; i <= 0x011D; i++) _graphicCategoryMap[i] = TerrainCategory.Snow;
            for (ushort i = 0x0179; i <= 0x018A; i++) _graphicCategoryMap[i] = TerrainCategory.Snow;

            // Cobblestone / Paver / Dungeon floors
            for (ushort i = 0x02E2; i <= 0x02F3; i++) _graphicCategoryMap[i] = TerrainCategory.Cobblestone;
            for (ushort i = 0x0515; i <= 0x052A; i++) _graphicCategoryMap[i] = TerrainCategory.Cobblestone;

            // Water
            for (ushort i = 0x00A8; i <= 0x00AB; i++) _graphicCategoryMap[i] = TerrainCategory.Water;
            for (ushort i = 0x0136; i <= 0x0137; i++) _graphicCategoryMap[i] = TerrainCategory.Water;
        }

        public static TerrainCategory GetCategory(ushort graphic)
        {
            if (_graphicCategoryMap.TryGetValue(graphic, out TerrainCategory cat))
                return cat;

            return TerrainCategory.Grass;
        }

        public static TerrainMaterial GetMaterial(TerrainCategory category)
        {
            if (_materials.TryGetValue(category, out TerrainMaterial mat))
                return mat;

            return _materials.GetValueOrDefault(TerrainCategory.Grass);
        }

        private static void LoadOrGenerateMaterials()
        {
            foreach (TerrainCategory cat in Enum.GetValues<TerrainCategory>())
            {
                string catName = cat.ToString().ToLowerInvariant();
                TerrainMaterial mat = TryLoadMaterialFromDisk(catName, cat);

                if (mat == null)
                {
                    mat = GenerateFallbackMaterial(cat);
                }

                _materials[cat] = mat;
            }

            Log.Trace($"[TerrainMaterialManager] Loaded {_materials.Count} realistic terrain materials.");
        }

        private static TerrainMaterial TryLoadMaterialFromDisk(string name, TerrainCategory cat)
        {
            if (_graphicsDevice == null)
                return null;

            foreach (string root in _searchRoots)
            {
                if (string.IsNullOrWhiteSpace(root))
                    continue;

                string terrainDir = Path.Combine(root, "textures", "terrain", name);
                if (!Directory.Exists(terrainDir))
                    continue;

                string albedoPath = Path.Combine(terrainDir, "albedo.png");
                string normalPath = Path.Combine(terrainDir, "normal.png");
                string heightPath = Path.Combine(terrainDir, "height.png");
                string roughPath = Path.Combine(terrainDir, "roughness.png");

                if (!File.Exists(albedoPath))
                    continue;

                try
                {
                    Texture2D albedo = LoadTexture(albedoPath);
                    Texture2D normal = File.Exists(normalPath) ? LoadTexture(normalPath) : null;
                    Texture2D height = File.Exists(heightPath) ? LoadTexture(heightPath) : null;
                    Texture2D rough = File.Exists(roughPath) ? LoadTexture(roughPath) : null;

                    return new TerrainMaterial
                    {
                        Name = name,
                        Category = cat,
                        Albedo = albedo,
                        NormalMap = normal,
                        HeightMap = height,
                        RoughnessMap = rough
                    };
                }
                catch (Exception ex)
                {
                    Log.Warn($"[TerrainMaterialManager] Failed to load material from {terrainDir}: {ex.Message}");
                }
            }

            return null;
        }

        private static Texture2D LoadTexture(string path)
        {
            using var stream = File.OpenRead(path);
            return Texture2D.FromStream(_graphicsDevice, stream);
        }

        private static TerrainMaterial GenerateFallbackMaterial(TerrainCategory cat)
        {
            if (_graphicsDevice == null)
                return null;

            Color baseColor;
            switch (cat)
            {
                case TerrainCategory.Grass:
                    baseColor = new Color(54, 98, 42);
                    break;
                case TerrainCategory.Dirt:
                    baseColor = new Color(92, 64, 45);
                    break;
                case TerrainCategory.Rock:
                    baseColor = new Color(110, 110, 110);
                    break;
                case TerrainCategory.Sand:
                    baseColor = new Color(194, 178, 128);
                    break;
                case TerrainCategory.Snow:
                    baseColor = new Color(240, 245, 255);
                    break;
                case TerrainCategory.Cobblestone:
                    baseColor = new Color(80, 80, 85);
                    break;
                case TerrainCategory.Water:
                    baseColor = new Color(28, 70, 120);
                    break;
                default:
                    baseColor = new Color(60, 60, 60);
                    break;
            }

            // Procedural 64x64 micro-noise texture
            const int size = 64;
            Texture2D albedo = new Texture2D(_graphicsDevice, size, size);
            Texture2D normal = new Texture2D(_graphicsDevice, size, size);

            Color[] albedoPixels = new Color[size * size];
            Color[] normalPixels = new Color[size * size];

            var rnd = new Random((int)cat * 100);

            for (int y = 0; y < size; y++)
            {
                for (int x = 0; x < size; x++)
                {
                    int idx = y * size + x;
                    int noise = rnd.Next(-15, 16);

                    int r = Math.Clamp(baseColor.R + noise, 0, 255);
                    int g = Math.Clamp(baseColor.G + noise, 0, 255);
                    int b = Math.Clamp(baseColor.B + noise, 0, 255);
                    albedoPixels[idx] = new Color(r, g, b, 255);

                    // Flat normal (0, 1, 0 in tangent space -> RGB 128, 128, 255) with micro jitter
                    int nx = 128 + rnd.Next(-8, 9);
                    int ny = 128 + rnd.Next(-8, 9);
                    normalPixels[idx] = new Color(nx, ny, 255, 255);
                }
            }

            albedo.SetData(albedoPixels);
            normal.SetData(normalPixels);

            return new TerrainMaterial
            {
                Name = cat.ToString(),
                Category = cat,
                Albedo = albedo,
                NormalMap = normal,
                RoughnessDefault = cat == TerrainCategory.Water ? 0.1f : 0.8f,
                SpecularIntensity = cat == TerrainCategory.Water ? 0.9f : 0.2f
            };
        }
    }
}

