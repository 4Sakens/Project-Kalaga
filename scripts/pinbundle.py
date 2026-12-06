#!/usr/bin/env python3
"""Keep the pinned upstream commits safe: one git bundle per runtime.

    python scripts/pinbundle.py rdna D:\\VIctory-RDNA E:\\backup
    python scripts/pinbundle.py belobug D:\\VIctory-Belobug E:\\backup
    python scripts/pinbundle.py --verify E:\\backup\\rdna-c0d38c34.bundle

Since 2026-12-01 the repository a series is pinned to (``patches/<runtime>/
UPSTREAM.toml``) may no longer be fetchable: XaviFortes/VIctory-RDNA, the rdna
pin, asks for a login. The only copy of ``c0d38c34`` is then the PC's own
clone. This writes the pinned commit and its history from that clone into one
file (``git bundle``), checks the bundle, and says how to restore it:

    git clone -b kalaga-pin-<runtime> <file>.bundle D:\\VIctory-RDNA-restored

The bundle is for the owner's own backup disk. Do not commit it here, and do
not publish it: the pin carries the BCPack tables (patches/UPSTREAM-PRS.md).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kalaga import upstream  # noqa: E402


def git(directory: Path | None, *args: str) -> subprocess.CompletedProcess:
    command = ["git", *(["-C", str(directory)] if directory else []), *args]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def has_commit(clone: Path, commit: str) -> bool:
    return git(clone, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def bundle(runtime: str, clone: Path, out_dir: Path, root: Path = upstream.PATCH_ROOT) -> Path:
    """Writes ``<runtime>-<commit8>.bundle`` holding the pin; returns its path."""
    series = upstream.load(runtime, root)
    if not has_commit(clone, series.commit):
        raise RuntimeError(f"{clone} does not hold {series.commit} (the {runtime} pin)")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{runtime}-{series.commit[:8]}.bundle"
    ref = f"refs/heads/kalaga-pin-{runtime}"
    # A named ref at the pin, so the bundle has a head to clone from; taken
    # out of the clone again after, which is left as it was found.
    existed = git(clone, "rev-parse", "--verify", "-q", ref).returncode == 0
    made = git(clone, "update-ref", ref, series.commit)
    if made.returncode != 0:
        raise RuntimeError(made.stderr.strip())
    try:
        done = git(clone, "bundle", "create", str(out), ref)
    finally:
        if not existed:
            git(clone, "update-ref", "-d", ref)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip())
    if not verify(out, series.commit):
        raise RuntimeError(f"{out} was written but does not verify")
    return out


def verify(path: Path, commit: str | None = None) -> bool:
    """The bundle is whole, and holds ``commit`` as a head if one is given."""
    checked = git(None, "bundle", "verify", str(path))
    if checked.returncode != 0:
        return False
    if commit is None:
        return True
    heads = git(None, "bundle", "list-heads", str(path)).stdout
    return any(line.split()[0] == commit for line in heads.splitlines() if line.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runtime", nargs="?", help="a series under patches/ (rdna, belobug)")
    parser.add_argument("clone", nargs="?", type=Path, help="the PC's clone holding the pin")
    parser.add_argument("out", nargs="?", type=Path, help="the folder to write the bundle to")
    parser.add_argument("--verify", type=Path, metavar="BUNDLE", help="only check a bundle")
    args = parser.parse_args(argv)
    if args.verify:
        ok = verify(args.verify)
        print(f"{args.verify}: {'whole' if ok else 'NOT a whole bundle'}")
        return 0 if ok else 1
    if not (args.runtime and args.clone and args.out):
        parser.error("runtime, clone and out are needed (or --verify BUNDLE)")
    try:
        path = bundle(args.runtime, args.clone, args.out)
    except RuntimeError as exc:
        print(f"no bundle: {exc}", file=sys.stderr)
        return 1
    commit = upstream.load(args.runtime).commit
    print(f"{path} ({path.stat().st_size / 2**20:.1f} MiB) holds {commit}")
    print(f"restore: git clone -b kalaga-pin-{args.runtime} \"{path}\" <folder>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
