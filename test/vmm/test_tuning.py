import unittest

from policy import profiles


class Tuning(unittest.TestCase):
    def test_small_combined_does_not_force_ttl(self):
        for mib in (1953, 3901, 4096):
            self.assertEqual(profiles(mib)["combined"].ttl, 0)

    def test_tiny_tier_keeps_zstd(self):
        for mib in (1953, 2048):
            self.assertEqual(profiles(mib)["combined"].codec, "zstd")

    def test_grid(self):
        from tune import grid, policy

        for size, mib in [(2, 1953), (4, 3901), (8, 7927), (12, 11946), (16, 15900), (32, 31800)]:
            policies = [policy(name, mib) for name in grid(size)]
            self.assertEqual(len(set(policies)), len(policies))
            self.assertIn(profiles(mib)["stock"], policies)
            self.assertEqual({p.codec for p in policies}, {"zstd", "lzo-rle"})
            self.assertGreaterEqual(len({p.swap for p in policies}), 3)
            self.assertGreaterEqual(len({p.zram for p in policies}), 2)
            if size <= 4:
                self.assertNotIn(1000, {p.ttl for p in policies})

    def test_32g_extension(self):
        from tune import LOAD, campaign, grid, policy

        self.assertEqual(LOAD[32], 2700)
        self.assertEqual({policy(n, 31800).zram for n in grid(32)}, {8192, 15900})
        calls = []

        def run(size, frames, seed, name):
            calls.append((size, frames))
            return [10, 10, 10, 10, 1]

        self.assertEqual(list(dict(campaign(run, {32: LOAD[32]}))), [32])
        self.assertEqual(set(calls), {(32, 0), (32, 2700), (32, 2790)})

    def test_low_host_memory_stops_before_attempt(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from tune import measure

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("tune.cool"),
            patch("tune.host", return_value={"available_gib": 35}),
            patch("tune.sp.run", side_effect=AssertionError("unexpected boot")),
        ):
            with self.assertRaisesRegex(RuntimeError, "reserve"):
                measure(Path(tmp), 32, 2700, 81201, "stock")
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_failure_cannot_win(self):
        from tune import shortlist

        self.assertEqual(
            shortlist(
                {"stock": [10, 20, 30, 40], "dead": None, "bad": [12, 21, 35, 45], "good": [8, 18, 27, 35]}
            ),
            ["good"],
        )

    def test_search_covers_every_cell_and_keeps_failures_out(self):
        from tune import LOAD, campaign, grid

        seen = set()

        def run(size, frames, seed, name):
            key = size, frames, seed, name
            self.assertNotIn(key, seen)
            seen.add(key)
            if name == "stock":
                return [10, 10, 10, 10]
            if name == "combined":
                return [8, 8, 8, 8] if seed != 82302 else None
            return [11, 11, 11, 11]

        reports = dict(campaign(run))
        for size, frames in LOAD.items():
            self.assertEqual(set(reports[size]["screen"]), set(grid(size)))
            self.assertIsNone(reports[size]["holdouts"][frames]["combined"])
            self.assertEqual(reports[size]["eligible"], ["stock"])

    def test_playback_does_not_silently_hide_a_slow_control(self):
        from tune import scores

        stage = {
            "work_s": 1,
            "worst_ms": 120,
            "export": {},
            "playback_kept_up": False,
            "delivered_fps": 25,
            "vm_delta": {"full_us": 100000},
        }
        self.assertIsNotNone(scores({"stages": [stage], "status": "completed"}))

    def test_holdouts_cannot_hide_capacity_loss(self):
        from tune import campaign

        def run(size, frames, seed, name):
            if name == "stock":
                return [10, 10, 10, 10, 1]
            if name == "combined":
                return None if seed == 83401 else [8, 8, 8, 8, 0]
            return None

        for _, report in campaign(run):
            self.assertIsNone(report["capacity_check"]["combined"])
            self.assertEqual(report["eligible"], ["stock"])

    def test_every_policy_combination_is_unique_for_detected_memory(self):
        from tune import grid, policy

        for size in (2, 4, 8, 12, 16, 32):
            for mib in range(size * 1024 - 400, size * 1024, 29):
                values = [policy(n, mib) for n in grid(size)]
                self.assertEqual(len(values), len(set(values)), (size, mib))

    def test_resume_includes_failure_without_retry(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        import tune

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "2G-0-81201-100-4-1-250-256"
            folder.mkdir()
            tune.write(
                folder / "inputs.json",
                {"mib": 1953, "workflow": "fixed", "policy": vars(tune.policy("100-4-1-250-256", 1953))},
            )
            tune.write(
                folder / "host.json",
                {"before": {"swap_pages": [1, 2]}, "after": {"swap_pages": [1, 2]}, "exit": 1},
            )
            tune.write(
                folder / "failure.json",
                {
                    "size": 2,
                    "seed": 81201,
                    "frames": 0,
                    "policy": "100-4-1-250-256",
                    "victims": ["chrome"],
                    "error": "oom",
                },
            )
            with patch.object(tune.sp, "run", side_effect=AssertionError("unexpected retry")):
                self.assertIsNone(tune.measure(root, 2, 0, 81201, "100-4-1-250-256")["scores"])

    def test_equal_tier_rounds(self):
        from tune import LOAD, campaign

        calls = []

        def run(size, frames, seed, name):
            calls.append((size, seed))
            return [10, 10, 10, 10, 1] if name == "stock" else [9, 9, 9, 9, 0]

        list(campaign(run))
        for seed in (81201, 82301, 82302, 83401):
            self.assertEqual({s for s, b in calls if b == seed}, set(LOAD))
        # A tier may enter validation one round earlier or finish sooner.
        # Count every actual round, including all holdouts and capacity tests.
        while calls:
            active = {s for s, _ in calls}
            self.assertEqual({s for s, _ in calls[: len(active)]}, active)
            del calls[: len(active)]
