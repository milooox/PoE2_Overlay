import os
import sys
import unittest
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from stash_scanner import (
    compute_inventory_dump_points,
    default_inv_bbox,
    default_stash_bbox,
    detect_occupied_points,
    extract_waystone_tier,
    parse_stash_clipboard,
    slot_row_col,
)


class TestStashScanner(unittest.TestCase):
    def test_parse_stash_clipboard_skips_gems_and_currency(self) -> None:
        gem_txt = """Item Class: Skill Gems
Rarity: Gem
Spark
--------
Level: 18"""
        self.assertIsNone(parse_stash_clipboard(gem_txt, skip_gems=True, skip_currency=True))
        self.assertIsNotNone(parse_stash_clipboard(gem_txt, skip_gems=False, skip_currency=True))

        cur_txt = """Item Class: Stackable Currency
Rarity: Currency
Exalted Orb
--------
Stack Size: 15/20"""
        self.assertIsNone(parse_stash_clipboard(cur_txt, skip_gems=True, skip_currency=True))
        res_cur = parse_stash_clipboard(cur_txt, skip_gems=True, skip_currency=False)
        self.assertEqual(res_cur, ("Exalted Orb", 15, "Stackable Currency"))

    def test_parse_stash_clipboard_keeps_runes_and_essences_with_stack(self) -> None:
        rune_txt = """Item Class: Socketable
Rarity: Currency
Greater Glacial Rune
--------
Stack Size: 4/10"""
        res = parse_stash_clipboard(rune_txt, skip_gems=True, skip_currency=True)
        self.assertEqual(res, ("Greater Glacial Rune", 4, "Socketable"))

        ess_txt = """Item Class: Stackable Currency
Rarity: Currency
Greater Essence of Torment
--------
Stack Size: 3/10"""
        res2 = parse_stash_clipboard(ess_txt, skip_gems=True, skip_currency=True)
        self.assertEqual(res2, ("Greater Essence of Torment", 3, "Stackable Currency"))

    def test_detect_occupied_points_on_empty_image(self) -> None:
        empty = Image.new("RGB", (300, 300), (15, 18, 24))
        self.assertEqual(detect_occupied_points(empty, (100, 100, 400, 400)), [])

    def test_detect_occupied_points_finds_dim_stack_digits(self) -> None:
        from PIL import ImageDraw
        img = Image.new("RGB", (500, 500), (10, 10, 12))
        d = ImageDraw.Draw(img)
        # Symulacja przygaszonej białej/szarej cyfry stacka (V=65, S=0) w lewym górnym rogu slotu
        d.rectangle([100, 100, 104, 114], fill=(65, 65, 65))
        d.rectangle([220, 260, 228, 274], fill=(75, 75, 75))
        pts = detect_occupied_points(img, (0, 0, 500, 500))
        self.assertEqual(len(pts), 2)

    def test_compute_inventory_dump_points_skips_excluded_and_empty(self) -> None:
        from PIL import ImageDraw
        img = Image.new("RGB", (600, 250), (12, 12, 14))
        d = ImageDraw.Draw(img)
        # Slot (0, 0) i (11, 4) i (5, 2) mają jasne itemy; (0, 0) jest wykluczony
        d.rectangle([15, 15, 35, 35], fill=(180, 120, 60))
        d.rectangle([565, 215, 585, 235], fill=(180, 120, 60))
        d.rectangle([265, 115, 285, 135], fill=(180, 120, 60))
        pts = compute_inventory_dump_points(img, (100, 200, 700, 450), excluded={(0, 0)})
        coords = [(c, r) for c, r, _x, _y in pts]
        self.assertEqual(coords, [(5, 2), (11, 4)])

    def test_default_bboxes_stay_hud_anchored_on_ultrawide(self) -> None:
        sb = default_stash_bbox(3440, 1440)
        ib = default_inv_bbox(3440, 1440)
        # Na 3440x1440 szerokość HUD 16:9 to 2560, więc Stash nie rozjeżdża się do 34% z 3440 (=1170)
        self.assertEqual(sb, default_stash_bbox(2560, 1440))
        self.assertEqual(ib[2] - ib[0], 2521 - 1676)
        self.assertGreater(ib[0], 2500)

    def test_waystone_tier_filter_and_slot_row_col(self) -> None:
        ws_t3 = """Item Class: Waystones
Rarity: Magic
Shattering Waystone (Tier 3)
--------
Waystone Tier: 3"""
        ws_t15 = """Item Class: Waystones
Rarity: Rare
Ravaged Waystone (Tier 15)
--------
Waystone Tier: 15"""
        self.assertEqual(extract_waystone_tier(ws_t3), 3)
        self.assertEqual(extract_waystone_tier(ws_t15), 15)
        self.assertIsNone(parse_stash_clipboard(ws_t3, min_waystone_tier=15))
        res15 = parse_stash_clipboard(ws_t15, min_waystone_tier=15)
        self.assertEqual(res15, ("Ravaged Waystone (Tier 15)", 1, "Waystones"))
        self.assertEqual(slot_row_col(150, 250, (0, 0, 1200, 1200), grid_n=12), (3, 2))


if __name__ == "__main__":
    unittest.main()
