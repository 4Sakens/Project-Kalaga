"""Decide which runtime can actually run the title, and why not.

The planner turns "is my machine ready?" into an explicit list of blockers with
the exact fix for each, instead of a single opaque failure when something is
missing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import doctor, gamefs
from .config import Config

# Rosters of the same code family. "leonida" is mandy's own checkout: another
# project's runtime, launched by its own launcher, with LEONIDA_* switches.
RUNTIMES = ("victory", "xcl", "leonida")


@dataclass
class Blocker:
    code: str
    message: str
    fix: str = ""
    severity: str = "error"  # "error" blocks, "warn" only degrades

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "fix": self.fix,
        }


@dataclass
class Assessment:
    runtime: str
    game_ok: bool = False
    can_build: bool = False
    can_run: bool = False
    blockers: list[Blocker] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    executable: Path | None = None
    source_dir: Path | None = None
    build_command: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[Blocker]:
        return [b for b in self.blockers if b.severity == "error"]

    @property
    def warnings(self) -> list[Blocker]:
        return [b for b in self.blockers if b.severity == "warn"]

    def to_dict(self) -> dict:
        return {
            "runtime": self.runtime,
            "game_ok": self.game_ok,
            "can_build": self.can_build,
            "can_run": self.can_run,
            "executable": str(self.executable) if self.executable else None,
            "source_dir": str(self.source_dir) if self.source_dir else None,
            "build_command": self.build_command,
            "blockers": [b.to_dict() for b in self.blockers],
            "notes": self.notes,
        }


def _gnu_target(cfg: Config) -> bool:
    return "gnu" in cfg.runtime.target.lower()


def _buildable_source(
    runtime: str,
    source_dir: Path,
    env: doctor.Environment,
    assessment: Assessment,
    cfg: Config,
) -> bool:
    if not (source_dir / "Cargo.toml").is_file():
        setting = {
            "victory": "victory_dir",
            "xcl": "xcl_dir",
            "leonida": "leonida_dir",
        }[runtime]
        assessment.blockers.append(
            Blocker(
                "source-missing",
                f"no Rust crate found at {source_dir}",
                "clone the runtime next to this repository and set runtime."
                f"{setting} in kalaga.toml",
            )
        )
        return False
    cargo = env.tool("cargo")
    if not cargo.present:
        assessment.blockers.append(
            Blocker(
                "no-cargo",
                "cargo is not installed",
                "install Rust (https://rustup.rs), then rerun `kalaga doctor`",
            )
        )
        return False
    if _gnu_target(cfg):
        if not (env.tool("gcc").present or env.tool("link").present):
            assessment.blockers.append(
                Blocker(
                    "no-linker",
                    "no linker for the GNU target: gcc was not found",
                    "install mingw-w64 (or set runtime.toolchain_bin to its bin folder) "
                    "and rerun `kalaga doctor`",
                )
            )
            return False
        return True

    if not env.tool("link").present:
        assessment.blockers.append(
            Blocker(
                "no-linker",
                "the MSVC linker (link.exe) is missing: Rust cannot produce an .exe",
                "install Visual Studio 2022 Build Tools with the 'Desktop development with "
                "C++' workload, or set runtime.target to a *-windows-gnu triple and "
                "runtime.toolchain_bin to a mingw-w64 bin folder",
            )
        )
        return False
    return True


# Blockers that concern building only.
BUILD_ONLY_BLOCKERS = frozenset({"no-cargo", "no-linker"})

# What a diag build carries, per crate. mandy's own build script passes mimalloc
# beside diagnostics; the VIctory crates do not take it.
DIAG_FEATURES = {"leonida": "diagnostics,mimalloc"}


def _runtime_dir(runtime: str, cfg: Config) -> Path:
    if runtime == "victory":
        return Path(cfg.runtime.victory_dir)
    if runtime == "leonida":
        return Path(cfg.runtime.leonida_dir)
    return Path(cfg.runtime.xcl_dir)


def leonida_crate(source_dir: Path) -> Path:
    """mandy's Rust workspace: the checkout's ``d3d12/`` folder."""

    return Path(source_dir) / "d3d12"


def leonida_launcher(source_dir: Path) -> Path:
    """Leonida's own launcher, which applies its researched defaults."""

    return Path(source_dir) / "scripts" / "play-d3d12.ps1"


def _exe_candidates(source_dir: Path, target: str, profile: str, name: str) -> list[Path]:
    """Output paths, target-triple first when a cross/target build is configured."""

    candidates: list[Path] = []
    if target:
        candidates.append(source_dir / "target" / target / profile / name)
    candidates.append(source_dir / "target" / profile / name)
    return candidates


def build_argv(
    env: doctor.Environment,
    package: str,
    target: str,
    toolchain: str = "",
    profile: str = "release",
    features: str = "",
) -> list[str]:
    argv = [env.tool("cargo").path or "cargo"]
    if toolchain:
        argv.append(f"+{toolchain}")
    if profile == "diag":
        argv += ["build", "--profile", "diag", "-p", package,
                 "--features", features or DIAG_FEATURES.get(package, "diagnostics")]
    else:
        argv += ["build", "--release", "-p", package]
    if target:
        argv += ["--target", target]
    return argv


def assess(
    runtime: str,
    env: doctor.Environment,
    scan: gamefs.GameScan,
    cfg: Config,
) -> Assessment:
    if runtime not in RUNTIMES:
        raise ValueError(f"unknown runtime {runtime!r}; expected one of {RUNTIMES}")

    result = Assessment(runtime=runtime, source_dir=_runtime_dir(runtime, cfg))
    result.game_ok = scan.ok

    if not scan.ok:
        details = "; ".join(i.detail for i in scan.errors[:3]) or "game files not validated"
        result.blockers.append(
            Blocker("game", f"game files are not usable: {details}", "run `kalaga validate`")
        )

    if runtime == "leonida":
        # mandy's workspace has its runtime crate in d3d12/; the checkout root
        # only holds it, so this is also the "is the checkout there" test.
        source = leonida_crate(result.source_dir)
        if not (source / "Cargo.toml").is_file():
            result.blockers.append(
                Blocker(
                    "source-missing",
                    f"no mandy D3D12 checkout at {result.source_dir} "
                    "(d3d12/Cargo.toml is missing)",
                    "clone https://github.com/ProjectLeonida/mandy and set "
                    "runtime.leonida_dir to its folder",
                )
            )
            return result
    else:
        source = result.source_dir
        if not source.is_dir():
            result.blockers.append(
                Blocker(
                    "source-missing",
                    f"runtime source directory not found: {source}",
                    "clone the runtime or point the config at it",
                )
            )
            return result

    result.can_build = _buildable_source(runtime, source, env, result, cfg)

    target = cfg.runtime.target
    profiles = (
        ("release", "diag") if cfg.runtime.profile == "release" else ("diag", "release")
    )

    if runtime == "victory":
        for profile in profiles:
            for candidate in _exe_candidates(result.source_dir, target, profile, "victory.exe"):
                if candidate.is_file():
                    result.executable = candidate
                    break
            if result.executable:
                break
        result.build_command = build_argv(
            env, "victory", target, cfg.runtime.toolchain, cfg.runtime.profile
        )
        if not env.dxcompiler:
            result.blockers.append(
                Blocker(
                    "no-dxcompiler",
                    "dxcompiler.dll was not found: console shaders cannot be translated",
                    "install the Windows SDK (DXC) or set XCL_DXC_DIR to a folder "
                    "containing dxcompiler.dll",
                )
            )
    elif runtime == "leonida":
        # mandy's launcher starts target\<profile>\leonida.exe; a --target build
        # writes target\<triple>\<profile>\, so look where the launcher looks first.
        for profile in profiles:
            for candidate in reversed(_exe_candidates(source, target, profile, "leonida.exe")):
                if candidate.is_file():
                    result.executable = candidate
                    break
            if result.executable:
                break
        launcher_exe = source / "target" / profiles[0] / "leonida.exe"
        if result.executable and cfg.runtime.target and result.executable != launcher_exe:
            result.notes.append(
                f"the binary is the --target build ({result.executable}); its launcher starts "
                f"{launcher_exe} and rebuilds when that is missing, so "
                "`kalaga build --runtime leonida` copies it there"
            )
        # The diag profile is the one the launcher starts and the one with the
        # scripted keys and the runtime's own captures; mimalloc is what that
        # project's own build script passes beside it.
        result.build_command = build_argv(
            env, "leonida", target, cfg.runtime.toolchain, cfg.runtime.profile
        )
        if not leonida_launcher(result.source_dir).is_file():
            result.blockers.append(
                Blocker(
                    "no-launcher",
                    f"{leonida_launcher(result.source_dir)} is missing",
                    "the checkout is incomplete: clone it again",
                )
            )
        if not env.dxcompiler:
            result.blockers.append(
                Blocker(
                    "no-dxcompiler",
                    "dxcompiler.dll was not found: console shaders cannot be translated",
                    "install the Windows SDK (DXC) or set runtime.dxc_dir",
                )
            )
        result.notes.append(
            "Leonida starts through its own launcher (scripts/play-d3d12.ps1), which applies "
            "its own defaults: Series X at 2560x1440 with the title's dynamic resolution "
            "(1080-1440 lines) and its own upscaler. Its saves and caches stay under "
            "%LOCALAPPDATA%\\Leonida\\d3d12, its own folder."
        )
    else:
        for candidate in _exe_candidates(result.source_dir, target, profiles[0], "xcl.exe"):
            if candidate.is_file():
                result.executable = candidate
                break
        result.build_command = build_argv(
            env, "xcl", target, cfg.runtime.toolchain, cfg.runtime.profile
        )
        if not env.dxcompiler:
            result.blockers.append(
                Blocker(
                    "no-dxcompiler",
                    "dxcompiler.dll was not found: console shaders cannot be translated",
                    "install the Windows SDK (DXC) or set XCL_DXC_DIR",
                )
            )

    if result.executable is None:
        result.blockers.append(
            Blocker(
                "not-built",
                f"{runtime} is not built yet",
                "run `kalaga build`",
                severity="warn",
            )
        )
    elif runtime == "victory":
        result.notes.append(
            "VIctory boots the title and runs its menus at the title's own 30 fps; "
            "the world loads but renders incompletely. Expect 0.5-1.8 s frames there."
        )
        result.notes.append(
            "On a real GPU the world can hang the display driver; use `kalaga launch --warp` "
            "for a software-adapter diagnostics run."
        )

    if result.executable is not None:
        # Missing build tools stop a build, not a run of an .exe already built
        # (a shell without mingw on PATH must not block `launch` or `session`).
        for blocker in result.blockers:
            if blocker.code in BUILD_ONLY_BLOCKERS and blocker.severity == "error":
                blocker.severity = "warn"
                blocker.message += " (only needed to build; the built .exe can run)"

    result.can_run = result.game_ok and result.executable is not None and not result.errors
    return result


def assess_all(env: doctor.Environment, scan: gamefs.GameScan, cfg: Config) -> list[Assessment]:
    return [assess(name, env, scan, cfg) for name in RUNTIMES]


def pick(assessments: list[Assessment], preferred: str) -> Assessment:
    """Prefer the configured runtime when it can run; otherwise the best other."""

    ready = [a for a in assessments if a.can_run]
    if not ready:
        return next((a for a in assessments if a.runtime == preferred), assessments[0])
    for a in ready:
        if a.runtime == preferred:
            return a
    return ready[0]
