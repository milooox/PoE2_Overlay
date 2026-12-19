import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from gear_optimizer import (
    OfferItem,
    compute_effective_constraints,
    equipped_slot_points,
    mark_price_fixers,
    parse_clipboard_equipped_item,
    parse_pob_xml_full,
    parse_pob_xml_gaps,
    parse_trade_offer,
    search_stat_options,
    solve_gear_combination,
)


class _DummyStatDB:
    entries = [
        ("to fire resistance", "explicit.stat_fire", "+#% to Fire Resistance", "explicit"),
        ("to cold resistance", "explicit.stat_cold", "+#% to Cold Resistance", "explicit"),
        ("to level of all melee skills", "explicit.stat_melee", "+# to Level of all Melee Skills", "explicit"),
        ("to spirit", "explicit.stat_spirit", "+# to Spirit", "explicit"),
    ]


class _DummyMarket:
    def trade_price_to_div(self, amount: float, currency: str) -> float:
        return amount if currency == "divine" else amount / 200.0

    def format_price(self, div: float) -> str:
        return f"{div:.2f} div"


class TestGearOptimizer(unittest.TestCase):
    def test_search_stat_options_narrows_with_tokens(self) -> None:
        db = _DummyStatDB()
        all_res = search_stat_options(db, "resistance")
        self.assertEqual(len(all_res), 2)
        fire_only = search_stat_options(db, "fire res")
        self.assertEqual(len(fire_only), 1)
        self.assertEqual(fire_only[0][0], "explicit.stat_fire")

    def test_parse_trade_offer_and_solve_combination(self) -> None:
        mkt = _DummyMarket()
        raw_ring = {
            "id": "r1",
            "name": "Storm Nail",
            "baseType": "Amethyst Ring",
            "price": {"amount": 2, "currency": "divine"},
            "whisper": "@seller hi",
            "implicitMods": ["+12% to Chaos Resistance"],
            "explicitMods": ["+80 to maximum Life", "+15% to all Elemental Resistances", "+20% to Cold Resistance"],
        }
        ring = parse_trade_offer(raw_ring, "ring_2", mkt)
        self.assertIsNotNone(ring)
        self.assertEqual(ring.stats["cold_res"], 35.0)
        self.assertEqual(ring.stats["fire_res"], 15.0)
        self.assertEqual(ring.stats["life"], 80.0)

        cheap_boots = OfferItem("boots", "b1", "Cheap Boots", 1.0, "1.00 div", "", stats={"fire_res": 30.0, "cold_res": 0.0, "life": 60.0})
        pricy_boots = OfferItem("boots", "b2", "Pricy Boots", 8.0, "8.00 div", "", stats={"fire_res": 45.0, "cold_res": 40.0, "life": 100.0})
        sols = solve_gear_combination(
            {"ring_2": [ring], "boots": [pricy_boots, cheap_boots]},
            {"fire_res": 40.0, "cold_res": 30.0, "life": 130.0},
            max_budget_div=5.0,
            mode="cheapest",
        )
        self.assertEqual(len(sols), 1)
        self.assertAlmostEqual(sols[0].total_div, 3.0)
        self.assertEqual(sols[0].items["boots"].item_id, "b1")

    def test_parse_pob_xml_gaps(self) -> None:
        xml = """<PathOfBuilding><Build><PlayerStat stat="FireResist" value="75"/><PlayerStat stat="ColdResist" value="55"/><PlayerStat stat="LightningResist" value="80"/><PlayerStat stat="ChaosResist" value="21"/></Build></PathOfBuilding>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as tf:
            tf.write(xml)
            path = tf.name
        try:
            gaps = parse_pob_xml_gaps(path)
            self.assertEqual(gaps["fire_res"], 0.0)
            self.assertEqual(gaps["cold_res"], 20.0)
            self.assertEqual(gaps["light_res"], 0.0)
            self.assertEqual(gaps["chaos_res"], 54.0)
        finally:
            os.remove(path)

    def test_pob_full_equipped_compensation_and_dps_score(self) -> None:
        xml = """<PathOfBuilding>
            <Build><PlayerStat stat="FireResist" value="75"/><PlayerStat stat="ColdResist" value="65"/></Build>
            <Items>
                <Item id="1">+37% to Fire Resistance\n+80 to maximum Life</Item>
                <Slot name="Helmet" itemId="1"/>
            </Items>
        </PathOfBuilding>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as tf:
            tf.write(xml)
            path = tf.name
        try:
            full = parse_pob_xml_full(path)
            eff = compute_effective_constraints(full["gaps"], full["equipped"], ["helmet"], include_replaced=True)
            self.assertEqual(eff["fire_res"], 37.0)
            self.assertEqual(eff["cold_res"], 10.0)
            self.assertEqual(eff["life"], 80.0)
        finally:
            os.remove(path)

        mkt = _DummyMarket()
        hi_dps = parse_trade_offer({
            "id": "g1", "name": "DPS Gloves", "baseType": "Bracers",
            "price": {"amount": 2, "currency": "divine"},
            "explicitMods": ["+2 to Level of all Melee Skills", "Adds 10 to 20 Physical Damage to Attacks"],
        }, "gloves", mkt)
        lo_dps = parse_trade_offer({
            "id": "g2", "name": "Tank Gloves", "baseType": "Bracers",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["+50 to maximum Life"],
        }, "gloves", mkt)
        sols = solve_gear_combination({"gloves": [lo_dps, hi_dps]}, {}, max_budget_div=5.0, mode="max_stats")
        self.assertEqual(sols[0].items["gloves"].item_id, "g1")
        self.assertGreater(sols[0].dps_score, 80.0)

    def test_pin_reject_and_rune_socket_fill(self) -> None:
        b_sock = OfferItem("boots", "b_sock", "Socketed Boots", 0.5, "0.50 div", "", stats={"cold_res": 0.0}, free_sockets=1)
        b_res = OfferItem("boots", "b_res", "Cold Boots", 3.0, "3.00 div", "", stats={"cold_res": 20.0}, free_sockets=0)
        # Bez run nie przejdzie b_sock; z pustym socketem (+18%) przejdzie taniej
        sol_no_rune = solve_gear_combination({"boots": [b_sock, b_res]}, {"cold_res": 15.0}, 5.0, allow_rune_fill=False)
        self.assertEqual(sol_no_rune[0].items["boots"].item_id, "b_res")

        sol_rune = solve_gear_combination({"boots": [b_sock, b_res]}, {"cold_res": 15.0}, 5.0, allow_rune_fill=True)
        self.assertEqual(sol_rune[0].items["boots"].item_id, "b_sock")
        self.assertEqual(sol_rune[0].free_sockets, 1)

        # Odrzucenie b_sock wymusza b_res; przypięcie b_res też wybiera b_res
        sol_rej = solve_gear_combination({"boots": [b_sock, b_res]}, {"cold_res": 15.0}, 5.0, rejected_ids={"b_sock"})
        self.assertEqual(sol_rej[0].items["boots"].item_id, "b_res")
        sol_pin = solve_gear_combination({"boots": [b_sock, b_res]}, {"cold_res": 15.0}, 5.0, pinned_items={"boots": b_res})
        self.assertEqual(sol_pin[0].items["boots"].item_id, "b_res")

    def test_requirements_price_fixers_and_eq_scan_helpers(self) -> None:
        pts = equipped_slot_points(2560, 1440)
        self.assertEqual(set(pts.keys()), {"helmet", "amulet", "body", "ring_1", "ring_2", "gloves", "belt", "boots"})
        self.assertTrue(all(1600 < x < 2560 and 100 < y < 700 for x, y in pts.values()))

        # Wymagania Int=80 przy graczu Int=30 -> item wymagający 80 Int bez +Int jest odrzucany
        g_hi_req = OfferItem("gloves", "g1", "HiInt", 1.0, "1 div", "", req_int=80, req_lvl=70)
        g_ok_req = OfferItem("gloves", "g2", "LowInt", 2.0, "2 div", "", req_int=30, req_lvl=70)
        sol_req = solve_gear_combination(
            {"gloves": [g_hi_req, g_ok_req]}, {}, 5.0, player_stats={"lvl": 79, "str": 180, "dex": 95, "int": 30}
        )
        self.assertEqual(sol_req[0].items["gloves"].item_id, "g2")

        # Price-fixer: 1 bardzo tania oferta (<40% mediany) jest oznaczana i pomijana
        offers = [
            OfferItem("ring_2", "pf", "FakeCheap", 0.1, "0.1 div", "", age_hours=1.0),
            OfferItem("ring_2", "r2", "Real2", 2.0, "2.0 div", "", age_hours=2.0),
            OfferItem("ring_2", "r3", "Real3", 2.2, "2.2 div", "", age_hours=3.0),
            OfferItem("ring_2", "r4", "Real4", 2.5, "2.5 div", "", age_hours=1.0),
        ]
        mark_price_fixers(offers)
        self.assertTrue(offers[0].price_fixer_warn)
        sol_pf = solve_gear_combination({"ring_2": offers}, {}, 5.0, skip_price_fixers=True)
        self.assertEqual(sol_pf[0].items["ring_2"].item_id, "r2")

        skey, st = parse_clipboard_equipped_item("Item Class: Belts\nRarity: Rare\nMind Girdle\n--------\n+90 to maximum Life\n+25% to Chaos Resistance")
        self.assertEqual(skey, "belt")
        self.assertEqual(st["life"], 90.0)
        self.assertEqual(st["chaos_res"], 25.0)

    def test_poe2_trade_dict_mods_with_brackets_are_parsed_cleanly(self) -> None:
        mkt = _DummyMarket()
        raw_poe2 = {
            "id": "am1",
            "name": "Chimeric Torc",
            "baseType": "Jade Amulet",
            "price": {"amount": 8, "currency": "divine"},
            "explicitMods": [
                {"description": "+139 to maximum Life", "domain": "explicit"},
                {"description": "+2 to Level of all [Melee|Melee] Skills", "domain": "explicit"},
                {"description": "+16% to all [ElementalDamage|Elemental] [Resistances]", "domain": "explicit"},
            ],
        }
        oi = parse_trade_offer(raw_poe2, "amulet", mkt)
        self.assertIsNotNone(oi)
        self.assertEqual(oi.stats["life"], 139.0)
        self.assertEqual(oi.stats["fire_res"], 16.0)
        self.assertEqual(oi.stats["cold_res"], 16.0)
        self.assertEqual(oi.stats["dps_score"], 80.0)
        self.assertIn("+16% to all Elemental Resistances", oi.mods)


if __name__ == "__main__":
    unittest.main()
