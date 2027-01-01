// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using System.IO;
using System.Numerics;
using ClassicUO.Utility.Logging;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using SharpGLTF.Schema2;
using SharpGLTF.Memory;
using XnaMatrix = Microsoft.Xna.Framework.Matrix;
using XnaVector2 = Microsoft.Xna.Framework.Vector2;
using XnaVector3 = Microsoft.Xna.Framework.Vector3;
using XnaBoundingBox = Microsoft.Xna.Framework.BoundingBox;

namespace ClassicUO.Renderer.Models3D
{
    /// <summary>
    /// Manages loading, caching, and coordinate conversion of 3D models (glTF/GLB)
    /// to replace or augment classic 2D isometric assets.
    /// </summary>
    public static class Model3DManager
    {
        private static GraphicsDevice _graphicsDevice;
        private static readonly Dictionary<string, Model3D> _modelCache = new(StringComparer.OrdinalIgnoreCase);
        private static readonly Dictionary<uint, string> _staticModelPaths = new();
        private static readonly Dictionary<uint, string> _mobileModelPaths = new();
        private static string[] _searchRoots = Array.Empty<string>();
        private static bool _initialized;

        /// <summary>
        /// Isometric grid scaling: 1 UO tile = 1.0 unit.
        /// Elevation scale: 1 UO Z unit (4 screen pixels) mapped to isometric height.
        /// </summary>
        public const float TILE_SIZE = 1.0f;
        public const float ELEVATION_SCALE = 0.0909f;

        public static void Initialize(GraphicsDevice device, params string[] searchRoots)
        {
            _graphicsDevice = device;
            _searchRoots = searchRoots ?? Array.Empty<string>();
            _initialized = true;

            ReloadIndices();
        }

        public static void ReloadIndices()
        {
            _staticModelPaths.Clear();
            _mobileModelPaths.Clear();

            foreach (string root in _searchRoots)
            {
                if (string.IsNullOrWhiteSpace(root) || !Directory.Exists(root))
                    continue;

                string staticDir = Path.Combine(root, "models", "statics");
                IndexDirectory(staticDir, _staticModelPaths);

                string mobileDir = Path.Combine(root, "models", "mobiles");
                IndexDirectory(mobileDir, _mobileModelPaths);
            }

            Log.Trace($"[Model3DManager] Indexed {_staticModelPaths.Count} static 3D models and {_mobileModelPaths.Count} mobile 3D models.");
        }

        private static void IndexDirectory(string dirPath, Dictionary<uint, string> targetDict)
        {
            if (!Directory.Exists(dirPath))
                return;

            string[] files = Directory.GetFiles(dirPath, "*.*", SearchOption.AllDirectories);
            foreach (string file in files)
            {
                string ext = Path.GetExtension(file);
                if (!string.Equals(ext, ".glb", StringComparison.OrdinalIgnoreCase) &&
                    !string.Equals(ext, ".gltf", StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }

                string nameWithoutExt = Path.GetFileNameWithoutExtension(file);
                uint id = 0;

                if (nameWithoutExt.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
                {
                    if (uint.TryParse(nameWithoutExt.AsSpan(2), System.Globalization.NumberStyles.HexNumber, null, out uint hexVal))
                        id = hexVal;
                }
                else if (uint.TryParse(nameWithoutExt, out uint decVal))
                {
                    id = decVal;
                }

                if (id > 0 && !targetDict.ContainsKey(id))
                {
                    targetDict[id] = file;
                }
            }
        }

        public static bool HasStaticModel(uint graphic)
        {
            return _staticModelPaths.ContainsKey(graphic);
        }

        public static bool HasMobileModel(uint bodyId)
        {
            return _mobileModelPaths.ContainsKey(bodyId);
        }

        public static bool TryGetStaticModel(uint graphic, out Model3D model)
        {
            model = null;
            if (!_staticModelPaths.TryGetValue(graphic, out string path))
                return false;

            return TryGetOrLoadModel(path, out model);
        }

        public static bool TryGetMobileModel(uint bodyId, out Model3D model)
        {
            model = null;
            if (!_mobileModelPaths.TryGetValue(bodyId, out string path))
                return false;

            return TryGetOrLoadModel(path, out model);
        }

        public static bool TryGetOrLoadModel(string filePath, out Model3D model)
        {
            model = null;
            if (_graphicsDevice == null || string.IsNullOrWhiteSpace(filePath) || !File.Exists(filePath))
                return false;

            if (_modelCache.TryGetValue(filePath, out model))
                return true;

            try
            {
                model = LoadGltfModel(filePath);
                if (model != null)
                {
                    _modelCache[filePath] = model;
                    return true;
                }
            }
            catch (Exception ex)
            {
                Log.Error($"[Model3DManager] Failed to load 3D model '{filePath}': {ex.Message}");
            }

            return false;
        }

        private static Model3D LoadGltfModel(string filePath)
        {
            var modelRoot = ModelRoot.Load(filePath);
            var result = new Model3D
            {
                Name = Path.GetFileNameWithoutExtension(filePath)
            };

            XnaVector3 min = new XnaVector3(float.MaxValue);
            XnaVector3 max = new XnaVector3(float.MinValue);

            foreach (var logicalMesh in modelRoot.LogicalMeshes)
            {
                foreach (var primitive in logicalMesh.Primitives)
                {
                    var posAccessor = primitive.GetVertexAccessor("POSITION");
                    if (posAccessor == null)
                        continue;

                    var normAccessor = primitive.GetVertexAccessor("NORMAL");
                    var texAccessor = primitive.GetVertexAccessor("TEXCOORD_0");

                    var positions = posAccessor.AsVector3Array();
                    var normals = normAccessor?.AsVector3Array();
                    var uvs = texAccessor?.AsVector2Array();

                    int vertexCount = positions.Count;
                    if (vertexCount == 0)
                        continue;

                    VertexPositionNormalTexture[] vertices = new VertexPositionNormalTexture[vertexCount];

                    for (int i = 0; i < vertexCount; i++)
                    {
                        System.Numerics.Vector3 p = positions[i];
                        System.Numerics.Vector3 n = normals != null && i < normals.Count ? normals[i] : System.Numerics.Vector3.UnitY;
                        System.Numerics.Vector2 uv = uvs != null && i < uvs.Count ? uvs[i] : System.Numerics.Vector2.Zero;

                        XnaVector3 xnaPos = new XnaVector3(p.X, p.Y, p.Z);
                        XnaVector3 xnaNorm = new XnaVector3(n.X, n.Y, n.Z);
                        XnaVector2 xnaUv = new XnaVector2(uv.X, uv.Y);

                        min = XnaVector3.Min(min, xnaPos);
                        max = XnaVector3.Max(max, xnaPos);

                        vertices[i] = new VertexPositionNormalTexture(xnaPos, xnaNorm, xnaUv);
                    }

                    var indicesList = primitive.GetIndices();
                    if (indicesList == null || indicesList.Count == 0)
                        continue;

                    int indexCount = indicesList.Count;
                    ushort[] indices = new ushort[indexCount];
                    for (int i = 0; i < indexCount; i++)
                    {
                        indices[i] = (ushort)indicesList[i];
                    }

                    VertexBuffer vb = new VertexBuffer(
                        _graphicsDevice,
                        typeof(VertexPositionNormalTexture),
                        vertexCount,
                        BufferUsage.WriteOnly
                    );
                    vb.SetData(vertices);

                    IndexBuffer ib = new IndexBuffer(
                        _graphicsDevice,
                        IndexElementSize.SixteenBits,
                        indexCount,
                        BufferUsage.WriteOnly
                    );
                    ib.SetData(indices);

                    Texture2D diffuseTex = null;
                    Texture2D normalTex = null;

                    var material = primitive.Material;
                    if (material != null)
                    {
                        var baseColorChannel = material.FindChannel("BaseColor");
                        if (baseColorChannel?.Texture?.PrimaryImage != null)
                        {
                            diffuseTex = LoadTextureFromMemory(baseColorChannel.Value.Texture.PrimaryImage.Content);
                        }

                        var normalChannel = material.FindChannel("Normal");
                        if (normalChannel?.Texture?.PrimaryImage != null)
                        {
                            normalTex = LoadTextureFromMemory(normalChannel.Value.Texture.PrimaryImage.Content);
                        }
                    }

                    var part = new Model3DMeshPart
                    {
                        VertexBuffer = vb,
                        IndexBuffer = ib,
                        VertexCount = vertexCount,
                        PrimitiveCount = indexCount / 3,
                        DiffuseTexture = diffuseTex,
                        NormalMap = normalTex,
                        BoundingBox = new XnaBoundingBox(min, max)
                    };

                    result.Parts.Add(part);
                }
            }

            result.BoundingBox = new XnaBoundingBox(min, max);
            return result;
        }

        private static Texture2D LoadTextureFromMemory(MemoryImage memoryImage)
        {
            if (_graphicsDevice == null || memoryImage.Content.IsEmpty)
                return null;

            try
            {
                using var stream = memoryImage.Open();
                return Texture2D.FromStream(_graphicsDevice, stream);
            }
            catch (Exception ex)
            {
                Log.Warn($"[Model3DManager] Could not load embedded texture: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Computes the 3D world matrix to place a model on an Ultima Online tile grid.
        /// Converts UO (X, Y, Z) coordinates to 3D world coordinates aligned with isometric orientation.
        /// </summary>
        public static XnaMatrix CreateWorldMatrix(int tileX, int tileY, int tileZ, float scale = 1.0f, float rotationYDegrees = 0.0f)
        {
            // Position: tile center + elevation
            float worldX = (tileX + 0.5f) * TILE_SIZE;
            float worldY = tileZ * ELEVATION_SCALE;
            float worldZ = (tileY + 0.5f) * TILE_SIZE;

            XnaMatrix scaleMat = XnaMatrix.CreateScale(scale);
            XnaMatrix rotMat = XnaMatrix.CreateRotationY(MathHelper.ToRadians(rotationYDegrees));
            XnaMatrix transMat = XnaMatrix.CreateTranslation(worldX, worldY, worldZ);

            return scaleMat * rotMat * transMat;
        }

        public static void ClearCache()
        {
            foreach (var kvp in _modelCache)
            {
                kvp.Value?.Dispose();
            }
            _modelCache.Clear();
        }
    }
}
