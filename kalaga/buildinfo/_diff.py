"""Compare two inspection reports and flag a partial re-extract."""

from __future__ import annotations

from ._common import SCHEMA, InspectError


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
