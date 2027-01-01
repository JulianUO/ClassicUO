// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer.Models3D
{
    /// <summary>
    /// Represents a sub-mesh of a 3D model with its own geometry, materials, and local transform.
    /// </summary>
    public sealed class Model3DMeshPart : IDisposable
    {
        public VertexBuffer VertexBuffer { get; internal set; }
        public IndexBuffer IndexBuffer { get; internal set; }
        public int PrimitiveCount { get; internal set; }
        public int VertexCount { get; internal set; }
        public Texture2D DiffuseTexture { get; set; }
        public Texture2D NormalMap { get; set; }
        public Matrix LocalTransform { get; set; } = Matrix.Identity;
        public BoundingBox BoundingBox { get; set; }

        public void Draw(GraphicsDevice device, BasicEffect effect)
        {
            if (VertexBuffer == null || IndexBuffer == null || PrimitiveCount <= 0)
                return;

            device.SetVertexBuffer(VertexBuffer);
            device.Indices = IndexBuffer;

            if (DiffuseTexture != null)
            {
                effect.TextureEnabled = true;
                effect.Texture = DiffuseTexture;
            }
            else
            {
                effect.TextureEnabled = false;
            }

            foreach (EffectPass pass in effect.CurrentTechnique.Passes)
            {
                pass.Apply();
                device.DrawIndexedPrimitives(
                    PrimitiveType.TriangleList,
                    0,
                    0,
                    VertexCount,
                    0,
                    PrimitiveCount
                );
            }
        }

        public void Draw(GraphicsDevice device, Effect customEffect)
        {
            if (VertexBuffer == null || IndexBuffer == null || PrimitiveCount <= 0)
                return;

            device.SetVertexBuffer(VertexBuffer);
            device.Indices = IndexBuffer;

            if (DiffuseTexture != null)
            {
                device.Textures[0] = DiffuseTexture;
            }

            if (NormalMap != null)
            {
                device.Textures[1] = NormalMap;
            }

            foreach (EffectPass pass in customEffect.CurrentTechnique.Passes)
            {
                pass.Apply();
                device.DrawIndexedPrimitives(
                    PrimitiveType.TriangleList,
                    0,
                    0,
                    VertexCount,
                    0,
                    PrimitiveCount
                );
            }
        }

        public void Dispose()
        {
            VertexBuffer?.Dispose();
            IndexBuffer?.Dispose();
            VertexBuffer = null;
            IndexBuffer = null;
        }
    }

    /// <summary>
    /// Represents a complete 3D model containing one or more mesh parts.
    /// Designed for drop-in replacements of classic 2D isometric assets (statics, mobiles, terrain props).
    /// </summary>
    public sealed class Model3D : IDisposable
    {
        public string Name { get; set; }
        public List<Model3DMeshPart> Parts { get; } = new List<Model3DMeshPart>();
        public BoundingBox BoundingBox { get; set; }
        public float BaseScale { get; set; } = 1.0f;
        public Vector3 PivotOffset { get; set; } = Vector3.Zero;

        public void Draw(GraphicsDevice device, BasicEffect effect, Matrix worldMatrix)
        {
            Matrix baseWorld = effect.World;

            for (int i = 0; i < Parts.Count; i++)
            {
                Model3DMeshPart part = Parts[i];
                effect.World = part.LocalTransform * worldMatrix;
                part.Draw(device, effect);
            }

            effect.World = baseWorld;
        }

        public void Draw(GraphicsDevice device, Effect customEffect, Matrix worldMatrix)
        {
            EffectParameter worldParam = customEffect.Parameters["World"] ?? customEffect.Parameters["WorldMatrix"];

            for (int i = 0; i < Parts.Count; i++)
            {
                Model3DMeshPart part = Parts[i];
                if (worldParam != null)
                {
                    worldParam.SetValue(part.LocalTransform * worldMatrix);
                }
                part.Draw(device, customEffect);
            }
        }

        public void Dispose()
        {
            for (int i = 0; i < Parts.Count; i++)
            {
                Parts[i].Dispose();
            }
            Parts.Clear();
        }
    }
}
