import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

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

    def test_extract_trade_query_handles_gem_prefixes(self) -> None:
        self.assertEqual(
            fo.PoE2HelperApp._extract_trade_query("Skill Level 20: Conductive Runes"),
            ("Conductive Runes", 1, 20),
        )
        self.assertEqual(
            fo.PoE2HelperApp._extract_trade_query("Support: Concussive Runes"),
            ("Concussive Runes", 1, None),
        )
        self.assertEqual(
            fo.PoE2HelperApp._extract_trade_query("Skill: Frostflame Nova"),
            ("Frostflame Nova", 1, None),
        )

    def test_single_key_hotkey_polls_until_app_closes(self) -> None:
        self.app.cfg["exp_hotkey_spec"] = [ord("Q"), False, False, False]
        self.app.exp_hotkey_down = False
        self.app.hotkeys_active = True
        self.app.running = False
        self.app.root = Mock()
        self.app._trigger_exp_scan = Mock()
        self.app._hide_exp_overlay = Mock()
        self.app._log = Mock()

        user32 = Mock()
        user32.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk == ord("Q") else 0
        with patch.object(fo.ctypes, "windll", SimpleNamespace(user32=user32), create=True):
            self.app._poll_hotkeys()

        self.app._trigger_exp_scan.assert_called_once_with()
        self.app.root.after.assert_called_once_with(70, self.app._poll_hotkeys)

    def test_hotkey_capture_accepts_a_single_unmodified_key(self) -> None:
        self.app.cfg = {}
        self.app.btn_bind_hk = Mock()
        self.app.lbl_hotkey = Mock()
        self.app._save_config = Mock()
        self.app._log = Mock()
        self.app.root = Mock()
        captured = {}
        self.app.root.bind.side_effect = lambda _sequence, callback: captured.setdefault("callback", callback)
        user32 = Mock()
        user32.GetAsyncKeyState.return_value = 0

        with patch.object(fo.ctypes, "windll", SimpleNamespace(user32=user32), create=True):
            self.app._start_hotkey_capture()
            captured["callback"](SimpleNamespace(keysym="q", keycode=ord("Q"), state=0))

        self.assertEqual(self.app.cfg["exp_hotkey_spec"], [ord("Q"), False, False, False])
        self.assertEqual(self.app.cfg["exp_hotkey"], "Q")
        self.app._save_config.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
