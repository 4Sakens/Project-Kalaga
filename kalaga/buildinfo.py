"""Inventory and structural validation of an unpacked Xbox build, read-only.

``gamefs.scan`` answers "is this the dump we expect, and do its archives start
with RPF9?" in a directory walk and two dozen tiny reads.  This module answers
the next questions a failed or partial extraction raises:

* what is actually in the folder, by observed prefix rather than by name;
* what the 64-byte RPF9 header says, and which region is a catalog candidate;
* what a PE file is (machine, entry point, sections, imports), without
  executing it;
* whether the executable the manifest declares is present and plausible, and
  which of its imports the dump does not provide;
* how one extraction differs from the last one.

The method follows ``kry-vex-gta/XBOX-Inspector`` 0.3.0 (MIT): prefix
classification, the RPF9 header profile, bounded PE intake and a static
preflight.  The implementation here is independent Python written for Kalaga's
glue layer; no Rust source was copied.  As in that tool, an RPF9 catalog is
never claimed to be decrypted: high entropy is not evidence of encryption, and
an unparsed catalog is reported as ``ENCRYPTED_OR_UNRESOLVED``.

Every read is bounded and the source tree is opened read-only.  Reports are
written only outside the inspected root (``write_report`` enforces it).
"""

from __future__ import annotations

import hashlib
import json
import os
import stat as stat_module
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from . import gamefs

SCHEMA = "kalaga-build-inspection/1"
TOOL = "Project Kalaga"

RPF9_MAGIC = b"9FPR"
RDS5_MAGIC = b"RDS5"
PREFIX_BYTES = 64
HASH_CHUNK = 1 << 20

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

KIND_LABELS = {
    "rpf9": "RPF9 container",
    "rds5": "RDS5 texture store",
    "pe-dll": "PE DLL",
    "pe-executable": "PE executable",
    "pe-no-entry": "PE without an executable entry",
    "xvd": "XVD disk image",
    "registry-hive": "Registry hive",
    "pri": "PRI resources",
    "png": "PNG image",
    "xml": "XML text",
    "bink": "Bink video",
    "empty": "Empty file",
    "unknown": "Unknown",
}

CATALOG_STATE = {
    "rpf9": "ENCRYPTED_OR_UNRESOLVED",
    "rds5": "OPEN_SIGNATURE_ONLY",
    "pe-dll": "OPEN_PE",
    "pe-executable": "OPEN_PE",
    "pe-no-entry": "OPEN_PE",
    "xvd": "UNRESOLVED",
    "registry-hive": "OPEN_FORMAT",
    "pri": "OPEN_FORMAT",
    "png": "OPEN_FORMAT",
    "xml": "OPEN_FORMAT",
    "bink": "OPEN_FORMAT",
    "empty": "EMPTY",
    "unknown": "UNRESOLVED",
}


class InspectError(Exception):
    """A file could not be read as the format its prefix promises."""


# ---------------------------------------------------------------------------
# Small bounded reads


def _read_at(handle, offset: int, length: int) -> bytes:
    handle.seek(offset)
    return handle.read(length)


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_or_none(path: Path) -> str | None:
    try:
        return sha256_file(path)
    except OSError:
        return None


def _is_link(path: Path) -> bool:
    """True for a symlink or a Windows reparse point (a junction included)."""

    try:
        info = os.lstat(path)
    except OSError:
        return False
    if stat_module.S_ISLNK(info.st_mode):
        return True
    return bool(getattr(info, "st_file_attributes", 0) & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


# ---------------------------------------------------------------------------
# Classification


def classify_prefix(prefix: bytes, suffix: str) -> str:
    """Classify by observed bytes; a PE is refined by :func:`parse_pe`."""

    if not prefix:
        return "empty"
    if prefix.startswith(RPF9_MAGIC):
        return "rpf9"
    if prefix.startswith(RDS5_MAGIC):
        return "rds5"
    if prefix.startswith(b"MZ"):
        return "pe-no-entry"  # until the headers say otherwise
    if prefix.startswith(b"regf"):
        return "registry-hive"
    if prefix.startswith(b"mrm_pri2"):
        return "pri"
    if prefix.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if prefix.startswith((b"KB2j", b"KB2n")):
        return "bink"
    text = prefix.removeprefix(b"\xef\xbb\xbf")
    if text.startswith((b"<?xml", b"<Package", b"<Game", b"<Identity", b"<AppxManifest")):
        return "xml"
    if suffix == "xvd":
        return "xvd"
    return "unknown"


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


# ---------------------------------------------------------------------------
# RPF9


@dataclass
class Rpf9Header:
    rel: str
    file_size: int
    header_sha256: str = ""
    word_04: int = 0
    word_08: int = 0
    word_0c: int = 0
    word_18: int = 0
    word_1c: int = 0
    variant_2c: str = ""
    catalog_region: tuple[int, int] | None = None
    status: str = "INVALID_HEADER"

    def to_dict(self) -> dict:
        return {
            "rel": self.rel,
            "file_size": self.file_size,
            "header_sha256": self.header_sha256,
            "word_04": self.word_04,
            "word_08": self.word_08,
            "word_0c": self.word_0c,
            "word_18": self.word_18,
            "word_1c": self.word_1c,
            "variant_2c_hex": self.variant_2c,
            "catalog_region": list(self.catalog_region) if self.catalog_region else None,
            "status": self.status,
        }


def read_rpf9(path: Path, rel: str | None = None) -> Rpf9Header:
    """The 64-byte RPF9 header profile; never a decryption claim."""

    size = path.stat().st_size
    header = Rpf9Header(rel=rel or path.name, file_size=size)
    with open(path, "rb") as handle:
        raw = _read_at(handle, 0, PREFIX_BYTES)
    if len(raw) < PREFIX_BYTES:
        header.status = "TRUNCATED_FILE"
        return header
    if not raw.startswith(RPF9_MAGIC):
        header.status = "UNSUPPORTED_FORMAT"
        return header
    header.header_sha256 = hashlib.sha256(raw).hexdigest()
    header.word_04 = _u32(raw, 0x04)
    header.word_08 = _u32(raw, 0x08)
    header.word_0c = _u32(raw, 0x0C)
    header.word_18 = _u32(raw, 0x18)
    header.word_1c = _u32(raw, 0x1C)
    header.variant_2c = raw[0x2C:0x30].hex(" ")
    region_ok = 64 < header.word_04 < size and header.word_04 % 16 == 0
    if region_ok:
        header.catalog_region = (64, header.word_04)
        header.status = "ENCRYPTED_OR_UNRESOLVED"
    return header


# ---------------------------------------------------------------------------
# PE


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


# ---------------------------------------------------------------------------
# Inventory and preflight


@dataclass
class FileEntry:
    rel: str
    size: int
    mtime_ns: int = 0
    kind: str = "unknown"
    catalog_state: str = "UNRESOLVED"
    prefix_hex: str = ""
    note: str | None = None
    sha256: str | None = None

    @property
    def label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)

    def to_dict(self) -> dict:
        payload = {
            "source_path": self.rel,
            "source_size": self.size,
            "mtime_ns": self.mtime_ns,
            "file_type": self.kind,
            "file_type_label": self.label,
            "catalog_state": self.catalog_state,
            "prefix_hex": self.prefix_hex,
        }
        if self.note:
            payload["note"] = self.note
        if self.sha256:
            payload["source_sha256"] = self.sha256
        return payload


@dataclass
class Preflight:
    declared_executable: str = ""
    executable_found: bool = False
    executable_path: str = ""
    pe: PeInfo | None = None
    missing_dependencies: list[str] = field(default_factory=list)
    platform_dependencies: list[str] = field(default_factory=list)
    launch_ready: bool = False
    blockers: list[str] = field(default_factory=list)
    status: str = "not_tested"

    def to_dict(self) -> dict:
        return {
            "declared_executable": self.declared_executable or None,
            "executable_found": self.executable_found,
            "executable_path": self.executable_path or None,
            "pe_static": self.pe.to_dict() if self.pe else None,
            "missing_dependencies": self.missing_dependencies,
            "platform_dependencies": self.platform_dependencies,
            "launch_ready": self.launch_ready,
            "blockers": self.blockers,
            "compatibility_layer_status": self.status,
        }


def declared_executable(root: Path) -> str:
    """The executable named by ``MicrosoftGame.Config`` or the appx manifest."""

    identity = gamefs.read_identity(root)
    if identity.executable:
        return identity.executable
    for name in ("appxmanifest.xml", "AppxManifest.xml"):
        manifest = root / name
        if not manifest.is_file():
            continue
        try:
            tree = ET.fromstring(manifest.read_bytes().lstrip(b"\xef\xbb\xbf"))
        except (OSError, ET.ParseError):
            continue
        for element in tree.iter():
            if element.tag.rsplit("}", 1)[-1] == "Application" and element.get("Executable"):
                return (element.get("Executable") or "").strip()
    return ""


def preflight(root: Path, files: list[FileEntry]) -> Preflight:
    result = Preflight()
    result.declared_executable = declared_executable(root)
    if not result.declared_executable:
        result.blockers.append("no executable declared by MicrosoftGame.Config or appxmanifest.xml")
        return result
    by_name = {entry.rel.lower(): entry for entry in files}
    entry = by_name.get(result.declared_executable.replace("\\", "/").lower())
    if entry is None:
        result.blockers.append(
            f"the manifest declares {result.declared_executable}, which is not in the folder"
        )
        return result
    result.executable_found = True
    result.executable_path = entry.rel
    if entry.kind == "empty":
        result.blockers.append(f"{entry.rel} is zero bytes")
        return result
    try:
        pe = parse_pe(root / entry.rel)
    except (OSError, InspectError) as exc:
        result.blockers.append(f"static PE parse failed: {exc}")
        return result
    result.pe = pe
    if pe.machine != 0x8664:
        result.blockers.append(
            f"PE machine {pe.machine_name} is not x64 (Scarlett titles are 0x8664)"
        )
    if pe.is_dll:
        result.blockers.append("the declared executable is a DLL")
    elif not pe.entry_in_executable_section:
        result.blockers.append("the PE entry point is not in executable code")
    dump_dlls = {entry.rel for entry in files if entry.kind == "pe-dll"}
    result.missing_dependencies, result.platform_dependencies = classify_imports(
        pe.imports, dump_dlls
    )
    if result.missing_dependencies:
        result.blockers.append(
            "imports the dump does not provide: " + ", ".join(result.missing_dependencies)
        )
    result.launch_ready = not result.blockers
    # Static checks cannot prove a launch; only a permitted run can.
    result.status = (
        "static_checks_passed: a launch also needs a permitted run through the "
        "compatibility layer"
        if result.launch_ready
        else "static_checks_blocked"
    )
    return result


@dataclass
class BuildReport:
    root: Path
    identity: gamefs.GameIdentity
    files: list[FileEntry]
    preflight: Preflight
    issues: list[gamefs.Issue] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    archives: list[Rpf9Header] = field(default_factory=list)

    @property
    def file_count(self) -> int:
        return len(self.files)

    @property
    def logical_bytes(self) -> int:
        return sum(entry.size for entry in self.files)

    @property
    def ok(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    def by_kind(self) -> dict[str, dict[str, int]]:
        totals: dict[str, dict[str, int]] = {}
        for entry in self.files:
            bucket = totals.setdefault(entry.kind, {"files": 0, "bytes": 0})
            bucket["files"] += 1
            bucket["bytes"] += entry.size
        return dict(sorted(totals.items()))

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "tool": TOOL,
            "source_root": str(self.root),
            "ok": self.ok,
            "file_count": self.file_count,
            "logical_bytes": self.logical_bytes,
            "identity": {
                "title_id": self.identity.title_id,
                "version": self.identity.version,
                "name": self.identity.name,
                "publisher": self.identity.publisher,
                "executable": self.identity.executable,
                "store_id": self.identity.store_id,
                "package_name": self.identity.package_name,
            },
            "resource_totals": self.by_kind(),
            "runtime_preflight": self.preflight.to_dict(),
            "files": [entry.to_dict() for entry in self.files],
            "rpf9": [header.to_dict() for header in self.archives],
            "issues": [
                {"severity": issue.severity, "code": issue.code, "detail": issue.detail}
                for issue in self.issues
            ],
            "notes": self.notes,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Build inspection",
            "",
            f"- folder: `{self.root}`",
            f"- identity: {self.identity.name or 'unknown'} "
            f"({self.identity.title_id or 'no title id'}, {self.identity.version or 'no version'})",
            f"- files: {self.file_count} ({human_bytes(self.logical_bytes)})",
            f"- result: {'OK' if self.ok else 'problems found'}",
            "",
            "## Preflight",
            "",
            "| | |",
            "|---|---|",
            f"| declared executable | `{self.preflight.declared_executable or '-'}` |",
            f"| found | {'yes' if self.preflight.executable_found else 'no'} |",
        ]
        pe = self.preflight.pe
        if pe:
            lines.extend(
                [
                    f"| machine | {pe.machine_name} |",
                    f"| kind | {'DLL' if pe.is_dll else 'executable'} |",
                    f"| subsystem | {pe.subsystem_name} |",
                    f"| entry RVA | 0x{pe.entry_rva:x} "
                    f"({'executable section' if pe.entry_in_executable_section else 'not executable'}) |",
                    f"| sections | {len(pe.sections)} |",
                    f"| imports | {len(pe.imports)} |",
                ]
            )
        lines.append(f"| launch ready (static) | {'yes' if self.preflight.launch_ready else 'no'} |")
        if self.preflight.blockers:
            lines.extend(["", "Blockers:", ""])
            lines.extend(f"- {blocker}" for blocker in self.preflight.blockers)
        lines.extend(["", "## Contents", "", "| Kind | Files | Bytes |", "|---|---:|---:|"])
        for kind, totals in self.by_kind().items():
            lines.append(f"| {KIND_LABELS.get(kind, kind)} | {totals['files']} | {totals['bytes']:,} |")
        if self.archives:
            lines.extend(
                [
                    "",
                    "## RPF9 headers",
                    "",
                    "| Archive | Bytes | Header SHA-256 | Catalog candidate | Status |",
                    "|---|---:|---|---|---|",
                ]
            )
            for header in self.archives:
                region = (
                    f"{header.catalog_region[0]:#x}..{header.catalog_region[1]:#x}"
                    if header.catalog_region
                    else "-"
                )
                lines.append(
                    f"| `{header.rel}` | {header.file_size:,} | `{header.header_sha256[:16]}` "
                    f"| {region} | {header.status} |"
                )
        if self.issues:
            lines.extend(["", "## Issues", "", "| Severity | Code | Detail |", "|---|---|---|"])
            for issue in self.issues:
                lines.append(f"| {issue.severity} | `{issue.code}` | {issue.detail} |")
        if self.notes:
            lines.extend(["", "## Notes", ""])
            lines.extend(f"- {note}" for note in self.notes)
        lines.append("")
        return "\n".join(lines)

    def summary(self) -> str:
        """The few lines `kalaga inspect` prints: identity, size, preflight, issues."""
        lines = [
            f"build      : {self.root}",
            f"identity   : {self.identity.name or 'unknown'} "
            f"(id={self.identity.title_id or '-'} version={self.identity.version or '-'})",
            f"files      : {self.file_count}  ({human_bytes(self.logical_bytes)})",
        ]
        kinds = ", ".join(
            f"{KIND_LABELS.get(kind, kind)} {totals['files']}"
            for kind, totals in self.by_kind().items()
        )
        if kinds:
            lines.append(f"types      : {kinds}")
        pe = self.preflight.pe
        if self.preflight.executable_found:
            shape = "not parsed"
            if pe:
                where = "in" if pe.entry_in_executable_section else "outside"
                shape = (
                    f"{pe.machine_name} {'DLL' if pe.is_dll else 'executable'}, "
                    f"entry 0x{pe.entry_rva:x} {where} executable code"
                )
            verdict = "ready (static only)" if self.preflight.launch_ready else "blocked"
            lines.append(f"preflight  : {self.preflight.executable_path} found; {shape}; {verdict}")
        else:
            declared = self.preflight.declared_executable or "no executable declared"
            lines.append(f"preflight  : {declared} not found")
        errors = sum(1 for issue in self.issues if issue.severity == "error")
        lines.append(f"issues     : {errors} error(s), {len(self.issues) - errors} warning(s)")
        return "\n".join(lines)


def inventory(root: Path, *, hash_all: bool = False) -> tuple[list[FileEntry], list[gamefs.Issue]]:
    """Walk *root* without following links and classify every file."""

    files: list[FileEntry] = []
    issues: list[gamefs.Issue] = []
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            entries = list(os.scandir(directory))
        except OSError as exc:
            issues.append(gamefs.Issue("warn", "unreadable-directory", f"{directory}: {exc}"))
            continue
        for entry in entries:
            path = Path(entry.path)
            rel = path.relative_to(root).as_posix()
            if _is_link(path):
                files.append(
                    FileEntry(rel=rel, size=0, kind="unknown", catalog_state="SKIPPED_LINK",
                              note="link or reparse point skipped")
                )
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                info = entry.stat(follow_symlinks=False)
            except OSError as exc:
                issues.append(gamefs.Issue("warn", "unreadable-file", f"{rel}: {exc}"))
                continue
            try:
                with open(path, "rb") as handle:
                    prefix = handle.read(PREFIX_BYTES)
            except OSError as exc:
                issues.append(gamefs.Issue("warn", "unreadable-file", f"{rel}: {exc}"))
                prefix = b""
            kind = classify_prefix(prefix, path.suffix.lower().lstrip("."))
            if kind == "pe-no-entry":
                kind = quick_pe_kind(path)
            files.append(
                FileEntry(
                    rel=rel,
                    size=info.st_size,
                    mtime_ns=getattr(info, "st_mtime_ns", 0),
                    kind=kind,
                    catalog_state=CATALOG_STATE.get(kind, "UNRESOLVED"),
                    prefix_hex=prefix[:16].hex(" "),
                    sha256=_hash_or_none(path) if hash_all else None,
                )
            )
    files.sort(key=lambda item: item.rel.lower())
    return files, issues


def inspect(root: str | os.PathLike, *, hash_all: bool = False) -> BuildReport:
    """Inventory *root* and validate its structure; never writes to it."""

    base = Path(root)
    if not base.is_dir():
        raise InspectError(f"not a folder: {base}")
    report = BuildReport(root=base, identity=gamefs.read_identity(base), files=[], preflight=Preflight())
    report.files, report.issues = inventory(base, hash_all=hash_all)
    report.preflight = preflight(base, report.files)

    archives = []
    for entry in report.files:
        if entry.kind != "rpf9":
            continue
        try:
            header = read_rpf9(base / entry.rel, entry.rel)
        except OSError as exc:
            report.issues.append(gamefs.Issue("warn", "unreadable-file", f"{entry.rel}: {exc}"))
            continue
        archives.append(header)
        if header.status in {"TRUNCATED_FILE", "INVALID_HEADER", "UNSUPPORTED_FORMAT"}:
            report.issues.append(
                gamefs.Issue("error", "bad-archive-header", f"{entry.rel}: {header.status}")
            )
    report.archives = archives

    empty = [entry for entry in report.files if entry.size == 0 and entry.kind == "empty"]
    for entry in empty:
        report.issues.append(gamefs.Issue("warn", "empty-file", f"{entry.rel} is zero bytes"))
    if not archives:
        report.issues.append(gamefs.Issue("error", "no-archives", "no RPF9 archive found"))

    seen: dict[str, str] = {}
    for entry in report.files:
        key = entry.rel.lower()
        if key in seen and seen[key] != entry.rel:
            report.issues.append(
                gamefs.Issue("warn", "case-collision", f"{seen[key]} and {entry.rel} differ only by case")
            )
        seen.setdefault(key, entry.rel)

    if report.identity.title_id and not report.identity.executable:
        report.issues.append(
            gamefs.Issue("warn", "no-declared-executable", "MicrosoftGame.Config names no executable")
        )
    if not report.preflight.executable_found:
        report.issues.append(
            gamefs.Issue(
                "error",
                "exe-missing",
                report.preflight.blockers[0]
                if report.preflight.blockers
                else "declared executable not found",
            )
        )
    elif not report.preflight.launch_ready:
        report.issues.append(
            gamefs.Issue("error", "preflight-blocked", "; ".join(report.preflight.blockers))
        )

    notes = [
        "RPF9 catalogs are not parsed: the 64-byte header and the candidate catalog "
        "region are reported, and no encryption is claimed.",
        "RDS5 texture stores are identified by signature only; their tables are not decoded.",
        "Console-only imports (xmem.dll, d3d12_xs.dll and the rest the HLE registers) "
        "are listed separately: the compatibility layer supplies them, not the dump.",
        "A static preflight cannot prove a launch: status stays static_checks_* until a "
        "permitted run through the compatibility layer succeeds.",
    ]
    if hash_all:
        notes.append("Every file was hashed with SHA-256 (slow on a 200 GiB dump).")
    report.notes = notes
    return report


# ---------------------------------------------------------------------------
# Comparing two runs


def diff_reports(previous: dict, current: dict) -> dict:
    """What changed between two inspection reports, and whether it looks partial."""

    for label, report in (("previous", previous), ("current", current)):
        if not isinstance(report, dict) or report.get("schema") != SCHEMA:
            schema = report.get("schema") if isinstance(report, dict) else None
            raise InspectError(f"{label} report is not {SCHEMA}: {schema!r}")

    def index(report: dict) -> dict[str, dict]:
        entries = report.get("files")
        if not isinstance(entries, list):
            raise InspectError("report has no files list")
        found: dict[str, dict] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise InspectError("report file entry is not an object")
            path, size = entry.get("source_path"), entry.get("source_size")
            if not isinstance(path, str) or not isinstance(size, int):
                raise InspectError("report file entry lacks source_path/source_size")
            found[path.lower()] = entry
        return found

    old, new = index(previous), index(current)
    added = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    grown, shrunk, rekind, rewritten = [], [], [], []
    for key in sorted(old.keys() & new.keys()):
        before, after = old[key], new[key]
        if before["source_size"] != after["source_size"]:
            item = {
                "source_path": after["source_path"],
                "before": before["source_size"],
                "after": after["source_size"],
            }
            (grown if after["source_size"] > before["source_size"] else shrunk).append(item)
        elif (
            before.get("source_sha256")
            and after.get("source_sha256")
            and before["source_sha256"] != after["source_sha256"]
        ):
            # Same bytes on disk by size, different content: a hash pass sees it.
            rewritten.append(
                {
                    "source_path": after["source_path"],
                    "before": before["source_sha256"],
                    "after": after["source_sha256"],
                }
            )
        if before.get("file_type") != after.get("file_type"):
            rekind.append(
                {
                    "source_path": after["source_path"],
                    "before": before.get("file_type"),
                    "after": after.get("file_type"),
                }
            )
    def headers(report: dict) -> dict[str, str]:
        items = report.get("rpf9", [])
        if not isinstance(items, list):
            raise InspectError("report rpf9 is not a list")
        found: dict[str, str] = {}
        for item in items:
            if not isinstance(item, dict):
                raise InspectError("report rpf9 entry is not an object")
            rel, sha = item.get("rel"), item.get("header_sha256")
            if not isinstance(rel, str) or not isinstance(sha, str):
                raise InspectError("report rpf9 entry lacks rel/header_sha256")
            found[rel.lower()] = sha
        return found

    before_headers = headers(previous)
    after_headers = headers(current)
    header_changed = sorted(
        key
        for key in before_headers.keys() & after_headers.keys()
        if before_headers[key] != after_headers[key]
    )
    return {
        "schema": "kalaga-build-inspection-diff/1",
        "previous_root": previous.get("source_root"),
        "current_root": current.get("source_root"),
        "added": [new[key]["source_path"] for key in added],
        "removed": [old[key]["source_path"] for key in removed],
        "grown": grown,
        "shrunk": shrunk,
        "hash_changed": rewritten,
        "reclassified": rekind,
        "archive_header_changed": header_changed,
        "files_before": len(old),
        "files_after": len(new),
        # Removed or shrunken files are what a half-finished copy looks like.
        "looks_incomplete": bool(removed or shrunk),
        "complete": not (removed or shrunk),
    }


# ---------------------------------------------------------------------------
# Writing


def write_report(report: BuildReport, path: str | os.PathLike, *, markdown: bool = False) -> Path:
    """Write a report outside the inspected tree (the source stays read-only)."""

    target = Path(path)
    try:
        root = report.root.resolve()
        if target.resolve().is_relative_to(root):
            raise InspectError(f"refusing to write inside the inspected folder: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if markdown:
            target.write_text(report.to_markdown(), encoding="utf-8")
        else:
            target.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise InspectError(f"cannot write {target}: {exc}") from exc
    return target


def human_bytes(count: int) -> str:
    value = float(count)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{count} B"  # pragma: no cover
