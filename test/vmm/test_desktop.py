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
