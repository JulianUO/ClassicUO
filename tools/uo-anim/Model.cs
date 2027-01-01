// SPDX-License-Identifier: BSD-2-Clause

// Loads a glTF/GLB and gives its triangles posed at any moment of any clip.
// glTF convention: +Y up, the model faces +Z.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Numerics;
using SharpGLTF.Schema2;
using SkiaSharp;
using StbImageSharp;

namespace UoAnim
{
    public sealed class Texture
    {
        public int Width, Height;
        public byte[] Rgba;
    }

    public sealed class Part
    {
        public string Name, Material;
        public bool Occluder;
        public Node Node;
        public int[] Indices;
        public Vector3[] Positions, Normals;
        public Vector2[] Uvs;
        public Vector4[] Joints, Weights, Colors; // Colors: one per vertex, if the mesh is painted that way
        public Vector4 Color = Vector4.One;
        public Texture Texture;
        public float AlphaCutoff;
    }

    public struct Triangle
    {
        public Vector3 P0, P1, P2, N0, N1, N2;
        public Vector2 T0, T1, T2;
        public Vector4 C0, C1, C2;
        public Vector3 R0, R1, R2; // at rest
        public Part Part;
    }

    public sealed class Model
    {
        private readonly ModelRoot _root;
        private readonly Dictionary<string, Texture> _textures = new();
        public List<Part> Parts { get; } = new();

        private Model(ModelRoot root) => _root = root;

        public IEnumerable<string> Clips => _root.LogicalAnimations.Select(a => a.Name ?? $"clip{a.LogicalIndex}");

        public Animation FindClip(string name) =>
            _root.LogicalAnimations.FirstOrDefault(a => string.Equals(a.Name ?? $"clip{a.LogicalIndex}", name, StringComparison.OrdinalIgnoreCase));

        public static Model Load(string path)
        {
            var model = new Model(ModelRoot.Load(path));

            foreach (var node in model._root.LogicalNodes)
            {
                if (node.Mesh == null) continue;

                foreach (var prim in node.Mesh.Primitives)
                {
                    var position = prim.GetVertexAccessor("POSITION");
                    if (position == null) continue;

                    var part = new Part
                    {
                        Name = node.Name ?? node.Mesh.Name ?? $"node{node.LogicalIndex}",
                        Node = node,
                        Positions = position.AsVector3Array().ToArray(),
                        Normals = prim.GetVertexAccessor("NORMAL")?.AsVector3Array().ToArray(),
                        Uvs = prim.GetVertexAccessor("TEXCOORD_0")?.AsVector2Array().ToArray(),
                        Colors = prim.GetVertexAccessor("COLOR_0") is { } painted ? ReadColors(painted) : null,
                        Joints = prim.GetVertexAccessor("JOINTS_0")?.AsVector4Array().ToArray(),
                        Weights = prim.GetVertexAccessor("WEIGHTS_0")?.AsVector4Array().ToArray(),
                        Indices = prim.GetTriangleIndices().SelectMany(t => new[] { t.A, t.B, t.C }).ToArray()
                    };

                    var material = prim.Material;
                    part.Material = material?.Name;
                    var channel = material?.FindChannel("BaseColor");
                    if (channel.HasValue)
                    {
                        part.Color = channel.Value.Color;
                        var image = channel.Value.Texture?.PrimaryImage;
                        if (image != null) part.Texture = model.LoadTexture(image);
                    }
                    if (material != null && material.Alpha != AlphaMode.OPAQUE)
                        part.AlphaCutoff = material.Alpha == AlphaMode.MASK ? material.AlphaCutoff : 0.5f;

                    model.Parts.Add(part);
                }
            }

            if (model.Parts.Count == 0) throw new InvalidOperationException(path + " has no meshes");
            return model;
        }

        private static Texture DecodeWebp(byte[] bytes)
        {
            using var data = SKData.CreateCopy(bytes);
            using var codec = SKCodec.Create(data) ?? throw new InvalidOperationException("A texture could not be read");
            var info = new SKImageInfo(codec.Info.Width, codec.Info.Height, SKColorType.Rgba8888, SKAlphaType.Unpremul);
            using var bitmap = SKBitmap.Decode(codec, info);
            return new Texture { Width = info.Width, Height = info.Height, Rgba = bitmap.Bytes };
        }

        private static Vector4[] ReadColors(Accessor accessor) =>
            accessor.Dimensions == DimensionType.VEC3
                ? accessor.AsVector3Array().Select(c => new Vector4(c, 1)).ToArray()
                : accessor.AsVector4Array().ToArray();

        private Texture LoadTexture(Image image)
        {
            string key = image.LogicalIndex.ToString();
            if (!_textures.TryGetValue(key, out var t))
            {
                var bytes = image.Content.Content.ToArray();
                if (image.Content.IsWebp) // what image-to-3D generators such as TRELLIS.2 write
                    _textures[key] = t = DecodeWebp(bytes);
                else
                {
                    var decoded = ImageResult.FromMemory(bytes, ColorComponents.RedGreenBlueAlpha);
                    _textures[key] = t = new Texture { Width = decoded.Width, Height = decoded.Height, Rgba = decoded.Data };
                }
            }
            return t;
        }

        // Where the skeleton's root joint is at a moment, used to keep walk cycles in place.
        public Vector3 RootPosition(Animation clip, float time)
        {
            var skin = _root.LogicalSkins.FirstOrDefault();
            if (skin == null) return Vector3.Zero;

            var joints = new HashSet<Node>();
            for (int i = 0; i < skin.JointsCount; i++) joints.Add(skin.GetJoint(i).Joint);
            var rootJoint = Enumerable.Range(0, skin.JointsCount).Select(i => skin.GetJoint(i).Joint)
                .First(j => j.VisualParent == null || !joints.Contains(j.VisualParent));

            return World(rootJoint, clip, time).Translation;
        }

        private static Matrix4x4 World(Node node, Animation clip, float time) =>
            clip == null ? node.WorldMatrix : node.GetWorldMatrix(clip, time);

        public List<Triangle> Pose(Animation clip, float time)
        {
            var triangles = new List<Triangle>();

            foreach (var part in Parts)
            {
                var count = part.Positions.Length;
                var positions = new Vector3[count];
                var normals = part.Normals != null ? new Vector3[count] : null;
                var skin = part.Node.Skin;

                Matrix4x4[] bones = null;
                if (skin != null && part.Joints != null && part.Weights != null)
                {
                    bones = new Matrix4x4[skin.JointsCount];
                    for (int i = 0; i < bones.Length; i++)
                    {
                        var (joint, inverseBind) = skin.GetJoint(i);
                        bones[i] = inverseBind * World(joint, clip, time);
                    }
                }
                var rigid = bones == null ? World(part.Node, clip, time) : Matrix4x4.Identity;

                for (int v = 0; v < count; v++)
                {
                    var matrix = rigid;
                    if (bones != null)
                    {
                        var j = part.Joints[v];
                        var w = part.Weights[v];
                        matrix = bones[(int)j.X] * w.X + bones[(int)j.Y] * w.Y + bones[(int)j.Z] * w.Z + bones[(int)j.W] * w.W;
                    }
                    positions[v] = Vector3.Transform(part.Positions[v], matrix);
                    if (normals != null) normals[v] = Vector3.TransformNormal(part.Normals[v], matrix);
                }

                for (int i = 0; i + 2 < part.Indices.Length; i += 3)
                {
                    int a = part.Indices[i], b = part.Indices[i + 1], c = part.Indices[i + 2];
                    var t = new Triangle { P0 = positions[a], P1 = positions[b], P2 = positions[c], Part = part };
                    t.R0 = part.Positions[a]; t.R1 = part.Positions[b]; t.R2 = part.Positions[c];
                    if (normals != null) { t.N0 = normals[a]; t.N1 = normals[b]; t.N2 = normals[c]; }
                    else t.N0 = t.N1 = t.N2 = Vector3.Cross(t.P1 - t.P0, t.P2 - t.P0);
                    if (part.Uvs != null) { t.T0 = part.Uvs[a]; t.T1 = part.Uvs[b]; t.T2 = part.Uvs[c]; }
                    if (part.Colors != null) { t.C0 = part.Colors[a]; t.C1 = part.Colors[b]; t.C2 = part.Colors[c]; }
                    triangles.Add(t);
                }
            }

            return triangles;
        }
    }
}
