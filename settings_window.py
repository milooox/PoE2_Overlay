import threading
import tkinter as tk
import customtkinter as ctk
from ui_theme import THEME, MODULE_DEFS, enable_dark_titlebar


class SettingsWindow(ctk.CTkToplevel):
    """Okno ustawień zaawansowanych i jednorazowej kalibracji (pod ikoną ⚙️)."""

    def __init__(self, app, app_version: str) -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Ustawienia — PoE2 Helper")
        self.geometry("640x575")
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
        t_keys = tabs.add("Skróty klawiszowe")
        t_frenzy = tabs.add("Kalibracja Frenzy")
        t_exp = tabs.add("Ekspedycja & Trade")
        t_paths = tabs.add("Ścieżki i OCR")

        self._build_general(t_gen, app_version)
        self._build_hotkeys(t_keys)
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
        trow = ctk.CTkFrame(parent, fg_color="transparent")
        trow.pack(fill="x", padx=12, pady=(0, 4))
        self._btn_sec(trow, "🌐 Otwórz / Połącz z PoE Trade", self.app._open_trade_login, width=220).pack(side="left", padx=(0, 8))
        self._btn_sec(
            trow, "🔄 Restartuj okno", lambda: self.app._open_trade_login(force_restart=True), width=145
        ).pack(side="left")
        ctk.CTkLabel(
            parent,
            text="Jeśli okno było zminimalizowane, kliknięcie przywróci je na wierzch.",
            font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"],
        ).pack(anchor="w", padx=12)

    def _build_hotkeys(self, parent) -> None:
        ctk.CTkLabel(
            parent, text="Skróty klawiszowe w grze",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(10, 8))

        def _hk_row(label_txt: str, cur_key: str, target: str) -> None:
            box = ctk.CTkFrame(parent, fg_color=THEME["BG_INNER"], corner_radius=8)
            box.pack(fill="x", padx=12, pady=(0, 8))
            ctk.CTkLabel(box, text=label_txt, font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MAIN"]).pack(side="left", padx=12, pady=10)
            self._btn_sec(box, f"⌨️ Zmień ({cur_key})", lambda t=target: self._rebind_hotkey(t), width=165).pack(side="right", padx=10, pady=8)

        _hk_row("Skaner Ekspedycji:", str(self.app.cfg.get("exp_hotkey", "F8")), "exp")
        _hk_row("Wycena przedmiotu pod kursorem:", str(self.app.cfg.get("item_hotkey", "Alt + F")), "item")
        _hk_row("Zrzut Ekwipunku → Stash:", str(self.app.cfg.get("inv_dump_hotkey", "F6")), "inv")

        ctk.CTkLabel(
            parent,
            text="Stałe skróty: F10 lub Shift + N (zamknij aplikację)  •  Esc (ukryj nakładkę)",
            font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"],
        ).pack(anchor="w", padx=12, pady=(6, 0))

    def _rebind_hotkey(self, target: str = "exp") -> None:
        self.destroy()
        self.app._start_hotkey_capture(target=target)

    def _build_paths(self, parent) -> None:
        ctk.CTkLabel(
            parent, text="Ścieżki plików gry i OCR",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(8, 6))

        prow = ctk.CTkFrame(parent, fg_color="transparent")
        prow.pack(fill="x", padx=12, pady=(0, 6))
        self._btn_sec(prow, "📁 Folder filtrów PoE 2", self.app._choose_poe2_filters_dir, width=185).pack(side="left", padx=(0, 8))
        self._btn_sec(prow, "📜 Wskaż Client.txt", self._choose_client_txt_and_refresh, width=165).pack(side="left", padx=(0, 8))
        self._btn_sec(prow, "📍 Obszar Quest OCR", self.app._select_quest_area, width=175).pack(side="left")

        self.lbl_client_status = ctk.CTkLabel(
            parent, text="", font=("Consolas", 9), text_color=THEME["TEXT_MUTED"], anchor="w",
        )
        self.lbl_client_status.pack(fill="x", padx=12, pady=(0, 10))
        self._refresh_client_status_label()

        ctk.CTkLabel(
            parent, text="Tracker Map (Czas & EXP w prawym górnym rogu)",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(4, 6))

        self.var_map_tracker = ctk.BooleanVar(value=bool(self.app.cfg.get("map_tracker_enabled", True)))
        ctk.CTkSwitch(
            parent, text="Pokazuj podsumowanie po każdej mapce (czas z Client.txt)",
            variable=self.var_map_tracker, command=self._save_map_tracker_opts,
            progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 11),
        ).pack(anchor="w", padx=12, pady=(0, 6))

        self.var_map_xp = ctk.BooleanVar(value=bool(self.app.cfg.get("map_xp_enabled", True)))
        ctk.CTkSwitch(
            parent, text="Pobieraj zdobyty EXP postaci przez sesję PoE Trade",
            variable=self.var_map_xp, command=self._save_map_tracker_opts,
            progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
            text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 11),
        ).pack(anchor="w", padx=12, pady=(0, 8))

        char_row = ctk.CTkFrame(parent, fg_color="transparent")
        char_row.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(char_row, text="Postać:", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 6))
        cur_char = str(self.app.cfg.get("map_character_name", "")).strip()
        self.var_map_char = ctk.StringVar(value=cur_char)
        self.opt_map_char = ctk.CTkOptionMenu(
            char_row,
            variable=self.var_map_char,
            values=[cur_char] if cur_char else ["(auto po XP)"],
            command=lambda _v: self._save_map_tracker_opts(),
            width=190, height=28,
            fg_color=THEME["BG_INNER"], button_color=THEME["BTN_SECONDARY"],
            button_hover_color=THEME["BG_HOVER"], text_color=THEME["TEXT_MAIN"],
        )
        self.opt_map_char.pack(side="left", padx=(0, 8))
        self.btn_fetch_chars = self._btn_sec(char_row, "↻ Pobierz postacie", self._fetch_characters_async, width=140)
        self.btn_fetch_chars.pack(side="left", padx=(0, 8))
        self._btn_sec(char_row, "👁 Test toast", self._test_map_toast, width=95).pack(side="left")

        self.lbl_map_char_status = ctk.CTkLabel(
            parent, text="", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"],
        )
        self.lbl_map_char_status.pack(anchor="w", padx=12)

    def _refresh_client_status_label(self) -> None:
        if not hasattr(self, "lbl_client_status"):
            return
        watcher = getattr(self.app, "log_watcher", None)
        if watcher and watcher.is_active():
            self.lbl_client_status.configure(text=f"✓ Client.txt: {watcher.path}", text_color=THEME["TIER_A"])
        else:
            self.lbl_client_status.configure(
                text="⚠ Nie wykryto Client.txt — uruchom PoE 2 lub wskaż plik ręcznie powyżej.",
                text_color=THEME["TIER_S"],
            )

    def _choose_client_txt_and_refresh(self) -> None:
        self.app._choose_client_txt()
        self._refresh_client_status_label()

    def _save_map_tracker_opts(self) -> None:
        self.app.cfg["map_tracker_enabled"] = bool(self.var_map_tracker.get())
        self.app.cfg["map_xp_enabled"] = bool(self.var_map_xp.get())
        if hasattr(self.app, "var_map_toast"):
            self.app.var_map_toast.set(bool(self.var_map_tracker.get()))
        if hasattr(self.app, "var_map_xp_tab"):
            self.app.var_map_xp_tab.set(bool(self.var_map_xp.get()))
        sel_char = str(self.var_map_char.get()).strip()
        self.app.cfg["map_character_name"] = "" if sel_char == "(auto po XP)" else sel_char
        self.app._save_config()

    def _test_map_toast(self) -> None:
        from map_tracker import MapRunResult
        self.app._show_map_toast(MapRunResult(
            area="Steaming Springs", duration_sec=218.0, xp_gained=1_420_000, xp_per_hour=23_449_541,
        ))

    def _fetch_characters_async(self) -> None:
        self.btn_fetch_chars.configure(state="disabled", text="Pobieram...")
        self.lbl_map_char_status.configure(text="Łączenie z PoE Trade...", text_color=THEME["TIER_S"])

        def _work():
            chars, err = self.app.trade_client.get_characters(timeout=6.0)
            names = [str(ch.get("name", "")).strip() for ch in chars if isinstance(ch, dict) and str(ch.get("name", "")).strip()]

            def _apply():
                if not self.winfo_exists():
                    return
                self.btn_fetch_chars.configure(state="normal", text="↻ Pobierz postacie")
                if names:
                    opts = ["(auto po XP)"] + names
                    self.opt_map_char.configure(values=opts)
                    if self.var_map_char.get().strip() not in opts:
                        self.var_map_char.set(names[0])
                        self._save_map_tracker_opts()
                    self.lbl_map_char_status.configure(text=f"✓ Znaleziono {len(names)} postaci.", text_color=THEME["TIER_A"])
                else:
                    self.lbl_map_char_status.configure(
                        text=f"✕ Brak postaci ({err or 'zaloguj się w PoE Trade'})", text_color=THEME["BTN_DANGER"],
                    )

            self.after(0, _apply)

        threading.Thread(target=_work, daemon=True).start()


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


class ItemPriceWindow(ctk.CTkToplevel):
    """Pływające okienko wyceny przedmiotu pod kursorem (perki + PoE 2 Trade / poe.ninja)."""

    def __init__(self, app, item, ninja_info: dict | None = None) -> None:
        super().__init__(app.root)
        self.app = app
        self.item = item
        self._search_after_id = None
        self._search_seq = 0
        self.title(f"Wycena — {item.name or item.base_type}")
        self.geometry("500x520")
        self.resizable(False, False)
        self.configure(fg_color=THEME["BG_ROOT"])
        try:
            self.attributes("-topmost", True)
            self.attributes("-alpha", 0.95)
        except Exception:
            pass
        enable_dark_titlebar(self)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())
        self.after(50, self.focus_force)

        rarity_colors = {
            "unique": "#AF6025",
            "rare": "#F1C40F",
            "magic": "#8888FF",
            "currency": THEME["ACCENT_GOLD"],
            "gem": "#1BA29B",
        }
        rcol = rarity_colors.get(item.rarity.lower(), THEME["TEXT_MAIN"])

        hdr = ctk.CTkFrame(self, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"])
        hdr.pack(fill="x", padx=14, pady=(12, 8))
        title_txt = item.name if item.name == item.base_type or not item.base_type else f"{item.name} ({item.base_type})"
        ctk.CTkLabel(hdr, text=title_txt, font=("Segoe UI", 14, "bold"), text_color=rcol, anchor="w").pack(fill="x", padx=12, pady=(8, 2))
        meta_parts = [item.rarity]
        if item.item_level:
            meta_parts.append(f"iLvl {item.item_level}")
        if item.gem_level:
            meta_parts.append(f"Lvl {item.gem_level}")
        if item.corrupted:
            meta_parts.append("Corrupted")
        ctk.CTkLabel(hdr, text="  •  ".join(meta_parts), font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"], anchor="w").pack(fill="x", padx=12, pady=(0, 8))

        self.lbl_result = ctk.CTkLabel(
            self, text=f"💰 poe.ninja: {ninja_info['price_str']} ({ninja_info['category']})" if ninja_info else "Wybierz perki i kliknij Szukaj na PoE Trade...",
            font=("Segoe UI", 12, "bold"), text_color=THEME["TIER_A"] if ninja_info else THEME["ACCENT_GOLD"],
            fg_color=THEME["BG_CARD"], corner_radius=8, height=36,
        )
        self.lbl_result.pack(fill="x", padx=14, pady=(0, 8))

        mods_frame = ctk.CTkScrollableFrame(self, height=200, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"])
        mods_frame.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        self._mod_controls: list[tuple[object, tk.BooleanVar, tk.StringVar]] = []
        if not item.mods:
            ctk.CTkLabel(mods_frame, text="Brak modyfikatorów (perków) na tym przedmiocie.", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(pady=16)
        else:
            for mod in item.mods:
                row = ctk.CTkFrame(mods_frame, fg_color=THEME["BG_INNER"], corner_radius=7)
                row.pack(fill="x", padx=6, pady=3)
                v_chk = tk.BooleanVar(value=bool(mod.selected))
                v_min = tk.StringVar(value="" if mod.min_val is None else str(mod.min_val))
                ctk.CTkCheckBox(
                    row, text=mod.raw, variable=v_chk, width=24,
                    fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"],
                    font=("Segoe UI", 10), text_color=THEME["TEXT_MAIN"],
                    command=self._schedule_auto_search,
                ).pack(side="left", fill="x", expand=True, padx=(8, 6), pady=5)
                if mod.values:
                    ctk.CTkEntry(
                        row, textvariable=v_min, width=54, height=24, justify="center",
                        fg_color=THEME["BG_ROOT"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["ACCENT_GOLD"],
                        font=("Consolas", 10),
                    ).pack(side="right", padx=(0, 8), pady=4)
                self._mod_controls.append((mod, v_chk, v_min))

        self.lbl_listings = ctk.CTkLabel(
            self, text="", font=("Consolas", 10), text_color=THEME["TEXT_MAIN"],
            fg_color=THEME["BG_CARD"], corner_radius=8, justify="left", anchor="w", padx=12, pady=8,
        )
        self.lbl_listings.pack(fill="x", padx=14, pady=(0, 8))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(0, 12))
        self.btn_search = ctk.CTkButton(
            btns, text="🔍 Szukaj na PoE Trade", height=34, corner_radius=8,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 12, "bold"), command=self._run_trade_search,
        )
        self.btn_search.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(
            btns, text="⬇ -10% progi", width=95, height=34, corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            text_color=THEME["ACCENT_GOLD"], font=("Segoe UI", 11, "bold"), command=lambda: self._adjust_thresholds(0.90),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btns, text="↺", width=36, height=34, corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 12, "bold"), command=self._reset_thresholds,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btns, text="Zamknij", width=80, height=34, corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 11), command=self._close,
        ).pack(side="right")

        if not ninja_info:
            self._search_after_id = self.after(120, self._run_trade_search)

    def _close(self) -> None:
        if self._search_after_id is not None:
            try:
                self.after_cancel(self._search_after_id)
            except Exception:
                pass
            self._search_after_id = None
        self.destroy()

    def _adjust_thresholds(self, factor: float) -> None:
        for mod, _v_chk, v_min in self._mod_controls:
            if not mod.values or "level of" in mod.raw.lower():
                continue
            raw_m = v_min.get().strip().replace(",", ".")
            if not raw_m:
                continue
            try:
                nv = round(float(raw_m) * factor, 1)
                if nv == int(nv):
                    nv = int(nv)
                v_min.set(str(nv))
            except ValueError:
                pass
        self._run_trade_search()

    def _reset_thresholds(self) -> None:
        for mod, _v_chk, v_min in self._mod_controls:
            v_min.set("" if mod.min_val is None else str(mod.min_val))
        self._run_trade_search()

    def _schedule_auto_search(self) -> None:
        if self._search_after_id is not None:
            try:
                self.after_cancel(self._search_after_id)
            except Exception:
                pass
        self._search_after_id = self.after(280, self._run_trade_search)

    def _run_trade_search(self) -> None:
        self._search_after_id = None
        self._search_seq += 1
        req_seq = self._search_seq
        selected: list[tuple[object, float | None]] = []
        for mod, v_chk, v_min in self._mod_controls:
            if not v_chk.get():
                continue
            mv = None
            raw_m = v_min.get().strip().replace(",", ".")
            if raw_m:
                try:
                    mv = float(raw_m)
                except ValueError:
                    mv = None
            selected.append((mod, mv))
        self.lbl_result.configure(text="⏳ Szukanie podobnych ofert na PoE 2 Trade...", text_color=THEME["TIER_S"])
        self.app._price_item_on_trade_async(
            self.item,
            selected,
            lambda summary, listings_txt, is_ok, s=req_seq: self._on_trade_done(summary, listings_txt, is_ok, s),
        )

    def _on_trade_done(self, summary: str, listings_txt: str, is_ok: bool, seq: int) -> None:
        if seq != self._search_seq or not self.winfo_exists():
            return
        self.lbl_result.configure(text=summary, text_color=THEME["TIER_A"] if is_ok else "#e67e22")
        self.lbl_listings.configure(text=listings_txt)


class StashScannerWindow(ctk.CTkToplevel):
    """Okno skanera wartości zakładek Stasha (zwykłe 12x12, Runy, Esencje, bez API GGG)."""

    def __init__(self, app) -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Skaner Stasha — PoE2 Helper")
        self.geometry("540x540")
        self.resizable(False, False)
        self.configure(fg_color=THEME["BG_ROOT"])
        try:
            self.attributes("-alpha", 0.96)
        except Exception:
            pass
        enable_dark_titlebar(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(50, self.focus_force)

        top = ctk.CTkFrame(self, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"])
        top.pack(fill="x", padx=14, pady=(12, 8))

        r1 = ctk.CTkFrame(top, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(r1, text="Liczba zakładek (→):", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MAIN"]).pack(side="left")
        self.var_tabs = tk.StringVar(value="1")
        ctk.CTkEntry(
            r1, textvariable=self.var_tabs, width=48, height=28, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["ACCENT_GOLD"],
        ).pack(side="left", padx=(8, 12))
        ctk.CTkButton(
            r1, text="📐 Zaznacz obszar Stasha", width=175, height=28, corner_radius=8,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=self.app._select_stash_area,
        ).pack(side="right")

        r2 = ctk.CTkFrame(top, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=(0, 6))
        self.var_skip_gems = tk.BooleanVar(value=True)
        self.var_skip_cur = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            r2, text="Pomiń Gemy", variable=self.var_skip_gems,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
        ).pack(side="left", padx=(0, 16))
        ctk.CTkCheckBox(
            r2, text="Pomiń Currency", variable=self.var_skip_cur,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
        ).pack(side="left")

        r3 = ctk.CTkFrame(top, fg_color="transparent")
        r3.pack(fill="x", padx=12, pady=(0, 10))
        self.var_use_trade = tk.BooleanVar(value=True)
        self.var_only_t15 = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            r3, text="Uniki / Rare / Jewele (PoE Trade)",
            variable=self.var_use_trade,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
        ).pack(side="left", padx=(0, 14))
        ctk.CTkCheckBox(
            r3, text="Waystony T15+",
            variable=self.var_only_t15,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
        ).pack(side="left")

        self.btn_start = ctk.CTkButton(
            self, text="▶ Skanuj otwarty Stash (F7 / przerwij: Esc)", height=38, corner_radius=10,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 12, "bold"), command=self._start,
        )
        self.btn_start.pack(fill="x", padx=14, pady=(0, 8))

        self.lbl_status = ctk.CTkLabel(
            self, text="Otwórz pierwszą zakładkę w PoE 2, zaznacz raz obszar Stasha i kliknij Skanuj.",
            font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"],
            fg_color=THEME["BG_CARD"], corner_radius=8, height=36,
        )
        self.lbl_status.pack(fill="x", padx=14, pady=(0, 8))

        self.list_box = ctk.CTkTextbox(
            self, fg_color=THEME["BG_CARD"], text_color=THEME["TEXT_MAIN"],
            font=("Consolas", 10), corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"],
            state="disabled",
        )
        self.list_box.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        if getattr(app, "last_stash_scan", None):
            s_sum, s_lines = app.last_stash_scan
            self._on_done(s_sum, s_lines, True)

    def _on_close(self) -> None:
        self.app._hide_stash_overlay()
        self.destroy()

    def _start(self) -> None:
        if getattr(self.app, "scanning_stash", False):
            if hasattr(self.app, "_cancel_stash_scan"):
                self.app._cancel_stash_scan()
            return
        try:
            cnt = max(1, min(30, int(self.var_tabs.get().strip() or "1")))
        except ValueError:
            cnt = 1
        self.btn_start.configure(
            state="normal",
            text="⏹ Przerwij skan (Esc)",
            fg_color=THEME["BTN_DANGER"],
            hover_color=THEME["BTN_DANGER_HOVER"],
        )
        self.app._start_stash_scan(
            tabs_count=cnt,
            skip_gems=bool(self.var_skip_gems.get()),
            skip_currency=bool(self.var_skip_cur.get()),
            use_trade=bool(self.var_use_trade.get()),
            min_waystone_tier=15 if bool(self.var_only_t15.get()) else 1,
            on_progress=self._on_progress,
            on_done=self._on_done,
        )

    def _on_progress(self, msg: str) -> None:
        if self.winfo_exists():
            self.lbl_status.configure(text=msg, text_color=THEME["TIER_S"])

    def _on_done(self, total_str: str, lines: list[str], is_final: bool = True) -> None:
        if not self.winfo_exists():
            return
        if is_final:
            self.btn_start.configure(
                state="normal",
                text="▶ Skanuj otwarty Stash (F7 / przerwij: Esc)",
                fg_color=THEME["BTN_PRIMARY"],
                hover_color=THEME["BTN_PRIMARY_HOVER"],
            )
        else:
            self.btn_start.configure(
                state="normal",
                text="⏹ Przerwij skan (Esc)",
                fg_color=THEME["BTN_DANGER"],
                hover_color=THEME["BTN_DANGER_HOVER"],
            )
        self.lbl_status.configure(text=total_str, text_color=THEME["TIER_A"] if is_final else THEME["TIER_S"])
        self.list_box.configure(state="normal")
        self.list_box.delete("1.0", "end")
        self.list_box.insert("end", "\n".join(lines) if lines else "Nie znaleziono wycenionych pozycji.")
        self.list_box.configure(state="disabled")
