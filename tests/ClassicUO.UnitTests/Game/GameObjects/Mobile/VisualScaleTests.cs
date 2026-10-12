using ClassicUO.Game;
using Microsoft.Xna.Framework;
using Xunit;

namespace ClassicUO.UnitTests.Game.GameObjects.Mobile
{
    public class VisualScaleTests
    {
        [Fact]
        public void Mobile_DefaultScale_IsOne()
        {
            var world = new World();
            var mobile = ClassicUO.Game.GameObjects.Mobile.Create(world, 1);

            Assert.Equal(Vector2.One, mobile.VisualScale);
            Assert.Equal(1f, mobile.ScaleX);
            Assert.Equal(1f, mobile.ScaleY);
            Assert.Equal(1f, mobile.UniformScale);

            world.Clear();
        }

        [Fact]
        public void Mobile_CustomScale_SetsCorrectly()
        {
            var world = new World();
            var mobile = ClassicUO.Game.GameObjects.Mobile.Create(world, 2);

            mobile.VisualScale = new Vector2(1.5f, 2.0f);
            Assert.Equal(1.5f, mobile.ScaleX);
            Assert.Equal(2.0f, mobile.ScaleY);

            mobile.UniformScale = 0.75f;
            Assert.Equal(0.75f, mobile.ScaleX);
            Assert.Equal(0.75f, mobile.ScaleY);

            // Min clamp test (cannot be <= 0.01)
            mobile.UniformScale = -5f;
            Assert.Equal(0.01f, mobile.ScaleX);
            Assert.Equal(0.01f, mobile.ScaleY);

            world.Clear();
        }
    }
}

