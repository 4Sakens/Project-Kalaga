"""Leonida as a Kalaga runtime option: its plan, its preset and its launch.

ProjectLeonida/mandy's D3D12 runtime is another runtime for the same title. It is
not a set of VICTORY_* switches: it is a checkout of its own (``runtime.
leonida_dir``), a binary of its own (``d3d12/target/<target>/diag/leonida.exe``)
and a launcher of its own (``scripts/play-d3d12.ps1``), which applies that
project's researched LEONIDA_* defaults. These tests pin that down, and pin the
rule that adding it changes no default (docs/leonida-h2h.md).
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from kalaga import config, doctor, gamefs, launch, plan, presets


def make_environment(*, dxc: bool = True) -> doctor.Environment:
    env = doctor.Environment(gpu="Radeon RX 7600", ram_gib=32.0)
    env.tools = {
        "cargo": doctor.ToolInfo("cargo", "cargo", "1.98.1"),
        "rustc": doctor.ToolInfo("rustc", "rustc", "1.98.1"),
        "gcc": doctor.ToolInfo("gcc", "gcc", "16.2.0"),
        "link": doctor.ToolInfo("link", None),
        "dxcompiler": doctor.ToolInfo("dxcompiler", "dxcompiler.dll" if dxc else None),
    }
    env.dxcompiler = "dxcompiler.dll" if dxc else ""
    return env


def make_game(root: Path) -> Path:
    game = root / "GTA6.Xbox.v1.0.2.1"
    game.mkdir(parents=True)
    (game / "game_scarlett_master.exe").write_bytes(b"MZ" + b"\0" * 62)
    return game


def make_leonida(root: Path, *, built: bool = True, launcher: bool = True) -> Path:
    """A stand-in for a mandy checkout: the crate, the launcher, a diag binary."""

    checkout = root / "Leonida"
    (checkout / "d3d12").mkdir(parents=True)
    (checkout / "d3d12" / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
    if launcher:
        (checkout / "scripts").mkdir(parents=True)
        (checkout / "scripts" / "play-d3d12.ps1").write_text("# launcher\n", encoding="utf-8")
    if built:
        exe_dir = checkout / "d3d12" / "target" / "x86_64-pc-windows-gnu" / "diag"
        exe_dir.mkdir(parents=True)
        (exe_dir / "leonida.exe").write_bytes(b"MZ" + b"\0" * 62)
    return checkout


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def setup_all(self, **leonida):
        game = make_game(self.root)
        checkout = make_leonida(self.root, **leonida)
        cfg = config.Config()
        cfg.runtime.leonida_dir = str(checkout)
        cfg.runtime.target = "x86_64-pc-windows-gnu"
        cfg.runtime.profile = "diag"
        cfg.logs_dir = self.root / "logs"
        scan = gamefs.GameScan(
            directory=game, entry_points=[game / "game_scarlett_master.exe"]
        )
        self.assertTrue(scan.ok)
        assessment = plan.assess("leonida", make_environment(), scan, cfg)
        return cfg, scan, assessment, checkout


class LeonidaPlanTests(Fixture):
    def test_finds_the_binary_and_its_launcher(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        self.assertTrue(assessment.can_run, [b.message for b in assessment.blockers])
        self.assertEqual(assessment.executable.parent.name, "diag")
        self.assertEqual(assessment.executable.parent.parent.name, "x86_64-pc-windows-gnu")
        self.assertEqual(assessment.executable.name, "leonida.exe")
        self.assertTrue(any("play-d3d12.ps1" in note for note in assessment.notes))

    def test_the_build_is_the_diag_one_with_mimalloc(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        argv = assessment.build_command
        self.assertEqual(argv[0], "cargo")
        self.assertEqual(argv[argv.index("-p") + 1], "leonida")
        self.assertEqual(argv[argv.index("--features") + 1], "diagnostics,mimalloc")
        self.assertEqual(argv[argv.index("--profile") + 1], "diag")
        self.assertEqual(argv[argv.index("--target") + 1], "x86_64-pc-windows-gnu")

    def test_a_release_build_asks_for_no_diagnostics(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        cfg.runtime.profile = "release"
        assessment = plan.assess("leonida", make_environment(), scan, cfg)
        self.assertIn("--release", assessment.build_command)
        self.assertNotIn("--features", assessment.build_command)

    def test_a_missing_checkout_says_where_to_get_it(self) -> None:
        game = make_game(self.root)
        cfg = config.Config()
        cfg.runtime.leonida_dir = str(self.root / "nope")
        cfg.logs_dir = self.root / "logs"
        scan = gamefs.GameScan(directory=game, entry_points=[game / "game_scarlett_master.exe"])
        assessment = plan.assess("leonida", make_environment(), scan, cfg)
        self.assertFalse(assessment.can_run)
        blocker = next(b for b in assessment.blockers if b.code == "source-missing")
        self.assertIn("ProjectLeonida/mandy", blocker.fix)

    def test_a_missing_launcher_blocks_the_run(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all(launcher=False)
        self.assertFalse(assessment.can_run)
        self.assertIn("no-launcher", {b.code for b in assessment.blockers})

    def test_a_checkout_not_built_yet_only_warns(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all(built=False)
        self.assertFalse(assessment.can_run)
        self.assertIn("not-built", {b.code for b in assessment.blockers})
        self.assertEqual(assessment.blockers[-1].severity, "warn")


class LeonidaPresetTests(Fixture):
    def test_the_preset_is_its_own_runtime(self) -> None:
        preset = presets.get("rx7600-leonida")
        self.assertEqual(preset.checkout, "leonida")
        self.assertEqual(preset.console, "series-x")
        # No VICTORY_* switches: its launcher sets LEONIDA_* defaults of its own.
        self.assertEqual(preset.env, {})
        self.assertIsNone(presets.safe_variant(preset))
        self.assertEqual(presets.runtime_for("rx7600-leonida"), "leonida")
        self.assertEqual(presets.runtime_for("rx7600-leonida+safe"), "victory")

    def test_other_presets_still_ask_for_victory(self) -> None:
        for name in ("rx7600-rdna-quality", "rx7600-rdna", "rx7600-fork"):
            self.assertEqual(presets.runtime_for(name), "victory", name)
        self.assertEqual(presets.runtime_for(""), "victory")
        self.assertEqual(presets.runtime_for("rx7600-rdna", preferred="xcl"), "xcl")

    def test_the_default_runtime_and_preset_are_unchanged(self) -> None:
        cfg = config.load(self.root / "no-such-file.toml")
        self.assertEqual(cfg.runtime.preferred, "victory")
        self.assertEqual(cfg.launch.preset, "")
        self.assertEqual(plan.RUNTIMES[0], "victory")
        # pick() still prefers victory when both are ready.
        ready = [plan.Assessment(runtime=n, can_run=True) for n in plan.RUNTIMES]
        self.assertEqual(plan.pick(ready, "victory").runtime, "victory")


class LeonidaLaunchTests(Fixture):
    def test_compose_runs_leonidas_own_launcher(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        cfg.launch.preset = "rx7600-leonida"
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.runtime, "leonida")
        self.assertEqual(result.argv[:2], ["powershell.exe", "-NoProfile"])
        self.assertEqual(result.argv[result.argv.index("-File") + 1],
                         str(checkout / "scripts" / "play-d3d12.ps1"))
        self.assertEqual(result.argv[result.argv.index("-Game") + 1], str(scan.directory))
        self.assertEqual(result.cwd, str(checkout))
        self.assertEqual(result.env["LEONIDA_GAME_DIR"], str(scan.directory))
        # victory's own config is not handed to another runtime.
        self.assertNotIn("VICTORY_CONFIG", result.env)
        self.assertNotIn("--console", result.argv)

    def test_series_x_is_the_default_and_series_s_is_asked_for(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        result = launch.compose(assessment, scan, cfg)
        self.assertNotIn("-SeriesS", result.argv)
        cfg.launch.console = "series-s"
        result = launch.compose(assessment, scan, cfg)
        self.assertIn("-SeriesS", result.argv)

    def test_inherited_leonida_switches_are_dropped_with_a_note(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        cfg.launch.preset = "rx7600-leonida"
        saved = dict(os.environ)
        os.environ["LEONIDA_TEXTURE_NO_WAIT"] = "1"
        os.environ["LEONIDA_DATA_DIR"] = r"D:\somewhere"
        try:
            result = launch.compose(assessment, scan, cfg)
        finally:
            os.environ.clear()
            os.environ.update(saved)
        self.assertNotIn("LEONIDA_TEXTURE_NO_WAIT", result.env)
        # A place, not a switch: kept.
        self.assertEqual(result.env["LEONIDA_DATA_DIR"], r"D:\somewhere")
        self.assertTrue(any("LEONIDA_TEXTURE_NO_WAIT" in note for note in result.notes))

    def test_extra_args_reach_the_launcher_and_extra_env_wins(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        cfg.launch.preset = "rx7600-leonida"
        cfg.launch.extra_args = ["-Resolution", "1440"]
        cfg.launch.extra_env = {"LEONIDA_CAPTURE": r"D:\caps"}
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.argv[-2:], ["-Resolution", "1440"])
        self.assertEqual(result.env["LEONIDA_CAPTURE"], r"D:\caps")

    def test_warp_is_noted_not_passed(self) -> None:
        cfg, scan, assessment, checkout = self.setup_all()
        cfg.launch.warp = True
        result = launch.compose(assessment, scan, cfg)
        self.assertTrue(any("WARP" in note for note in result.notes))
        self.assertFalse(any("warp" in arg.lower() for arg in result.argv))


if __name__ == "__main__":
    unittest.main()
