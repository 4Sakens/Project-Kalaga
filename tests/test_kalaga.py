"""Tests for the Project Kalaga tooling.

Run from the repository root:

    python -m unittest discover -s tests -v

A real 200 GiB dump is validated only when KALAGA_REAL_GAME points at it.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from kalaga import cli, config, doctor, gamefs, launch, plan

GAME_CONFIG = """\ufeff<?xml version="1.0" encoding="utf-8"?>
<Game configVersion="1">
  <MSAAppId>000000004060F900</MSAAppId>
  <TitleId>7952987A</TitleId>
  <StoreId>9NL3WWNZLZZN</StoreId>
  <Identity Name="RockstarGamesInc.28872443D20A7" Version="1.0.2.1" />
  <ShellVisuals DefaultDisplayName="Grand Theft Auto VI" PublisherDisplayName="Rockstar Games" />
  <ExecutableList>
    <Executable Name="game_scarlett_master.exe" Id="GTAO" TargetDeviceFamily="Scarlett" />
  </ExecutableList>
</Game>
"""


def bencode(value) -> bytes:
    if isinstance(value, bool):
        raise TypeError("bool is not a bencode type")
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, str):
        value = value.encode()
    if isinstance(value, bytes):
        return b"%d:%s" % (len(value), value)
    if isinstance(value, list):
        return b"l" + b"".join(bencode(v) for v in value) + b"e"
    if isinstance(value, dict):
        items = sorted(value.items(), key=lambda kv: kv[0] if isinstance(kv[0], bytes) else str(kv[0]).encode())
        return b"d" + b"".join(bencode(k) + bencode(v) for k, v in items) + b"e"
    raise TypeError(type(value))


def make_game(root: Path, *, magic: bytes = gamefs.RPF9_MAGIC, version: str = "1.0.2.1") -> Path:
    game = root / "GTA6.Xbox.v1.0.2.1"
    (game / "data" / "ttdb").mkdir(parents=True)
    (game / "pack" / "story000").mkdir(parents=True)
    cfg = GAME_CONFIG.replace('Version="1.0.2.1"', f'Version="{version}"')
    (game / "MicrosoftGame.Config").write_text(cfg, encoding="utf-8")
    (game / "game_scarlett_master.exe").write_bytes(b"MZ" + b"\0" * 62)
    (game / "common.rpf").write_bytes(magic + b"payload")
    (game / "pack" / "story000" / "story000.rpf").write_bytes(magic + b"more")
    (game / "data" / "ttdb" / "x.ttpf").write_bytes(b"data")
    return game


def make_environment(*, cargo=True, link=True, dxc=True) -> doctor.Environment:
    env = doctor.Environment(gpu="test gpu", ram_gib=32.0)
    env.tools = {
        "cargo": doctor.ToolInfo("cargo", "cargo" if cargo else None, "1.98.1"),
        "rustc": doctor.ToolInfo("rustc", "rustc" if cargo else None, "1.98.1"),
        "link": doctor.ToolInfo("link", "link" if link else None, "14.0"),
        "dxcompiler": doctor.ToolInfo("dxcompiler", "dxcompiler.dll" if dxc else None),
    }
    env.dxcompiler = "dxcompiler.dll" if dxc else ""
    return env


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)


class IdentityTests(TempCase):
    def test_reads_identity_with_bom(self) -> None:
        game = make_game(self.root)
        ident = gamefs.read_identity(game)
        self.assertEqual(ident.title_id, "7952987A")
        self.assertEqual(ident.version, "1.0.2.1")
        self.assertEqual(ident.name, "Grand Theft Auto VI")
        self.assertEqual(ident.publisher, "Rockstar Games")
        self.assertEqual(ident.executable, "game_scarlett_master.exe")
        self.assertTrue(ident.complete)

    def test_missing_config_is_empty_not_exception(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        ident = gamefs.read_identity(empty)
        self.assertFalse(ident.complete)


class ScanTests(TempCase):
    def test_valid_dump(self) -> None:
        game = make_game(self.root)
        scan = gamefs.scan(game, expected_title_id="7952987A", expected_version="1.0.2.1")
        self.assertTrue(scan.ok, [str(i) for i in scan.issues])
        self.assertEqual(len(scan.rpf_paths), 2)
        self.assertEqual(len(scan.entry_points), 1)
        self.assertEqual(scan.file_count, 5)
        self.assertGreater(scan.total_bytes, 0)
        self.assertFalse(scan.bad_archives)

    def test_bad_archive_magic_is_an_error(self) -> None:
        game = make_game(self.root, magic=b"PK\x03\x04")
        scan = gamefs.scan(game)
        codes = {issue.code for issue in scan.errors}
        self.assertIn("bad-archive", codes)
        self.assertFalse(scan.ok)

    def test_version_mismatch_is_an_error(self) -> None:
        game = make_game(self.root, version="1.0.0.0")
        scan = gamefs.scan(game, expected_version="1.0.2.1")
        self.assertIn("version-mismatch", {i.code for i in scan.errors})

    def test_missing_exe_is_an_error(self) -> None:
        game = make_game(self.root)
        (game / "game_scarlett_master.exe").unlink()
        scan = gamefs.scan(game)
        self.assertIn("exe-missing", {i.code for i in scan.errors})

    def test_missing_directory_is_a_warning(self) -> None:
        game = make_game(self.root)
        shutil.rmtree(game / "pack")
        scan = gamefs.scan(game)
        self.assertIn("missing-dir", {i.code for i in scan.warnings})
        self.assertTrue(scan.ok)

    def test_find_games_walks_into_subdirectories(self) -> None:
        make_game(self.root / "nested")
        found = gamefs.find_games(self.root)
        self.assertEqual(len(found), 1)
        self.assertTrue((found[0] / "MicrosoftGame.Config").is_file())


class ManifestTests(TempCase):
    def test_report_compares_names_and_sizes(self) -> None:
        game = make_game(self.root)
        torrent = self.root / "release.torrent"
        info = {
            b"name": b"GTA6.Xbox.v1.0.2.1",
            b"files": [
                {b"path": [b"common.rpf"], b"length": 11},
                {b"path": [b"pack", b"story000", b"story000.rpf"], b"length": 8},
                {b"path": [b"missing.rpf"], b"length": 5},
                {b"path": [b"data", b"ttdb", b"x.ttpf"], b"length": 999},
            ],
        }
        torrent.write_bytes(bencode({b"info": info}))
        report = gamefs.verify_manifest(game, torrent)
        self.assertEqual(report.expected_files, 4)
        self.assertEqual(report.present, 3)
        self.assertEqual([m[0] for m in report.missing], ["missing.rpf"])
        self.assertEqual(len(report.wrong_size), 1)
        self.assertFalse(report.exact)
        self.assertIn("game_scarlett_master.exe", report.extra)

    def test_exact_manifest(self) -> None:
        game = make_game(self.root)
        torrent = self.root / "release.torrent"
        entries = []
        for current, _dirs, files in os.walk(game):
            for filename in files:
                path = Path(current) / filename
                parts = list(path.relative_to(game).parts)
                entries.append(
                    {b"path": [p.encode() for p in parts], b"length": path.stat().st_size}
                )
        info = {b"name": b"GTA6.Xbox.v1.0.2.1", b"files": entries}
        torrent.write_bytes(bencode({b"info": info}))
        report = gamefs.verify_manifest(game, torrent)
        self.assertTrue(report.exact, report.to_dict())
        self.assertEqual(report.extra, [])
        self.assertEqual(report.expected_bytes, report.actual_bytes)

    def test_unreadable_manifest_does_not_raise(self) -> None:
        game = make_game(self.root)
        torrent = self.root / "broken.torrent"
        torrent.write_bytes(b"not bencode")
        report = gamefs.verify_manifest(game, torrent)
        self.assertEqual(report.present, 0)
        self.assertIn("unreadable", report.release)


class ConfigTests(TempCase):
    def test_loads_values_and_defaults(self) -> None:
        path = self.root / "kalaga.toml"
        path.write_text(
            "[game]\n"
            f"dir = '{self.root / 'game'}'\n"
            "expected_version = '1.0.2.1'\n"
            "[runtime]\n"
            "preferred = 'XCL'\n"
            "[launch]\n"
            "warp = true\n"
            "extra_env = { VICTORY_LOG = 'trace' }\n",
            encoding="utf-8",
        )
        cfg = config.load(path)
        self.assertEqual(cfg.game.expected_title_id, "7952987A")
        self.assertEqual(cfg.runtime.preferred, "xcl")
        self.assertEqual(cfg.runtime.xcl_dir, config.DEFAULT_XCL_DIR)
        self.assertTrue(cfg.launch.warp)
        self.assertEqual(cfg.launch.extra_env["VICTORY_LOG"], "trace")

    def test_a_missing_explicit_config_file_is_an_error(self) -> None:
        with self.assertRaises(FileNotFoundError):
            config.load(self.root / "absent.toml")


class PlanTests(TempCase):
    def _runtime(self, name: str) -> Path:
        runtime = self.root / name
        (runtime / "target" / "release").mkdir(parents=True)
        (runtime / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
        (runtime / "target" / "release" / "victory.exe").write_bytes(b"MZ")
        return runtime

    def _cfg(self, runtime: Path) -> config.Config:
        cfg = config.Config()
        cfg.runtime.victory_dir = str(runtime)
        cfg.runtime.xcl_dir = str(runtime)
        cfg.logs_dir = self.root / "logs"
        return cfg

    def test_victory_ready_when_everything_present(self) -> None:
        runtime = self._runtime("victory")
        game = make_game(self.root)
        scan = gamefs.scan(game)
        cfg = self._cfg(runtime)
        result = plan.assess("victory", make_environment(), scan, cfg)
        self.assertTrue(result.can_build, result.blockers)
        self.assertTrue(result.can_run, result.blockers)
        self.assertTrue(result.notes)

    def test_missing_linker_blocks_build(self) -> None:
        runtime = self._runtime("victory")
        game = make_game(self.root)
        cfg = self._cfg(runtime)
        result = plan.assess("victory", make_environment(link=False), gamefs.scan(game), cfg)
        self.assertFalse(result.can_build)
        self.assertIn("no-linker", {b.code for b in result.blockers})
        # The .exe is already built: a missing linker stops building, not running.
        self.assertTrue(result.can_run)

    def test_missing_linker_and_no_exe_cannot_run(self) -> None:
        runtime = self._runtime("victory")
        (runtime / "target" / "release" / "victory.exe").unlink()
        game = make_game(self.root)
        cfg = self._cfg(runtime)
        result = plan.assess("victory", make_environment(link=False), gamefs.scan(game), cfg)
        self.assertFalse(result.can_build)
        self.assertFalse(result.can_run)

    def test_missing_dxcompiler_blocks_run(self) -> None:
        runtime = self._runtime("victory")
        game = make_game(self.root)
        cfg = self._cfg(runtime)
        result = plan.assess("victory", make_environment(dxc=False), gamefs.scan(game), cfg)
        self.assertIn("no-dxcompiler", {b.code for b in result.blockers})
        self.assertFalse(result.can_run)

    def test_unbuilt_runtime_is_only_a_warning(self) -> None:
        runtime = self._runtime("victory")
        (runtime / "target" / "release" / "victory.exe").unlink()
        game = make_game(self.root)
        cfg = self._cfg(runtime)
        result = plan.assess("victory", make_environment(), gamefs.scan(game), cfg)
        self.assertTrue(result.can_build)
        self.assertIn("not-built", {b.code for b in result.warnings})

    def test_invalid_game_blocks_every_runtime(self) -> None:
        runtime = self._runtime("victory")
        game = make_game(self.root, magic=b"XXXX")
        cfg = self._cfg(runtime)
        result = plan.assess("victory", make_environment(), gamefs.scan(game), cfg)
        self.assertIn("game", {b.code for b in result.blockers})
        self.assertFalse(result.can_run)

    def test_target_triple_layout_is_found(self) -> None:
        runtime = self._runtime("victory")
        target_exe = runtime / "target" / "x86_64-pc-windows-gnullvm" / "release" / "victory.exe"
        target_exe.parent.mkdir(parents=True)
        target_exe.write_bytes(b"MZ")
        (runtime / "target" / "release" / "victory.exe").unlink()
        cfg = self._cfg(runtime)
        cfg.runtime.target = "x86_64-pc-windows-gnullvm"
        cfg.runtime.toolchain = "1.98.1-x86_64-pc-windows-gnu"
        result = plan.assess("victory", make_environment(), gamefs.scan(make_game(self.root)), cfg)
        self.assertEqual(result.executable, target_exe)
        self.assertIn("--target", result.build_command)
        self.assertIn("x86_64-pc-windows-gnullvm", result.build_command)
        self.assertIn("+1.98.1-x86_64-pc-windows-gnu", result.build_command)

    def test_missing_cargo_hint_names_the_runtime_s_own_setting(self) -> None:
        victory = self.root / "runtime"
        victory.mkdir()
        xcl = self.root / "VIctory"
        xcl.mkdir()
        game = make_game(self.root)
        cfg = config.Config()
        cfg.runtime.victory_dir = str(victory)
        cfg.runtime.xcl_dir = str(xcl)
        cfg.logs_dir = self.root / "logs"
        scan = gamefs.scan(game)

        victory_result = plan.assess("victory", make_environment(), scan, cfg)
        victory_hint = next(b for b in victory_result.blockers if b.code == "source-missing")
        self.assertIn("runtime.victory_dir", victory_hint.fix)

        xcl_result = plan.assess("xcl", make_environment(), scan, cfg)
        xcl_hint = next(b for b in xcl_result.blockers if b.code == "source-missing")
        self.assertIn("runtime.xcl_dir", xcl_hint.fix)

    def test_pick_prefers_configured_runtime(self) -> None:
        runtime = self._runtime("victory")
        game = make_game(self.root)
        cfg = self._cfg(runtime)
        assessments = plan.assess_all(make_environment(), gamefs.scan(game), cfg)
        chosen = plan.pick(assessments, "victory")
        self.assertEqual(chosen.runtime, "victory")
        self.assertTrue(chosen.can_run)


class LaunchTests(TempCase):
    def _setup(self):
        runtime = self.root / "victory"
        (runtime / "target" / "release").mkdir(parents=True)
        (runtime / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
        exe = runtime / "target" / "release" / "victory.exe"
        exe.write_bytes(b"MZ")
        game = make_game(self.root)
        cfg = config.Config()
        cfg.runtime.victory_dir = str(runtime)
        cfg.logs_dir = self.root / "logs"
        scan = gamefs.scan(game)
        assessment = plan.assess("victory", make_environment(), scan, cfg)
        self.assertTrue(assessment.can_run, assessment.blockers)
        return cfg, scan, assessment

    def test_a_built_exe_runs_without_build_tools(self) -> None:
        cfg, scan, _ = self._setup()
        env = make_environment(cargo=False, link=False)
        assessment = plan.assess("victory", env, scan, cfg)
        self.assertTrue(assessment.can_run, [b.message for b in assessment.errors])
        self.assertFalse(assessment.can_build)

    def test_command_shape(self) -> None:
        cfg, scan, assessment = self._setup()
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.argv[1:3], ["run", str(scan.entry_points[0])])
        self.assertIn("--execute", result.argv)
        self.assertEqual(result.argv[result.argv.index("--console") + 1], "series-x")
        self.assertEqual(result.env["VICTORY_LOG"], "info")
        self.assertNotIn("VICTORY_D3D12_WARP", result.env)
        self.assertTrue(result.log_path.parent.is_dir())

    def test_warp_flag_sets_env(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.warp = True
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.env["VICTORY_D3D12_WARP"], "1")

    def test_extra_env_and_args_are_appended(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.extra_env = {"VICTORY_GPU_TIMING": "1"}
        cfg.launch.extra_args = ["--strict"]
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.env["VICTORY_GPU_TIMING"], "1")
        self.assertEqual(result.argv[-1], "--strict")

    def test_preset_sets_console_and_switches(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-belobug-fast"
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.argv[result.argv.index("--console") + 1], "series-s")
        self.assertEqual(result.env["VICTORY_PORT_DESCRIPTORS"], "1")
        self.assertNotIn("VICTORY_TEXTURE_ROOM_PERCENT", result.env)
        self.assertTrue(any("rx7600-belobug-fast" in note for note in result.notes))

    def test_explicit_console_and_extra_env_beat_the_preset(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-belobug"
        cfg.launch.console = "series-x"
        cfg.launch.extra_env = {"VICTORY_WINDOW_BUDGET_MB": "1024", "VICTORY_LOG": "trace"}
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.argv[result.argv.index("--console") + 1], "series-x")
        self.assertEqual(result.env["VICTORY_WINDOW_BUDGET_MB"], "1024")
        self.assertEqual(result.env["VICTORY_LOG"], "trace")

    def test_preset_drops_inherited_switches_but_keeps_paths(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-belobug"
        saved = dict(os.environ)
        os.environ["VICTORY_SKIP_PIPELINES"] = "072f5fe96efd27e1"
        os.environ["VICTORY_DATA_DIR"] = "D:\\victory-data"
        try:
            result = launch.compose(assessment, scan, cfg)
        finally:
            os.environ.clear()
            os.environ.update(saved)
        self.assertNotIn("VICTORY_SKIP_PIPELINES", result.env)
        self.assertEqual(result.env["VICTORY_DATA_DIR"], "D:\\victory-data")
        self.assertTrue(any("VICTORY_SKIP_PIPELINES" in note for note in result.notes))

    def test_no_preset_keeps_inherited_switches(self) -> None:
        cfg, scan, assessment = self._setup()
        saved = dict(os.environ)
        os.environ["VICTORY_SKIP_PIPELINES"] = "072f5fe96efd27e1"
        try:
            result = launch.compose(assessment, scan, cfg)
        finally:
            os.environ.clear()
            os.environ.update(saved)
        self.assertEqual(result.env["VICTORY_SKIP_PIPELINES"], "072f5fe96efd27e1")

    def test_fork_preset_is_the_measured_config(self) -> None:
        from kalaga import presets
        preset = presets.get("rx7600-fork")
        self.assertEqual(preset.console, "series-x")
        self.assertNotIn("VICTORY_TEXTURE_NO_WAIT", preset.env)

    def test_fork_preset_carries_the_amd_skips(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-fork"
        result = launch.compose(assessment, scan, cfg)
        skips = result.env["VICTORY_SKIP_PIPELINES"].split(",")
        self.assertEqual(len(skips), 43)
        self.assertNotIn("VICTORY_PORT_CBV", result.env)

    def test_quality_preset_is_series_x_at_1080p(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-belobug-quality"
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.argv[result.argv.index("--console") + 1], "series-x")
        self.assertEqual(result.env["VICTORY_OUTPUT"], "1920x1080")
        self.assertEqual(result.env["VICTORY_RENDER_SCALE"], "1.0")
        self.assertEqual(result.env["VICTORY_PIPELINE_BOOK"], "1")
        self.assertEqual(result.env["VICTORY_WINDOW_BUDGET_MB"], "1536")

    def test_only_the_six_core_preset_sizes_pools(self) -> None:
        from kalaga import presets
        # rx7600-rdna-quality and its retail and bestlight siblings too:
        # measured faster on the 6-core 5600X; bestlight is quality's env
        # plus the ray-tracing switches.
        sized = lambda name: name.endswith("-6core") or name in (
            "rx7600-rdna-quality", "rx7600-rdna-retail", "rx7600-rdna-retail-fg",
            "rx7600-rdna-bestlight"
        )
        for name, preset in presets.PRESETS.items():
            if preset.checkout == "revictory":
                continue  # Port Gellhorn's preset sizes its pools to the PC (tests/test_revictory.py)
            env = presets.environment(preset)
            self.assertEqual("VICTORY_THIN_THREADS" in env, sized(name), name)
            self.assertNotIn("VICTORY_PIPELINE_WORKERS", env, name)
            self.assertNotIn("VICTORY_VIEW_THREADS", env, name)

    def test_8gb_presets_cap_textures_and_pin_unmeasured_card_buffers(self) -> None:
        from kalaga import presets
        # rdna 0148's live-budget cap is measured only on rx7600-rdna-quality
        # (docs/leonida-cpu.md, 4K at the boat); that preset leaves the cap to
        # the policy. Every other 8 GB preset pins the old 512 MB until it has
        # its own A/B, and the fork keeps its measured 1,024 MB.
        for name, preset in presets.PRESETS.items():
            env = presets.environment(preset)
            if preset.checkout in ("rdna", "belobug"):
                want = "4608" if preset.console == "series-x" else "5120"
                self.assertEqual(env.get("VICTORY_TEXTURE_BUDGET_MB"), want, name)
                if name in (
                    "rx7600-rdna-quality", "rx7600-rdna-retail", "rx7600-rdna-retail-fg",
                    "rx7600-rdna-bestlight"
                ):
                    self.assertNotIn("VICTORY_CARD_BUFFERS_MB", env, name)
                else:
                    self.assertEqual(env.get("VICTORY_CARD_BUFFERS_MB"), "512", name)
            elif name == "rx7600-fork":
                self.assertEqual(env.get("VICTORY_CARD_BUFFERS_MB"), "1024", name)
        quality_safe = presets.environment(presets.get("rx7600-rdna-quality+safe"))
        self.assertNotIn("VICTORY_CARD_BUFFERS_MB", quality_safe, "rx7600-rdna-quality+safe")
        balanced_safe = presets.environment(presets.get("rx7600-rdna-balanced+safe"))
        self.assertEqual(balanced_safe.get("VICTORY_CARD_BUFFERS_MB"), "512",
                         "rx7600-rdna-balanced+safe")

    def test_rdna_preset_carries_its_fast_set(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-rdna"
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.argv[result.argv.index("--console") + 1], "series-s")
        self.assertEqual(result.env["VICTORY_PORT_BUFFERS"], "1")
        self.assertEqual(result.env["VICTORY_INPLACE"], "2")

    def test_retail_preset_leaves_the_dynamic_resolution_to_the_title(self) -> None:
        # The retail Series X picture: the title's own dynamic resolution and
        # its own upscaler to the 4K output. The floor is set and the scale is
        # not pinned, so the title picks 1080-1440 lines by itself (rdna 0153).
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-rdna-retail"
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.argv[result.argv.index("--console") + 1], "series-x")
        self.assertEqual(result.env["VICTORY_OUTPUT"], "3840x2160")
        self.assertEqual(result.env["VICTORY_RENDER_SCALE_MIN"], "0.5")
        self.assertNotIn("VICTORY_RENDER_SCALE", result.env)
        # The HUD's size: the output is the console's 4K, as in quality.
        cfg.launch.preset = "rx7600-rdna-quality"
        quality = launch.compose(assessment, scan, cfg).env
        self.assertEqual(quality["VICTORY_OUTPUT"], result.env["VICTORY_OUTPUT"])
        self.assertEqual(quality["VICTORY_RENDER_SCALE"], "0.67")
        # Everything else is quality's: the two presets compose the same
        # environment except the picture keys (the fixed scale out, the floor
        # and the pacing in). Locked so a later quality change cannot drift
        # retail's switches, which docs/retail-preset.md promises.
        expected = dict(quality)
        del expected["VICTORY_RENDER_SCALE"]
        expected["VICTORY_RENDER_SCALE_MIN"] = "0.5"
        expected["VICTORY_TEARING"] = "0"
        self.assertEqual(result.env, expected)
        # Real-speed game time (VICTORY_MAX_STEP_MS=100): the world moves at
        # the wall clock down to 10 fps, as retail's 30 fps cadence does.
        self.assertEqual(result.env["VICTORY_MAX_STEP_MS"], "100")
        # Paced presents: no tearing.
        self.assertEqual(result.env["VICTORY_TEARING"], "0")
        self.assertEqual(result.env["VICTORY_TEXTURE_BUDGET_MB"], "4608")

    def test_bestlight_is_quality_plus_the_measured_rt_switches(self) -> None:
        # The preset ships the environment the runs measured (docs/ray-tracing.md):
        # quality's switches and exactly these four changes - ambient specular
        # included, because that is what the measured arms ran.
        from kalaga import presets

        base = presets.environment(presets.get("rx7600-rdna-quality"))
        light = presets.environment(presets.get("rx7600-rdna-bestlight"))
        self.assertEqual(base["VICTORY_AMBIENT_SPECULAR"], "1")
        base = dict(base)
        base.update(
            {
                "VICTORY_BVH_BUILDER": "1",
                "VICTORY_HW_BVH": "1",
                "VICTORY_BVH_BUILDER_AFTER": "200",
                "VICTORY_AMBIENT_SPECULAR": "0",
            }
        )
        self.assertEqual(light, base)

    def test_rdna_and_belobug_presets_play_at_real_speed_with_mouse_and_shared_saves(self) -> None:
        cfg, scan, assessment = self._setup()
        for name in ("rx7600-rdna", "rx7600-belobug-quality"):
            cfg.launch.preset = name
            env = launch.compose(assessment, scan, cfg).env
            self.assertEqual(env["VICTORY_MAX_STEP_MS"], "100", name)
            self.assertEqual(env["VICTORY_KBM_GTA"], "1", name)
            self.assertTrue(env["VICTORY_DATA_DIR"].endswith(str(Path("victory") / "data")), name)
        cfg.launch.preset = "rx7600-fork"
        env = launch.compose(assessment, scan, cfg).env
        self.assertNotIn("VICTORY_MAX_STEP_MS", env)  # the measured fork setup stays as it was

    def test_unprepared_build_is_flagged_until_prepare(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx7600-rdna"
        flagged = lambda: any("was not prepared" in n for n in launch.compose(assessment, scan, cfg).notes)
        self.assertTrue(flagged())
        launch.record_prepared(cfg, assessment.executable, "rx7600-rdna")
        self.assertFalse(flagged())
        cfg.launch.preset = "rx7600-rdna-quality"
        self.assertTrue(flagged())  # prepared with other switches
        cfg.launch.preset = "rx7600-rdna"
        assessment.executable.write_bytes(b"MZ rebuilt")
        self.assertTrue(flagged())  # a new build

    def test_safe_variant_keeps_picture_and_feel_but_drops_fast_ways(self) -> None:
        from kalaga import presets
        base = presets.get("rx7600-rdna-balanced")
        safe = presets.get("rx7600-rdna-balanced+safe")
        self.assertEqual(safe.console, base.console)
        for key in ("VICTORY_RENDER_SCALE", "VICTORY_TEXTURE_BUDGET_MB", "VICTORY_KBM_GTA", "VICTORY_FULLSCREEN"):
            self.assertEqual(safe.env[key], base.env[key], key)
        self.assertNotIn("VICTORY_PORT_CBV", safe.env)
        self.assertEqual(safe.env["VICTORY_UNDER_WIDE"], "0")
        self.assertNotIn("VICTORY_PORT_CBV", presets.get("rx7600-belobug-fast+safe").env)
        self.assertIsNone(presets.safe_variant(presets.get("rx7600-fork")))

    def test_unknown_preset_is_an_error(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.launch.preset = "rx9999"
        with self.assertRaises(RuntimeError):
            launch.compose(assessment, scan, cfg)

    def test_preset_is_read_from_config(self) -> None:
        path = self.root / "kalaga.toml"
        path.write_text("[launch]\npreset = 'rx7600-belobug'\n", encoding="utf-8")
        cfg = config.load(path)
        self.assertEqual(cfg.launch.preset, "rx7600-belobug")
        self.assertEqual(cfg.launch.console, "")

    def test_stage_dependencies_copies_dxc_once(self) -> None:
        cfg, scan, assessment = self._setup()
        dxc = self.root / "dxc"
        dxc.mkdir()
        (dxc / "dxcompiler.dll").write_bytes(b"x" * 16)
        (dxc / "dxil.dll").write_bytes(b"y" * 8)
        cfg.runtime.dxc_dir = str(dxc)
        staged = launch.stage_dependencies(assessment, cfg)
        self.assertEqual(len(staged), 2)
        self.assertTrue((assessment.executable.parent / "dxcompiler.dll").is_file())
        self.assertEqual(launch.stage_dependencies(assessment, cfg), [])

    def test_stage_dependencies_replaces_a_same_size_wrong_dxc(self) -> None:
        cfg, scan, assessment = self._setup()
        dxc = self.root / "dxc"
        dxc.mkdir()
        (dxc / "dxcompiler.dll").write_bytes(b"x" * 16)
        (dxc / "dxil.dll").write_bytes(b"y" * 8)
        cfg.runtime.dxc_dir = str(dxc)
        launch.stage_dependencies(assessment, cfg)
        destination = assessment.executable.parent / "dxcompiler.dll"
        destination.write_bytes(b"z" * 16)
        staged = launch.stage_dependencies(assessment, cfg)
        self.assertIn(destination, staged)
        self.assertEqual(destination.read_bytes(), b"x" * 16)

    def test_runs_from_source_checkout_with_explicit_config(self) -> None:
        cfg, scan, assessment = self._setup()
        runtime_toml = Path(cfg.runtime.victory_dir) / "victory.toml"
        runtime_toml.write_text("[paths]\n", encoding="utf-8")
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.cwd, str(Path(cfg.runtime.victory_dir)))
        self.assertEqual(result.env["VICTORY_CONFIG"], str(runtime_toml))

    def test_dxc_dir_is_exported(self) -> None:
        cfg, scan, assessment = self._setup()
        cfg.runtime.dxc_dir = r"D:\projectz-deps\dxc"
        result = launch.compose(assessment, scan, cfg)
        self.assertEqual(result.env["VICTORY_DXC_DIR"], cfg.runtime.dxc_dir)
        self.assertEqual(result.env["XCL_DXC_DIR"], cfg.runtime.dxc_dir)

    def test_compose_without_binary_raises(self) -> None:
        cfg, scan, assessment = self._setup()
        assessment.executable = None
        with self.assertRaises(RuntimeError):
            launch.compose(assessment, scan, cfg)

    def test_compose_without_staging_does_not_touch_fidelityfx(self) -> None:
        from unittest import mock
        cfg, scan, assessment = self._setup()
        cfg.launch.extra_env = {"VICTORY_FSR_4K": "quality"}
        with mock.patch.object(launch.fidelityfx, "stage_next_to") as staging:
            launch.compose(assessment, scan, cfg, stage=False)
        staging.assert_not_called()


class CliTests(TempCase):
    def _config(self, game: Path) -> Path:
        path = self.root / "kalaga.toml"
        path.write_text(
            f"[game]\ndir = '{game}'\nmanifest = ''\n[runtime]\nvictory_dir = '{self.root / 'nope'}'\n",
            encoding="utf-8",
        )
        return path

    def _run(self, argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            code = cli.main(argv)
        return code, buffer.getvalue()

    def test_bug_report_zips_the_newest_run_and_its_stats(self) -> None:
        import zipfile
        game = make_game(self.root)
        cfg = self._config(game)
        logs = self.root / "logs"
        logs.mkdir()
        cfg.write_text(f"logs_dir = '{logs}'\n" + cfg.read_text(encoding="utf-8")
                       + "[launch]\npreset = 'rx7600-rdna'\n", encoding="utf-8")
        run = "".join(SessionTests.line(f, 30.0, 12.0, 1800) for f in (19.0, 20.0, 21.0))
        (logs / "victory-1.log").write_text("x WARN victory: something odd\n" + run, encoding="utf-8")
        out_zip = self.root / "b.zip"
        code, out = self._run(["bug", "--config", str(cfg), "--out", str(out_zip), "black road near the pier"])
        self.assertEqual(code, 0, out)
        names = zipfile.ZipFile(out_zip).namelist()
        self.assertTrue(any(n.endswith("victory-1.log") for n in names), names)
        report = next(zipfile.ZipFile(out_zip).read(n).decode() for n in names if n.endswith("report.md"))
        self.assertIn("black road near the pier", report)
        self.assertIn("VICTORY_TEXTURE_BUDGET_MB", report)
        self.assertIn("3 s in the world", report)
        self.assertIn("something odd", report)

    def test_validate_ok(self) -> None:
        game = make_game(self.root)
        cfg = self._config(game)
        code, out = self._run(["validate", "--config", str(cfg), "--game", str(game)])
        self.assertEqual(code, 0, out)
        self.assertIn("result     : OK", out)

    def test_validate_fails_on_bad_dump(self) -> None:
        game = make_game(self.root, magic=b"ZZZZ")
        cfg = self._config(game)
        code, out = self._run(["validate", "--config", str(cfg), "--game", str(game)])
        self.assertEqual(code, cli.EXIT_INVALID_GAME, out)
        self.assertIn("INVALID", out)

    def test_locate_json(self) -> None:
        game = make_game(self.root / "root")
        cfg_path = self.root / "locate.toml"
        cfg_path.write_text(
            f"[game]\nroot = '{self.root / 'root'}'\n", encoding="utf-8"
        )
        code, out = self._run(["locate", "--config", str(cfg_path), "--json"])
        self.assertEqual(code, 0, out)
        payload = json.loads(out)
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["title_id"], "7952987A")
        self.assertTrue(payload[0]["matches_expected"])

    def test_launch_without_build_reports_blockers(self) -> None:
        game = make_game(self.root)
        cfg = self._config(game)
        code, out = self._run(["launch", "--config", str(cfg), "--runtime", "victory", "--dry-run"])
        self.assertEqual(code, cli.EXIT_NOT_READY, out)
        self.assertIn("not ready", out)

    def test_report_writes_json(self) -> None:
        game = make_game(self.root)
        cfg = self._config(game)
        out_path = self.root / "report.json"
        code, out = self._run(["report", "--config", str(cfg), "--out", str(out_path), "--quiet"])
        self.assertEqual(code, 0, out)
        payload = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["game"]["identity"]["title_id"], "7952987A")
        self.assertTrue(payload["game"]["ok"])
        # victory, xcl, and mandy's own runtime (runtime.leonida_dir).
        self.assertEqual(len(payload["runtimes"]), len(plan.RUNTIMES))
        self.assertIn("leonida", {r["runtime"] for r in payload["runtimes"]})

    def test_a_malformed_config_is_a_usage_error(self) -> None:
        path = self.root / "bad.toml"
        path.write_text("[broken", encoding="utf-8")
        code, out = self._run(["locate", "--config", str(path)])
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("error:", out)

    def test_a_missing_explicit_config_is_a_usage_error(self) -> None:
        code, out = self._run(["locate", "--config", str(self.root / "absent.toml")])
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("config file not found", out)

    def test_locate_json_without_a_game_fails(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        path = self.root / "empty.toml"
        path.write_text(f"[game]\nroot = '{empty}'\n", encoding="utf-8")
        code, out = self._run(["locate", "--config", str(path), "--json"])
        self.assertEqual(code, cli.EXIT_INVALID_GAME)
        self.assertEqual(json.loads(out), [])

    def _dry_run_setup(self):
        runtime = self.root / "runtime"
        (runtime / "target" / "release").mkdir(parents=True)
        (runtime / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
        (runtime / "target" / "release" / "victory.exe").write_bytes(b"MZ")
        game = make_game(self.root)
        path = self.root / "dry-run.toml"
        path.write_text(
            f"logs_dir = '{self.root / 'logs'}'\n"
            f"[game]\ndir = '{game}'\n"
            f"[runtime]\nvictory_dir = '{runtime}'\n",
            encoding="utf-8",
        )
        scan = gamefs.scan(game)
        cfg = config.Config()
        cfg.runtime.victory_dir = str(runtime)
        cfg.logs_dir = self.root / "logs"
        assessment = plan.assess("victory", make_environment(), scan, cfg)
        self.assertTrue(assessment.can_run, assessment.blockers)
        return path, scan, cfg, assessment

    def test_launch_dry_run_stages_nothing(self) -> None:
        from unittest import mock
        path, scan, cfg, assessment = self._dry_run_setup()
        with mock.patch.object(cli.doctor, "detect", return_value=make_environment()), \
                mock.patch.object(cli.plan, "assess", return_value=assessment), \
                mock.patch.object(cli.launch, "stage_dependencies") as staged:
            code, out = self._run(["launch", "--config", str(path), "--dry-run"])
        self.assertEqual(code, cli.EXIT_OK, out)
        staged.assert_not_called()
        self.assertFalse((self.root / "logs").exists())

    def test_prepare_dry_run_stages_nothing(self) -> None:
        from unittest import mock
        path, _scan, _cfg, assessment = self._dry_run_setup()
        with mock.patch.object(cli.doctor, "detect", return_value=make_environment()), \
                mock.patch.object(cli.plan, "assess", return_value=assessment), \
                mock.patch.object(cli.launch, "stage_dependencies") as staged:
            code, out = self._run(
                ["prepare", "--config", str(path), "--dry-run", "--skip-prompts"]
            )
        self.assertEqual(code, cli.EXIT_OK, out)
        staged.assert_not_called()
        self.assertFalse((self.root / "logs").exists())

    def test_build_dry_run_stages_nothing(self) -> None:
        from unittest import mock
        path, _scan, _cfg, _assessment = self._dry_run_setup()
        with mock.patch.object(cli.doctor, "detect", return_value=make_environment()):
            code, out = self._run(["build", "--config", str(path), "--dry-run"])
        self.assertEqual(code, cli.EXIT_OK, out)
        self.assertFalse((self.root / "logs").exists())


@unittest.skipUnless(
    os.environ.get("KALAGA_REAL_GAME"),
    "set KALAGA_REAL_GAME to a real dump to run the integration check",
)
class RealDumpTests(unittest.TestCase):
    def test_real_dump_validates(self) -> None:
        scan = gamefs.scan(
            os.environ["KALAGA_REAL_GAME"],
            expected_title_id="7952987A",
            expected_version="1.0.2.1",
        )
        self.assertTrue(scan.ok, [str(i) for i in scan.issues])
        self.assertGreaterEqual(len(scan.rpf_paths), 20)


class PrepareTests(unittest.TestCase):
    def test_fresh_cache_warm_failure_is_recognised(self) -> None:
        from kalaga import cli
        out = ("Error: opening C:\\Users\\x\\AppData\\Local\\victory\\cache\\pipelines\\warm-done.txt\n\n"
               "Caused by:\n    The system cannot find the path specified. (os error 3)")
        self.assertTrue(cli._fresh_cache_warm_failure(out))
        self.assertFalse(cli._fresh_cache_warm_failure("Error: device removed (0x887A0005)"))


class UpstreamPatchTests(unittest.TestCase):
    """kalaga patches: one bad patch is backed out, the rest still go in."""

    def setUp(self) -> None:
        import shutil
        import subprocess
        if shutil.which("git") is None:
            self.skipTest("git not installed")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "runtime"
        self.repo.mkdir()
        self.git = lambda *a: subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],
            cwd=self.repo, check=True, capture_output=True, text=True,
        ).stdout
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        (self.repo / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _patch(self, name: str, old: str, new: str, folder: Path) -> None:
        (self.repo / "a.txt").write_text(old.replace("two", new), encoding="utf-8", newline="\n")
        self.git("commit", "-qam", name)
        (folder / f"{name}.patch").write_text(
            self.git("format-patch", "--stdout", "-1"), encoding="utf-8", newline="\n")
        self.git("reset", "-q", "--hard", self.base)

    def test_a_patch_that_does_not_apply_is_skipped_and_reported(self) -> None:
        from kalaga import upstream
        series = self.root / "patches" / "demo"
        series.mkdir(parents=True)
        (series / "UPSTREAM.toml").write_text(
            f'repo = "x"\nbranch = "main"\ncommit = "{self.base}"\n', encoding="utf-8")
        text = "one\ntwo\nthree\n"
        self._patch("0001-good", text, "TWO", series)
        # 0002 expects a line that 0001 already changed differently: conflicts.
        self._patch("0002-clash", text, "deux", series)
        (self.repo / "b.txt").write_text("b\n", encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "0003-other")
        (series / "0003-other.patch").write_text(
            self.git("format-patch", "--stdout", "-1"), encoding="utf-8", newline="\n")
        self.git("reset", "-q", "--hard", self.base)

        report = upstream.apply(upstream.load("demo", root=self.root / "patches"), self.repo)
        self.assertEqual([o.applied for o in report.outcomes], [True, False, True])
        self.assertEqual((self.repo / "a.txt").read_text(encoding="utf-8"), "one\nTWO\nthree\n")
        self.assertTrue((self.repo / "b.txt").is_file())
        self.assertEqual(self.git("status", "--porcelain").strip(), "")
        self.assertIn("did not apply", report.markdown())

    def test_shipped_series_have_a_pinned_base(self) -> None:
        from kalaga import upstream
        for name in ("rdna", "belobug"):
            series = upstream.load(name)
            self.assertEqual(len(series.commit), 40, name)
            self.assertGreater(len(series.patches), 0, name)


class CandidateTests(unittest.TestCase):
    """kalaga candidates tries each PR on the patched checkout and backs it out."""

    def test_applies_conflicts_and_already_in(self) -> None:
        import shutil
        import subprocess
        from kalaga import candidates
        if shutil.which("git") is None:
            self.skipTest("git not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(cwd, *a):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                                       "-c", "core.autocrlf=false", *a], cwd=cwd,
                                      check=True, capture_output=True, text=True).stdout.strip()
            up = root / "up"
            up.mkdir()
            git(up, "init", "-q", "-b", "main")
            git(up, "config", "core.autocrlf", "false")
            (up / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8", newline="\n")
            (up / "b.txt").write_text("b\n", encoding="utf-8", newline="\n")
            git(up, "add", "."); git(up, "commit", "-qm", "base")
            base = git(up, "rev-parse", "HEAD")
            def pr(n, path, text, subject):
                git(up, "checkout", "-q", "-b", f"pr{n}", base)
                (up / path).write_text(text, encoding="utf-8", newline="\n")
                git(up, "commit", "-qam", subject)
                git(up, "update-ref", f"refs/pull/{n}/head", "HEAD")
                git(up, "checkout", "-q", "main")
            pr(1, "b.txt", "b changed\n", "Change b")
            pr(2, "a.txt", "one\nTWO\nthree\n", "Shout two")
            pr(3, "a.txt", "one\nzwei\nthree\n", "Already taken (#9)")
            co = root / "co"
            git(root, "clone", "-q", "-c", "core.autocrlf=false", str(up), str(co))
            (co / "a.txt").write_text("one\nzwei\nthree\n", encoding="utf-8", newline="\n")
            git(co, "commit", "-qam", "Already taken")  # our series' version of PR 3
            head = git(co, "rev-parse", "HEAD")
            make = lambda n: candidates.PullRequest("o/r", n, f"pr {n}", "u", "", 1, clone_url=str(up))
            taken = {candidates.normalise("Already taken")}
            results = [candidates.try_pr(co, make(n), taken) for n in (1, 2, 3)]
            self.assertEqual([r.result for r in results], ["applies", "conflicts", "already in"])
            self.assertEqual(results[0].files, ["b.txt"])
            self.assertEqual(git(co, "rev-parse", "HEAD"), head)
            self.assertEqual(git(co, "status", "--porcelain"), "")
            text = candidates.markdown("rdna", results, 3)
            self.assertIn("1 apply cleanly", text)


class SeriesStampTests(unittest.TestCase):
    """kalaga home patches a checkout again when the series changed."""

    def test_fingerprint_follows_patch_bytes_and_base(self) -> None:
        from kalaga import upstream
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "x").mkdir()
            (root / "x" / "UPSTREAM.toml").write_text(
                'repo = "r"\nbranch = "main"\ncommit = "aaaa"\n', encoding="utf-8")
            (root / "x" / "0001-a.patch").write_text("one", encoding="utf-8")
            first = upstream.fingerprint(upstream.load("x", root))
            (root / "x" / "0001-a.patch").write_text("two", encoding="utf-8")
            second = upstream.fingerprint(upstream.load("x", root))
            self.assertNotEqual(first, second)
            checkout = root / "co"
            (checkout / ".git").mkdir(parents=True)
            self.assertIsNone(upstream.applied_fingerprint(checkout))
            upstream.write_fingerprint(checkout, upstream.load("x", root))
            self.assertEqual(upstream.applied_fingerprint(checkout), second)


class SessionTests(unittest.TestCase):
    """kalaga session reads the runtime's once-a-second frame line."""

    @staticmethod
    def line(fps: float, cpu: float, gpu: float, draws: int, dropped: int = 0, making: int = 0) -> str:
        # The format string in victory-gpu/src/host.rs (VIctory-RDNA, Belobug, Vice-Tay).
        return (
            f"2026-11-27T20:00:00Z INFO victory_gpu::host: {fps:.1f} fps, {1000 / fps:.1f} ms/frame "
            f"({cpu:.1f} preparing: copies 3.1 ms 12.0 MB, textures 1.2 ms 4.0 MB; {gpu:.1f} on the "
            f"GPU; 0.4 copying back 1.0 MB), {draws} draws/frame, dropped {dropped} without a host "
            f"pipeline ({making} being made) and 0 indirect; heap buffers 1.0 passes 0.2 ms; "
            "texture slots written so far: 10 placed, 3 of objects; ...\n"
        )

    def test_screenshot_waits_for_seconds_in_the_world(self) -> None:
        from unittest import mock
        from kalaga import session
        shooter = session.ScreenShooter(Path(tempfile.gettempdir()) / "kalaga-none.png", after=3)
        started = []
        with mock.patch.object(session.sys, "platform", "win32"), \
                mock.patch.object(session.threading, "Thread",
                                  side_effect=lambda **kw: mock.Mock(start=lambda: started.append(1))):
            for line in ["loading\n", self.line(60.0, 2.0, 1.0, 40), self.line(20.0, 30.0, 12.0, 1800),
                         self.line(20.0, 30.0, 12.0, 1800)]:
                shooter.feed(line)
            self.assertEqual(started, [])
            shooter.feed(self.line(20.0, 30.0, 12.0, 1800))
            shooter.feed(self.line(20.0, 30.0, 12.0, 1800))
        self.assertEqual(started, [1])
        self.assertEqual(shooter.world_seconds, 3)

    def test_input_kinds_tell_whether_the_game_has_keyboard_prompts(self) -> None:
        from kalaga import session
        log = ("x INFO victory_hle::modules::gameinput: the title asks for gamepad input kind=0x40000 how=\"current reading\"\n"
               "x INFO victory_hle::modules::gameinput: the title asks for keyboard input kind=0x10 how=\"device callback\"\n"
               "x INFO victory_hle::modules::gameinput: the title asks for gamepad input kind=0x40000\n")
        self.assertEqual(session.input_kinds(log), ["gamepad", "keyboard"])
        self.assertIn("keyboard button prompts of its own", session.keyboard_prompts_note(["gamepad", "keyboard"]))
        self.assertIn("button icons swapped", session.keyboard_prompts_note(["gamepad", "UI navigation"]))
        self.assertIn("not in this log", session.keyboard_prompts_note([]))

    def test_parses_and_keeps_only_seconds_in_the_world(self) -> None:
        from kalaga import session
        text = "boot noise\n" + self.line(60.0, 2.0, 1.0, 40) + "".join(
            self.line(f, 30.0, 12.0, 1800, dropped=2) for f in (20.0, 21.0, 22.0, 8.0, 21.5))
        result = session.Result("p", session.parse(text))
        self.assertEqual(len(result.seconds), 6)
        st = result.stats()
        self.assertEqual(st["world_s"], 5)
        self.assertEqual(st["fps_median"], 21.0)
        self.assertEqual(st["hitches"], 1)
        self.assertEqual(st["fps_1pct"], 8.0)
        self.assertEqual(result.bound(), "CPU")

    def test_gpu_bound_and_never_in_the_world(self) -> None:
        from kalaga import session
        gpu = session.Result("g", session.parse(self.line(12.0, 20.0, 70.0, 2500)), 24.5, 7.6, 0)
        none = session.Result("n", session.parse(self.line(60.0, 1.0, 1.0, 10)), None, None, 1)
        self.assertEqual(gpu.bound(), "GPU")
        table = session.table([gpu, none])
        self.assertIn("24.5 GB", table)
        self.assertIn("7.6 GB", table)
        self.assertIn("never reached the world", table)

    def test_a_run_stopped_on_schedule_is_not_a_crash(self) -> None:
        from kalaga import session
        self.assertEqual(session.exit_label(1, "...\n# timed out after 390s\n"), "time up")
        self.assertEqual(session.exit_label(3221225477, "...\n"), 3221225477)

    def _run(self, name, fps, vram=6.0, ram=24.0, exit_code="time up", seconds=120):
        from kalaga import session
        text = "".join(self.line(fps, 30.0, 20.0, 1800) for _ in range(seconds))
        return session.Result(name, session.parse(text), ram, vram, exit_code)

    def test_pick_prefers_the_better_picture_within_reach(self) -> None:
        from kalaga import session
        ranks = {"s": 1, "balanced": 2, "native": 3}
        pick = session.choose([self._run("s", 22.0), self._run("balanced", 20.0), self._run("native", 16.0)], ranks)
        self.assertEqual(pick.preset, "balanced")  # native is > 15 % slower and under 18

    def test_pick_drops_crashes_and_overfull_vram(self) -> None:
        from kalaga import session
        ranks = {"s": 1, "balanced": 2, "native": 3}
        pick = session.choose([self._run("s", 22.0), self._run("balanced", 21.5, vram=7.9),
                               self._run("native", 21.0, exit_code=5)], ranks)
        self.assertEqual(pick.preset, "s")
        self.assertEqual({d[0] for d in pick.dropped}, {"balanced", "native"})

    def test_pick_falls_back_to_the_fastest_and_reports_none_when_all_fail(self) -> None:
        from kalaga import session
        ranks = {"s": 1, "native": 3}
        self.assertEqual(session.choose([self._run("s", 14.0), self._run("native", 10.0)], ranks).preset, "s")
        self.assertIsNone(session.choose([self._run("s", 14.0, exit_code=5)], ranks).preset)

    def test_set_preset_in_config(self) -> None:
        from kalaga import session
        text = "[game]\ndir = 'D:\\g'\n\n[launch]\npreset = 'old'\nconsole = ''\n\n[runtime]\nx = 1\n"
        out = session.set_preset_in_config(text, "rx7600-rdna-balanced")
        self.assertIn("[launch]\npreset = 'rx7600-rdna-balanced'\nconsole = ''", out)
        self.assertIn("[runtime]\nx = 1", out)
        self.assertIn("[launch]\npreset = 'p'", session.set_preset_in_config("[launch]\nconsole = ''\n", "p"))
        self.assertTrue(session.set_preset_in_config("[game]\n", "p").endswith("[launch]\npreset = 'p'\n"))

    def test_default_session_presets_exist(self) -> None:
        from kalaga import cli, presets
        for checkout, names in cli.DEFAULT_SESSION.items():
            for name in names:
                self.assertEqual(presets.get(name).checkout, checkout, name)


class TuneTests(unittest.TestCase):
    """kalaga tune keeps a switch off only when it is measurably faster off."""

    @staticmethod
    def st(fps: float, low: float | None = None) -> dict:
        return {"world_s": 180, "fps_median": fps, "fps_p10": fps - 2, "fps_p90": fps + 2,
                "fps_1pct": fps - 5 if low is None else low, "cpu_ms": 30.0, "gpu_ms": 20.0, "hitches": 0}

    def test_faster_off_past_the_margin_is_turned_off(self) -> None:
        from kalaga import tune
        verdicts = tune.decide([self.st(30.0), self.st(30.0)], {
            "prelude-pool": (self.st(32.0), False),   # +6.7 %
            "passes-hot": (self.st(30.6), False),     # +2 %: noise
            "tearing": (self.st(33.0, low=10.0), False),  # faster, but the 1% low fell
            "thin-bake": (self.st(35.0), False),      # picture: report only
            "ask-gap": ({"world_s": 0}, True),        # crashed
        })
        got = {v.toggle.name: v.action for v in verdicts}
        self.assertEqual(got, {"prelude-pool": "turn off", "passes-hot": "keep", "tearing": "keep",
                               "thin-bake": "report", "ask-gap": "keep"})

    def test_drift_between_the_preset_runs_widens_the_margin(self) -> None:
        from kalaga import tune
        # The preset ran 28 then 31 fps: a 6.7 % gain is within that drift + 4 %.
        verdicts = tune.decide([self.st(28.0), self.st(31.0)], {"prelude-pool": (self.st(31.6), False)})
        self.assertEqual(verdicts[0].action, "keep")

    def test_no_reference_no_verdict(self) -> None:
        from kalaga import tune
        verdicts = tune.decide([{"world_s": 0}], {"tearing": (self.st(30.0), False)})
        self.assertEqual(verdicts[0].action, "no data")

    def test_extra_env_written_into_the_config(self) -> None:
        from kalaga import tune
        text = "[launch]\npreset = 'rx7600-rdna'\n"
        out = tune.set_extra_env_in_config(text, {"VICTORY_PRELUDE_POOL": "0"})
        self.assertIn('[launch.extra_env]', out)
        self.assertIn('VICTORY_PRELUDE_POOL = "0"', out)
        again = tune.set_extra_env_in_config(out + "[other]\nx = 1\n", {"VICTORY_PRELUDE_POOL": "1", "VICTORY_TEARING": "0"})
        self.assertEqual(again.count("VICTORY_PRELUDE_POOL"), 1)
        self.assertIn('VICTORY_PRELUDE_POOL = "1"', again)
        self.assertIn('VICTORY_TEARING = "0"', again)
        self.assertLess(again.index("VICTORY_TEARING"), again.index("[other]"))
        import tomllib
        self.assertEqual(tomllib.loads(again)["launch"]["extra_env"]["VICTORY_TEARING"], "0")

    def test_known_switches_are_set_by_some_rdna_preset_or_default_on(self) -> None:
        from kalaga import presets, tune
        for t in tune.TOGGLES:
            self.assertTrue(t.kind in ("speed", "picture"), t.name)
        fast = presets.environment(presets.get("rx7600-rdna"))
        # The askgap switch is what rx7600-rdna-askgap adds; a tune of it has nothing to try there.
        self.assertNotEqual(fast.get("VICTORY_ASK_GAP_KB"), "1024")

    def test_cli_has_tune(self) -> None:
        parser = cli.build_parser() if hasattr(cli, "build_parser") else None
        if parser is None:
            self.skipTest("no build_parser")
        args = parser.parse_args(["tune", "--switches", "tearing", "--no-pause"])
        self.assertEqual(args.switches, "tearing")


class AuditFixTests(TempCase):
    """Fixes from the 2026-11-28 audit."""

    def test_manifest_paths_use_this_systems_separator(self) -> None:
        from kalaga import bencode as bc
        torrent = self.root / "t.torrent"
        torrent.write_bytes(bencode({b"info": {b"name": b"x", b"files": [
            {b"path": [b"pack", b"a.rpf"], b"length": 1}]}}))
        _name, entries = bc.file_entries(torrent)
        self.assertEqual(entries, [(os.path.join("pack", "a.rpf"), 1)])

    def test_builds_target_this_cpu_by_default(self) -> None:
        self.assertEqual(config.RuntimeConfig().target_cpu, "native")
        path = self.root / "k.toml"
        path.write_text("[runtime]\ntarget_cpu = ''\n", encoding="utf-8")
        self.assertEqual(config.load(str(path)).runtime.target_cpu, "")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
