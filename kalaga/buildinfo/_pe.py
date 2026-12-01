"""Bounded PE32/PE32+ parsing and the static import classification."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ._common import InspectError, _read_at, _u16, _u32, _u64

# IMAGE_FILE_HEADER.Characteristics
IMAGE_FILE_DLL = 0x2000
# IMAGE_SCN_MEM_EXECUTE
IMAGE_SCN_MEM_EXECUTE = 0x2000_0000

MACHINES = {0x014C: "x86", 0x8664: "x64", 0x01C4: "arm", 0xAA64: "arm64"}
SUBSYSTEMS = {1: "native", 2: "windows-gui", 3: "windows-console", 10: "efi"}

# Entry points the runtime may reach through the Xbox platform, plus the API
# sets Windows resolves itself.  A dump DLL is matched by base name.
# Console-only modules the VIctory-RDNA HLE implements (`crates/victory-hle`
# registers these names, checked 2026-12-01).  They are not in the dump and
# must not be reported as missing: the compatibility layer supplies them.
CONSOLE_DLLS = frozenset(
    {
        "acphal.dll",
        "chad.dll",
        "d3d12_xs.dll",
        "gameinput.dll",
        "xapu.dll",
        "xcrdapi.dll",
        "xg_xs.dll",
        "xgameruntime.dll",
        "xmem.dll",
    }
)

SYSTEM_DLLS = frozenset(
    {
        "advapi32.dll", "bcrypt.dll", "cfgmgr32.dll", "combase.dll", "comctl32.dll",
        "comdlg32.dll", "crypt32.dll", "d3d11.dll", "d3d12.dll", "dbghelp.dll",
        "dcomp.dll", "dinput8.dll", "dwmapi.dll", "dxgi.dll", "dxva2.dll",
        "gdi32.dll", "gdiplus.dll", "iphlpapi.dll", "kernel32.dll", "kernelbase.dll",
        "mfplat.dll", "mfreadwrite.dll", "msacm32.dll", "msvcrt.dll", "mswsock.dll",
        "ncrypt.dll", "normaliz.dll", "ntdll.dll", "ole32.dll", "oleaut32.dll",
        "powrprof.dll", "profapi.dll", "propsys.dll", "psapi.dll", "rpcrt4.dll",
        "secur32.dll", "setupapi.dll", "shcore.dll", "shell32.dll", "shlwapi.dll",
        "user32.dll", "userenv.dll", "usp10.dll", "uxtheme.dll", "version.dll",
        "winhttp.dll", "wininet.dll", "winmm.dll", "wintrust.dll", "ws2_32.dll",
        "wtsapi32.dll", "xaudio2_8.dll", "xaudio2_9.dll", "xinput1_3.dll",
        "xinput1_4.dll", "xinput9_1_0.dll",
    }
)


@dataclass
class PeSection:
    name: str
    virtual_size: int
    virtual_address: int
    raw_size: int
    raw_ptr: int
    characteristics: int

    @property
    def executable(self) -> bool:
        return bool(self.characteristics & IMAGE_SCN_MEM_EXECUTE)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "virtual_size": self.virtual_size,
            "virtual_address": self.virtual_address,
            "raw_size": self.raw_size,
            "raw_ptr": self.raw_ptr,
            "characteristics": f"0x{self.characteristics:08x}",
            "executable": self.executable,
        }


@dataclass
class PeInfo:
    machine: int = 0
    is_dll: bool = False
    has_exec_section: bool = False
    entry_in_executable_section: bool = False
    entry_rva: int = 0
    subsystem: int = 0
    timestamp: int = 0
    image_base: int = 0
    size_of_image: int = 0
    characteristics: int = 0
    optional_magic: int = 0
    sections: list[PeSection] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)

    @property
    def machine_name(self) -> str:
        return MACHINES.get(self.machine, f"0x{self.machine:04x}")

    @property
    def subsystem_name(self) -> str:
        return SUBSYSTEMS.get(self.subsystem, f"0x{self.subsystem:04x}")

    def to_dict(self) -> dict:
        return {
            "machine": f"0x{self.machine:04x}",
            "machine_name": self.machine_name,
            "is_dll": self.is_dll,
            "has_executable_section": self.has_exec_section,
            "entry_in_executable_section": self.entry_in_executable_section,
            "entry_rva": self.entry_rva,
            "subsystem": self.subsystem,
            "subsystem_name": self.subsystem_name,
            "timestamp": self.timestamp,
            "image_base": self.image_base,
            "size_of_image": self.size_of_image,
            "characteristics": f"0x{self.characteristics:04x}",
            "optional_magic": f"0x{self.optional_magic:03x}",
            "sections": [section.to_dict() for section in self.sections],
            "imports": self.imports,
        }


def _rva_to_offset(sections: list[PeSection], size_of_headers: int, rva: int) -> int | None:
    if rva < size_of_headers:
        return rva
    for section in sections:
        span = max(section.virtual_size, section.raw_size)
        if section.virtual_address <= rva < section.virtual_address + span:
            delta = rva - section.virtual_address
            if delta < section.raw_size:
                return section.raw_ptr + delta
            return None
    return None


def parse_pe(path: Path, *, imports: bool = True) -> PeInfo:
    """Parse DOS/COFF/optional headers, sections and import names, bounded.

    Nothing is loaded or executed; only the header ranges needed are read.
    """

    size = path.stat().st_size
    info = PeInfo()
    with open(path, "rb") as handle:
        dos = _read_at(handle, 0, 64)
        if len(dos) < 64 or not dos.startswith(b"MZ"):
            raise InspectError("MZ signature absent")
        lf = _u32(dos, 0x3C)
        if lf < 64 or lf > 1 << 20 or lf + 24 > size:
            raise InspectError("invalid e_lfanew")
        nt = _read_at(handle, lf, 24)
        if len(nt) < 24 or nt[:4] != b"PE\0\0":
            raise InspectError("PE signature absent")
        info.machine = _u16(nt, 4)
        section_count = _u16(nt, 6)
        info.timestamp = _u32(nt, 8)
        optional_size = _u16(nt, 20)
        info.characteristics = _u16(nt, 22)
        if section_count > 96 or optional_size > 1024 or optional_size < 2:
            raise InspectError("unreasonable PE header counts")
        optional = _read_at(handle, lf + 24, optional_size)
        if len(optional) < optional_size:
            raise InspectError("truncated optional header")
        magic = _u16(optional, 0)
        if magic == 0x10B:
            pe32plus, directory_offset, count_offset = False, 96, 92
        elif magic == 0x20B:
            pe32plus, directory_offset, count_offset = True, 112, 108
        else:
            raise InspectError(f"unsupported optional-header magic 0x{magic:04x}")
        info.optional_magic = magic
        if optional_size < (112 if pe32plus else 96):
            raise InspectError("truncated optional header")
        info.entry_rva = _u32(optional, 16)
        info.image_base = _u64(optional, 24) if pe32plus else _u32(optional, 28)
        info.size_of_image = _u32(optional, 56)
        size_of_headers = _u32(optional, 60)
        info.subsystem = _u16(optional, 68)
        info.is_dll = bool(info.characteristics & IMAGE_FILE_DLL)

        table = _read_at(handle, lf + 24 + optional_size, section_count * 40)
        if len(table) < section_count * 40:
            raise InspectError("truncated section table")
        for index in range(section_count):
            base = index * 40
            name = table[base : base + 8].split(b"\0", 1)[0].decode("latin-1", "replace")
            info.sections.append(
                PeSection(
                    name=name,
                    virtual_size=_u32(table, base + 8),
                    virtual_address=_u32(table, base + 12),
                    raw_size=_u32(table, base + 16),
                    raw_ptr=_u32(table, base + 20),
                    characteristics=_u32(table, base + 36),
                )
            )
        info.has_exec_section = any(section.executable for section in info.sections)
        if info.entry_rva:
            for section in info.sections:
                if (
                    section.virtual_address
                    <= info.entry_rva
                    < section.virtual_address + max(section.virtual_size, section.raw_size)
                ):
                    info.entry_in_executable_section = section.executable
                    break

        if imports:
            directories = _u32(optional, count_offset)
            if directories > 1 and optional_size >= directory_offset + 16:
                import_rva = _u32(optional, directory_offset + 8)
                import_size = _u32(optional, directory_offset + 12)
                if import_rva and import_size:
                    offset = _rva_to_offset(info.sections, size_of_headers, import_rva)
                    if offset is not None and offset + 20 <= size:
                        descriptors = _read_at(handle, offset, min(import_size, 20 * 64))
                        for index in range(len(descriptors) // 20):
                            entry = descriptors[index * 20 : index * 20 + 20]
                            name_rva = _u32(entry, 12)
                            original = _u32(entry, 0)
                            first = _u32(entry, 16)
                            if not (name_rva or original or first):
                                break
                            name_offset = _rva_to_offset(info.sections, size_of_headers, name_rva)
                            if name_offset is None or name_offset + 2 > size:
                                continue
                            raw = _read_at(handle, name_offset, 256)
                            name = raw.split(b"\0", 1)[0].decode("latin-1", "replace")
                            if name and name not in info.imports:
                                info.imports.append(name)
    return info


def quick_pe_kind(path: Path) -> str:
    """Executable, DLL, or a PE whose entry point is not in executable code."""

    try:
        info = parse_pe(path, imports=False)
    except (OSError, InspectError):
        return "pe-no-entry"
    if info.is_dll:
        return "pe-dll"
    if not info.entry_in_executable_section:
        return "pe-no-entry"
    return "pe-executable"


def is_system_dll(name: str) -> bool:
    base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    return base in SYSTEM_DLLS or base.startswith(("api-ms-win-", "ext-ms-"))


def is_console_dll(name: str) -> bool:
    return name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower() in CONSOLE_DLLS


def classify_imports(imports: list[str], dump_dlls: set[str]) -> tuple[list[str], list[str]]:
    """Which imports are genuinely missing, and which the console layer supplies."""

    provided = {name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower() for name in dump_dlls}
    missing: list[str] = []
    console: list[str] = []
    for name in imports:
        base = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
        if not base or base in provided or is_system_dll(base):
            continue
        (console if base in CONSOLE_DLLS else missing).append(name)
    return missing, console


def missing_dependencies(imports: list[str], dump_dlls: set[str]) -> list[str]:
    """Imports the dump does not provide and neither Windows nor the console layer does."""

    missing, _console = classify_imports(imports, dump_dlls)
    return missing
