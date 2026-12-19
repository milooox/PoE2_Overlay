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
    format_stash_report,
    parse_stash_clipboard,
    price_stash_item_on_trade,
    run_inventory_dump_worker,
    run_stash_scan_worker,
    slot_row_col,
    stash_trade_cache_key,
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

    def test_stash_trade_pricing_and_report_formatting(self) -> None:
        import threading
        from item_price_checker import StatDatabase, parse_poe2_clipboard
        from market_prices import MarketDatabase
        from trade_bridge import TradeBridgeClient
        from unittest.mock import patch

        mkt = MarketDatabase()
        mkt.chaos_per_div = 25.0
        mkt.ex_per_div = 200.0
        stat_db = StatDatabase()
        stat_db.load_from_trade_json({
            "result": [{"id": "explicit", "entries": [{"id": "explicit.life", "text": "+# to maximum Life"}]}]
        })
        client = TradeBridgeClient(port=18765)

        rare_raw = "Item Class: Rings\nRarity: Rare\nDoomFinger\nRuby Ring\n--------\n+90 to maximum Life"
        ckey, rsn = stash_trade_cache_key(parse_poe2_clipboard(rare_raw))
        self.assertEqual(rsn, "")
        self.assertTrue(ckey.startswith("r:Rings:"))

        with patch.object(client, "search_raw", return_value={"total": 2, "prices": [{"amount": 1.5, "currency": "divine"}]}):
            dval, pstr, status = price_stash_item_on_trade(
                rare_raw, client, stat_db, mkt, threading.Event(), trade_alive=True, sleep_on_ok=0.0
            )
        self.assertEqual((dval, pstr, status), (1.5, "1.50 div", "ok"))

        # Kolejne wywołanie trafia w cache bez zapytań sieciowych
        dval2, _pstr2, status2 = price_stash_item_on_trade(
            rare_raw, client, stat_db, mkt, threading.Event(), trade_alive=True, sleep_on_ok=0.0
        )
        self.assertEqual((dval2, status2), (1.5, "cache"))

        summary, lines = format_stash_report(
            {"Ruby Ring [Trade]": {"qty": 1, "div": 1.5}},
            ["Scroll of Wisdom"],
            {"normal_baza": 1},
            mkt,
            valuable_locs=[(1.5, "[Zakł. 1, R2/K3] Ruby Ring — 1.50 div")],
        )
        self.assertIn("1.50 div", summary)
        self.assertTrue(any("R2/K3" in ln for ln in lines))

    def test_inventory_dump_worker_reports_warning_when_poe2_not_focused(self) -> None:
        import threading
        from unittest.mock import patch

        statuses = []
        cleaned = []
        closing = threading.Event()
        with patch("stash_scanner.wait_for_keys_released"), \
             patch("stash_scanner.is_poe2_foreground", return_value=False), \
             patch("stash_scanner.focus_poe2_window", return_value=False), \
             patch.object(closing, "wait", return_value=False):
            run_inventory_dump_worker(
                (0, 0, 100, 100),
                set(),
                closing,
                lambda msg, kind: statuses.append((msg, kind)),
                lambda: cleaned.append(True),
                trigger_vks=[0x75],
            )
        self.assertEqual(cleaned, [True])
        self.assertTrue(any(kind == "warn" and "PoE 2" in msg for msg, kind in statuses))

    def test_stash_scan_worker_respects_cancel_event(self) -> None:
        import threading
        from unittest.mock import Mock, patch

        closing = threading.Event()
        cancel = threading.Event()
        cancel.set()
        reports = []
        cleaned = []
        with patch("stash_scanner.wait_for_keys_released"):
            run_stash_scan_worker(
                bbox=(0, 0, 400, 400),
                tabs_count=1,
                skip_gems=True,
                skip_currency=True,
                use_trade=True,
                min_waystone_tier=15,
                market=Mock(),
                trade_client=Mock(),
                stat_db=Mock(),
                closing_event=closing,
                cancel_event=cancel,
                read_clipboard_fn=lambda: "",
                on_progress=lambda _m: None,
                on_report=lambda s, ln, fin: reports.append((s, ln, fin)),
                on_retry_queue_updated=lambda _q: None,
                on_cleanup=lambda: cleaned.append(True),
            )
        self.assertEqual(cleaned, [True])
        self.assertTrue(any(fin for _s, _ln, fin in reports))

    def test_stash_scan_worker_stops_phase2_after_3_consecutive_timeouts(self) -> None:
        import threading
        from unittest.mock import Mock, patch
        from market_prices import MarketDatabase

        closing = threading.Event()
        reports = []
        cleaned = []
        calls = []
        rare_tpl = "Item Class: Rings\nRarity: Rare\nItem {i}\nRuby Ring\n--------\n+80 to maximum Life"
        raw_items = [rare_tpl.format(i=i) for i in range(4)]
        idx = {"n": 0}

        def fake_copy(*_a, **_kw):
            i = idx["n"]
            idx["n"] += 1
            return raw_items[i] if i < len(raw_items) else ""

        def fake_price(*_a, **_kw):
            calls.append(1)
            return None, None, "timeout"

        fake_u32 = Mock()
        fake_u32.GetAsyncKeyState.return_value = 0
        fake_trade = Mock()
        fake_trade.is_alive.return_value = True
        fake_trade.get_cached.return_value = None
        fake_grab = Image.new("RGB", (400, 400), (10, 10, 10))
        pts = [(100 + i * 50, 100) for i in range(4)]

        with patch("stash_scanner.ctypes", Mock(windll=Mock(user32=fake_u32))), \
             patch("stash_scanner.wait_for_keys_released"), \
             patch("stash_scanner.is_poe2_foreground", return_value=True), \
             patch("stash_scanner.is_poe2_elevated_uipi_block", return_value=False), \
             patch("stash_scanner.ImageGrab.grab", return_value=fake_grab), \
             patch("stash_scanner.classify_stash_tab", return_value="grid"), \
             patch("stash_scanner.detect_occupied_points", return_value=pts), \
             patch("stash_scanner._copy_slot_clipboard_win32", side_effect=fake_copy), \
             patch("stash_scanner.price_stash_item_on_trade", side_effect=fake_price), \
             patch.object(closing, "wait", return_value=False):
            run_stash_scan_worker(
                bbox=(0, 0, 400, 400),
                tabs_count=1,
                skip_gems=True,
                skip_currency=True,
                use_trade=True,
                min_waystone_tier=15,
                market=MarketDatabase(),
                trade_client=fake_trade,
                stat_db=Mock(),
                closing_event=closing,
                read_clipboard_fn=lambda: "",
                on_progress=lambda _m: None,
                on_report=lambda s, ln, fin: reports.append((s, ln, fin)),
                on_retry_queue_updated=lambda _q: None,
                on_cleanup=lambda: cleaned.append(True),
            )
        self.assertEqual(len(calls), 3)
        self.assertEqual(cleaned, [True])
        self.assertTrue(any("nie odpowiada" in s for s, _ln, fin in reports if fin))


if __name__ == "__main__":
    unittest.main()
