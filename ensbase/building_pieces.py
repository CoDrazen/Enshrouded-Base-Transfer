"""Transfer construction-hammer placement records from the SBV2 snapping section."""

from dataclasses import dataclass, replace
import struct

from .container import MAX_SAVE_SIZE, SECTION_HEADER_SIZE, SaveFormatError, Section, compress_payload
from .world import Altar


SNAPPING_HEADER = struct.Struct("<4sH")
CELL_HEADER = struct.Struct("<HHI")
CELL_EDGE = 128
PIECE_SIZE = 20
SNAPPING_SECTION = "snapping"
SNAPPING_TYPE = 0x105


@dataclass(frozen=True)
class BuildingPieceCell:
    x: int
    z: int
    records: tuple[bytes, ...]


def decode_building_pieces(data: bytes) -> tuple[tuple[BuildingPieceCell, ...], bytes]:
    if len(data) < SNAPPING_HEADER.size or not data.startswith(b"SBV2"):
        raise SaveFormatError("Unsupported building-piece data layout.")
    _, cell_count = SNAPPING_HEADER.unpack_from(data)
    offset = SNAPPING_HEADER.size
    seen = set()
    cells = []
    piece_count = 0
    for _ in range(cell_count):
        if offset + CELL_HEADER.size > len(data):
            raise SaveFormatError("Truncated building-piece cell.")
        x, z, count = CELL_HEADER.unpack_from(data, offset)
        offset += CELL_HEADER.size
        end = offset + count * PIECE_SIZE
        if end > len(data) or (x, z) in seen or max(x, z) >= 65536 // CELL_EDGE:
            raise SaveFormatError("Invalid building-piece cell.")
        seen.add((x, z))
        records = tuple(data[start:start + PIECE_SIZE] for start in range(offset, end, PIECE_SIZE))
        if any(max(record[10:12]) >= CELL_EDGE or not all(record[12:15]) or record[15] > 3
               for record in records):
            raise SaveFormatError("Invalid building-piece coordinates, dimensions or rotation.")
        cells.append(BuildingPieceCell(x, z, records))
        offset = end
        piece_count += count

    # The writer reserves four trailing bytes plus four per record. The game
    # can change those bytes on a save without changing any placement record.
    if len(data) - offset != 4 * (piece_count + 1):
        raise SaveFormatError("Invalid trailing building-piece data size.")
    return tuple(cells), data[offset:]


def encode_building_pieces(cells: tuple[BuildingPieceCell, ...], trailing: bytes = b"") -> bytes:
    piece_count = sum(len(cell.records) for cell in cells)
    trailing_size = 4 * (piece_count + 1)
    total_size = SNAPPING_HEADER.size + len(cells) * CELL_HEADER.size + piece_count * PIECE_SIZE + trailing_size
    if len(cells) > 0xFFFF or total_size > MAX_SAVE_SIZE:
        raise SaveFormatError("Building-piece data exceeds the supported size.")
    body = bytearray(SNAPPING_HEADER.pack(b"SBV2", len(cells)))
    for cell in cells:
        body.extend(CELL_HEADER.pack(cell.x, cell.z, len(cell.records)))
        body.extend(b"".join(cell.records))
    body.extend(trailing[:trailing_size].ljust(trailing_size, b"\0"))
    return bytes(body)


def read_snapping(section: Section | None) -> tuple[tuple[BuildingPieceCell, ...], bytes]:
    if section is None:
        return (), b""
    if (section.type_id, section.schema_version) != (SNAPPING_TYPE, 1):
        raise SaveFormatError("Unsupported building-piece section version.")
    return decode_building_pieces(section.payload())


def claim_building_pieces(cells: tuple[BuildingPieceCell, ...], altar: Altar) -> tuple[BuildingPieceCell, ...]:
    min_x, min_y, min_z = altar.minimum_voxels
    max_x, max_y, max_z = altar.maximum_voxels
    selected = []
    for cell in cells:
        origin_x, origin_z = cell.x * CELL_EDGE, cell.z * CELL_EDGE
        if (origin_x >= max_x or origin_x + CELL_EDGE <= min_x or
                origin_z >= max_z or origin_z + CELL_EDGE <= min_z):
            continue
        records = []
        for record in cell.records:
            height, local_x, local_z = struct.unpack_from("<hBB", record, 8)
            if (min_x <= origin_x + local_x < max_x and min_y <= height < max_y and
                    min_z <= origin_z + local_z < max_z):
                records.append(record)
        if records:
            selected.append(replace(cell, records=tuple(records)))
    return tuple(selected)


def merge_building_pieces(section: Section | None, altar: Altar,
                          incoming: tuple[BuildingPieceCell, ...]) -> Section:
    existing, trailing = read_snapping(section)
    cells = {(cell.x, cell.z): cell for cell in existing}
    # The imported voxel data replaces the destination inside the claim.
    for cell in claim_building_pieces(existing, altar):
        key = (cell.x, cell.z)
        removed = set(cell.records)
        cells[key] = replace(cells[key], records=tuple(record for record in cells[key].records if record not in removed))
    for cell in incoming:
        key = (cell.x, cell.z)
        previous = cells.get(key)
        cells[key] = replace(cell, records=previous.records + cell.records) if previous is not None else cell
    payload = compress_payload(encode_building_pieces(tuple(cells.values()), trailing))
    if section is None:
        header = struct.pack("<4sIHI", b"S2BH", 2, SNAPPING_TYPE, 1)
        return Section(SNAPPING_SECTION, 0, 0, header + payload, 2, SNAPPING_TYPE, 1)
    return replace(section, data=section.data[:SECTION_HEADER_SIZE] + payload)
