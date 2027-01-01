// usage: preview <job folder>  (job.json and the raw frames are written by ../ver.py)
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using ClassicUO.Game.Auras;

string folder = args[0];
using JsonDocument job = JsonDocument.Parse(File.ReadAllText(Path.Combine(folder, "job.json")));
JsonElement root = job.RootElement;

var catalog = new AuraCatalog();
catalog.Read(File.ReadAllText(root.GetProperty("catalog").GetString()), "catalog");
catalog.Read(File.ReadAllText(root.GetProperty("aura").GetString()), "aura");

if (catalog.Problems.Count > 0) return 1;

AuraDefinition aura = catalog.Find(root.GetProperty("name").GetString());

if (aura == null)
{
    Console.Error.WriteLine("that name is not in the file");

    return 1;
}

var pieces = root.GetProperty("pieces").EnumerateArray().Select(p => (
    X: p.GetProperty("x").GetInt32(),
    Y: p.GetProperty("y").GetInt32(),
    Rider: p.GetProperty("rider").GetBoolean(),
    Frames: p.GetProperty("frames").EnumerateArray().Select(f => (
        Width: f.GetProperty("w").GetInt32(),
        Height: f.GetProperty("h").GetInt32(),
        Pixels: ReadPixels(Path.Combine(folder, f.GetProperty("file").GetString()))
    )).ToArray()
)).ToArray();

int minX = Math.Min(0, pieces.Min(p => p.X)), minY = Math.Min(0, pieces.Min(p => p.Y));
int maxX = Math.Max(0, pieces.Max(p => p.X + p.Frames[0].Width)), maxY = Math.Max(0, pieces.Max(p => p.Y + p.Frames[0].Height));
var sizes = new System.Collections.Generic.List<string>();

foreach (int level in root.GetProperty("levels").EnumerateArray().Select(l => l.GetInt32()))
{
    // the same canvas MobileAuraManager.Paint makes
    int margin = AuraPainter.Margin(level);
    (int side, int below) = AuraPainter.GroundReach(aura, level, maxX - minX, maxY - minY);
    int left = Math.Min(minX - margin, -side), top = minY - margin - 10;
    int width = Math.Min(Math.Max(maxX + margin, side) - left, 640);
    int height = Math.Min(Math.Max(maxY + margin / 2 + 12, below) - top, 640);

    var canvas = new AuraCanvas();
    canvas.Resize(width, height, -left, -top);

    foreach (var piece in pieces)
    {
        var now = piece.Frames[0];
        canvas.Stamp(piece.Rider ? canvas.Rider : canvas.Subject, now.Pixels, now.Width, now.Height, piece.X, piece.Y, false);

        for (int back = 1; !piece.Rider && back < piece.Frames.Length && back <= canvas.Previous.Length; back++)
        {
            var old = piece.Frames[back];
            canvas.Stamp(canvas.Previous[back - 1], old.Pixels, old.Width, old.Height, piece.X, piece.Y, false);
        }
    }

    AuraPainter.Paint(canvas, aura, level, 3, -1, 0);

    var bytes = new byte[canvas.Length * 4];
    Buffer.BlockCopy(canvas.Pixels, 0, bytes, 0, bytes.Length);
    File.WriteAllBytes(Path.Combine(folder, $"aura-{level}.rgba"), bytes);
    sizes.Add($"{level} {left} {top} {width} {height}");
}

File.WriteAllLines(Path.Combine(folder, "sizes.txt"), sizes);

return 0;

static uint[] ReadPixels(string path)
{
    byte[] bytes = File.ReadAllBytes(path);
    var pixels = new uint[bytes.Length / 4];
    Buffer.BlockCopy(bytes, 0, pixels, 0, bytes.Length);

    return pixels;
}
