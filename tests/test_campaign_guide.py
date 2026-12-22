import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from campaign_guide import CampaignGuide
from client_log_watcher import ClientLogWatcher, parse_log_timestamp
from quest_ocr_tracker import QuestOcrTracker


class TestCampaignGuide(unittest.TestCase):
    def test_loads_all_acts_from_assets(self) -> None:
        guide = CampaignGuide(os.path.join(ROOT, "assets", "campaign_guide.json"))
        self.assertEqual(guide.available_acts(), ["1", "2", "3", "4", "10", "11"])
        total = sum(len(guide.acts[a]) for a in guide.available_acts())
        self.assertEqual(total, 90)
        self.assertEqual(guide.current_step()["area"], "Clearfell")

    def test_subtasks_and_npc_dialogue_auto_check(self) -> None:
        guide = CampaignGuide(os.path.join(ROOT, "assets", "campaign_guide.json"))
        st = guide.current_step()
        subs = guide.subtasks_for_step(st)
        self.assertGreaterEqual(len(subs), 5)
        self.assertEqual(subs[0], "Enter town")
        self.assertEqual(subs[1], "Speak to Renly")

        checked = guide.on_npc_dialogue("Renly")
        self.assertTrue(any("Renly" in c for c in checked))
        self.assertTrue(guide.is_subtask_done(st, 1))

    def test_quest_ocr_tracker_checks_disappeared_goal(self) -> None:
        guide = CampaignGuide(os.path.join(ROOT, "assets", "campaign_guide.json"))
        st = guide.current_step()
        tracker = QuestOcrTracker()
        # Najpierw cel jest widoczny w Quest Trackerze
        self.assertEqual(tracker.process_ocr_lines(["Defeat Beira of the Rotten Pack"], guide), [])
        self.assertFalse(guide.is_subtask_done(st, 3))
        # Następnie cel znika po pokonaniu bossa -> automatycznie odhaczony
        checked = tracker.process_ocr_lines(["Travel to The Grelwood"], guide)
        self.assertIn("Defeat Beira", checked)
        self.assertTrue(guide.is_subtask_done(st, 3))

    def test_area_entered_advances_to_matching_step_and_act(self) -> None:
        guide = CampaignGuide(os.path.join(ROOT, "assets", "campaign_guide.json"))
        st = guide.on_area_entered("The Red Vale")
        self.assertIsNotNone(st)
        self.assertEqual(guide.act_id, "1")
        self.assertEqual(st["area"], "The Red Vale")

        st2 = guide.on_area_entered("Vastiri Outskirts")
        self.assertIsNotNone(st2)
        self.assertEqual(guide.act_id, "2")
        self.assertEqual(st2["area"], "Vastiri Outskirts")

    def test_client_log_watcher_tails_only_new_entries_and_npc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_p = os.path.join(td, "Client.txt")
            with open(log_p, "w", encoding="utf-8") as f:
                f.write("2026/12/18 12:00:00 111 [INFO Client 1] : You have entered Clearfell.\n")
            w = ClientLogWatcher(log_p)
            self.assertEqual(w.poll_events(), [])
            with open(log_p, "a", encoding="utf-8") as f:
                f.write("2026/12/18 12:01:00 222 [INFO Client 1] : You have entered The Grelwood.\n")
                f.write("2026/12/18 12:01:30 225 [INFO Client 1] Renly: Good luck out there.\n")
                f.write("2026/12/18 12:01:40 226 [INFO Client 1] $TradeGuy: WTS Belt 10d\n")
                f.write("2026/12/18 12:02:00 333 [INFO Client 1] : Player is now level 4\n")
            self.assertEqual(
                w.poll_events(),
                [("area", "The Grelwood"), ("npc", "Renly"), ("level", "4")],
            )

    def test_client_log_watcher_parses_poe2_loading_screen_and_session_areas(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_p = os.path.join(td, "Client.txt")
            old_line = (
                "2026/12/21 20:00:00 100 [INFO Client 1] [LOADING SCREEN] (OldMap) Duration = 1.2 seconds\n"
                "2026/12/22 07:28:21 ***** LOG FILE OPENING *****\n"
                "2026/12/22 07:29:13 200 [INFO Client 2] [LOADING SCREEN] (Felled Hideout) Duration = 2.2 seconds\n"
                "2026/12/22 07:34:03 201 [INFO Client 2] [SCENE] Set Source [Atlas]\n"
                "2026/12/22 07:34:05 202 [INFO Client 2] [LOADING SCREEN] (Mausoleum) Duration = 1.4 seconds\n"
            )
            with open(log_p, "w", encoding="utf-8") as f:
                f.write(old_line)
            w = ClientLogWatcher(log_p)
            self.assertIsNone(w.parse_line("2026/12/22 07:34:03 201 [INFO Client 2] [SCENE] Set Source [Atlas]"))
            self.assertEqual(
                w.parse_line("2026/12/22 08:43:27 999 [INFO Client 2] [LOADING SCREEN] (Overgrown) Duration = 1.35225 seconds"),
                ("area", "Overgrown"),
            )
            now_ts = parse_log_timestamp("2026/12/22 09:00:00")
            areas = w.read_current_session_areas(now=now_ts)
            self.assertEqual([a for _ts, a in areas], ["Felled Hideout", "Mausoleum"])

            with open(log_p, "a", encoding="utf-8") as f:
                f.write("2026/12/22 08:43:27 999 [INFO Client 2] [LOADING SCREEN] (Overgrown) Duration = 1.35225 seconds\n")
                f.write("2026/12/22 08:43:28 999 [INFO Client 2] [SCENE] Set Source [Atlas]\n")
            self.assertEqual(w.poll_events(), [("area", "Overgrown")])


if __name__ == "__main__":
    unittest.main()
