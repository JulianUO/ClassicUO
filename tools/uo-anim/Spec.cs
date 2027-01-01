// SPDX-License-Identifier: BSD-2-Clause

// The JSON file that describes one body to bake. Together with the model it is
// everything that decides the output.

using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace UoAnim
{
    public sealed class CameraSettings
    {
        // Degrees above the horizon. Measured on the client's own horse and cow: 27.3 and 26.9.
        public float Elevation { get; set; } = 27f;
        public float PixelsPerUnit { get; set; } = 34f;
        public float Yaw { get; set; }
        public int AnchorX { get; set; }
        public int AnchorY { get; set; }
    }

    public sealed class LightSettings
    {
        // In camera space: x right, y up, z towards the viewer.
        public float[] Direction { get; set; } = { -0.4f, 0.7f, 0.6f };
        public float Ambient { get; set; } = 0.45f;
        public float Diffuse { get; set; } = 0.75f;
    }

    public sealed class ActionSettings
    {
        public string Clip { get; set; }
        public int? Frames { get; set; }
        public bool? Loop { get; set; }
        public bool? InPlace { get; set; }
        public float Start { get; set; }
        public float? End { get; set; }
    }

    public sealed class Settings
    {
        public string Type { get; set; } = "monster";
        public string Model { get; set; }

        // Mesh node names to draw; empty means all of them.
        public List<string> Render { get; set; } = new();

        // Mesh node names that hide what is behind them but are not drawn (the body under a wearable).
        public List<string> Occlude { get; set; } = new();
        public float OcclusionBias { get; set; } = 0.01f;

        public CameraSettings Camera { get; set; } = new();
        public LightSettings Light { get; set; } = new();
        public int Supersample { get; set; } = 4;
        public float Coverage { get; set; } = 0.5f;

        // Brightness of the pixels on the silhouette; the original sprites have a dark rim. 1 turns it off.
        public float Edge { get; set; } = 0.4f;

        // Inner lines for layered shapes (ribs, fingers): a pixel this far behind its neighbour, in model
        // units, is darkened to Crease. 0 turns it off.
        public float CreaseDepth { get; set; }
        public float Crease { get; set; } = 0.55f;

        // How much each pixel inside the silhouette takes of its neighbours, 0 to 1: the soft,
        // flat look of the original sprites instead of the crisp facets of a low-polygon render.
        public float Soften { get; set; }

        // The widest spread of brightness (0 to 255, between the 5th and 95th percentile) the body may
        // have; a model with more is squeezed towards its middle tone. 0 turns it off.
        public float Contrast { get; set; }

        // The brightness (0 to 255) the body's darkest 5%, middle and lightest 5% must have, to sit in the
        // range of one of the game's creatures. When given it replaces Contrast.
        public float[] Levels { get; set; }

        // The painted volume of the game's creatures. All three are 0 (off) to 1.
        // Shadow: how much darker a part is when another stands between it and ShadowLight (camera
        // space, like the light) - under the wings, under the belly.
        public float Shadow { get; set; }
        public float[] ShadowLight { get; set; } = { 0.25f, 0.85f, 0.45f };

        // Depth: how much darker the far side of the creature is than its near side.
        public float Depth { get; set; }

        // Round: how much each shape darkens towards its rim, over the pixels next to the outline.
        public float Round { get; set; }

        // Grayscale output, for items the server colours with a hue.
        public bool Gray { get; set; }

        // Material name -> colours (hex, dark to light) taken from original sprites; see Ramps.cs.
        public Dictionary<string, string[]> Ramps { get; set; }

        // Speckle fixed to the model, as a share of the light, and how many cells a model unit has.
        public float Grain { get; set; }
        public float GrainSize { get; set; } = 30f;

        // A small hard shine, as on the originals' shells: added to the light before the ramp is read.
        public float Gloss { get; set; }

        // A pixel takes the colour of one sample instead of the mean of all of them.
        public bool Crisp { get; set; }

        [JsonIgnore] public Dictionary<string, Ramp> Painted;

        // UO action name -> clip name, or an object with the clip and its sampling.
        public Dictionary<string, JsonElement> Actions { get; set; } = new();

        // Clip used for actions that have none of their own.
        public string Fallback { get; set; }

        // A .vd to copy the frame count of every action from.
        public string FramesFrom { get; set; }

        private static readonly JsonSerializerOptions Options = new()
        {
            PropertyNameCaseInsensitive = true,
            ReadCommentHandling = JsonCommentHandling.Skip,
            AllowTrailingCommas = true,
            UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
        };

        public static Settings Load(string path)
        {
            var s = JsonSerializer.Deserialize<Settings>(File.ReadAllText(path), Options);
            var folder = Path.GetDirectoryName(Path.GetFullPath(path));
            if (string.IsNullOrEmpty(s.Model)) throw new InvalidDataException("\"model\" is missing");
            s.Model = Path.Combine(folder, s.Model);
            if (s.FramesFrom != null) s.FramesFrom = Path.Combine(folder, s.FramesFrom);
            if (s.Supersample is < 1 or > 8) throw new InvalidDataException("supersample must be 1 to 8");
            return s;
        }

        public BodyKind Kind => Type?.ToLowerInvariant() switch
        {
            "monster" => BodyKind.Monster,
            "animal" => BodyKind.Animal,
            "equipment" or "human" => BodyKind.Equipment,
            _ => throw new InvalidDataException("type must be monster, animal or equipment")
        };

        public ActionSettings ActionFor(string name)
        {
            foreach (var (key, value) in Actions)
            {
                if (!string.Equals(key, name, StringComparison.OrdinalIgnoreCase)) continue;
                return value.ValueKind == JsonValueKind.String
                    ? new ActionSettings { Clip = value.GetString() }
                    : value.Deserialize<ActionSettings>(Options);
            }
            return null;
        }
    }
}
