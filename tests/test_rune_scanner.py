import os
import sys
import unittest

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from rune_scanner import RuneScanner


class TestRuneScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runes_dir = os.path.join(ROOT, "runes")
        cls.scanner = RuneScanner(cls.runes_dir, threshold=0.62)

    def test_loads_built_in_parchment_templates(self) -> None:
        self.assertGreaterEqual(len(self.scanner.templates), 30)
        for expected in ("Opulent", "Time", "Adaptive", "Electrocuting", "Ward", "Protective"):
            self.assertIn(expected, self.scanner.templates)

    def test_ignores_empty_parchment(self) -> None:
        blank = Image.new("RGB", (600, 120), (205, 194, 172))
        tiles = self.scanner.detect_tiles_in_row(blank, (350, 45, 520, 75))
        self.assertEqual(tiles, [])

    def test_detects_and_matches_baubles_screenshot(self) -> None:
        path = os.path.join(ROOT, "tests", "fixtures", "exp_baubles.jpg")
        im = Image.open(path).convert("RGB")
        # Współrzędne tekstu 4 wierszy z obrazu 561x385
        text_rects = [
            (350, 96, 505, 120),
            (305, 144, 505, 168),
            (375, 192, 505, 216),
            (350, 239, 505, 263),
        ]
        rows = self.scanner.detect_rows_with_consensus(im, text_rects)
        self.assertEqual([len(r) for r in rows], [3, 3, 3, 3])
        names = [[t["name"] for t in r] for r in rows]
        self.assertEqual(names[0], ["Gasp", "Rebirth", "Tidal"])
        self.assertEqual(names[1], ["Prismatic", "Toxic", "Tidal"])
        self.assertEqual(names[2], ["Earth", "Arcane", "Tidal"])
        self.assertEqual(names[3], ["Adaptive", "Arcane", "Tidal"])

    def test_detects_and_matches_warding_screenshot_with_silver_runes(self) -> None:
        path = os.path.join(ROOT, "tests", "fixtures", "exp_warding.jpg")
        im = Image.open(path).convert("RGB")
        # 6 wierszy Warding Rune (w tym srebrne/gęste runy Ward i Stone)
        text_rects = [
            (250, 82, 520, 106),
            (250, 130, 520, 154),
            (250, 178, 520, 202),
            (250, 226, 520, 250),
            (250, 274, 520, 298),
            (250, 322, 520, 346),
        ]
        rows = self.scanner.detect_rows_with_consensus(im, text_rects)
        self.assertEqual([len(r) for r in rows], [3, 3, 3, 3, 3, 3])
        names = [[t["name"] for t in r] for r in rows]
        self.assertEqual(names[0], ["Rebirth", "Stone", "Electrocuting"])
        self.assertEqual(names[1], ["Cold", "Ward", "Electrocuting"])
        self.assertEqual(names[4], ["Vision", "Protective", "Electrocuting"])
        self.assertEqual(names[5], ["Lightning", "Ward", "Electrocuting"])


if __name__ == "__main__":
    unittest.main()
