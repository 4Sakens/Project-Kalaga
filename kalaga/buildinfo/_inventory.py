"""Inventory a dump by observed prefix, then preflight its declared executable."""

from __future__ import annotations

import os
import hashlib
import stat as stat_module
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .. import gamefs
from ._common import InspectError, PREFIX_BYTES, RDS5_MAGIC, RPF9_MAGIC
from ._pe import PeInfo, classify_imports, parse_pe, quick_pe_kind

HASH_CHUNK = 1 << 20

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
    return bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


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
