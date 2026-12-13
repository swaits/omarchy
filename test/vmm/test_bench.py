"""Run with python3 -B test/vmm/test_bench.py. No VM required."""

import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from policy import curve, profiles
from score import capacity_report, front


class TestBench(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(profiles(9216)["stock"].codec, "zstd")
        self.assertEqual(profiles(9217)["stock"].swap, 1)
        self.assertEqual(profiles(3901)["combined"].zram, 7802)
        self.assertEqual(profiles(11946)["stock"].zram, 5973)
        self.assertEqual(profiles(11946)["combined"].swap, 60)
        self.assertEqual(profiles(56028)["combined"].cap, 44764)
        self.assertEqual(profiles(56028)["stock"].cap, 0)
        self.assertEqual(profiles(64000)["stock"], profiles(64000)["zram"])
        self.assertEqual(profiles(65536)["combined"].swap, 10)

    def test_curve(self):
        for ram in (1953, 3901, 7800, 11946, 15900, 48128, 64000):
            for name in ("1-0-2-0-0-1-0", "16-10-8-1-4-4-1"):
                c = curve(ram, name)
                self.assertTrue(0 < c.swap <= 160 and 0 < c.zram <= 8192)
                self.assertTrue(64 <= c.dirty <= 512 and c.cap >= 0)

    def test_wrong_victim_always_disqualifies(self):
        row = {"safe": True, "leak_mib": 896, "worst_ms": 12, "write_s": 1, "cache_ms": 2, "full_pct": 4}
        rows = {(s, i): row.copy() for s in [2, 12] for i in range(3)}
        rows[12, 1]["worst_ms"] = 1000
        groups = {
            "stock": {s: [row] * 3 for s in (2, 12)},
            "candidate": {s: [rows[s, i] for i in range(3)] for s in (2, 12)},
        }
        self.assertEqual(capacity_report(groups)["scores"]["candidate"], [12, 1002, 4, 0])
        rows[12, 1]["safe"] = False
        self.assertIsNone(capacity_report(groups)["scores"]["candidate"])
        self.assertEqual(set(front({"a": [1, 2], "b": [2, 1], "c": [3, 2], "d": None})), {"a", "b"})

    def test_resume_dedup_and_holdout(self):
        ns = runpy.run_path(str(Path(__file__).with_name("run")))
        calls = []

        def fake(image, size, name, seed, folder, custom):
            folder.mkdir(parents=True)
            calls.append((name, seed))
            policy = profiles(3901)[name]
            row = {
                "name": name,
                "seed": seed,
                "size": size,
                "mib": 3901,
                "policy": vars(policy),
                "safe": True,
                "leak_mib": 896,
                "worst_ms": 2 if name == "stock" else 1,
                "cache_ms": 3,
                "write_s": 1,
                "full_pct": 4,
            }
            ns["write"](folder / "result.json", row)
            return row

        with (
            TemporaryDirectory() as out,
            patch.dict(ns["main"].__globals__, trial=fake, image_dir=lambda: None, available=lambda: 8),
            patch("os.geteuid", return_value=1000),
            patch("os.access", return_value=True),
            patch("shutil.which", return_value="/bin/true"),
            patch("subprocess.check_output", return_value="fake"),
        ):
            for flags in (["--individual"], ["--individual"], ["--validate"]):
                with patch("sys.argv", ["run", "--ram", "4", "--out", out, *flags]):
                    ns["main"]()
        self.assertEqual(calls.count(("stock", 41)), 1)
        self.assertNotIn(("swappiness", 41), calls)
        self.assertIn(("combined", 100041), calls)


if __name__ == "__main__":
    unittest.main()
