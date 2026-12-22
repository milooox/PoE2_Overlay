import unittest

from map_tracker import (
    MapTracker,
    format_duration,
    format_xp_compact,
    is_hub_area,
    resolve_xp_from_snapshots,
)


class TestMapTracker(unittest.TestCase):
    def test_hub_area_detection(self):
        self.assertTrue(is_hub_area("Felled Hideout"))
        self.assertTrue(is_hub_area("Kingsmarch"))
        self.assertTrue(is_hub_area("Clearfell Encampment"))
        self.assertTrue(is_hub_area("Ziggurat Encampment"))
        self.assertTrue(is_hub_area("The Hideaway"))
        self.assertTrue(is_hub_area("All That Remains"))
        self.assertTrue(is_hub_area("Monastery of the Keepers"))
        self.assertTrue(is_hub_area("Vaal Ruins"))
        self.assertTrue(is_hub_area("Sanctuary"))
        self.assertFalse(is_hub_area("Steaming Springs"))
        self.assertFalse(is_hub_area("Sandspit"))

    def test_tracks_map_duration_and_xp_without_deaths(self):
        tr = MapTracker(min_duration_sec=10.0)
        started, finished = tr.on_area_entered("Felled Hideout", now=100.0)
        self.assertIsNone(started)
        self.assertIsNone(finished)

        started, finished = tr.on_area_entered("Steaming Springs", now=110.0)
        self.assertEqual(started, "Steaming Springs")
        self.assertIsNone(finished)
        tr.set_start_xp("Steaming Springs", xp=1_000_000, level=85)

        started2, finished2 = tr.on_area_entered("Felled Hideout", now=295.0)
        self.assertIsNone(started2)
        self.assertIsNotNone(finished2)
        self.assertEqual(finished2["area"], "Steaming Springs")
        self.assertAlmostEqual(finished2["duration_sec"], 185.0)

        res = tr.finalize_run(finished2, end_xp=1_925_000, end_level=85)
        self.assertEqual(res.duration_str, "03:05")
        self.assertEqual(res.xp_gained, 925_000)
        self.assertIn("+925.0k XP", res.xp_str)
        self.assertEqual(len(tr.history), 1)

    def test_ignores_short_accidental_entries_and_formats(self):
        tr = MapTracker(min_duration_sec=10.0)
        tr.on_area_entered("Sandspit", now=10.0)
        _, finished = tr.on_area_entered("Felled Hideout", now=14.0)
        self.assertIsNone(finished)
        self.assertEqual(format_duration(3665), "1:01:05")
        self.assertEqual(format_xp_compact(2_450_000), "2.45M")

    def test_resumes_same_map_after_quick_hideout_trade_without_counting_hideout_time(self):
        tr = MapTracker(min_duration_sec=10.0, resume_window_sec=90.0)
        started, _ = tr.on_area_entered("Steaming Springs", now=100.0)
        self.assertEqual(started, "Steaming Springs")
        run_id = tr.active_run_id
        tr.set_start_xp("Steaming Springs", xp=10_000_000, level=90, run_id=run_id)

        # Wypad na trade po 50s (t=150) na 25s do Hideoutu
        _, fin_partial = tr.on_area_entered("Felled Hideout", now=150.0)
        self.assertIsNotNone(fin_partial)
        self.assertAlmostEqual(fin_partial["duration_sec"], 50.0)
        tr.finalize_run(fin_partial, end_xp=10_300_000, end_level=90)

        # Powrót portalem na tę samą mapę w t=175 (25s w Hideoucie NIE wlicza się do mapy)
        started_re, fin_re = tr.on_area_entered("Steaming Springs", now=175.0)
        self.assertIsNone(started_re)  # Mamy już pierwotne start_xp=10M
        self.assertIsNone(fin_re)
        self.assertEqual(tr.active_run_id, run_id)

        # Koniec mapy w t=295 (kolejne 120s na mapie -> łącznie 50 + 120 = 170s)
        _, fin_final = tr.on_area_entered("Felled Hideout", now=295.0)
        self.assertIsNotNone(fin_final)
        self.assertTrue(fin_final["resumed"])
        self.assertAlmostEqual(fin_final["duration_sec"], 170.0)
        self.assertEqual(fin_final["start_xp"], 10_000_000)

        res_final = tr.finalize_run(fin_final, end_xp=11_200_000, end_level=90)
        self.assertEqual(res_final.xp_gained, 1_200_000)
        # Historia nie powinna mieć duplikatu dla tego samego run_id
        self.assertEqual(len(tr.history), 1)
        self.assertAlmostEqual(tr.history[0].duration_sec, 170.0)

    def test_starts_new_run_after_resume_window_expires_and_guards_stale_run_id(self):
        tr = MapTracker(min_duration_sec=10.0, resume_window_sec=60.0)
        tr.on_area_entered("Rustbowl", now=10.0)
        old_id = tr.active_run_id
        _, fin1 = tr.on_area_entered("Felled Hideout", now=50.0)
        tr.finalize_run(fin1)

        # Po 95s (>60s) wchodzimy ponownie na Rustbowl -> nowy run
        started2, _ = tr.on_area_entered("Rustbowl", now=145.0)
        self.assertEqual(started2, "Rustbowl")
        self.assertNotEqual(tr.active_run_id, old_id)

        # Spóźniony zapis XP ze starego wątku nie może nadpisać nowej mapy
        tr.set_start_xp("Rustbowl", xp=500, level=10, run_id=old_id)
        self.assertIsNone(tr.start_xp)

    def test_negative_xp_on_death_and_alt_character_auto_detection(self):
        tr = MapTracker(min_duration_sec=10.0)
        tr.on_area_entered("Sandspit", now=0.0)
        start_chars = [
            {"name": "MainWitch", "level": 94, "experience": 50_000_000},
            {"name": "AltMonk", "level": 82, "experience": 12_000_000},
        ]
        tr.set_start_snapshot("Sandspit", start_chars, preferred_char="MainWitch", run_id=tr.active_run_id)
        _, fin = tr.on_area_entered("Felled Hideout", now=120.0)

        # Gracz grał na AltMonk mimo ustawionego MainWitch w configu
        end_chars_alt = [
            {"name": "MainWitch", "level": 94, "experience": 50_000_000},
            {"name": "AltMonk", "level": 82, "experience": 12_850_000},
        ]
        s_xp, e_xp, e_lvl, ch_name = resolve_xp_from_snapshots(fin, end_chars_alt, preferred_char="MainWitch")
        self.assertEqual((s_xp, e_xp, e_lvl, ch_name), (12_000_000, 12_850_000, 82, "AltMonk"))

        # Zgon na wysokim poziomie (utrata XP)
        res_death = tr.finalize_run(dict(fin, start_xp=50_000_000), end_xp=48_500_000, end_level=94)
        self.assertEqual(res_death.xp_gained, -1_500_000)
        self.assertEqual(res_death.xp_str, "-1.50M XP (zgon)")

    def test_active_status_session_stats_and_reset(self):
        tr = MapTracker(min_duration_sec=10.0, resume_window_sec=60.0)
        self.assertEqual(tr.get_active_status(now=0.0)["state"], "idle")

        tr.on_area_entered("Steaming Springs", now=100.0)
        st_act = tr.get_active_status(now=142.0)
        self.assertEqual(st_act["state"], "active")
        self.assertEqual(st_act["area"], "Steaming Springs")
        self.assertAlmostEqual(st_act["elapsed_sec"], 42.0)

        _, fin1 = tr.on_area_entered("Felled Hideout", now=200.0)
        st_p = tr.get_active_status(now=220.0)
        self.assertEqual(st_p["state"], "paused")
        self.assertAlmostEqual(st_p["elapsed_sec"], 100.0)
        self.assertAlmostEqual(st_p["resume_left_sec"], 40.0)
        tr.finalize_run(fin1, end_xp=1_000_000, end_level=90)
        self.assertEqual(tr.get_active_status(now=270.0)["state"], "idle")

        stats = tr.get_session_stats()
        self.assertEqual(stats["maps_count"], 1)
        self.assertAlmostEqual(stats["avg_sec"], 100.0)
        self.assertIsNone(stats["total_xp"])

        tr.on_area_entered("Rustbowl", now=300.0)
        _, fin2 = tr.on_area_entered("Felled Hideout", now=500.0)
        tr.finalize_run(dict(fin2, start_xp=2_000_000), end_xp=3_500_000, end_level=90)
        stats2 = tr.get_session_stats()
        self.assertEqual(stats2["maps_count"], 2)
        self.assertAlmostEqual(stats2["avg_sec"], 150.0)
        self.assertEqual(stats2["total_xp"], 1_500_000)
        self.assertIsNotNone(stats2["avg_xp_per_hour"])

        tr.reset_session()
        self.assertEqual(tr.get_session_stats()["maps_count"], 0)

    def test_load_session_events_replays_history_and_clears_stale_active(self):
        tr = MapTracker(min_duration_sec=10.0, resume_window_sec=90.0)
        events = [
            (1000.0, "Felled Hideout"),
            (1100.0, "Mausoleum"),
            (1300.0, "Felled Hideout"),
            (1400.0, "Monastery of the Keepers"),
            (1500.0, "Felled Hideout"),
            (1600.0, "Overgrown"),
            (1840.0, "Felled Hideout"),
            (1900.0, "Plantation"),
        ]
        # Ostatnia mapa weszła dopiero co (now=1960) -> zostaje aktywna
        loaded = tr.load_session_events(events, now=1960.0, max_active_age_sec=7200.0)
        self.assertEqual(loaded, 2)
        self.assertEqual([r.area for r in tr.history], ["Overgrown", "Mausoleum"])
        self.assertEqual(tr.get_active_status(now=1960.0)["state"], "active")
        self.assertEqual(tr.get_active_status(now=1960.0)["area"], "Plantation")

        # Stara niedokończona mapa (> max_active_age_sec) zostaje wyczyszczona
        tr2 = MapTracker(min_duration_sec=10.0, resume_window_sec=90.0)
        tr2.load_session_events(events, now=20000.0, max_active_age_sec=7200.0)
        self.assertEqual(tr2.get_active_status(now=20000.0)["state"], "idle")

    def test_underground_sub_area_stays_in_same_map_run(self):
        tr = MapTracker(min_duration_sec=10.0, resume_window_sec=90.0)
        started, fin = tr.on_area_entered("Port", now=100.0)
        self.assertEqual(started, "Port")
        self.assertIsNone(fin)
        tr.set_start_xp("Port", xp=1_000_000, level=90, run_id=tr.active_run_id)

        # Zejście do podziemi / areny bossa -> nie zamyka mapy Port
        s_sub, f_sub = tr.on_area_entered("Loathsome Mire", now=160.0)
        self.assertIsNone(s_sub)
        self.assertIsNone(f_sub)
        st_sub = tr.get_active_status(now=200.0)
        self.assertEqual(st_sub["area"], "Port")
        self.assertEqual(st_sub["sub_area"], "Loathsome Mire")
        self.assertEqual(st_sub["display_area"], "Port (Loathsome Mire)")

        # Powrót na górę -> czyści podstrefę, ten sam run
        s_up, f_up = tr.on_area_entered("Port", now=220.0)
        self.assertIsNone(s_up)
        self.assertIsNone(f_up)
        st_up = tr.get_active_status(now=230.0)
        self.assertIsNone(st_up["sub_area"])
        self.assertEqual(st_up["display_area"], "Port")

        # Wyjście do Hideoutu -> 1 wspólny wynik Port (200s)
        _, fin_final = tr.on_area_entered("Felled Hideout", now=300.0)
        self.assertIsNotNone(fin_final)
        self.assertEqual(fin_final["area"], "Port")
        self.assertAlmostEqual(fin_final["duration_sec"], 200.0)
        res = tr.finalize_run(fin_final, end_xp=2_200_000, end_level=90)
        self.assertEqual(res.xp_gained, 1_200_000)
        self.assertEqual(len(tr.history), 1)

    def test_underground_hideout_resume_and_direct_exit(self):
        # Wypad do Hideoutu z podziemi i powrót do tych samych podziemi
        tr = MapTracker(min_duration_sec=10.0, resume_window_sec=90.0)
        tr.on_area_entered("Port", now=100.0)
        run_id = tr.active_run_id
        tr.set_start_xp("Port", xp=1_000_000, level=90, run_id=run_id)
        tr.on_area_entered("Loathsome Mire", now=150.0)
        _, fin_p = tr.on_area_entered("Felled Hideout", now=200.0)  # 100s na mapie
        tr.finalize_run(fin_p)

        s_re, f_re = tr.on_area_entered("Loathsome Mire", now=230.0)  # 30s przerwy w HO
        self.assertIsNone(s_re)
        self.assertIsNone(f_re)
        self.assertEqual(tr.active_run_id, run_id)
        self.assertEqual(tr.get_active_status(now=235.0)["display_area"], "Port (Loathsome Mire)")

        # Wyjście bezpośrednio z podziemi do Hideoutu po kolejnych 50s -> 150s łącznie
        _, fin_end = tr.on_area_entered("Felled Hideout", now=280.0)
        self.assertIsNotNone(fin_end)
        self.assertEqual(fin_end["area"], "Port")
        self.assertTrue(fin_end["resumed"])
        self.assertAlmostEqual(fin_end["duration_sec"], 150.0)
        tr.finalize_run(fin_end)
        self.assertEqual(len(tr.history), 1)


if __name__ == "__main__":
    unittest.main()
