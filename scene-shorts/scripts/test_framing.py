"""Offline regression tests. Run from any folder with python scripts/test_framing.py."""
import unittest
from pathlib import Path

import cv2
import numpy as np

from framing import analyze
from measure import excluded, size_of_face
from steady import adjusted, intervals, load, shift, smooth


class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.example = load(Path(__file__).resolve().parents[1] / "examples/framing.json")

    def test_masked_ranges(self):
        self.assertEqual(excluded("0:3,7:9", 9), [(0,3), (7,9)])
        for spec in ("1:0", "0:2,1:5", "0:13", "-1:2", "2:2"):
            with self.assertRaises(ValueError):
                excluded(spec, 10)

    def test_local_measurements(self):
        from unittest.mock import Mock
        detector = Mock()
        im = np.zeros((640, 360, 3), np.uint8)
        detector.detect.return_value = (1, None)
        self.assertEqual(size_of_face(im, detector), 0)
        detector.detect.return_value = (1, np.asarray([
            [30, 45, 72, 90], [12, 50, 144, 170], [500, 50, 220, 300],
            [0, 0, float("nan"), 10]]))
        self.assertEqual(size_of_face(im, detector), .4)

    def test_holds(self):
        info = analyze(self.example)
        self.assertEqual(info["visible"]["seconds"], 6)
        self.assertEqual(info["close"]["percent"], 30)
        self.assertEqual(info["longest_close"], {"range": [0, 50], "seconds": 2})
        self.assertEqual(info["support"]["seconds"], 3)
        self.assertEqual(info["absent"]["seconds"], 4)
        empty = analyze(dict(self.example, ranges=[[0, 250, 0]]))
        self.assertEqual(empty["close_runs"], [])
        self.assertEqual(empty["longest_close"]["seconds"], 0)

    def test_invalid_numbers(self):
        for wrong in (0, -1, .25, True, 125):
            with self.assertRaises(ValueError):
                analyze(dict(self.example, fps=wrong))
        for wrong in (True, None, -1, 1.5, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                analyze(dict(self.example, ranges=[[0, 250, wrong]]))
        for wrong in ([], [[0, 180, .5]], [[0, 8, 1], [7, 250, 0]], [[1, 250, .7]],
                      [[0, 2, .1], [3, 250, .1]], [[0, 0, .3], [0, 250, 0]]):
            with self.assertRaises(ValueError):
                analyze(dict(self.example, ranges=wrong))

    def test_cuts(self):
        expect = [(0, 6), (6, 25)]
        self.assertEqual(intervals([0, 6], 25), expect)
        expected = [list(e) for e in expect]
        self.assertEqual(intervals([[4, 10, 0], [12, 31, 6]], 25), expected)
        self.assertEqual(intervals({"frames": 25, "cuts": [{"output": e} for e in expected]},
                                   25), expected)
        for wrong in ([0, 0], [1], [0, 25], [0, 6, 4], [[0, 1, 0]], [False]):
            with self.assertRaises(ValueError):
                intervals(wrong, 25)

    def test_camera_not_subject(self):
        rng = np.random.default_rng(12)
        image = rng.integers(0, 255, size=(240, 180), dtype=np.uint8)
        b = np.roll(image, (-2, 3), axis=(0, 1))
        a = image.copy()
        a[48:192, 40:140] = rng.integers(0, 255, (144, 100), dtype=np.uint8)
        b[48:192, 40:140] = np.roll(a[48:192, 40:140], (4, -4), axis=(0, 1))
        mask = np.full_like(a, 255)
        mask[38:202, 30:150] = 0
        delta = shift(a, b, mask, mask)
        self.assertIsNotNone(delta)
        np.testing.assert_allclose(delta, [3, -2], atol=.25)
        self.assertIsNone(shift(a, b, mask * 0, mask * 0))

    def test_jitter_and_scaling(self):
        # Constant-velocity pans are preserved away from edit boundaries.
        pos = np.arange(60) * 2. + 3 * (-1.) ** np.arange(60)
        steps = np.stack([np.diff(pos, prepend=pos[0]), np.zeros_like(pos)], axis=1)
        result = smooth(steps, 10, 6)
        corrected = pos + result[:, 0]
        self.assertLess(np.std(np.diff(corrected[12:-12])), .1)
        self.assertAlmostEqual(np.mean(np.diff(corrected[12:-12])), 2, places=2)
        self.assertLessEqual(abs(result).max(), 6)
        keys = adjusted([[2, 100, 40, 180]], 2, 3, [[0, 0], [0, 0], [4, -6]], 360)
        self.assertEqual(keys, [[2, 102, 37, 180]])
        np.testing.assert_allclose(smooth([[0., 0.]], 10, 5), [[0., 0.]])


if __name__ == "__main__":
    cv2.setNumThreads(1)
    unittest.main()
