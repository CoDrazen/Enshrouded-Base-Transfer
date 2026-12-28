"""Find supported, clear space for the quest storage added during import."""

from functools import lru_cache
from itertools import product
from math import floor
import struct
from uuid import UUID

from .entities import PLACED_MARKER, SECTOR_SIZE_VOXELS, _position
from .voxel_package import CHUNK_EDGE, VOXEL_HEADER, VoxelPackage, _voxel_chunks


SUBBLOCK_EDGE = 8
CELL_COUNT = SUBBLOCK_EDGE ** 3
AIR_MATERIAL = UUID("d0122ac2-e754-6d46-a4f6-8ef1e3844253").bytes_le
SEARCH_RADIUS = 24  # voxels, or 12 m
SEARCH_HEIGHT = 8
CHEST_SPACING = 4


def _mixed_fills(encoded: bytes) -> bytes | None:
    # The save sub-block has two trailing bytes after the voxel bitstream.
    # The material and fill run encoding is described in Kiln's terrain format notes.
    # https://github.com/frostdev-ops/kiln/blob/main/docs/re/build.md#tile-envelope-and-decoder-static-data
    stream = int.from_bytes(encoded, "little")
    bit = 0
    tail = len(encoded)

    def next_bit():
        nonlocal bit
        if bit >= tail * 8:
            raise ValueError
        value = (stream >> bit) & 1
        bit += 1
        return value

    def literal():
        nonlocal tail
        tail -= 1
        if bit > tail * 8:
            raise ValueError
        return encoded[tail]

    def run_length(remaining):
        count = 1
        while next_bit():
            count = 2 * count + next_bit()
            if count > remaining:
                raise ValueError
        return count

    try:
        materials = bytearray()
        previous = older = 0
        while len(materials) < CELL_COUNT:
            material = literal() if next_bit() else older
            materials.extend(bytes((material,)) * run_length(CELL_COUNT - len(materials)))
            older, previous = previous, material

        fills = bytearray()
        building_fill = 0
        while len(fills) < CELL_COUNT:
            material = materials[len(fills)]
            explicit = next_bit()
            if explicit:
                fill = literal()
                if material >= 128:
                    building_fill = fill
            else:
                fill = building_fill if material >= 128 else 255 if material else 0
            count = (1 if explicit and material < 128 and 0 < fill < 255
                     else run_length(CELL_COUNT - len(fills)))
            fills.extend(bytes((fill,)) * count)
        if (bit + 7) // 8 == tail:
            # A saved building block can use zero as its default shape value.
            # Treat the full-block shape as solid for both support and clearance.
            return bytes(255 if material >= 128 and fill == 0 else fill
                         for material, fill in zip(materials, fills))
    except ValueError:
        pass
    return None


def _placement_fills(voxels: VoxelPackage, lower: tuple, upper: tuple):
    raw = voxels.voxels
    palette = raw[len(VOXEL_HEADER):len(VOXEL_HEADER) + 255 * 16]
    chunks = {origin: offsets for origin, _, offsets in _voxel_chunks(raw)
              if all(lo < block + CHUNK_EDGE and block < hi for lo, hi, block in zip(lower, upper, origin))}

    @lru_cache(maxsize=None)
    def subblock(x, y, z):
        origin = tuple(value // CHUNK_EDGE * CHUNK_EDGE for value in (x, y, z))
        offsets = chunks.get(origin)
        if offsets is None:
            return None
        sx, sy, sz = ((value - start) // SUBBLOCK_EDGE for value, start in zip((x, y, z), origin))
        offset = offsets[sx + sy * 4 + sz * 16]
        tag = raw[offset]
        if tag >= 0xc0:
            size = ((tag & 0x3f) << 8) | raw[offset + 1]
            return _mixed_fills(raw[offset + 2:offset + size])
        if tag:
            material = palette[(tag - 1) * 16:tag * 16]
            if any(material):
                return 0 if material == AIR_MATERIAL else 255
        return None

    def fill(x, y, z):
        values = subblock(x // 8 * 8, y // 8 * 8, z // 8 * 8)
        if isinstance(values, bytes):
            return values[x % 8 + y % 8 * 8 + z % 8 * 64]
        return values

    return fill


def find_chest_positions(voxels: VoxelPackage, record: bytes, placements: tuple,
                         count: int) -> tuple[tuple[int, int, int], ...]:
    altar = _position(record[:3], record[7:15])
    limits = (SEARCH_RADIUS + CHEST_SPACING + 3, SEARCH_HEIGHT + 5, SEARCH_RADIUS + 3)
    centre = tuple(map(floor, altar))
    lower = tuple(max(lo, value - limit) for lo, value, limit in zip(voxels.minimum, centre, limits))
    upper = tuple(min(hi, value + limit + 1) for hi, value, limit in zip(voxels.maximum, centre, limits))
    fill = _placement_fills(voxels, lower, upper)
    props = [point for sector in placements for obj in sector.objects
             if (point := _position(sector.origin, obj.transform)) and
             all(lo - 5 < value < hi + 5 for lo, hi, value in zip(lower, upper, point))]

    @lru_cache(maxsize=None)
    def clear(x, y, z):
        # Space for the chest, its lid and a player standing in front of it.
        if not all(lo <= before and after < hi for lo, hi, before, after in
                   zip(voxels.minimum, voxels.maximum, (x - 2, y - 1, z - 3), (x + 1, y + 3, z + 2))):
            return False
        if (x - altar[0]) ** 2 + (z - altar[2]) ** 2 < 36 or any(
                abs(x - px) < 4 and -3 < y - py < 5 and abs(z - pz) < 5 for px, py, pz in props):
            return False
        return (all(fill(a, y - 1, b) == 255 for a, b in product(range(x - 1, x + 1), range(z - 1, z + 1)))
                and all(fill(a, h, b) == 0 for a, h, b in
                        product(range(x - 2, x + 2), range(y, y + 4), range(z - 3, z + 3))))

    candidates = product(range(centre[0] - SEARCH_RADIUS, centre[0] + SEARCH_RADIUS + 1),
                         range(centre[1] - SEARCH_HEIGHT, centre[1] + SEARCH_HEIGHT + 1),
                         range(centre[2] - SEARCH_RADIUS, centre[2] + SEARCH_RADIUS + 1))

    def distance(point):
        return sum(weight * (value - origin) ** 2 for weight, value, origin in zip((1, 4, 1), point, altar))

    for x, y, z in sorted(candidates, key=distance):
        if (x - altar[0]) ** 2 + (z - altar[2]) ** 2 > SEARCH_RADIUS ** 2 or not clear(x, y, z):
            continue
        if count == 1:
            return ((x, y, z),)
        # An identity rotation puts both chests in the same orientation along this row.
        side = (x + CHEST_SPACING, y, z)
        if (side[0] - altar[0]) ** 2 + (z - altar[2]) ** 2 <= SEARCH_RADIUS ** 2 and clear(*side):
            return ((x, y, z), side)
    return ()


def chest_transform(position: tuple[int, int, int]) -> tuple[bytes, bytes]:
    x, y, z = (value % SECTOR_SIZE_VOXELS for value in position)
    origin = bytes((value // SECTOR_SIZE_VOXELS) & 0xff for value in position)
    transform = (x * 8192).to_bytes(3, "little") + (y * 1024).to_bytes(3, "little")
    transform += struct.pack("<HI", z * 128, 0xc0000000) + PLACED_MARKER
    return origin, transform
