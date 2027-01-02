"""Export and import complete claims for the verified SV2C save layout."""

from dataclasses import dataclass, replace
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
from uuid import UUID
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from .building_pieces import (
    SNAPPING_SECTION, BuildingPieceCell, claim_building_pieces, decode_building_pieces, encode_building_pieces,
    merge_building_pieces, read_snapping,
)
from .container import (
    MAX_SAVE_SIZE, SECTION_HEADER_SIZE, DependencyUnavailable, DestinationChanged,
    SaveFormatError, Section, compress_payload, parse_container, read_save_bytes,
    rebuild_container, replace_save_with_backup, u32, write_new_file,
)
from .entities import (
    ANIMAL_GROUP, CHEST_GROUP, CHEST_STATE, CROP_GROUP, LEGACY_TEMPLATES, OBJECT_NAMES, PLACED_GROUP_NAMES, STATION_GROUP,
    EntityTable, PlacedObject, PlacedSector, chest_inventories, object_positions, object_rotations_match,
    object_string_keys, read_entities, read_placed_objects, station_inventory_offset, storage_inventory_offset,
    storage_stack_count, storage_stacks, teleport_platform_states, transplant_entities, validate_altar_record,
    validate_placed_objects, workstation_inventories,
)
from .placement_limits import check_placed_object_limits
from .quest_placement import chest_transform, find_chest_positions
from .voxel_package import (
    VOXEL_LENGTH_OFFSET, VOXEL_START, VoxelPackage, _world_knowledge,
    altar_voxel_package, audit_import, plan_placement, read_package, select_altar,
    verify_world_checksums,
)
from .world import Altar, VOXEL_METRES, World, is_older_world_format, parse_altar, parse_world, read_custom_strings


BASE_FORMAT = "ensbase-base"
BASE_VERSION = 2
EXTRAS_VERSION = 3
BUILD_EXTRAS_VERSION = 4
WORKSTATION_CONTENTS_VERSION = 5
BUILDING_PIECES_VERSION = 6
ALTAR_FILE = "altar.bin"
BUILDING_PIECES_FILE = "building-pieces.bin"
MANIFEST_FILE = "manifest.json"
# The manifest carries every placed-object record and its selected inventory data.
MAX_BASE_MANIFEST = 4 * 1024 * 1024
MAX_TRANSFER_PACKAGE_SIZE = MAX_SAVE_SIZE + MAX_BASE_MANIFEST + 1024
# Filled displays can complete these collections when the game loads them.
QUEST_DISPLAYS = {
    1902069142: (3380956198, "Alchemist wall hanging"),
    1095180478: (2756769208, "Drak relief"),
    171960142: (2127145500, "Pikemead statue"),
    3205476444: (193963840, "Orrery display pillar"),
}
QUEST_COLLECTION_NAMES = {193963840: "Orrery"}
QUEST_CHEST_NAME = "Quest Pieces"
QUEST_CHEST_SLOTS = CHEST_STATE[5] * 8
QUEST_CHEST_PLACEMENT_ISSUE = "Could not find clear floor space near the imported altar for the Quest Pieces chests."
QUEST_CHEST_CAPACITY_ISSUE = "The quest pieces would need more than two chests."


@dataclass(frozen=True)
class BasePackage:
    voxels: VoxelPackage
    altar: Altar
    record: bytes
    placements: tuple[PlacedSector, ...]
    version: int = BASE_VERSION
    # The manifest's sign_texts field also carries saved chest labels.
    sign_texts: tuple[tuple[int, str], ...] = ()
    building_pieces: tuple[BuildingPieceCell, ...] = ()

    @property
    def chest_stack_count(self) -> int:
        return sum(storage_stack_count(obj.state) for sector in self.placements if sector.group == CHEST_GROUP
                   for obj in sector.objects)

    @property
    def has_quest_display_contents(self) -> bool:
        return next(_filled_quest_displays(self.placements), None) is not None

    @property
    def workstation_stack_count(self) -> int:
        return sum(obj.state[station_inventory_offset(obj.state)]
                   for sector in self.placements if sector.group == STATION_GROUP for obj in sector.objects)

    @property
    def animal_count(self) -> int:
        return sum(len(sector.objects) for sector in self.placements if sector.group == ANIMAL_GROUP)

    @property
    def crop_count(self) -> int:
        return sum(len(sector.objects) for sector in self.placements if sector.group == CROP_GROUP)

    def info(self) -> dict:
        chest_stacks = self.chest_stack_count
        return {
            **self.voxels.info(),
            "format": BASE_FORMAT,
            "version": self.version,
            "display_name": self.altar.display_name,
            "object_count": sum(len(sector.objects) for sector in self.placements
                                if sector.group not in (ANIMAL_GROUP, CROP_GROUP)),
            "object_types": sorted({OBJECT_NAMES.get(obj.template, PLACED_GROUP_NAMES[sector.group])
                                    for sector in self.placements for obj in sector.objects}),
            "contains_storage": any(sector.group == CHEST_GROUP for sector in self.placements),
            "storage_contents_included": chest_stacks > 0,
            "chest_stack_count": chest_stacks,
            "workstation_stack_count": self.workstation_stack_count,
            "animal_count": self.animal_count,
            "crop_count": self.crop_count,
        }


def _base_package(world_guid: UUID, altar: Altar, record: bytes,
                  placements: tuple[PlacedSector, ...], *, version: int = BASE_VERSION,
                  sign_texts: tuple[tuple[int, str], ...] = (),
                  building_pieces: tuple[BuildingPieceCell, ...] = ()) -> BasePackage:
    voxels = altar_voxel_package(world_guid, altar)
    validate_altar_record(record, altar)
    validate_placed_objects(placements, altar, include_chest_contents=version >= EXTRAS_VERSION,
                            include_animals=version >= EXTRAS_VERSION,
                            include_workstation_contents=version >= WORKSTATION_CONTENTS_VERSION)
    object_texts = dict(sign_texts)
    if (any(type(key) is not int or not 0 < key < 2**64 or
            not isinstance(value, str) for key, value in sign_texts) or
            len(object_texts) != len(sign_texts) or object_string_keys(placements) != object_texts.keys() or
            (version < BUILD_EXTRAS_VERSION and
             (sign_texts or any(sector.group == CROP_GROUP for sector in placements)))):
        raise SaveFormatError("Invalid or unresolved sign or storage text in the base package.")

    # The observed version 4 trailing block is tied to the claim dimensions.
    data = altar.section.data
    offset = VOXEL_START + u32(data, VOXEL_LENGTH_OFFSET) + 4
    width, _, depth = altar.dimensions_voxels
    bitmap_end = offset + 18 + width * depth // 8
    if bitmap_end > len(data) or data[offset:offset + 14] != struct.pack(
            "<HIII", 4, *altar.dimensions_voxels):
        raise SaveFormatError("Unsupported trailing base data layout")
    if sum(value.bit_count() for value in data[offset + 18:bitmap_end]) != u32(data, offset + 14):
        raise SaveFormatError("Invalid trailing base data bitmap")

    name = altar.display_name
    if ((name is not None and (not name or not name.isprintable() or len(name.encode("utf-8")) > 4096))
            or bool(name) != bool(int.from_bytes(record[38:46], "little"))):
        raise SaveFormatError("Unresolved Flame Altar custom name")
    name_key = int.from_bytes(record[38:46], "little")
    if name_key in object_texts and object_texts[name_key] != name:
        raise SaveFormatError("The altar and a placed object share a custom string key with different text.")
    if bool(building_pieces) != (version == BUILDING_PIECES_VERSION) or (
            building_pieces and claim_building_pieces(building_pieces, altar) != building_pieces):
        raise SaveFormatError("Invalid building-piece records for the exported claim.")
    return BasePackage(voxels, altar, record, placements, version, sign_texts, building_pieces)


def base_export_blocker(world: World) -> str | None:
    metadata = world.container.require("world_metadata")
    entities = world.container.find("entity_chunk00")
    if entities is None or entities.type_id != 0x103:
        return "This save has no supported world object data for base export."
    layout = metadata.schema_version, entities.schema_version
    if is_older_world_format(world):
        return ("Older world save format. Load and save a copy in Enshrouded 1.0, "
                "then select the upgraded save to export its base.")
    if layout != (3, 24):
        return "This world save format is unsupported for base export."
    if any(section.name.startswith("entity_chunk") and section.name != "entity_chunk00"
           for section in world.container.sections):
        return "This save uses multiple world object sections, which base export does not support."
    return None


def build_base_package(world: World, selector: str, *, include_chest_contents: bool = False,
                       include_animals: bool = False, include_crops: bool = False,
                       include_workstation_contents: bool = False) -> BasePackage:
    if blocker := base_export_blocker(world):
        raise SaveFormatError(blocker)
    verify_world_checksums(world)
    altar = select_altar(world, selector)
    entities = read_entities(world)
    record = next(record for record in entities.altars if record[21:37] == altar.identity.bytes_le)
    placements = read_placed_objects(entities, altar, include_chest_contents=include_chest_contents,
                                     include_animals=include_animals, include_crops=include_crops,
                                     include_workstation_contents=include_workstation_contents)
    version = EXTRAS_VERSION if include_chest_contents or include_animals else BASE_VERSION
    sign_texts = ()
    keys = object_string_keys(placements)
    if keys:
        section = world.container.find("custom_strings")
        strings = read_custom_strings(section) if section is not None else {}
        if keys - strings.keys():
            raise SaveFormatError("A sign or storage label references text missing from the source save.")
        sign_texts = tuple((key, strings[key]) for key in sorted(keys))
    if keys or include_crops:
        version = BUILD_EXTRAS_VERSION
    if include_workstation_contents:
        version = WORKSTATION_CONTENTS_VERSION
    snapping, _ = read_snapping(world.container.find(SNAPPING_SECTION))
    building_pieces = claim_building_pieces(snapping, altar)
    if building_pieces:
        version = BUILDING_PIECES_VERSION
    return _base_package(world.container.identity, altar, record, placements,
                         version=version, sign_texts=sign_texts, building_pieces=building_pieces)


def export_base(world: World, selector: str, output: Path, *, include_chest_contents: bool = False,
                include_animals: bool = False, include_crops: bool = False,
                include_workstation_contents: bool = False) -> BasePackage:
    package = build_base_package(world, selector, include_chest_contents=include_chest_contents,
                                 include_animals=include_animals, include_crops=include_crops,
                                 include_workstation_contents=include_workstation_contents)
    altar = package.altar
    manifest = {
        "format": BASE_FORMAT,
        "version": package.version,
        "source_world_guid": str(package.voxels.world_guid),
        "name": altar.display_name,
        "altar_sha256": sha256(altar.section.data).hexdigest(),
        "altar_record": package.record.hex(),
        "placed_sectors": [{"group": sector.group.hex(), "origin": sector.origin.hex(),
                            "objects": [(obj.transform + obj.template + obj.state).hex() for obj in sector.objects]}
                           for sector in package.placements],
    }
    if package.sign_texts:
        manifest["sign_texts"] = package.sign_texts
    piece_data = encode_building_pieces(package.building_pieces) if package.building_pieces else b""
    if piece_data:
        manifest["building_pieces_sha256"] = sha256(piece_data).hexdigest()
    raw_manifest = json.dumps(manifest, ensure_ascii=True).encode("utf-8")
    if len(raw_manifest) > MAX_BASE_MANIFEST:
        raise SaveFormatError("Base package manifest exceeds size limit")
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as archive:
        archive.writestr(MANIFEST_FILE, raw_manifest)
        archive.writestr(ALTAR_FILE, altar.section.data)
        if piece_data:
            archive.writestr(BUILDING_PIECES_FILE, piece_data)
    if buffer.tell() > MAX_TRANSFER_PACKAGE_SIZE:
        raise SaveFormatError("Transfer package exceeds size limit")
    write_new_file(output, buffer.getbuffer())
    return package


def _load_placed_sector(sector: dict, version: int) -> PlacedSector:
    group = bytes.fromhex(sector["group"])
    origin = bytes.fromhex(sector["origin"])
    objects = []
    for value in sector["objects"]:
        record = bytes.fromhex(value)
        if version == 1:
            template, _, length = LEGACY_TEMPLATES[group]
            if len(record) != 14 + length:
                raise SaveFormatError("Invalid version 1 placed-object length")
            state = record[14:]
        else:
            template = record[14:30]
            state = record[30:]
        objects.append(PlacedObject(template, record[:14], state))
    return PlacedSector(group, origin, tuple(objects))


def _load_base(archive: ZipFile) -> BasePackage:
    limits = {ALTAR_FILE: MAX_SAVE_SIZE, MANIFEST_FILE: MAX_BASE_MANIFEST}
    if BUILDING_PIECES_FILE in archive.namelist():
        limits[BUILDING_PIECES_FILE] = MAX_SAVE_SIZE
    if sorted(archive.namelist()) != sorted(limits):
        raise SaveFormatError("Unexpected base package entries")
    for name, limit in limits.items():
        entry = archive.getinfo(name)
        if (entry.compress_type != ZIP_STORED or entry.flag_bits & 1 or
                entry.file_size > limit or entry.file_size != entry.compress_size):
            raise SaveFormatError(f"Unsupported base package file {name}")
    manifest = json.loads(archive.read(MANIFEST_FILE))
    if (not isinstance(manifest, dict) or manifest.get("format") != BASE_FORMAT or
            type(manifest.get("version")) is not int or
            manifest["version"] not in
            (1, BASE_VERSION, EXTRAS_VERSION, BUILD_EXTRAS_VERSION, WORKSTATION_CONTENTS_VERSION,
             BUILDING_PIECES_VERSION)):
        raise SaveFormatError("Unsupported base package version")
    data = archive.read(ALTAR_FILE)
    if (data[:SECTION_HEADER_SIZE] != struct.pack("<4sIHI", b"S2BH", 2, 2, 2) or
            sha256(data).hexdigest() != manifest["altar_sha256"]):
        raise SaveFormatError("Base package claim data does not match its manifest")
    name = manifest["name"]
    if name is not None and not isinstance(name, str):
        raise SaveFormatError("Invalid Flame Altar custom name")
    altar = replace(parse_altar(Section("base", 0, 0, data, 2, 2, 2)), display_name=name)
    version = manifest["version"]
    building_pieces = ()
    if (version == BUILDING_PIECES_VERSION) != (BUILDING_PIECES_FILE in limits):
        raise SaveFormatError("Base package has missing or unexpected building-piece data.")
    if version == BUILDING_PIECES_VERSION:
        piece_data = archive.read(BUILDING_PIECES_FILE)
        if sha256(piece_data).hexdigest() != manifest["building_pieces_sha256"]:
            raise SaveFormatError("Base package building-piece data does not match its manifest.")
        building_pieces, _ = decode_building_pieces(piece_data)
    placements = tuple(_load_placed_sector(sector, version) for sector in manifest["placed_sectors"])
    return _base_package(UUID(manifest["source_world_guid"]), altar,
                         bytes.fromhex(manifest["altar_record"]), placements, version=version,
                         sign_texts=tuple((key, value) for key, value in manifest.get("sign_texts", ())),
                         building_pieces=building_pieces)


def read_transfer_package(path: Path) -> VoxelPackage | BasePackage:
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            if stream.tell() > MAX_TRANSFER_PACKAGE_SIZE:
                raise SaveFormatError("Transfer package exceeds size limit")
            stream.seek(0)
            with ZipFile(stream) as archive:
                if ALTAR_FILE in archive.namelist():
                    return _load_base(archive)
    except SaveFormatError:
        raise
    except (BadZipFile, EOFError, KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        raise SaveFormatError(f"Invalid transfer package: {exc}") from exc
    return read_package(path)


def _destination_strings(destination: World, package: BasePackage) -> Section | None:
    name = package.altar.display_name
    incoming = dict(package.sign_texts)
    if name:
        incoming[int.from_bytes(package.record[38:46], "little")] = name
    if not incoming:
        return None
    section = destination.container.find("custom_strings")
    names = {}
    if section is not None:
        if (section.type_id, section.schema_version) != (4, 2):
            raise SaveFormatError("Unknown destination custom string format")
        names = read_custom_strings(section)
    if any(key in names and names[key] != value for key, value in incoming.items()):
        raise SaveFormatError("Incoming altar, sign, or storage text conflicts with text in the destination world.")
    additions = incoming.keys() - names.keys()
    if not additions:
        return None
    if section is None:
        header = struct.pack("<4sIHI", b"S2BH", 2, 4, 2)
        section = Section("custom_strings", 0, 0, header, 2, 4, 2)
    payload = bytearray(struct.pack("<I", len(names) + len(additions)) + section.data[18:])
    for key in sorted(additions):
        encoded = incoming[key].encode("utf-8")
        payload.extend(struct.pack("<QI", key, len(encoded)) + encoded)
    return replace(section, data=section.data[:SECTION_HEADER_SIZE] + payload)


def _preflight_import(package: BasePackage, destination: World) -> tuple[dict, EntityTable | None]:
    plan = plan_placement(package.voxels, destination)
    plan["package"] = package.info()
    blockers = plan["blockers"]
    if plan["predicted_altar_knowledge_additions"] is None:
        blockers.append("Cannot verify destination altar knowledge for this import")
    try:
        entities = read_entities(destination)
    except (SaveFormatError, DependencyUnavailable) as exc:
        blockers.append(str(exc))
        return plan, None
    blockers.extend(check_placed_object_limits(plan, entities, package.placements))
    return plan, entities


def _select_extras(package: BasePackage, include_chest_contents: bool, include_animals: bool,
                   include_crops: bool, include_workstation_contents: bool) -> BasePackage:
    placements = package.placements
    if not include_animals and package.animal_count:
        placements = tuple(sector for sector in placements if sector.group != ANIMAL_GROUP)
    if not include_crops and package.crop_count:
        placements = tuple(sector for sector in placements if sector.group != CROP_GROUP)
    if not include_chest_contents and package.chest_stack_count:
        placements = tuple(
            replace(sector, objects=tuple(
                replace(obj, state=obj.state[:storage_inventory_offset(obj.state)] + b"\0")
                if storage_stack_count(obj.state) else obj for obj in sector.objects))
            if sector.group == CHEST_GROUP else sector for sector in placements
        )
    if not include_workstation_contents and package.workstation_stack_count:
        placements = tuple(
            replace(sector, objects=tuple(
                replace(obj, state=obj.state[:offset] + b"\0")
                if obj.state[offset := station_inventory_offset(obj.state)] else obj for obj in sector.objects))
            if sector.group == STATION_GROUP else sector for sector in placements
        )
    return replace(package, placements=placements) if placements is not package.placements else package


def _filled_quest_displays(placements):
    for i, sector in enumerate(placements):
        if sector.group == CHEST_GROUP:
            for j, obj in enumerate(sector.objects):
                # Only the full storage header carries the display item ID.
                offset = storage_inventory_offset(obj.state)
                if offset is not None and offset >= 6 and obj.state[offset]:
                    if entry := QUEST_DISPLAYS.get(u32(obj.state, 1)):
                        yield (i, j), obj, offset, entry


def _prepare_quest_displays(package: BasePackage, destination: World,
                            keep_on_display: bool) -> tuple[BasePackage, dict | None, list[dict]]:
    quest_displays = list(_filled_quest_displays(package.placements))
    if not quest_displays:
        return package, None, []
    knowledge = _world_knowledge(destination)
    pending = [(location, obj, offset, key, name) for location, obj, offset, (key, name) in quest_displays
               if knowledge.get(key) != 1]
    if not pending:
        return package, None, []
    if keep_on_display:
        collections = {key: QUEST_COLLECTION_NAMES.get(key, name) for _, _, _, key, name in pending}
        return package, None, [{"id": key, "label": label} for key, label in
                               sorted(collections.items(), key=lambda entry: entry[1])]

    relocated = []
    names = set()
    states = {}
    for location, obj, offset, _, name in pending:
        relocated.extend(storage_stacks(obj.state))
        states[location] = obj.state[:offset] + b"\0"
        names.add(name)

    chest_count = (len(relocated) + QUEST_CHEST_SLOTS - 1) // QUEST_CHEST_SLOTS
    summary = {"stacks": len(relocated), "displays": sorted(names), "chest_count": chest_count}
    if chest_count > 2:
        return package, {**summary, "placement_issue": QUEST_CHEST_CAPACITY_ISSUE}, []
    positions = find_chest_positions(package.voxels, package.record, package.placements, chest_count)
    if not positions:
        return package, {**summary, "placement_issue": QUEST_CHEST_PLACEMENT_ISSUE}, []

    section = destination.container.find("custom_strings")
    strings = read_custom_strings(section) if section is not None else {}
    strings.update(package.sign_texts)
    if package.altar.display_name:
        strings[int.from_bytes(package.record[38:46], "little")] = package.altar.display_name
    label_key = int.from_bytes(sha256(package.altar.identity.bytes + QUEST_CHEST_NAME.encode()).digest()[:8], "little")
    while not label_key or (label_key in strings and strings[label_key] != QUEST_CHEST_NAME):
        label_key = (label_key + 1) % (1 << 64)
    labels = dict(package.sign_texts)
    labels[label_key] = QUEST_CHEST_NAME

    template = LEGACY_TEMPLATES[CHEST_GROUP][0]
    header = b"\x09" + CHEST_STATE[1:5] + struct.pack("<Q", label_key) + CHEST_STATE[5:]
    new_chests = defaultdict(list)
    for index, position in enumerate(positions):
        offset = index * QUEST_CHEST_SLOTS
        stacks = relocated[offset:offset + QUEST_CHEST_SLOTS]
        state = header + bytes((len(stacks),)) + b"".join(bytes((slot,)) + stack[1:]
                                                         for slot, stack in enumerate(stacks))
        origin, transform = chest_transform(position)
        new_chests[origin].append(PlacedObject(template, transform, state))

    placements = tuple(
        replace(sector, objects=tuple(
            replace(obj, state=states[i, j]) if (i, j) in states else obj
            for j, obj in enumerate(sector.objects)) + tuple(new_chests.pop(sector.origin, ())))
        if sector.group == CHEST_GROUP else sector
        for i, sector in enumerate(package.placements)
    )
    placements += tuple(PlacedSector(CHEST_GROUP, origin, tuple(objects)) for origin, objects in new_chests.items())
    summary["chest_positions"] = [tuple(value * VOXEL_METRES for value in point) for point in positions]
    return replace(package, placements=placements, sign_texts=tuple(sorted(labels.items()))), summary, []


def _stage_import(package: BasePackage, destination: World, entities: EntityTable, *,
                  keep_quest_items_on_display: bool) -> bytes:
    count = len(destination.altars)
    meta = destination.container.require("world_metadata")
    name_length = u32(meta.data, 0x47)
    if (meta.schema_version != 3 or meta.size != 0x4B + name_length + 51 or
            meta.data[-2:] != bytes((0, count)) or u32(meta.data, 0x43) < 1):
        raise SaveFormatError("Unsupported destination world metadata layout")
    updated_meta = replace(meta, data=meta.data[:-1] + bytes((count + 1,)))

    entity = destination.container.require("entity_chunk00")
    for section in (entity, destination.container.find("known_users")):
        if section is not None and package.altar.identity.bytes_le in section.payload():
            raise SaveFormatError(f"Destination {section.name} already references the imported altar")
    body = transplant_entities(entities, package.altar, package.record, package.placements)
    updated_entity = replace(entity, data=entity.data[:SECTION_HEADER_SIZE] + compress_payload(body))
    previous_snapping = destination.container.find(SNAPPING_SECTION)
    snapping = (merge_building_pieces(previous_snapping, package.altar, package.building_pieces)
                if package.building_pieces else None)
    strings = _destination_strings(destination, package)
    previous_strings = destination.container.find("custom_strings")
    base_name = next(f"base{index:02}" for index in range(count + 1)
                     if destination.container.find(f"base{index:02}") is None)
    new_altar = replace(package.altar.section, name=base_name)
    original = destination.container.sections
    if any(left.offset >= right.offset for left, right in zip(original, original[1:])):
        raise SaveFormatError("Unsupported destination section order")
    sections = []
    for section in original:
        if section.name == meta.name:
            sections.append(updated_meta)
        elif section.name == entity.name:
            sections.extend((new_altar, updated_entity))
            if snapping is not None and previous_snapping is None:
                sections.append(snapping)
        elif snapping is not None and section.name == SNAPPING_SECTION:
            sections.append(snapping)
        elif strings is not None and section.name == strings.name:
            sections.append(strings)
        else:
            if strings is not None and previous_strings is None and section.name == "weather":
                sections.append(strings)
            sections.append(section)
    if strings is not None and previous_strings is None and not any(s.name == strings.name for s in sections):
        raise SaveFormatError("Unrecognized destination order for new custom strings")

    rebuilt = rebuild_container(replace(destination.container, sections=tuple(
        replace(section, offset=index) for index, section in enumerate(sections))))
    world = parse_world(parse_container(rebuilt))
    changed = {meta.name, entity.name, "custom_strings"}
    if snapping is not None:
        changed.add(SNAPPING_SECTION)
    for previous in original:
        if previous.name not in changed:
            if world.container.require(previous.name).data != previous.data:
                raise SaveFormatError(f"Import changed destination section {previous.name}")
    if world.container.require(meta.name).data[:-1] != meta.data[:-1]:
        raise SaveFormatError("Import changed destination progression metadata")
    imported = next((altar for altar in world.altars if altar.identity == package.altar.identity), None)
    if (imported is None or imported.section.data != package.altar.section.data or
            imported.display_name != package.altar.display_name):
        raise SaveFormatError("Rebuilt save did not retain the imported altar")
    if world.container.require(entity.name).payload() != body:
        raise SaveFormatError("Rebuilt entity section does not match the transfer")
    audit = audit_base_import(package, destination, world, include_chest_contents=True, include_animals=True,
                              include_crops=True, include_workstation_contents=True,
                              keep_quest_items_on_display=keep_quest_items_on_display)
    if not audit["passed"] or audit["knowledge_added"]:
        raise SaveFormatError("The staged import did not preserve the destination before game load")
    return rebuilt


def plan_base_import(package: BasePackage, destination: World, *, include_chest_contents: bool = False,
                     include_animals: bool = False, include_crops: bool = False,
                     include_workstation_contents: bool = False, keep_quest_items_on_display: bool = False) -> dict:
    package = _select_extras(package, include_chest_contents, include_animals, include_crops,
                             include_workstation_contents)
    plan, entities = _preflight_import(package, destination)
    try:
        package, relocation, collections = _prepare_quest_displays(package, destination, keep_quest_items_on_display)
    except (SaveFormatError, DependencyUnavailable) as exc:
        plan["blockers"].append(str(exc))
    else:
        if collections:
            plan["quest_collections_may_complete"] = collections
        if relocation:
            plan["quest_display_contents_moved"] = relocation
            if issue := relocation.get("placement_issue"):
                plan["blockers"].append(issue)
    if plan["conflicts"] or plan["blockers"]:
        return plan
    try:
        _stage_import(package, destination, entities, keep_quest_items_on_display=keep_quest_items_on_display)
    except (SaveFormatError, DependencyUnavailable) as exc:
        plan["blockers"] = [str(exc)]
    else:
        plan["can_import"] = True
    return plan


def _prepare_import(package: BasePackage, destination: World, output: Path, *,
                    keep_quest_items_on_display: bool) -> tuple[bytes, dict]:
    plan, entities = _preflight_import(package, destination)
    blockers = list(plan["blockers"])
    if plan["conflicts"]:
        blockers.insert(0, "Destination has an overlapping claim or duplicate altar GUID")
    if blockers:
        raise SaveFormatError("\n".join(blockers))
    package, relocation, collections = _prepare_quest_displays(package, destination, keep_quest_items_on_display)
    if relocation and (issue := relocation.get("placement_issue")):
        raise SaveFormatError(issue)
    rebuilt = _stage_import(package, destination, entities, keep_quest_items_on_display=keep_quest_items_on_display)
    return rebuilt, {
        **package.info(), "output": str(output), "destination_name": destination.name,
        "destination_altar_count": len(destination.altars) + 1,
        "expected_knowledge_on_load": plan["predicted_altar_knowledge_additions"],
        "quest_display_contents_moved": relocation,
        "quest_collections_may_complete": collections,
    }


def import_base(package: BasePackage, destination: World, output: Path, *,
                include_chest_contents: bool = False, include_animals: bool = False,
                include_crops: bool = False, include_workstation_contents: bool = False,
                keep_quest_items_on_display: bool = False) -> dict:
    """Write a distinct output path when an explicit copy is wanted."""
    package = _select_extras(package, include_chest_contents, include_animals, include_crops,
                             include_workstation_contents)
    rebuilt, result = _prepare_import(package, destination, output,
                                      keep_quest_items_on_display=keep_quest_items_on_display)
    write_new_file(output, rebuilt)
    return result


def replace_base_save(package: BasePackage, path: Path, *, expected_fingerprint: str | None = None,
                      include_chest_contents: bool = False, include_animals: bool = False,
                      include_crops: bool = False, include_workstation_contents: bool = False,
                      keep_quest_items_on_display: bool = False) -> dict:
    """Prepare a transfer from the current save and replace it only after backing it up."""
    path = path.resolve(strict=True)
    original = read_save_bytes(path)
    if expected_fingerprint is not None and sha256(original).hexdigest() != expected_fingerprint:
        raise DestinationChanged("The destination changed since preview. Select it again to refresh.")
    destination = parse_world(parse_container(original))
    package = _select_extras(package, include_chest_contents, include_animals, include_crops,
                             include_workstation_contents)
    rebuilt, result = _prepare_import(package, destination, path,
                                      keep_quest_items_on_display=keep_quest_items_on_display)
    backup = replace_save_with_backup(path, original, rebuilt)
    return {**result, "backup": str(backup)}


def audit_base_import(package: BasePackage, before: World, after: World, *,
                      include_chest_contents: bool = False, include_animals: bool = False,
                      include_crops: bool = False, include_workstation_contents: bool = False,
                      keep_quest_items_on_display: bool = False, **options) -> dict:
    package = _select_extras(package, include_chest_contents, include_animals, include_crops,
                             include_workstation_contents)
    package, relocation, collections = _prepare_quest_displays(package, before, keep_quest_items_on_display)
    if relocation and (issue := relocation.get("placement_issue")):
        raise SaveFormatError(issue)
    result = audit_import(package.voxels, before, after,
                          expected_collection_ids={entry["id"] for entry in collections}, **options)
    imported = next((altar for altar in after.altars if altar.identity == package.altar.identity), None)
    placements = (read_placed_objects(read_entities(after), imported, include_chest_contents=True,
                                      include_animals=True, include_crops=True, include_workstation_contents=True)
                  if imported is not None else ())
    # Live animals can move after a game load. Their species counts are checked
    # separately from the exact positions and orientations of the build props.
    def animal_species(sectors):
        return sorted(obj.template for sector in sectors if sector.group == ANIMAL_GROUP for obj in sector.objects)

    animals_match = bool(imported and animal_species(placements) == animal_species(package.placements))
    placed_props = tuple(sector for sector in placements if sector.group != ANIMAL_GROUP)
    expected_props = tuple(sector for sector in package.placements if sector.group != ANIMAL_GROUP)
    placements_match = bool(imported and imported.display_name == package.altar.display_name and
                            object_positions(placed_props) == object_positions(expected_props))
    result["placed_object_positions_match_package"] = placements_match
    rotations_match = bool(imported and object_rotations_match(expected_props, placed_props))
    result["placed_object_orientations_match_package"] = rotations_match
    teleporters_match = teleport_platform_states(placed_props) == teleport_platform_states(expected_props)
    result["teleport_platform_links_match_package"] = teleporters_match
    contents_match = bool(imported and chest_inventories(placements) == chest_inventories(package.placements))
    result["chest_contents_match_selection"] = contents_match
    workstation_contents_match = bool(imported and
                                      workstation_inventories(placements) == workstation_inventories(package.placements))
    result["workstation_contents_match_selection"] = workstation_contents_match
    if relocation:
        result["quest_display_contents_moved"] = relocation
    if collections:
        result["quest_collections_may_complete"] = collections
    result["livestock_and_fish_match_selection"] = animals_match
    strings = after.container.find("custom_strings")
    names = read_custom_strings(strings) if package.sign_texts and strings is not None else {}
    signs_match = (object_string_keys(placements) == dict(package.sign_texts).keys() and
                   all(names.get(key) == value for key, value in package.sign_texts))
    result["sign_text_matches_package"] = signs_match
    result["passed"] = (result["passed"] and placements_match and rotations_match and teleporters_match and contents_match and
                        workstation_contents_match and animals_match and signs_match)
    if package.building_pieces:
        def piece_counts(cells):
            return Counter((cell.x, cell.z, record) for cell in cells for record in cell.records)

        previous_pieces, _ = read_snapping(before.container.find(SNAPPING_SECTION))
        current_pieces, _ = read_snapping(after.container.find(SNAPPING_SECTION))
        replaced_pieces = claim_building_pieces(previous_pieces, package.altar)
        expected_pieces = piece_counts(previous_pieces) - piece_counts(replaced_pieces) + piece_counts(package.building_pieces)
        pieces_match = piece_counts(current_pieces) == expected_pieces
        result["building_piece_records_match_transfer"] = pieces_match
        result["passed"] = result["passed"] and pieces_match
    return result
