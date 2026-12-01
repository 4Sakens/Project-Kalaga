"""Names, bounded reads and formatting shared by the build inspector."""

from __future__ import annotations

import hashlib
import os
import stat as stat_module
import struct
from pathlib import Path

SCHEMA = "kalaga-build-inspection/1"
TOOL = "Project Kalaga"

RPF9_MAGIC = b"9FPR"
RDS5_MAGIC = b"RDS5"
PREFIX_BYTES = 64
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
    return bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def human_bytes(count: int) -> str:
    value = float(count)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{count} B"  # pragma: no cover
