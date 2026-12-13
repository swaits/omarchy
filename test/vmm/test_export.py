import unittest

from export import verify


class Export(unittest.TestCase):
    def test_dropped_or_reordered_frames_fail(self):
        verify(["a", "b", "c"], ["c", "b", "a"], 3)
        for bad in (["b", "a"], ["a", "b", "c"], ["c", "b", "b"]):
            with self.assertRaises(ValueError):
                verify(["a", "b", "c"], bad, 3)

    def test_different_lengths_cannot_be_paired(self):
        from calibration import check_batch

        stock = {
            "workflow": "v",
            "browser": "chrome",
            "size": 8,
            "seed": 1,
            "policy": "stock",
            "status": "completed",
            "frames": 540,
        }
        with self.assertRaises(ValueError):
            check_batch([stock, stock | {"policy": "combined", "frames": 900}])
        check_batch([stock, stock | {"size": 12, "frames": 900}])
