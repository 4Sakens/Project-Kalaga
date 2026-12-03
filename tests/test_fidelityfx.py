"""The launcher's FidelityFX SDK staging and the frame-generation preset."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from kalaga import fidelityfx, launch, presets


def _fake_fetch(payloads: dict[str, bytes]):
    calls: list[str] = []

    def fetch(url: str, destination: Path) -> None:
        name = url.rsplit("/", 1)[-1]
        calls.append(name)
        destination.write_bytes(payloads[name])

    return fetch, calls


class StagingTest(unittest.TestCase):
    def test_the_pinned_files_are_the_two_the_runtime_loads(self):
        self.assertEqual(
            set(fidelityfx.FILES),
            {"amd_fidelityfx_upscaler_dx12.dll",
             "amd_fidelityfx_framegeneration_dx12.dll"},
        )
        self.assertTrue(all(len(d) == 64 for d in fidelityfx.FILES.values()))
        self.assertIn(f"v{fidelityfx.VERSION}", fidelityfx.BASE)

    def test_downloads_verifies_and_reuses(self):
        payloads = {name: f"bytes of {name}".encode() for name in fidelityfx.FILES}
        digests = {name: hashlib.sha256(data).hexdigest() for name, data in payloads.items()}
        saved = dict(fidelityfx.FILES)
        try:
            fidelityfx.FILES.update(digests)
            fetch, calls = _fake_fetch(payloads)
            with tempfile.TemporaryDirectory() as tmp:
                paths = fidelityfx.ensure(Path(tmp), fetch)
                self.assertEqual([p.name for p in paths], list(fidelityfx.FILES))
                self.assertEqual(sorted(calls), sorted(fidelityfx.FILES))
                # A second time: nothing downloaded again.
                calls.clear()
                fidelityfx.ensure(Path(tmp), fetch)
                self.assertEqual(calls, [])
        finally:
            fidelityfx.FILES.clear()
            fidelityfx.FILES.update(saved)

    def test_a_file_that_is_not_amds_is_refused(self):
        payloads = {name: b"not amd's" for name in fidelityfx.FILES}
        fetch, _ = _fake_fetch(payloads)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OSError) as caught:
                fidelityfx.ensure(Path(tmp), fetch)
            self.assertIn("not AMD's FidelityFX SDK", str(caught.exception))

    def test_stage_next_to_copies_beside_the_runtime(self):
        payloads = {name: f"body {name}".encode() for name in fidelityfx.FILES}
        digests = {name: hashlib.sha256(data).hexdigest() for name, data in payloads.items()}
        saved = dict(fidelityfx.FILES)
        try:
            fidelityfx.FILES.update(digests)
            fetch, _ = _fake_fetch(payloads)
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / "runtime"
                exe.mkdir()
                staged = fidelityfx.stage_next_to(exe, Path(tmp) / "deps", fetch)
                self.assertEqual({p.parent for p in staged}, {exe})
                self.assertTrue(all(p.is_file() for p in staged))
        finally:
            fidelityfx.FILES.clear()
            fidelityfx.FILES.update(saved)

    def test_stage_next_to_replaces_a_same_size_wrong_file(self):
        payloads = {name: f"body {name}".encode() for name in fidelityfx.FILES}
        digests = {name: hashlib.sha256(data).hexdigest() for name, data in payloads.items()}
        saved = dict(fidelityfx.FILES)
        try:
            fidelityfx.FILES.update(digests)
            fetch, _ = _fake_fetch(payloads)
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / "runtime"
                exe.mkdir()
                for name, data in payloads.items():
                    (exe / name).write_bytes(b"x" * len(data))
                staged = fidelityfx.stage_next_to(exe, Path(tmp) / "deps", fetch)
                self.assertEqual({p.name: p.read_bytes() for p in staged}, payloads)
        finally:
            fidelityfx.FILES.clear()
            fidelityfx.FILES.update(saved)


class SwitchesTest(unittest.TestCase):
    def test_the_two_names_for_frame_generation(self):
        self.assertTrue(launch.frame_generation_requested({"VICTORY_FRAMEGEN": "1"}))
        self.assertTrue(launch.frame_generation_requested({"VICTORY_FIDELITYFX_FRAMEGEN": "1"}))
        self.assertFalse(launch.frame_generation_requested({}))
        self.assertFalse(launch.frame_generation_requested({"VICTORY_FRAMEGEN": "0"}))

    def test_fsr_is_asked_for_by_its_preset_name(self):
        self.assertTrue(launch.fsr_requested({"VICTORY_FSR_4K": "quality"}))
        self.assertFalse(launch.fsr_requested({}))
        self.assertFalse(launch.fsr_requested({"VICTORY_FSR_4K": "0"}))

    def test_the_framegen_preset_is_opt_in_and_series_x(self):
        preset = presets.get("rx7600-rdna-framegen-6core")
        self.assertEqual(preset.console, "series-x")
        self.assertTrue(preset.env["VICTORY_FRAMEGEN"] == "1")
        self.assertEqual(preset.env["VICTORY_FSR_4K"], "quality")
        self.assertEqual(preset.env["VICTORY_OUTPUT"], "3840x2160")
        # The FSR profile sets the render size; the title's own upscaler's
        # scale constant is left alone.
        self.assertNotIn("VICTORY_RENDER_SCALE", preset.env)
        # Retail's picture with frame generation: the same switches and 4K
        # output, at the fixed scale FSR's path takes (performance = 1920x1080,
        # where retail's dynamic resolution sits on this card).
        retail = presets.get("rx7600-rdna-retail-fg")
        self.assertEqual(retail.console, "series-x")
        self.assertEqual(retail.env["VICTORY_FRAMEGEN"], "1")
        self.assertEqual(retail.env["VICTORY_FSR_4K"], "performance")
        self.assertEqual(retail.env["VICTORY_OUTPUT"], "3840x2160")
        self.assertEqual(retail.env["VICTORY_TEARING"], "0")
        # The UI layer's copy and the proxy's composition of it stop the title
        # at the world's first generated frames on the RX 7600 here
        # (docs/performance.md): the title draws its own UI into the frame and
        # the generated ones carry it interpolated.
        self.assertEqual(retail.env["VICTORY_FRAMEGEN_UI"], "0")
        self.assertEqual(retail.env["VICTORY_FRAMEGEN_HUDLESS"], "0")
        self.assertNotIn("VICTORY_RENDER_SCALE", retail.env)
        self.assertNotIn("VICTORY_RENDER_SCALE_MIN", retail.env)
        # Every other preset leaves frame generation off.
        for name in presets.PRESETS:
            if name not in ("rx7600-rdna-framegen-6core", "rx7600-rdna-retail-fg"):
                self.assertNotIn("VICTORY_FRAMEGEN", presets.get(name).env, name)

    def test_the_safe_variant_drops_frame_generation(self):
        safe = presets.get("rx7600-rdna-framegen-6core+safe")
        self.assertNotIn("VICTORY_FRAMEGEN", safe.env)
        self.assertNotIn("VICTORY_FSR_4K", safe.env)
        self.assertEqual(safe.console, "series-x")

    def test_the_tracer_is_a_launch_switch_of_its_own(self):
        from kalaga import cli

        args = cli.build_parser().parse_args(["launch", "--framegen", "--framegen-trace"])
        self.assertTrue(args.framegen)
        self.assertTrue(args.framegen_trace)
        # Off unless asked for: a measured run is the same run it was.
        self.assertFalse(cli.build_parser().parse_args(["launch"]).framegen_trace)
        self.assertFalse(cli.build_parser().parse_args(["launch", "--framegen"]).framegen_trace)

    def test_staging_is_only_for_runs_that_ask(self):
        class Assessment:
            executable = None

        notes = launch.stage_fidelityfx(Assessment(), {"VICTORY_FRAMEGEN": "1"})
        self.assertEqual(notes, [])
        notes = launch.stage_fidelityfx(Assessment(), {})
        self.assertEqual(notes, [])


if __name__ == "__main__":
    unittest.main()