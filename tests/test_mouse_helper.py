import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from mouse_helper import MouseScrollClicker, is_poe2_process_or_title


class TestMouseHelper(unittest.TestCase):
    def test_poe2_process_and_title_detection(self) -> None:
        self.assertTrue(is_poe2_process_or_title("pathofexilesteam.exe", ""))
        self.assertTrue(is_poe2_process_or_title("PathOfExile2_x64.exe", ""))
        self.assertTrue(is_poe2_process_or_title("something.exe", "Path of Exile 2"))
        self.assertFalse(is_poe2_process_or_title("chrome.exe", "YouTube"))
        self.assertFalse(is_poe2_process_or_title("chrome.exe", "Path of Exile 2 - Trade"))
        self.assertFalse(is_poe2_process_or_title("msedge.exe", "Path of Exile 2 Wiki"))
        self.assertFalse(is_poe2_process_or_title("firefox.exe", "Path of Exile 2"))
        self.assertFalse(is_poe2_process_or_title("explorer.exe", "PoE2_Overlay"))

    def test_next_button_alternates_in_both_mode(self) -> None:
        mc = MouseScrollClicker()
        mc.button_mode = "both"
        seq = [mc._next_button() for _ in range(4)]
        self.assertEqual(seq, ["left", "right", "left", "right"])


if __name__ == "__main__":
    unittest.main()
