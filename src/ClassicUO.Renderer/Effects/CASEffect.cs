// SPDX-License-Identifier: BSD-2-Clause

using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer
{
    public class CASEffect : Effect
    {
        public CASEffect(GraphicsDevice graphicsDevice) : base(graphicsDevice, Resources.GetCASShader().ToArray())
        {
            MatrixTransform = Parameters["MatrixTransform"];
            TextureSize = Parameters["textureSize"];
            Sharpness = Parameters["Sharpness"];
            CurrentTechnique = Techniques["CASTechnique"];
        }

        public EffectParameter MatrixTransform { get; }
        public EffectParameter TextureSize { get; }
        public EffectParameter Sharpness { get; }
    }
}

