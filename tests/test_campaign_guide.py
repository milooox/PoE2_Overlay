import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from campaign_guide import CampaignGuide
from client_log_watcher import ClientLogWatcher


class TestCampaignGuide(unittest.TestCase):
    def test_loads_all_acts_from_assets(self) -> None:
        guide = CampaignGuide(os.path.join(ROOT, "assets", "campaign_guide.json"))
        self.assertEqual(guide.available_acts(), ["1", "2", "3", "4", "10", "11"])
        total = sum(len(guide.acts[a]) for a in guide.available_acts())
        self.assertEqual(total, 90)
        self.assertEqual(guide.current_step()["area"], "Clearfell")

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

    def test_client_log_watcher_tails_only_new_entries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_p = os.path.join(td, "Client.txt")
            with open(log_p, "w", encoding="utf-8") as f:
                f.write("2026/12/18 12:00:00 111 [INFO Client 1] : You have entered Clearfell.\n")
            w = ClientLogWatcher(log_p)
            self.assertEqual(w.poll_events(), [])
            with open(log_p, "a", encoding="utf-8") as f:
                f.write("2026/12/18 12:01:00 222 [INFO Client 1] : You have entered The Grelwood.\n")
                f.write("2026/12/18 12:02:00 333 [INFO Client 1] : Player is now level 4\n")
            self.assertEqual(w.poll_events(), [("area", "The Grelwood"), ("level", "4")])


if __name__ == "__main__":
    unittest.main()
