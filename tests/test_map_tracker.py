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


if __name__ == "__main__":
    unittest.main()
