// SPDX-License-Identifier: BSD-2-Clause

using System;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer.Water
{
    [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential, Pack = 1)]
    public struct WaterVertex : IVertexType
    {
        /// <summary>Screen-space isometric position (x, y) and depth (z), same convention as the sprite mesh.</summary>
        public Vector3 Position;

        /// <summary>World tile coordinate of this corner.</summary>
        public Vector2 Tile;

        /// <summary>X: shore factor (0 coast .. 1 deep), Y: clear water (1 river .. 0 ocean), Z: has floor below, W: shadow.</summary>
        public Vector4 Attr;

        public static readonly VertexDeclaration VertexDeclaration = new VertexDeclaration
        (
            new VertexElement(0, VertexElementFormat.Vector3, VertexElementUsage.Position, 0),
            new VertexElement(sizeof(float) * 3, VertexElementFormat.Vector2, VertexElementUsage.TextureCoordinate, 0),
            new VertexElement(sizeof(float) * 5, VertexElementFormat.Vector4, VertexElementUsage.TextureCoordinate, 1)
        );

        VertexDeclaration IVertexType.VertexDeclaration => VertexDeclaration;
    }

    /// <summary>
    /// GPU mesh with one flat isometric diamond per water tile of an 8x8 chunk.
    /// Corner attributes (shore distance) are shared with neighbouring tiles, so the
    /// shader interpolates a continuous field instead of per-tile seams.
    /// </summary>
    public sealed class WaterChunkMesh : IDisposable
    {
        public const int MAX_TILES = 64;

        private readonly WaterVertex[] _vertices = new WaterVertex[MAX_TILES * 4];
        private VertexBuffer _vertexBuffer;
        private int _tileCount;
        private bool _dirty;

        public int TileCount => _tileCount;
        public VertexBuffer VertexBuffer => _vertexBuffer;

        public void Reset()
        {
            _tileCount = 0;
            _dirty = true;
        }

        /// <param name="boxX">Screen X of the 44x44 tile box.</param>
        /// <param name="boxY">Screen Y of the 44x44 tile box.</param>
        /// <param name="shore">Shore factor per corner: X = north (tileX, tileY), Y = east (tileX + 1, tileY),
        /// Z = south (tileX + 1, tileY + 1), W = west (tileX, tileY + 1).</param>
        /// <param name="clearWater">Clear water factor per corner (1.0 = clear river water, 0.0 = deep ocean).</param>
        /// <param name="shadow">Shadow strength per corner, same ordering as <paramref name="shore"/>.</param>
        public void AddTile(
            int tileX, int tileY, int boxX, int boxY, float depth,
            Vector4 shore, Vector4 clearWater, Vector4 shadow, bool hasFloor,
            int yOffsetTop = 0, int yOffsetRight = 0, int yOffsetBottom = 0, int yOffsetLeft = 0)
        {
            if (_tileCount >= MAX_TILES)
                return;

            int i = _tileCount * 4;
            float floor = hasFloor ? 1f : 0f;

            _vertices[i + 0] = new WaterVertex
            {
                Position = new Vector3(boxX + 22, boxY - yOffsetTop, depth),
                Tile = new Vector2(tileX, tileY),
                Attr = new Vector4(shore.X, clearWater.X, floor, shadow.X)
            };
            _vertices[i + 1] = new WaterVertex
            {
                Position = new Vector3(boxX + 44, boxY + (22 - yOffsetRight), depth),
                Tile = new Vector2(tileX + 1, tileY),
                Attr = new Vector4(shore.Y, clearWater.Y, floor, shadow.Y)
            };
            _vertices[i + 2] = new WaterVertex
            {
                Position = new Vector3(boxX + 22, boxY + (44 - yOffsetBottom), depth),
                Tile = new Vector2(tileX + 1, tileY + 1),
                Attr = new Vector4(shore.Z, clearWater.Z, floor, shadow.Z)
            };
            _vertices[i + 3] = new WaterVertex
            {
                Position = new Vector3(boxX, boxY + (22 - yOffsetLeft), depth),
                Tile = new Vector2(tileX, tileY + 1),
                Attr = new Vector4(shore.W, clearWater.W, floor, shadow.W)
            };

            _tileCount++;
            _dirty = true;
        }

        public void Upload(GraphicsDevice device)
        {
            if (!_dirty)
                return;

            _dirty = false;

            if (_tileCount == 0)
                return;

            if (_vertexBuffer == null || _vertexBuffer.IsDisposed)
            {
                _vertexBuffer = new VertexBuffer(
                    device,
                    WaterVertex.VertexDeclaration,
                    MAX_TILES * 4,
                    BufferUsage.WriteOnly
                );
            }

            _vertexBuffer.SetData(_vertices, 0, _tileCount * 4);
        }

        public void Dispose()
        {
            _vertexBuffer?.Dispose();
            _vertexBuffer = null;
            _tileCount = 0;
        }
    }
}
