"""AMD's FidelityFX SDK DLLs, from AMD's own GPUOpen release.

The runtime loads ``amd_fidelityfx_upscaler_dx12.dll`` for the 4K FSR
profile (``VICTORY_FSR_4K``) and ``amd_fidelityfx_framegeneration_dx12.dll``
for frame generation (``VICTORY_FRAMEGEN``). Both come from the AMD FSR SDK's
``signedbin`` folder in the official GPUOpen GitHub release, never from a
game file, and are checked against a SHA-256 before use. They are not in this
repository: a local copy lives in ``deps/fidelityfx`` (git-ignored) and is
staged next to ``victory.exe`` like DXC.

SDK 2.4.0 is the release the runtime was written against (its ``ffx_api.h``
layouts are asserted in the Rust code). It carries FSR 3.1.6 upscaling and
FSR Frame Generation 3.1.6/3.1.7 — the analytical ones an RX 7600 runs; the
ML upscaler and generator (4.1.2/4.0.2) are in the same DLLs but ask for an
RX 9000.
"""

from __future__ import annotations

import hashlib
import shutil
import urllib.request
from pathlib import Path

from .config import REPO_ROOT

VERSION = "2.4.0"
BASE = (
    "https://raw.githubusercontent.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK/"
    f"v{VERSION}/Kits/FidelityFX/signedbin"
)

# name -> SHA-256 of the release's file. Only what this runtime loads: the
# loader DLL is not used (each effect DLL exports ffxQuery and the rest).
FILES: dict[str, str] = {
    "amd_fidelityfx_upscaler_dx12.dll":
        "aad4fccccb29084a655f9a4f9f613bd22c8c03fb4a0f8840148cc6543b4ccace",
    "amd_fidelityfx_framegeneration_dx12.dll":
        "e6843252f58b0341a0d80f6a20bc0d840643ee95bc48c22cac08745344577bb6",
}

# Where the launch wants them: from the runtime's folder, as DXC is.
ENV_VARIABLE = "VICTORY_FIDELITYFX_DIR"


def directory() -> Path:
    """The local copy of the SDK's DLLs (``deps/fidelityfx``)."""

    return REPO_ROOT / "deps" / "fidelityfx"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url: str, destination: Path) -> None:
    """Fetch ``url`` to ``destination`` (a ``.part`` file, then renamed)."""

    partial = destination.with_suffix(destination.suffix + ".part")
    partial.unlink(missing_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "kalaga"})
    with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as out:
        shutil.copyfileobj(response, out)
    partial.replace(destination)


def ensure(directory_override: Path | None = None, fetch=None) -> list[Path]:
    """The SDK's DLLs, downloaded and verified if missing or changed.

    ``fetch(url, destination)`` may replace the download (tests, a mirror).
    A file whose digest does not match AMD's release is refused, never
    used. Returns the paths in ``FILES`` order; raises ``OSError`` with a
    readable reason when the download fails or the digest differs.
    """

    target = directory_override or directory()
    target.mkdir(parents=True, exist_ok=True)
    get = fetch or _download
    paths: list[Path] = []
    for name, digest in FILES.items():
        path = target / name
        if path.is_file() and sha256(path) == digest:
            paths.append(path)
            continue
        url = f"{BASE}/{name}"
        try:
            get(url, path)
        except OSError as exc:
            raise OSError(f"the FidelityFX SDK {VERSION} file {name} could not be "
                          f"downloaded from {url}: {exc}") from exc
        if not path.is_file():
            raise OSError(f"the FidelityFX SDK {VERSION} file {name} was not written to {path}")
        got = sha256(path)
        if got != digest:
            raise OSError(f"{path} is not AMD's FidelityFX SDK {VERSION} {name} "
                          f"(sha256 {got}, expected {digest}); it was not replaced")
        paths.append(path)
    return paths


def stage_next_to(exe_dir: Path, directory_override: Path | None = None,
                  fetch=None) -> list[Path]:
    """Copy the verified DLLs beside the runtime, as DXC is staged."""

    staged: list[Path] = []
    for source in ensure(directory_override, fetch):
        destination = Path(exe_dir) / source.name
        expected = FILES.get(source.name)
        if destination.is_file() and expected and sha256(destination) == expected:
            staged.append(destination)
            continue
        shutil.copy2(source, destination)
        staged.append(destination)
    return staged