import unittest

from score import capacity_report


class Capacity(unittest.TestCase):
    def test_small_ram_loss_cannot_be_hidden_by_large_ram_gain(self):
        def row(mib, stall, safe=True):
            return {
                "leak_mib": mib,
                "worst_ms": stall,
                "write_s": 1,
                "cache_ms": 1,
                "full_pct": 5,
                "safe": safe,
            }

        result = capacity_report(
            {
                "stock": {2: [row(896, 10)], 12: [row(9344, 10)]},
                "fast": {2: [row(640, 3)], 12: [row(10368, 3)]},
                "unsafe": {2: [row(1024, 1, False)], 12: [row(10368, 1)]},
            }
        )
        self.assertEqual(set(result["front"]), {"fast", "stock"})
        self.assertEqual(set(result["stock_floor_front"]), {"stock"})
        self.assertAlmostEqual(result["scores"]["fast"][3], 100 * 256 / 896)
        self.assertEqual(result["median_mib"][12]["fast"], 10368)
        self.assertIsNone(result["scores"]["unsafe"])

    def test_unreported_capacity_fails_closed(self):
        with self.assertRaises(ValueError):
            capacity_report({"stock": {2: [{"safe": True, "leak_mib": 0}]}})


if __name__ == "__main__":
    unittest.main()
