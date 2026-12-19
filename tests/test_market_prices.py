import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from market_prices import MarketDatabase, normalize_name


class TestMarketPrices(unittest.TestCase):
    def setUp(self) -> None:
        self.db = MarketDatabase()
        self.db.ex_per_div = 200.0
        self.db.chaos_per_div = 25.0
        self.db.items = {
            "divineorb": ("Divine Orb", 1.0, "Currency"),
            "orbofalchemy": ("Orb of Alchemy", 0.006, "Currency"),
            "exaltedorb": ("Exalted Orb", 0.005, "Currency"),
            "lesserwardrune": ("Lesser Ward Rune", 0.008, "Runes"),
            "greaterchaosorb": ("Greater Chaos Orb", 0.12, "Currency"),
        }

    def test_normalize_name(self) -> None:
        self.assertEqual(normalize_name("3x Orb of Alchemy!"), "3xorbofalchemy")
        self.assertEqual(normalize_name("Lesser-Ward  Rune"), "lesserwardrune")

    def test_format_price_tiers(self) -> None:
        self.assertEqual(self.db.format_price(1.25), "1.25 div")
        self.assertEqual(self.db.format_price(0.12), "3.0 chaos")
        self.assertEqual(self.db.format_price(0.01), "2.0 ex")

    def test_trade_price_to_div(self) -> None:
        self.assertAlmostEqual(self.db.trade_price_to_div(2, "divine"), 2.0)
        self.assertAlmostEqual(self.db.trade_price_to_div(25, "chaos"), 1.0)
        self.assertAlmostEqual(self.db.trade_price_to_div(100, "exalted"), 0.5)
        self.assertAlmostEqual(self.db.trade_price_to_div(10, "alch"), 0.06)

    def test_parse_and_price_line_exact_and_qty(self) -> None:
        res = self.db.parse_and_price_line("3x Orb of Alchemy")
        self.assertIsNotNone(res)
        self.assertEqual(res["qty"], 3)
        self.assertEqual(res["name"], "Orb of Alchemy")
        self.assertAlmostEqual(res["total_div"], 0.018)
        self.assertEqual(res["price_str"], "3.6 ex")

    def test_parse_and_price_line_no_space_ocr(self) -> None:
        res = self.db.parse_and_price_line("1x LesserWard Rune")
        self.assertIsNotNone(res)
        self.assertEqual(res["name"], "Lesser Ward Rune")
        self.assertEqual(res["category"], "Runes")

    def test_parse_and_price_line_rune_keyword(self) -> None:
        res = self.db.parse_and_price_line("Remnant of Opulent")
        self.assertIsNotNone(res)
        self.assertEqual(res["kind"], "rune")
        self.assertEqual(res["tier"], "S-TIER")

    def test_parse_and_price_line_unknown_returns_none(self) -> None:
        self.assertIsNone(self.db.parse_and_price_line("Unique Jewellery"))
        self.assertIsNone(self.db.parse_and_price_line("ab"))

    def test_refresh_survives_single_category_http_failure(self) -> None:
        import io
        import json
        from unittest.mock import patch

        def fake_urlopen(req, timeout=10):
            if "type=Runes" in req.full_url:
                raise OSError("HTTP 502 Bad Gateway")
            payload = {
                "core": {"rates": {"exalted": 210, "chaos": 30}, "items": [{"id": "ex", "name": "Exalted Orb"}]},
                "lines": [{"id": "ex", "primaryValue": 0.005}],
            }
            buf = io.BytesIO(json.dumps(payload).encode("utf-8"))
            buf.__enter__ = lambda s=buf: s
            buf.__exit__ = lambda *a: False
            return buf

        db = MarketDatabase()
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            cnt = db.refresh()
        self.assertGreaterEqual(cnt, 2)
        self.assertEqual(db.chaos_per_div, 30.0)
        self.assertIn("Runes:", db.last_error or "")


if __name__ == "__main__":
    unittest.main()
