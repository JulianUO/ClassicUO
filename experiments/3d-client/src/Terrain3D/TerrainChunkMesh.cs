// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Runtime.InteropServices;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer.Terrain3D
{
    /// <summary>
    /// Custom vertex format specifically engineered for realistic 3D terrain rendering:
    /// Position, Smooth Normal, UV Coordinates, Multi-Material Blend Weights, and Surface Attributes (AO & Slope).
    /// </summary>
    [StructLayout(LayoutKind.Sequential, Pack = 1)]
    public struct TerrainVertex : IVertexType
    {
        public Vector3 Position;
        public Vector3 Normal;
        public Vector2 TextureCoordinate;
        public Vector4 MaterialWeights; // X: Grass, Y: Dirt, Z: Rock, W: Sand/Snow
        public Color SurfaceAttributes; // R: Ambient Occlusion, G: Slope Factor, B: Elevation Shade, A: Detail Noise

        public static readonly VertexDeclaration VertexDeclaration = new VertexDeclaration
        (
            new VertexElement(0, VertexElementFormat.Vector3, VertexElementUsage.Position, 0),
            new VertexElement(sizeof(float) * 3, VertexElementFormat.Vector3, VertexElementUsage.Normal, 0),
            new VertexElement(sizeof(float) * 6, VertexElementFormat.Vector2, VertexElementUsage.TextureCoordinate, 0),
            new VertexElement(sizeof(float) * 8, VertexElementFormat.Vector4, VertexElementUsage.TextureCoordinate, 1),
            new VertexElement(sizeof(float) * 12, VertexElementFormat.Color, VertexElementUsage.Color, 0)
        );

        VertexDeclaration IVertexType.VertexDeclaration => VertexDeclaration;

        public TerrainVertex(
            Vector3 position,
            Vector3 normal,
            Vector2 uv,
            Vector4 materialWeights,
            Color surfaceAttributes)
        {
            Position = position;
            Normal = normal;
            TextureCoordinate = uv;
            MaterialWeights = materialWeights;
            SurfaceAttributes = surfaceAttributes;
        }
    }

    /// <summary>
    /// Represents a continuous, high-definition 3D heightfield mesh for an 8x8 tile chunk.
    /// Features Sobel 3x3 normal calculation, vertex ambient occlusion (crevice shadowing),
    /// slope-based cliff detection, and shared topology for maximum performance.
    /// </summary>
    public sealed class TerrainChunkMesh : IDisposable
    {
        public const int CHUNK_SIZE = 8;
        public const int VERTICES_PER_ROW = CHUNK_SIZE + 1; // 9
        public const int TOTAL_VERTICES = VERTICES_PER_ROW * VERTICES_PER_ROW; // 81
        public const int TOTAL_CELLS = CHUNK_SIZE * CHUNK_SIZE; // 64
        public const int TOTAL_TRIANGLES = TOTAL_CELLS * 2; // 128
        public const int TOTAL_INDICES = TOTAL_TRIANGLES * 3; // 384

        // 1 UO tile = 1.0 unit. 1 Z step (4 screen px) = 0.0909 units.
        public const float TILE_SCALE = 1.0f;
        public const float ELEVATION_SCALE = 0.0909f;

        // Shared static index buffer for all chunks (topology is identical for every 8x8 grid)
        private static IndexBuffer _sharedIndexBuffer;
        private static readonly object _indexLock = new();

        private VertexBuffer _vertexBuffer;
        private readonly TerrainVertex[] _vertices = new TerrainVertex[TOTAL_VERTICES];
        private BoundingBox _boundingBox;

        public int ChunkX { get; private set; }
        public int ChunkY { get; private set; }
        public bool IsBuilt { get; private set; }
        public BoundingBox Bounds => _boundingBox;

        public static void EnsureSharedIndexBuffer(GraphicsDevice device)
        {
            if (_sharedIndexBuffer != null && !_sharedIndexBuffer.IsDisposed)
                return;

            lock (_indexLock)
            {
                if (_sharedIndexBuffer != null && !_sharedIndexBuffer.IsDisposed)
                    return;

                ushort[] indices = new ushort[TOTAL_INDICES];
                int idx = 0;

                for (int y = 0; y < CHUNK_SIZE; y++)
                {
                    for (int x = 0; x < CHUNK_SIZE; x++)
                    {
                        ushort topLeft = (ushort)(y * VERTICES_PER_ROW + x);
                        ushort topRight = (ushort)(topLeft + 1);
                        ushort bottomLeft = (ushort)((y + 1) * VERTICES_PER_ROW + x);
                        ushort bottomRight = (ushort)(bottomLeft + 1);

                        // Triangle 1: TopLeft -> TopRight -> BottomLeft
                        indices[idx++] = topLeft;
                        indices[idx++] = topRight;
                        indices[idx++] = bottomLeft;

                        // Triangle 2: TopRight -> BottomRight -> BottomLeft
                        indices[idx++] = topRight;
                        indices[idx++] = bottomRight;
                        indices[idx++] = bottomLeft;
                    }
                }

                _sharedIndexBuffer = new IndexBuffer(
                    device,
                    IndexElementSize.SixteenBits,
                    TOTAL_INDICES,
                    BufferUsage.WriteOnly
                );
                _sharedIndexBuffer.SetData(indices);
            }
        }

        /// <summary>
        /// Builds a realistic heightfield mesh with Sobel normals, vertex AO, and slope detection.
        /// </summary>
        public void Build(
            GraphicsDevice device,
            int chunkX,
            int chunkY,
            Func<int, int, sbyte> getElevation,
            Func<int, int, ushort> getGraphic = null)
        {
            EnsureSharedIndexBuffer(device);

            ChunkX = chunkX;
            ChunkY = chunkY;

            int worldTileBaseX = chunkX * CHUNK_SIZE;
            int worldTileBaseY = chunkY * CHUNK_SIZE;

            Vector3 min = new Vector3(float.MaxValue);
            Vector3 max = new Vector3(float.MinValue);

            for (int y = 0; y <= CHUNK_SIZE; y++)
            {
                for (int x = 0; x <= CHUNK_SIZE; x++)
                {
                    int tileX = worldTileBaseX + x;
                    int tileY = worldTileBaseY + y;

                    sbyte zCenter = getElevation(tileX, tileY);

                    // Sobel 3x3 height sampling for realistic curvature and normals
                    sbyte z00 = getElevation(tileX - 1, tileY - 1);
                    sbyte z10 = getElevation(tileX, tileY - 1);
                    sbyte z20 = getElevation(tileX + 1, tileY - 1);
                    sbyte z01 = getElevation(tileX - 1, tileY);
                    sbyte z21 = getElevation(tileX + 1, tileY);
                    sbyte z02 = getElevation(tileX - 1, tileY + 1);
                    sbyte z12 = getElevation(tileX, tileY + 1);
                    sbyte z22 = getElevation(tileX + 1, tileY + 1);

                    // Sobel horizontal & vertical gradients
                    float gx = ((z20 + 2 * z21 + z22) - (z00 + 2 * z01 + z02)) * ELEVATION_SCALE;
                    float gz = ((z02 + 2 * z12 + z22) - (z00 + 2 * z10 + z20)) * ELEVATION_SCALE;

                    // Normal vector pointing outwards from the terrain surface
                    Vector3 normal = Vector3.Normalize(new Vector3(-gx, 8.0f, -gz));

                    // Slope factor: 0.0 = completely flat horizontal ground, 1.0 = vertical sheer cliff
                    float slope = Math.Clamp(1.0f - normal.Y, 0.0f, 1.0f);

                    // Vertex Ambient Occlusion (AO): concavity darkens crevices, convexity catches skylight
                    float avgSurroundingZ = (z00 + z10 + z20 + z01 + z21 + z02 + z12 + z22) / 8.0f;
                    float concavity = avgSurroundingZ - zCenter;
                    float ao = Math.Clamp(1.0f - (concavity * 0.12f), 0.35f, 1.0f);

                    Vector3 position = new Vector3(
                        tileX * TILE_SCALE,
                        zCenter * ELEVATION_SCALE,
                        tileY * TILE_SCALE
                    );

                    Vector2 uv = new Vector2(tileX * 0.5f, tileY * 0.5f);

                    // Material category weights:
                    // If slope is steep (> 0.45), automatically blend in Rock/Cliff texture
                    ushort graphic = getGraphic != null ? getGraphic(tileX, tileY) : (ushort)2;
                    TerrainCategory cat = TerrainMaterialManager.GetCategory(graphic);

                    Vector4 matWeights = Vector4.Zero;
                    if (slope > 0.45f)
                    {
                        // Steep cliff: rock texture dominates
                        float rockFactor = Math.Min((slope - 0.45f) * 2.5f, 1.0f);
                        matWeights.Z = rockFactor; // Rock
                        AssignBaseMaterialWeight(ref matWeights, cat, 1.0f - rockFactor);
                    }
                    else
                    {
                        AssignBaseMaterialWeight(ref matWeights, cat, 1.0f);
                    }

                    Color surfaceAttrs = new Color(
                        (byte)(ao * 255),
                        (byte)(slope * 255),
                        (byte)Math.Clamp((zCenter + 128), 0, 255),
                        255
                    );

                    int vertIdx = y * VERTICES_PER_ROW + x;
                    _vertices[vertIdx] = new TerrainVertex(position, normal, uv, matWeights, surfaceAttrs);

                    min = Vector3.Min(min, position);
                    max = Vector3.Max(max, position);
                }
            }

            _boundingBox = new BoundingBox(min, max);

            if (_vertexBuffer == null || _vertexBuffer.IsDisposed)
            {
                _vertexBuffer = new VertexBuffer(
                    device,
                    typeof(TerrainVertex),
                    TOTAL_VERTICES,
                    BufferUsage.WriteOnly
                );
            }

            _vertexBuffer.SetData(_vertices);
            IsBuilt = true;
        }

        private static void AssignBaseMaterialWeight(ref Vector4 weights, TerrainCategory cat, float weight)
        {
            switch (cat)
            {
                case TerrainCategory.Grass:
                    weights.X += weight;
                    break;
                case TerrainCategory.Dirt:
                case TerrainCategory.Swamp:
                    weights.Y += weight;
                    break;
                case TerrainCategory.Rock:
                case TerrainCategory.Cobblestone:
                    weights.Z += weight;
                    break;
                case TerrainCategory.Sand:
                case TerrainCategory.Snow:
                    weights.W += weight;
                    break;
                default:
                    weights.X += weight;
                    break;
            }
        }

        public void Draw(GraphicsDevice device, Effect effect)
        {
            if (!IsBuilt || _vertexBuffer == null || _vertexBuffer.IsDisposed || _sharedIndexBuffer == null)
                return;

            device.SetVertexBuffer(_vertexBuffer);
            device.Indices = _sharedIndexBuffer;

            foreach (EffectPass pass in effect.CurrentTechnique.Passes)
            {
                pass.Apply();
                device.DrawIndexedPrimitives(
                    PrimitiveType.TriangleList,
                    0,
                    0,
                    TOTAL_VERTICES,
                    0,
                    TOTAL_TRIANGLES
                );
            }
        }

        public void Dispose()
        {
            _vertexBuffer?.Dispose();
            _vertexBuffer = null;
            IsBuilt = false;
        }
    }
}
