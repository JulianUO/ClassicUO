using System.Reflection;
using System.Runtime.CompilerServices;
using ClassicUO.Renderer.Animations;
using Xunit;

namespace ClassicUO.UnitTests.Renderer
{
    public class AnimationSpriteCacheTests
    {
        [Theory]
        [InlineData(new[] { 100, 2047 })]
        [InlineData(new[] { 2048 })]
        [InlineData(new[] { 3000 })]
        [InlineData(new[] { 100, 2048, 5535, 2047 })]
        public void Bodies_of_any_number_have_a_sprite_slot(int[] bodies)
        {
            // the cache needs no graphics device, the rest of Animations does
            object animations = RuntimeHelpers.GetUninitializedObject(typeof(Animations));
            MethodInfo getSprite = typeof(Animations).GetMethod("GetSprite", BindingFlags.NonPublic | BindingFlags.Instance);

            foreach (int body in bodies)
            {
                getSprite.Invoke(animations, new object[] { body, 0, 0 });
            }
        }
    }
}
