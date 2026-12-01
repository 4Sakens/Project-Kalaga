"""Inventory and structural validation of an unpacked Xbox build, read-only.

``gamefs.scan`` answers "is this the dump we expect, and do its archives start
with RPF9?" in a directory walk and two dozen tiny reads.  This package answers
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

The implementation is split by concern: PE parsing (``_pe``), RPF9 profiling
(``_rpf9``), inventory and preflight (``_inventory``), report rendering
(``_report``), diffing (``_diff``) and orchestration (``_inspect``).  This
module re-exports the public names those modules define.
"""

from __future__ import annotations

from ._common import (
    CATALOG_STATE,
    HASH_CHUNK,
    KIND_LABELS,
    PREFIX_BYTES,
    RDS5_MAGIC,
    RPF9_MAGIC,
    SCHEMA,
    TOOL,
    InspectError,
    human_bytes,
    sha256_file,
)
from ._diff import diff_reports
from ._inspect import inspect
from ._inventory import (
    FileEntry,
    Preflight,
    classify_prefix,
    declared_executable,
    inventory,
    preflight,
)
from ._pe import (
    CONSOLE_DLLS,
    IMAGE_FILE_DLL,
    IMAGE_SCN_MEM_EXECUTE,
    MACHINES,
    SUBSYSTEMS,
    SYSTEM_DLLS,
    PeInfo,
    PeSection,
    classify_imports,
    is_console_dll,
    is_system_dll,
    missing_dependencies,
    parse_pe,
    quick_pe_kind,
)
from ._report import BuildReport, write_report
from ._rpf9 import Rpf9Header, read_rpf9

__all__ = [
    "SCHEMA",
    "TOOL",
    "RPF9_MAGIC",
    "RDS5_MAGIC",
    "PREFIX_BYTES",
    "HASH_CHUNK",
    "KIND_LABELS",
    "CATALOG_STATE",
    "InspectError",
    "sha256_file",
    "human_bytes",
    "IMAGE_FILE_DLL",
    "IMAGE_SCN_MEM_EXECUTE",
    "MACHINES",
    "SUBSYSTEMS",
    "CONSOLE_DLLS",
    "SYSTEM_DLLS",
    "PeSection",
    "PeInfo",
    "parse_pe",
    "quick_pe_kind",
    "is_system_dll",
    "is_console_dll",
    "classify_imports",
    "missing_dependencies",
    "Rpf9Header",
    "read_rpf9",
    "FileEntry",
    "Preflight",
    "classify_prefix",
    "inventory",
    "declared_executable",
    "preflight",
    "BuildReport",
    "write_report",
    "diff_reports",
    "inspect",
]
