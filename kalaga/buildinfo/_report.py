"""The build report model, its JSON/Markdown rendering and safe writing."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .. import gamefs
from ._common import SCHEMA, TOOL, InspectError
from ._inventory import KIND_LABELS, FileEntry, Preflight
from ._rpf9 import Rpf9Header


def human_bytes(count: int) -> str:
    value = float(count)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{count} B"  # pragma: no cover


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
