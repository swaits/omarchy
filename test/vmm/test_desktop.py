import unittest

from desktop import check_return, tab_order


class Desktop(unittest.TestCase):
    def test_no_skip_or_repeat(self):
        for n in (6, 18, 36):
            order = tab_order(n, 41, n - 1)
            self.assertEqual(sorted(order), list(range(n)))
            self.assertNotEqual(order[0], n - 1)
            self.assertEqual(order, tab_order(n, 41, n - 1))

    def test_reloads_lost_edits_and_hidden_tabs_fail(self):
        expected = ["nonce", "unsaved", 12, True]
        check_return(expected, expected)
        for i, bad in enumerate(["fresh", "", 0, False]):
            with self.assertRaises(RuntimeError):
                check_return(expected, expected[:i] + [bad] + expected[i + 1 :])

    def test_stopped_video_fails(self):
        from desktop import media_delta

        for end in ([30, 2], [32, 4], [1, 0]):
            with self.assertRaises(RuntimeError):
                media_delta([30, 2], end)
        self.assertEqual(media_delta([30, 2], [60, 3]), {"frames": 30, "dropped": 1})

    def test_shortcut_or_frozen_media_cannot_win(self):
        from calibration import summarize

        stage = {
            "tabs": 6,
            "switch_ms": [20] * 6,
            "elapsed_s": 10,
            "work_s": 9,
            "media": {"frames": 300, "dropped": 0},
            "vm_delta": {"pswpin": 0, "pswpout": 0, "full_us": 0},
        }
        self.assertFalse(summarize(stage)["swap_round_trip"])
        for change in ({"switch_ms": [20] * 5}, {"work_s": 0}, {"switch_ms": [float("nan")] * 6}):
            with self.assertRaises(ValueError):
                summarize(stage | change)
        stalled = summarize(stage | {"media": {"frames": 2, "dropped": 1}})
        self.assertLess(stalled["delivered_fps"], 1)
        self.assertFalse(stalled["playback_kept_up"])

    def test_preliminary_or_duplicate_boot_cannot_join_a_comparison(self):
        from calibration import check_batch

        trial = {
            "status": "completed",
            "size": 4,
            "seed": 41,
            "policy": "stock",
            "browser": "c",
            "workflow": "a",
        }
        check_batch([trial, trial | {"size": 2}])
        for extra in (trial, trial | {"size": 2, "workflow": "b"}, trial | {"size": 12, "browser": "y"}):
            with self.assertRaises(ValueError):
                check_batch([trial, extra])
