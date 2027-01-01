using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;

namespace ClassicUO.Renderer
{
    public struct SpriteInfo
    {
        public Texture2D Texture;
        public Rectangle UV;
        public Point Center;
        /// <summary>
        /// On-screen size in classic UO pixels. When an HD override is packed into
        /// <see cref="UV"/>, this stays at the original MUL dimensions so layout is unchanged.
        /// </summary>
        public Point LogicalSize;

        public int DrawWidth => LogicalSize.X > 0 ? LogicalSize.X : UV.Width;
        public int DrawHeight => LogicalSize.Y > 0 ? LogicalSize.Y : UV.Height;

        /// <summary>
        /// Maps a rectangle given in classic UO pixels, relative to the sprite (as returned by
        /// Art.GetRealArtBounds), to the matching region of the texture.
        /// </summary>
        public Rectangle GetSourceRect(Rectangle area)
        {
            int width = DrawWidth;
            int height = DrawHeight;

            if (width <= 0 || height <= 0)
                return new Rectangle(UV.X + area.X, UV.Y + area.Y, area.Width, area.Height);

            int left = area.Left * UV.Width / width;
            int top = area.Top * UV.Height / height;
            int right = area.Right * UV.Width / width;
            int bottom = area.Bottom * UV.Height / height;

            return new Rectangle(UV.X + left, UV.Y + top, right - left, bottom - top);
        }

        public static readonly SpriteInfo Empty = new SpriteInfo { Texture = null };
    }
}
