"""Read the DLL imports and the file version of Windows executables (#148).

The Windows bundle must not ask for the C++ runtime by its plain name: an
endpoint agent that injects an old ``msvcp140.dll`` into the process wins over
the copy beside the program, since Windows reuses a loaded DLL of the same
name. These helpers read a PE file with the standard library only, so that
the release workflow and the tests can check the bundle on any system.

:func:`build_pe` writes a minimal PE file, for tests: it is never loaded.
"""

import struct
from pathlib import Path

from pydantic import BaseModel

# The C++ libraries of the Visual C++ runtime, which hold the mutex code that
# breaks across versions. vcruntime140.dll is the C part, shared by Python
# itself, and every module of the bundle asks for it by name.
CPP_RUNTIME = frozenset(
    {"msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll"}
)

_PE32_PLUS = 0x20B
_VERSION_SIGNATURE = struct.pack("<I", 0xFEEF04BD)


class PeImports(BaseModel):
    """What a PE file imports, and the version of the linker that built it."""

    linker: str
    dlls: dict[str, list[str]]

    def plain_runtime(self) -> list[str]:
        """The C++ runtime libraries that the file asks for by their plain name."""
        return sorted(name for name in self.dlls if name.lower() in CPP_RUNTIME)


class _Sections:
    def __init__(self, data: bytes, table: int, count: int) -> None:
        self.data = data
        self.sections = [
            struct.unpack_from("<8sIIII", data, table + 40 * index)[1:]
            for index in range(count)
        ]

    def offset(self, rva: int) -> int | None:
        for size, address, raw_size, raw_offset in self.sections:
            if address <= rva < address + max(size, raw_size):
                return rva - address + raw_offset
        return None

    def text(self, rva: int) -> str:
        start = self.offset(rva)
        if start is None:
            return "?"
        end = self.data.index(b"\0", start)
        return self.data[start:end].decode("ascii", "replace")

    def names(self, rva: int, wide: bool) -> list[str]:
        found: list[str] = []
        position = self.offset(rva)
        width, fmt = (8, "<Q") if wide else (4, "<I")
        while position is not None and position + width <= len(self.data):
            value = struct.unpack_from(fmt, self.data, position)[0]
            position += width
            if not value:
                break
            if value >> (width * 8 - 1):
                found.append(f"#{value & 0xFFFF}")
            else:
                found.append(self.text((value & 0x7FFFFFFF) + 2))
        return found


def imports(data: bytes) -> PeImports | None:
    """The imports of a PE file, delayed ones included, or None if it is not one."""
    if data[:2] != b"MZ" or len(data) < 0x40:
        return None
    header = struct.unpack_from("<I", data, 0x3C)[0]
    if data[header : header + 4] != b"PE\0\0":
        return None
    count, optional_size = struct.unpack_from("<H12xH", data, header + 6)
    optional = header + 24
    wide = struct.unpack_from("<H", data, optional)[0] == _PE32_PLUS
    linker = f"{data[optional + 2]}.{data[optional + 3]:02d}"
    directories = optional + (112 if wide else 96)
    sections = _Sections(data, optional + optional_size, count)
    dlls: dict[str, list[str]] = {}
    # (directory, descriptor size, name field, lookup field, fallback field)
    for index, size, name_at, lookup_at, fallback_at in (
        (1, 20, 12, 0, 16),  # imports
        (13, 32, 4, 16, 12),  # delayed imports
    ):
        rva = struct.unpack_from("<I", data, directories + 8 * index)[0]
        position = sections.offset(rva) if rva else None
        while position is not None:
            descriptor = data[position : position + size]
            if len(descriptor) < size or not any(descriptor):
                break
            name = sections.text(struct.unpack_from("<I", descriptor, name_at)[0])
            lookup = struct.unpack_from("<I", descriptor, lookup_at)[0]
            lookup = lookup or struct.unpack_from("<I", descriptor, fallback_at)[0]
            dlls[name] = sections.names(lookup, wide)
            position += size
    return PeImports(linker=linker, dlls=dlls)


def file_version(data: bytes) -> str | None:
    """The file version from the version resource, such as ``14.52.37029.0``."""
    start = data.find(_VERSION_SIGNATURE)
    if start < 0 or start + 16 > len(data):
        return None
    high, low = struct.unpack_from("<II", data, start + 8)
    return f"{high >> 16}.{high & 0xFFFF}.{low >> 16}.{low & 0xFFFF}"


def plain_runtime_imports(folder: Path) -> dict[str, list[str]]:
    """Each module under ``folder`` that asks for the C++ runtime by name."""
    found: dict[str, list[str]] = {}
    for path in sorted(folder.rglob("*")):
        if path.suffix.lower() not in (".dll", ".pyd", ".exe") or not path.is_file():
            continue
        read = imports(path.read_bytes())
        if read and read.plain_runtime():
            found[path.relative_to(folder).as_posix()] = read.plain_runtime()
    return found


def build_pe(
    dlls: dict[str, list[str]],
    linker: tuple[int, int] = (14, 44),
    version: str | None = None,
) -> bytes:
    """A minimal 64-bit PE file that imports ``dlls``, for tests only."""
    base = 0x1000
    body = bytearray()
    names: dict[str, int] = {}

    def add(blob: bytes) -> int:
        while len(body) % 8:
            body.append(0)
        body.extend(blob)
        return base + len(body) - len(blob)

    descriptors = []
    for dll, functions in dlls.items():
        hints = [add(b"\0\0" + function.encode() + b"\0") for function in functions]
        thunks = add(b"".join(struct.pack("<Q", hint) for hint in hints) + bytes(8))
        names[dll] = add(dll.encode() + b"\0")
        descriptors.append((thunks, names[dll]))
    table = add(
        b"".join(struct.pack("<IIIII", t, 0, 0, n, t) for t, n in descriptors)
        + bytes(20)
    )
    if version:
        parts = [int(part) for part in version.split(".")]
        add(
            _VERSION_SIGNATURE
            + struct.pack(
                "<III", 0x10000, parts[0] << 16 | parts[1], parts[2] << 16 | parts[3]
            )
        )
    header = 0x40
    optional_size = 112 + 16 * 8
    sections_at = header + 24 + optional_size
    raw = 0x200
    image = bytearray(raw)
    image[:2] = b"MZ"
    struct.pack_into("<I", image, 0x3C, header)
    image[header : header + 4] = b"PE\0\0"
    struct.pack_into(
        "<HHIIIHH", image, header + 4, 0x8664, 1, 0, 0, 0, optional_size, 0
    )
    optional = header + 24
    struct.pack_into("<HBB", image, optional, _PE32_PLUS, *linker)
    struct.pack_into("<II", image, optional + 112 + 8, table, 20 * (len(dlls) + 1))
    struct.pack_into(
        "<8sIIII", image, sections_at, b".idata", len(body), base, len(body), raw
    )
    return bytes(image + body)
