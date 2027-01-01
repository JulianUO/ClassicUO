import struct

f = open(r'C:\Games\Ascension UO\tiledata.mul', 'rb')
land_size = 512 * (4 + 32 * 26)
f.seek(0, 2)
total_size = f.tell()
isOld = ((total_size - land_size) % 1188 == 0)
tsize = 37 if isOld else 41
gsize = 4 + 32 * tsize

for g in range(0x04A0, 0x0600):
    group = g // 32
    idx = g % 32
    offset = land_size + group * gsize + 4 + idx * tsize
    f.seek(offset)
    if isOld:
        flags, weight, layer, count, anim, hue, light, height = struct.unpack('<IBBH HHB B', f.read(17))
    else:
        flags, weight, layer, count, anim, hue, light, height = struct.unpack('<QBB I HHH B', f.read(21))
    name = f.read(20).split(b'\x00')[0].decode('ascii', errors='ignore').strip()
    is_anim = bool(flags & 0x400)
    is_wet = bool(flags & 0x80000)
    if is_wet or is_anim:
        print(f"0x{g:04X} ({g}): wet={is_wet} anim={is_anim} h={height} name='{name}'")

