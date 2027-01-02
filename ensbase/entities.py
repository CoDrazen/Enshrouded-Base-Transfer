"""Read and splice the verified SV2C schema 24 entity records."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import product
from math import cos, isfinite, radians, sqrt
import struct
from uuid import UUID

from .container import SaveFormatError, u32
from .world import Altar, World


ALTAR_RECORD_SIZE = 46
ALTAR_SECTOR_HEADER_SIZE = 7
ALTAR_GROUP = bytes.fromhex("0e cf 61 94 c0")
GROUP_TAGS = tuple(bytes.fromhex(tag) for tag in (
    "7d6b8b34", "18473db2", "adef0770", "30c9f486", "2b21dfb0", "67b265b2",
    "c440638f", "91d9f3d9", "e9c572de", "e8562fd9", "b05635d6", "3268c58d", "18a91d40",
))
PLACED_MARKER = b"\x00\x20"
SECTOR_SIZE_VOXELS = 256
ANIMAL_GROUP = bytes.fromhex("7d6b8b34")
CHEST_GROUP = bytes.fromhex("18473db2")
STATION_GROUP = bytes.fromhex("adef0770")
NPC_GROUPS = frozenset(bytes.fromhex(tag) for tag in ("30c9f486", "2b21dfb0"))
FIXTURE_GROUP = bytes.fromhex("67b265b2")
SIGN_GROUP = bytes.fromhex("c440638f")
DOOR_GROUP = bytes.fromhex("91d9f3d9")
SOUND_PLAYER_TEMPLATE = UUID("791893c9-43ec-4ea3-a42f-9b80da3015e2").bytes_le
TELEPORT_GROUP = bytes.fromhex("e9c572de")
WATER_GROUP = bytes.fromhex("b05635d6")
CROP_GROUP = bytes.fromhex("3268c58d")
FURNITURE_GROUP = bytes.fromhex("18a91d40")
TELEPORT_TEMPLATES = {
    UUID("2c29696f-1637-4d59-b817-904f512d13b6").bytes_le: "Teleport platform",
    UUID("354e2b06-9d3c-4bb2-8436-85fda042ae70").bytes_le: "Tower teleport platform",
}
TELEPORT_STATE = struct.Struct("<IIB")
WATER_DISPENSER_TEMPLATES = frozenset(UUID(guid).bytes_le for guid in (
    "a832d0df-2706-4560-834a-a1bdf0908a4e",  # Stone
    "7f5fa716-fc26-451d-bf11-e90076a8981f",  # Metal
    "88ec1256-aa99-46e9-a674-0963197def9d",  # Ancient metal
))
# ItemInfo in build 27410843: IsAnimal and releasable fish with a placed template.
LIVESTOCK_TEMPLATES = frozenset(UUID(guid).bytes_le for guid in (
    "3f5fe59f-7f28-44ec-80e1-d946f6028d7d", "4d81f8c5-a230-406c-8bb1-df9f6e66cf2d",
    "7a5757d8-2bc0-403e-a556-92f6c39c50f7", "072eed62-d51e-4fb6-a899-589aed709f84",
    "f105a553-de24-444b-b7e7-0abe250e0b2a", "8e24c10f-2d19-4ed6-9875-68f87fa91580",
    "fc546ff6-6117-46d6-b3c2-fdf97c47b7a0", "042266d3-e887-4ff4-9d22-dc9338aa76be",
    "e8b4ebb2-3dec-4a2a-b6ed-d6116cd53918", "00f7db58-0fc4-4d66-80ce-63c06dfc2bc8",
    "4d0980c5-a753-4138-a226-f93057ed0bf6", "28208b50-9d66-440a-86cd-5afe77498ad2",
    "03f8de4b-5707-4f7c-85b2-708537dce397", "39128716-8fed-4286-938f-bd2c557e4f4d",
    "b05263e4-92b9-45ed-b1c5-84023210803e", "80b1dcc5-2314-48d8-af1e-16c6d8453a49",
    "18442037-bc55-42a4-b517-8623f725d750", "34adc097-bb28-415c-9c20-d20782528667",
))
PET_TEMPLATES = frozenset(UUID(guid).bytes_le for guid in (
    "9b6a3a65-f16a-4afc-8172-981f12fc064e", "1113f561-247e-4af6-9b5e-2477e3e51c87",
    "888fc224-a632-4c53-ac15-75a3bb4b2d3a", "c0a63232-1bbc-4951-aa0d-2bbb62b1625b",
    "563011d3-9392-4b84-a0a4-b628fef33897", "2314bc51-5c33-43be-96eb-59e404758b4b",
    "01dd7e25-a317-494c-9d7b-0a90194b241c",
))
FISH_TEMPLATES = frozenset(UUID(guid).bytes_le for guid in (
    "0c5a5d9c-f2d1-4999-940f-7bde54977669", "7c77512c-e3d2-4fc2-b9d4-04b91d5681ff",
    "d314ccaa-9854-46de-b5ef-2579ee5c9f36", "bb0ed061-7081-4e2a-b42f-c39a64683c92",
    "8ed3bc46-34cc-4bcc-99d5-b2a1ae37a754", "7cba914e-756f-471f-804d-9c5b75e72250",
    "a64d8160-f19c-4854-a2f2-2c927dec978a", "e812b11a-2f07-4bc2-bca5-3d0be9c6240a",
    "d4e9c972-631f-41b1-804a-e843e5579d02", "2b60bf77-fae6-48b4-b529-4ab23b09c5e5",
    "751cfca1-bf62-414b-a394-4fabde082de6", "c8ef7628-b6e5-49d7-b2a7-ce2d1eedb42c",
    "7562c708-7b93-400a-a77c-6316f6c86e67", "9866d808-d62b-4727-9f14-7d8b525095d5",
    "e73ce171-9313-47c1-ab65-70e770b2ec59",
))
LIVING_ANIMAL_TEMPLATES = LIVESTOCK_TEMPLATES | PET_TEMPLATES | FISH_TEMPLATES
PORTABLE_ANIMAL_TEMPLATES = LIVESTOCK_TEMPLATES | FISH_TEMPLATES
CHEST_STATE = bytes.fromhex("01 1a 41 d6 01 09")
CHEST_STACK = struct.Struct("<BIHB")
STORAGE_INVENTORY_OFFSETS = {1: 6, 3: 6, 0x09: 14, 0x0B: 14, 0x11: 7, 0x19: 15, 0x1D: 16}
STORAGE_NAME_OFFSETS = {0x09: 5, 0x0B: 5, 0x19: 5, 0x1D: 6}
# Armor displayed on mannequins can include a four-byte field under flag 0x08.
ITEM_FIELDS = ((0x01, 1), (0x02, 8), (0x04, 8), (0x08, 4), (0x10, 2), (0x20, 5))
ITEM_FIELD_MASK = sum(flag for flag, _ in ITEM_FIELDS)
STATION_IDLE_CLOCK = bytes(6) + b"\xff\xff"
STATION_IDLE_SUFFIX = bytes(10) + b"\x02\0"
STATION_INVENTORY_OFFSET = 36

PLACED_GROUP_NAMES = {
    ANIMAL_GROUP: "Livestock and released fish",
    CHEST_GROUP: "Storage",
    STATION_GROUP: "Crafting stations",
    FIXTURE_GROUP: "Fixtures",
    SIGN_GROUP: "Signs",
    DOOR_GROUP: "Doors",
    TELEPORT_GROUP: "Teleport platforms",
    WATER_GROUP: "Water fixtures",
    CROP_GROUP: "Planted crops",
    FURNITURE_GROUP: "Furniture and decorations",
}

# Version 1 packages implied one template per group. New packages store each
# object's own template GUID so mixed sectors can be transferred.
LEGACY_TEMPLATES = {
    CHEST_GROUP: (UUID("bc834cbd-58f1-494a-97fb-0dc0248eb738").bytes_le, "Enormous Magic Chest", 7),
    DOOR_GROUP: (UUID("93bdc25a-acb9-4dc4-9b8a-e44dd60161b7").bytes_le, "Secret Polished Granite Door", 12),
    WATER_GROUP: (UUID("a832d0df-2706-4560-834a-a1bdf0908a4e").bytes_le, "Stone Water Dispenser", 11),
    FURNITURE_GROUP: (UUID("9b1b68dd-1d4f-408d-aaf8-5bb82badd7d5").bytes_le, "Wooden Bed", 5),
}
OBJECT_NAMES = {template: name for template, name, _ in LEGACY_TEMPLATES.values()}
OBJECT_NAMES.update(TELEPORT_TEMPLATES)
OBJECT_NAMES.update({UUID(guid).bytes_le: name for guid, name in (
    ("3a0a6606-6096-464c-b2ac-1d81449bd360", "Loom"),
    ("5f538bd2-6ab1-4289-b087-a395f5a8aceb", "Tanning Station"),
    ("a937ae9e-3442-4ece-a854-0ebd3c1cf055", "Hand Spindle"),
)})


@dataclass(frozen=True)
class EntityGroup:
    tag: bytes
    sector_count: int
    body: bytes


@dataclass(frozen=True)
class EntityTable:
    palette: tuple[bytes, ...]
    altars: tuple[bytes, ...]
    groups: tuple[EntityGroup, ...]


@dataclass(frozen=True)
class PlacedObject:
    template: bytes
    transform: bytes
    state: bytes


@dataclass(frozen=True)
class PlacedSector:
    group: bytes
    origin: bytes
    objects: tuple[PlacedObject, ...]


def claim_sectors(altar: Altar) -> tuple[bytes, ...]:
    axes = [range(lo // SECTOR_SIZE_VOXELS, (hi - 1) // SECTOR_SIZE_VOXELS + 1)
            for lo, hi in zip(altar.minimum_voxels, altar.maximum_voxels)]
    return tuple(bytes((x, y & 0xff, z)) for x, y, z in product(*axes))


def _position(origin: bytes, transform: bytes) -> tuple[float, float, float]:
    x = (int.from_bytes(transform[:3], "little") & 0x1FFFFF) / 8192
    y = (int.from_bytes(transform[3:6], "little") & 0x3FFFF) / 1024
    z = (int.from_bytes(transform[6:8], "little") & 0x7FFF) / 128
    cell_x, cell_y, cell_z = struct.unpack("<BbB", origin)
    return tuple(cell * SECTOR_SIZE_VOXELS + local for cell, local in zip((cell_x, cell_y, cell_z), (x, y, z)))


def validate_altar_record(record: bytes, altar: Altar) -> None:
    if (len(record) != ALTAR_RECORD_SIZE or record[3:7] != b"\x01\0\0\0" or
            record[19:21] != PLACED_MARKER or record[21:37] != altar.identity.bytes_le or
            record[37] != altar.level):
        raise SaveFormatError("Unsupported Flame Altar entity record")
    position = _position(record[:3], record[7:15])
    if any(abs(point - (lo + hi) / 2) > 1 for point, lo, hi in
           zip(position, altar.minimum_voxels, altar.maximum_voxels)):
        raise SaveFormatError("Flame Altar entity position disagrees with its claim")


def read_entities(world: World) -> EntityTable:
    if any(s.name.startswith("entity_chunk") and s.name != "entity_chunk00"
           for s in world.container.sections):
        raise SaveFormatError("Transfers with multiple entity chunks are unsupported")
    section = world.container.require("entity_chunk00")
    if (section.type_id, section.schema_version) != (0x103, 24):
        raise SaveFormatError("Transfer requires entity_chunk00 schema 24")
    data = section.payload()
    if len(data) < 2:
        raise SaveFormatError("Truncated entity palette")
    palette_size = struct.unpack_from("<H", data)[0]
    start = 2 + 16 * palette_size
    palette = tuple(data[i:i + 16] for i in range(2, min(start, len(data)), 16))
    if data[start:start + 5] != ALTAR_GROUP or len(data) < start + 7:
        raise SaveFormatError("Unrecognized altar entity group")
    sector_count = struct.unpack_from("<H", data, start + 5)[0]
    end = start + 7
    record_size = ALTAR_RECORD_SIZE - ALTAR_SECTOR_HEADER_SIZE
    records = []
    seen_sectors = set()
    for _ in range(sector_count):
        if end + ALTAR_SECTOR_HEADER_SIZE > len(data):
            raise SaveFormatError("Truncated altar entity sector")
        origin = data[end:end + 3]
        count = u32(data, end + 3)
        if origin in seen_sectors or not 0 < count <= len(world.altars) - len(records):
            raise SaveFormatError("Invalid altar entity sector")
        seen_sectors.add(origin)
        end += ALTAR_SECTOR_HEADER_SIZE
        for _ in range(count):
            if end + record_size > len(data):
                raise SaveFormatError("Truncated altar entity record")
            records.append(origin + b"\x01\0\0\0" + data[end:end + record_size])
            end += record_size
    if len(records) != len(world.altars):
        raise SaveFormatError("Altar entity count disagrees with the save directory")
    by_guid = {record[21:37]: record for record in records}
    if set(by_guid) != {altar.identity.bytes_le for altar in world.altars}:
        raise SaveFormatError("Altar entities and claim sections disagree")
    for altar in world.altars:
        validate_altar_record(by_guid[altar.identity.bytes_le], altar)

    altar_end = end
    starts = []
    for tag in GROUP_TAGS:
        offset = data.find(tag, end)
        if offset < end or data.find(tag, offset + len(tag)) != -1:
            raise SaveFormatError(f"Missing or ambiguous entity group {tag.hex()}")
        starts.append(offset)
        end = offset + 6
    if starts[0] != altar_end:
        raise SaveFormatError("Unexpected bytes after the altar entity records")
    groups = []
    for tag, offset, end in zip(GROUP_TAGS, starts, (*starts[1:], len(data))):
        if end < offset + 6:
            raise SaveFormatError("Truncated entity group header")
        sector_count = struct.unpack_from("<H", data, offset + 4)[0]
        body = data[offset + 6:end]
        if (sector_count == 0) != (not body) or sector_count > len(body) // 7:
            raise SaveFormatError("Invalid entity group sector count")
        groups.append(EntityGroup(tag, sector_count, body))
    return EntityTable(palette, tuple(records), tuple(groups))


def _sector_headers(data: bytes, sectors: tuple[bytes, ...]) -> list[tuple[int, int]]:
    candidates = []
    for sector in sectors:
        offset = data.find(sector)
        while offset != -1 and offset + 7 <= len(data):
            count = u32(data, offset + 3)
            if 0 < count <= (len(data) - offset - 7) // 16:
                candidates.append((offset, count))
            offset = data.find(sector, offset + 1)
    return sorted(candidates)


def _read_inventory(data: memoryview, offset: int, error: str, *,
                    capacity: int = 256) -> tuple[int, list[bytes]]:
    if offset >= len(data) or data[offset] > capacity:
        raise SaveFormatError(error)
    count = data[offset]
    offset += 1
    stack_records = []
    slots = set()
    for _ in range(count):
        end = offset + CHEST_STACK.size
        if end > len(data):
            raise SaveFormatError(error)
        slot, item, _, flags = CHEST_STACK.unpack_from(data, offset)
        if slot >= capacity or slot in slots or not item or flags & ~ITEM_FIELD_MASK:
            raise SaveFormatError(error)
        end += sum(length for flag, length in ITEM_FIELDS if flags & flag)
        if end > len(data):
            raise SaveFormatError(error)
        slots.add(slot)
        stack_records.append(bytes(data[offset:end]))
        offset = end
    return offset, stack_records


def _read_station_state(data: memoryview, error: str, *, include_contents: bool = False) -> tuple[int, bytes]:
    if not data or data[0] not in (0, 1):
        raise SaveFormatError(error)
    # Some stations omit the optional four-byte item ID.
    header_size = 1 + 4 * data[0]
    if len(data) < station_inventory_offset(data) + 1 or data[header_size] > 1:
        raise SaveFormatError(error)
    first_list = header_size + 6 + 8 * data[header_size]
    second_list = first_list + 5 + 5 * data[first_list]
    if second_list >= len(data):
        raise SaveFormatError(error)
    inventory_marker = second_list + 19 + 5 * data[second_list]
    if inventory_marker >= len(data) or data[inventory_marker] != 2:
        raise SaveFormatError(error)
    size, _ = _read_inventory(data, inventory_marker + 1, error)
    # Reset the crafting state while retaining any explicitly selected inventory.
    idle_state = bytes(data[:header_size]) + bytes(12) + STATION_IDLE_CLOCK + STATION_IDLE_SUFFIX
    if include_contents:
        return size, idle_state[:-1] + bytes(data[inventory_marker + 1:size])
    return size, idle_state


def _read_object_state(group: bytes, data: memoryview, *, template: bytes | None = None,
                       include_contents: bool = False, placed_by_player: bool = True) -> tuple[int, bytes]:
    error = f"Unrecognized {PLACED_GROUP_NAMES[group].lower()} state in the save."
    if not data:
        raise SaveFormatError(error)

    if group == CHEST_GROUP:
        # These empty states omit the normal storage inventory header.
        if data[:4] in (b"\x04\x02\x01\x00", b"\x06\x03\x01\x00"):
            return 4, bytes(data[:4])
        if data[:2] in (b"\x00\x01", b"\x02\x01"):
            size, _ = _read_inventory(data, 2, error)
            return size, bytes(data[:size]) if include_contents or not placed_by_player else bytes(data[:2]) + b"\0"
        if data[:3] == b"\0\0\0":
            return 3, bytes(data[:3])
        # Optional chest fields, including its name key, precede the row count.
        inventory = STORAGE_INVENTORY_OFFSETS.get(data[0])
        if inventory is not None and len(data) > inventory and any(data[1:5]) and data[inventory - 1]:
            size, _ = _read_inventory(data, inventory, error, capacity=data[inventory - 1] * 8)
            return size, bytes(data[:size]) if include_contents else bytes(data[:inventory]) + b"\0"
        raise SaveFormatError(error)

    if group == STATION_GROUP:
        return _read_station_state(data, error, include_contents=include_contents)

    if group == FIXTURE_GROUP:
        size = {0: 1, 1: 9, 2: 2}.get(data[0], 0)
    elif group == SIGN_GROUP:
        # An untouched sign can omit the item ID and have an empty text key.
        if data[:9] == bytes(9):
            size = 9
        else:
            size = 13 if data[0] == 1 and any(data[1:5]) else 0
    elif group == DOOR_GROUP and len(data) >= 3:
        size = {0: 3, 1: 7, 3: 12}.get(data[1], 0)
        if data[0] == 0 and data[2] == 1:
            size = {3: 17, 0x0b: 25}.get(data[1], size)
        elif data[:3] == b"\x01\x0b\x01" and template == SOUND_PLAYER_TEMPLATE:
            size = 25
        if data[0] in (0, 1) and data[2] == 2:
            size = {3: 16, 0x0b: 24}.get(data[1], size)
        if not size and data[2] == 0:
            size = {
                b"\x00\x02": 8, b"\x01\x02": 8, b"\x01\x04": 14, b"\x00\x0b": 20, b"\x01\x0b": 20,
                b"\x00\x12": 9, b"\x01\x12": 9, b"\x00\x13": 13, b"\x01\x13": 13, b"\x00\x21": 11,
                b"\x00\x40": 12, b"\x01\x40": 12, b"\x01\x41": 16,
                b"\x00\x83": 25, b"\x00\x8b": 33, b"\x01\x8b": 33,
            }.get(bytes(data[:2]), 0)
            # Sparkworks trigger zones can include an extra eight-byte field.
            if data[0] in (0, 1) and data[1] in (0x43, 0x4b):
                flag = 12 if data[1] == 0x43 else 20
                if len(data) > flag and data[flag] in (0, 1):
                    size = flag + 9 + 8 * data[flag]
    elif group == TELEPORT_GROUP and template in TELEPORT_TEMPLATES and len(data) >= TELEPORT_STATE.size:
        # Keep both endpoint IDs. A platform can point to an endpoint outside the claim.
        source, target, flag = TELEPORT_STATE.unpack_from(data)
        size = TELEPORT_STATE.size if source and target and flag == 0 else 0
    elif group == WATER_GROUP:
        size = {0: 1, 1: 9, 2: 5, 3: 13, 0x16: 11, 0x1e: 19}.get(data[0], 0)
        if data[:2] == b"\x04\x01":
            size = 2
    elif group == CROP_GROUP and len(data) >= 15 and data[1] == 3:
        size = 15 if (1 <= data[0] <= 100 and data[6] == 0xff or
                      1 <= data[0] <= 7 and 1 <= data[6] <= 7 or
                      data[0] == data[6] == 100) else 0
    elif group == CROP_GROUP and len(data) >= 11 and data[1] == 2:
        size = 11 if 1 <= data[0] <= 7 and data[2] == 0xff else 0
    elif group == FURNITURE_GROUP:
        size = {0: 1, 1: 5, 8: 5, 9: 9, 0x11: 9, 0x19: 13}.get(data[0], 0)
        if data[:2] == b"\x02\x01":
            size = 12
        if data[0] == 3 and len(data) >= 6 and data[5] in (1, 2):
            size = 6 + 10 * data[5]
        if data[0] in (9, 0x11, 0x19) and len(data) >= size:
            # Keep the item ID and clear the bed's saved occupant data.
            return size, b"\x01" + bytes(data[1:5])
    else:
        size = 0
    if not 0 < size <= len(data):
        raise SaveFormatError(error)
    return size, bytes(data[:size])


def _inside_claim(altar: Altar, origin: bytes, transform: bytes) -> bool:
    return all(lo <= p < hi for lo, p, hi in
               zip(altar.minimum_voxels, _position(origin, transform), altar.maximum_voxels))


def _animal_state_size(template: bytes, data: memoryview) -> int:
    if template in FISH_TEMPLATES:
        sizes = {0: 2}
    elif template in PET_TEMPLATES:
        sizes = {4: 39}
    elif template in LIVESTOCK_TEMPLATES:
        sizes = {4: 39}
        if len(data) >= 4:
            # State 6 has an eight-byte optional field before the movement data.
            sizes[6] = {0: 41, 1: 49}.get(data[3], 0)
    else:
        sizes = {}
    size = sizes.get(data[1], 0) if len(data) >= 2 else 0
    if not 0 < size <= len(data):
        raise SaveFormatError("Unrecognized livestock or fish record in the save.")
    return size


def _portable_animal_state(template: bytes, state: bytes) -> bytes:
    size = _animal_state_size(template, memoryview(state))
    if size == 2:
        return state
    # A client save can include a nearby movement position and flags before
    # the three world-relative clocks. All four fields reset on transfer.
    x, y, z, flags = struct.unpack_from("<3fB", state, size - 37)
    known_flags = (0, 4, 12, 15)
    if size == 39:
        known_flags += (16, 28)
    elif size == 49:
        known_flags += (1, 28)
    if flags not in known_flags or not all(map(isfinite, (x, y, z))):
        raise SaveFormatError("A livestock record contains unverified world-specific data.")
    return state[:size - 37] + bytes(37)


def _read_placed_group(group: EntityGroup, palette: tuple[bytes, ...], *,
                       contents_in: Altar | None = None, include_world_owned: bool = False) -> list[PlacedSector]:
    data = group.body
    payload = memoryview(data)
    offset = 0
    origins = set()
    placed = []
    for _ in range(group.sector_count):
        if offset + 7 > len(data):
            raise SaveFormatError("Truncated placed-object sector.")
        origin = data[offset:offset + 3]
        count = u32(data, offset + 3)
        offset += 7
        if origin in origins or not 0 < count <= (len(data) - offset) // 17:
            raise SaveFormatError("Invalid or duplicate placed-object sector.")
        origins.add(origin)
        objects = []
        for _ in range(count):
            if offset + 17 > len(data):
                raise SaveFormatError("Truncated placed-object record.")
            transform = data[offset:offset + 14]
            index = struct.unpack_from("<H", data, offset + 14)[0]
            if index >= len(palette):
                raise SaveFormatError("Invalid placed-object template index.")
            placed_by_player = transform[-2:] == PLACED_MARKER
            template = palette[index]
            if group.tag == ANIMAL_GROUP:
                if not placed_by_player:
                    raise SaveFormatError("Unrecognized placement marker in the animal records.")
                state_size = _animal_state_size(template, payload[offset + 16:])
                objects.append(PlacedObject(template, transform, data[offset + 16:offset + 16 + state_size]))
                offset += 16 + state_size
                continue
            include_contents = (contents_in is not None and placed_by_player
                                and _inside_claim(contents_in, origin, transform))
            state_size, state = _read_object_state(
                group.tag, payload[offset + 16:], template=template, include_contents=include_contents,
                placed_by_player=placed_by_player,
            )
            offset += 16 + state_size
            if placed_by_player or include_world_owned:
                objects.append(PlacedObject(template, transform, state))
        if objects:
            placed.append(PlacedSector(group.tag, origin, tuple(objects)))
    if offset != len(data):
        raise SaveFormatError("Unrecognized data after the last placed-object sector.")
    return placed


def read_placed_objects(entities: EntityTable, altar: Altar, *,
                        include_chest_contents: bool = False,
                        include_animals: bool = False,
                        include_crops: bool = False,
                        include_workstation_contents: bool = False) -> tuple[PlacedSector, ...]:
    sectors = claim_sectors(altar)
    placed = []
    for group in entities.groups:
        if (group.tag in NPC_GROUPS or (group.tag == ANIMAL_GROUP and not include_animals)
                or (group.tag == CROP_GROUP and not include_crops)
                or not _sector_headers(group.body, sectors)):
            continue
        if group.tag not in PLACED_GROUP_NAMES:
            raise SaveFormatError(f"The build area contains an unrecognized object group ({group.tag.hex()}).")
        keep_contents = ((group.tag == CHEST_GROUP and include_chest_contents) or
                         (group.tag == STATION_GROUP and include_workstation_contents))
        for sector in _read_placed_group(group, entities.palette, contents_in=altar if keep_contents else None):
            if sector.origin not in sectors:
                continue
            objects = tuple(obj for obj in sector.objects if _inside_claim(altar, sector.origin, obj.transform))
            if group.tag == ANIMAL_GROUP:
                objects = tuple(PlacedObject(obj.template, obj.transform, _portable_animal_state(obj.template, obj.state))
                                for obj in objects if obj.template in PORTABLE_ANIMAL_TEMPLATES)
            else:
                objects = tuple(obj for obj in objects if obj.template not in LIVING_ANIMAL_TEMPLATES)
            if objects:
                placed.append(PlacedSector(sector.group, sector.origin, objects))
    return tuple(placed)


def count_water_dispensers(sectors: tuple[PlacedSector, ...] | list[PlacedSector]) -> int:
    return sum(obj.template in WATER_DISPENSER_TEMPLATES for sector in sectors for obj in sector.objects)


def count_world_water_dispensers(entities: EntityTable) -> int:
    group = next(group for group in entities.groups if group.tag == WATER_GROUP)
    return count_water_dispensers(_read_placed_group(group, entities.palette))


def count_world_animals(entities: EntityTable) -> int:
    group = next(group for group in entities.groups if group.tag == ANIMAL_GROUP)
    return sum(len(sector.objects) for sector in _read_placed_group(group, entities.palette))


def validate_placed_objects(sectors: tuple[PlacedSector, ...], altar: Altar, *,
                            include_chest_contents: bool = False, include_animals: bool = False,
                            include_workstation_contents: bool = False) -> None:
    seen = set()
    teleport_ids = set()
    for sector in sectors:
        if (sector.group not in PLACED_GROUP_NAMES or len(sector.origin) != 3 or not sector.objects
                or (sector.group, sector.origin) in seen):
            raise SaveFormatError("Invalid or duplicate placed-object sector")
        seen.add((sector.group, sector.origin))
        for obj in sector.objects:
            if (len(obj.template) != 16 or not any(obj.template) or
                    len(obj.transform) != 14 or obj.transform[12:] != PLACED_MARKER):
                raise SaveFormatError("Invalid placed-object template or transform.")
            if obj.template in WATER_DISPENSER_TEMPLATES and sector.group != WATER_GROUP:
                raise SaveFormatError("Invalid water dispenser object group.")
            if obj.template in TELEPORT_TEMPLATES and sector.group != TELEPORT_GROUP:
                raise SaveFormatError("Invalid teleport platform object group.")
            if sector.group == ANIMAL_GROUP:
                if not include_animals or obj.template not in PORTABLE_ANIMAL_TEMPLATES:
                    raise SaveFormatError("This package cannot transfer this animal.")
                size = _animal_state_size(obj.template, memoryview(obj.state))
                state = _portable_animal_state(obj.template, obj.state)
            else:
                if obj.template in LIVING_ANIMAL_TEMPLATES:
                    raise SaveFormatError("Animal template in a non-animal object group.")
                keep_contents = ((sector.group == CHEST_GROUP and include_chest_contents) or
                                 (sector.group == STATION_GROUP and include_workstation_contents))
                size, state = _read_object_state(sector.group, memoryview(obj.state), template=obj.template,
                                                 include_contents=keep_contents)
            if size != len(obj.state) or state != obj.state:
                raise SaveFormatError("Base package contains non-transferable object state.")
            if sector.group == TELEPORT_GROUP:
                endpoint = u32(state, 0)
                if endpoint in teleport_ids:
                    raise SaveFormatError("The base has duplicate teleport platform endpoint IDs.")
                teleport_ids.add(endpoint)
            if not _inside_claim(altar, sector.origin, obj.transform):
                raise SaveFormatError("Placed object is outside the exported claim")


def transplant_entities(destination: EntityTable, altar: Altar, record: bytes,
                        placements: tuple[PlacedSector, ...]) -> bytes:
    if any(existing[:3] == record[:3] for existing in destination.altars):
        raise SaveFormatError("Incoming altar shares an entity sector with a destination altar")
    sectors = claim_sectors(altar)
    palette = list(destination.palette)
    ordinals = {}
    for index, template in enumerate(palette):
        ordinals.setdefault(template, index)
    groups = []
    for group in destination.groups:
        if _sector_headers(group.body, sectors):
            raise SaveFormatError("Destination already has entity data in a sector intersecting the claim")
        additions = [sector for sector in placements if sector.group == group.tag]
        if group.tag == TELEPORT_GROUP and additions and group.sector_count:
            endpoint_ids = {u32(obj.state, 0) for sector in additions for obj in sector.objects}
            existing = _read_placed_group(group, destination.palette, include_world_owned=True)
            if any(u32(obj.state, 0) in endpoint_ids for sector in existing for obj in sector.objects):
                raise SaveFormatError("An incoming teleport platform endpoint ID already exists in the destination.")
        sector_count = group.sector_count + len(additions)
        if sector_count > 0xFFFF:
            raise SaveFormatError("Destination entity group has no free sector slots")
        data = bytearray(group.body)
        for sector in additions:
            data.extend(sector.origin + struct.pack("<I", len(sector.objects)))
            for obj in sector.objects:
                if obj.template not in ordinals:
                    if len(palette) == 0xFFFF:
                        raise SaveFormatError("Destination entity palette has no free entries")
                    ordinals[obj.template] = len(palette)
                    palette.append(obj.template)
                ordinal = struct.pack("<H", ordinals[obj.template])
                data.extend(obj.transform + ordinal + obj.state)
        groups.append(group.tag + struct.pack("<H", sector_count) + data)
    altar_sectors = defaultdict(list)
    for altar_record in (*destination.altars, record):
        altar_sectors[altar_record[:3]].append(altar_record[ALTAR_SECTOR_HEADER_SIZE:])
    altar_data = b"".join(origin + struct.pack("<I", len(records)) + b"".join(records)
                         for origin, records in altar_sectors.items())
    return (struct.pack("<H", len(palette)) + b"".join(palette) + ALTAR_GROUP +
            struct.pack("<H", len(altar_sectors)) + altar_data + b"".join(groups))


def object_positions(placements: tuple[PlacedSector, ...]) -> Counter:
    return Counter((sector.group, obj.template, _position(sector.origin, obj.transform))
                   for sector in placements for obj in sector.objects)


def teleport_platform_states(placements: tuple[PlacedSector, ...]) -> Counter:
    return Counter((obj.template, _position(sector.origin, obj.transform), obj.state)
                   for sector in placements if sector.group == TELEPORT_GROUP for obj in sector.objects)


def chest_inventories(placements: tuple[PlacedSector, ...]) -> Counter:
    return Counter((obj.template, _position(sector.origin, obj.transform),
                    tuple(sorted(storage_stacks(obj.state))))
                   for sector in placements if sector.group == CHEST_GROUP
                   for obj in sector.objects if storage_stack_count(obj.state))


def workstation_inventories(placements: tuple[PlacedSector, ...]) -> Counter:
    return Counter((obj.template, _position(sector.origin, obj.transform),
                    tuple(sorted(_read_inventory(memoryview(obj.state), offset,
                                                "Invalid workstation inventory.")[1])))
                   for sector in placements if sector.group == STATION_GROUP
                   for obj in sector.objects if obj.state[offset := station_inventory_offset(obj.state)])


def station_inventory_offset(state: bytes | memoryview) -> int:
    return STATION_INVENTORY_OFFSET - 4 * (state[0] == 0)


def storage_inventory_offset(state: bytes) -> int | None:
    if state[:2] in (b"\x00\x01", b"\x02\x01"):
        return 2
    return STORAGE_INVENTORY_OFFSETS.get(state[0]) if state else None


def storage_stack_count(state: bytes) -> int:
    offset = storage_inventory_offset(state)
    return state[offset] if offset is not None else 0


def storage_stacks(state: bytes) -> list[bytes]:
    offset = storage_inventory_offset(state)
    return [] if offset is None else _read_inventory(memoryview(state), offset, "Invalid storage inventory.")[1]


def sign_string_keys(placements: tuple[PlacedSector, ...]) -> set[int]:
    return {key for sector in placements if sector.group == SIGN_GROUP for obj in sector.objects
            if len(obj.state) == 13 and (key := int.from_bytes(obj.state[5:13], "little"))}


def object_string_keys(placements: tuple[PlacedSector, ...]) -> set[int]:
    storage_keys = {key for sector in placements if sector.group == CHEST_GROUP for obj in sector.objects
                    if (offset := STORAGE_NAME_OFFSETS.get(obj.state[0])) is not None
                    and (key := int.from_bytes(obj.state[offset:offset + 8], "little"))}
    return sign_string_keys(placements) | storage_keys


def _object_rotations(placements: tuple[PlacedSector, ...]) -> dict[tuple, Counter]:
    rotations = defaultdict(Counter)
    for sector in placements:
        for obj in sector.objects:
            key = sector.group, sector.origin, obj.template, obj.transform[:8]
            rotations[key][int.from_bytes(obj.transform[8:12], "little")] += 1
    return rotations


def _rotation_quaternion(packed: int) -> list[float]:
    # Three signed magnitudes, with the largest positive component reconstructed.
    components = []
    for shift in (20, 10, 0):
        value = (packed >> shift) & 0x3ff
        scale = -1 if value & 0x200 else 1
        components.append(scale * (value & 0x1ff) / (511 * sqrt(2)))
    remainder = max(0.0, 1 - sum(value * value for value in components))
    components.insert(packed >> 30, sqrt(remainder))
    return components


def object_rotations_match(expected: tuple[PlacedSector, ...], actual: tuple[PlacedSector, ...]) -> bool:
    before = _object_rotations(expected)
    after = _object_rotations(actual)
    if before.keys() != after.keys():
        return False
    # The game can select a different largest component on autosave.
    threshold = cos(radians(0.5) / 2)
    for key, rotations in before.items():
        removed = rotations - after[key]
        added = after[key] - rotations
        for rotation in removed.elements():
            old = _rotation_quaternion(rotation)
            match = next((new for new in added if abs(sum(
                a * b for a, b in zip(old, _rotation_quaternion(new)))) >= threshold), None)
            if match is None:
                return False
            added.subtract((match,))
            if not added[match]:
                del added[match]
        if added:
            return False
    return True
