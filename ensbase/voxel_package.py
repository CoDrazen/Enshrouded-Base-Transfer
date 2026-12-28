"""Packages of the verified voxel portion of an SV2C Flame Altar."""

from collections.abc import Collection
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import struct
from uuid import UUID
from zipfile import BadZipFile, ZipFile, ZIP_STORED

from .container import MAX_SAVE_SIZE, DependencyUnavailable, SaveFormatError, u32, write_new_file
from .placement_limits import ALTAR_LIMITS, check_altar_limit
from .world import ALTAR_LEVELS, VOXEL_METRES, Altar, World, claims_overlap


PACKAGE_FORMAT = "ensbase-voxels"
PACKAGE_VERSION = 1
MANIFEST_NAME = "manifest.json"
VOXEL_NAME = "voxels.bin"
MAX_MANIFEST_SIZE = 4096
VOXEL_LENGTH_OFFSET = 0x36
VOXEL_START = 0x3A
CHUNKS_START = 0x103B - VOXEL_START
VOXEL_HEADER = b"\x06" + bytes(16)
CHUNK_EDGE = 32
SUBBLOCK_COUNT = 64
STARTING_ALTAR_CAPACITY = ALTAR_LIMITS[1]
# In-game Flame progression required to reach each individual altar size.
FLAME_LEVEL_FOR_ALTAR = {1: 1, 2: 1, 3: 2, 4: 3}
# GameKnowledgeQueryTriggerResource and GameKnowledgeQueryResourceDb, build 27410843.
ALTAR_KNOWLEDGE_BUILD = 27410843
ALTAR_KNOWLEDGE_TRIGGERS = (
    (689544339, "First altar placed", 1, 0),
    (795779426, "First altar journal entry", 1, 0),
    (1386438607, "Altar level 1 or higher", 1, 1),
    (2296634838, "Two or more altars", 2, 0),
    (1431313596, "Altar level 2 or higher", 1, 2),
    (1398506791, "Flame upgrade journal hint", 2, 2),
    (2379528167, "Altar level 3 or higher", 1, 3),
    (2448438508, "Altar level 4", 1, 4),
)


@dataclass(frozen=True)
class VoxelPackage:
    world_guid: UUID
    altar_guid: UUID
    minimum: tuple[int, int, int]
    maximum: tuple[int, int, int]
    voxels: bytes
    chunk_count: int

    def info(self) -> dict:
        return {
            "format": PACKAGE_FORMAT,
            "version": PACKAGE_VERSION,
            "source_world_guid": str(self.world_guid),
            "source_altar_guid": str(self.altar_guid),
            "minimum_voxels": list(self.minimum),
            "maximum_voxels": list(self.maximum),
            "altar_level": ALTAR_LEVELS[self.maximum[0] - self.minimum[0]],
            "centre_metres": [(lo + hi) * VOXEL_METRES / 2
                              for lo, hi in zip(self.minimum, self.maximum)],
            "voxel_chunk_count": self.chunk_count,
            "voxels_sha256": sha256(self.voxels).hexdigest(),
        }


def _validate_voxels(voxels: bytes, minimum: tuple, maximum: tuple) -> int:
    edge = tuple(hi - lo for lo, hi in zip(minimum, maximum))
    if (min(minimum[::2]) < 0 or max(maximum[::2]) > 65536 or
            minimum[1] < -32768 or maximum[1] > 32768 or
            not edge[0] == edge[1] == edge[2] or edge[0] not in ALTAR_LEVELS):
        raise SaveFormatError("Unsupported protected voxel bounds")
    if len(voxels) < CHUNKS_START or not voxels.startswith(VOXEL_HEADER):
        raise SaveFormatError("Unsupported voxel area header")

    axes = [range(lo // CHUNK_EDGE * CHUNK_EDGE, hi, CHUNK_EDGE)
            for lo, hi in zip(minimum, maximum)]
    missing = {(x, y, z) for z in axes[2] for y in axes[1] for x in axes[0]}
    lower = tuple((lo - 1) // CHUNK_EDGE * CHUNK_EDGE for lo in minimum)
    previous = (-1, -1, -1)
    count = 0
    for position, kind, _ in _voxel_chunks(voxels):
        x, y, z = position
        # The save orders chunks by the packed height, including for negative Y.
        order = (z, y & 0xffff, x)
        # Some saves also store chunks that touch a chunk-aligned face.
        if (kind != 6 or order <= previous or
                any(value % CHUNK_EDGE or not lo <= value <= hi
                    for value, lo, hi in zip(position, lower, maximum))):
            raise SaveFormatError(f"Missing or invalid voxel chunk at {position}")
        missing.discard(position)
        previous = order
        count += 1
    if missing:
        raise SaveFormatError(f"Missing or invalid voxel chunk at {min(missing)}")
    return count


def _voxel_chunks(voxels: bytes):
    """Walk each chunk and give the byte offsets of its 8-voxel sub-blocks."""
    offset = CHUNKS_START
    while offset < len(voxels):
        if len(voxels) - offset < 8:
            raise SaveFormatError("Truncated voxel chunk header")
        x, y, z, kind = struct.unpack_from("<HhHH", voxels, offset)
        offset += 8
        blocks = []
        for _ in range(SUBBLOCK_COUNT):
            if offset >= len(voxels):
                raise SaveFormatError("Truncated voxel sub-block")
            blocks.append(offset)
            tag = voxels[offset]
            offset += 1
            if tag >= 0xC0:
                if offset >= len(voxels):
                    raise SaveFormatError("Truncated mixed voxel sub-block length")
                size = ((tag & 0x3F) << 8) | voxels[offset]
                offset += 1 + size
                if size < 3 or offset > len(voxels):
                    raise SaveFormatError("Invalid mixed voxel sub-block length")
        yield (x, y, z), kind, blocks


def verify_world_checksums(world: World) -> None:
    for section in world.container.sections:
        if not section.verify_checksum():
            raise SaveFormatError(f"Checksum mismatch in {section.name}")


def _voxel_data(altar: Altar) -> bytes:
    data = altar.section.data
    if len(data) < VOXEL_START:
        raise SaveFormatError("Truncated voxel area length")
    end = VOXEL_START + u32(data, VOXEL_LENGTH_OFFSET)
    if end + 4 > len(data) or end + 4 + u32(data, end) != len(data):
        raise SaveFormatError("Invalid voxel area boundary or trailing data length")
    return data[VOXEL_START:end]


def select_altar(world: World, selector: str) -> Altar:
    try:
        identity = UUID(selector)
    except ValueError:
        identity = None
    altar = next((entry for entry in world.altars
                  if entry.section.name == selector or entry.identity == identity), None)
    if altar is None:
        named = [entry for entry in world.altars if entry.display_name == selector]
        if not named:
            raise SaveFormatError(f"No altar matches {selector!r}")
        if len(named) > 1:
            raise SaveFormatError(f"Multiple altars are named {selector!r}. Select one by GUID.")
        altar = named[0]
    return altar


def altar_voxel_package(world_guid: UUID, altar: Altar) -> VoxelPackage:
    voxels = _voxel_data(altar)
    count = _validate_voxels(voxels, altar.minimum_voxels, altar.maximum_voxels)
    return VoxelPackage(world_guid, altar.identity, altar.minimum_voxels,
                        altar.maximum_voxels, voxels, count)


def export_voxels(world: World, selector: str, output: Path) -> VoxelPackage:
    verify_world_checksums(world)
    package = altar_voxel_package(world.container.identity, select_altar(world, selector))
    manifest = package.info()
    for field in ("altar_level", "centre_metres", "voxel_chunk_count"):
        del manifest[field]
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as archive:
        archive.writestr(MANIFEST_NAME, json.dumps(manifest, sort_keys=True).encode("utf-8"))
        archive.writestr(VOXEL_NAME, package.voxels)
    write_new_file(output, buffer.getbuffer())
    return package


def _bounds(manifest: dict, field: str) -> tuple[int, int, int]:
    value = manifest[field]
    if (not isinstance(value, list) or len(value) != 3 or
            any(type(coord) is not int for coord in value)):
        raise ValueError(f"Invalid coordinates in {field}")
    return tuple(value)


def read_package(path: Path) -> VoxelPackage:
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            if stream.tell() > MAX_SAVE_SIZE + MAX_MANIFEST_SIZE + 1024:
                raise SaveFormatError("Voxel package exceeds size limit")
            stream.seek(0)
            with ZipFile(stream) as archive:
                entries = archive.infolist()
                if sorted(entry.filename for entry in entries) != [MANIFEST_NAME, VOXEL_NAME]:
                    raise SaveFormatError("Unexpected voxel package entries")
                for name, limit in ((MANIFEST_NAME, MAX_MANIFEST_SIZE), (VOXEL_NAME, MAX_SAVE_SIZE)):
                    entry = archive.getinfo(name)
                    if (entry.compress_type != ZIP_STORED or entry.flag_bits & 1 or
                            entry.file_size > limit or entry.file_size != entry.compress_size):
                        raise SaveFormatError(f"Unsupported voxel package entry {name}")
                manifest = json.loads(archive.read(MANIFEST_NAME))
                if (not isinstance(manifest, dict) or manifest.get("format") != PACKAGE_FORMAT or
                        type(manifest.get("version")) is not int or
                        manifest["version"] != PACKAGE_VERSION):
                    raise SaveFormatError("Unsupported voxel package version")
                minimum = _bounds(manifest, "minimum_voxels")
                maximum = _bounds(manifest, "maximum_voxels")
                world_guid = UUID(manifest["source_world_guid"])
                altar_guid = UUID(manifest["source_altar_guid"])
                voxels = archive.read(VOXEL_NAME)
                if sha256(voxels).hexdigest() != manifest["voxels_sha256"]:
                    raise SaveFormatError("Voxel package payload hash mismatch")
    except SaveFormatError:
        raise
    except (BadZipFile, EOFError, KeyError, ValueError, TypeError, AttributeError,
            RecursionError) as exc:
        raise SaveFormatError(f"Invalid voxel package: {exc}") from exc
    count = _validate_voxels(voxels, minimum, maximum)
    return VoxelPackage(world_guid, altar_guid, minimum, maximum, voxels, count)


def plan_placement(package: VoxelPackage, destination: World) -> dict:
    verify_world_checksums(destination)
    conflicts = []
    for altar in destination.altars:
        reasons = []
        if claims_overlap(package.minimum, package.maximum, altar.minimum_voxels,
                          altar.maximum_voxels):
            reasons.append("overlapping_claim")
        if package.altar_guid == altar.identity:
            reasons.append("duplicate_altar_guid")
        if reasons:
            conflicts.append({"section": altar.section.name, "guid": str(altar.identity),
                              "display_name": altar.display_name,
                              "reasons": reasons})
    info = package.info()
    count = len(destination.altars)
    slot_available_at_starting_flame = count < STARTING_ALTAR_CAPACITY
    highest_altar_level = max((altar.level for altar in destination.altars if altar.level is not None),
                              default=None)
    altar_level_increase = (max(0, info["altar_level"] - highest_altar_level)
                            if highest_altar_level is not None else None)
    try:
        knowledge = _world_knowledge(destination)
    except (DependencyUnavailable, SaveFormatError):
        predicted_knowledge = None
    else:
        predicted_knowledge = _altar_knowledge_additions(knowledge, destination.altars, info["altar_level"])
    flame_level_required = FLAME_LEVEL_FOR_ALTAR[info["altar_level"]]
    plan = {
        "package": info,
        "destination_name": destination.name,
        "destination_world_guid": str(destination.container.identity),
        "destination_altar_count": count,
        "destination_flame_level": u32(destination.container.require("world_metadata").data, 0x43),
        "destination_highest_identified_altar_level": highest_altar_level,
        "altar_level_increase_over_destination": altar_level_increase,
        "starting_altar_capacity": STARTING_ALTAR_CAPACITY,
        "slot_available_at_starting_flame": slot_available_at_starting_flame,
        "flame_level_required_for_claim": flame_level_required,
        "altar_knowledge_reference_build": ALTAR_KNOWLEDGE_BUILD,
        "predicted_altar_knowledge_additions": predicted_knowledge,
        "conflicts": conflicts,
        "can_import": False,
    }
    plan["blockers"] = check_altar_limit(plan)
    return plan


def plan_import(package: VoxelPackage, destination: World) -> dict:
    plan = plan_placement(package, destination)
    plan["blockers"].append("A voxel-only package lacks the altar entity and placed objects. Use export-base.")
    return plan


def _world_knowledge(world: World) -> dict[int, int]:
    section = world.container.find("world_knowledge")
    if section is None:
        return {}
    if section.type_id != 0x106 or section.schema_version != 100:
        raise SaveFormatError("Unsupported world_knowledge section")
    data = section.payload()
    if len(data) < 8 or u32(data, 0) != 10:
        raise SaveFormatError("Unsupported world_knowledge payload")
    count = u32(data, 4)
    if len(data) != 8 + count * 8:
        raise SaveFormatError("Invalid world_knowledge item count")
    ids = struct.unpack_from(f"<{count}I", data, 8)
    values = struct.unpack_from(f"<{count}I", data, 8 + count * 4)
    entries = dict(zip(ids, values))
    if len(entries) != count:
        raise SaveFormatError("Duplicate world_knowledge IDs")
    return entries


def _altar_knowledge_additions(knowledge: dict[int, int], altars: tuple[Altar, ...],
                               incoming_level: int) -> list[dict] | None:
    # An unknown claim size can hide an already-satisfied trigger.
    levels = [level for altar in altars if (level := altar.level) is not None]
    if len(levels) != len(altars):
        return None
    count = len(altars)
    previous_level = max(levels, default=0)
    highest = max(previous_level, incoming_level)
    return [
        {"id": key, "label": label}
        for key, label, minimum_count, minimum_level in ALTAR_KNOWLEDGE_TRIGGERS
        if key not in knowledge and count + 1 >= minimum_count and highest >= minimum_level
        and (count < minimum_count or previous_level < minimum_level)
    ]


def audit_import(package: VoxelPackage, before: World, after: World, *,
                 allow_knowledge_ids: Collection[int] | None = None,
                 expected_collection_ids: Collection[int] = ()) -> dict:
    """Check persisted voxel data and observed progression on an isolated save copy."""
    verify_world_checksums(before)
    verify_world_checksums(after)
    old_altars = {altar.identity: altar for altar in before.altars}
    new_altars = {altar.identity: altar for altar in after.altars}
    same_world = (before.container.identity, before.name) == (after.container.identity, after.name)
    old_altars_preserved = all(key in new_altars and
                               old.section.data == new_altars[key].section.data
                               for key, old in old_altars.items())
    added = new_altars.keys() - old_altars.keys()
    imported = new_altars.get(package.altar_guid)
    imported_matches = bool(
        added == {package.altar_guid} and imported and
        imported.minimum_voxels == package.minimum and imported.maximum_voxels == package.maximum and
        _voxel_data(imported) == package.voxels
    )
    before_meta = before.container.require("world_metadata")
    after_meta = after.container.require("world_metadata")
    flame_before = u32(before_meta.data, 0x43)
    flame_after = u32(after_meta.data, 0x43)
    old_knowledge = _world_knowledge(before)
    new_knowledge = _world_knowledge(after)
    knowledge_added = new_knowledge.keys() - old_knowledge.keys()
    knowledge_removed = old_knowledge.keys() - new_knowledge.keys()
    knowledge_changed = sorted(key for key in new_knowledge.keys() & old_knowledge.keys()
                               if new_knowledge[key] != old_knowledge[key])
    incoming_level = ALTAR_LEVELS[package.maximum[0] - package.minimum[0]]
    predicted = _altar_knowledge_additions(old_knowledge, before.altars, incoming_level)
    collection_ids = set(expected_collection_ids)
    expected_ids = {entry["id"] for entry in predicted or ()} | collection_ids
    if allow_knowledge_ids is not None:
        expected_ids.intersection_update(allow_knowledge_ids)
        collection_ids.intersection_update(allow_knowledge_ids)
    knowledge_allowed = {key for key in knowledge_added & expected_ids if new_knowledge[key] == 1}
    knowledge_unexpected = knowledge_added - knowledge_allowed
    allowed_changes = {key for key in knowledge_changed if key in collection_ids and
                       old_knowledge[key] == 0 and new_knowledge[key] == 1}
    unexpected_changes = set(knowledge_changed) - allowed_changes
    return {
        "passed": (same_world and old_altars_preserved and imported_matches and
                   flame_before == flame_after and
                   not (knowledge_unexpected or knowledge_removed or unexpected_changes)),
        "same_world": same_world,
        "existing_altars_preserved": old_altars_preserved,
        "added_altar_and_voxels_match_package": imported_matches,
        "flame_metadata_before": flame_before,
        "flame_metadata_after": flame_after,
        "knowledge_added": sorted(knowledge_added),
        "knowledge_allowed_additions": sorted(knowledge_allowed),
        "knowledge_unexpected_additions": sorted(knowledge_unexpected),
        "knowledge_removed": sorted(knowledge_removed),
        "knowledge_changed": knowledge_changed,
        "knowledge_allowed_changes": sorted(allowed_changes),
    }
