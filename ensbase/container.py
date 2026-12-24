"""The SV2C v2 container, independent of game-specific section schemas.

All offsets are checked before use. Serialization returns bytes in memory.
"""

from dataclasses import dataclass
from hashlib import sha256
import io
from itertools import count
import os
from pathlib import Path
import shutil
import struct
from tempfile import NamedTemporaryFile
from uuid import UUID


HEADER_SIZE = 48
SECTION_HEADER_SIZE = 14
DIRECTORY_ENTRY_SIZE = 20
DIRECTORY_POINTER_BIAS = 40
MAX_SAVE_SIZE = 256 * 1024 * 1024


class SaveFormatError(ValueError):
    """Unsupported or structurally invalid file."""


class DependencyUnavailable(RuntimeError):
    """An optional inspection dependency is unavailable."""


class DestinationChanged(SaveFormatError):
    """The selected save no longer matches the import snapshot."""


def u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def section_checksum(data: bytes) -> int:
    """The low 32 bits of XXH3-64, seed 0, over the complete chunk."""
    try:
        import xxhash
    except ImportError as exc:
        raise DependencyUnavailable("Install xxhash to verify section checksums.") from exc
    return xxhash.xxh3_64_intdigest(data) & 0xFFFFFFFF


def compress_payload(data: bytes) -> bytes:
    try:
        from compression import zstd
    except ImportError:
        try:
            import zstandard
        except ImportError as exc:
            raise DependencyUnavailable("Install zstandard to write compressed sections.") from exc
        return zstandard.ZstdCompressor().compress(data)
    return zstd.compress(data)


def write_new_file(path: Path, data: bytes | memoryview) -> None:
    """Create a fresh output, leaving all pre-existing paths intact."""
    with path.open("xb") as stream:
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            stream.close()
            path.unlink()
            raise


def replace_save_with_backup(path: Path, original: bytes, replacement: bytes) -> Path:
    """Back up the exact input bytes, then atomically replace the selected path."""
    lock = path.with_name(f".{path.name}.ensbase-lock")
    try:
        guard = lock.open("xb")
    except FileExistsError as exc:
        raise SaveFormatError(f"Another import is using this save, or an interrupted import left {lock.name}.") from exc

    temp_path = None
    try:
        with guard:
            if read_save_bytes(path) != original:
                raise DestinationChanged("The destination changed while the import was being prepared.")
            with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp",
                                    delete=False) as stream:
                temp_path = Path(stream.name)
                stream.write(replacement)
                stream.flush()
                os.fsync(stream.fileno())
            if os.name != "nt":
                shutil.copymode(path, temp_path)

            for index in count():
                suffix = ".before-import" if index == 0 else f".before-import.{index}"
                backup = path.with_name(path.name + suffix)
                try:
                    write_new_file(backup, original)
                except FileExistsError:
                    continue
                break

            if read_save_bytes(path) != original:
                raise DestinationChanged(f"The destination changed during import. Backup saved as {backup.name}.")
            try:
                os.replace(temp_path, path)
            except OSError as exc:
                raise OSError(f"Could not replace {path.name}. Backup saved as {backup.name}. {exc}") from exc
            return backup
    finally:
        try:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        finally:
            lock.unlink(missing_ok=True)


@dataclass(frozen=True)
class Section:
    name: str
    offset: int
    checksum: int
    data: bytes
    block_version: int
    type_id: int
    schema_version: int

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def compressed(self) -> bool:
        return bool(self.type_id & 0x100)

    @property
    def fingerprint(self) -> str:
        return sha256(self.data).hexdigest()

    def payload(self) -> bytes:
        """Return the decoded section body, using an optional zstd backend."""
        body = self.data[SECTION_HEADER_SIZE:]
        if not self.compressed:
            return body
        if not body.startswith(b"\x28\xb5\x2f\xfd"):
            raise SaveFormatError(f"{self.name}: expected Zstandard frame")
        try:
            from compression import zstd  # Python 3.14+
        except ImportError:
            try:
                import zstandard
            except ImportError as exc:
                raise DependencyUnavailable(
                    "Install zstandard, or use Python 3.14+ to decode compressed sections."
                ) from exc
            try:
                # Bound expanded output even if a frame declares its size.
                with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(body)) as stream:
                    decoded = stream.read(MAX_SAVE_SIZE + 1)
            except zstandard.ZstdError as exc:
                raise SaveFormatError(f"{self.name}: invalid Zstandard frame: {exc}") from exc
        else:
            try:
                with zstd.ZstdFile(io.BytesIO(body), "rb") as stream:
                    decoded = stream.read(MAX_SAVE_SIZE + 1)
            except (OSError, ValueError, zstd.ZstdError) as exc:
                raise SaveFormatError(f"{self.name}: invalid Zstandard frame: {exc}") from exc
        if len(decoded) > MAX_SAVE_SIZE:
            raise SaveFormatError(f"{self.name}: expanded data exceeds size limit")
        return decoded

    def verify_checksum(self) -> bool:
        return section_checksum(self.data) == self.checksum


@dataclass(frozen=True)
class Container:
    file_size: int
    version: int
    identity: UUID
    directory_offset: int
    sections: tuple[Section, ...]
    fingerprint: str
    header: bytes

    def find(self, name: str) -> Section | None:
        return next((section for section in self.sections if section.name == name), None)

    def require(self, name: str) -> Section:
        section = self.find(name)
        if section is None:
            raise SaveFormatError(f"Missing section: {name}")
        return section


def read_save_bytes(path: Path | str) -> bytes:
    path = Path(path)
    # Read a bounded snapshot and fail closed when a file is being written.
    with path.open("rb") as stream:
        data = stream.read(MAX_SAVE_SIZE + 1)
    if len(data) > MAX_SAVE_SIZE:
        raise SaveFormatError(f"Save exceeds {MAX_SAVE_SIZE} bytes")
    return data


def read_container(path: Path | str) -> Container:
    return parse_container(read_save_bytes(path))


def parse_container(data: bytes) -> Container:
    if len(data) > MAX_SAVE_SIZE:
        raise SaveFormatError(f"Save exceeds {MAX_SAVE_SIZE} bytes")
    if len(data) < HEADER_SIZE:
        raise SaveFormatError("Save is shorter than the SV2C header")
    if data[:4] != b"SV2C":
        if data[:4] == b"KSC1":
            raise SaveFormatError("Legacy KSC1 saves are not supported by this parser")
        raise SaveFormatError("Not an SV2C save")
    version, header_size = struct.unpack_from("<HH", data, 4)
    if version != 2 or header_size != HEADER_SIZE:
        raise SaveFormatError(f"Unsupported SV2C layout: version {version}, header {header_size}")
    if u32(data, 8) != len(data):
        raise SaveFormatError("Declared file size does not match actual file size")
    directory = u32(data, 40) + DIRECTORY_POINTER_BIAS
    count = u32(data, 44)
    names_start = directory + count * DIRECTORY_ENTRY_SIZE
    if directory < HEADER_SIZE or directory % 16 or count == 0 or names_start > len(data):
        raise SaveFormatError("Invalid section directory")

    sections = []
    names = set()
    name_ranges = []
    for index in range(count):
        entry = directory + index * DIRECTORY_ENTRY_SIZE
        relative, name_length, offset, size, checksum = struct.unpack_from("<5I", data, entry)
        name_offset = entry + relative
        if not name_length or name_offset < names_start or name_offset + name_length > len(data):
            raise SaveFormatError(f"Invalid name range in directory entry {index}")
        try:
            name = data[name_offset:name_offset + name_length].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SaveFormatError(f"Invalid UTF-8 name in directory entry {index}") from exc
        if not name.isprintable() or name in names:
            raise SaveFormatError(f"Invalid or duplicate section name: {name!r}")
        names.add(name)
        name_ranges.append((name_offset, name_offset + name_length))
        if offset < HEADER_SIZE or size < SECTION_HEADER_SIZE or offset + size > directory:
            raise SaveFormatError(f"Invalid chunk range for {name}")
        chunk = data[offset:offset + size]
        if chunk[:4] != b"S2BH":
            raise SaveFormatError(f"Invalid chunk header for {name}")
        block_version, type_id, schema = struct.unpack_from("<IHI", chunk, 4)
        if block_version != 2:
            raise SaveFormatError(f"Unsupported block version {block_version} in {name}")
        sections.append(Section(name, offset, checksum, chunk, block_version, type_id, schema))

    # The observed layout is contiguous chunks, up to 15 alignment bytes, then contiguous names.
    # Do not mistake the biased directory pointer for the actual table start: it can overlap data.
    cursor = HEADER_SIZE
    for section in sorted(sections, key=lambda s: s.offset):
        if section.offset != cursor:
            raise SaveFormatError(f"Gap or overlap before chunk {section.name}")
        cursor = section.offset + section.size
    if directory - cursor >= 16 or any(data[cursor:directory]):
        raise SaveFormatError("Unrecognised padding before the directory")
    cursor = names_start
    for start, end in sorted(name_ranges):
        if start != cursor:
            raise SaveFormatError("Gap or overlap in section name table")
        cursor = end
    if cursor != len(data):
        raise SaveFormatError("Unexpected bytes after the section name table")

    return Container(len(data), version, UUID(bytes_le=data[12:28]), directory,
                     tuple(sections), sha256(data).hexdigest(), data[:HEADER_SIZE])


def rebuild_container(container: Container) -> bytes:
    """Serialize the observed SV2C layout, preserving opaque header fields."""
    output = bytearray(container.header)
    offsets = {}
    for section in sorted(container.sections, key=lambda item: item.offset):
        offsets[section.name] = len(output)
        output.extend(section.data)
    output.extend(bytes(-len(output) % 16))
    directory = len(output)
    output.extend(bytes(DIRECTORY_ENTRY_SIZE * len(container.sections)))
    for index, section in enumerate(container.sections):
        row = directory + index * DIRECTORY_ENTRY_SIZE
        name = section.name.encode("utf-8")
        struct.pack_into("<5I", output, row, len(output) - row, len(name),
                         offsets[section.name], section.size, section_checksum(section.data))
        output.extend(name)
    struct.pack_into("<I", output, 8, len(output))
    struct.pack_into("<II", output, 40, directory - DIRECTORY_POINTER_BIAS, len(container.sections))
    return bytes(output)
