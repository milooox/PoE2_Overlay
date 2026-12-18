import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from item_price_checker import StatDatabase, build_trade_query, parse_poe2_clipboard


SAMPLE_RARE_RING = """Item Class: Rings
Rarity: Rare
Brimstone Coil
Prismatic Ring
--------
Requirements:
Level: 64
--------
Item Level: 79
--------
+10% to all Elemental Resistances (implicit)
--------
+84 to maximum Life
+38% to Fire Resistance
+22% to Cold Resistance
+12 to Light Radius
"""

SAMPLE_UNIQUE = """Item Class: Belts
Rarity: Unique
Headhunter
Heavy Belt
--------
Item Level: 81
--------
+32 to Strength (implicit)
--------
+55 to maximum Life
+45 to Dexterity
"""

SAMPLE_GEM = """Item Class: Skill Gems
Rarity: Gem
Spark
--------
Level: 19
Quality: +20%
"""


class TestItemPriceChecker(unittest.TestCase):
    def test_parse_rare_ring_and_selects_high_value_perks(self) -> None:
        item = parse_poe2_clipboard(SAMPLE_RARE_RING)
        self.assertIsNotNone(item)
        self.assertEqual(item.rarity, "Rare")
        self.assertEqual(item.name, "Brimstone Coil")
        self.assertEqual(item.base_type, "Prismatic Ring")
        self.assertEqual(item.item_level, 79)
        self.assertEqual(len(item.mods), 5)
        self.assertEqual(item.mods[0].section, "implicit")
        self.assertFalse(item.mods[0].selected)
        self.assertTrue(item.mods[1].selected)  # +84 to maximum Life
        self.assertEqual(item.mods[1].min_val, 71.4)
        self.assertTrue(item.mods[2].selected)  # Fire Resistance
        self.assertFalse(item.mods[4].selected)  # Light Radius

    def test_stat_db_matching_and_query_build(self) -> None:
        db = StatDatabase()
        cnt = db.load_from_trade_json({
            "result": [
                {
                    "id": "explicit",
                    "entries": [
                        {"id": "explicit.stat_3299347043", "text": "+# to maximum Life"},
                        {"id": "explicit.stat_3372524247", "text": "+#% to Fire Resistance"},
                    ],
                }
            ]
        })
        self.assertGreaterEqual(cnt, 2)
        item = parse_poe2_clipboard(SAMPLE_RARE_RING)
        assert item is not None
        sid_life = db.match_mod(item.mods[1])
        sid_fire = db.match_mod(item.mods[2])
        self.assertEqual(sid_life, "explicit.stat_3299347043")
        self.assertEqual(sid_fire, "explicit.stat_3372524247")

        payload = build_trade_query(item, [(sid_life, 70), (sid_fire, 32)])
        filters = payload["query"]["stats"][0]["filters"]
        self.assertEqual(len(filters), 2)
        self.assertEqual(filters[0], {"id": "explicit.stat_3299347043", "value": {"min": 70}})

    def test_unique_and_gem_queries(self) -> None:
        u = parse_poe2_clipboard(SAMPLE_UNIQUE)
        assert u is not None
        uq = build_trade_query(u, [])
        self.assertEqual(uq["query"]["name"], "Headhunter")
        self.assertEqual(uq["query"]["type"], "Heavy Belt")

        g = parse_poe2_clipboard(SAMPLE_GEM)
        assert g is not None
        gq = build_trade_query(g, [])
        self.assertEqual(gq["query"]["type"], "Spark")
        self.assertEqual(gq["query"]["filters"]["misc_filters"]["filters"]["gem_level"]["min"], 19)

    def test_advanced_alt_clipboard_strips_ranges_and_headers(self) -> None:
        adv = """Item Class: Amulets
Rarity: Rare
Rage Rosary
Gold Amulet
--------
Item Level: 79
--------
{ Suffix Modifier "of Variegation" (Tier: 3) — Elemental, Fire, Cold, Lightning, Resistance }
39(35-39)% increased Critical Damage Bonus
+13(12-14)% to all Elemental Resistances
+2 to Level of all Melee Skills
"""
        item = parse_poe2_clipboard(adv)
        assert item is not None
        self.assertEqual(len(item.mods), 3)
        self.assertEqual(item.mods[0].template, "#% increased critical damage bonus")
        self.assertEqual(item.mods[0].values, [39.0])
        self.assertEqual(item.mods[1].template, "#% to all elemental resistances")
        self.assertEqual(item.mods[1].values, [13.0])
        self.assertEqual(item.mods[2].min_val, 2.0)
        q = build_trade_query(item, [("explicit.stat_1", 33.1)])
        self.assertEqual(q["query"]["filters"]["type_filters"]["filters"]["category"]["option"], "accessory.amulet")


if __name__ == "__main__":
    unittest.main()
