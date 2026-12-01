"""The 64-byte RPF9 header profile, without claiming a decryption."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from ._common import PREFIX_BYTES, RPF9_MAGIC, _read_at, _u32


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
