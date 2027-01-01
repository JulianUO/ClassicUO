// SPDX-License-Identifier: BSD-2-Clause

using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer
{
    public class RegionMoodEffect : Effect
    {
        private readonly EffectParameter _exposure, _saturation, _contrast, _tint, _shadow, _mist, _mistAmount,
            _vignette, _amount, _night, _mistOrigin, _mistScale, _time;

        public RegionMoodEffect(GraphicsDevice graphicsDevice) : base(graphicsDevice, Resources.GetRegionMoodShader().ToArray())
        {
            _exposure = Parameters["Exposure"];
            _saturation = Parameters["Saturation"];
            _contrast = Parameters["Contrast"];
            _tint = Parameters["Tint"];
            _shadow = Parameters["ShadowColor"];
            _mist = Parameters["MistColor"];
            _mistAmount = Parameters["MistAmount"];
            _vignette = Parameters["Vignette"];
            _amount = Parameters["Amount"];
            _night = Parameters["Night"];
            _mistOrigin = Parameters["MistOrigin"];
            _mistScale = Parameters["MistScale"];
            _time = Parameters["Time"];
            CurrentTechnique = Techniques["RegionMoodTechnique"];
        }

        public void Apply(in MoodFrame frame)
        {
            _exposure?.SetValue(frame.Grade.Exposure);
            _saturation?.SetValue(frame.Grade.Saturation);
            _contrast?.SetValue(frame.Grade.Contrast);
            _tint?.SetValue(frame.Grade.Tint);
            _shadow?.SetValue(frame.Grade.Shadow);
            _mist?.SetValue(frame.Grade.Mist);
            _mistAmount?.SetValue(frame.Grade.MistAmount);
            _vignette?.SetValue(frame.Grade.Vignette);
            _amount?.SetValue(frame.Amount);
            _night?.SetValue(frame.Night);
            _mistOrigin?.SetValue(frame.MistOrigin);
            _mistScale?.SetValue(frame.MistScale);
            _time?.SetValue(frame.Time);
        }
    }
}
