"""Schema, magics and bounded little-endian reads shared by the inspector."""

from __future__ import annotations

import struct

SCHEMA = "kalaga-build-inspection/1"
TOOL = "Project Kalaga"

RPF9_MAGIC = b"9FPR"
RDS5_MAGIC = b"RDS5"
PREFIX_BYTES = 64


class InspectError(Exception):
    """A file could not be read as the format its prefix promises."""


def _read_at(handle, offset: int, length: int) -> bytes:
    handle.seek(offset)
    return handle.read(length)


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]
