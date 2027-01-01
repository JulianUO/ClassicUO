// SPDX-License-Identifier: BSD-2-Clause

// The on-disk side: UO animation frames, .vd containers and anim.mul/anim.idx.
// The layout follows what src/ClassicUO.Assets/AnimationsLoader.cs reads.

using System;
using System.Collections.Generic;
using System.IO;

namespace UoAnim
{
    public enum BodyKind { Monster = 0, Animal = 1, Equipment = 2 }

    public static class UoFormat
    {
        // The client stores 5 facings and mirrors 3 of them to make 8.
        public const int Directions = 5;
        public const int PaletteSize = 256;
        private const uint EndOfFrame = 0x7FFF7FFF;

        // Same order as HighAnimationGroup, LowAnimationGroup and PeopleAnimationGroup in the client.
        public static readonly string[] MonsterActions =
        {
            "Walk", "Stand", "Die1", "Die2", "Attack1", "Attack2", "Attack3", "Misc1", "Misc2", "Misc3", "Stumble",
            "SlapGround", "Cast", "GetHit1", "Misc4", "GetHit2", "GetHit3", "Fidget1", "Fidget2", "Fly", "Land", "DieInFlight"
        };

        public static readonly string[] AnimalActions =
        {
            "Walk", "Run", "Stand", "Eat", "Unknown", "Attack1", "Attack2", "Attack3", "Die1", "Fidget1", "Fidget2", "LieDown", "Die2"
        };

        public static readonly string[] PeopleActions =
        {
            "WalkUnarmed", "WalkArmed", "RunUnarmed", "RunArmed", "Stand", "Fidget1", "Fidget2", "StandOnehandedAttack",
            "StandTwohandedAttack", "AttackOnehanded", "AttackUnarmed1", "AttackUnarmed2", "AttackTwohandedDown",
            "AttackTwohandedWide", "AttackTwohandedJab", "WalkWarmode", "CastDirected", "CastArea", "AttackBow",
            "AttackCrossbow", "GetHit", "Die1", "Die2", "OnmountRideSlow", "OnmountRideFast", "OnmountStand",
            "OnmountAttack", "OnmountAttackBow", "OnmountAttackCrossbow", "OnmountSlapHorse", "Turn",
            "AttackUnarmedAndWalk", "EmoteBow", "EmoteSalute", "Fidget3"
        };

        // Frames per action in the client's own animations: human 400, horse 200, monsters 1 and 9.
        private static readonly int[] MonsterFrames = { 10, 1, 4, 4, 4, 4, 4, 5, 5, 5, 4, 5, 7, 7, 5, 3, 3, 5, 5, 10, 3, 7 };
        private static readonly int[] AnimalFrames = { 5, 5, 1, 5, 3, 5, 5, 5, 6, 5, 3, 6, 6 };
        private static readonly int[] PeopleFrames =
        {
            10, 10, 10, 10, 1, 5, 5, 1, 1, 7, 7, 7, 7, 7, 7, 10, 7, 7, 7, 7, 5, 6, 6, 5, 5, 1, 5, 5, 7, 5, 5, 7, 5, 5, 5
        };

        public static int UsualFrames(BodyKind kind, int action) => kind switch
        {
            BodyKind.Monster => MonsterFrames[action],
            BodyKind.Animal => AnimalFrames[action],
            _ => PeopleFrames[action]
        };

        public static string[] ActionsOf(BodyKind kind) => kind switch
        {
            BodyKind.Monster => MonsterActions,
            BodyKind.Animal => AnimalActions,
            _ => PeopleActions
        };

        // First anim.idx entry of a body in anim.mul, as the client computes it.
        public static int FirstIndexEntry(int body) =>
            body < 200 ? body * 110 : body < 400 ? 22000 + (body - 200) * 65 : 35000 + (body - 400) * 175;

        public static BodyKind KindOfBody(int body) =>
            body < 200 ? BodyKind.Monster : body < 400 ? BodyKind.Animal : BodyKind.Equipment;

        // ---- one (action, direction) block ------------------------------------

        public static byte[] EncodeBlock(IReadOnlyList<IndexedFrame> frames, ushort[] palette)
        {
            var ms = new MemoryStream();
            var w = new BinaryWriter(ms);

            for (int i = 0; i < PaletteSize; i++)
                w.Write(i < palette.Length ? palette[i] : (ushort)0);

            long dataStart = ms.Position;
            w.Write(frames.Count);
            long table = ms.Position;
            for (int i = 0; i < frames.Count; i++) w.Write(0);

            for (int f = 0; f < frames.Count; f++)
            {
                long here = ms.Position;
                ms.Position = table + 4 * f;
                w.Write((int)(here - dataStart));
                ms.Position = here;
                EncodeFrame(w, frames[f]);
            }

            w.Flush();
            return ms.ToArray();
        }

        private static void EncodeFrame(BinaryWriter w, IndexedFrame f)
        {
            w.Write((short)f.CenterX);
            w.Write((short)f.CenterY);
            w.Write((short)f.Width);
            w.Write((short)f.Height);

            for (int y = 0; y < f.Height; y++)
            {
                int x = 0;
                while (x < f.Width)
                {
                    if (f.Pixels[y * f.Width + x] < 0) { x++; continue; }

                    int start = x;
                    while (x < f.Width && x - start < 0xFFF && f.Pixels[y * f.Width + x] >= 0) x++;

                    int relX = start - f.CenterX;
                    int relY = y - f.CenterY - f.Height;
                    if (relX < -512 || relX > 511 || relY < -512 || relY > 511)
                        throw new InvalidOperationException($"Frame too far from its anchor ({relX},{relY}); UO allows -512..511. Lower pixelsPerUnit.");

                    uint header = (uint)(x - start) | ((uint)(relY & 0x3FF) << 12) | ((uint)(relX & 0x3FF) << 22);
                    w.Write(header);
                    for (int i = start; i < x; i++) w.Write((byte)f.Pixels[y * f.Width + i]);
                }
            }

            w.Write(EndOfFrame);
        }

        public static DecodedBlock DecodeBlock(byte[] data)
        {
            var r = new BinaryReader(new MemoryStream(data));
            var block = new DecodedBlock { Palette = new ushort[PaletteSize] };
            for (int i = 0; i < PaletteSize; i++) block.Palette[i] = r.ReadUInt16();

            long dataStart = r.BaseStream.Position;
            int count = r.ReadInt32();
            if (count < 0 || count > 1024) throw new InvalidDataException("Bad frame count " + count);
            var offsets = new uint[count];
            for (int i = 0; i < count; i++) offsets[i] = r.ReadUInt32();

            block.Frames = new IndexedFrame[count];
            for (int i = 0; i < count; i++)
            {
                r.BaseStream.Position = dataStart + offsets[i];
                var f = new IndexedFrame
                {
                    CenterX = r.ReadInt16(), CenterY = r.ReadInt16(), Width = r.ReadInt16(), Height = r.ReadInt16()
                };
                f.Pixels = new short[Math.Max(0, f.Width * f.Height)];
                Array.Fill(f.Pixels, (short)-1);
                block.Frames[i] = f;
                if (f.Width <= 0 || f.Height <= 0) continue;

                uint header;
                while ((header = r.ReadUInt32()) != EndOfFrame)
                {
                    int len = (int)(header & 0xFFF);
                    int y = (int)((header >> 12) & 0x3FF);
                    int x = (int)((header >> 22) & 0x3FF);
                    if (x >= 512) x -= 1024;
                    if (y >= 512) y -= 1024;
                    x += f.CenterX;
                    y += f.CenterY + f.Height;
                    for (int k = 0; k < len; k++)
                    {
                        byte index = r.ReadByte();
                        int p = (y * f.Width) + x + k;
                        if (p >= 0 && p < f.Pixels.Length) f.Pixels[p] = index;
                    }
                }
            }

            return block;
        }

        // ---- .vd --------------------------------------------------------------

        // blocks[action * 5 + direction], null when that slot is empty.
        public static void WriteVd(string path, BodyKind kind, byte[][] blocks)
        {
            if (blocks.Length != ActionsOf(kind).Length * Directions)
                throw new ArgumentException("Wrong number of blocks for " + kind);

            using var w = new BinaryWriter(File.Create(path));
            w.Write((short)6);
            w.Write((short)kind);
            int offset = 4 + 12 * blocks.Length;
            foreach (var b in blocks)
            {
                if (b == null) { w.Write(-1); w.Write(-1); w.Write(-1); continue; }
                w.Write(offset);
                w.Write(b.Length);
                w.Write(0);
                offset += b.Length;
            }
            foreach (var b in blocks)
                if (b != null) w.Write(b);
        }

        public static (BodyKind Kind, byte[][] Blocks) ReadVd(string path)
        {
            var data = File.ReadAllBytes(path);
            var r = new BinaryReader(new MemoryStream(data));
            if (r.ReadInt16() != 6) throw new InvalidDataException(path + " is not a .vd animation file");
            var kind = (BodyKind)r.ReadInt16();
            if (kind is < BodyKind.Monster or > BodyKind.Equipment)
                throw new InvalidDataException("Only monster, animal and equipment .vd files are supported");

            var blocks = new byte[ActionsOf(kind).Length * Directions][];
            for (int i = 0; i < blocks.Length; i++)
            {
                int offset = r.ReadInt32(), length = r.ReadInt32();
                r.ReadInt32();
                if (offset < 0 || length <= 0) continue;
                blocks[i] = data.AsSpan(offset, length).ToArray();
            }
            return (kind, blocks);
        }

        // ---- anim.mul / anim.idx ----------------------------------------------

        public static byte[][] ReadMulBody(string mulPath, string idxPath, int body)
        {
            var kind = KindOfBody(body);
            var blocks = new byte[ActionsOf(kind).Length * Directions][];
            using var idx = new BinaryReader(File.OpenRead(idxPath));
            using var mul = new BinaryReader(File.OpenRead(mulPath));
            long first = FirstIndexEntry(body) * 12L;

            for (int i = 0; i < blocks.Length; i++)
            {
                long at = first + i * 12L;
                if (at + 12 > idx.BaseStream.Length) break;
                idx.BaseStream.Position = at;
                int offset = idx.ReadInt32(), length = idx.ReadInt32();
                if (offset < 0 || length <= 0 || (long)offset + length > mul.BaseStream.Length) continue;
                mul.BaseStream.Position = offset;
                blocks[i] = mul.ReadBytes(length);
            }

            return blocks;
        }

        // Appends the blocks to anim.mul and points the body's index entries at them.
        // Works on the files given: the caller passes copies.
        public static void WriteMulBody(string mulPath, string idxPath, int body, byte[][] blocks)
        {
            using var idx = new FileStream(idxPath, FileMode.Open, FileAccess.ReadWrite);
            using var mul = new FileStream(mulPath, FileMode.Open, FileAccess.ReadWrite);
            var iw = new BinaryWriter(idx);
            long first = FirstIndexEntry(body) * 12L;

            // A short index is padded with empty entries up to the body.
            if (idx.Length < first)
            {
                idx.Position = idx.Length - idx.Length % 12;
                while (idx.Position < first) { iw.Write(-1); iw.Write(-1); iw.Write(-1); }
            }

            mul.Position = mul.Length;
            for (int i = 0; i < blocks.Length; i++)
            {
                idx.Position = first + i * 12L;
                var b = blocks[i];
                if (b == null) { iw.Write(-1); iw.Write(-1); iw.Write(-1); continue; }
                iw.Write(checked((int)mul.Position));
                iw.Write(b.Length);
                iw.Write(0);
                mul.Write(b);
            }
        }
    }

    // Pixels hold a palette index, or -1 where the frame is transparent.
    public sealed class IndexedFrame
    {
        public int CenterX, CenterY, Width, Height;
        public short[] Pixels;
    }

    public sealed class DecodedBlock
    {
        public ushort[] Palette;
        public IndexedFrame[] Frames;
    }
}
