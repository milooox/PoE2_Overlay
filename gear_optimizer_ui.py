"""Okno Multi-Slot Gear Optimizer (Constraint Solver) z wyszukiwarką perków na żywo."""
from __future__ import annotations

import ctypes
import json
import threading
import tkinter as tk
import urllib.request
import webbrowser
from tkinter import filedialog, simpledialog
import customtkinter as ctk

from gear_optimizer import (
    CONSTRAINT_KEYS,
    SLOT_DEFS,
    build_slot_search_payload,
    compute_effective_constraints,
    equipped_slot_points,
    mark_price_fixers,
    parse_clipboard_equipped_item,
    parse_pob_xml_full,
    parse_trade_offer,
    search_stat_options,
    solve_gear_combination,
)
from ui_theme import THEME, enable_dark_titlebar


class GearOptimizerWindow(ctk.CTkToplevel):
    """Narzędzie do składania najtańszego/najmocniejszego zestawu itemów pod progi (resy, atrybuty, spirit)."""

    def __init__(self, app) -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Multi-Slot Gear Optimizer — PoE2 Helper")
        self.geometry("960x690")
        self.resizable(False, False)
        self.configure(fg_color=THEME["BG_ROOT"])
        enable_dark_titlebar(self)
        self.transient(app.root)
        self.after(50, self.focus_force)

        self.selected_perks: list[tuple[str, str, tk.StringVar, tk.StringVar]] = []  # (sid, label, min_var, slot_var)
        self._filtered_stats: list[tuple[str, str]] = []
        self._pob_data: dict | None = None
        self._last_slot_offers: dict[str, list] = {}
        self._last_constraints: dict[str, float] = {}
        self._last_budget: float = 20.0
        self._pinned_items: dict[str, object] = {}
        self._rejected_ids: set[str] = set()
        self.running_opt = False

        self._build_ui()
        self._ensure_stats_loaded()

    def _build_ui(self) -> None:
        left = ctk.CTkFrame(
            self, fg_color=THEME["BG_CARD"], corner_radius=12,
            border_width=1, border_color=THEME["BORDER_SUBTLE"], width=440,
        )
        left.pack(side="left", fill="both", padx=(14, 8), pady=14)
        left.pack_propagate(False)

        right = ctk.CTkFrame(
            self, fg_color=THEME["BG_CARD"], corner_radius=12,
            border_width=1, border_color=THEME["BORDER_SUBTLE"],
        )
        right.pack(side="right", fill="both", expand=True, padx=(0, 14), pady=14)

        # --- Lewy panel: Presety, Budżet, Skan EQ/PoB, Sloty, Progi, Wymagania, Live Perk Picker ---
        pr_row = ctk.CTkFrame(left, fg_color="transparent")
        pr_row.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(pr_row, text="Preset:", font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MUTED"]).pack(side="left")
        self.var_preset = tk.StringVar(value="— Wybierz —")
        self.opt_preset = ctk.CTkOptionMenu(
            pr_row, values=self._preset_names(), variable=self.var_preset, width=145, height=24,
            font=("Segoe UI", 9), fg_color=THEME["BG_INNER"], button_color=THEME["BTN_SECONDARY"],
            command=self._load_preset,
        )
        self.opt_preset.pack(side="left", padx=(6, 6))
        ctk.CTkButton(
            pr_row, text="💾 Zapisz", width=66, height=24, corner_radius=6, font=("Segoe UI", 9, "bold"),
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], command=self._save_preset,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            pr_row, text="🗑", width=26, height=24, corner_radius=6, font=("Segoe UI", 9),
            fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"], command=self._delete_preset,
        ).pack(side="left", padx=2)

        top_r = ctk.CTkFrame(left, fg_color="transparent")
        top_r.pack(fill="x", padx=12, pady=(2, 4))
        ctk.CTkLabel(top_r, text="Budżet (Div):", font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MAIN"]).pack(side="left")
        self.var_budget = tk.StringVar(value="20")
        ctk.CTkEntry(
            top_r, textvariable=self.var_budget, width=48, height=24, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["ACCENT_GOLD"],
        ).pack(side="left", padx=(6, 8))
        self.var_mode = tk.StringVar(value="cheapest")
        ctk.CTkSegmentedButton(
            top_r, values=["Najtańsze", "Max Staty"],
            command=lambda v: self.var_mode.set("cheapest" if v == "Najtańsze" else "max_stats"),
            height=24, font=("Segoe UI", 9, "bold"),
        ).pack(side="left")

        eq_r = ctk.CTkFrame(left, fg_color="transparent")
        eq_r.pack(fill="x", padx=12, pady=(0, 4))
        ctk.CTkButton(
            eq_r, text="🔍 Skanuj EQ (w grze)", width=148, height=26, corner_radius=7,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=self._scan_equipped_gear,
        ).pack(side="left")
        ctk.CTkButton(
            eq_r, text="📋 Wklej item", width=98, height=26, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=self._paste_equipped_item,
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            eq_r, text="📂 PoB .xml", width=86, height=26, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=self._import_pob,
        ).pack(side="right")

        ctk.CTkLabel(left, text="Sloty do wymiany:", font=("Segoe UI", 10, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(anchor="w", padx=12, pady=(2, 2))
        sgrid = ctk.CTkFrame(left, fg_color="transparent")
        sgrid.pack(fill="x", padx=12, pady=(0, 6))
        self.slot_vars: dict[str, tk.BooleanVar] = {}
        defaults_on = {"ring_2", "belt", "boots"}
        for idx, (skey, (slbl, _cat)) in enumerate(SLOT_DEFS.items()):
            v = tk.BooleanVar(value=skey in defaults_on)
            self.slot_vars[skey] = v
            ctk.CTkCheckBox(
                sgrid, text=slbl, variable=v, width=96,
                fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
                command=self._recalc_pob_constraints,
            ).grid(row=idx // 4, column=idx % 4, sticky="w", padx=2, pady=2)

        self.var_include_replaced = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            left, text="Uwzględnij staty zdejmowanych itemów (z PoB)",
            variable=self.var_include_replaced,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 9),
            command=self._recalc_pob_constraints,
        ).pack(anchor="w", padx=12, pady=(0, 2))

        self.var_rune_fill = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            left, text="Uwzględnij puste sockety (+18% Ele Res / runa)",
            variable=self.var_rune_fill,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 9),
            command=self._resolve_local,
        ).pack(anchor="w", padx=12, pady=(0, 2))

        opt_r = ctk.CTkFrame(left, fg_color="transparent")
        opt_r.pack(fill="x", padx=12, pady=(0, 4))
        self.var_skip_fixers = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opt_r, text="Odrzuć price-fixery", variable=self.var_skip_fixers,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 9),
            command=self._resolve_local,
        ).pack(side="left")
        ctk.CTkLabel(opt_r, text="Min MS% Buty:", font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(10, 4))
        self.var_boots_ms = tk.StringVar(value="25")
        ctk.CTkEntry(
            opt_r, textvariable=self.var_boots_ms, width=38, height=22, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 9),
        ).pack(side="left")

        req_r = ctk.CTkFrame(left, fg_color="transparent")
        req_r.pack(fill="x", padx=12, pady=(0, 4))
        ctk.CTkLabel(req_r, text="Twoje max req (0=ignoruj):", font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"]).pack(side="left")
        self.player_req_vars: dict[str, tk.StringVar] = {}
        for rk, rlbl in (("lvl", "Lvl"), ("str", "Str"), ("dex", "Dex"), ("int", "Int")):
            rv = tk.StringVar(value="0")
            self.player_req_vars[rk] = rv
            ctk.CTkLabel(req_r, text=rlbl, font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(6, 2))
            ctk.CTkEntry(
                req_r, textvariable=rv, width=34, height=20, justify="center",
                fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 9),
            ).pack(side="left")

        ctk.CTkLabel(left, text="Brakujące progi (suma ze wszystkich slotów):", font=("Segoe UI", 10, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(anchor="w", padx=12, pady=(2, 2))
        cgrid = ctk.CTkFrame(left, fg_color="transparent")
        cgrid.pack(fill="x", padx=12, pady=(0, 6))
        self.constraint_vars: dict[str, tk.StringVar] = {}
        for idx, (ckey, clbl) in enumerate(CONSTRAINT_KEYS):
            var = tk.StringVar(value="0")
            self.constraint_vars[ckey] = var
            f = ctk.CTkFrame(cgrid, fg_color="transparent")
            f.grid(row=idx // 3, column=idx % 3, sticky="ew", padx=3, pady=2)
            ctk.CTkLabel(f, text=clbl, font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"]).pack(side="left")
            ctk.CTkEntry(
                f, textvariable=var, width=42, height=22, justify="center",
                fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
            ).pack(side="right")
        for c in range(3):
            cgrid.grid_columnconfigure(c, weight=1)

        ctk.CTkLabel(left, text="Dodaj perki (wpisz frazę jak na PoE Trade):", font=("Segoe UI", 10, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(anchor="w", padx=12, pady=(4, 2))
        self.var_perk_q = tk.StringVar()
        self.var_perk_q.trace_add("write", lambda *_: self._refresh_perk_dropdown())
        self.entry_perk = ctk.CTkEntry(
            left, textvariable=self.var_perk_q, height=28, placeholder_text="np. fire resistance, melee skills, spirit...",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["TEXT_MAIN"],
        )
        self.entry_perk.pack(fill="x", padx=12, pady=(0, 4))

        self.perk_listbox = tk.Listbox(
            left, height=5, bg=THEME["BG_INNER"], fg=THEME["TEXT_MAIN"],
            selectbackground=THEME["BTN_PRIMARY"], relief="flat", bd=0, font=("Segoe UI", 9),
        )
        self.perk_listbox.pack(fill="x", padx=12, pady=(0, 6))
        self.perk_listbox.bind("<Double-Button-1>", lambda _e: self._add_selected_perk())
        self.perk_listbox.bind("<Return>", lambda _e: self._add_selected_perk())

        ctk.CTkButton(
            left, text="+ Dodaj zaznaczony perk", height=26, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 10, "bold"), command=self._add_selected_perk,
        ).pack(fill="x", padx=12, pady=(0, 6))

        self.perks_frame = ctk.CTkScrollableFrame(left, fg_color=THEME["BG_INNER"], height=95, corner_radius=8)
        self.perks_frame.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        # --- Prawy panel: Start + Wyniki ---
        self.btn_solve = ctk.CTkButton(
            right, text="🔍 Szukaj ofert i złóż najtańszy zestaw", height=38, corner_radius=10,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 12, "bold"), command=self._run_optimizer,
        )
        self.btn_solve.pack(fill="x", padx=12, pady=(12, 6))

        self.lbl_status = ctk.CTkLabel(
            right, text="Ustaw progi / perki i kliknij Szukaj (wymaga połączenia z PoE Trade).",
            font=("Segoe UI", 10, "bold"), text_color=THEME["ACCENT_GOLD"],
            fg_color=THEME["BG_INNER"], corner_radius=8, height=30, wraplength=440,
        )
        self.lbl_status.pack(fill="x", padx=12, pady=(0, 8))

        self.results_box = ctk.CTkScrollableFrame(right, fg_color=THEME["BG_INNER"], corner_radius=10)
        self.results_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _ensure_stats_loaded(self) -> None:
        if getattr(self.app.stat_db, "loaded", False):
            self._refresh_perk_dropdown()
            return

        def worker():
            try:
                if not self.app._is_trade_bridge_alive():
                    return
                with urllib.request.urlopen(f"http://127.0.0.1:{self.app.trade_port}/stats", timeout=10) as r:
                    sdata = json.loads(r.read().decode("utf-8"))
                if isinstance(sdata, dict) and sdata.get("result"):
                    self.app.stat_db.load_from_trade_json(sdata)
                    self.after(0, self._refresh_perk_dropdown)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_perk_dropdown(self) -> None:
        q = self.var_perk_q.get()
        self._filtered_stats = search_stat_options(self.app.stat_db, q, limit=35)
        self.perk_listbox.delete(0, "end")
        for _sid, disp in self._filtered_stats:
            self.perk_listbox.insert("end", disp)

    def _add_selected_perk(self) -> None:
        sel = self.perk_listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if idx < 0 or idx >= len(self._filtered_stats):
            return
        sid, disp = self._filtered_stats[idx]
        if any(s == sid for s, _d, _v, _sv in self.selected_perks):
            return
        mv = tk.StringVar(value="1")
        sv = tk.StringVar(value="Wszystkie")
        self.selected_perks.append((sid, disp, mv, sv))
        self._render_selected_perks()

    def _render_selected_perks(self) -> None:
        for w in self.perks_frame.winfo_children():
            w.destroy()
        slot_opts = ["Wszystkie"] + [lbl for _k, (lbl, _c) in SLOT_DEFS.items()]
        for sid, disp, mv, sv in self.selected_perks:
            row = ctk.CTkFrame(self.perks_frame, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=disp[:30], font=("Segoe UI", 9), text_color=THEME["TEXT_MAIN"], anchor="w").pack(side="left", fill="x", expand=True)
            ctk.CTkOptionMenu(
                row, values=slot_opts, variable=sv, width=92, height=22, font=("Segoe UI", 8),
                fg_color=THEME["BG_CARD"], button_color=THEME["BTN_SECONDARY"],
            ).pack(side="left", padx=2)
            ctk.CTkEntry(row, textvariable=mv, width=36, height=22, justify="center", font=("Segoe UI", 9)).pack(side="left", padx=2)
            ctk.CTkButton(
                row, text="✕", width=22, height=22, fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"],
                command=lambda s=sid: self._remove_perk(s),
            ).pack(side="right")

    def _remove_perk(self, sid: str) -> None:
        self.selected_perks = [(s, d, v, sv) for s, d, v, sv in self.selected_perks if s != sid]
        self._render_selected_perks()

    def _recalc_pob_constraints(self) -> None:
        if not self._pob_data:
            return
        replaced = [k for k, v in self.slot_vars.items() if v.get()]
        eff = compute_effective_constraints(
            self._pob_data["gaps"],
            self._pob_data["equipped"],
            replaced,
            include_replaced=bool(self.var_include_replaced.get()),
        )
        for k, val in eff.items():
            if k in self.constraint_vars:
                self.constraint_vars[k].set(str(int(round(val))))

    def _preset_names(self) -> list[str]:
        presets = self.app.cfg.get("gear_opt_presets") or {}
        return ["— Wybierz —"] + sorted(presets.keys())

    def _save_preset(self) -> None:
        name = simpledialog.askstring("Zapisz preset", "Nazwa presetu:", parent=self)
        if not name or not name.strip():
            return
        name = name.strip()
        presets = self.app.cfg.setdefault("gear_opt_presets", {})
        presets[name] = {
            "budget": self.var_budget.get(),
            "mode": self.var_mode.get(),
            "slots": [k for k, v in self.slot_vars.items() if v.get()],
            "constraints": {k: v.get() for k, v in self.constraint_vars.items()},
            "player_req": {k: v.get() for k, v in self.player_req_vars.items()},
            "boots_ms": self.var_boots_ms.get(),
            "perks": [(sid, disp, mv.get(), sv.get()) for sid, disp, mv, sv in self.selected_perks],
        }
        self.app._save_config()
        self.opt_preset.configure(values=self._preset_names())
        self.var_preset.set(name)
        self.lbl_status.configure(text=f"✓ Zapisano preset '{name}'.", text_color=THEME["TIER_A"])

    def _load_preset(self, name: str) -> None:
        presets = self.app.cfg.get("gear_opt_presets") or {}
        p = presets.get(name)
        if not isinstance(p, dict):
            return
        self.var_budget.set(str(p.get("budget", "20")))
        self.var_mode.set(str(p.get("mode", "cheapest")))
        s_on = set(p.get("slots") or [])
        for k, v in self.slot_vars.items():
            v.set(k in s_on)
        for k, val in (p.get("constraints") or {}).items():
            if k in self.constraint_vars:
                self.constraint_vars[k].set(str(val))
        for k, val in (p.get("player_req") or {}).items():
            if k in self.player_req_vars:
                self.player_req_vars[k].set(str(val))
        self.var_boots_ms.set(str(p.get("boots_ms", "25")))
        self.selected_perks = [
            (sid, disp, tk.StringVar(value=str(mv)), tk.StringVar(value=str(sv)))
            for sid, disp, mv, sv in (p.get("perks") or [])
        ]
        self._render_selected_perks()
        self.lbl_status.configure(text=f"✓ Wczytano preset '{name}'.", text_color=THEME["TIER_A"])

    def _delete_preset(self) -> None:
        name = self.var_preset.get()
        presets = self.app.cfg.get("gear_opt_presets") or {}
        if name in presets:
            presets.pop(name, None)
            self.app._save_config()
            self.opt_preset.configure(values=self._preset_names())
            self.var_preset.set("— Wybierz —")

    def _paste_equipped_item(self) -> None:
        try:
            raw = self.clipboard_get()
        except Exception:
            raw = ""
        skey, st = parse_clipboard_equipped_item(raw)
        if not skey:
            self.lbl_status.configure(text="Schowek nie zawiera rozpoznanego elementu EQ.", text_color=THEME["TIER_S"])
            return
        if self._pob_data is None:
            self._pob_data = {"gaps": {k: 0.0 for k, _ in CONSTRAINT_KEYS}, "equipped": {}}
        self._pob_data["equipped"][skey] = st
        self._recalc_pob_constraints()
        slbl = SLOT_DEFS.get(skey, (skey, ""))[0]
        self.lbl_status.configure(text=f"✓ Wklejono obecny {slbl} ze schowka i przeliczono braki.", text_color=THEME["TIER_A"])

    def _scan_equipped_gear(self) -> None:
        if self.running_opt:
            return
        self.lbl_status.configure(text="⏳ Minimalizuję i skanuję założone EQ w PoE 2 (Ctrl+C)...", text_color=THEME["TIER_S"])

        def worker():
            from mouse_helper import focus_poe2_window, is_poe2_foreground
            u32 = ctypes.windll.user32
            try:
                self.after(0, self.iconify)
                self.after(0, self.app.root.iconify)
                if self.app._closing_event.wait(0.25):
                    return
                if not is_poe2_foreground():
                    focus_poe2_window()
                    if self.app._closing_event.wait(0.30):
                        return
                pts = equipped_slot_points(self.app.sw, self.app.sh)
                scanned: dict[str, dict[str, float]] = {}
                prev_raw = ""
                for skey, (cx, cy) in pts.items():
                    if self.app._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000):
                        break
                    u32.SetCursorPos(int(cx), int(cy))
                    if self.app._closing_event.wait(0.05):
                        break
                    u32.keybd_event(0x11, 0, 0, 0)
                    u32.keybd_event(0x43, 0, 0, 0)
                    u32.keybd_event(0x43, 0, 2, 0)
                    u32.keybd_event(0x11, 0, 2, 0)
                    if self.app._closing_event.wait(0.06):
                        break
                    raw = self.app._read_clipboard_sync()
                    if raw and raw != prev_raw:
                        prev_raw = raw
                        _det_slot, st = parse_clipboard_equipped_item(raw)
                        if st:
                            scanned[skey] = st
                if self._pob_data is None:
                    self._pob_data = {"gaps": {k: 0.0 for k, _ in CONSTRAINT_KEYS}, "equipped": {}}
                self._pob_data["equipped"].update(scanned)

                def _finish():
                    try:
                        self.app.root.deiconify()
                        self.deiconify()
                        self.focus_force()
                    except Exception:
                        pass
                    self._recalc_pob_constraints()
                    self.lbl_status.configure(text=f"✓ Zeskanowano {len(scanned)}/8 założonych slotów EQ!", text_color=THEME["TIER_A"])

                self.after(0, _finish)
            except Exception as e:
                self.after(0, lambda err=str(e): self.lbl_status.configure(text=f"Błąd skanu EQ: {err}", text_color=THEME["BTN_DANGER"]))

        threading.Thread(target=worker, daemon=True).start()

    def _import_pob(self) -> None:
        path = filedialog.askopenfilename(title="Wybierz plik PoB 2 (.xml)", filetypes=[("PoB XML", "*.xml"), ("All", "*.*")])
        if not path:
            return
        try:
            self._pob_data = parse_pob_xml_full(path)
            for rk, val in (self._pob_data.get("player") or {}).items():
                if rk in self.player_req_vars and val > 0:
                    self.player_req_vars[rk].set(str(int(round(val))))
            self._recalc_pob_constraints()
            self.lbl_status.configure(text="✓ Wczytano braki, itemy i atrybuty z PoB (.xml).", text_color=THEME["TIER_A"])
        except Exception as e:
            self.lbl_status.configure(text=f"Błąd PoB XML: {e}", text_color=THEME["BTN_DANGER"])

    def _run_optimizer(self) -> None:
        if self.running_opt:
            return
        chosen_slots = [k for k, v in self.slot_vars.items() if v.get()]
        if not chosen_slots:
            self.lbl_status.configure(text="Zaznacz przynajmniej 1 slot do wymiany.", text_color=THEME["TIER_S"])
            return
        try:
            budget = max(0.5, float(self.var_budget.get().replace(",", ".").strip() or "20"))
        except ValueError:
            budget = 20.0
        constraints: dict[str, float] = {}
        for k, v in self.constraint_vars.items():
            try:
                val = float(v.get().replace(",", ".").strip() or "0")
                if val > 0:
                    constraints[k] = val
            except ValueError:
                pass
        lbl_to_key = {lbl: k for k, (lbl, _c) in SLOT_DEFS.items()}
        per_slot_filters: dict[str, list[tuple[str, float | None]]] = {k: [] for k in chosen_slots}
        for sid, _d, mv, sv in self.selected_perks:
            try:
                mval = float(mv.get().replace(",", ".").strip()) if mv.get().strip() else None
            except ValueError:
                mval = None
            target_lbl = sv.get()
            if target_lbl == "Wszystkie":
                for sk in chosen_slots:
                    per_slot_filters[sk].append((sid, mval))
            else:
                sk = lbl_to_key.get(target_lbl)
                if sk in per_slot_filters:
                    per_slot_filters[sk].append((sid, mval))

        try:
            min_ms = max(0, int(self.var_boots_ms.get().strip() or "0"))
        except ValueError:
            min_ms = 0
        if min_ms > 0 and "boots" in per_slot_filters and getattr(self.app.stat_db, "loaded", False):
            ms_opts = search_stat_options(self.app.stat_db, "increased movement speed", limit=5)
            if ms_opts:
                ms_sid = ms_opts[0][0]
                if not any(s == ms_sid for s, _v in per_slot_filters["boots"]):
                    per_slot_filters["boots"].append((ms_sid, float(min_ms)))

        player_stats: dict[str, float] = {}
        for rk, rv in self.player_req_vars.items():
            try:
                val = float(rv.get().strip() or "0")
                if val > 0:
                    player_stats[rk] = val
            except ValueError:
                pass

        self.running_opt = True
        self.btn_solve.configure(state="disabled", text="⏳ Pobieram oferty z PoE Trade...")

        def worker():
            try:
                if not self.app._is_trade_bridge_alive():
                    self.after(0, lambda: self.lbl_status.configure(text="PoE Trade niepołączony — zaloguj się w ⚙️ Ustawienia.", text_color=THEME["BTN_DANGER"]))
                    return
                slot_offers = {}
                for idx, skey in enumerate(chosen_slots):
                    slbl = SLOT_DEFS[skey][0]
                    self.after(0, lambda i=idx + 1, tot=len(chosen_slots), sl=slbl: self.lbl_status.configure(
                        text=f"📡 [{i}/{tot}] Pobieram do 20 ofert dla: {sl}...", text_color=THEME["TIER_S"]
                    ))
                    payload = build_slot_search_payload(skey, budget, per_slot_filters.get(skey))
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{self.app.trade_port}/search_items",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=12) as r:
                        res = json.loads(r.read().decode("utf-8"))
                    if res.get("error"):
                        err = str(res["error"])
                        self.after(0, lambda e=err: self.lbl_status.configure(text=f"Błąd PoE Trade: {e}", text_color=THEME["BTN_DANGER"]))
                        return
                    parsed_list = []
                    for raw_it in (res.get("items") or []):
                        oi = parse_trade_offer(raw_it, skey, self.app.market)
                        if oi:
                            parsed_list.append(oi)
                    slot_offers[skey] = mark_price_fixers(parsed_list)
                    if idx + 1 < len(chosen_slots):
                        self.app._closing_event.wait(1.3)

                self._last_slot_offers = slot_offers
                self._last_constraints = constraints
                self._last_budget = budget
                self._last_player_stats = player_stats
                self._pinned_items.clear()
                self._rejected_ids.clear()
                solutions = solve_gear_combination(
                    slot_offers, constraints, max_budget_div=budget, mode=self.var_mode.get(), top_k=3,
                    allow_rune_fill=bool(self.var_rune_fill.get()),
                    player_stats=player_stats,
                    skip_price_fixers=bool(self.var_skip_fixers.get()),
                )
                self.after(0, lambda sol=solutions: self._render_solutions(sol))
            except Exception as e:
                self.after(0, lambda err=str(e): self.lbl_status.configure(text=f"Błąd: {err}", text_color=THEME["BTN_DANGER"]))
            finally:
                self.running_opt = False
                self.after(0, lambda: self.btn_solve.configure(state="normal", text="🔍 Szukaj ofert i złóż najtańszy zestaw") if self.winfo_exists() else None)

        threading.Thread(target=worker, daemon=True).start()

    def _resolve_local(self) -> None:
        if not self._last_slot_offers:
            return
        solutions = solve_gear_combination(
            self._last_slot_offers,
            self._last_constraints,
            max_budget_div=self._last_budget,
            mode=self.var_mode.get(),
            top_k=3,
            allow_rune_fill=bool(self.var_rune_fill.get()),
            pinned_items=self._pinned_items,
            rejected_ids=self._rejected_ids,
            player_stats=getattr(self, "_last_player_stats", None),
            skip_price_fixers=bool(self.var_skip_fixers.get()),
        )
        self._render_solutions(solutions)

    def _toggle_pin_item(self, skey: str, item) -> None:
        cur = self._pinned_items.get(skey)
        if cur is not None and getattr(cur, "item_id", "") == item.item_id:
            self._pinned_items.pop(skey, None)
        else:
            self._pinned_items[skey] = item
            if item.item_id in self._rejected_ids:
                self._rejected_ids.discard(item.item_id)
        self._resolve_local()

    def _reject_item(self, skey: str, item) -> None:
        if item.item_id:
            self._rejected_ids.add(item.item_id)
        cur = self._pinned_items.get(skey)
        if cur is not None and getattr(cur, "item_id", "") == item.item_id:
            self._pinned_items.pop(skey, None)
        self._resolve_local()

    def _reset_pins_rejects(self) -> None:
        self._pinned_items.clear()
        self._rejected_ids.clear()
        self._resolve_local()

    def _render_solutions(self, solutions) -> None:
        for w in self.results_box.winfo_children():
            w.destroy()
        if self._pinned_items or self._rejected_ids:
            bar = ctk.CTkFrame(self.results_box, fg_color="transparent")
            bar.pack(fill="x", padx=6, pady=(4, 2))
            ctk.CTkLabel(
                bar,
                text=f"Przypięte: {len(self._pinned_items)} • Odrzucone: {len(self._rejected_ids)}",
                font=("Segoe UI", 9, "bold"), text_color=THEME["ACCENT_GOLD"],
            ).pack(side="left")
            ctk.CTkButton(
                bar, text="↺ Reset", width=64, height=22, font=("Segoe UI", 9),
                fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
                command=self._reset_pins_rejects,
            ).pack(side="right")

        if not solutions:
            self.lbl_status.configure(text="Brak kombinacji spełniających progi w tym budżecie.", text_color=THEME["TIER_S"])
            return
        self.lbl_status.configure(text=f"✓ Znaleziono {len(solutions)} najlepszych zestawów!", text_color=THEME["TIER_A"])
        for idx, sol in enumerate(solutions, 1):
            card = ctk.CTkFrame(self.results_box, fg_color=THEME["BG_CARD"], corner_radius=8, border_width=1, border_color=THEME["BORDER_SUBTLE"])
            card.pack(fill="x", padx=6, pady=6)
            sock_txt = f" • +{sol.free_sockets} wolnych socketów" if sol.free_sockets > 0 else ""
            hdr = f"Zestaw #{idx} — Razem: {self.app.market.format_price(sol.total_div)}{sock_txt}"
            ctk.CTkLabel(card, text=hdr, font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(anchor="w", padx=10, pady=(6, 2))
            t = sol.totals
            stat_line = (
                f"+{int(t.get('life',0))} Life | Fire +{int(t.get('fire_res',0))}% | Cold +{int(t.get('cold_res',0))}% | "
                f"Light +{int(t.get('light_res',0))}% | Chaos +{int(t.get('chaos_res',0))}% | Spirit +{int(t.get('spirit',0))} | DPS: {int(sol.dps_score)}"
            )
            ctk.CTkLabel(card, text=stat_line, font=("Segoe UI", 9), text_color=THEME["TIER_A"]).pack(anchor="w", padx=10, pady=(0, 4))
            for skey, item in sol.items.items():
                slbl = SLOT_DEFS.get(skey, (skey, ""))[0]
                row = ctk.CTkFrame(card, fg_color="transparent")
                row.pack(fill="x", padx=10, pady=2)
                is_pinned = skey in self._pinned_items and getattr(self._pinned_items[skey], "item_id", "") == item.item_id
                age_part = f" [{item.age_text}]" if getattr(item, "age_text", "") else ""
                warn_part = "⚠ " if getattr(item, "price_fixer_warn", False) else ""
                ctk.CTkLabel(
                    row, text=f"{'📌 ' if is_pinned else ''}{warn_part}{slbl}: {item.title} ({item.price_text}{age_part})",
                    font=("Segoe UI", 9, "bold" if is_pinned else "normal"),
                    text_color=THEME["ACCENT_GOLD"] if is_pinned else THEME["TEXT_MAIN"], anchor="w",
                ).pack(side="left", fill="x", expand=True)

                mods_box = ctk.CTkFrame(card, fg_color=THEME["BG_INNER"], corner_radius=6)
                mods_visible = {"open": False}

                def _toggle_mods(mb=mods_box, mv=mods_visible, it=item, rw=row):
                    if mv["open"]:
                        mb.pack_forget()
                        mv["open"] = False
                    else:
                        for cw in mb.winfo_children():
                            cw.destroy()
                        txt = "\n".join(it.mods) if it.mods else "Brak opisów modów."
                        ctk.CTkLabel(mb, text=txt, font=("Segoe UI", 8), text_color=THEME["TEXT_MUTED"], justify="left", anchor="w", wraplength=410).pack(fill="x", padx=8, pady=4)
                        mb.pack(fill="x", padx=14, pady=(0, 4), after=rw)
                        mv["open"] = True

                if item.hideout_token or item.trade_url:
                    ctk.CTkButton(
                        row, text="🏠", width=28, height=22, font=("Segoe UI", 10),
                        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
                        command=lambda it=item: self._travel_to_item(it),
                    ).pack(side="right", padx=(2, 0))
                ctk.CTkButton(
                    row, text="ℹ", width=24, height=22, font=("Segoe UI", 9, "bold"),
                    fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
                    command=_toggle_mods,
                ).pack(side="right", padx=2)
                ctk.CTkButton(
                    row, text="✕", width=24, height=22, font=("Segoe UI", 9, "bold"),
                    fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"],
                    command=lambda s=skey, it=item: self._reject_item(s, it),
                ).pack(side="right", padx=2)
                ctk.CTkButton(
                    row, text="📌", width=26, height=22, font=("Segoe UI", 9),
                    fg_color=THEME["TIER_S"] if is_pinned else THEME["BTN_SECONDARY"],
                    text_color=THEME["BG_ROOT"] if is_pinned else THEME["TEXT_MAIN"],
                    hover_color=THEME["BTN_SECONDARY_HOVER"],
                    command=lambda s=skey, it=item: self._toggle_pin_item(s, it),
                ).pack(side="right", padx=2)

    def _travel_to_item(self, item) -> None:
        if item.hideout_token:
            def worker():
                try:
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{self.app.trade_port}/travel_hideout",
                        data=json.dumps({"token": item.hideout_token}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=8) as r:
                        res = json.loads(r.read().decode("utf-8"))
                    if res.get("ok"):
                        self.after(0, lambda: self.lbl_status.configure(
                            text=f"✓ Teleport do Hideoutu wysłany — {item.title} podświetli się w sklepie!",
                            text_color=THEME["TIER_A"],
                        ))
                        return
                except Exception:
                    pass
                if item.trade_url:
                    webbrowser.open(item.trade_url)
                self.after(0, lambda: self.lbl_status.configure(
                    text="Otwarto ofertę na PoE Trade (kliknij Travel to Hideout na stronie).",
                    text_color=THEME["TIER_S"],
                ))

            threading.Thread(target=worker, daemon=True).start()
        elif item.trade_url:
            webbrowser.open(item.trade_url)
