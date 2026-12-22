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

    def test_default_gear_presets_and_paperdoll_layout(self) -> None:
        from gear_optimizer import DEFAULT_GEAR_PRESETS, SLOT_DEFS
        from gear_paperdoll import CANVAS_H, CANVAS_W, PAPERDOLL_LAYOUT, format_slot_tooltip_lines

        for req_name in (
            "miloooox 4-Slot (Giant's Blood)",
            "miloooox 5-Slot (zostaw Grim Nail)",
            "miloooox 6-Slot + Ringi (Giant's Blood)",
        ):
            self.assertIn(req_name, DEFAULT_GEAR_PRESETS)
            p = DEFAULT_GEAR_PRESETS[req_name]
            self.assertEqual(p["player_req"]["lvl"], "89")
            self.assertTrue(all(s in SLOT_DEFS for s in p["slots"]))

        self.assertEqual(set(PAPERDOLL_LAYOUT.keys()), set(SLOT_DEFS.keys()))
        boxes = list(PAPERDOLL_LAYOUT.items())
        for i, (k1, (x1, y1, w1, h1, _l1, _i1)) in enumerate(boxes):
            self.assertGreaterEqual(x1, 0)
            self.assertGreaterEqual(y1, 0)
            self.assertLessEqual(x1 + w1, CANVAS_W)
            self.assertLessEqual(y1 + h1, CANVAS_H)
            for k2, (x2, y2, w2, h2, _l2, _i2) in boxes[i + 1:]:
                overlap = not (x1 + w1 <= x2 or x2 + w2 <= x1 or y1 + h1 <= y2 or y2 + h2 <= y1)
                self.assertFalse(overlap, f"Overlapping paperdoll slots: {k1} and {k2}")

        hdr, lines = format_slot_tooltip_lines(
            "gloves",
            True,
            [("+# to Level of all Melee Skills", "2")],
            30,
            {"fire_res": 107, "cold_res": 89, "light_res": 75, "chaos_res": 71, "life": 500},
        )
        self.assertIn("DO WYMIANY", hdr)
        joined = "\n".join(t for t, _c in lines)
        self.assertIn("Level of all Melee Skills (min: 2)", joined)
        self.assertIn("Fire 107%", joined)
        self.assertNotIn("Movement Speed", joined)

        hdr_b, lines_b = format_slot_tooltip_lines("boots", True, [], 30, {})
        self.assertIn("Buty", hdr_b)
        self.assertTrue(any("Movement Speed ≥ 30%" in t for t, _c in lines_b))

    def test_stripped_calculator_armour_sort_and_max_armour_solver(self) -> None:
        from gear_optimizer import build_slot_search_payload, compute_missing_from_stripped

        missing = compute_missing_from_stripped({"fire_res": -32, "cold_res": -14, "light_res": 0, "chaos_res": 33})
        self.assertEqual(missing["fire_res"], 107.0)
        self.assertEqual(missing["cold_res"], 89.0)
        self.assertEqual(missing["light_res"], 75.0)
        self.assertEqual(missing["chaos_res"], 42.0)

        p_body = build_slot_search_payload("body", 5.0, sort_by="armour")
        self.assertEqual(p_body["sort"], {"ar": "desc"})
        self.assertEqual(p_body["query"]["filters"]["equipment_filters"]["filters"]["ar"], {"min": 1})

        p_ring = build_slot_search_payload("ring_1", 5.0, sort_by="armour")
        self.assertEqual(p_ring["sort"], {"price": "asc"})

        mkt = _DummyMarket()
        low_ar = parse_trade_offer({
            "id": "b1", "name": "Cheap", "baseType": "Plate",
            "price": {"amount": 1, "currency": "divine"},
            "extended": {"ar": 600},
            "explicitMods": ["+100 to maximum Life", "+40% to Fire Resistance"],
        }, "body", mkt)
        high_ar = parse_trade_offer({
            "id": "b2", "name": "Tank", "baseType": "Full Plate",
            "price": {"amount": 4, "currency": "divine"},
            "extended": {"ar": 1850},
            "explicitMods": ["+110 to maximum Life", "+38% to Fire Resistance"],
        }, "body", mkt)
        self.assertEqual(high_ar.stats["armour"], 1850.0)
        sols = solve_gear_combination({"body": [low_ar, high_ar]}, {"fire_res": 30}, 5.0, mode="max_armour")
        self.assertEqual(sols[0].items["body"].item_id, "b2")
        self.assertEqual(sols[0].totals["armour"], 1850.0)

        p_ev = build_slot_search_payload("body", 5.0, sort_by="evasion")
        self.assertEqual(p_ev["sort"], {"ev": "desc"})
        self.assertEqual(p_ev["query"]["filters"]["equipment_filters"]["filters"]["ev"], {"min": 1})

        hi_ev = parse_trade_offer({
            "id": "b3", "name": "Acrobat", "baseType": "Coat",
            "price": {"amount": 2, "currency": "divine"},
            "extended": {"ar": 300, "ev": 1900},
            "explicitMods": ["+100 to maximum Life", "+38% to Fire Resistance"],
        }, "body", mkt)
        sols_ev = solve_gear_combination(
            {"body": [high_ar, hi_ev]}, {"fire_res": 30}, 5.0,
            mode="max_defense", defense_pref="evasion",
        )
        self.assertEqual(sols_ev[0].items["body"].item_id, "b3")

        sols_hyb = solve_gear_combination(
            {"body": [high_ar, hi_ev]}, {"fire_res": 30}, 5.0,
            mode="max_defense", defense_pref="armour_evasion",
        )
        self.assertEqual(sols_hyb[0].items["body"].item_id, "b3")  # 2200 > 1850

        from gear_optimizer import DEFAULT_GEAR_PRESETS, compute_max_slot_div
        for pname, pdata in DEFAULT_GEAR_PRESETS.items():
            for perk in pdata["perks"]:
                self.assertNotEqual(perk[0], "explicit.stat_2923486259", f"{pname} should keep Chaos Res global")

        # Max Obrona auto-caps per-slot price below total budget so items can actually combine
        cap_4 = compute_max_slot_div(100.0, 4, "max_defense")
        self.assertLess(cap_4, 100.0)
        self.assertAlmostEqual(cap_4, 100.0 / 1.8, places=2)
        cap_6 = compute_max_slot_div(100.0, 6, "max_defense")
        self.assertLess(cap_6, cap_4)
        # Explicit user cap is respected and clamped to total budget
        self.assertEqual(compute_max_slot_div(100.0, 4, "max_defense", 25.0), 25.0)
        self.assertEqual(compute_max_slot_div(20.0, 4, "max_defense", 50.0), 20.0)
        # Cheapest mode uses full budget as max per slot
        self.assertEqual(compute_max_slot_div(100.0, 4, "cheapest"), 100.0)

    def test_render_poe_slot_icons_all_slots_active_and_inactive(self) -> None:
        from gear_optimizer import SLOT_DEFS
        from gear_paperdoll import ICON_SIZES, render_poe_slot_icon

        for skey in SLOT_DEFS:
            iw, ih = ICON_SIZES[skey]
            for active in (True, False):
                img = render_poe_slot_icon(skey, iw, ih, active=active)
                self.assertEqual(img.mode, "RGBA")
                self.assertEqual(img.size, (iw, ih))
                alpha_min, alpha_max = img.getchannel("A").getextrema()
                self.assertEqual(alpha_min, 0, f"{skey} should have transparent background")
                self.assertGreater(alpha_max, 180, f"{skey} should contain visible silhouette")

    def test_search_stat_options_synonyms_offline_and_rune_plan(self) -> None:
        from gear_optimizer import build_slot_search_payload, compute_rune_plan, search_stat_options
        from item_price_checker import StatDatabase

        empty_db = StatDatabase()
        # Offline fallback + synonym matching
        res_req = search_stat_options(empty_db, "requi")
        self.assertTrue(any("Attribute Requirements" in disp for _s, disp in res_req))
        res_low = search_stat_options(empty_db, "lower requirements")
        self.assertTrue(any("Attribute Requirements" in disp for _s, disp in res_low))
        res_pl = search_stat_options(empty_db, "wymagania")
        self.assertTrue(any("Attribute Requirements" in disp for _s, disp in res_pl))
        res_ms = search_stat_options(empty_db, "ms")
        self.assertTrue(any("Movement Speed" in disp for _s, disp in res_ms))
        res_leech = search_stat_options(empty_db, "leech")
        self.assertTrue(any("Mana" in disp for _s, disp in res_leech))

        # Live /stats database matching ("increased Attribute Requirements" -> found by "reduced"/"lower")
        live_db = StatDatabase()
        live_db.load_from_trade_json({
            "result": [{
                "id": "explicit",
                "entries": [
                    {"id": "explicit.stat_3639275092", "text": "#% increased Attribute Requirements"},
                    {"id": "explicit.stat_295075366", "text": "#% increased Strength Requirement"},
                ],
            }]
        })
        res_live_red = search_stat_options(live_db, "reduced Attribute Requirements")
        self.assertTrue(any(sid == "explicit.stat_3639275092" for sid, _d in res_live_red))
        res_live_low = search_stat_options(live_db, "lower requirements")
        self.assertTrue(any(sid == "explicit.stat_3639275092" for sid, _d in res_live_low))

        # Reduced Attribute Requirements encodes as max: -abs(mv) in PoE 2 Trade API
        p_req = build_slot_search_payload("boots", 5.0, [("explicit.stat_3639275092", 20)])
        stat_flt = p_req["query"]["stats"][0]["filters"][0]
        self.assertEqual(stat_flt, {"id": "explicit.stat_3639275092", "value": {"max": -20}})

        plan = compute_rune_plan(
            {"fire_res": 90, "cold_res": 75, "light_res": 50},
            {"fire_res": 107, "cold_res": 89, "light_res": 75},
            free_sockets=4,
            rune_val=18.0,
        )
        # Deficits: light=25 (2 runes), fire=17 (1 rune), cold=14 (1 rune)
        self.assertEqual(plan, {"fire": 1, "cold": 1, "light": 2})

    def test_count_group_statgroup_sort_and_diagnose_solver_failure(self) -> None:
        from gear_optimizer import build_slot_search_payload, diagnose_solver_failure

        wg = {"type": "weight", "value": {"min": 30}, "filters": [{"id": "explicit.stat_2923486259", "value": {"weight": 2.5}}]}
        cg = {"type": "count", "value": {"min": 1}, "filters": [{"id": "explicit.stat_2923486259", "value": {"min": 18}}]}

        p_belt = build_slot_search_payload(
            "belt", 7.0, [("explicit.stat_3299347043", 55)],
            weight_group=wg, count_group=cg, sort_by="armour",
        )
        self.assertEqual(p_belt["sort"], {"statgroup.0": "desc"})
        self.assertEqual(p_belt["query"]["stats"][0]["type"], "weight")
        self.assertEqual(p_belt["query"]["stats"][1]["type"], "and")
        self.assertEqual(p_belt["query"]["stats"][2]["type"], "count")

        p_ring_w = build_slot_search_payload("ring_1", 7.0, weight_group=wg, sort_by="weight")
        self.assertEqual(p_ring_w["sort"], {"statgroup.0": "desc"})

        # Armour slot still sorts by ar desc even with weight_group
        p_body = build_slot_search_payload("body", 7.0, weight_group=wg, count_group=cg, sort_by="armour")
        self.assertEqual(p_body["sort"], {"ar": "desc"})

        # Diagnose missing slot
        msg_empty = diagnose_solver_failure({"belt": []}, {"life": 100}, 10.0)
        self.assertIn("Pas", msg_empty)

        # Diagnose budget overflow
        mkt = _DummyMarket()
        exp_belt = parse_trade_offer({
            "id": "e1", "name": "Pricey", "baseType": "Heavy Belt",
            "price": {"amount": 15, "currency": "divine"},
            "explicitMods": ["+100 to maximum Life"],
        }, "belt", mkt)
        msg_bud = diagnose_solver_failure({"belt": [exp_belt]}, {"life": 50}, 10.0)
        self.assertIn("15.0 div", msg_bud)

        # Diagnose stat shortfall (Life / Chaos Res)
        ch_belt = parse_trade_offer({
            "id": "c1", "name": "Low", "baseType": "Heavy Belt",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["+40 to maximum Life", "+10% to Chaos Resistance"],
        }, "belt", mkt)
        msg_stat = diagnose_solver_failure({"belt": [ch_belt]}, {"life": 200, "chaos_res": 50}, 10.0)
        self.assertIn("maks. 40 / wym. 200", msg_stat)
        self.assertIn("maks. 10% / wym. 50%", msg_stat)

    def test_any_slot_perk_mana_leech_solver_and_diagnose(self) -> None:
        from gear_optimizer import diagnose_solver_failure, offer_matches_perk

        mkt = _DummyMarket()
        r1_no_leech = parse_trade_offer({
            "id": "r1a", "name": "Plain", "baseType": "Ruby Ring",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["+80 to maximum Life", "+30% to Fire Resistance"],
        }, "ring_1", mkt)
        r2_no_leech = parse_trade_offer({
            "id": "r2a", "name": "Cheap No Leech", "baseType": "Topaz Ring",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["+90 to maximum Life", "+30% to Lightning Resistance"],
        }, "ring_2", mkt)
        r2_with_leech = parse_trade_offer({
            "id": "r2b", "name": "Leecher", "baseType": "Topaz Ring",
            "price": {"amount": 2, "currency": "divine"},
            "explicitMods": ["+80 to maximum Life", "Leeches 6.87% of Physical Attack Damage as Mana"],
        }, "ring_2", mkt)

        perk_txt = "Leech #% of Physical Attack Damage as Mana"
        self.assertFalse(offer_matches_perk(r1_no_leech, perk_txt, 4.0))
        self.assertTrue(offer_matches_perk(r2_with_leech, perk_txt, 4.0))
        self.assertFalse(offer_matches_perk(r2_with_leech, perk_txt, 8.0))

        # Solver must pick r1a + r2b even though r1a + r2a is cheaper
        sols = solve_gear_combination(
            {"ring_1": [r1_no_leech], "ring_2": [r2_no_leech, r2_with_leech]},
            {"life": 100},
            5.0,
            mode="cheapest",
            any_slot_perks=[(perk_txt, 4.0)],
        )
        self.assertEqual(len(sols), 1)
        self.assertEqual(sols[0].items["ring_1"].item_id, "r1a")
        self.assertEqual(sols[0].items["ring_2"].item_id, "r2b")

        # Diagnose reports missing any-slot perk when none of the offers match
        diag = diagnose_solver_failure(
            {"ring_1": [r1_no_leech], "ring_2": [r2_no_leech]},
            {"life": 100},
            5.0,
            any_slot_perks=[(perk_txt, 4.0)],
        )
        self.assertIn("min. 1 slot", diag)

        # "#% increased Attribute Requirements" from /stats matches "20% reduced Attribute Requirements"
        boots_red_req = parse_trade_offer({
            "id": "b_req", "name": "Light Steps", "baseType": "Steel Greaves",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["20% reduced Attribute Requirements"],
        }, "boots", mkt)
        req_perk = "#% increased Attribute Requirements"
        self.assertTrue(offer_matches_perk(boots_red_req, req_perk, -10.0))
        self.assertTrue(offer_matches_perk(boots_red_req, req_perk, 15.0))
        self.assertFalse(offer_matches_perk(boots_red_req, req_perk, -25.0))
        self.assertFalse(offer_matches_perk(boots_red_req, req_perk, 25.0))

    def test_sum_all_slots_perk_solver_and_diagnose(self) -> None:
        from gear_optimizer import diagnose_solver_failure, offer_perk_value

        mkt = _DummyMarket()
        g_low = parse_trade_offer({
            "id": "g_low", "name": "Slow Gloves", "baseType": "Titan Gauntlets",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["+80 to maximum Life", "6% increased Attack Speed"],
        }, "gloves", mkt)
        g_high = parse_trade_offer({
            "id": "g_high", "name": "Fast Gloves", "baseType": "Titan Gauntlets",
            "price": {"amount": 2, "currency": "divine"},
            "explicitMods": ["+80 to maximum Life", "10% increased Attack Speed"],
        }, "gloves", mkt)
        r_spd = parse_trade_offer({
            "id": "r_spd", "name": "Swift Ring", "baseType": "Pearl Ring",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["+70 to maximum Life", "7% increased Attack Speed"],
        }, "ring_1", mkt)
        b_none = parse_trade_offer({
            "id": "b_none", "name": "Plain Boots", "baseType": "Iron Greaves",
            "price": {"amount": 1, "currency": "divine"},
            "explicitMods": ["+60 to maximum Life", "30% increased Movement Speed"],
        }, "boots", mkt)

        as_perk = "#% increased Attack Speed"
        self.assertAlmostEqual(offer_perk_value(g_low, as_perk), 6.0)
        self.assertAlmostEqual(offer_perk_value(g_high, as_perk), 10.0)
        self.assertAlmostEqual(offer_perk_value(r_spd, as_perk), 7.0)
        self.assertAlmostEqual(offer_perk_value(b_none, as_perk), 0.0)

        # Requires >= 15% total Attack Speed across gloves + ring_1 + boots -> must pick g_high (10%) + r_spd (7%) = 17%
        sols = solve_gear_combination(
            {"gloves": [g_low, g_high], "ring_1": [r_spd], "boots": [b_none]},
            {"life": 150},
            5.0,
            mode="cheapest",
            sum_perks=[(as_perk, 15.0)],
        )
        self.assertEqual(len(sols), 1)
        self.assertEqual(sols[0].items["gloves"].item_id, "g_high")

        # When impossible (e.g. requires 25% total, max available is 10+7=17%), diagnose reports shortfall
        diag = diagnose_solver_failure(
            {"gloves": [g_low, g_high], "ring_1": [r_spd], "boots": [b_none]},
            {"life": 150},
            5.0,
            sum_perks=[(as_perk, 25.0)],
        )
        self.assertIn("suma łącznie", diag)
        self.assertIn("maks. 17 / wym. 25", diag)

    def test_non_unique_filter_and_solve_nearest_combination(self) -> None:
        from gear_optimizer import build_slot_search_payload, solve_nearest_combination

        pl_nu = build_slot_search_payload("body", 10.0, non_unique=True)
        self.assertEqual(pl_nu["query"]["filters"]["type_filters"]["filters"]["rarity"], {"option": "nonunique"})
        pl_all = build_slot_search_payload("body", 10.0, non_unique=False)
        self.assertNotIn("rarity", pl_all["query"]["filters"]["type_filters"]["filters"])

        mkt = _DummyMarket()
        belt_s = parse_trade_offer({
            "id": "b1", "name": "Oak Belt", "baseType": "Heavy Belt",
            "price": {"amount": 2, "currency": "divine"},
            "explicitMods": ["+48 to Strength", "+80 to maximum Life", "+30% to Fire Resistance"],
        }, "belt", mkt)
        body_s = parse_trade_offer({
            "id": "c1", "name": "Iron Plate", "baseType": "Full Plate",
            "price": {"amount": 3, "currency": "divine"},
            "extended": {"ar": 1500},
            "explicitMods": ["+90 to maximum Life", "+30% to Cold Resistance"],
        }, "body", mkt)
        nearest, shortfalls = solve_nearest_combination(
            {"belt": [belt_s], "body": [body_s]},
            {"str": 60, "life": 150},
            max_budget_div=10.0,
            defense_pref="armour",
        )
        self.assertIsNotNone(nearest)
        self.assertEqual(nearest.total_div, 5.0)
        self.assertTrue(any("Min Strength" in s and "-12" in s for s in shortfalls))

    def test_adaptive_weights_and_prune_slot_pool(self) -> None:
        from gear_optimizer import compute_adaptive_weights, prune_slot_pool, solve_nearest_combination

        mkt = _DummyMarket()
        items = [
            parse_trade_offer({
                "id": f"id_{i}", "name": f"Plate {i}", "baseType": "Full Plate",
                "price": {"amount": i + 1, "currency": "divine"},
                "extended": {"ar": 500 + i * 200},
                "explicitMods": ["+35% to Fire Resistance", "+80 to maximum Life"],
            }, "body", mkt)
            for i in range(15)
        ]
        # Rare missing stat "str" (0% frequency, deficit 60) vs common satisfied "fire_res" (100% frequency, deficit 0)
        cons = {"str": 60.0, "fire_res": 30.0}
        nearest, _sf = solve_nearest_combination({"body": items}, cons, max_budget_div=20.0)
        weights, top_def = compute_adaptive_weights({"body": items}, cons, nearest)
        self.assertGreater(weights["str"], weights["fire_res"] * 3.0)
        self.assertEqual(top_def[0][0], "str")

        pruned = prune_slot_pool(items, weights, max_keep=6, defense_pref="armour")
        self.assertEqual(len(pruned), 6)
        pruned_ids = {it.item_id for it in pruned}
        self.assertEqual(len(pruned_ids), 6)
        # Must keep cheapest (id_0) and highest armour (id_14)
        self.assertIn("id_0", pruned_ids)
        self.assertIn("id_14", pruned_ids)

    def test_not_exclusion_prefix_and_payload(self) -> None:
        from gear_optimizer import build_slot_search_payload, search_stat_options
        from item_price_checker import StatDatabase

        empty_db = StatDatabase()
        r1 = search_stat_options(empty_db, "not lightning")
        r2 = search_stat_options(empty_db, "!lightning")
        self.assertTrue(any("Lightning Resistance" in disp for _s, disp in r1))
        self.assertTrue(any("Lightning Resistance" in disp for _s, disp in r2))

        pl = build_slot_search_payload(
            "belt", 5.0,
            [("explicit.stat_3299347043", 60), ("!explicit.stat_1671376347", 0)],
        )
        stats_groups = pl["query"]["stats"]
        self.assertEqual(len(stats_groups), 2)
        self.assertEqual(stats_groups[0], {"type": "and", "filters": [{"id": "explicit.stat_3299347043", "value": {"min": 60}}]})
        self.assertEqual(stats_groups[1], {"type": "not", "filters": [{"id": "explicit.stat_1671376347"}]})

    def test_extra_free_sockets_from_equipped_gear(self) -> None:
        mkt = _DummyMarket()
        gloves = parse_trade_offer({
            "id": "g_cold", "name": "Apocalypse Fist", "baseType": "Commander Gauntlets",
            "price": {"amount": 10, "currency": "divine"},
            "sockets": 0,
            "explicitMods": ["+2 to Level of all Melee Skills", "+28 to Strength", "+43% to Cold Resistance"],
        }, "gloves", mkt)
        cons = {"fire_res": 36.0, "cold_res": 58.0}
        # Without extra sockets in equipped body/boots: cannot cap
        sols_0 = solve_gear_combination({"gloves": [gloves]}, cons, 15.0, allow_rune_fill=True, extra_free_sockets=0)
        self.assertEqual(len(sols_0), 0)
        # With 3 free sockets in equipped gear (2x Fire + 1x Cold = +36% F / +18% C): caps 75/75
        sols_3 = solve_gear_combination({"gloves": [gloves]}, cons, 15.0, allow_rune_fill=True, extra_free_sockets=3)
        self.assertEqual(len(sols_3), 1)
        self.assertEqual(sols_3[0].free_sockets, 3)


if __name__ == "__main__":
    unittest.main()
