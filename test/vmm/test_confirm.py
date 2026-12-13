import json
import unittest
from math import comb
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from confirm import bounds, classify, summarize, validate


class Sampling(unittest.TestCase):
    def test_sign_interval_coverage(self):
        for n in (16, 24, 32):
            alpha = 0.05 / (3 * 5 * 3 * 18)
            k, upper = bounds(range(n), alpha)
            self.assertEqual(upper, n - 1 - k)
            self.assertLessEqual(2 * sum(comb(n, i) for i in range(k + 1)) / 2**n, alpha)
            self.assertGreater(2 * sum(comb(n, i) for i in range(k + 2)) / 2**n, alpha)

    def test_noise_and_margins(self):
        self.assertEqual(classify(-6, -2, 1), "better")
        self.assertEqual(classify(2, 6, 1), "worse")
        self.assertEqual(classify(-1, 1, 1), "similar")
        self.assertEqual(classify(-6, 1, 1), "uncertain")

    def test_paired_changes(self):
        pairs = [((i, 10 * i, 3), (i - 11, 9 * i, 4)) for i in range(12, 28)]
        result = summarize(pairs, 0.001)
        self.assertEqual([v["verdict"] for v in result.values()], ["better", "better", "similar"])
        self.assertEqual(result["stall_ms"]["median"], -11)
        self.assertAlmostEqual(result["work_pct"]["median"], -10)
        self.assertEqual(result["pressure_points"]["median"], 1)

    def test_blocked_stopping_and_safety(self):
        runs = []

        def fixture(image, folder, size, name, seed):
            runs.append((size, name, seed))
            stall = 50
            if size == 4 and name == "combined":
                stall += 20 if seed % 2 else -20
            return {
                "mib": size * 1000,
                "safe": not (name == "mglru" and seed == 200003),
                "worst_ms": stall,
                "cache_ms": 100,
                "write_s": 1,
                "full_pct": 5,
            }

        with TemporaryDirectory() as tmp, patch("confirm.measure", fixture):
            root = Path(tmp)
            for size in (2, 4):
                (root / f"{size}G").mkdir()
            validate(root, [2, 4], ["stock", "combined", "mglru"], None)
            result = json.loads((root / "validation.json").read_text())
        self.assertTrue(result["complete"])
        self.assertEqual(result["sizes"]["2"]["n"], 16)
        self.assertEqual(result["sizes"]["4"]["n"], 32)
        self.assertEqual(result["sizes"]["4"]["vs_stock"]["combined"]["stall_ms"]["verdict"], "uncertain")
        self.assertIsNone(result["scores"]["mglru"])
        self.assertEqual(len(runs), (16 + 32) * 3)
        self.assertEqual(len(runs), len(set(runs)))
        self.assertGreater(len({name for size, name, seed in runs[::3]}), 1)


if __name__ == "__main__":
    unittest.main()
