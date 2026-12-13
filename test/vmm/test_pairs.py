import unittest

from desktop_pairs import design


class Pairs(unittest.TestCase):
    def test_fixed_load_and_counterbalanced_order(self):
        runs = design()
        self.assertEqual(len(runs), 32)
        self.assertEqual(len(set(runs)), 32)
        for i in range(0, 32, 2):
            a, b = runs[i : i + 2]
            self.assertEqual(a[:3], b[:3])
            self.assertEqual({a[-1], b[-1]}, {"stock", "combined"})
            reverse = [j for j in runs[::2] if j[:2] == a[:2] and j[2] != a[2]]
            self.assertEqual([j[-1] for j in reverse], [b[-1]])

    def test_exercise_batch_without_vm(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        import desktop_pairs as pairs

        def fake_command(cmd, **kwargs):
            folder = Path(cmd[-1])
            folder.mkdir()
            size, frames, seed, policy = folder.name.split("-")
            stages = [
                {
                    "tabs": n,
                    "switch_ms": [11] * n,
                    "elapsed_s": 12,
                    "work_s": 10,
                    "media": {"frames": 360, "dropped": 0},
                    "vm_delta": {"pswpin": 0, "pswpout": 0},
                    "export": {"frames": int(frames)} if n == 36 else {},
                }
                for n in (6, 18, 36)
            ]
            pairs.write(
                folder / "result.json",
                {
                    "name": policy,
                    "seed": int(seed),
                    "size": int(size[:-1]),
                    "safe": True,
                    "victims": [],
                    "browser": "chrome",
                    "workflow": "abc",
                    "stages": stages,
                },
            )
            return pairs.sp.CompletedProcess(cmd, 0)

        with (
            TemporaryDirectory() as tmp,
            patch.object(pairs, "cool"),
            patch.object(pairs, "host", return_value={"swap_pages": [1, 1]}),
            patch.object(pairs.sp, "check_output", return_value="rev"),
            patch.object(pairs.sp, "run", side_effect=fake_command),
            patch("sys.argv", ["pairs", tmp + "/out"]),
        ):
            pairs.main()
            rows = json.loads((Path(tmp) / "out/trials.json").read_text())
            self.assertEqual([(r["size"], r["frames"], r["seed"], r["policy"]) for r in rows], design())
