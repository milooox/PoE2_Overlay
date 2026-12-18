import tkinter as tk
import customtkinter as ctk
from ui_theme import THEME, MODULE_DEFS, enable_dark_titlebar


class SettingsWindow(ctk.CTkToplevel):
    """Okno ustawień zaawansowanych i jednorazowej kalibracji (pod ikoną ⚙️)."""

    def __init__(self, app, app_version: str) -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Ustawienia — PoE2 Helper")
        self.geometry("620x470")
        self.resizable(False, False)
        self.configure(fg_color=THEME["BG_ROOT"])
        try:
            self.attributes("-alpha", 0.95)
        except Exception:
            pass
        enable_dark_titlebar(self)
        self.transient(app.root)
        self.grab_set()
        self.after(50, self.focus_force)

        tabs = ctk.CTkTabview(
            self,
            fg_color=THEME["BG_CARD"],
            segmented_button_fg_color=THEME["BG_ROOT"],
            segmented_button_selected_color=THEME["BTN_SECONDARY"],
            segmented_button_selected_hover_color=THEME["BG_HOVER"],
            segmented_button_unselected_color=THEME["BG_ROOT"],
            text_color=THEME["TEXT_MAIN"],
            border_width=1,
            border_color=THEME["BORDER_SUBTLE"],
        )
        tabs.pack(fill="both", expand=True, padx=14, pady=14)

        t_gen = tabs.add("Ogólne")
        t_frenzy = tabs.add("Kalibracja Frenzy")
        t_exp = tabs.add("Ekspedycja & Trade")
        t_paths = tabs.add("Ścieżki i OCR")

        self._build_general(t_gen, app_version)
        self._build_frenzy(t_frenzy)
        self._build_exp(t_exp)
        self._build_paths(t_paths)

    def _btn_sec(self, parent, text: str, cmd, width: int = 160) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent,
            text=text,
            width=width,
            height=30,
            corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"],
            hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["TEXT_MAIN"],
            border_width=0,
            font=("Segoe UI", 11),
            command=cmd,
        )

    def _build_general(self, parent, app_version: str) -> None:
        ctk.CTkLabel(
            parent, text="Aktualizacje i repozytorium", font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"]
        ).pack(anchor="w", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            parent, text=f"Zainstalowana wersja: v{app_version}", font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"]
        ).pack(anchor="w", padx=12, pady=(0, 8))

        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkButton(
            row, text="🔄 Sprawdź aktualizacje", width=180, height=32, corner_radius=8,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self.app._check_update_async,
        ).pack(side="left", padx=(0, 8))
        self._btn_sec(row, f"✨ Co nowego (v{app_version})", self.app._show_changelog, width=175).pack(side="left")

        ctk.CTkLabel(
            parent, text="Repozytorium: github.com/milooox/PoE2_Overlay", font=("Consolas", 10), text_color=THEME["TEXT_MUTED"]
        ).pack(anchor="w", padx=12, pady=(0, 12))

        ctk.CTkLabel(
            parent, text="Aktywne moduły (widoczne w aplikacji i działające w tle)",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(4, 6))

        self._mod_vars: dict[str, tk.BooleanVar] = {}
        for mod_key, _tab_lbl, desc in MODULE_DEFS:
            v = tk.BooleanVar(value=self.app._is_module_enabled(mod_key))
            self._mod_vars[mod_key] = v
            ctk.CTkSwitch(
                parent, text=desc, variable=v,
                progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
                font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"],
                command=self._on_modules_changed,
            ).pack(anchor="w", padx=12, pady=3)

    def _on_modules_changed(self) -> None:
        mods = {k: bool(v.get()) for k, v in self._mod_vars.items()}
        self.app.cfg["enabled_modules"] = mods
        self.app._save_config()
        self.app._apply_enabled_modules()

    def _build_frenzy(self, parent) -> None:
        ctk.CTkLabel(
            parent, text="Obszar skanowania paska buffów (X1, Y1, X2, Y2)",
            font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(8, 4))

        brow = ctk.CTkFrame(parent, fg_color="transparent")
        brow.pack(fill="x", padx=12, pady=(0, 8))
        for i, lbl in enumerate(("X1", "Y1", "X2", "Y2")):
            ctk.CTkLabel(brow, text=lbl, font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 3))
            ctk.CTkEntry(
                brow, textvariable=self.app.var_bbox[i], width=58, height=28, justify="center",
                fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["TEXT_MAIN"],
            ).pack(side="left", padx=(0, 8))
        self._btn_sec(brow, "Zapisz", self.app._apply_bbox_entries, width=70).pack(side="left", padx=(0, 6))
        self._btn_sec(brow, "Auto (ekran)", self.app._auto_scan_area, width=95).pack(side="left")

        ctk.CTkLabel(
            parent, text="Pozycja wyświetlania nakładki (X, Y)",
            font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(4, 4))

        prow = ctk.CTkFrame(parent, fg_color="transparent")
        prow.pack(fill="x", padx=12, pady=(0, 10))
        ctk.CTkLabel(prow, text="X:", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 4))
        ctk.CTkEntry(
            prow, textvariable=self.app.var_tx, width=68, height=28, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["TEXT_MAIN"],
        ).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(prow, text="Y:", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 4))
        ctk.CTkEntry(
            prow, textvariable=self.app.var_ty, width=68, height=28, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["TEXT_MAIN"],
        ).pack(side="left", padx=(0, 10))
        self._btn_sec(prow, "Ustaw pozycję", self.app._apply_pos_entries, width=110).pack(side="left")

        ctk.CTkLabel(
            parent, text="Wykrywanie ikony i wydajność",
            font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(4, 4))

        trow = ctk.CTkFrame(parent, fg_color="transparent")
        trow.pack(fill="x", padx=12, pady=(0, 8))
        self._btn_sec(trow, "🎯 Własna ikona Frenzy", self.app._select_custom_template, width=165).pack(side="left", padx=(0, 8))
        self._btn_sec(trow, "↺ Domyślna ikona", self.app._reset_template, width=135).pack(side="left")

        s1 = ctk.CTkFrame(parent, fg_color="transparent")
        s1.pack(fill="x", padx=12, pady=(4, 4))
        self.app._add_slider(s1, "Próg dopasowania", self.app.var_thresh, 0.45, 0.90, 0.01, compact=True, fmt=lambda v: f"{int(round(v*100))}%")

        s2 = ctk.CTkFrame(parent, fg_color="transparent")
        s2.pack(fill="x", padx=12, pady=(4, 4))
        self.app._add_slider(s2, "Limit FPS", self.app.var_fps, 5, 30, 1, compact=True, fmt=lambda v: f"{int(v)} FPS")

    def _build_exp(self, parent) -> None:
        ctk.CTkLabel(
            parent, text="Skaner Ekspedycji i wzorce run",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(10, 6))

        r1 = ctk.CTkFrame(parent, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=(0, 8))
        self._btn_sec(r1, "⌨️ Zmień klawisz skanu", self._rebind_hotkey, width=175).pack(side="left", padx=(0, 8))
        self._btn_sec(r1, "📐 Zaznacz okno Ekspedycji", self.app._select_exp_area, width=190).pack(side="left")

        r2 = ctk.CTkFrame(parent, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=(0, 14))
        self._btn_sec(r2, "📸 Dodaj wzorzec runy", self.app._capture_new_rune, width=175).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(
            r2, text=f"Załadowanych wzorców: {len(self.app.rune_templates)}",
            font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"],
        ).pack(side="left")

        ctk.CTkLabel(
            parent, text="Połączenie z PoE Trade (Edge WebView2)",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(6, 6))
        self._btn_sec(parent, "🌐 Otwórz / Połącz z PoE Trade", self.app._open_trade_login, width=220).pack(anchor="w", padx=12)

    def _rebind_hotkey(self) -> None:
        self.destroy()
        self.app._start_hotkey_capture()

    def _build_paths(self, parent) -> None:
        ctk.CTkLabel(
            parent, text="Ścieżki plików gry i OCR",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(10, 8))

        self._btn_sec(parent, "📁 Zmień folder filtrów PoE 2", self.app._choose_poe2_filters_dir, width=230).pack(anchor="w", padx=12, pady=(0, 8))
        self._btn_sec(parent, "📜 Wskaż plik Client.txt", self.app._choose_client_txt, width=230).pack(anchor="w", padx=12, pady=(0, 8))
        self._btn_sec(parent, "📍 Zaznacz obszar Quest Trackera (OCR)", self.app._select_quest_area, width=250).pack(anchor="w", padx=12)


class ChangelogWindow(ctk.CTkToplevel):
    """Elegancki komunikat z listą nowości po aktualizacji."""

    def __init__(self, parent, version: str, sections: list[tuple[str, list[str]]]) -> None:
        super().__init__(parent)
        self.title(f"Co nowego w PoE2 Helper v{version}")
        self.geometry("560x470")
        self.resizable(False, False)
        self.configure(fg_color=THEME["BG_ROOT"])
        try:
            self.attributes("-alpha", 0.96)
        except Exception:
            pass
        enable_dark_titlebar(self)
        self.transient(parent)
        self.grab_set()
        self.after(60, self.focus_force)

        hdr = ctk.CTkFrame(self, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"])
        hdr.pack(fill="x", padx=16, pady=(14, 10))
        ctk.CTkLabel(
            hdr, text=f"✨ Zaktualizowano do wersji v{version}",
            font=("Segoe UI", 15, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(
            hdr, text="Poniżej znajdziesz pełną listę nowości i poprawek:",
            font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"],
        ).pack(anchor="w", padx=14, pady=(0, 10))

        body = ctk.CTkScrollableFrame(
            self, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"],
        )
        body.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        for sec_title, bullets in sections:
            ctk.CTkLabel(
                body, text=sec_title, font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"], anchor="w",
            ).pack(fill="x", padx=12, pady=(10, 4))
            for b in bullets:
                ctk.CTkLabel(
                    body, text=f"• {b}", font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"],
                    anchor="w", justify="left", wraplength=480,
                ).pack(fill="x", padx=20, pady=2)

        ctk.CTkButton(
            self, text="Super, zaczynamy!", width=180, height=34, corner_radius=8,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 12, "bold"), command=self.destroy,
        ).pack(pady=(0, 14))
