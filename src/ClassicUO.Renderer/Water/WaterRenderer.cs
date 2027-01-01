// SPDX-License-Identifier: BSD-2-Clause

using System;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer.Water
{
    internal sealed class WaterEffect : Effect
    {
        private static byte[] LoadShaderBytes()
        {
            try
            {
                string path = System.IO.Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "shaders", "Water.fxc");
                if (System.IO.File.Exists(path))
                    return System.IO.File.ReadAllBytes(path);
            }
            catch { }

            return Resources.GetWaterShader().ToArray();
        }

        public WaterEffect(GraphicsDevice graphicsDevice) : base(graphicsDevice, LoadShaderBytes())
        {
            MatrixTransform = Parameters["MatrixTransform"];
            WorldMatrix = Parameters["WorldMatrix"];
            Viewport = Parameters["Viewport"];
            Time = Parameters["Time"];
            ShoreFade = Parameters["ShoreFade"];
            ShoreRim = Parameters["ShoreRim"];
            SurfaceParams = Parameters["SurfaceParams"];
            SurfaceParams2 = Parameters["SurfaceParams2"];

            CurrentTechnique = Techniques["WaterTechnique"];
            Pass = CurrentTechnique.Passes[0];
        }

        public EffectParameter MatrixTransform { get; }
        public EffectParameter WorldMatrix { get; }
        public EffectParameter Viewport { get; }
        public EffectParameter Time { get; }
        public EffectParameter ShoreFade { get; }
        public EffectParameter ShoreRim { get; }
        public EffectParameter SurfaceParams { get; }
        public EffectParameter SurfaceParams2 { get; }
        public EffectPass Pass { get; }
    }

    /// <summary>
    /// Draws the realistic water layer. Usage per frame:
    /// <c>Begin</c> -> <c>Draw(mesh)</c> for every visible chunk -> <c>End</c>.
    /// The caller must flush the sprite batcher before <c>Begin</c>; the batcher
    /// re-applies its own states on its next flush.
    /// </summary>
    public static class WaterRenderer
    {
        private static WaterEffect _effect;
        private static IndexBuffer _indexBuffer;
        private static bool _initFailed;
        private static GraphicsDevice _device;

        public static bool IsAvailable => _effect != null && !_effect.IsDisposed && !_initFailed;

        /// <summary>
        /// Creates the shader lazily. Returns false (so callers keep the classic water sprites)
        /// if the effect cannot be created on this device.
        /// </summary>
        public static bool EnsureInitialized(GraphicsDevice device)
        {
            if (_initFailed)
                return false;

            if (_effect != null && !_effect.IsDisposed && ReferenceEquals(_device, device))
                return true;

            try
            {
                _device = device;
                _effect = new WaterEffect(device);

                ushort[] indices = new ushort[WaterChunkMesh.MAX_TILES * 6];
                for (int t = 0; t < WaterChunkMesh.MAX_TILES; t++)
                {
                    int v = t * 4;
                    int i = t * 6;
                    // 0 = north, 1 = east, 2 = south, 3 = west
                    indices[i + 0] = (ushort)(v + 0);
                    indices[i + 1] = (ushort)(v + 1);
                    indices[i + 2] = (ushort)(v + 3);
                    indices[i + 3] = (ushort)(v + 1);
                    indices[i + 4] = (ushort)(v + 2);
                    indices[i + 5] = (ushort)(v + 3);
                }

                _indexBuffer = new IndexBuffer(device, IndexElementSize.SixteenBits, indices.Length, BufferUsage.WriteOnly);
                _indexBuffer.SetData(indices);
                return true;
            }
            catch (Exception ex)
            {
                _initFailed = true;
                _effect = null;
                Console.WriteLine($"[Water] Shader init failed, falling back to classic water: {ex.Message}");
                return false;
            }
        }

        public static void Begin(GraphicsDevice device, in Matrix transform, int offsetX, int offsetY, float timeSeconds)
        {
            if (!IsAvailable)
                return;

            device.BlendState = BlendState.AlphaBlend; // premultiplied
            device.DepthStencilState = DepthStencilState.DepthRead;
            device.RasterizerState = RasterizerState.CullNone;
            device.Indices = _indexBuffer;

            _effect.MatrixTransform.SetValue(transform);
            _effect.WorldMatrix.SetValue(Matrix.CreateTranslation(-offsetX, -offsetY, 0));
            _effect.Viewport.SetValue(new Vector2(device.Viewport.Width, device.Viewport.Height));
            _effect.Time.SetValue(timeSeconds);
            _effect.ShoreFade?.SetValue(ShoreFade);
            _effect.ShoreRim?.SetValue(ShoreRim);
            _effect.SurfaceParams?.SetValue(SurfaceParams);
            _effect.SurfaceParams2?.SetValue(SurfaceParams2);
            _effect.Pass.Apply();
        }

        /// <summary>x = edge fade width, y = soft foam intensity, z = soft foam falloff, w = foam speed.</summary>
        public static Vector4 ShoreFade = new Vector4(0.10f, 0.22f, 100f / 55f, 2.35f);
        /// <summary>Classic UO crisp rim: x = intensity, y = distance from bank, z = thickness, w = wobble.</summary>
        public static Vector4 ShoreRim = new Vector4(0.10f, 0.04f, 0.10f, 0.68f);
        /// <summary>x = opacity, y = wave strength, z = caustics, w = specular.</summary>
        public static Vector4 SurfaceParams = new Vector4(1f, 0.75f, 1f, 1f);
        /// <summary>x = sky reflection, y = rim brightness.</summary>
        public static Vector4 SurfaceParams2 = new Vector4(1f, 0.75f, 0f, 0f);

        public static int Draw(GraphicsDevice device, WaterChunkMesh mesh)
        {
            if (!IsAvailable || mesh == null || mesh.TileCount == 0)
                return 0;

            VertexBuffer vb = mesh.VertexBuffer;
            if (vb == null || vb.IsDisposed)
                return 0;

            device.SetVertexBuffer(vb);
            device.DrawIndexedPrimitives(
                PrimitiveType.TriangleList,
                0,
                0,
                mesh.TileCount * 4,
                0,
                mesh.TileCount * 2
            );

            return mesh.TileCount;
        }

        public static void End(GraphicsDevice device)
        {
            if (!IsAvailable || device == null)
                return;

            device.SetVertexBuffer(null);
            device.DepthStencilState = DepthStencilState.Default;
            device.RasterizerState = RasterizerState.CullCounterClockwise;
        }
    }
}

