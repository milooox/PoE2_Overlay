import os
import shutil
import sys


AVAILABLE_FILTERS = [
    (
        "momomo_casino.filter",
        "🎰 Momomo Casino (Standard)",
        "Zrównoważony filtr do mapowania — podkreśla currency, dropy i uniki z efektami kasynowymi.",
    ),
    (
        "uber_casino.filter",
        "💎 Uber Casino (Restrykcyjny)",
        "Mocniej ukrywa słabsze bazy pod szybki endgame, zostawia wartościowe dropy + jackpot audio.",
    ),
]


class FiltersManager:
    """Zarządzanie instalacją filtrów i dźwięków PoE 2."""

    def __init__(self, app_dir: str) -> None:
        self.app_dir = app_dir

    def source_dir(self) -> str:
        base = getattr(sys, "_MEIPASS", self.app_dir)
        p = os.path.join(base, "filters")
        if os.path.isdir(p):
            return p
        return os.path.join(self.app_dir, "filters")

    @staticmethod
    def default_poe2_dir() -> str:
        return os.path.join(os.path.expanduser("~"), "Documents", "My Games", "Path of Exile 2")

    def install_pack(self, filter_name: str, dst_dir: str) -> tuple[bool, str]:
        safe_name = os.path.basename(filter_name)
        src_dir = self.source_dir()
        src_filter = os.path.join(src_dir, safe_name)
        if not os.path.exists(src_filter):
            return False, f"Błąd: brak pliku {safe_name} w paczce."
        os.makedirs(dst_dir, exist_ok=True)
        shutil.copy2(src_filter, os.path.join(dst_dir, safe_name))
        mp3_count = 0
        for fname in os.listdir(src_dir):
            if fname.lower().endswith(".mp3"):
                shutil.copy2(os.path.join(src_dir, fname), os.path.join(dst_dir, fname))
                mp3_count += 1
        return True, f"Zainstalowano {safe_name} + {mp3_count} dźwięków w folderze PoE 2!"
