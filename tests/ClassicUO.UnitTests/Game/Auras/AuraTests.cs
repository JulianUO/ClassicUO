using System;
using System.IO;
using System.Linq;
using ClassicUO.Game.Auras;
using FluentAssertions;
using Xunit;

namespace ClassicUO.UnitTests.Game.Auras
{
    public sealed class AuraTests
    {
        private static AuraCatalog BuiltIn() =>
            AuraCatalog.Load(Path.Combine(AppContext.BaseDirectory, "Data", "Client", "auras.json"), null);

        [Fact]
        public void The_built_in_file_has_the_seven_auras_the_server_numbers()
        {
            AuraCatalog catalog = BuiltIn();

            catalog.Problems.Should().BeEmpty();
            catalog.All.Select(a => a.Id + ":" + a.Name).Should().Equal(
                "1:brasa", "2:escarcha", "3:miasma", "4:sombra", "5:sagrada", "6:tormenta", "7:sangre"
            );
            catalog.Find("5").Name.Should().Be("sagrada");
            catalog.Find("BRASA").Id.Should().Be(1);
        }

        [Fact]
        public void A_manifest_replaces_by_name_and_a_broken_entry_is_reported()
        {
            AuraCatalog catalog = BuiltIn();

            catalog.Read(
                @"{ ""auras"": [
                    { ""id"": 9, ""name"": ""brasa"", ""tint"": [""#000011"", ""#000022"", ""#000033""], ""rim"": ""#ffffff"" },
                    { ""id"": 10, ""name"": ""rota"", ""tint"": [""#000011""], ""rim"": ""#ffffff"" }
                ] }",
                "manifest.json"
            );

            catalog.Find("brasa").Id.Should().Be(9);
            catalog.Find("rota").Should().BeNull();
            catalog.Problems.Should().ContainSingle().Which.Should().StartWith("manifest.json");
        }

        private static AuraCanvas Canvas(int level)
        {
            // A 30 x 40 block standing on the anchor, in place of an animal.
            const int WIDTH = 30, HEIGHT = 40;
            var frame = new uint[WIDTH * HEIGHT];
            Array.Fill(frame, 0xFF406080u);

            int margin = AuraPainter.Margin(level);
            var canvas = new AuraCanvas();
            canvas.Resize(WIDTH + margin * 2, HEIGHT + margin * 2, WIDTH / 2 + margin, HEIGHT + margin);
            canvas.Stamp(canvas.Subject, frame, WIDTH, HEIGHT, -WIDTH / 2, -HEIGHT, false);

            return canvas;
        }

        private static uint[] Paint(AuraDefinition aura, int level, int step)
        {
            AuraCanvas canvas = Canvas(level);
            AuraPainter.Paint(canvas, aura, level, step, -1, 0);

            return canvas.Pixels.Take(canvas.Length).ToArray();
        }

        [Fact]
        public void Every_aura_paints_at_every_level_and_grows_from_1_to_5()
        {
            foreach (AuraDefinition aura in BuiltIn().All)
            {
                int[] painted = Enumerable.Range(1, AuraCatalog.MAX_LEVEL)
                    .Select(level => Paint(aura, level, 3).Count(p => p >> 24 != 0))
                    .ToArray();

                painted[0].Should().BeGreaterThan(0, aura.Name);
                painted[3].Should().BeGreaterThan(painted[0], aura.Name);
                painted[4].Should().BeGreaterThan(painted[3], aura.Name);
            }
        }

        [Fact]
        public void The_same_input_paints_the_same_pixels_and_time_changes_them()
        {
            AuraDefinition aura = BuiltIn().Find("brasa");

            Paint(aura, 4, 7).Should().Equal(Paint(aura, 4, 7));
            Paint(aura, 4, 7).Should().NotEqual(Paint(aura, 4, 8));
        }

        [Fact]
        public void Nothing_is_painted_without_a_figure()
        {
            var canvas = new AuraCanvas();
            canvas.Resize(64, 64, 32, 50);

            AuraPainter.Paint(canvas, BuiltIn().Find("sombra"), 5, 0, 0, 0);

            canvas.Pixels.Take(canvas.Length).Should().OnlyContain(p => p == 0);
        }

        private static MobileAuraManager Manager()
        {
            AuraCatalog catalog = BuiltIn();

            return new MobileAuraManager(() => catalog, (body, group, direction, equip) => null);
        }

        [Fact]
        public void A_server_aura_for_a_mount_shows_only_while_mounted()
        {
            MobileAuraManager auras = Manager();

            auras.SetServer(0x10, 2, 9, 1);

            auras.TryGet(0x10, false, out _).Should().BeFalse();
            auras.TryGet(0x10, true, out ActiveAura aura).Should().BeTrue();
            aura.Definition.Name.Should().Be("escarcha");
            aura.Level.Should().Be(AuraCatalog.MAX_LEVEL);

            auras.SetServer(0x10, 0, 0, 0);
            auras.TryGet(0x10, true, out _).Should().BeFalse();
        }

        [Fact]
        public void A_server_aura_for_a_boss_shows_on_foot_and_a_local_one_replaces_it()
        {
            MobileAuraManager auras = Manager();

            auras.SetServer(0x20, 4, 5, 0);
            auras.TryGet(0x20, false, out ActiveAura aura).Should().BeTrue();
            aura.Definition.Name.Should().Be("sombra");

            auras.SetLocal(0x20, auras.Catalog.Find("sangre"), 2, false);
            auras.TryGet(0x20, false, out aura).Should().BeTrue();
            aura.Definition.Name.Should().Be("sangre");
            aura.Level.Should().Be(2);

            auras.ClearLocal(0x20);
            auras.TryGet(0x20, false, out aura).Should().BeTrue();
            aura.Definition.Name.Should().Be("sombra");
        }

        [Fact]
        public void A_server_aura_does_not_blink_out_between_repeats()
        {
            MobileAuraManager auras = Manager();
            uint before = Time.Ticks;

            try
            {
                Time.Ticks = 1_000;
                auras.SetServer(0x30, 1, 3, 0);

                Time.Ticks = 1_000 + 30_000;
                auras.TryGet(0x30, false, out _).Should().BeTrue();

                Time.Ticks = 1_000 + MobileAuraManager.SERVER_TTL_MS + 1;
                auras.TryGet(0x30, false, out _).Should().BeFalse();
            }
            finally
            {
                Time.Ticks = before;
            }
        }
    }
}
