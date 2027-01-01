using System;
using System.Reflection;
using System.Runtime.CompilerServices;
using ClassicUO.Game;
using ClassicUO.Game.Managers;
using ClassicUO.IO;
using ClassicUO.Network;
using ClassicUO.Renderer;
using FluentAssertions;
using Xunit;

namespace ClassicUO.UnitTests.Game.Managers
{
    public class RegionMoodManagerTests
    {
        private delegate void Handler(World world, ref StackDataReader p);

        private const float GraveExposure = 0.74f;
        private const float WildExposure = 0.90f;

        private static World WorldWithMoods()
        {
            var world = (World)RuntimeHelpers.GetUninitializedObject(typeof(World));
            typeof(World)
                .GetField("<RegionMood>k__BackingField", BindingFlags.NonPublic | BindingFlags.Instance)!
                .SetValue(world, new RegionMoodManager(world));

            return world;
        }

        // The packet as the server sends it, without the id and length bytes.
        private static void Receive(World world, params byte[] body)
        {
            var handle = (Handler)typeof(PacketHandlers)
                .GetMethod("UniversalCommandHandler", BindingFlags.NonPublic | BindingFlags.Static)!
                .CreateDelegate(typeof(Handler));
            var reader = new StackDataReader(body);
            handle(world, ref reader);
        }

        private static MoodGrade At(World world, int x, int y, int map = 0) => world.RegionMood.Target(map, x, y);

        [Fact]
        public void The_file_gives_each_area_its_mood()
        {
            World world = WorldWithMoods();

            At(world, 1375, 1482).Exposure.Should().BeApproximately(GraveExposure, 0.01f);
            At(world, 3000, 3000).Exposure.Should().BeApproximately(WildExposure, 0.01f);
            At(world, 1375, 1482, map: 2).Should().Be(MoodGrade.Neutral);
        }

        [Fact]
        public void Borders_fade_over_many_tiles()
        {
            World world = WorldWithMoods();
            float previous = At(world, 1200, 1482).Exposure;
            float biggest = 0;
            int changing = 0;

            for (int x = 1201; x <= 1375; x++)
            {
                float now = At(world, x, 1482).Exposure;
                float step = Math.Abs(now - previous);
                biggest = Math.Max(biggest, step);
                changing += step > 0.0001f ? 1 : 0;
                previous = now;
            }

            biggest.Should().BeLessThan(0.01f);
            changing.Should().BeGreaterThan(50);
        }

        [Fact]
        public void Leaving_the_graveyard_is_much_shorter_than_approaching_it()
        {
            World world = WorldWithMoods();
            float approaching = At(world, 1410, 1482).Exposure;

            At(world, 1365, 1482).Exposure.Should().BeLessThan(0.8f);

            for (int x = 1366; x <= 1410; x++)
            {
                At(world, x, 1482);
            }

            float leaving = At(world, 1410, 1482).Exposure;

            leaving.Should().BeGreaterThan(approaching + 0.05f);
        }

        [Fact]
        public void The_walk_from_the_graveyard_into_town_is_not_turned_gold()
        {
            World world = WorldWithMoods();
            const float capital = 1.14f;

            for (int step = 0; step <= 150; step++)
            {
                At(world, 1365 + step * 130 / 150, 1482 + step * 147 / 150).Exposure.Should().BeLessThanOrEqualTo(capital + 0.001f);
            }
        }

        [Theory]
        [InlineData(1)]
        [InlineData(0x1F)]
        public void A_binary_id_applies_only_when_the_file_lists_it(byte id)
        {
            World world = WorldWithMoods();

            Receive(world, 0x00, 0x20, id, 0x00);

            At(world, 3000, 3000).Exposure.Should().BeApproximately(id == 1 ? GraveExposure : WildExposure, 0.01f);
        }

        [Fact]
        public void The_server_can_declare_and_release_a_cemetery()
        {
            World world = WorldWithMoods();

            // SENDPACKET 0fe W0007 W0020 B01 B0, minus the three header bytes.
            Receive(world, 0x00, 0x20, 0x01, 0x00);
            At(world, 3000, 3000).Exposure.Should().BeApproximately(GraveExposure, 0.01f);

            Receive(world, 0x00, 0x20, 0x00, 0x00);
            At(world, 3000, 3000).Exposure.Should().BeApproximately(WildExposure, 0.01f);
        }

        [Fact]
        public void The_message_can_also_be_text()
        {
            World world = WorldWithMoods();

            Receive(world, 0x00, 0x20, (byte)'c', (byte)'e', (byte)'m', (byte)'e', (byte)'t', (byte)'e', (byte)'r', (byte)'y', 0x00);
            At(world, 3000, 3000).Exposure.Should().BeApproximately(GraveExposure, 0.01f);

            Receive(world, 0x00, 0x20, (byte)'a', (byte)'u', (byte)'t', (byte)'o', 0x00);
            At(world, 3000, 3000).Exposure.Should().BeApproximately(WildExposure, 0.01f);
        }

        [Fact]
        public void Logging_out_forgets_what_the_server_said()
        {
            World world = WorldWithMoods();

            world.RegionMood.SetServerMood("swamp").Should().BeTrue();
            world.RegionMood.Reset();

            At(world, 3000, 3000).Exposure.Should().BeApproximately(WildExposure, 0.01f);
        }
    }
}
