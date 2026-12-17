import os
import sys
import unittest

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import frenzy_overlay as fo


class TestOverlayLogic(unittest.TestCase):
    def setUp(self) -> None:
        self.app = fo.PoE2HelperApp.__new__(fo.PoE2HelperApp)
        self.app.cfg = {"rune_threshold": 0.62}
        # Prosty syntetyczny wzorzec 32x32 (krzyżyk)
        tpl = np.full((32, 32), 200.0, dtype=np.float32)
        tpl[6:26, 14:18] = 30.0
        tpl[14:18, 6:26] = 30.0
        self.app.rune_templates = {"TestRune": tpl}

    def test_parse_ver(self) -> None:
        self.assertGreater(fo.PoE2HelperApp._parse_ver("v1.0.1"), fo.PoE2HelperApp._parse_ver("1.0.0"))
        self.assertLess(fo.PoE2HelperApp._parse_ver("v1.2.0"), fo.PoE2HelperApp._parse_ver("v1.10.0"))
        self.assertEqual(fo.PoE2HelperApp._parse_ver("v1.0.0"), (1, 0, 0))
        self.assertTrue(fo.PoE2HelperApp._parse_ver("v2.0.0") > fo.PoE2HelperApp._parse_ver("v1.9.9"))

    def test_match_rune_tile_hit_and_miss(self) -> None:
        name, score, cand = self.app._match_rune_tile(self.app.rune_templates["TestRune"].copy())
        self.assertEqual(name, "TestRune")
        self.assertGreater(score, 0.99)
        self.assertEqual(cand, "TestRune")

        # Zupełnie inny wzór (odwrócony) nie powinien przejść progu 0.62
        inv = 230.0 - self.app.rune_templates["TestRune"]
        name2, score2, _ = self.app._match_rune_tile(inv)
        self.assertIsNone(name2)
        self.assertLess(score2, 0.0)

    def test_detect_rune_tiles_in_row_ignores_empty_parchment(self) -> None:
        # Tworzymy syntetyczny wiersz pergaminu 500x60 z ciemną okładką po lewej i 2 kafelkami
        img = Image.new("RGB", (500, 60), (205, 195, 175))
        d = ImageDraw.Draw(img)
        # Ciemna okładka po lewej (x=0..35)
        d.rectangle((0, 0, 35, 60), fill=(45, 40, 35))
        # Kafelek 1 (x=45..77, y=12..44) z ciemną ramką i grubym znakiem w środku
        d.rectangle((45, 12, 77, 44), outline=(40, 35, 30), width=2)
        d.line((55, 18, 67, 38), fill=(25, 20, 20), width=3)
        d.line((67, 18, 55, 38), fill=(25, 20, 20), width=3)
        # Kafelek 2 (x=83..115, y=12..44)
        d.rectangle((83, 12, 115, 44), outline=(40, 35, 30), width=2)
        d.ellipse((91, 20, 107, 36), outline=(25, 20, 20), width=3)

        tiles = self.app._detect_rune_tiles_in_row(img, (320, 18, 480, 38))
        self.assertEqual(len(tiles), 2)
        # Żaden kafelek nie może wylądować na ciemnej okładce ani na pustym pergaminie po prawej
        for t in tiles:
            self.assertGreaterEqual(t["rect"][0], 36)
            self.assertLessEqual(t["rect"][2], 130)

    def test_clean_trade_query_splits_camelcase(self) -> None:
        self.assertEqual(fo.PoE2HelperApp._clean_trade_query("1xPrismaticAlloy"), ("Prismatic Alloy", 1))
        self.assertEqual(fo.PoE2HelperApp._clean_trade_query("2xRunicAlloy"), ("Runic Alloy", 2))
        self.assertEqual(fo.PoE2HelperApp._clean_trade_query("1x Protective Alloy"), ("Protective Alloy", 1))


if __name__ == "__main__":
    unittest.main()
