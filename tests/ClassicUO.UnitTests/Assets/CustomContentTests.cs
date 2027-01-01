using System;
using System.IO;
using ClassicUO.Assets;
using ClassicUO.Utility;
using FluentAssertions;
using Xunit;

namespace ClassicUO.UnitTests.Assets
{
    public sealed class CustomContentTests : IDisposable
    {
        private readonly string _uo;
        private readonly string _custom;

        public CustomContentTests()
        {
            _uo = Path.Combine(Path.GetTempPath(), "uoa-custom-" + Guid.NewGuid().ToString("N"));
            _custom = Path.Combine(_uo, CustomContent.FOLDER_NAME);
            Directory.CreateDirectory(_custom);

            // an empty tiledata.mul big enough for items up to 0x3FFF, and an empty hues.mul
            File.WriteAllBytes(Path.Combine(_uo, "tiledata.mul"), new byte[512 * (4 + 32 * 30) + 512 * (4 + 32 * 41)]);
            File.WriteAllBytes(Path.Combine(_uo, "hues.mul"), new byte[375 * (4 + 8 * 88)]);
            File.WriteAllBytes(Path.Combine(_uo, "radarcol.mul"), new byte[4]);
        }

        public void Dispose() => Directory.Delete(_uo, true);

        private UOFileManager Open()
        {
            var files = new UOFileManager(ClientVersion.CV_70130, _uo);
            files.Animations.Load();
            files.TileData.Load();
            files.Hues.Load();

            return files;
        }

        private void Write(string relative, byte[] data)
        {
            string path = Path.Combine(_custom, relative);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllBytes(path, data);
        }

        private void Write(string relative, string text) => Write(relative, System.Text.Encoding.UTF8.GetBytes(text));

        // Every action and facing holds one 1x1 frame of the given palette colour, except the last, left empty.
        private static byte[] Vd(short kind, int actions, ushort color)
        {
            var block = new MemoryStream();
            var w = new BinaryWriter(block);

            for (int i = 0; i < 256; i++)
            {
                w.Write(i == 1 ? color : (ushort)0);
            }

            w.Write(1);     // frames
            w.Write(8);     // offset of the frame, from the frame count
            w.Write((short)0);
            w.Write((short)0);
            w.Write((short)1);
            w.Write((short)1);
            w.Write(1u | (0x3FFu << 12)); // one pixel at (0, -1) from the anchor
            w.Write((byte)1);
            w.Write(0x7FFF7FFFu);

            byte[] bytes = block.ToArray();
            int count = actions * 5;

            var vd = new MemoryStream();
            var v = new BinaryWriter(vd);
            v.Write((short)6);
            v.Write(kind);

            for (int i = 0; i < count; i++)
            {
                bool empty = i == count - 1;
                v.Write(empty ? -1 : 4 + count * 12 + i * bytes.Length);
                v.Write(empty ? -1 : bytes.Length);
                v.Write(empty ? -1 : 0);
            }

            for (int i = 0; i < count - 1; i++)
            {
                v.Write(bytes);
            }

            return vd.ToArray();
        }

        private static uint FirstPixel(UOFileManager files, ushort body, out int actions, out AnimationGroupsType type, out AnimationFlags flags)
        {
            ushort hue = 0;
            flags = AnimationFlags.None;

            var indices = files.Animations.GetIndices(files.Version, body, ref hue, ref flags, out int file, out type);
            actions = indices.Length / AnimationsLoader.MAX_DIRECTIONS;

            var frames = files.Animations.ReadMULAnimationFrames(
                file,
                new AnimationsLoader.AnimationDirection { Position = indices[0].Position, Size = indices[0].Size }
            );

            return frames[0].Pixels[0];
        }

        [Fact]
        public void A_Vd_Gives_A_Body_Its_Animation_Over_Bodyconv_And_Keeps_The_Mobtype()
        {
            File.WriteAllText(Path.Combine(_uo, "mobtypes.txt"), "104\tMONSTER\t10009\n");
            File.WriteAllText(Path.Combine(_uo, "Bodyconv.def"), "104 13 -1 -1 -1\n");
            File.WriteAllBytes(Path.Combine(_uo, "anim2.mul"), new byte[16]);
            File.WriteAllBytes(Path.Combine(_uo, "anim2.idx"), new byte[12]);
            Write("dragon/dragon.vd", Vd(0, 22, 0x7C00));
            Write("dragon/manifest.json", "{ \"animations\": [ { \"body\": 104, \"vd\": \"dragon.vd\" }, ] } // trailing comma");

            using var files = Open();
            var content = CustomContent.Load(files, _custom);
            files.Animations.ProcessBodyConvDef(BodyConvFlags.Anim1 | BodyConvFlags.Anim2);

            content.Problems.Should().BeEmpty();
            uint pixel = FirstPixel(files, 104, out int actions, out var type, out var flags);
            pixel.Should().Be(HuesHelper.Color16To32(0x7C00) | 0xFF_00_00_00);
            actions.Should().Be(22);
            type.Should().Be(AnimationGroupsType.Monster);
            // CanFlying and Unknown1 stay, UseUopAnimation does not
            flags.Should().Be((AnimationFlags)0x80000009);
        }

        [Theory]
        [InlineData(1, 13, AnimationGroupsType.Animal)]
        [InlineData(2, 35, AnimationGroupsType.Human)]
        public void The_Vd_Says_What_Kind_Of_Body_It_Is(int kind, int expected, AnimationGroupsType animType)
        {
            Write("manifest.json", "{ \"animations\": [ { \"body\": \"0x172\", \"vd\": \"a.vd\" } ] }");
            Write("a.vd", Vd((short)kind, expected, 0x001F));

            using var files = Open();
            CustomContent.Load(files, _custom).Problems.Should().BeEmpty();

            FirstPixel(files, 370, out int actions, out var type, out _);
            actions.Should().Be(expected);
            type.Should().Be(animType);
        }

        [Fact]
        public void Items_Gumps_Art_Hues_And_Races_Come_From_The_Manifest()
        {
            Write("p/13314.art", new byte[] { 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0x1F, 0, 0, 0, 0, 0 });
            Write("p/7.gump", new byte[] { 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0x00, 0x7C, 1, 0 });

            string colors = "\"#000000\", \"#ffffff\"" + string.Concat(System.Linq.Enumerable.Repeat(", 31", 30));

            Write("p/manifest.json", @"{
                ""items"": [
                    { ""id"": ""0x3402"", ""name"": ""horse"", ""flags"": [""Wearable""], ""layer"": 25, ""anim"": 370, ""art"": ""13314.art"" },
                    { ""id"": 13313, ""copy"": ""0x3402"", ""anim"": 844, ""weight"": 7 }
                ],
                ""gumps"": [ { ""id"": 7, ""file"": ""7.gump"" } ],
                ""hues"": [ { ""id"": 2990, ""colors"": [" + colors + @"] } ],
                ""races"": [ { ""hue"": 1803, ""body"": 1904, ""gump"": 51456 } ]
            }");

            using var files = Open();
            var content = CustomContent.Load(files, _custom);

            content.Problems.Should().BeEmpty();

            var horse = files.TileData.StaticData[0x3402];
            horse.Name.Should().Be("horse");
            horse.IsWearable.Should().BeTrue();
            horse.Layer.Should().Be(25);
            horse.AnimID.Should().Be(370);

            var copy = files.TileData.StaticData[0x3401];
            copy.Name.Should().Be("horse");
            copy.AnimID.Should().Be(844);
            copy.Weight.Should().Be(7);

            files.Arts.GetArt(0x4000 + 0x3402).Pixels.ToArray().Should().Equal(HuesHelper.Color16To32(0x1F) | 0xFF_00_00_00);
            files.Gumps.GetGump(7).Pixels.ToArray().Should().Equal(HuesHelper.Color16To32(0x7C00) | 0xFF_00_00_00);

            // hue 2990 is the sixth of the 374th block of eight
            ref var hue = ref files.Hues.HuesRange[373].Entries[5];
            ushort black = hue.ColorTable[0], white = hue.ColorTable[1];
            black.Should().Be(1);
            white.Should().Be(0x7FFF);

            content.Races.Should().Equal(new CustomContent.Race(400, 1803, 1904, 51456));
        }

        [Fact]
        public void A_Broken_Entry_Is_Reported_And_The_Rest_Still_Loads()
        {
            byte[] cut = Vd(1, 13, 0x001F);
            Array.Resize(ref cut, cut.Length / 2);

            Write("good.vd", Vd(1, 13, 0x001F));
            Write("cut.vd", cut);
            Write("manifest.json", @"{ ""animations"": [
                { ""body"": 370, ""vd"": ""cut.vd"" },
                { ""body"": 371, ""vd"": ""missing.vd"" },
                { ""body"": 372, ""vd"": ""good.vd"", ""type"": ""monster"" },
                { ""body"": 373, ""vd"": ""good.vd"" }
            ], ""items"": [ { ""id"": 999999 } ] }");
            Write("other.json", "{ not json");

            using var files = Open();
            var content = CustomContent.Load(files, _custom);

            content.Problems.Should().HaveCount(5);
            files.Animations.MaxCustomBody.Should().Be(373);
            File.ReadAllText(Path.Combine(_custom, CustomContent.LOG_NAME)).Should().Contain("PROBLEM");
        }

        [Fact]
        public void Without_The_Folder_Nothing_Changes()
        {
            Directory.Delete(_custom, true);

            using var files = Open();
            var content = CustomContent.Load(files, _custom);

            content.Problems.Should().BeEmpty();
            content.Races.Should().BeEmpty();
            files.Animations.MaxCustomBody.Should().Be(0);
        }
    }
}
