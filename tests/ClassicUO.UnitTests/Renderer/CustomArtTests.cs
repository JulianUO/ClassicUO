using ClassicUO.Renderer;
using FluentAssertions;
using Microsoft.Xna.Framework;
using Xunit;

namespace ClassicUO.UnitTests.Renderer
{
    public class CustomArtTests
    {
        [Theory]
        [InlineData(44, 44, true)] // same size: a retouch at the original resolution
        [InlineData(88, 88, true)]
        [InlineData(88, 44, true)]
        [InlineData(43, 44, false)]
        [InlineData(88, 43, false)]
        public void Replacement_Must_Be_At_Least_As_Big_As_The_Original(int width, int height, bool accepted)
        {
            CustomArtOverride.IsSizeAccepted(width, height, 44, 44).Should().Be(accepted);
        }

        [Fact]
        public void Id_Without_Original_Accepts_Any_Size()
        {
            CustomArtOverride.IsSizeAccepted(10, 10, 0, 0).Should().BeTrue();
        }

        [Fact]
        public void Source_Rect_Of_Classic_Art_Is_An_Offset_Into_The_Atlas()
        {
            var sprite = new SpriteInfo { UV = new Rectangle(100, 200, 44, 88), LogicalSize = new Point(44, 88) };

            sprite.GetSourceRect(new Rectangle(5, 10, 20, 30)).Should().Be(new Rectangle(105, 210, 20, 30));
        }

        [Fact]
        public void Source_Rect_Of_HD_Art_Scales_With_The_Texture()
        {
            var sprite = new SpriteInfo { UV = new Rectangle(100, 200, 352, 704), LogicalSize = new Point(44, 88) };

            sprite.GetSourceRect(new Rectangle(5, 10, 20, 30)).Should().Be(new Rectangle(140, 280, 160, 240));
            sprite.GetSourceRect(new Rectangle(0, 0, 44, 88)).Should().Be(sprite.UV);
        }
    }
}
