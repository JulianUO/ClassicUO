// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace UoAnim
{
    internal static class Program
    {
        private const string Usage = @"uoanim bake <spec.json> [-o body.vd] [--sheet out.png] [--action N] [--scale N] [--overlay fx.vd] [--underlay fx.vd]
uoanim inspect <model.glb>
uoanim info <body.vd>
uoanim sheet <body.vd> -o out.png [--action N] [--scale N]
uoanim extract --uo <UO folder> --body N -o body.vd [--file anim2]
uoanim install <body.vd> --uo <UO folder> --body N --out <new folder> [--file anim2]";

        private static int Main(string[] args)
        {
            try
            {
                Run(args);
                return 0;
            }
            catch (Exception e) when (e is InvalidOperationException or IOException or InvalidDataException
                                          or ArgumentException or System.Text.Json.JsonException or UnauthorizedAccessException
                                          or SharpGLTF.Validation.SchemaException)
            {
                Console.Error.WriteLine("error: " + e.Message);
                return 1;
            }
        }

        private static void Run(string[] args)
        {
            var positional = new List<string>();
            var options = new Dictionary<string, string>();
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i].StartsWith('-'))
                {
                    if (i + 1 >= args.Length) throw new ArgumentException(args[i] + " needs a value");
                    options[args[i].TrimStart('-')] = args[++i];
                }
                else positional.Add(args[i]);
            }

            string Need(string name) => options.TryGetValue(name, out var v) ? v : throw new ArgumentException($"Missing --{name}\n{Usage}");
            int Number(string name, int fallback) => options.TryGetValue(name, out var v) ? int.Parse(v) : fallback;
            string Input() => positional.Count > 1 ? positional[1] : throw new ArgumentException(Usage);

            switch (positional.FirstOrDefault())
            {
                case "bake":
                {
                    var settings = Settings.Load(Input());
                    var blocks = Baker.Bake(settings, Console.WriteLine,
                        options.GetValueOrDefault("overlay"), options.GetValueOrDefault("underlay"));
                    var output = options.GetValueOrDefault("o") ?? Path.ChangeExtension(Input(), ".vd");
                    UoFormat.WriteVd(output, settings.Kind, blocks);
                    Console.WriteLine("Wrote " + output);
                    if (options.TryGetValue("sheet", out var sheet))
                        Sheet.Write(sheet, blocks, Number("action", FirstAction(blocks)), Number("scale", 1));
                    break;
                }
                case "inspect":
                {
                    var model = Model.Load(Input());
                    Console.WriteLine("Meshes: " + string.Join(", ", model.Parts.Select(p => p.Name).Distinct()));
                    Console.WriteLine("Clips:  " + string.Join(", ", model.Clips.Select(c => $"{c} ({model.FindClip(c).Duration:0.00}s)")));
                    var points = model.Pose(null, 0).SelectMany(t => new[] { t.P0, t.P1, t.P2 }).ToList();
                    Console.WriteLine($"Size:   x {points.Min(p => p.X):0.00}..{points.Max(p => p.X):0.00}, " +
                                      $"y {points.Min(p => p.Y):0.00}..{points.Max(p => p.Y):0.00}, " +
                                      $"z {points.Min(p => p.Z):0.00}..{points.Max(p => p.Z):0.00}  (y is height, +z is the front)");
                    break;
                }
                case "info":
                {
                    var (kind, blocks) = UoFormat.ReadVd(Input());
                    var actions = UoFormat.ActionsOf(kind);
                    Console.WriteLine(kind);
                    for (int a = 0; a < actions.Length; a++)
                    {
                        var block = blocks[a * UoFormat.Directions];
                        if (block == null) { Console.WriteLine($"{a,2} {actions[a],-22} empty"); continue; }
                        var frames = UoFormat.DecodeBlock(block).Frames;
                        var f = frames[0];
                        Console.WriteLine($"{a,2} {actions[a],-22} frames={frames.Length,-3} first={f.Width}x{f.Height} center={f.CenterX},{f.CenterY}");
                    }
                    break;
                }
                case "sheet":
                {
                    var (_, blocks) = UoFormat.ReadVd(Input());
                    Sheet.Write(Need("o"), blocks, Number("action", FirstAction(blocks)), Number("scale", 1));
                    break;
                }
                case "extract":
                {
                    var uo = Need("uo");
                    int body = int.Parse(Need("body"));
                    // anim2..anim5 hold the bodies that Bodyconv.def sends there.
                    var file = options.GetValueOrDefault("file", "anim");
                    var blocks = UoFormat.ReadMulBody(Path.Combine(uo, file + ".mul"), Path.Combine(uo, file + ".idx"), body);
                    if (blocks.All(b => b == null)) throw new InvalidOperationException($"{file}.mul has nothing at body {body}");
                    UoFormat.WriteVd(Need("o"), UoFormat.KindOfBody(body), blocks);
                    break;
                }
                case "install":
                {
                    var (kind, blocks) = UoFormat.ReadVd(Input());
                    var uo = Path.GetFullPath(Need("uo"));
                    var outDir = Path.GetFullPath(Need("out"));
                    int body = int.Parse(Need("body"));
                    if (UoFormat.KindOfBody(body) != kind)
                        throw new InvalidOperationException($"Body {body} is a {UoFormat.KindOfBody(body)} slot in anim.mul (0-199 monster, 200-399 animal, 400+ equipment), the file is {kind}");
                    if (string.Equals(uo.TrimEnd('/', '\\'), outDir.TrimEnd('/', '\\'), StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException("--out must be a different folder: the originals are not modified");

                    // A body that Bodyconv.def sends to anim2..anim5 is replaced there.
                    var file = options.GetValueOrDefault("file", "anim");
                    Directory.CreateDirectory(outDir);
                    var mul = Path.Combine(outDir, file + ".mul");
                    var idx = Path.Combine(outDir, file + ".idx");

                    // Installing a second body into the same folder keeps the first.
                    if (!File.Exists(mul)) File.Copy(Path.Combine(uo, file + ".mul"), mul);
                    if (!File.Exists(idx)) File.Copy(Path.Combine(uo, file + ".idx"), idx);

                    if (UoFormat.ReadMulBody(mul, idx, body).Any(b => b != null))
                        Console.WriteLine($"Note: body {body} already had an animation; the copy now points at the new one.");
                    UoFormat.WriteMulBody(mul, idx, body, blocks);
                    Console.WriteLine($"Wrote {mul} and {idx} with body {body}");
                    break;
                }
                default:
                    throw new ArgumentException(Usage);
            }
        }

        private static int FirstAction(byte[][] blocks)
        {
            int i = Array.FindIndex(blocks, b => b != null);
            return i < 0 ? 0 : i / UoFormat.Directions;
        }
    }
}
