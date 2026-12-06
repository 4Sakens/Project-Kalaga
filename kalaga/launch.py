"""Compose and run the chosen runtime, with logs that make failures diagnosable."""

from __future__ import annotations

import os
import filecmp
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import doctor, fidelityfx, gamefs, presets
from .config import Config
from .plan import Assessment


@dataclass
class LaunchPlan:
    runtime: str
    argv: list[str]
    cwd: str
    env: dict[str, str]
    log_path: Path
    title_exe: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "runtime": self.runtime,
            "argv": self.argv,
            "cwd": self.cwd,
            "log_path": str(self.log_path),
            "title_exe": self.title_exe,
            "env": {k: v for k, v in sorted(self.env.items()) if k.startswith(("VICTORY_", "XCL_"))},
        }

    def display(self) -> str:
        return " ".join(f'"{a}"' if " " in a else a for a in self.argv)


def _title_exe(scan: gamefs.GameScan) -> str | None:
    if not scan.entry_points:
        return None
    return str(scan.entry_points[0])


def stage_dependencies(assessment: Assessment, cfg: Config) -> list[Path]:
    """Copy the shader compiler next to the runtime executable when needed.

    Both runtimes load ``dxcompiler.dll`` at run time; the Windows SDK normally
    provides it, but a standalone DXC release works just as well. Copying it
    beside the .exe makes the launch self-contained and independent of PATH.
    """

    if assessment.executable is None:
        return []
    source = Path(cfg.runtime.dxc_dir) if cfg.runtime.dxc_dir else None
    if source is None or not source.is_dir():
        return []
    staged: list[Path] = []
    for name in ("dxcompiler.dll", "dxil.dll"):
        candidate = source / name
        if not candidate.is_file():
            continue
        destination = assessment.executable.parent / name
        if (
            destination.is_file()
            and destination.stat().st_size == candidate.stat().st_size
            and filecmp.cmp(candidate, destination, shallow=False)
        ):
            continue
        shutil.copy2(candidate, destination)
        staged.append(destination)
    return staged


def frame_generation_requested(env: dict[str, str]) -> bool:
    """Whether the run asks for frame generation (either name it is known by)."""

    return any(env.get(name, "0") not in ("", "0")
               for name in ("VICTORY_FRAMEGEN", "VICTORY_FIDELITYFX_FRAMEGEN"))


def fsr_requested(env: dict[str, str]) -> bool:
    """Whether the run asks for the title's FidelityFX upscale profile."""

    return env.get("VICTORY_FSR_4K", "0") not in ("", "0")


def stage_fidelityfx(assessment: Assessment, env: dict[str, str]) -> list[str]:
    """AMD's FidelityFX DLLs beside the runtime when FSR or frame generation needs them.

    The runtime loads them from ``VICTORY_FIDELITYFX_DIR``; they are copied
    next to ``victory.exe`` as DXC is, so nothing depends on PATH. The
    download is pinned to AMD's GPUOpen release and SHA-256 checked
    (``kalaga/fidelityfx.py``). Problems are notes, not launch failures: a
    run without the DLLs is the run this PC had before frame generation.
    """

    if assessment.executable is None:
        return []
    if not (fsr_requested(env) or frame_generation_requested(env)):
        return []
    exe_dir = Path(assessment.executable).parent
    try:
        staged = fidelityfx.stage_next_to(exe_dir)
    except OSError as exc:
        return [f"FidelityFX SDK {fidelityfx.VERSION} not staged: {exc}"]
    env.setdefault(fidelityfx.ENV_VARIABLE, str(exe_dir))
    notes = [f"FidelityFX SDK {fidelityfx.VERSION} staged next to the runtime: "
             + ", ".join(p.name for p in staged)]
    if frame_generation_requested(env) and not fsr_requested(env):
        notes.append("VICTORY_FRAMEGEN needs VICTORY_FSR_4K and the staged FidelityFX "
                     "upscaler (the title's own upscaler gives frame generation no depth "
                     "or motion vectors); this run has no frame generation")
    return notes


def shared_saves_dir() -> str:
    """One save/settings folder for every VIctory checkout.

    The runtimes' own default (%LOCALAPPDATA%\\victory\\data), set explicitly
    so a victory.toml with its own data_dir in one checkout cannot split the
    saves between VIctory-RDNA and Belobug.
    """

    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return str(Path(local) / "victory" / "data")


def revictory_saves_dir() -> str:
    """ReVIctory's save/settings folder, beside the shared one, never in it."""

    return str(Path(shared_saves_dir()).parent / "data-revictory")


PREPARED_FILE = "prepared.json"


def _exe_stamp(exe: Path) -> dict:
    st = Path(exe).stat()
    return {"exe": str(exe), "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def record_prepared(cfg: Config, exe: Path, preset: str) -> None:
    """kalaga prepare finished for this build of victory.exe (and preset)."""

    import json

    cfg.logs_dir.mkdir(parents=True, exist_ok=True)
    data = {}
    path = cfg.logs_dir / PREPARED_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data[preset or "-"] = _exe_stamp(exe)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def prepare_note(cfg: Config, exe: Path, preset: str) -> str | None:
    """A warning when this build was not prepared with this preset's switches.

    Cached translations of an earlier build are served as they are; only
    `victory shaders` (kalaga prepare) translates them again. Without it the
    shader fixes in patches/ do not reach the picture yet.
    """

    import json

    try:
        data = json.loads((cfg.logs_dir / PREPARED_FILE).read_text(encoding="utf-8"))
        stamp = _exe_stamp(exe)
    except (OSError, ValueError):
        data, stamp = {}, None
    if stamp is not None and isinstance(data, dict) and data.get(preset or "-") == stamp:
        return None
    flag = f" --preset {preset}" if preset else ""
    return (f"this build of victory.exe was not prepared{' with this preset' if preset else ''}: "
            f"run `python -m kalaga prepare{flag}` first, or shaders cached by an earlier build "
            "are used as they are (fixes from patches/ not in the picture yet) and new ones stutter")


def _preset_env(env: dict[str, str], prefix: str, preset: presets.Preset | None) -> list[str]:
    """Apply a preset's switches over an environment, dropping the inherited
    ones of its prefix (paths kept): a shell that still has, say, the old fork's
    VICTORY_SKIP_PIPELINES would otherwise leave 43 pipelines out of the picture.
    Returns the notes for the launch line.
    """

    if preset is None:
        return []
    dropped = sorted(
        k for k in env
        if k.upper().startswith(prefix) and k.upper() not in presets.PATH_VARIABLES
    )
    for key in dropped:
        del env[key]
    notes: list[str] = []
    if dropped:
        notes.append("preset: ignored inherited " + ", ".join(dropped)
                     + " (put them in [launch.extra_env] to keep them)")
    env.update(presets.environment(preset))
    notes.append(f"preset {preset.name}: {preset.summary}")
    return notes


def victory_env(cfg: Config, preset: presets.Preset | None) -> tuple[dict[str, str], list[str]]:
    """The environment a victory process gets: inherited, preset, extra_env.

    With a preset, inherited VICTORY_* switches are dropped (paths kept), as
    Belobug's play.ps1 does: a shell that still has, say, the old fork's
    VICTORY_SKIP_PIPELINES from the README's AMD instructions would otherwise
    leave 43 pipelines out of the Belobug runtime (missing effects).
    ``launch`` and ``prepare`` both use this, so the shader cache they fill
    matches (Belobug keys translations on switches such as VICTORY_PORT_CBV).
    """

    env = dict(os.environ)
    notes = _preset_env(env, "VICTORY_", preset)
    if preset:
        if preset.checkout in ("rdna", "belobug"):
            env.setdefault("VICTORY_DATA_DIR", shared_saves_dir())
        elif preset.checkout == "revictory":
            # Its own folder: ReVIctory migrates saves to its own layout, and
            # the RDNA saves must stay readable by the play build. Copy saves
            # across by hand to carry a game over.
            env.setdefault("VICTORY_DATA_DIR", revictory_saves_dir())
    if cfg.runtime.dxc_dir:
        env["VICTORY_DXC_DIR"] = cfg.runtime.dxc_dir
    env.update(cfg.launch.extra_env)
    if preset and preset.checkout == "revictory":
        data = env.get("VICTORY_DATA_DIR", "")
        if data and os.path.normcase(os.path.normpath(data)) != os.path.normcase(
                os.path.normpath(revictory_saves_dir())):
            notes.append(
                f"warning : VICTORY_DATA_DIR is {data}, not ReVIctory's own folder "
                f"({revictory_saves_dir()}): ReVIctory migrates the saves it finds to its own "
                "layout, so a folder the RDNA play build uses may not load there again. "
                "Use a copied config without it, or a copy of the saves.")
    return env, notes


def leonida_env(cfg: Config, preset: presets.Preset | None) -> tuple[dict[str, str], list[str]]:
    """The environment a leonida process gets: inherited, preset, extra_env.

    Leonida reads ``LEONIDA_*`` switches of its own, and its launcher sets its
    own researched defaults for them before starting the title, so an inherited
    one would be overwritten anyway: with a preset they are dropped (paths
    kept) and the note says so, as ``victory_env`` does for ``VICTORY_*``.
    """

    env = dict(os.environ)
    notes = _preset_env(env, "LEONIDA_", preset)
    env.update(cfg.launch.extra_env)
    return env, notes


def compose(
    assessment: Assessment,
    scan: gamefs.GameScan,
    cfg: Config,
    *,
    stage: bool = True,
    create_logs: bool = True,
) -> LaunchPlan:
    if assessment.executable is None:
        raise RuntimeError(
            f"{assessment.runtime} is not built; run `kalaga build` first"
        )
    title = _title_exe(scan)
    if not title:
        raise RuntimeError("no title executable found; run `kalaga validate`")

    logs = cfg.logs_dir
    if create_logs:
        logs.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = logs / f"{assessment.runtime}-{stamp}.log"

    cwd = str(Path(assessment.executable).parent)

    preset = presets.get(cfg.launch.preset) if cfg.launch.preset else None

    if assessment.runtime == "victory":
        env, notes = victory_env(cfg, preset)
        warn = prepare_note(cfg, Path(assessment.executable), cfg.launch.preset)
        if warn:
            notes.append(warn)
        console = cfg.launch.console or (preset.console if preset else "") or "series-x"
        argv = [str(assessment.executable), "run", title, "--execute"]
        argv += ["--console", console]
        if cfg.launch.log:
            env["VICTORY_LOG"] = cfg.launch.log
        if cfg.launch.warp:
            env["VICTORY_D3D12_WARP"] = "1"
            notes.append("software adapter (WARP): slow, but cannot reset the display driver")
        if cfg.runtime.dxc_dir:
            env["XCL_DXC_DIR"] = cfg.runtime.dxc_dir
        # The runtime reads VICTORY_CONFIG, else ./victory.toml, so run from the
        # source checkout and point at its config explicitly.
        runtime_toml = Path(cfg.runtime.victory_dir) / "victory.toml"
        if runtime_toml.is_file():
            env.setdefault("VICTORY_CONFIG", str(runtime_toml))
            cwd = str(Path(cfg.runtime.victory_dir))
        argv += cfg.launch.extra_args
        env.update(cfg.launch.extra_env)  # still the last word, over VICTORY_LOG too
        if stage:
            notes.extend(stage_fidelityfx(assessment, env))
    elif assessment.runtime == "leonida":
        env, notes = leonida_env(cfg, preset)
        console = cfg.launch.console or (preset.console if preset else "") or "series-x"
        # Its own launcher is the entry point: it applies the project's
        # researched LEONIDA_* defaults (Series X, 1440p, dynamic resolution,
        # ray tracing off, stores beside the guard ...), which no preset here
        # could reproduce without copying that list and watching it drift.
        script = Path(assessment.source_dir) / "scripts" / "play-d3d12.ps1"
        argv = [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(script), "-Game", str(scan.directory),
        ]
        if console == "series-s":
            argv.append("-SeriesS")
        if cfg.launch.warp:
            notes.append("WARP is a victory switch; Leonida has none, so this run is on the card")
        argv += cfg.launch.extra_args
        env["LEONIDA_GAME_DIR"] = str(scan.directory)
        env.update(cfg.launch.extra_env)  # still the last word
        cwd = str(assessment.source_dir)
    else:
        env = dict(os.environ)
        notes = []
        if preset:
            notes.append(f"preset {preset.name} ignored: it is for the victory runtime")
        argv = [str(assessment.executable), "run", str(scan.directory)]
        if cfg.launch.log:
            env["XCL_LOG"] = cfg.launch.log
        if cfg.launch.warp:
            env["XCL_D3D12_WARP"] = "1"
            notes.append("software adapter requested (WARP)")
        argv += cfg.launch.extra_args
        env.update(cfg.launch.extra_env)

    return LaunchPlan(
        runtime=assessment.runtime,
        argv=argv,
        cwd=cwd,
        env=env,
        log_path=log_path,
        title_exe=title,
        notes=notes,
    )


def execute(plan: LaunchPlan, timeout: int = 0, on_spawn=None, echo: bool = True, on_line=None) -> int:
    """Run the plan, teeing output to stdout and the log file.

    ``on_spawn(pid)`` is called once the process exists (kalaga session uses
    it to sample memory); ``on_line(line)`` sees every line (screenshots);
    ``echo=False`` writes only to the log.
    """

    with open(plan.log_path, "w", encoding="utf-8", errors="replace") as log:
        log.write(f"# {time.strftime('%Y-%m-%d %H:%M:%S')} {plan.runtime}\n")
        log.write(f"# argv: {plan.display()}\n")
        for key in ("VICTORY_LOG", "VICTORY_D3D12_WARP", "XCL_LOG", "XCL_DXC_DIR"):
            if key in plan.env and plan.env[key]:
                log.write(f"# env {key}={plan.env[key]}\n")
        log.flush()

        proc = subprocess.Popen(
            plan.argv,
            cwd=plan.cwd,
            env=plan.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            bufsize=1,
        )
        assert proc.stdout is not None
        if on_spawn is not None:
            on_spawn(proc.pid)
        # The time limit holds even when the title stops printing (a frozen
        # load or a hung card): a timer ends the process, not the next line.
        timed_out = threading.Event()

        def _time_up() -> None:
            timed_out.set()
            try:
                proc.terminate()
            except OSError:  # pragma: no cover - already gone
                pass

        timer = threading.Timer(timeout, _time_up) if timeout else None
        if timer is not None:
            timer.daemon = True
            timer.start()
        try:
            for line in proc.stdout:
                if echo:
                    print(line, end="")
                log.write(line)
                log.flush()
                if on_line is not None:
                    try:
                        on_line(line)
                    except Exception:  # pragma: no cover - a hook never ends the run
                        pass
        except KeyboardInterrupt:  # pragma: no cover - interactive
            proc.terminate()
            raise
        finally:
            if timer is not None:
                timer.cancel()
            try:
                code = proc.wait(timeout=30)
            except subprocess.TimeoutExpired:  # pragma: no cover - defensive
                proc.kill()
                code = proc.wait()
            if timed_out.is_set():
                notes = f"# timed out after {timeout}s\n"
                if echo:
                    print(notes, end="")
                log.write(notes)
                log.flush()
    return code


def crash_log(env: doctor.Environment, cfg: Config) -> Path:
    """The runtime keeps crashes next to the title's data folder."""

    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
    return Path(local) / "victory" / "data" / "crashes.log"


def tail(path: Path, lines: int = 20) -> str:
    if not path.is_file():
        return ""
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(content[-lines:])


def summary(plan: LaunchPlan, exit_code: int, cfg: Config) -> str:
    parts = [f"{plan.runtime} exited with code {exit_code} (0x{exit_code & 0xFFFFFFFF:08X})"]
    if plan.log_path.is_file():
        parts.append(f"log: {plan.log_path}")
    crashes = crash_log(doctor.Environment(), cfg)
    if crashes.is_file():
        last = tail(crashes, 12)
        if last:
            parts.append(f"crashes.log (last lines):\n{last}")
    code = exit_code & 0xFFFFFFFF
    hints = {
        0xC0000005: "access violation inside the title; capture a crash dump with "
        "VICTORY_CRASH_SAVE / VICTORY_D3D12_DRED=1",
        0x887A0005: "D3D12 device removed (GPU hang or driver reset); retry with --warp",
        0x1455 & 0xFFFFFFFF: "Windows error 1455: not enough commit; close applications "
        "or grow the paging file",
    }
    if code in hints:
        parts.append("hint: " + hints[code])
    return "\n".join(parts)
