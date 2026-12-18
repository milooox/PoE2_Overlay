import base64
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import zipfile
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageGrab, ImageTk
import numpy as np

from campaign_guide import ACT_LABELS, CampaignGuide
from client_log_watcher import ClientLogWatcher, find_default_client_txt
from filters_manager import AVAILABLE_FILTERS, FiltersManager
from market_prices import EXPEDITION_RUNE_TIERS, MarketDatabase
from mouse_helper import MouseScrollClicker, focus_poe2_window, is_poe2_foreground
from quest_ocr_tracker import QuestOcrTracker
from rune_scanner import RuneScanner
from settings_window import ChangelogWindow, ItemPriceWindow, SettingsWindow, StashScannerWindow
from stash_scanner import (
    INV_COLS,
    INV_ROWS,
    TAB_LABELS_PL,
    classify_stash_tab,
    compute_inventory_dump_points,
    default_inv_bbox,
    default_stash_bbox,
    detect_occupied_points,
    extract_waystone_tier,
    parse_stash_clipboard,
    slot_row_col,
)
from item_price_checker import StatDatabase, build_trade_query, parse_poe2_clipboard
from ui_theme import THEME, MODULE_DEFS, enable_dark_titlebar, make_glass_card_image
import updater

APP_VERSION = "1.0.10"
DEFAULT_GITHUB_REPO = "milooox/PoE2_Overlay"

RELEASE_NOTES_V105 = [
    ("📦 Zakładka Stash & Zrzut Ekwipunku (v1.0.10)", [
        "Nowa główna zakładka 📦 Stash łącząca Skaner Stasha (F7) oraz Zrzut Ekwipunku → Stash (domyślnie F6).",
        "Interaktywna siatka 12×5 slotów z możliwością wykluczania wybranych pól (np. Scrolle, Pierścień) oraz zaznaczaniem obszaru EQ.",
        "Automatyczne ponowienie wyceny z wymaganiami -10%, gdy PoE Trade zwróci 0 ofert.",
        "Ulepszone wykrywanie ciemnych przedmiotów oraz przygaszonych cyfr stacków na zakładkach Esencji i Run.",
        "Inteligentna obsługa limitów 429 (zatrzymanie zapytań w trakcie skanu i zachowanie kolejki retry).",
    ]),
    ("💎 Ekspedycja, Alloye i szybkość skanowania", [
        "Naprawiono wycenę Alloyów (Swift, Expansive, Mystic, Prismatic, Cyclonic, Runic) oraz Soul Cores z poe.ninja.",
        "Przyspieszono skanowanie run (prekomputacja wzorców + rozgrzewanie OCR w tle).",
        "Dodano mały loader '⏳ Skanowanie...' na nakładce Ekspedycji podczas pracy skanera.",
    ]),
    ("🌐 Połączenie z PoE Trade (Steam)", [
        "Naprawiono błąd 'Python.Runtime.Loader.Initialize' (odblokowanie DLL + automatyczny fallback na Microsoft Edge).",
    ]),
    ("🔧 Poprawki stabilności (Myszka PoE 2)", [
        "Usunięto globalny hook rolki myszy (WH_MOUSE_LL) — auto-kliker działa bezpiecznie pod trzymaniem scrolla (MMB).",
        "Zarządzanie aktywnymi modułami w Ustawieniach (⚙️) oraz podświetlany przycisk aktualizacji.",
    ]),
]

FRENZY_TEMPLATE_B64 = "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"
BUILTIN_RUNE_B64 = {"Opulent": "iVBORw0KGgoAAAANSUhEUgAAACIAAAAiCAIAAAC1JZyVAAALXklEQVR4nC1XW4xV13le17323mef+2XmDHMDhhkYBtsMGAgG49jGDi4xhigmkR3bSf0UKVUURVFbNQ+2qtStVKmVWlXqUxPFiaIkipS6tSPHF8yQMTDAEHMxBmPPmfvtnDPn7Ou6Vgf3e1gP6+H/17/0fd/6FtzeP5zymAGCYEtwtLRSD0OfMVbtKqc8GyIOoG7UWxt1HwGay+UBMDwOmQXK5VIYR63Az2VcyhiXKk7kbG0xn8+zFKEUWwRtNJr15kZXtUrCMMIYKxUlSTOITRQmiGDf93kunc0yiBQXERABIwpTFidtbCRDIE2tVn1RIpDwMI4kgq5reVHLh0D4QUMjFxqLYRsAbYwyxpBmK643W9jEhFKWyqRzqWw6A6DOeY6QvgaBzUilmBJCR1wz1wY6VjyyiEpRutJoHtz/4ED/FgLwuXfPpIDM2KrQXUGUcS7BPRhjtNZESt5dLRVzjpRSIwwQxBC4tq0kb9RXAYpQ2k0zJ+ult43tymRT5yfezDopEytlkADOqWee8jKFyTNnKeQ5B8aS+fUVL1fy3LSREgIDjYZGoeHR/kzekpBTF7uujaBK4qbUgTECY5hx0i6xiVL5jDs2NrZ/fBf1lwY9M1TO2EZ+7cTTW7b2aRAsr97t68l6DillMj2Fim75oO0TYAgCCEMANEFIE4ohgMboMPJlkkgeQE0hQQjrjOPkHQvwuJR1StlUuZDu78qXsqnV9WR4ePjhI18Ow/D6ny8115fydnpkdGTX+IH/+cMf085qKIQAEkOAgIHAIIsiJTnnMVDas5gKQ0trG5hSMXfsiS/3lXMFB5Wz2IaRZRJqjGV7irAI0YNHnxzasau1EU2fO19005adSpfKjx07uvdLu3ObssTVFsOYQIoxNADpSMWthECitRRJkE0xG8N82n5w3/0vvXC6kmU5pj1LFj2Kdayl3IjU/Jq/99DhLx05QuyUEErzZPvQ5v2HD7dENH3t4pGH9/ZtKmGoIFKMEMkTjCFRbbC23MhXvXzBc22EDIwazfseGDnxzFeMCl3Cs3nbs9MKm1ZjWUCIvfKJ019/5PEjE5Pnq1vvb7QaPAk2bxs8dOKrR6Lgh999kQht4UzGcuo+V5Jnc2mKMdlohZ7jpZgFZUdAaYarvRUoY7+13lXKEIa6SuX52VpkgvsGekcfOLBj1/0Ewdf+/lU/Tp57eUsxnylm3A/f/+N6Eu47cGCot7owM5/EQklKCUmlnDgRxiiywdtpFyMNUhjmCMxSnLGIoxSDGCO21k7Wlm9n89nxgw/1Dg8rYj6/c/va5YtXzp3dd/AhrDmI2psydh7rtatX3v70ztrMohSwd+vws89/Z31l9Xe//+933jtrcExiHbrIRRgRjKMocIgT6lhqoYzOFIoPHjqSd51yuRir5Oa1S+vrjdtXP5m9+3kUJT3Vvq5yd1RtFMrVlZk7zWBJIEy9zHPPfzNdGahvNG9+cqtWqwGoMcZw+9YBLcOBTcVHD+9Lew5FKstgsdo1uP9ALl+Y+/P1uFlvri+tLc6sLt7hEZ9ZbBfK/UePHXezxVyl1wDVWqzxoD599QqkdN9Dj0iAVtfqFy5MXZicimPeaPqW6xEIDSaIUtxV7e7uKllIWyjBDrUYaLfWV5bmNmZrdz+52qrPZ10CEBsZGTny+HGCLd9v1W5MA2AKebdYLj1y9ElhgJPyJiYmpi6eW11atTBpxnHHdagiiR8zBnjYbq0vO5qLqC153S24bimFAHj7t79I6yRni0oltdyWdq56+NEn+/t63v7dr+Zuf9xeb1gEM5ds3/3gnqMnCt3Vf/jxj+dn75RLrlO2Fla1w+hy0sIuITxJirm8MeaNN37vStVdTCsd7tizc+e+cSBF3kVVN+OhcGG9Xhfe4bE9I6M7/vNf/3nxxuW+YkcCWkss48vn3ptrBs8+/+1dY6Pt+hLWAAgFtVFKaQ0gIqirVLQIbSVCGZhzaF+xMFDtNQIKbiDABIBmfX295a8FMtc7bOcrNz6a+uzG5e0D/VFkQH5z4vUpt0CY1VyoffD2H449fSpT3VZbFEHoEiultebSGAMJISSIAisFKWUECgKMgpRSizGGjYwl79gdIX6c9PX0WI59/dIkRWJxvrZl+/hTL30/kPzSu7++euF9z8ErizXI2NDO+5qNYGl+IVESQmjbDACAlBYYIwBAFEWQkHoQLNZXQ57EYSsWYUuqCBOCLWYhpdrMkem8RxwaCZ+rMNRxW0SBkRFSCnLmQjtl/cXJ4ye/dXLzrq3NYCOMeRAknfeGa4GRATxhKRZr3Yh8K+NVeiuVriLGsLSppzlbCyLt2baKg3azXumptoJwz9bBdnP5rd/8lyI42JhP57KhkoOlEiB48tw7UxfPzs3dIRRjbCiFBgKiEIiTgEFhmNOG6pGnnhg/uCdXyXT1dBFgDh0+fOZ/3+DNRddia7ML/YPD4wf3dg/0Ly0tDVbK/t2LgFDLJa1I5PpH9j/6lZvTU2/+5ucrs3ep5RgB40SFscljjG7enluuN9t+EPEkEonPY0VApacLIXTz2vWosQZFDAkOJY+i0LGtYqX79Ddf7BkaDpRUhksTCMWHx0YPPfGkJuStN98gKumvlFQcCSE45wABKSXZurUKoMpa0LagTfmZd99zi26pq6C5+MmrP9lEUdFzOAQ+1Nvu31aq5BZm5srdA7sfP76wUGvW1wzSXdXK5h2jPdtG796ZmZw4u2NgMGwpQjyL4WyekBSWEBFoDCVESEHTrtZ6ZGjL2PadaSv17//xb3wj2jI2pFV8q74yMLpz9949zCKv/O1fj46Off3FFwp9fRGPvLRDsSE2azabhJCTz5764M13wo0gkUQDYiAGsMMvQgzU0jDXbvmx9Jt/+eILg+W++ZuffTR5pTdfsbFzd2EOFzIHH3+C0PQvfvp63KpfvzL54cUPn/nG6ae/dvzzzz599623Lk5N94/c9/SpU6df+lYQxtOT14KFDakUABBCqM29VhjCOOZCAubmX3/9tz/6wd+88nevYgUxYPOrG7XV+OXv/lW+Ur1yYXr+09qukZEtvf1AmOnLV6MgWZpbmZq84uLU7K3Pf/WzX6436i9/73t7HzqkCBXKGIC+aIGMMTxOgIJKk1jh9ZbgggLDGLElwNfmVgYe2G2YNzszf+HMBxlq15da9eXISGrTzLn3p2589Bk1WRcXmCS1jz/9x1f+aW5m/rHjxx4+9lgilZRaayC1gUODZYoRIw6GCGFjZJjCOm1hC0jbIbP1pdf+5bV1v3F+YuKjiUtdXk7FMlEmRh1FFMqFOAiFz23GtFahCBIgxg/sM4Tdul27e2teaYsbKgwkXiGHDYCCMmopEyDbk0YnFgGar7XWTr70XL6v9875pYk/3SAgvxg7gseYWJGGSSup+3WMkGOxlq8II7G0jCKTf7oRK64Btm1XaQsDYsGONwKIKUWpMI6ZRSIeU0qbkWDAQMtLFbo/vj3z8Y0ZpSyIUhsSA0S1NonSCLuMUi3URqwRsWQkjbEcSpKES8gAhMYQfS/cAggIQUwbmBgBLRQLQLCttcaIAELCOFmeb56fuLQ0u4iB3bllYyRAGhENtVYyjEXHTyA1GimIANJaGgCw0UQb0InKEAHYCdJwfPcYxFh3aK2M1gQYo7hlIYgAISBOQoIQkMq2bAMIVyAGRAGAICRAE607NQBREGpoANQISGiA1qCTAME9jgENACIGdrgNTCe9UwSN1rZtC5FgABNhALQhgtSGccSV0YgyRDonMVqrDlUh0KaTizvNOosx0ACgAO5sAdMJnB1o8sXHwBgIkUEQKimTKLEsAiDWWiGEo0RIACDCyHTm11orrY3WHftAEGMsvij1/0AKGG3uKR9qY3RnBoD+Dy4SPY6keEtSAAAAAElFTkSuQmCC", "Power": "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", "Bond": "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", "Time": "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", "Death": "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", "Rebirth": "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"}

# Windows API constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

HOTKEY_MAP = {
    "F8": (0x77, False, False, False),
    "F7": (0x76, False, False, False),
    "F6": (0x75, False, False, False),
    "F9": (0x78, False, False, False),
    "Shift + E": (0x45, True, False, False),
    "Alt + E": (0x45, False, True, False),
    "Ctrl + E": (0x45, False, False, True),
}


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_screen_size() -> tuple[int, int]:
    u32 = ctypes.windll.user32
    return int(u32.GetSystemMetrics(0)), int(u32.GetSystemMetrics(1))


def set_click_through(hwnd: int, enable: bool) -> None:
    u32 = ctypes.windll.user32
    style = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if enable:
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    else:
        style = (style & ~WS_EX_TRANSPARENT) | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
    u32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


class RegionSelector(tk.Toplevel):
    """Pełnoekranowy selektor prostokąta myszką."""

    def __init__(self, master: tk.Misc, title_text: str, on_done):
        super().__init__(master)
        self.on_done = on_done
        sw, sh = get_screen_size()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.35)
        self.configure(bg="black", cursor="crosshair")
        self.geometry(f"{sw}x{sh}+0+0")

        self.canvas = tk.Canvas(self, bg="black", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_text(
            sw // 2,
            60,
            text=f"{title_text}\n(Przeciągnij myszką prostokąt | ESC = anuluj)",
            fill="#2ecc71",
            font=("Segoe UI", 18, "bold"),
            justify="center",
        )

        self.start_x = 0
        self.start_y = 0
        self.rect_id = None

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.focus_force()

    def _on_press(self, event) -> None:
        self.start_x = event.x_root
        self.start_y = event.y_root
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(
            self.start_x, self.start_y, self.start_x, self.start_y,
            outline="#2ecc71", width=3
        )

    def _on_drag(self, event) -> None:
        if self.rect_id:
            self.canvas.coords(self.rect_id, self.start_x, self.start_y, event.x_root, event.y_root)

    def _on_release(self, event) -> None:
        x1, x2 = sorted([int(self.start_x), int(event.x_root)])
        y1, y2 = sorted([int(self.start_y), int(event.y_root)])
        self.destroy()
        if x2 - x1 >= 10 and y2 - y1 >= 10:
            self.on_done((x1, y1, x2, y2))


class PoE2HelperApp:
    def __init__(self) -> None:
        enable_dpi_awareness()
        self.app_dir = get_app_dir()
        self.local_debug = os.path.exists(os.path.join(self.app_dir, ".local_debug"))
        self.config_path = os.path.join(self.app_dir, "config.json")
        self.custom_tpl_path = os.path.join(self.app_dir, "custom_frenzy.png")
        self.runes_dir = os.path.join(self.app_dir, "runes")
        self.trade_session_dir = os.path.join(self.app_dir, "trade_session")
        os.makedirs(self.runes_dir, exist_ok=True)

        self.sw, self.sh = get_screen_size()
        self.ui_scale = self.sh / 1440.0

        self.cfg = self._load_config()
        self.running = False
        self.edit_mode = False
        self.last_log_tick = 0.0
        self.locked_scale = None
        self.templates = self._build_templates()
        self.rune_scanner = RuneScanner(self.runes_dir, threshold=float(self.cfg.get("rune_threshold", 0.62)), builtin_b64=BUILTIN_RUNE_B64)
        self.rune_templates = self.rune_scanner.templates
        self.filters_mgr = FiltersManager(self.app_dir)
        self.mouse_clicker = MouseScrollClicker()
        self.campaign = CampaignGuide(
            self._asset_path("campaign_guide.json"),
            act_id=str(self.cfg.get("camp_act", "1")),
            step_idx=int(self.cfg.get("camp_step", 0)),
            completed=self.cfg.get("camp_completed", []),
        )
        self.log_watcher = ClientLogWatcher(self.cfg.get("client_txt_path") or None)
        self.quest_ocr = QuestOcrTracker()
        self.scanning_quest = False

        # Moduł Ekspedycji & Rynku + Trade Bridge + Item Price Checker
        self.market = MarketDatabase()
        self.stat_db = StatDatabase()
        self.item_hotkey_down = False
        self.stash_hotkey_down = False
        self.inv_hotkey_down = False
        self.dumping_inv = False
        self.scanning_stash = False
        self.updating_app = False
        self._closing_event = threading.Event()
        self._item_price_win = None
        self.ocr_engine = None
        self.ocr_lock = threading.Lock()
        self.scanning_exp = False
        self.exp_auto_scanned_open = False
        self.exp_auto_checking = False
        self.exp_hotkey_down = False
        self.hotkeys_active = True
        self.exp_hide_after_id = None
        self.exp_ov_visible = False
        self.exp_ref_thumb = None
        self.exp_ref_bbox = None
        self.exp_watch_id = None
        self.trade_port = 18765
        self.trade_proc = None
        self.market_cache_path = os.path.join(self.app_dir, "market_cache.json")
        self.trade_cache_path = os.path.join(self.app_dir, "trade_cache.json")
        self.stash_cache_path = os.path.join(self.app_dir, "stash_cache.json")
        self.stash_retry_path = os.path.join(self.app_dir, "stash_retry_queue.json")
        self.trade_cache: dict[str, tuple[float, float, str]] = self._load_trade_cache()
        self.last_stash_scan: tuple[str, list[str]] | None = self._load_stash_cache()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.root = ctk.CTk()
        self.root.title(f"PoE2 Helper v{APP_VERSION}")
        self.root.configure(fg_color=THEME["BG_ROOT"])
        self.root.geometry("860x580")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        self.logs_visible = False
        self._apply_app_icon()
        enable_dark_titlebar(self.root)

        self._build_ui()
        self._build_overlay_window()
        self._build_exp_overlay_window()
        self._build_stash_overlay_window()
        self._build_campaign_overlay()
        self._apply_mouse_settings()
        self.root.after(450, self._poll_client_log)
        self.root.after(3500, self._poll_quest_ocr)

        self._log(f"Start: ekran {self.sw}x{self.sh}, wzorce run={len(self.rune_templates)}")
        # Wczytaj cache poe.ninja lub odśwież co 15 minut (900000 ms)
        self._auto_refresh_market_loop()
        self.root.after(70, self._poll_hotkeys)
        self.root.after(1200, self._maybe_autostart_trade_bridge)
        self.root.after(2000, self._auto_check_update_loop)
        self.root.after(2500, lambda: threading.Thread(target=self._get_ocr, daemon=True).start())
        self.root.after(3000, self._poll_exp_auto_scan)
        if self.cfg.get("last_seen_version") != APP_VERSION:
            self.cfg["last_seen_version"] = APP_VERSION
            self._save_config()
            self.root.after(400, self._show_changelog)

    def _default_config(self) -> dict:
        s = self.ui_scale
        return {
            "scan_bbox": [0, 0, int(900 * s), int(150 * s)],
            "target_x": int(1310 * (self.sw / 2560.0)),
            "target_y": int(1055 * (self.sh / 1440.0)),
            "zoom": 1.8,
            "alpha": 0.92,
            "threshold": 0.62,
            "fps": 18,
            "use_custom_template": False,
            "exp_bbox": [0, 0, int(950 * s), int(1100 * s)],
            "exp_hotkey": "F8",
            "exp_hotkey_spec": None,
            "exp_overlay_sec": 8,
            "exp_pin": False,
            "rune_threshold": 0.62,
            "camp_act": "1",
            "camp_step": 0,
            "camp_completed": [],
            "camp_overlay": False,
            "camp_auto_log": True,
            "camp_quest_ocr": False,
            "quest_bbox": [int(self.sw * 0.76), int(self.sh * 0.14), self.sw - 10, int(self.sh * 0.56)],
            "camp_x": 20,
            "camp_y": 240,
            "client_txt_path": "",
            "inv_bbox": default_inv_bbox(self.sw, self.sh),
            "inv_excluded_slots": [],
            "inv_dump_hotkey": "F6",
            "inv_dump_hotkey_spec": [0x75, False, False, False],
        }

    def _load_config(self) -> dict:
        cfg = self._default_config()
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    cfg.update(json.load(f))
            except Exception:
                pass
        return cfg

    def _save_config(self) -> None:
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, indent=2)
        except Exception as e:
            self._log(f"Błąd zapisu config.json: {e}")

    def _build_templates(self) -> list[tuple[float, np.ndarray, np.ndarray, float]]:
        out = []
        if self.cfg.get("use_custom_template") and os.path.exists(self.custom_tpl_path):
            try:
                im = Image.open(self.custom_tpl_path).convert("RGB")
                arr = np.asarray(im, dtype=np.float32)
                norm = arr - arr.mean()
                denom = float(np.sqrt(np.sum(norm ** 2)))
                out.append((1.0, arr, norm, denom))
                return out
            except Exception:
                pass

        base_img = Image.open(io.BytesIO(base64.b64decode(FRENZY_TEMPLATE_B64))).convert("RGB")
        scales = sorted(set([
            round(self.ui_scale * 0.92, 3),
            round(self.ui_scale, 3),
            round(self.ui_scale * 1.08, 3),
        ]))
        for sc in scales:
            w = max(12, int(round(base_img.width * sc)))
            h = max(10, int(round(base_img.height * sc)))
            resized = base_img.resize((w, h), Image.Resampling.LANCZOS)
            arr = np.asarray(resized, dtype=np.float32)
            norm = arr - arr.mean()
            denom = float(np.sqrt(np.sum(norm ** 2)))
            out.append((sc, arr, norm, denom))
        return out

    def _load_rune_templates(self) -> dict[str, np.ndarray]:
        if hasattr(self, "rune_scanner"):
            self.rune_templates = self.rune_scanner.reload_templates()
            return self.rune_templates
        return RuneScanner(self.runes_dir, builtin_b64=BUILTIN_RUNE_B64).templates

    def _asset_path(self, rel_path: str) -> str:
        base = getattr(sys, "_MEIPASS", self.app_dir)
        p = os.path.join(base, "assets", rel_path)
        if os.path.exists(p):
            return p
        return os.path.join(self.app_dir, "assets", rel_path)

    def _apply_app_icon(self) -> None:
        ico = self._asset_path("app_icon.ico")
        png = self._asset_path("app_icon.png")
        try:
            if os.path.exists(ico):
                self.root.iconbitmap(ico)
            if os.path.exists(png):
                im = Image.open(png).resize((64, 64), Image.Resampling.LANCZOS)
                self._icon_tk = ImageTk.PhotoImage(im)
                self.root.iconphoto(True, self._icon_tk)
        except Exception:
            pass

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        if hasattr(self, "log_box"):
            self.log_box.configure(state="normal")
            self.log_box.insert("end", line + "\n")
            lines = int(self.log_box.index("end-1c").split(".")[0])
            if lines > 220:
                self.log_box.delete("1.0", "50.0")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

    def _apply_glass(self, widget: ctk.CTkFrame, x: int, y: int, w: int, h: int) -> None:
        if not getattr(self, "_bg_pil_860", None):
            return
        glass_pil, avg_hex = make_glass_card_image(self._bg_pil_860, x, y, w, h)
        gimg = ctk.CTkImage(light_image=glass_pil, dark_image=glass_pil, size=(w, h))
        if not hasattr(self, "_glass_refs"):
            self._glass_refs = []
        self._glass_refs.append(gimg)
        widget.configure(fg_color=avg_hex)
        lbl = ctk.CTkLabel(widget, image=gimg, text="")
        lbl.place(x=0, y=0, relwidth=1, relheight=1)
        lbl.lower()

    def _build_ui(self) -> None:
        self._bg_pil_860 = None
        self._glass_refs = []
        bg_path = self._asset_path("bg_theme.png")
        if os.path.exists(bg_path):
            bg_img = Image.open(bg_path)
            self._bg_pil_860 = bg_img.convert("RGB").resize((860, 580), Image.Resampling.LANCZOS)
            self._bg_ctk_img = ctk.CTkImage(light_image=bg_img, dark_image=bg_img, size=(860, 580))
            self.bg_label = ctk.CTkLabel(self.root, image=self._bg_ctk_img, text="")
            self.bg_label.place(x=0, y=0, relwidth=1, relheight=1)
            self.bg_label.lower()

        header = ctk.CTkFrame(
            self.root, fg_color=THEME["BG_CARD"], corner_radius=10,
            border_width=1, border_color=THEME["BORDER_SUBTLE"], width=812, height=48,
        )
        self._apply_glass(header, 24, 18, 812, 48)
        header.place(x=24, y=18)
        header.pack_propagate(False)

        png_path = self._asset_path("app_icon.png")
        if os.path.exists(png_path):
            logo_img = ctk.CTkImage(light_image=Image.open(png_path), dark_image=Image.open(png_path), size=(26, 26))
            ctk.CTkLabel(header, image=logo_img, text="").pack(side="left", padx=(12, 8))

        ctk.CTkLabel(header, text="PoE2 Helper", font=("Segoe UI", 15, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(side="left")

        right_hdr = ctk.CTkFrame(header, fg_color="transparent")
        right_hdr.pack(side="right", padx=(0, 10))
        self.btn_update_hdr = ctk.CTkButton(
            right_hdr, text="🔄 Aktualizuj", width=118, height=26, corner_radius=7,
            fg_color=THEME["TIER_S"], hover_color="#F0C65A", text_color="#0C0F11",
            font=("Segoe UI", 10, "bold"), command=lambda: self._check_update_async(silent=False),
        )
        self.lbl_hdr_status = ctk.CTkLabel(right_hdr, text="●", font=("Segoe UI", 13), text_color=THEME["TIER_A"])
        self.lbl_hdr_status.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            right_hdr, text="⚙️", width=32, height=28, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 13), command=self._open_settings,
        ).pack(side="left")

        self.nav_var = tk.StringVar(value="🎯 Frenzy")
        self.nav_tabs = ctk.CTkSegmentedButton(
            header,
            values=["🎯 Frenzy", "🧭 Ekspedycja", "📦 Stash", "🎛️ Filtry", "🗺️ Kampania"],
            variable=self.nav_var,
            fg_color=THEME["BG_INNER"],
            selected_color=THEME["BTN_SECONDARY"],
            selected_hover_color=THEME["BG_HOVER"],
            unselected_color=THEME["BG_CARD"],
            unselected_hover_color=THEME["BG_INNER"],
            text_color=THEME["TEXT_MAIN"],
            font=("Segoe UI", 11, "bold"),
            height=30,
            command=self._on_nav_tab,
        )
        self.nav_tabs.pack(side="right", padx=(0, 12))

        self._tab_widgets: dict[str, list[tuple[tk.Widget, dict]]] = {
            "frenzy": [], "exp": [], "stash": [], "filters": [], "camp": [],
        }

        self._build_frenzy_tab()
        self._build_expedition_tab()
        self._build_stash_tab()
        self._build_filters_tab()
        self._build_campaign_tab()

        footer = ctk.CTkFrame(
            self.root, fg_color=THEME["BG_CARD"], corner_radius=8,
            border_width=1, border_color=THEME["BORDER_SUBTLE"], width=812, height=28,
        )
        self._apply_glass(footer, 24, 534, 812, 28)
        footer.place(x=24, y=534)
        footer.pack_propagate(False)
        self.lbl_footer_keys = ctk.CTkLabel(
            footer, text=self._footer_keys_text(),
            font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"],
        )
        self.lbl_footer_keys.pack(side="left", padx=(12, 0))

        self.btn_logs_toggle = ctk.CTkButton(
            footer, text="📜 Logi ▾", width=72, height=22, corner_radius=6,
            fg_color="transparent", hover_color=THEME["BG_INNER"], border_width=0,
            text_color=THEME["TEXT_MUTED"], font=("Segoe UI", 10), command=self._toggle_logs_drawer,
        )
        self.btn_logs_toggle.pack(side="right", padx=(0, 8))
        ctk.CTkLabel(
            footer, text=f"v{APP_VERSION}", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"]
        ).pack(side="right", padx=(0, 10))

        self.log_drawer = ctk.CTkFrame(self.root, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"])
        lbar = ctk.CTkFrame(self.log_drawer, fg_color="transparent")
        lbar.pack(fill="x", padx=10, pady=(6, 4))
        ctk.CTkLabel(lbar, text="📄 Konsola sesji (tylko w pamięci)", font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(side="left")
        ctk.CTkButton(
            lbar, text="📋 Kopiuj", width=75, height=22, corner_radius=6,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], font=("Segoe UI", 10), command=self._copy_logs
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            lbar, text="🗑 Wyczyść", width=80, height=22, corner_radius=6,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], font=("Segoe UI", 10), command=self._clear_logs
        ).pack(side="right")
        self.log_box = ctk.CTkTextbox(
            self.log_drawer, height=100, fg_color=THEME["BG_ROOT"], text_color="#a3e4d7",
            font=("Consolas", 10), corner_radius=8, border_width=1, border_color=THEME["BORDER_SUBTLE"], state="disabled"
        )
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self._current_tab = "frenzy"
        self._apply_enabled_modules()

    def _is_module_enabled(self, key: str) -> bool:
        mods = self.cfg.get("enabled_modules")
        if not isinstance(mods, dict):
            return True
        return bool(mods.get(key, True))

    def _apply_enabled_modules(self) -> None:
        enabled = [(k, lbl) for k, lbl, _desc in MODULE_DEFS if self._is_module_enabled(k)]
        if hasattr(self, "nav_tabs"):
            vals = [lbl for _k, lbl in enabled] or ["Brak modułów"]
            self.nav_tabs.configure(values=vals)
        if not enabled:
            self._switch_tab("")
        elif not self._is_module_enabled(getattr(self, "_current_tab", "frenzy")):
            self._switch_tab(enabled[0][0])
        else:
            self._switch_tab(self._current_tab)

        if not self._is_module_enabled("frenzy"):
            if getattr(self, "running", False):
                self._toggle_running()
            self.mouse_clicker.configure(hold_mmb_enabled=False)
        else:
            self._apply_mouse_settings()

        if not self._is_module_enabled("exp") and hasattr(self, "exp_ov"):
            self._hide_exp_overlay()
        if not self._is_module_enabled("camp") and hasattr(self, "camp_ov"):
            self._hide_campaign_overlay()

    def _open_settings(self) -> None:
        SettingsWindow(self, APP_VERSION)

    def _on_nav_tab(self, val: str) -> None:
        mapping = {lbl: k for k, lbl, _d in MODULE_DEFS}
        if val in mapping:
            self._switch_tab(mapping[val])

    def _switch_tab(self, which: str) -> None:
        self._current_tab = which
        for _k, items in self._tab_widgets.items():
            for w, _kw in items:
                w.place_forget()
        for w, kw in self._tab_widgets.get(which, []):
            w.place(**kw)
        nav_map = {k: lbl for k, lbl, _d in MODULE_DEFS}
        if which in nav_map:
            self.nav_var.set(nav_map[which])

    def _toggle_logs_drawer(self) -> None:
        self.logs_visible = not self.logs_visible
        if self.logs_visible:
            self.log_drawer.place(x=24, y=572, width=812, height=126)
            self.btn_logs_toggle.configure(text="📜 Logi ▴")
            self.root.geometry("860x710")
        else:
            self.log_drawer.place_forget()
            self.btn_logs_toggle.configure(text="📜 Logi ▾")
            self.root.geometry("860x580")

    def _clear_logs(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _make_card(self, parent, title: str = "") -> ctk.CTkFrame:
        card = ctk.CTkFrame(parent, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"])
        if title:
            ctk.CTkLabel(card, text=title, font=("Segoe UI", 13, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(anchor="w", padx=14, pady=(10, 6))
        return card

    # ==================== ZAKŁADKA 1: FRENZY ====================
    def _build_frenzy_tab(self) -> None:
        self.var_bbox = [tk.IntVar(value=v) for v in self.cfg["scan_bbox"]]
        self.var_thresh = tk.DoubleVar(value=self.cfg["threshold"])
        self.var_tx = tk.IntVar(value=self.cfg["target_x"])
        self.var_ty = tk.IntVar(value=self.cfg["target_y"])
        self.var_alpha = tk.DoubleVar(value=self.cfg["alpha"])
        self.var_zoom = tk.DoubleVar(value=self.cfg["zoom"])
        self.var_fps = tk.IntVar(value=self.cfg["fps"])

        self.btn_toggle = ctk.CTkButton(
            self.root, text="▶  Uruchom nakładkę", width=630, height=44, corner_radius=10,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"], border_width=0,
            font=("Segoe UI", 14, "bold"), command=self._toggle_running,
        )
        self.btn_edit = ctk.CTkButton(
            self.root, text="✥  Przesuń okienko", width=170, height=44, corner_radius=10,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], border_width=1, border_color=THEME["BORDER_SUBTLE"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 12, "bold"), command=self._toggle_edit_mode,
        )

        f_disp = self._make_card(self.root, "🖥 Wygląd nakładki")
        f_disp.configure(width=400, height=248)
        self._apply_glass(f_disp, 24, 134, 400, 248)
        f_disp.pack_propagate(False)

        s1 = ctk.CTkFrame(f_disp, fg_color="transparent")
        s1.pack(fill="x", padx=14, pady=(2, 6))
        self._add_slider(s1, "Przezroczystość", self.var_alpha, 0.20, 1.00, 0.02, compact=True, fmt=lambda v: f"{int(round(v*100))}%")

        s2 = ctk.CTkFrame(f_disp, fg_color="transparent")
        s2.pack(fill="x", padx=14, pady=(2, 10))
        self._add_slider(s2, "Powiększenie (Zoom)", self.var_zoom, 1.0, 3.0, 0.1, compact=True, fmt=lambda v: f"{v:.1f}x")

        arow = ctk.CTkFrame(f_disp, fg_color=THEME["BG_INNER"], corner_radius=8)
        arow.pack(fill="x", padx=14, pady=(6, 14))
        bb = self.cfg["scan_bbox"]
        self.lbl_scan_area_summary = ctk.CTkLabel(
            arow, text=f"Obszar buffów: {bb[0]},{bb[1]} – {bb[2]},{bb[3]}",
            font=("Consolas", 10), text_color=THEME["TEXT_MUTED"],
        )
        self.lbl_scan_area_summary.pack(side="left", padx=10, pady=8)
        ctk.CTkButton(
            arow, text="Zaznacz ponownie", width=125, height=26, corner_radius=6,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10, "bold"), command=self._select_scan_area,
        ).pack(side="right", padx=6, pady=6)

        f_mouse = self._make_card(self.root, "🖱️ Myszka PoE 2 (aktywna w oknie gry)")
        f_mouse.configure(width=400, height=248)
        self._apply_glass(f_mouse, 436, 134, 400, 248)
        f_mouse.pack_propagate(False)

        self.var_mouse_hold = tk.BooleanVar(value=bool(self.cfg.get("mouse_hold_mmb", False)))
        btn_map_rev = {"left": "LPM", "right": "PPM", "both": "LPM + PPM"}
        self.var_mouse_btn = tk.StringVar(value=btn_map_rev.get(str(self.cfg.get("mouse_btn_mode", "left")), "LPM"))

        ctk.CTkSwitch(
            f_mouse, text="Trzymaj Scroll (MMB) → Auto-klik", variable=self.var_mouse_hold,
            progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
            font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"], command=self._on_mouse_setting_changed,
        ).pack(anchor="w", padx=14, pady=(12, 16))

        brow = ctk.CTkFrame(f_mouse, fg_color="transparent")
        brow.pack(fill="x", padx=14, pady=(0, 14))
        ctk.CTkLabel(brow, text="Przycisk:", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 10))
        ctk.CTkSegmentedButton(
            brow, values=["LPM", "PPM", "LPM + PPM"], variable=self.var_mouse_btn,
            fg_color=THEME["BG_INNER"], selected_color=THEME["BTN_PRIMARY"],
            selected_hover_color=THEME["BTN_PRIMARY_HOVER"], unselected_color=THEME["BG_INNER"],
            font=("Segoe UI", 10, "bold"), command=lambda _v: self._on_mouse_setting_changed(),
        ).pack(side="left", fill="x", expand=True)

        self._tab_widgets["frenzy"] = [
            (self.btn_toggle, {"x": 24, "y": 78}),
            (self.btn_edit, {"x": 666, "y": 78}),
            (f_disp, {"x": 24, "y": 134}),
            (f_mouse, {"x": 436, "y": 134}),
        ]

    def _on_mouse_setting_changed(self) -> None:
        btn_map = {"LPM": "left", "PPM": "right", "LPM + PPM": "both"}
        self.cfg["mouse_hold_mmb"] = bool(self.var_mouse_hold.get())
        self.cfg["mouse_btn_mode"] = btn_map.get(str(self.var_mouse_btn.get()), "left")
        self._save_config()
        self._apply_mouse_settings()

    def _apply_mouse_settings(self) -> None:
        self.mouse_clicker.configure(
            hold_mmb_enabled=bool(self.cfg.get("mouse_hold_mmb", False)),
            button_mode=str(self.cfg.get("mouse_btn_mode", "left")),
        )

    # ==================== ZAKŁADKA 2: EKSPEDYCJA & TRADE ====================
    def _build_expedition_tab(self) -> None:
        f_mkt = self._make_card(self.root, "⚖️ Status rynku (poe.ninja)")
        f_mkt.configure(width=442, height=224)
        self._apply_glass(f_mkt, 24, 78, 442, 224)
        f_mkt.pack_propagate(False)

        cur_row = ctk.CTkFrame(f_mkt, fg_color="transparent")
        cur_row.pack(fill="x", padx=14, pady=(2, 10))
        cur_row.grid_columnconfigure(0, weight=1, uniform="c")
        cur_row.grid_columnconfigure(1, weight=1, uniform="c")
        cur_row.grid_columnconfigure(2, weight=1, uniform="c")

        def _make_cur_tile(col_idx: int, icon_name: str, title: str, init_val: str):
            box = ctk.CTkFrame(cur_row, fg_color=THEME["BG_INNER"], corner_radius=8, border_width=0)
            box.grid(row=0, column=col_idx, sticky="ew", padx=4)
            ip = self._asset_path(icon_name)
            if os.path.exists(ip):
                cimg = ctk.CTkImage(light_image=Image.open(ip), dark_image=Image.open(ip), size=(24, 24))
                ctk.CTkLabel(box, image=cimg, text="").pack(pady=(8, 2))
            ctk.CTkLabel(box, text=title, font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"]).pack()
            lbl = ctk.CTkLabel(box, text=init_val, font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"])
            lbl.pack(pady=(0, 8))
            return lbl

        self.lbl_mkt_chaos = _make_cur_tile(0, "divine.png", "1 Div = Chaos", "...")
        self.lbl_mkt_exalted = _make_cur_tile(1, "exalted.png", "1 Div = Exalted", "...")
        self.lbl_mkt_divine = _make_cur_tile(2, "chaos.png", "1 Chaos = Ex", "...")

        self.lbl_market = ctk.CTkLabel(f_mkt, text="Ładowanie cen z poe.ninja...", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"])
        self.lbl_market.pack(anchor="w", padx=14, pady=(0, 4))

        trow = ctk.CTkFrame(f_mkt, fg_color="transparent")
        trow.pack(fill="x", padx=14, pady=(2, 12))
        self.lbl_trade_status = ctk.CTkLabel(
            trow, text="● PoE Trade: niepołączono", text_color=THEME["TEXT_MUTED"], font=("Segoe UI", 10, "bold")
        )
        self.lbl_trade_status.pack(side="left")
        ctk.CTkButton(
            trow, text="↻ Odśwież", width=85, height=26, corner_radius=6,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10), command=self._refresh_market_async,
        ).pack(side="right")

        f_ctrl = self._make_card(self.root, "✦ Skaner Ekspedycji")
        f_ctrl.configure(width=358, height=224)
        self._apply_glass(f_ctrl, 478, 78, 358, 224)
        f_ctrl.pack_propagate(False)

        hk = self.cfg.get("exp_hotkey", "F8")
        self.btn_scan_now = ctk.CTkButton(
            f_ctrl, text=f"▶  Skanuj teraz ({hk})", height=46, corner_radius=10,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"], border_width=0,
            font=("Segoe UI", 14, "bold"), command=self._trigger_exp_scan,
        )
        self.btn_scan_now.pack(fill="x", padx=14, pady=(6, 12))

        crow3 = ctk.CTkFrame(f_ctrl, fg_color="transparent")
        crow3.pack(fill="x", padx=14, pady=(0, 12))
        self.var_exp_auto_hide = tk.BooleanVar(value=not bool(self.cfg.get("exp_pin", False)))
        ctk.CTkSwitch(
            crow3, text="Auto-ukrywanie wyników", variable=self.var_exp_auto_hide,
            progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
            font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"], command=self._toggle_exp_pin,
        ).pack(side="left")
        ctk.CTkButton(
            crow3, text="Ukryj teraz", width=95, height=28, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10), command=self._hide_exp_overlay,
        ).pack(side="right")

        self.var_exp_auto_scan = tk.BooleanVar(value=bool(self.cfg.get("exp_auto_scan", True)))
        ctk.CTkSwitch(
            f_ctrl, text="Auto-skan po otwarciu Ekspedycji", variable=self.var_exp_auto_scan,
            progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
            font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"], command=self._toggle_exp_auto_scan,
        ).pack(anchor="w", padx=14, pady=(0, 8))

        ctk.CTkButton(
            f_ctrl, text="🧠 Gear Optimizer (dobór itemów)", height=32, corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["ACCENT_GOLD"], font=("Segoe UI", 11, "bold"),
            command=self._open_gear_optimizer,
        ).pack(fill="x", padx=14, pady=(0, 10))

        f_sum = self._make_card(self.root, "◆ Ściągawka Tierów Run (ikony Ekspedycji)")
        f_sum.configure(width=812, height=164)
        self._apply_glass(f_sum, 24, 314, 812, 164)
        f_sum.pack_propagate(False)

        runes_row = ctk.CTkFrame(f_sum, fg_color="transparent")
        runes_row.pack(fill="x", padx=14, pady=(0, 10))
        rune_meta = [
            ("Opulent", "S-TIER", THEME["TIER_S"]),
            ("Power", "S-TIER", THEME["TIER_S"]),
            ("Bond", "A-TIER", THEME["TIER_A"]),
            ("Time", "A-TIER", THEME["TIER_A"]),
            ("Death", "A-TIER", THEME["TIER_A"]),
            ("Rebirth", "B-TIER", THEME["TIER_B"]),
        ]
        for idx, (rname, rtier, rcol) in enumerate(rune_meta):
            runes_row.grid_columnconfigure(idx, weight=1, uniform="rn")
            pill = ctk.CTkFrame(runes_row, fg_color=THEME["BG_INNER"], corner_radius=8, border_width=0, height=54)
            pill.grid(row=0, column=idx, sticky="ew", padx=3)
            pill.pack_propagate(False)
            ctk.CTkFrame(pill, fg_color=rcol, width=3, corner_radius=2).pack(side="left", fill="y", pady=4, padx=(4, 2))
            b64 = BUILTIN_RUNE_B64.get(rname)
            if b64:
                rim = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA").resize((24, 24), Image.Resampling.LANCZOS)
                rimg = ctk.CTkImage(light_image=rim, dark_image=rim, size=(24, 24))
                ctk.CTkLabel(pill, image=rimg, text="").pack(side="left", padx=(4, 4), pady=6)
            tbox = ctk.CTkFrame(pill, fg_color="transparent")
            tbox.pack(side="left", pady=5)
            ctk.CTkLabel(tbox, text=rname, font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MAIN"]).pack(anchor="w")
            ctk.CTkLabel(tbox, text=rtier, font=("Segoe UI", 8, "bold"), text_color=rcol).pack(anchor="w")

        self.lbl_exp_summary = ctk.CTkLabel(
            f_sum, text="Kalibracja skrótu, okna i wzorców run dostępna pod ikoną ⚙️ Ustawienia.",
            text_color=THEME["TEXT_MUTED"], font=("Segoe UI", 10), anchor="w"
        )
        self.lbl_exp_summary.pack(fill="x", padx=14, pady=(0, 8))

        self._tab_widgets["exp"] = [
            (f_mkt, {"x": 24, "y": 78}),
            (f_ctrl, {"x": 478, "y": 78}),
            (f_sum, {"x": 24, "y": 314}),
        ]

    # ==================== ZAKŁADKA FILTRY POE 2 ====================
    def _filters_source_dir(self) -> str:
        return self.filters_mgr.source_dir()

    def _poe2_filters_dir(self) -> str:
        custom = self.cfg.get("poe2_filters_dir")
        if custom and isinstance(custom, str):
            return custom
        return FiltersManager.default_poe2_dir()

    def _build_stash_tab(self) -> None:
        # Lewa karta: Skaner Stasha
        f_scan = self._make_card(self.root, "◆ Skaner Stasha")
        f_scan.configure(width=410, height=444)
        self._apply_glass(f_scan, 24, 78, 410, 444)
        f_scan.pack_propagate(False)

        r1 = ctk.CTkFrame(f_scan, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(r1, text="Zakładki (→):", font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MAIN"]).pack(side="left")
        self.var_stash_tabs = tk.StringVar(value="1")
        ctk.CTkEntry(
            r1, textvariable=self.var_stash_tabs, width=42, height=26, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["ACCENT_GOLD"],
        ).pack(side="left", padx=(6, 8))
        ctk.CTkButton(
            r1, text="📐 Zaznacz Stash", width=136, height=26, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=self._select_stash_area,
        ).pack(side="right")

        r2 = ctk.CTkFrame(f_scan, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=(0, 4))
        self.var_stash_skip_gems = tk.BooleanVar(value=True)
        self.var_stash_skip_cur = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            r2, text="Pomiń Gemy", variable=self.var_stash_skip_gems,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
        ).pack(side="left", padx=(0, 12))
        ctk.CTkCheckBox(
            r2, text="Pomiń Currency", variable=self.var_stash_skip_cur,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
        ).pack(side="left")

        self.var_stash_use_trade = tk.BooleanVar(value=True)
        self.var_stash_only_t15 = tk.BooleanVar(value=True)
        r3_st = ctk.CTkFrame(f_scan, fg_color="transparent")
        r3_st.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkCheckBox(
            r3_st, text="Uniki / Rare / Jewele (Trade)",
            variable=self.var_stash_use_trade,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
        ).pack(side="left", padx=(0, 10))
        ctk.CTkCheckBox(
            r3_st, text="Waystony T15+",
            variable=self.var_stash_only_t15,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
        ).pack(side="left")

        self.btn_stash_start = ctk.CTkButton(
            f_scan, text="▶ Skanuj otwarty Stash (F7 / Esc)", height=32, corner_radius=8,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self._start_stash_scan_from_tab,
        )
        self.btn_stash_start.pack(fill="x", padx=12, pady=(0, 6))

        self.lbl_stash_status = ctk.CTkLabel(
            f_scan, text="Otwórz pierwszą zakładkę w PoE 2 i kliknij Skanuj (F7).",
            font=("Segoe UI", 10, "bold"), text_color=THEME["ACCENT_GOLD"],
            fg_color=THEME["BG_INNER"], corner_radius=7, height=28, wraplength=378,
        )
        self.lbl_stash_status.pack(fill="x", padx=12, pady=(0, 6))

        self.stash_list_box = ctk.CTkTextbox(
            f_scan, fg_color=THEME["BG_INNER"], text_color=THEME["TEXT_MAIN"],
            font=("Consolas", 9), corner_radius=8, border_width=1, border_color=THEME["BORDER_SUBTLE"],
            state="disabled",
        )
        self.stash_list_box.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        if getattr(self, "last_stash_scan", None):
            s_sum, s_lines = self.last_stash_scan
            self._on_stash_tab_done(s_sum, s_lines)

        # Prawa karta: Zrzut Ekwipunku -> Stash (12x5)
        f_inv = self._make_card(self.root, "◆ Zrzut Ekwipunku → Stash (12×5)")
        f_inv.configure(width=390, height=444)
        self._apply_glass(f_inv, 446, 78, 390, 444)
        f_inv.pack_propagate(False)

        ir1 = ctk.CTkFrame(f_inv, fg_color="transparent")
        ir1.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkButton(
            ir1, text="📐 Zaznacz obszar EQ", width=165, height=28, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=self._select_inv_area,
        ).pack(side="left")
        ctk.CTkButton(
            ir1, text="⌨️ Zmień skrót", width=130, height=28, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=lambda: self._start_hotkey_capture(target="inv"),
        ).pack(side="right")

        inv_hk = str(self.cfg.get("inv_dump_hotkey", "F6"))
        self.btn_inv_dump = ctk.CTkButton(
            f_inv, text=f"▶ Zrzuć EQ do Stasha ({inv_hk})", height=34, corner_radius=8,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self._trigger_inv_dump,
        )
        self.btn_inv_dump.pack(fill="x", padx=12, pady=(0, 6))

        self.lbl_inv_status = ctk.CTkLabel(
            f_inv, text="", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"],
            fg_color=THEME["BG_INNER"], corner_radius=7, height=26,
        )
        self.lbl_inv_status.pack(fill="x", padx=12, pady=(0, 10))

        ctk.CTkLabel(
            f_inv, text="Wykluczone sloty (kliknij, aby pominąć przy zrzucie):",
            font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MAIN"], anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 6))

        grid_wrap = tk.Frame(f_inv, bg=THEME["BG_INNER"], highlightthickness=1, highlightbackground=THEME["BORDER_SUBTLE"])
        grid_wrap.pack(padx=12, pady=(0, 10))
        self._inv_slot_btns: dict[tuple[int, int], tk.Button] = {}
        for row in range(INV_ROWS):
            for col in range(INV_COLS):
                btn = tk.Button(
                    grid_wrap, text="", width=2, height=1, relief="flat", bd=0,
                    font=("Segoe UI", 8, "bold"), cursor="hand2",
                    command=lambda c=col, r=row: self._toggle_inv_excluded(c, r),
                )
                btn.grid(row=row, column=col, padx=1, pady=1, ipadx=2, ipady=2)
                self._inv_slot_btns[(col, row)] = btn
        self._refresh_inv_grid()

        ir_bot = ctk.CTkFrame(f_inv, fg_color="transparent")
        ir_bot.pack(fill="x", padx=12, pady=(2, 10))
        ctk.CTkButton(
            ir_bot, text="🗑 Wyczyść wykluczenia", width=155, height=26, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10), command=self._clear_inv_excluded,
        ).pack(side="left")
        ctk.CTkLabel(
            ir_bot, text="Czerwony = pominięty", font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"],
        ).pack(side="right")

        self._tab_widgets["stash"] = [
            (f_scan, {"x": 24, "y": 78}),
            (f_inv, {"x": 446, "y": 78}),
        ]

    def _build_filters_tab(self) -> None:
        top_bar = ctk.CTkFrame(
            self.root, fg_color=THEME["BG_CARD"], corner_radius=10,
            border_width=1, border_color=THEME["BORDER_SUBTLE"], width=812, height=48,
        )
        self._apply_glass(top_bar, 24, 78, 812, 48)
        top_bar.pack_propagate(False)
        self.lbl_poe2_dir = ctk.CTkLabel(
            top_bar, text=f"Folder docelowy: {self._poe2_filters_dir()}",
            text_color=THEME["TEXT_MUTED"], font=("Consolas", 10), anchor="w"
        )
        self.lbl_poe2_dir.pack(side="left", fill="x", expand=True, padx=(14, 8))
        ctk.CTkButton(
            top_bar, text="📂 Otwórz", width=90, height=28, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10), command=self._open_poe2_filters_dir,
        ).pack(side="right", padx=(0, 12))

        f_list = self._make_card(self.root, "🎛️ Filtry kasynowe PoE 2")
        f_list.configure(width=812, height=318)
        self._apply_glass(f_list, 24, 138, 812, 318)
        f_list.pack_propagate(False)
        self.filter_install_btns: dict[str, ctk.CTkButton] = {}
        dst_dir = self._poe2_filters_dir()
        for fname, title, desc in AVAILABLE_FILTERS:
            box = ctk.CTkFrame(f_list, fg_color=THEME["BG_INNER"], corner_radius=10, border_width=0)
            box.pack(fill="x", padx=14, pady=(0, 10))
            left = ctk.CTkFrame(box, fg_color="transparent")
            left.pack(side="left", fill="both", expand=True, padx=14, pady=12)
            trow = ctk.CTkFrame(left, fg_color="transparent")
            trow.pack(anchor="w")
            ctk.CTkLabel(trow, text=title, font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(side="left")
            ctk.CTkLabel(
                trow, text="12 dźwięków MP3", font=("Segoe UI", 9, "bold"),
                text_color=THEME["TEXT_MAIN"], fg_color=THEME["BTN_SECONDARY"], corner_radius=6, padx=7, pady=1
            ).pack(side="left", padx=(8, 0))
            ctk.CTkLabel(left, text=desc, font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"], wraplength=520, justify="left").pack(anchor="w", pady=(4, 0))

            installed = os.path.exists(os.path.join(dst_dir, fname))
            btn_txt = "✓ Zainstalowano / Przeinstaluj" if installed else "📥 Zainstaluj"
            btn_col = THEME["BTN_SECONDARY"] if installed else THEME["BTN_PRIMARY"]
            btn_hov = THEME["BTN_SECONDARY_HOVER"] if installed else THEME["BTN_PRIMARY_HOVER"]
            btn = ctk.CTkButton(
                box, text=btn_txt, width=185, height=34, corner_radius=8,
                fg_color=btn_col, hover_color=btn_hov, border_width=0,
                font=("Segoe UI", 11, "bold"),
                command=lambda fn=fname: self._install_filter_pack(fn),
            )
            btn.pack(side="right", padx=14, pady=12)
            self.filter_install_btns[fname] = btn

        self.lbl_filter_status = ctk.CTkLabel(
            f_list,
            text="Po instalacji wejdź w PoE 2: Options -> Game -> Item Filter i wybierz zainstalowany filtr.",
            text_color=THEME["TEXT_MUTED"], font=("Segoe UI", 10),
        )
        self.lbl_filter_status.pack(anchor="w", padx=14, pady=(0, 12))

    def _choose_poe2_filters_dir(self) -> None:
        from tkinter import filedialog
        chosen = filedialog.askdirectory(initialdir=self._poe2_filters_dir(), title="Wybierz folder filtrów PoE 2")
        if chosen:
            self.cfg["poe2_filters_dir"] = chosen
            self._save_config()
            self.lbl_poe2_dir.configure(text=f"Folder docelowy: {chosen}")

    def _open_poe2_filters_dir(self) -> None:
        dst = self._poe2_filters_dir()
        os.makedirs(dst, exist_ok=True)
        try:
            os.startfile(dst)
        except Exception:
            pass

    def _install_filter_pack(self, filter_name: str) -> None:
        ok, msg = self.filters_mgr.install_pack(filter_name, self._poe2_filters_dir())
        self.lbl_filter_status.configure(text=msg, text_color=THEME["TIER_A"] if ok else THEME["BTN_DANGER_HOVER"])
        if ok:
            if hasattr(self, "filter_install_btns") and filter_name in self.filter_install_btns:
                self.filter_install_btns[filter_name].configure(
                    text="✓ Zainstalowano / Przeinstaluj", fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"]
                )
            self._log(f"[Filtry] {msg}")

        self._tab_widgets["filters"] = [
            (top_bar, {"x": 24, "y": 78}),
            (f_list, {"x": 24, "y": 138}),
        ]

    # ==================== ZAKŁADKA KAMPANIA (poe2way + Client.txt) ====================
    def _build_campaign_tab(self) -> None:
        f_ctrl = self._make_card(self.root)
        f_ctrl.configure(width=812, height=52)
        self._apply_glass(f_ctrl, 24, 78, 812, 52)
        f_ctrl.pack_propagate(False)
        crow = ctk.CTkFrame(f_ctrl, fg_color="transparent")
        crow.pack(fill="x", padx=14, pady=10)

        self.var_camp_auto = tk.BooleanVar(value=bool(self.cfg.get("camp_auto_log", True)))
        ctk.CTkSwitch(
            crow, text="Auto-śledzenie (Client.txt)", variable=self.var_camp_auto,
            progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
            font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"],
            command=self._on_camp_setting_changed,
        ).pack(side="left")

        has_log = bool(self.log_watcher.path)
        self.lbl_client_txt = ctk.CTkLabel(
            crow, text="●", font=("Segoe UI", 12),
            text_color=THEME["TIER_A"] if has_log else THEME["TIER_S"],
        )
        self.lbl_client_txt.pack(side="left", padx=(6, 16))

        self.var_camp_ocr = tk.BooleanVar(value=bool(self.cfg.get("camp_quest_ocr", False)))
        ctk.CTkSwitch(
            crow, text="OCR Quest Tracker", variable=self.var_camp_ocr,
            progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
            font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"],
            command=self._on_camp_ocr_changed,
        ).pack(side="left")

        self.btn_camp_ov = ctk.CTkButton(
            crow, text="👁 Pokaż nakładkę", width=165, height=32, corner_radius=8,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"], border_width=0,
            font=("Segoe UI", 11, "bold"), command=self._toggle_campaign_overlay,
        )
        self.btn_camp_ov.pack(side="right")

        f_step = self._make_card(self.root, "Checklista (poe2way.com)")
        f_step.configure(width=812, height=380)
        self._apply_glass(f_step, 24, 142, 812, 380)
        f_step.pack_propagate(False)
        sbar = ctk.CTkFrame(f_step, fg_color="transparent")
        sbar.pack(fill="x", padx=14, pady=(0, 8))

        act_vals = [ACT_LABELS.get(a, f"Akt {a}") for a in self.campaign.available_acts()]
        cur_label = ACT_LABELS.get(self.campaign.act_id, f"Akt {self.campaign.act_id}")
        self.var_camp_act = tk.StringVar(value=cur_label)
        self._camp_label_to_id = {ACT_LABELS.get(a, f"Akt {a}"): a for a in self.campaign.available_acts()}
        ctk.CTkOptionMenu(
            sbar, values=act_vals, variable=self.var_camp_act, width=155, height=28,
            fg_color=THEME["BG_INNER"], button_color=THEME["BTN_SECONDARY"], button_hover_color=THEME["BTN_SECONDARY_HOVER"],
            dropdown_fg_color=THEME["BG_CARD"], text_color=THEME["TEXT_MAIN"],
            command=self._on_camp_act_selected,
        ).pack(side="left")

        ctk.CTkButton(
            sbar, text="◀", width=36, height=28, corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], border_width=0,
            command=self._camp_prev,
        ).pack(side="left", padx=(8, 4))
        ctk.CTkButton(
            sbar, text="▶", width=36, height=28, corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], border_width=0,
            command=self._camp_next,
        ).pack(side="left")

        self.lbl_camp_area = ctk.CTkLabel(sbar, text="", font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"])
        self.lbl_camp_area.pack(side="right")

        self.camp_tasks_frame = ctk.CTkScrollableFrame(
            f_step, height=160, fg_color=THEME["BG_INNER"], corner_radius=8, border_width=0,
        )
        self.camp_tasks_frame.pack(fill="both", expand=True, padx=14, pady=(0, 6))

        self.lbl_camp_reward = ctk.CTkLabel(
            f_step, text="", font=("Segoe UI", 10, "bold"), text_color=THEME["TIER_A"], anchor="w", wraplength=780, justify="left"
        )
        self.lbl_camp_reward.pack(fill="x", padx=14, pady=(0, 10))

        self._tab_widgets["camp"] = [
            (f_ctrl, {"x": 24, "y": 78}),
            (f_step, {"x": 24, "y": 142}),
        ]

    def _build_campaign_overlay(self) -> None:
        self.camp_ov = tk.Toplevel(self.root)
        self.camp_ov.overrideredirect(True)
        self.camp_ov.attributes("-topmost", True)
        self.camp_ov.attributes("-alpha", 0.85)
        self.camp_ov.configure(bg=THEME["BG_ROOT"], highlightbackground="#2B3245", highlightthickness=1)
        x = int(self.cfg.get("camp_x", 20))
        y = int(self.cfg.get("camp_y", 240))
        self.camp_ov.geometry(f"370x135+{x}+{y}")

        top = tk.Frame(self.camp_ov, bg=THEME["BG_ROOT"])
        top.pack(fill="x", padx=6, pady=(4, 2))
        self.lbl_camp_ov_title = tk.Label(
            top, text="Akt 1 • Clearfell", bg=THEME["BG_ROOT"], fg=THEME["ACCENT_GOLD"],
            font=("Segoe UI Semibold", 10), anchor="w", padx=4, pady=2,
        )
        self.lbl_camp_ov_title.pack(side="left", fill="x", expand=True)

        tk.Button(top, text="◀", bg=THEME["BG_ROOT"], fg=THEME["TEXT_MUTED"], bd=0, padx=5, command=self._camp_prev).pack(side="left")
        tk.Button(top, text="▶", bg=THEME["BG_ROOT"], fg=THEME["TEXT_MUTED"], bd=0, padx=5, command=self._camp_next).pack(side="left")
        tk.Button(top, text="✕", bg=THEME["BG_ROOT"], fg=THEME["BTN_DANGER"], bd=0, padx=5, command=self._hide_campaign_overlay).pack(side="left")

        self.camp_ov_list = tk.Frame(self.camp_ov, bg=THEME["BG_ROOT"])
        self.camp_ov_list.pack(fill="both", expand=True, padx=10, pady=(2, 6))

        def start_drag(ev):
            self._camp_drag = (ev.x, ev.y)

        def on_drag(ev):
            dx = ev.x - getattr(self, "_camp_drag", (0, 0))[0]
            dy = ev.y - getattr(self, "_camp_drag", (0, 0))[1]
            nx = self.camp_ov.winfo_x() + dx
            ny = self.camp_ov.winfo_y() + dy
            self.camp_ov.geometry(f"+{nx}+{ny}")
            self.cfg["camp_x"], self.cfg["camp_y"] = nx, ny

        def end_drag(_ev):
            self._save_config()

        for w in (top, self.lbl_camp_ov_title):
            w.bind("<Button-1>", start_drag)
            w.bind("<B1-Motion>", on_drag)
            w.bind("<ButtonRelease-1>", end_drag)

        self._refresh_campaign_ui()
        if not self.cfg.get("camp_overlay", False):
            self.camp_ov.withdraw()
        else:
            self.btn_camp_ov.configure(text="🙈 Ukryj nakładkę", fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"])

    def _refresh_campaign_ui(self) -> None:
        st = self.campaign.current_step()
        act_lbl = ACT_LABELS.get(self.campaign.act_id, f"Akt {self.campaign.act_id}")
        if hasattr(self, "var_camp_act"):
            self.var_camp_act.set(act_lbl)
        if not st:
            return
        total = len(self.campaign.current_steps())
        hdr = f"{act_lbl} ({self.campaign.step_idx + 1}/{total}): {st['area']}"
        if hasattr(self, "lbl_camp_area"):
            self.lbl_camp_area.configure(text=hdr)
        subs = self.campaign.subtasks_for_step(st)
        if hasattr(self, "camp_tasks_frame"):
            for w in self.camp_tasks_frame.winfo_children():
                w.destroy()
            for idx, sub in enumerate(subs):
                done = self.campaign.is_subtask_done(st, idx)
                is_opt = "(optional)" in sub.lower()
                v = tk.BooleanVar(value=done)
                tcol = "#5C6475" if done else (THEME["TEXT_MUTED"] if is_opt else THEME["TEXT_MAIN"])
                ctk.CTkCheckBox(
                    self.camp_tasks_frame, text=sub, variable=v,
                    fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"],
                    text_color=tcol, font=("Segoe UI", 11),
                    command=lambda s=st, i=idx: self._toggle_camp_subtask(s, i),
                ).pack(anchor="w", padx=8, pady=3)
        if hasattr(self, "lbl_camp_reward"):
            rew = f"★ Nagroda: {st['rewards']}" if st.get("rewards") else ""
            self.lbl_camp_reward.configure(text=rew)
        if hasattr(self, "lbl_camp_ov_title"):
            self.lbl_camp_ov_title.configure(text=f"{act_lbl} • {st['area']} ({self.campaign.step_idx + 1}/{total})")
            for w in self.camp_ov_list.winfo_children():
                w.destroy()
            # Na nakładce pokazuj tylko aktywny krok + 2 kolejne (max 3 linie), żeby nie zasłaniać gry
            pending = [(i, s) for i, s in enumerate(subs) if not self.campaign.is_subtask_done(st, i)]
            to_show = pending[:3]
            if not to_show and subs:
                to_show = [(len(subs) - 1, subs[-1])]
            for idx, sub in to_show:
                done = self.campaign.is_subtask_done(st, idx)
                prefix = "✓" if done else "•"
                col = "#5C6475" if done else THEME["TEXT_MAIN"]
                lbl = tk.Label(
                    self.camp_ov_list, text=f"{prefix} {sub}", bg=THEME["BG_ROOT"], fg=col,
                    font=("Segoe UI Semibold", 10), anchor="w", justify="left", wraplength=346,
                )
                lbl.pack(fill="x", anchor="w", pady=1)
                lbl.bind("<Button-1>", lambda _e, s=st, i=idx: self._toggle_camp_subtask(s, i))
            if st.get("rewards"):
                tk.Label(
                    self.camp_ov_list, text=f"★ {st['rewards']}", bg=THEME["BG_INNER"], fg=THEME["TIER_A"],
                    font=("Segoe UI Semibold", 9), anchor="w", padx=6, pady=2,
                ).pack(anchor="w", pady=(4, 0))

    def _toggle_camp_subtask(self, step: dict, idx: int) -> None:
        self.campaign.toggle_subtask(step, idx)
        self.cfg["camp_completed"] = sorted(self.campaign.completed)
        self._save_config()
        self._refresh_campaign_ui()

    def _on_camp_act_selected(self, label: str) -> None:
        aid = self._camp_label_to_id.get(label, "1")
        self.campaign.set_act(aid, 0)
        self.cfg["camp_act"] = self.campaign.act_id
        self.cfg["camp_step"] = self.campaign.step_idx
        self._save_config()
        self._refresh_campaign_ui()

    def _camp_prev(self) -> None:
        self.campaign.prev_step()
        self.cfg["camp_act"] = self.campaign.act_id
        self.cfg["camp_step"] = self.campaign.step_idx
        self._save_config()
        self._refresh_campaign_ui()

    def _camp_next(self) -> None:
        self.campaign.next_step()
        self.cfg["camp_act"] = self.campaign.act_id
        self.cfg["camp_step"] = self.campaign.step_idx
        self._save_config()
        self._refresh_campaign_ui()

    def _toggle_campaign_overlay(self) -> None:
        vis = not bool(self.cfg.get("camp_overlay", False))
        self.cfg["camp_overlay"] = vis
        self._save_config()
        if vis:
            self.camp_ov.deiconify()
            self.btn_camp_ov.configure(text="🙈 Ukryj nakładkę", fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"])
        else:
            self.camp_ov.withdraw()
            self.btn_camp_ov.configure(text="👁 Pokaż nakładkę", fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"])

    def _hide_campaign_overlay(self) -> None:
        self.cfg["camp_overlay"] = False
        self._save_config()
        self.camp_ov.withdraw()
        if hasattr(self, "btn_camp_ov"):
            self.btn_camp_ov.configure(text="👁 Pokaż nakładkę", fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"])

    def _choose_client_txt(self) -> None:
        from tkinter import filedialog
        chosen = filedialog.askopenfilename(title="Wybierz plik Client.txt z folderu PoE 2", filetypes=[("Log PoE 2", "Client.txt"), ("Wszystkie pliki", "*.*")])
        if chosen:
            self.cfg["client_txt_path"] = chosen
            self._save_config()
            self.log_watcher.set_path(chosen)
            if hasattr(self, "lbl_client_txt"):
                self.lbl_client_txt.configure(text="●", text_color=THEME["TIER_A"])
            self._log(f"[Kampania] Ustawiono Client.txt: {chosen}")

    def _on_camp_setting_changed(self) -> None:
        self.cfg["camp_auto_log"] = bool(self.var_camp_auto.get())
        self._save_config()

    def _on_camp_ocr_changed(self) -> None:
        self.cfg["camp_quest_ocr"] = bool(self.var_camp_ocr.get())
        self._save_config()
        if not self.cfg["camp_quest_ocr"]:
            self.quest_ocr.reset()

    def _select_quest_area(self) -> None:
        RegionSelector(self.root, "Zaznacz obszar Quest Trackera (prawa krawędź gry)", self._on_quest_selected)

    def _on_quest_selected(self, bbox: tuple[int, int, int, int]) -> None:
        self.cfg["quest_bbox"] = list(bbox)
        self._save_config()
        self._log(f"[Kampania] Zapisano obszar Quest Trackera: {bbox}")

    def _poll_client_log(self) -> None:
        try:
            if self._is_module_enabled("camp") and self.cfg.get("camp_auto_log", True):
                changed = False
                for kind, val in self.log_watcher.poll_events():
                    if kind == "area":
                        st = self.campaign.on_area_entered(val)
                        if st:
                            self.cfg["camp_act"] = self.campaign.act_id
                            self.cfg["camp_step"] = self.campaign.step_idx
                            self.quest_ocr.reset()
                            changed = True
                            self._log(f"[Kampania] Strefa '{val}' -> {st['area']}")
                    elif kind == "npc":
                        checked = self.campaign.on_npc_dialogue(val)
                        if checked:
                            changed = True
                            self._log(f"[Kampania] Dialog '{val}' -> odhaczono: {checked[0]}")
                if changed:
                    self.cfg["camp_completed"] = sorted(self.campaign.completed)
                    self._save_config()
                    self._refresh_campaign_ui()
        except Exception:
            pass
        if getattr(self, "hotkeys_active", False):
            self.root.after(450, self._poll_client_log)

    def _poll_quest_ocr(self) -> None:
        try:
            if (
                self._is_module_enabled("camp")
                and self.cfg.get("camp_quest_ocr", False)
                and not self.scanning_quest
                and not self.scanning_exp
                and is_poe2_foreground()
            ):
                bbox = tuple(self.cfg.get("quest_bbox", [int(self.sw * 0.76), int(self.sh * 0.14), self.sw - 10, int(self.sh * 0.56)]))
                self.scanning_quest = True

                def worker():
                    try:
                        grab = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
                        ocr = self._get_ocr()
                        res, _ = ocr(np.asarray(grab))
                        lines = [txt.strip() for _, txt, sc in (res or []) if sc >= 0.55 and txt.strip()]
                        checked = self.quest_ocr.process_ocr_lines(lines, self.campaign)
                        if checked:
                            def _upd():
                                self.cfg["camp_completed"] = sorted(self.campaign.completed)
                                self._save_config()
                                self._refresh_campaign_ui()
                                self._log(f"[Quest OCR] Ukończono: {checked[0]}")
                            self.root.after(0, _upd)
                    except Exception:
                        pass
                    finally:
                        self.scanning_quest = False

                threading.Thread(target=worker, daemon=True).start()
        except Exception:
            self.scanning_quest = False
        if getattr(self, "hotkeys_active", False):
            self.root.after(3500, self._poll_quest_ocr)

    def _add_slider(self, parent, label_text: str, var, frm: float, to: float, res: float, compact: bool = False, fmt=None) -> None:
        fr = ctk.CTkFrame(parent, fg_color="transparent")
        fr.pack(fill="x", padx=0 if compact else 14, pady=3)

        top_r = ctk.CTkFrame(fr, fg_color="transparent")
        top_r.pack(fill="x")
        ctk.CTkLabel(top_r, text=label_text, font=("Segoe UI", 11), text_color="#d4dce8").pack(side="left")
        val_lbl = ctk.CTkLabel(
            top_r, text=fmt(var.get()) if fmt else f"{var.get():.2f}",
            font=("Segoe UI", 10, "bold"), text_color="#e5c158",
            fg_color="#0e1118", corner_radius=5, padx=7, pady=1
        )
        val_lbl.pack(side="right")

        steps = max(1, int(round((to - frm) / res)))

        def _on_move(_v):
            if fmt:
                val_lbl.configure(text=fmt(var.get()))
            else:
                val_lbl.configure(text=f"{var.get():.2f}")
            self._on_slider_change()

        ctk.CTkSlider(
            fr, variable=var, from_=frm, to=to, number_of_steps=steps,
            progress_color="#1f8b4c", button_color="#d4af37", button_hover_color="#f1c40f",
            command=_on_move,
        ).pack(fill="x", pady=(4, 2))

    def _on_slider_change(self) -> None:
        self.cfg["alpha"] = round(float(self.var_alpha.get()), 2)
        self.cfg["zoom"] = round(float(self.var_zoom.get()), 2)
        self.cfg["threshold"] = round(float(self.var_thresh.get()), 2)
        self.cfg["fps"] = int(self.var_fps.get())
        self.overlay.attributes("-alpha", self.cfg["alpha"])
        self._update_overlay_geometry()
        self._save_config()

    # ==================== NAKŁADKA FRENZY ====================
    def _build_overlay_window(self) -> None:
        self.overlay = tk.Toplevel(self.root)
        self.overlay.overrideredirect(True)
        self.overlay.attributes("-topmost", True)
        self.overlay.attributes("-alpha", self.cfg["alpha"])
        self.overlay.configure(bg="black")

        self.ov_label = tk.Label(
            self.overlay, bg="black", fg="#2ecc71", font=("Segoe UI", 10, "bold"),
            bd=0, highlightthickness=2, highlightbackground="#2ecc71"
        )
        self.ov_label.pack(fill="both", expand=True)

        self.ov_label.bind("<ButtonPress-1>", self._ov_drag_start)
        self.ov_label.bind("<B1-Motion>", self._ov_drag_move)
        self._drag_off = (0, 0)
        self.ov_photo = None
        self.ov_visible = False

        self.overlay.update_idletasks()
        self.ov_hwnd = ctypes.windll.user32.GetParent(self.overlay.winfo_id())
        set_click_through(self.ov_hwnd, True)
        self._update_overlay_geometry()
        self.overlay.withdraw()

    def _tile_dims(self) -> tuple[int, int, int]:
        sc = self.locked_scale if self.locked_scale else self.ui_scale
        half_w = int(round(44 * sc))
        top = int(round(8 * sc))
        bottom = int(round(136 * sc))
        return half_w, top, bottom

    def _update_overlay_geometry(self) -> None:
        half_w, top, bottom = self._tile_dims()
        zoom = float(self.cfg["zoom"])
        out_w = max(40, int(round((half_w * 2) * zoom)))
        out_h = max(40, int(round((bottom - top) * zoom)))
        px = int(self.cfg["target_x"]) - out_w // 2
        py = int(self.cfg["target_y"]) - out_h // 2
        self.out_w, self.out_h = out_w, out_h
        self.overlay.geometry(f"{out_w}x{out_h}+{px}+{py}")

    def _ov_drag_start(self, event) -> None:
        if self.edit_mode:
            self._drag_off = (event.x, event.y)

    def _ov_drag_move(self, event) -> None:
        if not self.edit_mode:
            return
        nx = self.overlay.winfo_x() + (event.x - self._drag_off[0])
        ny = self.overlay.winfo_y() + (event.y - self._drag_off[1])
        self.overlay.geometry(f"{self.out_w}x{self.out_h}+{nx}+{ny}")
        cx = nx + self.out_w // 2
        cy = ny + self.out_h // 2
        self.cfg["target_x"] = cx
        self.cfg["target_y"] = cy
        self.var_tx.set(cx)
        self.var_ty.set(cy)
        self._save_config()

    def _toggle_edit_mode(self) -> None:
        self.edit_mode = not self.edit_mode
        if self.edit_mode:
            self.btn_edit.configure(text="✔ Zapisz pozycję", fg_color="#d35400")
            self.ov_label.configure(image="", text="PRZECIĄGNIJ\nFRENZY\nTUTAJ")
            self.ov_photo = None
            self.overlay.deiconify()
            set_click_through(self.ov_hwnd, False)
            self.ov_visible = True
        else:
            self.btn_edit.configure(text="✥  Przesuń okienko", fg_color="#1b202c")
            self.ov_label.configure(text="")
            set_click_through(self.ov_hwnd, True)
            if not self.running:
                self.overlay.withdraw()
                self.ov_visible = False

    def _select_scan_area(self) -> None:
        RegionSelector(self.root, "Zaznacz obszar paska buffów (lewy górny róg)", self._on_scan_selected)

    def _on_scan_selected(self, bbox: tuple[int, int, int, int]) -> None:
        self.cfg["scan_bbox"] = list(bbox)
        for v, val in zip(self.var_bbox, bbox):
            v.set(val)
        if hasattr(self, "lbl_scan_area_summary"):
            self.lbl_scan_area_summary.configure(text=f"Obszar: {bbox[0]}, {bbox[1]} – {bbox[2]}, {bbox[3]}")
        self._save_config()

    def _auto_scan_area(self) -> None:
        bbox = [0, 0, int(900 * self.ui_scale), int(150 * self.ui_scale)]
        self.cfg["scan_bbox"] = bbox
        for v, val in zip(self.var_bbox, bbox):
            v.set(val)
        if hasattr(self, "lbl_scan_area_summary"):
            self.lbl_scan_area_summary.configure(text=f"Obszar: {bbox[0]}, {bbox[1]} – {bbox[2]}, {bbox[3]}")
        self._save_config()

    def _apply_bbox_entries(self) -> None:
        bbox = [v.get() for v in self.var_bbox]
        self.cfg["scan_bbox"] = bbox
        if hasattr(self, "lbl_scan_area_summary"):
            self.lbl_scan_area_summary.configure(text=f"Obszar: {bbox[0]}, {bbox[1]} – {bbox[2]}, {bbox[3]}")
        self._save_config()

    def _apply_pos_entries(self) -> None:
        self.cfg["target_x"] = self.var_tx.get()
        self.cfg["target_y"] = self.var_ty.get()
        self._update_overlay_geometry()
        self._save_config()

    def _select_custom_template(self) -> None:
        RegionSelector(self.root, "Zaznacz samą zieloną ikonę Frenzy Charge", self._on_tpl_selected)

    def _on_tpl_selected(self, bbox: tuple[int, int, int, int]) -> None:
        img = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
        img.save(self.custom_tpl_path)
        self.cfg["use_custom_template"] = True
        self._save_config()
        self.templates = self._build_templates()
        self.locked_scale = None

    def _reset_template(self) -> None:
        self.cfg["use_custom_template"] = False
        self._save_config()
        self.templates = self._build_templates()
        self.locked_scale = None

    def _copy_logs(self) -> None:
        txt = self.log_box.get("1.0", "end-1c")
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)

    def _toggle_running(self) -> None:
        self.running = not self.running
        if self.running:
            if self.edit_mode:
                self._toggle_edit_mode()
            self.btn_toggle.configure(text="■  Zatrzymaj nakładkę", fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"])
            self.root.after(40, self._tick)
        else:
            self.btn_toggle.configure(text="▶  Uruchom nakładkę", fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"])
            if not self.edit_mode:
                self.overlay.withdraw()
                self.ov_visible = False

    def _find_frenzy(self, scan_img: Image.Image) -> tuple[Image.Image | None, float, tuple[int, int] | None]:
        arr = np.asarray(scan_img, dtype=np.float32)
        h_img, w_img, _ = arr.shape
        best_score = -1.0
        best_info = None
        thresh = float(self.cfg["threshold"])

        tpl_list = self.templates
        if self.locked_scale is not None:
            matched = [t for t in self.templates if t[0] == self.locked_scale]
            if matched:
                tpl_list = matched

        for sc, tpl, tpl_norm, tpl_denom in tpl_list:
            th, tw, _ = tpl.shape
            if h_img < th or w_img < tw:
                continue
            y_end = max(1, h_img - th + 1)
            y_limit = min(y_end, max(10, int(h_img * 0.55)))
            for y in range(0, y_limit, 2):
                for x in range(0, w_img - tw + 1, 2):
                    patch = arr[y:y + th, x:x + tw, :]
                    if patch[:, :, 1].mean() < patch[:, :, 0].mean() + 3.5:
                        continue
                    if patch[:, :, 1].mean() < patch[:, :, 2].mean() + 3.5:
                        continue
                    p_norm = patch - patch.mean()
                    denom = float(np.sqrt(np.sum(p_norm ** 2))) * tpl_denom
                    if denom < 1e-6:
                        continue
                    score = float(np.sum(p_norm * tpl_norm) / denom)
                    if score > best_score:
                        best_score = score
                        best_info = (sc, x + tw // 2, y)

        if best_info is None or best_score < thresh:
            return None, best_score, None

        sc, cx, cy = best_info
        self.locked_scale = sc
        half_w, top_off, bot_off = self._tile_dims()
        tile_top = max(0, cy - int(round(18 * sc)))
        tile_bot = min(h_img, tile_top + (bot_off - top_off))
        left = max(0, cx - half_w)
        right = min(w_img, cx + half_w)
        return scan_img.crop((left, tile_top, right, tile_bot)), best_score, (cx, cy)

    def _tick(self) -> None:
        if not self.running:
            return
        try:
            bbox = tuple(self.cfg["scan_bbox"])
            grab = ImageGrab.grab(bbox=bbox, all_screens=True)
            crop, score, pos = self._find_frenzy(grab)

            now = time.time()
            if now - self.last_log_tick >= 2.0:
                self.last_log_tick = now
                if crop is not None:
                    self._log(f"[OK] Frenzy score={score:.2f} pos={pos}")
                else:
                    self._log(f"[--] Brak Frenzy | max_score={score:.2f}")

            if not self.edit_mode:
                if crop is None:
                    if self.ov_visible:
                        self.overlay.withdraw()
                        self.ov_visible = False
                else:
                    self._update_overlay_geometry()
                    resized = crop.resize((self.out_w, self.out_h), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(resized)
                    self.ov_label.configure(image=photo, text="")
                    self.ov_photo = photo
                    if not self.ov_visible:
                        self.overlay.deiconify()
                        set_click_through(self.ov_hwnd, True)
                        self.ov_visible = True
        except Exception as e:
            self._log(f"[BŁĄD] {e}")

        interval_ms = max(25, int(1000 / max(1, int(self.cfg["fps"]))))
        self.root.after(interval_ms, self._tick)

    # ==================== TRADE BRIDGE (LOGOWANIE POE TRADE) ====================
    def _is_trade_bridge_alive(self) -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.trade_port}/ping", timeout=1) as r:
                return r.status == 200
        except Exception:
            return False

    def _maybe_autostart_trade_bridge(self) -> None:
        eb_dir = os.path.join(self.trade_session_dir, "EBWebView")
        if os.path.isdir(eb_dir) and not self._is_trade_bridge_alive():
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--trade-bridge", str(self.trade_port), self.trade_session_dir, "0"]
            else:
                cmd = [sys.executable, os.path.abspath(__file__), "--trade-bridge", str(self.trade_port), self.trade_session_dir, "0"]
            self.trade_proc = subprocess.Popen(cmd)
            self.lbl_trade_status.configure(text="PoE Trade: uruchamianie sesji w tle...", text_color="#f1c40f")
            self.root.after(2500, self._check_trade_bridge_status)

    def _check_trade_bridge_status(self) -> None:
        def worker():
            alive = self._is_trade_bridge_alive()
            def _upd():
                if hasattr(self, "lbl_trade_status"):
                    if alive:
                        self.lbl_trade_status.configure(text="● PoE Trade: Aktywne", text_color=THEME["TIER_A"])
                    else:
                        self.lbl_trade_status.configure(text="● PoE Trade: niepołączono", text_color=THEME["TEXT_MUTED"])
                if alive and hasattr(self, "lbl_hdr_status"):
                    self.lbl_hdr_status.configure(text_color=THEME["TIER_A"])
            self.root.after(0, _upd)
        threading.Thread(target=worker, daemon=True).start()

    def _open_trade_login(self) -> None:
        if self._is_trade_bridge_alive():
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.trade_port}/show", timeout=2)
                return
            except Exception:
                pass

        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--trade-bridge", str(self.trade_port), self.trade_session_dir, "1"]
        else:
            cmd = [sys.executable, os.path.abspath(__file__), "--trade-bridge", str(self.trade_port), self.trade_session_dir, "1"]

        self.trade_proc = subprocess.Popen(cmd)
        if hasattr(self, "lbl_trade_status"):
            self.lbl_trade_status.configure(text="● PoE Trade: otwarte (zaloguj się i zamknij okno)", text_color=THEME["TIER_A"])
        if hasattr(self, "lbl_hdr_status"):
            self.lbl_hdr_status.configure(text_color=THEME["TIER_A"])
        self._log("Otwarto okno logowania PoE Trade — po zalogowaniu zamknij je (schowa się w tle).")

    def _set_github_repo(self) -> str | None:
        cur = self.cfg.get("github_repo", "")
        repo = simpledialog.askstring(
            "Repozytorium GitHub",
            "Podaj adres repozytorium w formacie: nick/nazwa-repo\n(np. milooox/poe2-helper):",
            initialvalue=cur,
            parent=self.root,
        )
        if repo is None:
            return None
        repo = repo.strip().replace("https://github.com/", "").strip("/")
        if "/" not in repo:
            messagebox.showerror("Błąd", "Niepoprawny format. Użyj: nick/nazwa-repo")
            return None
        self.cfg["github_repo"] = repo
        self._save_config()
        self._log(f"[Updater] Ustawiono repozytorium: {repo}")
        return repo

    @staticmethod
    def _parse_ver(v: str) -> tuple[int, ...]:
        return updater.parse_ver(v)

    def _show_changelog(self) -> None:
        ChangelogWindow(self.root, APP_VERSION, RELEASE_NOTES_V105)

    def _auto_check_update_loop(self) -> None:
        if not self._closing_event.is_set() and not getattr(self, "updating_app", False):
            self._check_update_async(silent=True)
        if not self._closing_event.is_set():
            self.root.after(900000, self._auto_check_update_loop)

    def _check_update_async(self, silent: bool = False) -> None:
        if getattr(self, "updating_app", False):
            return
        repo = (self.cfg.get("github_repo") or DEFAULT_GITHUB_REPO).strip()
        if not silent:
            self._log(f"[Updater] Sprawdzanie aktualizacji w github.com/{repo}...")

        def worker():
            try:
                tag, dl_url = updater.fetch_latest_release(repo, APP_VERSION)
                if not tag or not dl_url:
                    if not silent:
                        self.root.after(0, lambda: messagebox.showinfo("Aktualizacja", f"Masz już najnowszą wersję (v{APP_VERSION})."))
                    return

                def on_found():
                    if getattr(self, "updating_app", False):
                        return
                    if hasattr(self, "btn_update_hdr"):
                        self.btn_update_hdr.configure(state="normal", text=f"🔄 Aktualizuj ({tag})")
                        self.btn_update_hdr.pack(side="left", padx=(0, 8), before=self.lbl_hdr_status)
                    if not silent:
                        if messagebox.askyesno("Dostępna aktualizacja", f"Dostępna nowa wersja {tag} (obecna: v{APP_VERSION}).\nPobrać i zaktualizować teraz?"):
                            threading.Thread(target=lambda: self._download_and_apply_update(dl_url, tag), daemon=True).start()

                self.root.after(0, on_found)
            except Exception as e:
                if not silent:
                    self.root.after(0, lambda err=str(e): messagebox.showerror("Błąd aktualizacji", f"Nie udało się sprawdzić aktualizacji:\n{err}"))

        threading.Thread(target=worker, daemon=True).start()

    def _download_and_apply_update(self, dl_url: str, tag: str) -> None:
        if getattr(self, "updating_app", False):
            return
        self.updating_app = True

        def _set_btn_updating():
            if hasattr(self, "btn_update_hdr"):
                self.btn_update_hdr.configure(state="disabled", text="⏳ Aktualizowanie...")
                self.btn_update_hdr.pack(side="left", padx=(0, 8), before=self.lbl_hdr_status)

        self.root.after(0, _set_btn_updating)
        try:
            self.root.after(0, lambda: self._log(f"[Updater] Pobieranie {tag}..."))
            updater.download_and_prepare_update(self.app_dir, dl_url, __file__)
            self.root.after(200, self._quit)
        except Exception as e:
            self.updating_app = False

            def _restore_btn():
                if hasattr(self, "btn_update_hdr"):
                    self.btn_update_hdr.configure(state="normal", text=f"🔄 Aktualizuj ({tag})")
                messagebox.showerror("Błąd aktualizacji", f"Nie udało się pobrać/zainstalować:\n{e}")

            self.root.after(0, _restore_btn)

    @staticmethod
    def _extract_trade_query(raw_text: str) -> tuple[str, int, int | None]:
        t_clean = raw_text.strip()
        qty_m = re.match(r"^(\d+)\s*[x×]\s*(.+)$", t_clean, re.IGNORECASE)
        qty = int(qty_m.group(1)) if qty_m else 1
        q = qty_m.group(2).strip() if qty_m else t_clean
        # Rozdzielamy sklejone słowa OCR typu 'PrismaticAlloy' -> 'Prismatic Alloy'
        q = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", q)
        q = re.sub(r"\s+", " ", q).strip()
        gem_lvl = None
        gm = re.match(r"^(?:Skill|Spirit|Support)\s*(?:Level|Lvl)\s*(\d+)\s*:\s*(.+)$", q, re.IGNORECASE)
        if gm:
            gem_lvl = int(gm.group(1))
            q = gm.group(2).strip()
        else:
            gm2 = re.match(r"^(?:Skill|Spirit|Support)\s*:\s*(.+)$", q, re.IGNORECASE)
            if gm2:
                q = gm2.group(1).strip()
        return q, qty, gem_lvl

    @staticmethod
    def _clean_trade_query(raw_text: str) -> tuple[str, int]:
        q, qty, _ = PoE2HelperApp._extract_trade_query(raw_text)
        return q, qty

    def _open_scan_logs(self) -> None:
        os.makedirs(self.scan_logs_dir, exist_ok=True)
        try:
            os.startfile(self.scan_logs_dir)
        except Exception as e:
            self._log(f"[Logi] Nie udało się otworzyć folderu: {e}")

    def _query_trade_bridge(self, item_name: str, diag_out: list[str] | None = None, gem_lvl: int | None = None) -> tuple[float, str] | None:
        if not self._is_trade_bridge_alive():
            if diag_out is not None:
                diag_out.append(f"TradeBridge offline dla '{item_name}'")
            return None
        nkey = f"{item_name.lower().strip()}|lvl={gem_lvl or 0}"
        now = time.time()
        if nkey in self.trade_cache and now - self.trade_cache[nkey][0] < 900:
            _, dval, pstr = self.trade_cache[nkey]
            if diag_out is not None:
                diag_out.append(f"TradeCache '{item_name}' -> {pstr}")
            return dval, pstr

        try:
            q = urllib.parse.quote(item_name)
            url = f"http://127.0.0.1:{self.trade_port}/lookup?q={q}"
            if gem_lvl is not None and gem_lvl > 0:
                url += f"&gem_lvl={int(gem_lvl)}"
            with urllib.request.urlopen(url, timeout=12) as r:
                data = json.loads(r.read().decode("utf-8"))
            if data.get("error"):
                if diag_out is not None:
                    diag_out.append(f"Trade ERR '{item_name}': {data.get('error')} | {data.get('detail', '')}")
                return None
            prices = data.get("prices") or []
            if not prices:
                if diag_out is not None:
                    diag_out.append(f"Trade 0 ofert '{item_name}' (total={data.get('total', 0)})")
                return None
            p = prices[0]
            div_val = self.market.trade_price_to_div(float(p["amount"]), str(p["currency"]))
            pstr = self.market.format_price(div_val)
            self.trade_cache[nkey] = (now, div_val, pstr)
            self._save_trade_cache()
            if diag_out is not None:
                diag_out.append(f"Trade OK '{item_name}': {p['amount']} {p['currency']} -> {pstr} (total={data.get('total', 0)})")
            return div_val, pstr
        except Exception as e:
            if diag_out is not None:
                diag_out.append(f"Trade EXC '{item_name}': {e}")
            return None

    # ==================== EKSPEDYCJA & SKANER RUN ====================
    def _build_exp_overlay_window(self) -> None:
        self.exp_ov = tk.Toplevel(self.root)
        self.exp_ov.overrideredirect(True)
        self.exp_ov.attributes("-topmost", True)
        self.exp_ov.attributes("-alpha", 0.92)
        self.exp_ov.configure(bg="#010101")
        self.exp_ov.attributes("-transparentcolor", "#010101")

        self.exp_canvas = tk.Canvas(self.exp_ov, bg="#010101", highlightthickness=0)
        self.exp_canvas.pack(fill="both", expand=True)
        self.exp_ov.update_idletasks()
        self.exp_hwnd = ctypes.windll.user32.GetParent(self.exp_ov.winfo_id())
        set_click_through(self.exp_hwnd, True)
        self.exp_ov.withdraw()

    def _hide_exp_overlay(self) -> None:
        self.exp_ov_visible = False
        if self.exp_watch_id:
            try:
                self.root.after_cancel(self.exp_watch_id)
            except Exception:
                pass
            self.exp_watch_id = None
        if self.exp_hide_after_id:
            try:
                self.root.after_cancel(self.exp_hide_after_id)
            except Exception:
                pass
            self.exp_hide_after_id = None
        self.exp_ov.withdraw()

    def _watch_exp_window_close(self) -> None:
        if not self.exp_ov_visible or self.exp_ref_thumb is None or self.exp_ref_bbox is None:
            return
        try:
            cur_im = ImageGrab.grab(bbox=self.exp_ref_bbox, all_screens=True).convert("L").resize((64, 64), Image.Resampling.BILINEAR)
            cur = np.asarray(cur_im, dtype=np.float32)
            ref = self.exp_ref_thumb
            c_n = cur - cur.mean()
            r_n = ref - ref.mean()
            denom = float(np.sqrt(np.sum(c_n ** 2)) * np.sqrt(np.sum(r_n ** 2)))
            corr = float(np.sum(c_n * r_n) / denom) if denom > 1e-6 else 0.0
            if corr < 0.62:
                self._hide_exp_overlay()
                self._log("[Ekspedycja] Wykryto zamknięcie okna Ekspedycji — ukryto nakładkę.")
                return
        except Exception:
            pass
        if self.exp_ov_visible:
            self.exp_watch_id = self.root.after(450, self._watch_exp_window_close)

    def _save_hotkey(self) -> None:
        self.cfg["exp_hotkey"] = self.var_hotkey.get()
        self._save_config()

    def _select_exp_area(self) -> None:
        RegionSelector(self.root, "Zaznacz okno Ekspedycji / Runeshape / Sklepu", self._on_exp_selected)

    def _on_exp_selected(self, bbox: tuple[int, int, int, int]) -> None:
        self.cfg["exp_bbox"] = list(bbox)
        self._save_config()

    def _capture_new_rune(self) -> None:
        RegionSelector(self.root, "Zaznacz dokładnie jeden kwadracik runy", self._on_new_rune_captured)

    def _on_new_rune_captured(self, bbox: tuple[int, int, int, int]) -> None:
        img = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
        name = simpledialog.askstring("Nazwa runy", "Podaj nazwę runy (np. Opulent, Power, Bond, Oath):", parent=self.root)
        if not name or not name.strip():
            return
        clean_name = re.sub(r"[^a-zA-Z0-9_-]", "", name.strip())
        if not clean_name:
            return
        save_path = os.path.join(self.runes_dir, f"{clean_name}.png")
        img.save(save_path)
        self.rune_templates = self._load_rune_templates()
        if hasattr(self, "lbl_rune_cnt"):
            self.lbl_rune_cnt.configure(text=f"Wzorce run: {len(self.rune_templates)}")
        self._log(f"Dodano symbol runy '{clean_name}'.")

    def _load_trade_cache(self) -> dict[str, tuple[float, float, str]]:
        if not os.path.isfile(self.trade_cache_path):
            return {}
        try:
            with open(self.trade_cache_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            now = time.time()
            return {
                k: (float(v[0]), float(v[1]), str(v[2]))
                for k, v in raw.items()
                if isinstance(v, list) and len(v) == 3 and now - float(v[0]) < 1800
            }
        except Exception:
            return {}

    def _save_trade_cache(self) -> None:
        try:
            now = time.time()
            clean = {k: list(v) for k, v in self.trade_cache.items() if now - v[0] < 1800}
            with open(self.trade_cache_path, "w", encoding="utf-8") as f:
                json.dump(clean, f)
        except Exception:
            pass

    def _load_stash_cache(self) -> tuple[str, list[str]] | None:
        if not os.path.isfile(self.stash_cache_path):
            return None
        try:
            with open(self.stash_cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return str(data.get("summary", "")), list(data.get("lines", []))
        except Exception:
            return None

    def _save_stash_cache(self, summary: str, lines: list[str]) -> None:
        self.last_stash_scan = (summary, lines)
        try:
            with open(self.stash_cache_path, "w", encoding="utf-8") as f:
                json.dump({"ts": time.time(), "summary": summary, "lines": lines}, f, ensure_ascii=False)
        except Exception:
            pass

    def _auto_refresh_market_loop(self) -> None:
        fresh, cnt = self.market.load_cache(self.market_cache_path, max_age_sec=900.0)
        if fresh and cnt > 0:
            self._update_market_labels(f"poe.ninja (cache): {cnt} itemów")
        else:
            self._refresh_market_async()
        self.root.after(900000, self._auto_refresh_market_loop)

    def _update_market_labels(self, msg: str) -> None:
        if hasattr(self, "lbl_market"):
            self.lbl_market.configure(text=msg)
        if hasattr(self, "lbl_mkt_chaos"):
            self.lbl_mkt_chaos.configure(text=f"{self.market.chaos_per_div:.1f} ch")
            self.lbl_mkt_exalted.configure(text=f"{self.market.ex_per_div:.0f} ex")
            ex_per_c = self.market.ex_per_div / max(1.0, self.market.chaos_per_div)
            self.lbl_mkt_divine.configure(text=f"{ex_per_c:.1f} ex")
        if hasattr(self, "lbl_hdr_status"):
            self.lbl_hdr_status.configure(text_color=THEME["TIER_A"])

    def _refresh_market_async(self) -> None:
        self.lbl_market.configure(text="Pobieranie cen z poe.ninja...")
        def worker():
            try:
                count = self.market.refresh()
                self.market.save_cache(self.market_cache_path)
                msg = f"poe.ninja: {count} itemów załadowanych"
                self.root.after(0, lambda m=msg: self._update_market_labels(m))
                self.root.after(0, lambda m=msg: self._log(f"[Rynek] {m}"))
            except Exception as e:
                _fresh, cnt = self.market.load_cache(self.market_cache_path, max_age_sec=86400 * 7)
                if cnt > 0:
                    self.root.after(0, lambda: self._update_market_labels(f"poe.ninja (offline cache): {cnt} itemów"))
                else:
                    self.root.after(0, lambda err=str(e): self.lbl_market.configure(text=f"Błąd pobierania: {err}"))
        threading.Thread(target=worker, daemon=True).start()

    def _get_ocr(self):
        with self.ocr_lock:
            if self.ocr_engine is None:
                from rapidocr_onnxruntime import RapidOCR
                self.ocr_engine = RapidOCR()
            return self.ocr_engine

    def _get_scanner(self) -> RuneScanner:
        if not hasattr(self, "rune_scanner"):
            self.rune_scanner = RuneScanner(
                getattr(self, "runes_dir", os.path.join(get_app_dir(), "runes")),
                threshold=float(self.cfg.get("rune_threshold", 0.62)),
            )
        self.rune_scanner.threshold = float(self.cfg.get("rune_threshold", 0.62))
        if hasattr(self, "rune_templates") and self.rune_templates is not None:
            self.rune_scanner.templates = self.rune_templates
        return self.rune_scanner

    def _detect_rune_tiles_in_row(
        self,
        grab: Image.Image,
        text_rect: tuple[int, int, int, int],
        fixed_grid: tuple[int, int, int] | None = None,
    ) -> list[dict]:
        return self._get_scanner().detect_tiles_in_row(grab, text_rect, fixed_grid=fixed_grid)

    def _detect_rune_rows_with_consensus(self, grab: Image.Image, rects: list[tuple[int, int, int, int]]) -> list[list[dict]]:
        return self._get_scanner().detect_rows_with_consensus(grab, rects)

    def _match_rune_tile(self, tile_arr: np.ndarray) -> tuple[str | None, float, str | None]:
        return self._get_scanner().match_tile(tile_arr)

    def _show_exp_loader(self, bbox: tuple[int, int, int, int]) -> None:
        x1, y1, _x2, _y2 = bbox
        self.exp_ov.geometry(f"156x30+{x1 + 10}+{y1 + 8}")
        try:
            self.exp_ov.attributes("-alpha", 0.90)
        except Exception:
            pass
        self.exp_canvas.delete("all")
        self.exp_canvas.create_rectangle(1, 1, 154, 28, fill=THEME["BG_ROOT"], outline="#2B3245")
        self.exp_canvas.create_rectangle(1, 1, 5, 28, fill=THEME["TIER_S"], outline=THEME["TIER_S"])
        self.exp_canvas.create_text(13, 14, text="⏳ Skanowanie...", fill=THEME["TIER_S"], anchor="w", font=("Segoe UI Semibold", 9))
        self.exp_ov.deiconify()
        set_click_through(self.exp_hwnd, True)
        self.exp_ov_visible = True

    def _trigger_exp_scan(self) -> None:
        if self.scanning_exp:
            return
        self.scanning_exp = True
        bbox = tuple(self.cfg["exp_bbox"])
        try:
            # Ukrywamy nakładkę przed zrzutem, żeby skaner nie czytał własnych etykiet
            self.exp_ov.withdraw()
            self.root.update_idletasks()
            time.sleep(0.05)
            grab = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
            self.exp_ref_thumb = np.asarray(grab.convert("L").resize((64, 64), Image.Resampling.BILINEAR), dtype=np.float32)
            self.exp_ref_bbox = bbox
        except Exception as e:
            self._log(f"[Ekspedycja Błąd] {e}")
            self.scanning_exp = False
            return

        self._show_exp_loader(bbox)
        self._log("Skanowanie Ekspedycji, Run i PoE Trade...")

        def worker():
            try:
                t0 = time.perf_counter()
                ocr = self._get_ocr()
                arr = np.asarray(grab)
                res, _ = ocr(arr)
                t_ocr = time.perf_counter()
                priced = []
                unknown = []
                rune_boxes = []
                trade_alive = self._is_trade_bridge_alive()
                diag_lines = [
                    f"=== SKAN {time.strftime('%Y-%m-%d %H:%M:%S')} | bbox={bbox} | trade_alive={trade_alive} | wzorce={len(self.rune_templates)} ==="
                ]

                valid_rows = []
                for box, txt, score in (res or []):
                    if score < 0.55:
                        continue
                    t_clean = txt.strip()
                    t_low = t_clean.lower()
                    # Ignorujemy nagłówki, czat z gry oraz etykiety cenowe
                    if (
                        len(t_clean) < 5
                        or any(h in t_low for h in ["runeshape", "rumeshape", "combination", "cowbination", "undiscovered", "search", "nie rozpoznano", "best:", "wts ", "wtb ", "selling ", "buying "])
                        or t_clean.startswith(("$", "#", "@", "%", "&"))
                        or re.match(r"^\d+(\.\d+)?\s*(ex|chaos|div)$", t_low)
                    ):
                        continue

                    xs = [p[0] for p in box]
                    ys = [p[1] for p in box]
                    rect = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
                    valid_rows.append((score, t_clean, t_low, rect))

                all_row_tiles = self._detect_rune_rows_with_consensus(grab, [vr[3] for vr in valid_rows])
                for (score, t_clean, t_low, rect), row_tiles in zip(valid_rows, all_row_tiles):
                    rune_boxes.extend(row_tiles)

                    info = self.market.parse_and_price_line(t_clean)
                    if info:
                        info["rect"] = rect
                        priced.append(info)
                        diag_lines.append(f"OCR [{score:.2f}] '{t_clean}' -> poe.ninja: {info['price_str']} ({info['category']})")
                    elif t_low.replace(" ", "") in ("uniquejewellery", "uniquearmour", "uniqueweapon", "uniqueitem", "rareuniqueitem", "unique", "currency", "gems", "runes", "verisiumpile"):
                        unknown.append({"kind": "category", "name": t_clean, "price_str": "Surowiec / Kat.", "category": "Kategoria", "total_div": -1.0, "rect": rect})
                        diag_lines.append(f"OCR [{score:.2f}] '{t_clean}' -> Kategoria nagrody")
                    else:
                        clean_q, qty, gem_lvl = self._extract_trade_query(t_clean)
                        t_res = self._query_trade_bridge(clean_q, diag_lines, gem_lvl=gem_lvl) if trade_alive else None
                        if t_res:
                            unit_div, _ = t_res
                            tot_div = unit_div * qty
                            priced.append({
                                "kind": "trade_priced",
                                "name": clean_q,
                                "qty": qty,
                                "total_div": tot_div,
                                "price_str": self.market.format_price(tot_div),
                                "category": "PoE Trade (live)",
                                "rect": rect,
                            })
                            time.sleep(0.15)
                        else:
                            unknown.append({"kind": "trade", "name": t_clean, "price_str": "Sprawdź Trade", "category": "Rynek / Trade", "total_div": -1.0, "rect": rect})
                            diag_lines.append(f"OCR [{score:.2f}] '{t_clean}' -> BRAK CENY (Rynek / Trade)")

                t_done = time.perf_counter()
                diag_lines.append(
                    f"--- TIMING: OCR={(t_ocr - t0)*1000:.0f}ms | Total={(t_done - t0)*1000:.0f}ms | priced={len(priced)} | runes={len(rune_boxes)} ---"
                )
                if self.local_debug:
                    try:
                        sdir = os.path.join(self.app_dir, "scan_logs")
                        os.makedirs(sdir, exist_ok=True)
                        ts = time.strftime("%Y%m%d_%H%M%S")
                        grab.save(os.path.join(sdir, f"exp_{ts}.png"))
                        with open(os.path.join(sdir, "scan_debug.log"), "a", encoding="utf-8") as lf:
                            lf.write("\n".join(diag_lines) + "\n\n")
                    except Exception:
                        pass

                priced.sort(key=lambda x: x["total_div"], reverse=True)
                self.root.after(0, lambda: self._show_exp_results(bbox, priced, unknown, rune_boxes, trade_alive))
            except Exception as e:
                self.root.after(0, self._hide_exp_overlay)
                self.root.after(0, lambda err=str(e): self._log(f"[Ekspedycja Błąd] {err}"))
            finally:
                self.scanning_exp = False

        threading.Thread(target=worker, daemon=True).start()

    def _show_exp_results(self, bbox: tuple[int, int, int, int], priced: list[dict], unknown: list[dict], rune_boxes: list[dict], trade_alive: bool) -> None:
        if trade_alive:
            if hasattr(self, "lbl_trade_status"):
                self.lbl_trade_status.configure(text="● PoE Trade: Aktywne", text_color=THEME["TIER_A"])
            if hasattr(self, "lbl_hdr_status"):
                self.lbl_hdr_status.configure(text_color=THEME["TIER_A"])

        rec_cnt = sum(1 for rb in rune_boxes if rb["name"])
        unrec_cnt = sum(1 for rb in rune_boxes if not rb["name"])
        if hasattr(self, "lbl_exp_summary"):
            best_txt = f" | Najlepsza: {priced[0]['name']} ({priced[0]['price_str']})" if priced else ""
            self.lbl_exp_summary.configure(text=f"Wyceniono: {len(priced)} pozycji{best_txt}  •  Runy: {rec_cnt} ok, {unrec_cnt} nierozpoznanych")

        if hasattr(self, "tree"):
            for row in self.tree.get_children():
                self.tree.delete(row)
            for item in priced + unknown:
                label = f"{item['qty']}x {item['name']}" if item.get("qty", 1) > 1 else item["name"]
                self.tree.insert("", "end", values=(label, item["price_str"], item["category"]))
            for rb in rune_boxes:
                if rb["name"]:
                    tier_info = EXPEDITION_RUNE_TIERS.get(rb["name"].lower(), ("RUNA", THEME["TIER_B"], ""))
                    self.tree.insert("", "end", values=(f"Runa: {rb['name']}", tier_info[0], f"Symbol ({rb['score']:.2f})"))
            if unrec_cnt > 0:
                self.tree.insert("", "end", values=(f"Nie rozpoznano ({unrec_cnt}x symbol runy)", "Nie rozpoznano", "Użyj 'Dodaj symbol runy'"))

        if not priced and not unknown and not rune_boxes:
            self._log("[Ekspedycja] Nic nie rozpoznano w zaznaczonym obszarze.")
            return

        x1, y1, x2, y2 = bbox
        w, h = x2 - x1, y2 - y1
        self.exp_ov.geometry(f"{w}x{h}+{x1}+{y1}")
        try:
            self.exp_ov.attributes("-alpha", 0.90)
        except Exception:
            pass
        self.exp_canvas.delete("all")

        for idx, item in enumerate(priced):
            rx1, ry1, rx2, ry2 = item["rect"]
            is_best = (idx == 0)
            bar_col = THEME["TIER_S"] if is_best else THEME["TIER_A"]
            tag = f"★ {item['price_str']}" if is_best else item["price_str"]
            self.exp_canvas.create_rectangle(rx1 - 3, ry1 - 2, rx2 + 3, ry2 + 2, outline=bar_col, width=2 if is_best else 1)
            tx = max(4, rx1)
            ty = max(12, ry1 - 13)
            pill_w = max(56, len(tag) * 7 + 16)
            self.exp_canvas.create_rectangle(tx, ty - 9, tx + pill_w, ty + 9, fill=THEME["BG_ROOT"], outline="#2B3245")
            self.exp_canvas.create_rectangle(tx, ty - 9, tx + 4, ty + 9, fill=bar_col, outline=bar_col)
            self.exp_canvas.create_text(tx + 9, ty, text=tag, fill=THEME["TEXT_MAIN"] if not is_best else THEME["TIER_S"], anchor="w", font=("Segoe UI Semibold", 9))

        for rb in rune_boxes:
            bx1, by1, bx2, by2 = rb["rect"]
            if rb["name"]:
                tier_info = EXPEDITION_RUNE_TIERS.get(rb["name"].lower(), ("RUNA", THEME["TIER_A"], ""))
                color = tier_info[1]
                rtag = f"{rb['name']}"
                pill_w = max(40, len(rtag) * 6 + 14)
                self.exp_canvas.create_rectangle(bx1, by1, bx2, by2, outline=color, width=2)
                self.exp_canvas.create_rectangle(bx1, by2 + 1, bx1 + pill_w, by2 + 16, fill=THEME["BG_ROOT"], outline="#2B3245")
                self.exp_canvas.create_rectangle(bx1, by2 + 1, bx1 + 4, by2 + 16, fill=color, outline=color)
                self.exp_canvas.create_text(bx1 + 8, by2 + 8, text=rtag, fill=THEME["TEXT_MAIN"], anchor="w", font=("Segoe UI Semibold", 7))
            else:
                self.exp_canvas.create_rectangle(bx1, by1, bx2, by2, outline="#e67e22", width=1)
                self.exp_canvas.create_rectangle(bx1, by1, bx1 + 13, by1 + 13, fill=THEME["BG_ROOT"], outline="#e67e22")
                self.exp_canvas.create_text(bx1 + 6, by1 + 6, text="?", fill="#e67e22", anchor="center", font=("Segoe UI Semibold", 7))

        self.exp_ov.deiconify()
        set_click_through(self.exp_hwnd, True)
        self.exp_ov_visible = True
        if self.exp_watch_id:
            try:
                self.root.after_cancel(self.exp_watch_id)
            except Exception:
                pass
        self.exp_watch_id = self.root.after(500, self._watch_exp_window_close)

        if self.exp_hide_after_id:
            self.root.after_cancel(self.exp_hide_after_id)
            self.exp_hide_after_id = None
        if not self.cfg.get("exp_pin", False):
            sec = int(self.cfg.get("exp_overlay_sec", 8))
            self.exp_hide_after_id = self.root.after(sec * 1000, self._hide_exp_overlay)

        self._log(f"[Ekspedycja] Wyceniono: {len(priced)} | Runy: {rec_cnt} ok, {unrec_cnt} nie rozpoznano.")

    def _open_selected_on_trade(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        if not vals:
            return
        name = re.sub(r"^(\d+x\s+|Runa:\s+)", "", str(vals[0])).strip()
        self.root.clipboard_clear()
        self.root.clipboard_append(name)
        webbrowser.open("https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast")
        self._log(f"Skopiowano '{name}' i otwarto PoE 2 Trade (wklej Ctrl+V).")

    def _toggle_exp_auto_scan(self) -> None:
        self.cfg["exp_auto_scan"] = bool(self.var_exp_auto_scan.get())
        self._save_config()

    def _poll_exp_auto_scan(self) -> None:
        try:
            if (
                self.cfg.get("exp_auto_scan", True)
                and self._is_module_enabled("exp")
                and not self.scanning_exp
                and not self.exp_ov_visible
                and not self.exp_auto_checking
                and is_poe2_foreground()
            ):
                bbox = tuple(self.cfg.get("exp_bbox") or [])
                if len(bbox) == 4 and bbox[2] - bbox[0] > 80 and bbox[3] - bbox[1] > 80:
                    x1, y1, x2, y2 = bbox
                    hdr_bbox = (x1, y1, x2, y1 + max(60, int((y2 - y1) * 0.16)))
                    self.exp_auto_checking = True

                    def worker():
                        try:
                            im = ImageGrab.grab(bbox=hdr_bbox, all_screens=True).convert("L")
                            arr = np.asarray(im, dtype=np.float32)
                            if arr.mean() < 68.0 or float((arr > 100.0).mean()) < 0.20:
                                self.exp_auto_scanned_open = False
                                return
                            if self.exp_auto_scanned_open:
                                return
                            ocr = self._get_ocr()
                            res, _ = ocr(np.asarray(im.convert("RGB")))
                            txt = " ".join(str(t) for _b, t, sc in (res or []) if sc >= 0.45).lower()
                            if any(k in txt for k in ("runeshape", "rumeshape", "combination", "cowbination")):
                                self.exp_auto_scanned_open = True
                                self.root.after(0, lambda: self._log("[Ekspedycja] Auto-skan wykrył okno Runeshape Combinations."))
                                self.root.after(0, self._trigger_exp_scan)
                        except Exception:
                            pass
                        finally:
                            self.exp_auto_checking = False

                    threading.Thread(target=worker, daemon=True).start()
        except Exception:
            pass
        if getattr(self, "hotkeys_active", False):
            self.root.after(900, self._poll_exp_auto_scan)

    def _toggle_exp_pin(self) -> None:
        self.cfg["exp_pin"] = not bool(self.var_exp_auto_hide.get())
        self._save_config()
        if self.cfg["exp_pin"] and self.exp_hide_after_id:
            self.root.after_cancel(self.exp_hide_after_id)
            self.exp_hide_after_id = None
        self._log(f"[Ekspedycja] Auto-ukrywanie nakładki: {'WYŁĄCZONE (przypięta)' if self.cfg['exp_pin'] else 'WŁĄCZONE'}")

    def _footer_keys_text(self) -> str:
        exp_hk = self.cfg.get("exp_hotkey", "F8")
        item_hk = self.cfg.get("item_hotkey", "Alt + F")
        return f"F10 / Shift+N: zamknij  •  {exp_hk}: skanuj  •  {item_hk}: wyceń item"

    def _start_hotkey_capture(self, target: str = "exp") -> None:
        if target == "exp" and hasattr(self, "btn_scan_now"):
            self.btn_scan_now.configure(text="⌨️ Naciśnij nowy klawisz...", fg_color=THEME["TIER_S"], text_color=THEME["BG_ROOT"])
        self.root.focus_force()

        def on_key(event):
            if event.keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
                return
            u32 = ctypes.windll.user32
            shift = bool((u32.GetAsyncKeyState(0x10) & 0x8000) or (event.state & 0x0001))
            alt = bool(
                (u32.GetAsyncKeyState(0x12) & 0x8000)
                or (u32.GetAsyncKeyState(0xA4) & 0x8000)
                or (u32.GetAsyncKeyState(0xA5) & 0x8000)
                or (event.state & 0x20000)
            )
            ralt = bool(u32.GetAsyncKeyState(0xA5) & 0x8000)
            ctrl = bool((u32.GetAsyncKeyState(0x11) & 0x8000) or (event.state & 0x0004))
            if ralt and not (u32.GetAsyncKeyState(0xA2) & 0x8000):
                ctrl = False
            vk = int(getattr(event, "keycode", 0) or 0)
            if vk == 0 and len(event.keysym) == 1 and event.keysym.isalnum():
                vk = ord(event.keysym.upper())
            parts = []
            if ctrl:
                parts.append("Ctrl")
            if alt:
                parts.append("Alt")
            if shift:
                parts.append("Shift")
            parts.append(event.keysym.upper() if len(event.keysym) == 1 else event.keysym)
            label = " + ".join(parts)
            if target == "item":
                self.cfg["item_hotkey"] = label
                self.cfg["item_hotkey_spec"] = [vk, shift, alt, ctrl]
            elif target == "inv":
                self.cfg["inv_dump_hotkey"] = label
                self.cfg["inv_dump_hotkey_spec"] = [vk, shift, alt, ctrl]
                if hasattr(self, "btn_inv_dump"):
                    self.btn_inv_dump.configure(text=f"▶ Zrzuć EQ do Stasha ({label})")
                if hasattr(self, "lbl_inv_status"):
                    excl_cnt = len(self.cfg.get("inv_excluded_slots") or [])
                    self.lbl_inv_status.configure(text=f"Wykluczone sloty: {excl_cnt} • Otwórz Stash i naciśnij {label}")
            else:
                self.cfg["exp_hotkey"] = label
                self.cfg["exp_hotkey_spec"] = [vk, shift, alt, ctrl]
            self._save_config()
            if target == "exp" and hasattr(self, "btn_scan_now"):
                self.btn_scan_now.configure(
                    text=f"▶ Skanuj teraz ({label})",
                    fg_color=THEME["BTN_PRIMARY"], text_color=THEME["TEXT_MAIN"],
                )
            if hasattr(self, "lbl_footer_keys"):
                self.lbl_footer_keys.configure(text=self._footer_keys_text())
            self.root.unbind("<KeyPress>")
            self._log(f"[Skrót] Ustawiono skrót ({target}): {label} (vk={vk}, alt={alt}, ctrl={ctrl}, shift={shift})")

        self.root.bind("<KeyPress>", on_key)

    @staticmethod
    def _is_spec_pressed(u32, spec: list) -> bool:
        vk, need_shift, need_alt, need_ctrl = int(spec[0]), bool(spec[1]), bool(spec[2]), bool(spec[3])
        if not (u32.GetAsyncKeyState(vk) & 0x8000):
            return False
        if need_shift and not ((u32.GetAsyncKeyState(0x10) & 0x8000) or (u32.GetAsyncKeyState(0xA0) & 0x8000) or (u32.GetAsyncKeyState(0xA1) & 0x8000)):
            return False
        if need_alt and not ((u32.GetAsyncKeyState(0x12) & 0x8000) or (u32.GetAsyncKeyState(0xA4) & 0x8000) or (u32.GetAsyncKeyState(0xA5) & 0x8000)):
            return False
        if need_ctrl and not ((u32.GetAsyncKeyState(0x11) & 0x8000) or (u32.GetAsyncKeyState(0xA2) & 0x8000) or (u32.GetAsyncKeyState(0xA3) & 0x8000)):
            return False
        return True

    def _trigger_item_price_check(self) -> None:
        if not is_poe2_foreground():
            return
        u32 = ctypes.windll.user32
        # Zwolnij Alt i Shift przed wysłaniem Ctrl+C, żeby gra nie zignorowała skrótu
        for vk_rel in (0x12, 0xA4, 0xA5, 0x10, 0xA0, 0xA1):
            if u32.GetAsyncKeyState(vk_rel) & 0x8000:
                u32.keybd_event(vk_rel, 0, 2, 0)
        u32.keybd_event(0x11, 0, 0, 0)  # Ctrl down
        u32.keybd_event(0x43, 0, 0, 0)  # C down
        u32.keybd_event(0x43, 0, 2, 0)  # C up
        u32.keybd_event(0x11, 0, 2, 0)  # Ctrl up
        self.root.after(90, self._open_item_price_from_clipboard)

    def _open_item_price_from_clipboard(self) -> None:
        try:
            clip = self.root.clipboard_get()
        except Exception:
            return
        item = parse_poe2_clipboard(clip)
        if not item:
            return
        ninja_info = self.market.parse_and_price_line(item.base_type or item.name)
        if self._item_price_win and self._item_price_win.winfo_exists():
            self._item_price_win.destroy()
        self._item_price_win = ItemPriceWindow(self, item, ninja_info=ninja_info)

    def _price_item_on_trade_async(self, item, selected_mods: list[tuple[object, float | None]], callback) -> None:
        def worker():
            try:
                if not self._is_trade_bridge_alive():
                    self.root.after(0, lambda: callback("PoE Trade niepołączony — zaloguj się w ⚙️ Ustawienia.", "", False))
                    return
                if selected_mods and not self.stat_db.loaded:
                    with urllib.request.urlopen(f"http://127.0.0.1:{self.trade_port}/stats", timeout=10) as r:
                        sdata = json.loads(r.read().decode("utf-8"))
                    if isinstance(sdata, dict) and sdata.get("result"):
                        self.stat_db.load_from_trade_json(sdata)

                filters: list[tuple[str, float | None]] = []
                unmatched: list[str] = []
                for mod, mv in selected_mods:
                    sid = mod.stat_id or self.stat_db.match_mod(mod)
                    if sid:
                        filters.append((sid, mv))
                    else:
                        unmatched.append(mod.template)

                if selected_mods and not filters:
                    self.root.after(0, lambda u=list(unmatched): self._log(f"[PriceCheck] Brak dopasowań stat_id dla: {u}"))
                    self.root.after(0, lambda: callback("Nie udało się dopasować wybranych perków do PoE Trade.", "", False))
                    return

                payload = build_trade_query(item, filters)
                req = urllib.request.Request(
                    f"http://127.0.0.1:{self.trade_port}/search_raw",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=12) as r:
                    res = json.loads(r.read().decode("utf-8"))
                if res.get("error"):
                    err = str(res["error"])
                    self.root.after(0, lambda: callback(f"Błąd PoE Trade: {err}", "", False))
                    return
                prices = res.get("prices") or []
                total = int(res.get("total", 0) or 0)
                used_relaxed = False
                if not prices and filters and any(mv is not None and mv > 0 for _sid, mv in filters):
                    relaxed = [(sid, round(mv * 0.9, 1) if (mv is not None and mv > 0) else mv) for sid, mv in filters]
                    time.sleep(0.55)
                    req2 = urllib.request.Request(
                        f"http://127.0.0.1:{self.trade_port}/search_raw",
                        data=json.dumps(build_trade_query(item, relaxed)).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req2, timeout=12) as r2:
                        res2 = json.loads(r2.read().decode("utf-8"))
                    if not res2.get("error") and (res2.get("prices") or []):
                        prices = res2.get("prices") or []
                        total = int(res2.get("total", 0) or 0)
                        used_relaxed = True
                if not prices:
                    self.root.after(0, lambda: callback("Brak ofert (0 wyników) — odznacz część perków.", "", False))
                    return
                lines = []
                valid_prices = [p for p in prices if isinstance(p, dict) and p.get("amount") is not None and p.get("currency")]
                if not valid_prices:
                    self.root.after(0, lambda: callback("Brak ofert z podaną ceną.", "", False))
                    return
                for idx, p in enumerate(valid_prices[:6], 1):
                    dval = self.market.trade_price_to_div(float(p["amount"]), str(p["currency"]))
                    lines.append(f"#{idx}: {p['amount']} {p['currency']}  (≈ {self.market.format_price(dval)})")
                best_d = self.market.trade_price_to_div(float(valid_prices[0]["amount"]), str(valid_prices[0]["currency"]))
                pfx = "[-10% wymagania] " if used_relaxed else ""
                summary = f"{pfx}💰 Najniższa cena: {self.market.format_price(best_d)}  ({total} ofert)"
                self.root.after(0, lambda: callback(summary, "\n".join(lines), True))
            except Exception as e:
                self.root.after(0, lambda err=str(e): callback(f"Błąd zapytania: {err}", "", False))

        threading.Thread(target=worker, daemon=True).start()

    def _open_gear_optimizer(self) -> None:
        if getattr(self, "_gear_opt_win", None) and self._gear_opt_win.winfo_exists():
            self._gear_opt_win.focus_force()
            return
        from gear_optimizer_ui import GearOptimizerWindow
        self._gear_opt_win = GearOptimizerWindow(self)

    def _open_stash_scanner(self) -> None:
        if self._is_module_enabled("stash"):
            self._switch_tab("stash")
            self.root.focus_force()
            return
        if getattr(self, "_stash_win", None) and self._stash_win.winfo_exists():
            self._stash_win.focus_force()
            return
        self._stash_win = StashScannerWindow(self)

    def _start_stash_scan_from_tab(self) -> None:
        if getattr(self, "scanning_stash", False):
            return
        try:
            cnt = max(1, min(30, int(self.var_stash_tabs.get().strip() or "1")))
        except Exception:
            cnt = 1
        if hasattr(self, "btn_stash_start"):
            self.btn_stash_start.configure(state="disabled", text="⏳ Skanowanie... (Esc przerywa)")
        self._start_stash_scan(
            tabs_count=cnt,
            skip_gems=bool(self.var_stash_skip_gems.get()),
            skip_currency=bool(self.var_stash_skip_cur.get()),
            use_trade=bool(self.var_stash_use_trade.get()),
            min_waystone_tier=15 if bool(self.var_stash_only_t15.get()) else 1,
            on_progress=self._on_stash_tab_progress,
            on_done=self._on_stash_tab_done,
        )

    def _on_stash_tab_progress(self, msg: str) -> None:
        if hasattr(self, "lbl_stash_status"):
            self.lbl_stash_status.configure(text=msg, text_color=THEME["TIER_S"])

    def _on_stash_tab_done(self, total_str: str, lines: list[str]) -> None:
        if hasattr(self, "btn_stash_start"):
            self.btn_stash_start.configure(state="normal", text="▶ Skanuj otwarty Stash (F7 / Esc)")
        if hasattr(self, "lbl_stash_status"):
            self.lbl_stash_status.configure(text=total_str, text_color=THEME["TIER_A"])
        if hasattr(self, "stash_list_box"):
            self.stash_list_box.configure(state="normal")
            self.stash_list_box.delete("1.0", "end")
            self.stash_list_box.insert("end", "\n".join(lines) if lines else "Nie znaleziono wycenionych pozycji.")
            self.stash_list_box.configure(state="disabled")

    def _select_inv_area(self) -> None:
        RegionSelector(self.root, "Zaznacz siatkę Ekwipunku (12×5 slotów, bez wyposażenia)", self._on_inv_selected)

    def _on_inv_selected(self, bbox: tuple[int, int, int, int]) -> None:
        self.cfg["inv_bbox"] = list(bbox)
        self._save_config()
        self._log(f"[Stash/EQ] Ustawiono obszar Ekwipunku: {bbox}")

    def _get_inv_excluded_set(self) -> set[tuple[int, int]]:
        raw = self.cfg.get("inv_excluded_slots") or []
        out: set[tuple[int, int]] = set()
        for pair in raw:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                out.add((int(pair[0]), int(pair[1])))
        return out

    def _refresh_inv_grid(self) -> None:
        excl = self._get_inv_excluded_set()
        for (c, r), btn in getattr(self, "_inv_slot_btns", {}).items():
            if (c, r) in excl:
                btn.configure(bg=THEME["BTN_DANGER"], fg=THEME["TEXT_MAIN"], text="✕", activebackground=THEME["BTN_DANGER_HOVER"])
            else:
                btn.configure(bg=THEME["BG_CARD"], fg=THEME["TEXT_MUTED"], text="", activebackground=THEME["BG_HOVER"])
        if hasattr(self, "lbl_inv_status"):
            hk = str(self.cfg.get("inv_dump_hotkey", "F6"))
            self.lbl_inv_status.configure(
                text=f"Wykluczone sloty: {len(excl)} • Otwórz Stash i naciśnij {hk}",
                text_color=THEME["TEXT_MUTED"],
            )

    def _toggle_inv_excluded(self, col: int, row: int) -> None:
        excl = self._get_inv_excluded_set()
        if (col, row) in excl:
            excl.remove((col, row))
        else:
            excl.add((col, row))
        self.cfg["inv_excluded_slots"] = [list(p) for p in sorted(excl)]
        self._save_config()
        self._refresh_inv_grid()

    def _clear_inv_excluded(self) -> None:
        self.cfg["inv_excluded_slots"] = []
        self._save_config()
        self._refresh_inv_grid()

    def _trigger_inv_dump(self) -> None:
        if getattr(self, "dumping_inv", False) or getattr(self, "scanning_stash", False):
            return
        self.dumping_inv = True
        bbox = tuple(self.cfg.get("inv_bbox") or default_inv_bbox(self.sw, self.sh))
        excl = self._get_inv_excluded_set()

        def worker():
            u32 = ctypes.windll.user32
            ctrl_down = False
            try:
                if not is_poe2_foreground():
                    focus_poe2_window()
                    if self._closing_event.wait(0.25):
                        return
                for _sec in range(20):
                    if self._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000):
                        return
                    if is_poe2_foreground():
                        break
                    if self._closing_event.wait(0.1):
                        return
                if not is_poe2_foreground():
                    return

                grab = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
                pts = compute_inventory_dump_points(grab, bbox, excl)
                if not pts:
                    self.root.after(0, lambda: self.lbl_inv_status.configure(
                        text="Brak przedmiotów do zrzucenia (poza wykluczonymi).", text_color=THEME["ACCENT_GOLD"]
                    ) if hasattr(self, "lbl_inv_status") else None)
                    return

                self.root.after(0, lambda n=len(pts): self.lbl_inv_status.configure(
                    text=f"⏳ Zrzucanie {n} slotów do Stasha (Esc przerywa)...", text_color=THEME["TIER_S"]
                ) if hasattr(self, "lbl_inv_status") else None)

                u32.keybd_event(0x11, 0, 0, 0)  # Ctrl down
                ctrl_down = True
                moved = 0
                for _col, _row, cx, cy in pts:
                    if self._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000) or not is_poe2_foreground():
                        break
                    u32.SetCursorPos(int(cx), int(cy))
                    if self._closing_event.wait(0.018):
                        break
                    u32.mouse_event(0x0002, 0, 0, 0, 0)  # LMB down
                    u32.mouse_event(0x0004, 0, 0, 0, 0)  # LMB up
                    moved += 1
                    if self._closing_event.wait(0.025):
                        break

                self.root.after(0, lambda m=moved, t=len(pts): self.lbl_inv_status.configure(
                    text=f"✓ Przerzucono {m}/{t} slotów do Stasha.", text_color=THEME["TIER_A"]
                ) if hasattr(self, "lbl_inv_status") else None)
            finally:
                if ctrl_down:
                    try:
                        u32.keybd_event(0x11, 0, 2, 0)  # Ctrl up
                    except Exception:
                        pass
                self.dumping_inv = False

        threading.Thread(target=worker, daemon=True).start()

    def _select_stash_area(self) -> None:
        RegionSelector(self.root, "Zaznacz samą siatkę Stasha (bez nagłówków zakładek)", self._on_stash_selected)

    def _on_stash_selected(self, bbox: tuple[int, int, int, int]) -> None:
        self.cfg["stash_bbox"] = list(bbox)
        self._save_config()
        self._log(f"[Stash] Ustawiono obszar Stasha: {bbox}")

    def _read_clipboard_sync(self) -> str:
        ev = threading.Event()
        res = [""]
        def _grab():
            try:
                res[0] = self.root.clipboard_get()
            except Exception:
                res[0] = ""
            ev.set()
        self.root.after(0, _grab)
        ev.wait(timeout=0.5)
        return res[0]

    def _price_stash_item_on_trade(self, raw: str, trade_alive: bool, sleep_on_ok: float = 1.25) -> tuple[float | None, str | None, str]:
        """Wycenia pojedynczy Unique / Rare / Jewel / Tablet ze Stasha przez PoE Trade (z cache i ochroną przed 429)."""
        if not trade_alive:
            return None, None, "trade_offline"
        item = parse_poe2_clipboard(raw)
        if not item:
            return None, None, "nie_item"
        rl = item.rarity.lower()
        if rl not in ("unique", "rare", "magic"):
            return None, None, "normal_baza"
        if rl == "unique":
            ckey = f"u:{item.name}:{item.base_type}"
        else:
            mods_sig = "|".join(f"{m.template}:{m.min_val}" for m in item.mods if m.selected)
            if not mods_sig:
                return None, None, "brak_perkow"
            ckey = f"r:{item.item_class}:{mods_sig}"

        now = time.time()
        if ckey in self.trade_cache and now - self.trade_cache[ckey][0] < 1800:
            _, dval, pstr = self.trade_cache[ckey]
            return dval, pstr, "cache"

        if rl != "unique" and not self.stat_db.loaded:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.trade_port}/stats", timeout=10) as r:
                    sdata = json.loads(r.read().decode("utf-8"))
                if isinstance(sdata, dict) and sdata.get("result"):
                    self.stat_db.load_from_trade_json(sdata)
            except Exception:
                return None, None, "stats_err"

        filters: list[tuple[str, float | None]] = []
        if rl != "unique":
            for m in item.mods:
                if not m.selected:
                    continue
                sid = m.stat_id or self.stat_db.match_mod(m)
                if sid:
                    filters.append((sid, m.min_val))
            if not filters:
                return None, None, "brak_stat_id"

        payload = build_trade_query(item, filters)
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{self.trade_port}/search_raw",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                res = json.loads(r.read().decode("utf-8"))
            err_txt = str(res.get("error", ""))
            if "429" in err_txt:
                return None, None, "429_limit"
            if err_txt:
                return None, None, "trade_err"
            prices = [p for p in (res.get("prices") or []) if isinstance(p, dict) and p.get("amount") is not None and p.get("currency")]
            if not prices and rl != "unique" and any(mv is not None and mv > 0 for _sid, mv in filters):
                relaxed = [(sid, round(mv * 0.9, 1) if (mv is not None and mv > 0) else mv) for sid, mv in filters]
                if self._closing_event.wait(0.6):
                    return None, None, "aborted"
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{self.trade_port}/search_raw",
                    data=json.dumps(build_trade_query(item, relaxed)).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=10) as r2:
                    res2 = json.loads(r2.read().decode("utf-8"))
                err2 = str(res2.get("error", ""))
                if "429" in err2:
                    return None, None, "429_limit"
                if not err2:
                    prices = [p for p in (res2.get("prices") or []) if isinstance(p, dict) and p.get("amount") is not None and p.get("currency")]
            if not prices:
                if sleep_on_ok > 0:
                    time.sleep(min(sleep_on_ok, 1.0))
                return None, None, "0_ofert"
            dval = self.market.trade_price_to_div(float(prices[0]["amount"]), str(prices[0]["currency"]))
            pstr = self.market.format_price(dval)
            self.trade_cache[ckey] = (now, dval, pstr)
            self._save_trade_cache()
            if sleep_on_ok > 0:
                time.sleep(sleep_on_ok)
            return dval, pstr, "ok"
        except Exception:
            return None, None, "exc"

    def _save_stash_retry_queue(self, queue_items: list[dict]) -> None:
        try:
            with open(self.stash_retry_path, "w", encoding="utf-8") as f:
                json.dump(queue_items, f, ensure_ascii=False)
        except Exception:
            pass

    def _format_stash_report(
        self,
        totals: dict[str, dict],
        unpriced: list[str],
        reasons: dict[str, int],
        prefix: str = "",
        valuable_locs: list[tuple[float, str]] | None = None,
    ) -> tuple[str, list[str]]:
        sum_div = sum(v["div"] for v in totals.values())
        sorted_items = sorted(totals.items(), key=lambda kv: kv[1]["div"], reverse=True)
        lines = [
            f"{v['qty']:>4}x {k:<32} {self.market.format_price(v['div'])}"
            for k, v in sorted_items
        ]
        if valuable_locs:
            lines.append("")
            lines.append("--- 📍 Pozycje cennych itemów (Rząd / Kolumna) ---")
            for _dv, loc_txt in sorted(valuable_locs, key=lambda x: x[0], reverse=True)[:25]:
                lines.append(f"  • {loc_txt}")
        if unpriced:
            rsn_txt = ", ".join(f"{k}: {v}" for k, v in sorted(reasons.items(), key=lambda x: -x[1]))
            lines.append("")
            lines.append(f"--- Niewycenione ({len(unpriced)}) [{rsn_txt}] ---")
            lines.append(", ".join(unpriced[:20]) + ("..." if len(unpriced) > 20 else ""))
        summary = f"{prefix}💰 Suma Stasha: {self.market.format_price(sum_div)} ({sum_div:.2f} div, {len(sorted_items)} wycenionych)"
        return summary, lines

    def _build_stash_overlay_window(self) -> None:
        self.stash_ov = tk.Toplevel(self.root)
        self.stash_ov.overrideredirect(True)
        self.stash_ov.attributes("-topmost", True)
        self.stash_ov.attributes("-alpha", 0.90)
        self.stash_ov.configure(bg="#010101")
        self.stash_ov.attributes("-transparentcolor", "#010101")
        self.stash_canvas = tk.Canvas(self.stash_ov, bg="#010101", highlightthickness=0)
        self.stash_canvas.pack(fill="both", expand=True)
        self.stash_ov.update_idletasks()
        self.stash_hwnd = ctypes.windll.user32.GetParent(self.stash_ov.winfo_id())
        set_click_through(self.stash_hwnd, True)
        self.stash_ov.withdraw()

    def _show_stash_overlay(self, bbox: tuple[int, int, int, int]) -> None:
        if self._closing_event.is_set():
            return
        x1, y1, x2, y2 = bbox
        self.stash_ov.geometry(f"{x2 - x1}x{y2 - y1}+{x1}+{y1}")
        self.stash_canvas.delete("all")
        self.stash_ov.deiconify()
        set_click_through(self.stash_hwnd, True)

    def _hide_stash_overlay(self) -> None:
        try:
            self.stash_ov.withdraw()
        except Exception:
            pass

    def _draw_stash_slot(self, bbox: tuple[int, int, int, int], cx: int, cy: int, color: str, tag: str = "") -> int | None:
        if self._closing_event.is_set():
            return None
        x1, y1, _x2, _y2 = bbox
        lx, ly = cx - x1, cy - y1
        r = 13
        return self.stash_canvas.create_rectangle(
            lx - r, ly - r, lx + r, ly + r,
            outline=color, width=2, tags=tag or (),
        )

    def _start_stash_scan(
        self,
        tabs_count: int,
        skip_gems: bool,
        skip_currency: bool,
        use_trade: bool,
        on_progress,
        on_done,
        min_waystone_tier: int = 15,
    ) -> None:
        if self.scanning_stash:
            return
        self.scanning_stash = True
        bbox = tuple(self.cfg.get("stash_bbox") or default_stash_bbox(self.sw, self.sh))
        if self.local_debug:
            self.root.after(0, lambda: self._show_stash_overlay(bbox))

        def _safe_ui(fn) -> None:
            if not self._closing_event.is_set():
                try:
                    self.root.after(0, fn)
                except Exception:
                    pass

        def worker():
            try:
                u32 = ctypes.windll.user32
                if not is_poe2_foreground():
                    focus_poe2_window()
                    if self._closing_event.wait(0.25):
                        return
                for _sec in range(25):
                    if self._closing_event.is_set():
                        return
                    if u32.GetAsyncKeyState(0x1B) & 0x8000:
                        _safe_ui(lambda: on_done("Przerwano (Esc).", []))
                        return
                    if is_poe2_foreground():
                        break
                    if self._closing_event.wait(0.1):
                        return

                trade_alive = use_trade and self._is_trade_bridge_alive()
                trade_rate_limited = False
                totals: dict[str, dict] = {}
                unpriced: list[str] = []
                reasons: dict[str, int] = {}
                retry_queue: list[dict] = []
                valuable_locs: list[tuple[float, str]] = []
                aborted = False
                for t_idx in range(tabs_count):
                    if self._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000) or not is_poe2_foreground():
                        aborted = True
                        break
                    u32.SetCursorPos(max(0, int(bbox[0]) - 15), max(0, int(bbox[1]) - 15))
                    if self.local_debug:
                        _safe_ui(self._hide_stash_overlay)
                        if self._closing_event.wait(0.08):
                            aborted = True
                            break
                    else:
                        if self._closing_event.wait(0.04):
                            aborted = True
                            break
                    grab = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
                    if self.local_debug:
                        _safe_ui(lambda: self._show_stash_overlay(bbox))
                    tab_type = classify_stash_tab(grab)
                    tab_lbl = TAB_LABELS_PL.get(tab_type, tab_type)
                    pts = detect_occupied_points(
                        grab, bbox, skip_gems=skip_gems, skip_currency=skip_currency, tab_type=tab_type
                    )
                    if not pts and ((skip_gems and tab_type == "gem") or (skip_currency and tab_type == "currency")):
                        _safe_ui(lambda ti=t_idx + 1, tl=tab_lbl: on_progress(f"Zakładka {ti}/{tabs_count} [{tl}] — pominięto"))
                    else:
                        _safe_ui(lambda ti=t_idx + 1, tl=tab_lbl, n=len(pts): on_progress(f"Zakładka {ti}/{tabs_count} [{tl}]: wykryto {n} slotów..."))
                    seen_nonstackable: set[str] = set()
                    prev_raw = ""
                    slot_results: list[tuple[int, int, str]] = []
                    for s_idx, (cx, cy) in enumerate(pts):
                        if self._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000) or not is_poe2_foreground():
                            aborted = True
                            break
                        u32.SetCursorPos(int(cx), int(cy))
                        if self._closing_event.wait(0.035):
                            aborted = True
                            break
                        u32.keybd_event(0x11, 0, 0, 0)
                        u32.keybd_event(0x43, 0, 0, 0)
                        u32.keybd_event(0x43, 0, 2, 0)
                        u32.keybd_event(0x11, 0, 2, 0)
                        if self._closing_event.wait(0.045):
                            aborted = True
                            break
                        raw = self._read_clipboard_sync()
                        if not raw or raw == prev_raw:
                            slot_results.append((cx, cy, "#888888"))
                            continue
                        prev_raw = raw
                        # Nie skanuj 2 razy wieloslotowych itemów (np. broń 2x4, zbroja 2x3)
                        if "Stack Size:" not in raw:
                            if raw in seen_nonstackable:
                                slot_results.append((cx, cy, "#888888"))
                                continue
                            seen_nonstackable.add(raw)

                        parsed = parse_stash_clipboard(
                            raw,
                            skip_gems=skip_gems,
                            skip_currency=skip_currency,
                            min_waystone_tier=min_waystone_tier,
                        )
                        slot_tag = f"slot_{t_idx}_{s_idx}"
                        if not parsed:
                            slot_results.append((cx, cy, "#E74C3C"))
                            if self.local_debug:
                                _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#E74C3C", tg))
                            continue
                        name, qty, _ic = parsed
                        wt = extract_waystone_tier(raw) if "waystone" in (_ic + name).lower() else None
                        row_i, col_i = slot_row_col(cx, cy, bbox, grid_n=24 if len(pts) > 144 else 12)
                        loc_str = f"Zakł. {t_idx + 1}, R{row_i}/K{col_i}"
                        info = self.market.parse_and_price_line(f"{qty}x {name}")
                        if info:
                            entry = totals.setdefault(name, {"qty": 0, "div": 0.0})
                            entry["qty"] += qty
                            item_div = float(info["total_div"])
                            entry["div"] += item_div
                            if item_div >= 0.15 or (wt is not None and wt >= 15):
                                valuable_locs.append((item_div, f"[{loc_str}] {name} — {self.market.format_price(item_div)}"))
                            slot_results.append((cx, cy, "#2ECC71"))
                            if self.local_debug:
                                _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#2ECC71", tg))
                        elif use_trade:
                            if trade_rate_limited:
                                item_chk = parse_poe2_clipboard(raw)
                                rl_chk = item_chk.rarity.lower() if item_chk else ""
                                if rl_chk not in ("unique", "rare", "magic"):
                                    rsn_skip = "normal_baza" if item_chk else "nie_item"
                                    reasons[rsn_skip] = reasons.get(rsn_skip, 0) + 1
                                    unpriced.append(name)
                                    slot_results.append((cx, cy, "#E74C3C"))
                                    if self.local_debug:
                                        _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#E74C3C", tg))
                                elif rl_chk != "unique" and not any(m.selected for m in item_chk.mods):
                                    reasons["brak_perkow"] = reasons.get("brak_perkow", 0) + 1
                                    unpriced.append(name)
                                    slot_results.append((cx, cy, "#E74C3C"))
                                    if self.local_debug:
                                        _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#E74C3C", tg))
                                else:
                                    reasons["429_limit"] = reasons.get("429_limit", 0) + 1
                                    unpriced.append(name)
                                    slot_results.append((cx, cy, "#F39C12"))
                                    if self.local_debug:
                                        _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#F39C12", tg))
                                    retry_queue.append({"name": name, "qty": qty, "raw": raw, "tag": slot_tag, "tab": t_idx, "loc": loc_str, "wt": wt})
                                    _safe_ui(lambda nm=name, qn=len(retry_queue): on_progress(f"⏸ Kolejka 429 ({qn} czeka): odłożono {nm}"))
                            else:
                                _safe_ui(lambda si=s_idx + 1, n=len(pts), nm=name: on_progress(f"📡 [{si}/{n}] Odpytuję PoE Trade: {nm}..."))
                                dval, pstr, rsn = self._price_stash_item_on_trade(raw, trade_alive)
                                if dval is not None:
                                    entry = totals.setdefault(f"{name} [Trade]", {"qty": 0, "div": 0.0})
                                    entry["qty"] += qty
                                    item_div = dval * qty
                                    entry["div"] += item_div
                                    if item_div >= 0.15 or (wt is not None and wt >= 15):
                                        valuable_locs.append((item_div, f"[{loc_str}] {name} — {self.market.format_price(item_div)}"))
                                    slot_results.append((cx, cy, "#2ECC71"))
                                    if self.local_debug:
                                        _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#2ECC71", tg))
                                    _safe_ui(lambda nm=name, ps=pstr: on_progress(f"✓ PoE Trade odpowiedział: {nm} → {ps}"))
                                else:
                                    reasons[rsn] = reasons.get(rsn, 0) + 1
                                    unpriced.append(name)
                                    if rsn == "429_limit":
                                        trade_rate_limited = True
                                        slot_results.append((cx, cy, "#F39C12"))
                                        if self.local_debug:
                                            _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#F39C12", tg))
                                        retry_queue.append({"name": name, "qty": qty, "raw": raw, "tag": slot_tag, "tab": t_idx, "loc": loc_str, "wt": wt})
                                        _safe_ui(lambda nm=name, qn=len(retry_queue): on_progress(f"⚠ PoE Trade: limit 429 przy {nm} (kolejka: {qn})"))
                                    else:
                                        slot_results.append((cx, cy, "#E74C3C"))
                                        if self.local_debug:
                                            _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#E74C3C", tg))
                                        _safe_ui(lambda nm=name, r=rsn: on_progress(f"✕ PoE Trade nie wycenił ({r}): {nm}"))
                        else:
                            unpriced.append(name)
                            slot_results.append((cx, cy, "#E74C3C"))
                            if self.local_debug:
                                _safe_ui(lambda x=cx, y=cy, tg=slot_tag: self._draw_stash_slot(bbox, x, y, "#E74C3C", tg))
                        if (s_idx + 1) % 5 == 0:
                            _safe_ui(lambda ti=t_idx + 1, si=s_idx + 1, n=len(pts): on_progress(f"Zakładka {ti}/{tabs_count} • Slot {si}/{n}"))
                    if self.local_debug:
                        try:
                            from PIL import ImageDraw
                            sdir = os.path.join(self.app_dir, "scan_logs")
                            os.makedirs(sdir, exist_ok=True)
                            ts = time.strftime("%Y%m%d_%H%M%S")
                            grab.save(os.path.join(sdir, f"stash_tab{t_idx+1}_{ts}.png"))
                            annot = grab.copy()
                            draw = ImageDraw.Draw(annot)
                            bx1, by1, bx2, by2 = bbox
                            slot_r = max(12, int((bx2 - bx1) / 30))
                            for sx, sy, scol in slot_results:
                                lx, ly = sx - bx1, sy - by1
                                draw.rectangle([lx - slot_r, ly - slot_r, lx + slot_r, ly + slot_r], outline=scol, width=2)
                                draw.ellipse([lx - 2, ly - 2, lx + 2, ly + 2], fill=scol)
                            annot.save(os.path.join(sdir, f"stash_tab{t_idx+1}_{ts}_annot.png"))
                            with open(os.path.join(sdir, "scan_debug.log"), "a", encoding="utf-8") as lf:
                                lf.write(f"[STASH {ts}] tab={t_idx+1} bbox={bbox} detected={len(pts)} processed={len(slot_results)}\n")
                        except Exception:
                            pass
                    if aborted or t_idx + 1 >= tabs_count:
                        break
                    u32.keybd_event(0x27, 0, 0, 0)
                    u32.keybd_event(0x27, 0, 2, 0)
                    if self._closing_event.wait(0.55):
                        aborted = True
                        break

                status_prefix = "Przerwano (Esc) • " if aborted else ""
                summary, lines = self._format_stash_report(totals, unpriced, reasons, prefix=status_prefix, valuable_locs=valuable_locs)
                self._save_stash_cache(summary, lines)
                self._save_stash_retry_queue([{"name": q["name"], "qty": q["qty"], "raw": q["raw"]} for q in retry_queue])
                _safe_ui(lambda s=summary, ln=lines: on_done(s, ln))

                # Ponawianie kolejki 429 z adaptacyjnym odstępem i czytelnym statusem: 1s -> 2s -> 4s -> 8s -> 15s -> 30s -> 60s
                if retry_queue and trade_alive and not aborted and not self._closing_event.is_set():
                    backoff_steps = [1.0, 2.0, 4.0, 8.0, 15.0, 30.0, 60.0]
                    b_idx = 0
                    rem = list(retry_queue)
                    total_retry = len(retry_queue)
                    done_cnt = 0
                    for item_q in retry_queue:
                        if self._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000):
                            break
                        placed = False
                        while b_idx < len(backoff_steps):
                            wait_s = int(backoff_steps[b_idx])
                            for left_s in range(wait_s, 0, -1):
                                if self._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000):
                                    return
                                _safe_ui(lambda ls=left_s, dc=done_cnt, tr=total_retry, q=len(rem), nm=item_q["name"]: on_progress(
                                    f"⏳ Czekam {ls}s • Zrobiono: {dc}/{tr} • Czeka: {q} ({nm})"
                                ))
                                if self._closing_event.wait(1.0):
                                    return
                            _safe_ui(lambda dc=done_cnt, tr=total_retry, q=len(rem), nm=item_q["name"]: on_progress(
                                f"📡 Wysyłam do PoE Trade: {nm} • Zrobiono: {dc}/{tr} • Czeka: {q}"
                            ))
                            dval, pstr, rsn = self._price_stash_item_on_trade(item_q["raw"], True, sleep_on_ok=0.0)
                            if rsn == "429_limit":
                                b_idx += 1
                                nxt = int(backoff_steps[b_idx]) if b_idx < len(backoff_steps) else 60
                                _safe_ui(lambda dc=done_cnt, tr=total_retry, q=len(rem), nw=nxt, nm=item_q["name"]: on_progress(
                                    f"⚠ Brak odpowiedzi (429) dla {nm} → zwiększam czekanie do {nw}s • Zrobiono: {dc}/{tr}, czeka: {q}"
                                ))
                                continue
                            if reasons.get("429_limit", 0) > 0:
                                reasons["429_limit"] -= 1
                                if reasons["429_limit"] == 0:
                                    reasons.pop("429_limit", None)
                            done_cnt += 1
                            if dval is not None:
                                entry = totals.setdefault(f"{item_q['name']} [Trade]", {"qty": 0, "div": 0.0})
                                entry["qty"] += item_q["qty"]
                                item_div = dval * item_q["qty"]
                                entry["div"] += item_div
                                if (item_div >= 0.15 or (item_q.get("wt") is not None and item_q["wt"] >= 15)) and item_q.get("loc"):
                                    valuable_locs.append((item_div, f"[{item_q['loc']}] {item_q['name']} — {self.market.format_price(item_div)}"))
                                if item_q["name"] in unpriced:
                                    unpriced.remove(item_q["name"])
                                if self.local_debug:
                                    _safe_ui(lambda tg=item_q.get("tag", ""): self.stash_canvas.itemconfig(tg, outline="#2ECC71") if tg else None)
                                _safe_ui(lambda dc=done_cnt, tr=total_retry, q=max(0, len(rem) - 1), ps=pstr, nm=item_q["name"]: on_progress(
                                    f"✓ Odpowiedział: {nm} → {ps} • Zrobiono: {dc}/{tr} • Czeka: {q}"
                                ))
                            else:
                                reasons[rsn] = reasons.get(rsn, 0) + 1
                                if self.local_debug:
                                    _safe_ui(lambda tg=item_q.get("tag", ""): self.stash_canvas.itemconfig(tg, outline="#E74C3C") if tg else None)
                                _safe_ui(lambda dc=done_cnt, tr=total_retry, q=max(0, len(rem) - 1), r=rsn, nm=item_q["name"]: on_progress(
                                    f"✕ Odpowiedział ({r}): {nm} • Zrobiono: {dc}/{tr} • Czeka: {q}"
                                ))
                            placed = True
                            break
                        if not placed:
                            s_stop, l_stop = self._format_stash_report(
                                totals, unpriced, reasons,
                                prefix=f"⏸ Limit PoE Trade (429) utrzymuje się (zrobiono {done_cnt}/{total_retry}, czeka {len(rem)}) • ",
                                valuable_locs=valuable_locs,
                            )
                            self._save_stash_retry_queue([{"name": q["name"], "qty": q["qty"], "raw": q["raw"]} for q in rem])
                            self._save_stash_cache(s_stop, l_stop)
                            _safe_ui(lambda s=s_stop, ln=l_stop: on_done(s, ln))
                            break
                        rem = rem[1:]
                        self._save_stash_retry_queue([{"name": q["name"], "qty": q["qty"], "raw": q["raw"]} for q in rem])
                        s2, l2 = self._format_stash_report(
                            totals, unpriced, reasons,
                            prefix=f"Ponawianie 429 (zrobiono {done_cnt}/{total_retry}, czeka {len(rem)}) • " if rem else "",
                            valuable_locs=valuable_locs,
                        )
                        self._save_stash_cache(s2, l2)
                        _safe_ui(lambda s=s2, ln=l2: on_done(s, ln))
            finally:
                self.scanning_stash = False

        threading.Thread(target=worker, daemon=True).start()

    # ==================== SKRÓTY KLAWISZOWE ====================
    def _poll_hotkeys(self) -> None:
        try:
            u32 = ctypes.windll.user32
            if (u32.GetAsyncKeyState(0x79) & 0x8000) or (
                (u32.GetAsyncKeyState(0x10) & 0x8000) and (u32.GetAsyncKeyState(0x4E) & 0x8000)
            ):
                self._quit()
                return

            if u32.GetAsyncKeyState(0x1B) & 0x8000:
                self._hide_exp_overlay()

            spec = self.cfg.get("exp_hotkey_spec")
            if not (isinstance(spec, list) and len(spec) == 4 and int(spec[0] or 0) > 0):
                hk = self.cfg.get("exp_hotkey", "F8")
                spec = list(HOTKEY_MAP.get(hk, (0x77, False, False, False)))

            pressed = self._is_spec_pressed(u32, spec)
            if self._is_module_enabled("exp"):
                if pressed and not self.exp_hotkey_down:
                    self.exp_hotkey_down = True
                    self._trigger_exp_scan()
                elif not pressed:
                    self.exp_hotkey_down = False

            item_spec = self.cfg.get("item_hotkey_spec")
            if not (isinstance(item_spec, list) and len(item_spec) == 4 and int(item_spec[0] or 0) > 0):
                item_spec = [0x46, False, True, False]  # Alt + F
            ipressed = self._is_spec_pressed(u32, item_spec)
            if ipressed and not self.item_hotkey_down:
                self.item_hotkey_down = True
                self._trigger_item_price_check()
            elif not ipressed:
                self.item_hotkey_down = False

            # F7: Skaner Stasha (gdy moduł stash aktywny i zakładka Stash lub gra na wierzchu)
            if self._is_module_enabled("stash") and (self._current_tab == "stash" or is_poe2_foreground()):
                f7 = bool(u32.GetAsyncKeyState(0x76) & 0x8000)
                if f7 and not self.stash_hotkey_down:
                    self.stash_hotkey_down = True
                    self._start_stash_scan_from_tab()
                elif not f7:
                    self.stash_hotkey_down = False

            # Skrót zrzutu Ekwipunku -> Stash (domyślnie F6)
            inv_spec = self.cfg.get("inv_dump_hotkey_spec")
            if not (isinstance(inv_spec, list) and len(inv_spec) == 4 and int(inv_spec[0] or 0) > 0):
                inv_spec = [0x75, False, False, False]
            inv_pressed = self._is_spec_pressed(u32, inv_spec)
            if self._is_module_enabled("stash") and is_poe2_foreground():
                if inv_pressed and not self.inv_hotkey_down:
                    self.inv_hotkey_down = True
                    self._trigger_inv_dump()
                elif not inv_pressed:
                    self.inv_hotkey_down = False
        except Exception as e:
            self._log(f"[Skrót] Błąd pętli skrótów: {e}")

        if getattr(self, "hotkeys_active", False):
            self.root.after(70, self._poll_hotkeys)

    def _quit(self) -> None:
        self.running = False
        self.hotkeys_active = False
        self._closing_event.set()
        if hasattr(self, "mouse_clicker"):
            self.mouse_clicker.stop()
        self._save_config()
        if self.trade_proc and self.trade_proc.poll() is None:
            try:
                self.trade_proc.terminate()
            except Exception:
                pass
        for w in (
            getattr(self, "_stash_win", None),
            getattr(self, "_gear_opt_win", None),
            getattr(self, "_item_price_win", None),
            getattr(self, "stash_ov", None),
            getattr(self, "overlay", None),
            getattr(self, "exp_ov", None),
            getattr(self, "camp_ov", None),
        ):
            if w is not None:
                try:
                    w.destroy()
                except Exception:
                    pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--trade-bridge":
        from trade_bridge import run_trade_bridge
        port = int(sys.argv[2]) if len(sys.argv) > 2 else 18765
        sdir = sys.argv[3] if len(sys.argv) > 3 else os.path.join(get_app_dir(), "trade_session")
        vis = (sys.argv[4] == "1") if len(sys.argv) > 4 else True
        run_trade_bridge(port, sdir, vis)
    else:
        PoE2HelperApp().run()
