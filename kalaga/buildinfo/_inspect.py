"""Orchestrate an inspection: inventory, preflight, RPF9 headers and issues."""

from __future__ import annotations

import os
from pathlib import Path

from .. import gamefs
from ._common import InspectError
from ._inventory import Preflight, inventory, preflight
from ._report import BuildReport
from ._rpf9 import read_rpf9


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
