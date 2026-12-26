"""Read the small, verified subset of world-specific SV2C schemas."""

from dataclasses import dataclass, replace
from pathlib import Path
import re
import struct
from uuid import UUID

from .container import Container, DependencyUnavailable, SaveFormatError, Section, read_container, u32


VOXEL_METRES = 0.5
ALTAR_LEVELS = {80: 1, 160: 2, 240: 3, 320: 4}
BASE_NAME = re.compile(r"base\d+")
ALTAR_ENTITY_MARKERS = {21: (b"\x40\x80", b"\x60\x80"), 24: (b"\x00\x20",)}


def claims_overlap(minimum, maximum, other_minimum, other_maximum) -> bool:
    """Strict positive-volume AABB intersection; face contact is allowed."""
    return all(a0 < b1 and b0 < a1 for a0, a1, b0, b1 in
               zip(minimum, maximum, other_minimum, other_maximum))


@dataclass(frozen=True)
class Altar:
    section: Section
    identity: UUID
    minimum_voxels: tuple[int, int, int]
    maximum_voxels: tuple[int, int, int]
    display_name: str | None = None

    @property
    def dimensions_voxels(self) -> tuple[int, int, int]:
        return tuple(b - a for a, b in zip(self.minimum_voxels, self.maximum_voxels))

    @property
    def dimensions_metres(self) -> tuple[float, float, float]:
        return tuple(v * VOXEL_METRES for v in self.dimensions_voxels)

    @property
    def centre_metres(self) -> tuple[float, float, float]:
        return tuple((a + b) * VOXEL_METRES / 2 for a, b in
                     zip(self.minimum_voxels, self.maximum_voxels))

    @property
    def level(self) -> int | None:
        width, height, depth = self.dimensions_voxels
        return ALTAR_LEVELS.get(width) if width == height == depth else None

    def overlaps(self, other: "Altar") -> bool:
        return claims_overlap(self.minimum_voxels, self.maximum_voxels,
                              other.minimum_voxels, other.maximum_voxels)


@dataclass(frozen=True)
class World:
    container: Container
    name: str
    altars: tuple[Altar, ...]


def parse_altar(section: Section) -> Altar:
    if (section.compressed or section.type_id != 2 or
            section.schema_version != 2 or section.size < 0x36):
        raise SaveFormatError(f"Unsupported altar layout in {section.name}")
    identity = UUID(bytes_le=section.data[0x0E:0x1E])
    values = struct.unpack_from("<IiIIiI", section.data, 0x1E)
    minimum, maximum = values[:3], values[3:]
    if any(a >= b for a, b in zip(minimum, maximum)):
        raise SaveFormatError(f"Invalid altar bounds in {section.name}")
    return Altar(section, identity, minimum, maximum)


def read_custom_strings(section: Section) -> dict[int, str]:
    data = section.payload()
    count_offset = 4 if section.schema_version == 1 else 0
    offset = count_offset + 4
    if len(data) < offset or any(data[:count_offset]):
        raise SaveFormatError("Unsupported custom_strings header")
    count = u32(data, count_offset)
    if count > (len(data) - offset) // 12:
        raise SaveFormatError("Invalid custom_strings count")
    names = {}
    for _ in range(count):
        if len(data) - offset < 12:
            raise SaveFormatError("Truncated custom_strings entry")
        key, size = struct.unpack_from("<QI", data, offset)
        offset += 12
        if size > len(data) - offset or key in names:
            raise SaveFormatError("Invalid custom_strings entry")
        try:
            names[key] = data[offset:offset + size].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SaveFormatError("Invalid custom_strings UTF-8") from exc
        offset += size
    if offset != len(data):
        raise SaveFormatError("Unexpected bytes after custom_strings entries")
    return names


def _named_altars(container: Container, altars: tuple[Altar, ...]) -> tuple[Altar, ...]:
    strings = container.find("custom_strings")
    entities = container.find("entity_chunk00")
    if (not altars or strings is None or strings.type_id != 4 or
            strings.schema_version not in (1, 2) or entities is None or
            entities.type_id != 0x103 or entities.schema_version not in ALTAR_ENTITY_MARKERS):
        return altars
    try:
        names = read_custom_strings(strings)
        if not names:
            return altars
        data = entities.payload()
    except (DependencyUnavailable, SaveFormatError):
        return altars
    if len(data) < 2:
        return altars
    palette_end = 2 + 16 * struct.unpack_from("<H", data)[0]
    markers = ALTAR_ENTITY_MARKERS[entities.schema_version]
    resolved = []
    for altar in altars:
        display_name = None
        guid = altar.identity.bytes_le
        # Observed altar records hold the level and the custom string key after the GUID.
        offset = data.find(guid, palette_end + 2)
        if (offset >= 0 and offset + 25 <= len(data) and
                data[offset - 2:offset] in markers and data[offset + 16] == altar.level and
                data.find(guid, offset + len(guid)) == -1):
            key = struct.unpack_from("<Q", data, offset + 17)[0]
            name = names.get(key) if key else None
            if name and name.isprintable():
                display_name = name
        resolved.append(replace(altar, display_name=display_name))
    return tuple(resolved)


def parse_world(container: Container) -> World:
    meta = container.require("world_metadata")
    if (meta.compressed or meta.type_id != 0x0B or
            meta.schema_version not in (2, 3) or meta.size < 0x4B):
        raise SaveFormatError("Unsupported world_metadata layout")
    length = u32(meta.data, 0x47)
    if 0x4B + length > meta.size:
        raise SaveFormatError("Invalid world name length")
    try:
        name = meta.data[0x4B:0x4B + length].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SaveFormatError("World name is not valid UTF-8") from exc
    altars = tuple(parse_altar(s) for s in container.sections if BASE_NAME.fullmatch(s.name))
    if len({a.identity for a in altars}) != len(altars):
        raise SaveFormatError("Duplicate altar GUIDs")
    return World(container, name, _named_altars(container, altars))


def read_world(path: Path | str) -> World:
    return parse_world(read_container(path))


def is_older_world_format(world: World) -> bool:
    metadata = world.container.require("world_metadata")
    entities = world.container.find("entity_chunk00")
    return (metadata.schema_version == 2 and entities is not None and
            (entities.type_id, entities.schema_version) == (0x103, 21))
