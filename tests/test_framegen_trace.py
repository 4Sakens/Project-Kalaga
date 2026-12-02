"""The frame generation trace reader: each answer names its decision-table row."""

import unittest

from scripts import framegen_trace


def at(second: float, body: str) -> str:
    """A tracing line as the game writes it: stamped, coloured, message, fields."""
    minutes, rest = divmod(second, 60)
    stamp = f"2026-12-01T23:{int(minutes):02d}:{rest:06.3f}Z"
    return (
        f"\x1b[2m{stamp}\x1b[0m \x1b[32m INFO\x1b[0m "
        f"\x1b[2mvictory_gpu::framegen\x1b[0m: FidelityFX frame generation: {body}"
    )


def present(second: float, frame: int, ms: float = 0.4, wait: float = 2.0, generated: int = 0):
    """One present through the proxy, in and out."""
    return [
        at(second, f'proxy call in frame={frame} call="Present" thread=77 '
                   f"generated_so_far={generated} since_last_present_ms={wait}"),
        at(second + 0.005, f'proxy call out hr="0x00000000" ms={ms} calls={frame} mean_ms=0.4'),
    ]


def counted(second: float, frame: int):
    """Our own `GetLastPresentCount` after that present."""
    return [
        at(second, f'proxy call in frame={frame} call="GetLastPresentCount" thread=77 '
                   f"generated_so_far=1 since_last_present_ms=0"),
        at(second + 0.001, f'proxy call out hr="0x00000000" ms=0.1 calls={frame} mean_ms=0.3'),
    ]


def mark(second: float, what: str, frame: int) -> str:
    return at(second, f'present path what="{what}" frame={frame}')


def stall(second: float, frame: int, call: str, rip: str, ms: float = 1512.0) -> str:
    return at(second, f'proxy call has not returned call="{call}" frame={frame} ms={ms} '
                      f'thread=77 rip="{rip}" stack=["0x7ffc1000", "0x7ffc2000"] calls=4 shown=1')


class TheFourAnswers(unittest.TestCase):
    def test_a_clean_run_lands_on_no_row(self):
        lines = present(1.0, 1) + counted(1.1, 1) + present(2.0, 2) + counted(2.1, 2)
        result = framegen_trace.analyze(lines)
        self.assertEqual(result["verdict"], "clean")
        self.assertEqual([p["frame"] for p in result["presents"]], [1, 2])
        self.assertEqual(result["presents"][1]["wait_ms"], 2.0)
        self.assertEqual(result["counts"], 2)

    def test_a_present_stuck_in_amds_code(self):
        lines = present(1.0, 1) + present(2.0, 2) + present(3.0, 4)
        lines += [at(3.5, 'proxy call in frame=8 call="Present" thread=77 generated_so_far=1 '
                          "since_last_present_ms=16.6")]
        lines += [stall(5.0, 8, "Present", "amd_fidelityfx_framegeneration_dx12.dll+0x1a2b")]
        result = framegen_trace.analyze(lines)
        self.assertEqual(result["verdict"], "proxy")
        self.assertEqual([p["frame"] for p in result["presents"]], [1, 2, 4])
        self.assertEqual(result["stalls"][0]["rip"], "amd_fidelityfx_framegeneration_dx12.dll+0x1a2b")

    def test_a_present_stuck_in_dxgi(self):
        lines = present(1.0, 1) + [at(1.5, 'proxy call in frame=2 call="Present" thread=77 generated_so_far=0 '
                                          "since_last_present_ms=16.6")]
        lines += [stall(3.0, 2, "Present", "dxgi.dll+0x1d1e")]
        self.assertEqual(framegen_trace.analyze(lines)["verdict"], "dxgi")

    def test_a_stall_on_our_own_path(self):
        lines = present(1.0, 1) + [mark(1.1, "present begins", 8)]
        lines += [stall(3.0, 8, "our present path", "victory-image+0x2215c35")]
        result = framegen_trace.analyze(lines)
        self.assertEqual(result["verdict"], "ours")
        self.assertEqual(result["stalls"][0]["call"], "our present path")

    def test_the_title_stopped_presenting_by_itself(self):
        lines = present(1.0, 1) + present(2.0, 2) + present(3.0, 4)
        lines += [mark(3.01, "present list sent", 4)]
        lines += ["2026-12-01T23:00:%06.3fZ  INFO victory_gpu::pipeline: a pipeline made" % s for s in range(4, 34)]
        result = framegen_trace.analyze(lines)
        self.assertEqual(result["verdict"], "stopped")
        self.assertEqual(len(result["presents"]), 3)

    def test_an_error_return(self):
        lines = [at(1.0, 'proxy call in frame=1 call="Present" thread=77 generated_so_far=0 '
                         "since_last_present_ms=0"),
                 at(1.01, 'proxy call out hr="0x80004005" ms=0.5 calls=1 mean_ms=0.5')]
        result = framegen_trace.analyze(lines)
        self.assertEqual(result["verdict"], "error")
        self.assertEqual(result["failed_hr"], [{"frame": 1, "hr": "0x80004005"}])

    def test_a_present_begun_and_never_forwarded(self):
        lines = present(1.0, 1) + [mark(1.1, "present begins", 8)]
        result = framegen_trace.analyze(lines)
        self.assertEqual(result["verdict"], "no-forward")

    def test_a_log_without_a_trace(self):
        lines = ["2026-12-01T23:00:01.000Z  INFO victory_gpu::host: swap chain: frames shown as soon as presented"]
        result = framegen_trace.analyze(lines)
        self.assertEqual(result["verdict"], "nothing")
        self.assertEqual(result["presents"], [])


class TheReport(unittest.TestCase):
    def test_a_verdict_row_and_its_fix_are_named(self):
        result = framegen_trace.analyze(present(1.0, 1) + present(2.0, 2))
        self.assertIn("row 1", framegen_trace.ROWS["proxy"][0])
        self.assertIn("present protocol", framegen_trace.ROWS["proxy"][1])
        self.assertEqual(result["verdict"], "clean")

    def test_the_report_says_the_row(self):
        lines = present(1.0, 1) + [stall(3.0, 2, "Present", "amd_fidelityfx_framegeneration_dx12.dll+0x1a2b")]
        text = framegen_trace.report("x.log", framegen_trace.analyze(lines), len(lines))
        self.assertIn("verdict: row 1", text)
        self.assertIn("frame 1", text)

    def test_an_hresult_of_zero_is_not_a_failure(self):
        self.assertEqual(framegen_trace.hresult("0x00000000"), 0)
        self.assertEqual(framegen_trace.hresult("0x80004005"), 0x80004005)
        self.assertIsNone(framegen_trace.hresult("?"))


if __name__ == "__main__":
    unittest.main()
