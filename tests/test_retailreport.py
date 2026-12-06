"""The retail preset's picture metrics: boxes, sharpness, and the last frame."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

try:  # The report's own tools; CI's Kalaga job installs neither.
    import numpy as np
    from PIL import Image

    from scripts.retailreport import HUD, WORLD, box, compare, last_capture, mae, sharpness
except ImportError as exc:  # pragma: no cover - depends on the machine
    MISSING = str(exc)
else:
    MISSING = ""


@unittest.skipIf(MISSING, f"needs numpy and Pillow ({MISSING})")
class RetailReportTests(unittest.TestCase):
    def test_boxes_are_fractions_of_the_frame(self) -> None:
        self.assertEqual(box((1920, 1080), WORLD), (384, 216, 1536, 864))
        self.assertEqual(box((1920, 1080), HUD), (0, 756, 460, 1080))
        self.assertEqual(box((3840, 2160), (0.0, 0.0, 1.0, 1.0)), (0, 0, 3840, 2160))

    def test_sharpness_is_zero_on_a_flat_field_and_positive_on_edges(self) -> None:
        flat = np.full((40, 40), 128.0)
        self.assertEqual(sharpness(flat, (0.0, 0.0, 1.0, 1.0)), 0.0)
        checker = np.indices((40, 40)).sum(axis=0) % 2 * 200.0
        self.assertGreater(sharpness(checker, (0.0, 0.0, 1.0, 1.0)), 100.0)

    def test_a_softer_picture_measures_softer(self) -> None:
        xs = np.arange(60)
        # A hard stripe pattern, and the same blurred by a 1-2-1 kernel.
        hard = ((xs // 4) % 2 * 200.0)[None, :].repeat(60, axis=0)
        soft = hard.copy()
        soft[:, 1:-1] = (hard[:, :-2] + 2 * hard[:, 1:-1] + hard[:, 2:]) / 4
        self.assertLess(sharpness(soft, (0.0, 0.0, 1.0, 1.0)), sharpness(hard, (0.0, 0.0, 1.0, 1.0)))

    def test_mae_is_zero_for_the_same_pixels_and_sized_alike(self) -> None:
        a = np.indices((20, 20)).sum(axis=0).astype(float)
        self.assertEqual(mae(a, a, (0.0, 0.0, 1.0, 1.0)), 0.0)
        self.assertTrue(np.isnan(mae(a, a[:10], (0.0, 0.0, 1.0, 1.0))))

    def test_the_last_capture_is_the_highest_number(self) -> None:
        with TemporaryDirectory() as d:
            p = Path(d)
            for n in (2, 64, 16):
                Image.new("L", (8, 8)).save(p / f"frame-{n}.png")
            (p / "uidump.txt").write_text("not a frame")
            self.assertEqual(last_capture(p), p / "frame-64.png")
            self.assertIsNone(last_capture(Path(d) / "missing"))

    def test_compare_reads_both_arms(self) -> None:
        with TemporaryDirectory() as d:
            p = Path(d)
            a = np.zeros((100, 100), dtype=np.uint8)
            b = a.copy()
            a[40:60, 40:60] = 255
            b[40:60, 40:60] = 200
            # The HUD corner differs too (the two arms' minimaps are never
            # the same picture, and the check reads that corner alone).
            b[80:95, 5:20] = 100
            Image.fromarray(a).save(p / "a.png")
            Image.fromarray(b).save(p / "b.png")
            m = compare(p / "a.png", p / "b.png")
            self.assertGreater(m["world_a"], m["world_b"])
            self.assertGreater(m["hud_mae"], 0.0)


if __name__ == "__main__":
    unittest.main()
