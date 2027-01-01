// SPDX-License-Identifier: BSD-2-Clause

using System;
using System.Collections.Generic;
using System.Linq;
using System.Numerics;
using System.Threading.Tasks;

namespace UoAnim
{
    public static class Baker
    {
        // over and under are .vd files of effects (fire, glows) drawn on top of the model and behind it.
        public static byte[][] Bake(Settings s, Action<string> log, string over = null, string under = null)
        {
            var model = Model.Load(s.Model);
            SelectParts(model, s);

            var kind = s.Kind;
            var actions = UoFormat.ActionsOf(kind);
            foreach (var key in s.Actions.Keys)
                if (!actions.Contains(key, StringComparer.OrdinalIgnoreCase))
                    throw new InvalidOperationException($"\"{key}\" is not an action of {s.Type}. Actions: {string.Join(", ", actions)}");

            byte[][] reference = null;
            if (s.FramesFrom != null)
            {
                var (refKind, blocks) = UoFormat.ReadVd(s.FramesFrom);
                if (refKind != kind) throw new InvalidOperationException($"framesFrom is a {refKind} file, the spec is {kind}");
                reference = blocks;
            }

            Ramp.Prepare(model, s);
            var tone = s.Levels != null || s.Contrast > 0 ? Tone.Measure(model, s) : null;
            var front = Effects(over, kind);
            var back = Effects(under, kind);
            var result = new byte[actions.Length * UoFormat.Directions][];
            var missing = new List<string>();

            for (int a = 0; a < actions.Length; a++)
            {
                var name = actions[a];
                var action = s.ActionFor(name) ?? new ActionSettings();
                var clipName = action.Clip ?? (model.FindClip(name) != null ? name : s.Fallback);

                // A model with no clips at all (a rigid item, a test mesh) bakes its bind pose.
                bool bindPose = !model.Clips.Any();
                var clip = clipName == null ? null : model.FindClip(clipName);
                if (clip == null && !bindPose)
                {
                    if (clipName != null)
                        throw new InvalidOperationException($"Clip \"{clipName}\" not found. Clips: {string.Join(", ", model.Clips)}");
                    missing.Add(name);
                    continue;
                }

                bool walking = name.StartsWith("Walk", StringComparison.Ordinal) || name.StartsWith("Run", StringComparison.Ordinal);
                bool loop = action.Loop ?? (walking || name is "Stand" or "Fly" or "OnmountRideSlow" or "OnmountRideFast");
                bool inPlace = action.InPlace ?? walking;
                int frames = action.Frames ?? ReferenceFrames(reference, a) ?? (bindPose ? 1 : UoFormat.UsualFrames(kind, a));
                if (frames is < 1 or > 60) throw new InvalidOperationException($"{name}: frames must be 1 to 60");

                float duration = clip?.Duration ?? 0;
                float start = action.Start, end = action.End ?? duration;

                // Root travel over the clip, taken out frame by frame so a walk stays on its tile.
                var travel = Vector3.Zero;
                if (inPlace && clip != null && end > start)
                {
                    travel = model.RootPosition(clip, end) - model.RootPosition(clip, start);
                    travel.Y = 0;
                }

                var poses = new List<Triangle>[frames];
                var shifts = new Vector3[frames];
                for (int f = 0; f < frames; f++)
                {
                    // A loop leaves out the last moment, which repeats the first.
                    float u = frames == 1 ? 0 : (float)f / (loop ? frames : frames - 1);
                    poses[f] = model.Pose(clip, start + (end - start) * u);
                    shifts[f] = travel * u;
                }

                Parallel.For(0, UoFormat.Directions, d =>
                {
                    var sprites = new Sprite[frames];
                    for (int f = 0; f < frames; f++)
                    {
                        sprites[f] = Renderer.Render(poses[f], d, s, shifts[f]);
                        tone?.Apply(sprites[f]);
                    }
                    var behind = Layer(back, a * UoFormat.Directions + d);
                    var ahead = Layer(front, a * UoFormat.Directions + d);
                    for (int f = 0; f < frames; f++)
                    {
                        if (f < behind.Length) sprites[f] = Sprite.Stack(behind[f], sprites[f]);
                        if (f < ahead.Length) sprites[f] = Sprite.Stack(sprites[f], ahead[f]);
                    }
                    var indexed = Palette.Index(sprites, out var palette);
                    result[a * UoFormat.Directions + d] = UoFormat.EncodeBlock(indexed, palette);
                });

                log($"{a,2} {name,-22} clip={clip?.Name ?? "(bind pose)",-16} frames={frames}");
            }

            if (missing.Count > 0)
                log($"Left empty (no clip and no fallback): {string.Join(", ", missing)}");
            if (result.All(b => b == null))
                throw new InvalidOperationException($"No action matched a clip. Clips: {string.Join(", ", model.Clips)}");

            return result;
        }

        private static byte[][] Effects(string path, BodyKind kind)
        {
            if (path == null) return null;
            var (found, blocks) = UoFormat.ReadVd(path);
            if (found != kind) throw new InvalidOperationException($"{path} is a {found} file, the spec is {kind}");
            return blocks;
        }

        private static Sprite[] Layer(byte[][] effects, int slot)
        {
            if (effects?[slot] == null) return Array.Empty<Sprite>();
            var block = UoFormat.DecodeBlock(effects[slot]);
            return block.Frames.Select(f => new Sprite
            {
                Width = f.Width,
                Height = f.Height,
                CenterX = f.CenterX,
                CenterY = f.CenterY,
                Colors = f.Pixels.Select(p => p < 0 ? -1 : block.Palette[p] & 0x7FFF).ToArray()
            }).ToArray();
        }

        private static int? ReferenceFrames(byte[][] reference, int action)
        {
            var block = reference?[action * UoFormat.Directions];
            return block == null ? null : UoFormat.DecodeBlock(block).Frames.Length;
        }

        private static void SelectParts(Model model, Settings s)
        {
            var names = model.Parts.Select(p => p.Name).Distinct().ToList();
            foreach (var wanted in s.Render.Concat(s.Occlude))
                if (!names.Contains(wanted, StringComparer.OrdinalIgnoreCase))
                    throw new InvalidOperationException($"No mesh named \"{wanted}\". Meshes: {string.Join(", ", names)}");

            model.Parts.RemoveAll(p =>
            {
                p.Occluder = s.Occlude.Contains(p.Name, StringComparer.OrdinalIgnoreCase);
                return !p.Occluder && s.Render.Count > 0 && !s.Render.Contains(p.Name, StringComparer.OrdinalIgnoreCase);
            });
            if (model.Parts.All(p => p.Occluder)) throw new InvalidOperationException("Nothing left to draw");
        }
    }
}
