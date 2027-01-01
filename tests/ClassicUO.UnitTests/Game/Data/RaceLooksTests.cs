using System.IO;
using ClassicUO.Game.Data;
using FluentAssertions;
using Xunit;

namespace ClassicUO.UnitTests.Game.Data
{
    public class RaceLooksTests
    {
        private static void Load(string content)
        {
            string path = Path.GetTempFileName();
            File.WriteAllText(path, content);
            RaceLooks.Load(path);
            File.Delete(path);
        }

        [Fact]
        public void A_Human_With_A_Race_Hue_Is_Drawn_As_That_Race()
        {
            Load("# body hue draw gump\r\n400 1803 1904 51456\r\n400 1144 1905 51457 # uruk\r\n");

            RaceLooks.TryGet(400, 1803, out RaceLook mordor).Should().BeTrue();
            mordor.Should().Be(new RaceLook(1904, 51456));

            // the partial and translucent flags are not part of the colour
            RaceLooks.TryGet(400, 0x8000 | 1144, out RaceLook uruk).Should().BeTrue();
            uruk.Body.Should().Be(1905);
        }

        [Fact]
        public void Other_Humans_And_Other_Bodies_Stay_As_They_Are()
        {
            Load("400 1803 1904 51456\n");

            RaceLooks.TryGet(400, 1002, out _).Should().BeFalse();
            RaceLooks.TryGet(401, 1803, out _).Should().BeFalse();
        }

        [Fact]
        public void A_Missing_File_Or_A_Bad_Line_Defines_Nothing()
        {
            Load("400 1803 1904\nhuman 1803 1904 51456\n400 99999 1904 51456\n");
            RaceLooks.TryGet(400, 1803, out _).Should().BeFalse();

            Load("400 1803 1904 51456\n");
            RaceLooks.Load(Path.Combine(Path.GetTempPath(), "no-such-races.def"));
            RaceLooks.TryGet(400, 1803, out _).Should().BeFalse();
        }
    }
}
