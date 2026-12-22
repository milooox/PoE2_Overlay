"""Okno Multi-Slot Gear Optimizer (Constraint Solver) z wyszukiwarką perków na żywo."""
from __future__ import annotations

import ctypes
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, simpledialog
import customtkinter as ctk

from gear_optimizer import (
    ANY_SLOT_TARGET,
    CONSTRAINT_KEYS,
    DEFAULT_GEAR_PRESETS,
    SLOT_DEFS,
    SUM_ALL_SLOTS_TARGET,
    build_slot_search_payload,
    compute_adaptive_weights,
    compute_effective_constraints,
    compute_max_slot_div,
    compute_missing_from_stripped,
    compute_rune_plan,
    diagnose_solver_failure,
    equipped_slot_points,
    mark_price_fixers,
    offer_matches_perk,
    offer_perk_value,
    parse_clipboard_equipped_item,
    parse_pob_xml_full,
    parse_trade_offer,
    prune_slot_pool,
    search_stat_options,
    solve_gear_combination,
    solve_nearest_combination,
)
from gear_paperdoll import EquipmentPaperdoll
from ui_theme import THEME, enable_dark_titlebar


class GearOptimizerWindow(ctk.CTkToplevel):
    """Narzędzie do składania najtańszego/najmocniejszego zestawu itemów pod progi (resy, atrybuty, spirit)."""

    def __init__(self, app) -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Multi-Slot Gear Optimizer — PoE2 Helper")
        self.geometry("1400x880")
        self.minsize(1200, 760)
        self.resizable(True, True)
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
        self._search_cancel_event = threading.Event()
        self.running_opt = False

        self._ensure_default_presets()
        self._build_ui()
        self.bind("<Destroy>", self._on_win_destroy)
        self._ensure_stats_loaded()

    def _on_win_destroy(self, event) -> None:
        if event.widget is self:
            self._search_cancel_event.set()
            if hasattr(self, "paperdoll"):
                self.paperdoll.destroy_tooltip()

    def _ensure_default_presets(self) -> None:
        import copy
        presets = self.app.cfg.setdefault("gear_opt_presets", {})
        changed = False
        for name, data in DEFAULT_GEAR_PRESETS.items():
            cur = presets.get(name)
            if cur is None:
                presets[name] = copy.deepcopy(data)
                changed = True
            elif name in DEFAULT_GEAR_PRESETS and isinstance(cur, dict):
                cur_lvl = str((cur.get("player_req") or {}).get("lvl", ""))
                cur_perks = cur.get("perks") or []
                has_raw_keys = any(len(p) >= 4 and p[3] in SLOT_DEFS for p in cur_perks)
                has_old_chaos_perk = any(len(p) >= 1 and p[0] == "explicit.stat_2923486259" for p in cur_perks)
                if cur_lvl == "88" or has_raw_keys or has_old_chaos_perk or "defense_pref" not in cur:
                    presets[name] = copy.deepcopy(data)
                    changed = True
        if changed:
            self.app._save_config()

    def _build_ui(self) -> None:
        left = ctk.CTkScrollableFrame(
            self, fg_color=THEME["BG_CARD"], corner_radius=12,
            border_width=1, border_color=THEME["BORDER_SUBTLE"], width=540,
        )
        left.pack(side="left", fill="both", padx=(14, 8), pady=14)

        right = ctk.CTkFrame(
            self, fg_color=THEME["BG_CARD"], corner_radius=12,
            border_width=1, border_color=THEME["BORDER_SUBTLE"],
        )
        right.pack(side="right", fill="both", expand=True, padx=(0, 14), pady=14)

        # --- Lewy panel: 1. Preset/Budżet/Cel -> 2. Progi łączne -> 3. Perki na slot ---
        ctk.CTkLabel(
            left, text="1. Preset, budżet i cel wyszukiwania",
            font=("Segoe UI", 13, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(6, 2))
        pr_row = ctk.CTkFrame(left, fg_color="transparent")
        pr_row.pack(fill="x", padx=12, pady=(2, 6))
        ctk.CTkLabel(pr_row, text="Preset:", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MUTED"]).pack(side="left")
        self.var_preset = tk.StringVar(value="— Wybierz —")
        self.opt_preset = ctk.CTkOptionMenu(
            pr_row, values=self._preset_names(), variable=self.var_preset, width=265, height=30,
            font=("Segoe UI", 11), fg_color=THEME["BG_INNER"], button_color=THEME["BTN_SECONDARY"],
            command=self._load_preset,
        )
        self.opt_preset.pack(side="left", padx=(6, 6))
        ctk.CTkButton(
            pr_row, text="💾 Zapisz", width=86, height=30, corner_radius=6, font=("Segoe UI", 11, "bold"),
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], command=self._save_preset,
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            pr_row, text="🗑", width=34, height=30, corner_radius=6, font=("Segoe UI", 11),
            fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"], command=self._delete_preset,
        ).pack(side="left", padx=2)

        top_r = ctk.CTkFrame(left, fg_color="transparent")
        top_r.pack(fill="x", padx=12, pady=(2, 6))
        ctk.CTkLabel(top_r, text="Budżet (Div):", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MAIN"]).pack(side="left")
        self.var_budget = tk.StringVar(value="20")
        ctk.CTkEntry(
            top_r, textvariable=self.var_budget, width=60, height=30, justify="center",
            font=("Segoe UI", 11, "bold"),
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["ACCENT_GOLD"],
        ).pack(side="left", padx=(6, 10))
        ctk.CTkLabel(top_r, text="Max/slot:", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MUTED"]).pack(side="left")
        self.var_max_per_slot = tk.StringVar(value="")
        ctk.CTkEntry(
            top_r, textvariable=self.var_max_per_slot, width=64, height=30, justify="center",
            placeholder_text="auto", font=("Segoe UI", 11),
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["TEXT_MAIN"],
        ).pack(side="left", padx=(6, 6))
        ctk.CTkLabel(top_r, text="(puste = auto limit)", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"]).pack(side="left")

        mode_r = ctk.CTkFrame(left, fg_color="transparent")
        mode_r.pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(mode_r, text="Tryb:", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 8))
        self.var_mode = tk.StringVar(value="cheapest")
        self._mode_lbl_to_key = {"Najtańsze": "cheapest", "Max Obrona": "max_defense", "Max Staty": "max_stats"}
        self._mode_key_to_lbl = {v: k for k, v in self._mode_lbl_to_key.items()}
        self.seg_mode = ctk.CTkSegmentedButton(
            mode_r, values=["Najtańsze", "Max Obrona", "Max Staty"],
            command=lambda v: self.var_mode.set(self._mode_lbl_to_key.get(v, "cheapest")),
            height=30, font=("Segoe UI", 11, "bold"),
        )
        self.seg_mode.set("Najtańsze")
        self.seg_mode.pack(side="left", fill="x", expand=True)

        def_r = ctk.CTkFrame(left, fg_color="transparent")
        def_r.pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(def_r, text="Obrona:", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 8))
        self.var_defense_pref = tk.StringVar(value="armour")
        self._def_lbl_to_key = {
            "🛡 Armour": "armour",
            "💨 Evasion": "evasion",
            "🛡+💨 Arm/EV": "armour_evasion",
            "🔷 ES": "es",
        }
        self._def_key_to_lbl = {v: k for k, v in self._def_lbl_to_key.items()}
        self.seg_defense = ctk.CTkSegmentedButton(
            def_r, values=list(self._def_lbl_to_key.keys()),
            command=lambda v: self.var_defense_pref.set(self._def_lbl_to_key.get(v, "armour")),
            height=28, font=("Segoe UI", 11, "bold"),
        )
        self.seg_defense.set("🛡 Armour")
        self.seg_defense.pack(side="left", fill="x", expand=True)

        eq_r = ctk.CTkFrame(left, fg_color="transparent")
        eq_r.pack(fill="x", padx=12, pady=(2, 6))
        ctk.CTkButton(
            eq_r, text="🔍 Skanuj EQ (w grze)", width=180, height=32, corner_radius=7,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self._scan_equipped_gear,
        ).pack(side="left")
        ctk.CTkButton(
            eq_r, text="📋 Wklej item", width=130, height=32, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self._paste_equipped_item,
        ).pack(side="left", padx=8)
        ctk.CTkButton(
            eq_r, text="📂 PoB .xml", width=116, height=32, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self._import_pob,
        ).pack(side="right")

        self.slot_vars: dict[str, tk.BooleanVar] = {}
        defaults_on = {"ring_2", "belt", "boots"}
        for skey in SLOT_DEFS:
            self.slot_vars[skey] = tk.BooleanVar(value=skey in defaults_on)

        self.var_include_replaced = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            left, text="Uwzględnij staty zdejmowanych itemów (z PoB)",
            variable=self.var_include_replaced,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
            command=self._recalc_pob_constraints,
        ).pack(anchor="w", padx=12, pady=(2, 3))

        rune_r = ctk.CTkFrame(left, fg_color="transparent")
        rune_r.pack(fill="x", padx=12, pady=(0, 3))
        self.var_rune_fill = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            rune_r, text="Uwzględnij puste sockety (+18% Ele Res)",
            variable=self.var_rune_fill,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
            command=self._resolve_local,
        ).pack(side="left")
        ctk.CTkLabel(rune_r, text="Wolne w EQ:", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(10, 4))
        self.var_extra_sockets = tk.StringVar(value="0")
        ent_extra_sock = ctk.CTkEntry(
            rune_r, textvariable=self.var_extra_sockets, width=42, height=26, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
        )
        ent_extra_sock.pack(side="left")
        ent_extra_sock.bind("<Return>", lambda _e: self._resolve_local())
        ent_extra_sock.bind("<FocusOut>", lambda _e: self._resolve_local())

        opt_r = ctk.CTkFrame(left, fg_color="transparent")
        opt_r.pack(fill="x", padx=12, pady=(2, 6))
        self.var_skip_fixers = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opt_r, text="Odrzuć price-fixery", variable=self.var_skip_fixers,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
            command=self._resolve_local,
        ).pack(side="left")
        ctk.CTkLabel(opt_r, text="Min MS% Buty:", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(14, 6))
        self.var_boots_ms = tk.StringVar(value="25")
        self.var_boots_ms.trace_add("write", lambda *_: self._refresh_paperdoll())
        ctk.CTkEntry(
            opt_r, textvariable=self.var_boots_ms, width=52, height=28, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
        ).pack(side="left")

        opt_r2 = ctk.CTkFrame(left, fg_color="transparent")
        opt_r2.pack(fill="x", padx=12, pady=(0, 6))
        self.var_non_unique = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            opt_r2, text="Bez Uników (tylko Rare/Magic)", variable=self.var_non_unique,
            fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
        ).pack(side="left")
        ctk.CTkLabel(opt_r2, text="Ofert/slot:", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(14, 6))
        self.var_offers_limit = tk.StringVar(value="40")
        ctk.CTkSegmentedButton(
            opt_r2, values=["20", "40", "60"], variable=self.var_offers_limit,
            height=26, font=("Segoe UI", 10, "bold"),
            selected_color=THEME["BTN_PRIMARY"], selected_hover_color=THEME["BTN_PRIMARY_HOVER"],
            unselected_color=THEME["BG_INNER"], unselected_hover_color=THEME["BG_HOVER"],
        ).pack(side="left")

        req_r = ctk.CTkFrame(left, fg_color="transparent")
        req_r.pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(req_r, text="Max req (0=ignoruj):", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left")
        self.player_req_vars: dict[str, tk.StringVar] = {}
        for rk, rlbl in (("lvl", "Lvl"), ("str", "Str"), ("dex", "Dex"), ("int", "Int")):
            rv = tk.StringVar(value="0")
            self.player_req_vars[rk] = rv
            ctk.CTkLabel(req_r, text=rlbl, font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(8, 2))
            ctk.CTkEntry(
                req_r, textvariable=rv, width=48, height=26, justify="center",
                fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
            ).pack(side="left")

        strip_f = ctk.CTkFrame(left, fg_color=THEME["BG_INNER"], corner_radius=8)
        strip_f.pack(fill="x", padx=12, pady=(6, 8))
        ctk.CTkLabel(strip_f, text="🧮 Mam po zdjęciu EQ:", font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(anchor="w", padx=10, pady=(6, 4))
        srow = ctk.CTkFrame(strip_f, fg_color="transparent")
        srow.pack(fill="x", padx=10, pady=(0, 8))
        self.stripped_res_vars: dict[str, tk.StringVar] = {}
        for rk, rlbl in (("fire_res", "F"), ("cold_res", "C"), ("light_res", "L"), ("chaos_res", "Ch")):
            sv = tk.StringVar(value="0")
            self.stripped_res_vars[rk] = sv
            ctk.CTkLabel(srow, text=f"{rlbl}:", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(2, 2))
            ctk.CTkEntry(
                srow, textvariable=sv, width=48, height=28, justify="center",
                fg_color=THEME["BG_CARD"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
            ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            srow, text="⚡ Wylicz braki (75%)", height=28, corner_radius=6,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self._apply_stripped_calc,
        ).pack(side="right")

        ctk.CTkLabel(
            left, text="2. Progi łączne (solver rozłoży na dowolne sloty)",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(4, 4))
        cgrid = ctk.CTkFrame(left, fg_color="transparent")
        cgrid.pack(fill="x", padx=12, pady=(0, 8))
        self.constraint_vars: dict[str, tk.StringVar] = {}
        for idx, (ckey, clbl) in enumerate(CONSTRAINT_KEYS):
            var = tk.StringVar(value="0")
            self.constraint_vars[ckey] = var
            f = ctk.CTkFrame(cgrid, fg_color="transparent")
            f.grid(row=idx // 3, column=idx % 3, sticky="ew", padx=4, pady=3)
            ctk.CTkLabel(f, text=clbl, font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left")
            ctk.CTkEntry(
                f, textvariable=var, width=52, height=28, justify="center",
                fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 11),
            ).pack(side="right")
        for c in range(3):
            cgrid.grid_columnconfigure(c, weight=1)

        ctk.CTkLabel(
            left, text="3. Perki na konkretny slot (np. +2 Melee na Rękawice)",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
        ).pack(anchor="w", padx=12, pady=(6, 4))
        self.var_perk_q = tk.StringVar()
        self.var_perk_q.trace_add("write", lambda *_: self._refresh_perk_dropdown())
        self.entry_perk = ctk.CTkEntry(
            left, textvariable=self.var_perk_q, height=32, font=("Segoe UI", 11),
            placeholder_text="np. fire res, melee, lub 'not lightning' aby wykluczyć...",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["TEXT_MAIN"],
        )
        self.entry_perk.pack(fill="x", padx=12, pady=(0, 6))

        perk_list_box = ctk.CTkFrame(left, fg_color=THEME["BG_INNER"], corner_radius=6)
        perk_list_box.pack(fill="x", padx=12, pady=(0, 6))
        perk_scroll = tk.Scrollbar(perk_list_box, orient="vertical")
        perk_scroll.pack(side="right", fill="y", padx=(0, 2), pady=2)
        self.perk_listbox = tk.Listbox(
            perk_list_box, height=5, bg=THEME["BG_INNER"], fg=THEME["TEXT_MAIN"],
            selectbackground=THEME["BTN_PRIMARY"], relief="flat", bd=0, font=("Segoe UI", 11),
            yscrollcommand=perk_scroll.set,
        )
        self.perk_listbox.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=2)
        perk_scroll.config(command=self.perk_listbox.yview)

        def _on_perk_wheel(event):
            steps = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
            self.perk_listbox.yview_scroll(steps * 2, "units")
            return "break"

        self.perk_listbox.bind("<MouseWheel>", _on_perk_wheel)
        perk_scroll.bind("<MouseWheel>", _on_perk_wheel)
        self.perk_listbox.bind("<Double-Button-1>", lambda _e: self._add_selected_perk())
        self.perk_listbox.bind("<Return>", lambda _e: self._add_selected_perk())

        chips_r = ctk.CTkFrame(left, fg_color="transparent")
        chips_r.pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(chips_r, text="⚡", font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"]).pack(side="left", padx=(0, 4))
        for chip_lbl, chip_q in (
            ("Reduced Req", "Attribute Requirements"),
            ("+2 Melee", "Level of all Melee Skills"),
            ("Flat Phys", "Physical Damage to Attacks"),
            ("Mana Leech", "as Mana"),
            ("Atk Speed", "Attack Speed"),
            ("+STR", "to Strength"),
            ("Spirit", "to Spirit"),
        ):
            ctk.CTkButton(
                chips_r, text=chip_lbl, height=24, width=0, corner_radius=6,
                fg_color=THEME["BG_INNER"], hover_color=THEME["BG_HOVER"],
                text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 9, "bold"),
                command=lambda q=chip_q: self._quick_fill_perk_search(q),
            ).pack(side="left", padx=2)

        add_row = ctk.CTkFrame(left, fg_color="transparent")
        add_row.pack(fill="x", padx=12, pady=(0, 6))
        self.var_perk_target = tk.StringVar(value=ANY_SLOT_TARGET)
        slot_opts = [ANY_SLOT_TARGET, SUM_ALL_SLOTS_TARGET, "Wszystkie"] + [lbl for _k, (lbl, _c) in SLOT_DEFS.items()]
        self.opt_perk_target = ctk.CTkOptionMenu(
            add_row, values=slot_opts, variable=self.var_perk_target,
            width=160, height=30, font=("Segoe UI", 11),
            fg_color=THEME["BG_INNER"], button_color=THEME["BTN_SECONDARY"],
            command=lambda v: self.paperdoll.set_target_slot(v) if hasattr(self, "paperdoll") else None,
        )
        self.opt_perk_target.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            add_row, text="+ Dodaj perk", height=30, corner_radius=7,
            fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
            font=("Segoe UI", 11, "bold"), command=self._add_selected_perk,
        ).pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(
            add_row, text="🚫 Wyklucz (NOT)", width=118, height=30, corner_radius=7,
            fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"],
            font=("Segoe UI", 11, "bold"), command=lambda: self._add_selected_perk(exclude=True),
        ).pack(side="left")

        self.perks_frame = ctk.CTkFrame(left, fg_color=THEME["BG_INNER"], corner_radius=8)
        self.perks_frame.pack(fill="x", padx=12, pady=(0, 10))

        # --- Prawy panel: Wizualizacja EQ (Paperdoll) + Start + Wyniki ---
        self.paperdoll = EquipmentPaperdoll(
            right,
            on_toggle_slot=self._toggle_slot_from_paperdoll,
            on_select_target=self._set_perk_target_from_paperdoll,
            get_slot_info=self._get_paperdoll_slot_info,
        )
        self.paperdoll.pack(fill="x", padx=12, pady=(12, 8))

        solve_row = ctk.CTkFrame(right, fg_color="transparent")
        solve_row.pack(fill="x", padx=12, pady=(0, 6))
        self.btn_solve = ctk.CTkButton(
            solve_row, text="🔍 Szybkie szukanie", height=42, corner_radius=10,
            fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
            font=("Segoe UI", 12, "bold"), command=lambda: self._run_optimizer(deep=False),
        )
        self.btn_solve.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.btn_deep_solve = ctk.CTkButton(
            solve_row, text="🧠 Głębokie szukanie", height=42, corner_radius=10,
            fg_color="#6D28D9", hover_color="#5B21B6",
            font=("Segoe UI", 12, "bold"), command=lambda: self._run_optimizer(deep=True),
        )
        self.btn_deep_solve.pack(side="left", fill="x", expand=True, padx=4)
        self.btn_stop_solve = ctk.CTkButton(
            solve_row, text="⏹ Stop", width=84, height=42, corner_radius=10,
            fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"],
            font=("Segoe UI", 12, "bold"), state="disabled", command=self._stop_optimizer,
        )
        self.btn_stop_solve.pack(side="left", padx=(4, 0))

        self.lbl_status = ctk.CTkLabel(
            right, text="Ustaw progi / perki i kliknij Szukaj (wymaga połączenia z PoE Trade).",
            font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
            fg_color=THEME["BG_INNER"], corner_radius=8, height=34, wraplength=680,
        )
        self.lbl_status.pack(fill="x", padx=12, pady=(0, 8))

        self.results_box = ctk.CTkScrollableFrame(right, fg_color=THEME["BG_INNER"], corner_radius=10)
        self.results_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _ensure_stats_loaded(self) -> None:
        # Zawsze pokaż popularne podpowiedzi natychmiast (działa też zanim /stats się załaduje)
        self._refresh_perk_dropdown()
        if getattr(self.app.stat_db, "loaded", False):
            return

        def worker():
            try:
                if not self.app.trade_client.is_alive():
                    return
                if self.app.trade_client.ensure_stats_loaded(self.app.stat_db, timeout=10.0):
                    self.after(0, lambda: self._refresh_perk_dropdown() if self.winfo_exists() else None)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _quick_fill_perk_search(self, phrase: str) -> None:
        self.var_perk_q.set(phrase)
        self._refresh_perk_dropdown()
        if self._filtered_stats:
            self.perk_listbox.selection_clear(0, "end")
            self.perk_listbox.selection_set(0)
            self.perk_listbox.see(0)

    def _refresh_perk_dropdown(self) -> None:
        q = self.var_perk_q.get()
        self._filtered_stats = search_stat_options(self.app.stat_db, q, limit=35)
        self.perk_listbox.delete(0, "end")
        if not self._filtered_stats:
            self.perk_listbox.insert("end", "Brak dopasowania — spróbuj np.: reduced req, life, melee, phys, leech, ms")
            return
        for _sid, disp in self._filtered_stats:
            self.perk_listbox.insert("end", disp)

    def _apply_stripped_calc(self) -> None:
        cur: dict[str, float] = {}
        for k, sv in self.stripped_res_vars.items():
            try:
                cur[k] = float(sv.get().replace(",", ".").replace("%", "").strip() or "0")
            except ValueError:
                cur[k] = 0.0
        missing = compute_missing_from_stripped(cur, ele_cap=75.0, chaos_cap=75.0)
        for k, val in missing.items():
            if k in self.constraint_vars:
                self.constraint_vars[k].set(str(int(round(val))))
        self._refresh_paperdoll()
        self.lbl_status.configure(
            text=(
                f"✓ Wyliczono braki (do 75%): F {int(missing['fire_res'])}% | C {int(missing['cold_res'])}% | "
                f"L {int(missing['light_res'])}% | Ch {int(missing['chaos_res'])}%"
            ),
            text_color=THEME["TIER_A"],
        )

    def _refresh_paperdoll(self) -> None:
        if hasattr(self, "paperdoll"):
            self.paperdoll.refresh()

    def _toggle_slot_from_paperdoll(self, slot_key: str) -> None:
        if slot_key in self.slot_vars:
            self.slot_vars[slot_key].set(not self.slot_vars[slot_key].get())
            self._recalc_pob_constraints()
            self._refresh_paperdoll()

    def _set_perk_target_from_paperdoll(self, slot_key: str) -> None:
        if slot_key in SLOT_DEFS:
            lbl = SLOT_DEFS[slot_key][0]
            self.var_perk_target.set(lbl)
            self.paperdoll.set_target_slot(slot_key)

    def _get_paperdoll_slot_info(self, slot_key: str) -> tuple[bool, list[tuple[str, str]], int, dict[str, float]]:
        is_active = bool(self.slot_vars.get(slot_key).get()) if slot_key in self.slot_vars else False
        target_lbl = SLOT_DEFS.get(slot_key, (slot_key, ""))[0]
        slot_perks: list[tuple[str, str]] = []
        for _sid, disp, mv, sv in self.selected_perks:
            cur_sv = sv.get()
            if cur_sv == target_lbl or cur_sv == slot_key or cur_sv in ("Wszystkie", ANY_SLOT_TARGET, SUM_ALL_SLOTS_TARGET):
                slot_perks.append((disp, mv.get()))
        try:
            boots_ms = max(0, int(self.var_boots_ms.get().strip() or "0"))
        except ValueError:
            boots_ms = 0
        cons: dict[str, float] = {}
        for k, v in self.constraint_vars.items():
            try:
                val = float(v.get().replace(",", ".").strip() or "0")
                if val > 0:
                    cons[k] = val
            except ValueError:
                pass
        return is_active, slot_perks, boots_ms, cons

    def _add_selected_perk(self, exclude: bool = False) -> None:
        sel = self.perk_listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if idx < 0 or idx >= len(self._filtered_stats):
            return
        sid, disp = self._filtered_stats[idx]
        raw_q = self.var_perk_q.get().strip().lower()
        is_not = bool(exclude or raw_q.startswith("not ") or raw_q.startswith("!"))
        target = self.var_perk_target.get() or ANY_SLOT_TARGET
        if is_not:
            if not sid.startswith("!"):
                sid = f"!{sid}"
            if not disp.startswith("[NOT] "):
                disp = f"[NOT] {disp}"
            if target in (ANY_SLOT_TARGET, SUM_ALL_SLOTS_TARGET):
                target = "Wszystkie"
        if any(s == sid and sv.get() == target for s, _d, _v, sv in self.selected_perks):
            return
        mv = tk.StringVar(value="0" if is_not else "1")
        mv.trace_add("write", lambda *_: self._refresh_paperdoll())
        sv = tk.StringVar(value=target)
        sv.trace_add("write", lambda *_: self._refresh_paperdoll())
        self.selected_perks.append((sid, disp, mv, sv))
        self._render_selected_perks()

    def _render_selected_perks(self) -> None:
        for w in self.perks_frame.winfo_children():
            w.destroy()
        slot_opts = [ANY_SLOT_TARGET, SUM_ALL_SLOTS_TARGET, "Wszystkie"] + [lbl for _k, (lbl, _c) in SLOT_DEFS.items()]
        for sid, disp, mv, sv in self.selected_perks:
            row = ctk.CTkFrame(self.perks_frame, fg_color="transparent")
            row.pack(fill="x", padx=6, pady=3)
            is_not = sid.startswith("!")
            ctk.CTkLabel(
                row, text=disp[:34],
                font=("Segoe UI", 11, "bold" if is_not else "normal"),
                text_color="#FCA5A5" if is_not else THEME["TEXT_MAIN"],
                anchor="w",
            ).pack(side="left", fill="x", expand=True)
            ctk.CTkOptionMenu(
                row, values=slot_opts, variable=sv, width=132, height=26, font=("Segoe UI", 10),
                fg_color=THEME["BG_CARD"], button_color=THEME["BTN_SECONDARY"],
                command=lambda _v: self._refresh_paperdoll(),
            ).pack(side="left", padx=4)
            ctk.CTkEntry(row, textvariable=mv, width=48, height=26, justify="center", font=("Segoe UI", 11)).pack(side="left", padx=3)
            ctk.CTkButton(
                row, text="✕", width=28, height=26, font=("Segoe UI", 11, "bold"),
                fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"],
                command=lambda s=sid, t=sv.get(): self._remove_perk(s, t),
            ).pack(side="right")
        self._refresh_paperdoll()

    def _remove_perk(self, sid: str, target: str | None = None) -> None:
        self.selected_perks = [
            (s, d, v, sv) for s, d, v, sv in self.selected_perks
            if not (s == sid and (target is None or sv.get() == target))
        ]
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
        self._refresh_paperdoll()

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
            "max_per_slot": self.var_max_per_slot.get().strip(),
            "mode": self.var_mode.get(),
            "defense_pref": self.var_defense_pref.get(),
            "slots": [k for k, v in self.slot_vars.items() if v.get()],
            "constraints": {k: v.get() for k, v in self.constraint_vars.items()},
            "player_req": {k: v.get() for k, v in self.player_req_vars.items()},
            "boots_ms": self.var_boots_ms.get(),
            "extra_sockets": self.var_extra_sockets.get().strip() or "0",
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
        self.var_max_per_slot.set(str(p.get("max_per_slot", "")))
        mode_val = str(p.get("mode", "cheapest"))
        if mode_val == "max_armour":
            mode_val = "max_defense"
        self.var_mode.set(mode_val)
        if hasattr(self, "seg_mode"):
            self.seg_mode.set(self._mode_key_to_lbl.get(mode_val, "Najtańsze"))
        def_val = str(p.get("defense_pref", "armour"))
        self.var_defense_pref.set(def_val)
        if hasattr(self, "seg_defense"):
            self.seg_defense.set(self._def_key_to_lbl.get(def_val, "🛡 Armour"))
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
        self.var_extra_sockets.set(str(p.get("extra_sockets", "0")))
        self.selected_perks = []
        for sid, disp, mv, sv in (p.get("perks") or []):
            mv_var = tk.StringVar(value=str(mv))
            mv_var.trace_add("write", lambda *_: self._refresh_paperdoll())
            sv_var = tk.StringVar(value=SLOT_DEFS[sv][0] if sv in SLOT_DEFS else str(sv))
            sv_var.trace_add("write", lambda *_: self._refresh_paperdoll())
            self.selected_perks.append((sid, disp, mv_var, sv_var))
        self._render_selected_perks()
        self._refresh_paperdoll()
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

    def _find_stat_id(self, needle: str) -> str | None:
        if not self.app.stat_db.entries:
            return None
        nl = needle.lower()
        for _tmpl, sid, txt, gid in self.app.stat_db.entries:
            if gid == "explicit" and nl in txt.lower():
                return sid
        for _tmpl, sid, txt, _gid in self.app.stat_db.entries:
            if nl in txt.lower():
                return sid
        return None

    def _build_res_weight_group(self, constraints: dict[str, float], num_slots: int, scale: float = 1.0) -> dict | None:
        total_ele = (
            float(constraints.get("fire_res", 0) or 0)
            + float(constraints.get("cold_res", 0) or 0)
            + float(constraints.get("light_res", 0) or 0)
        )
        total_chaos = float(constraints.get("chaos_res", 0) or 0)
        total_life = float(constraints.get("life", 0) or 0)
        total_str = float(constraints.get("str", 0) or 0)
        total_dex = float(constraints.get("dex", 0) or 0)
        total_int = float(constraints.get("int", 0) or 0)
        total_spirit = float(constraints.get("spirit", 0) or 0)
        if (
            total_ele <= 0
            and total_chaos <= 0
            and total_life <= 0
            and total_str <= 0
            and total_dex <= 0
            and total_int <= 0
            and total_spirit <= 0
        ):
            return None
        if not self.app.stat_db.loaded:
            self.app.trade_client.ensure_stats_loaded(self.app.stat_db)
        if not self.app.stat_db.entries:
            return None

        flts = []
        if total_ele > 0:
            for needle, w in (
                ("to Fire Resistance", 1),
                ("to Cold Resistance", 1),
                ("to Lightning Resistance", 1),
                ("to all Elemental Resistances", 3),
            ):
                sid = self._find_stat_id(needle)
                if sid:
                    flts.append({"id": sid, "value": {"weight": w}})
        if total_chaos > 0:
            sid_ch = self._find_stat_id("to Chaos Resistance")
            if sid_ch:
                flts.append({"id": sid_ch, "value": {"weight": 2.5}})
        if total_life > 0:
            sid_hp = self._find_stat_id("to maximum Life")
            if sid_hp:
                flts.append({"id": sid_hp, "value": {"weight": 0.5}})
        if total_str > 0:
            sid_s = self._find_stat_id("to Strength")
            if sid_s:
                flts.append({"id": sid_s, "value": {"weight": 1.5}})
        if total_dex > 0:
            sid_d = self._find_stat_id("to Dexterity")
            if sid_d:
                flts.append({"id": sid_d, "value": {"weight": 1.5}})
        if total_int > 0:
            sid_i = self._find_stat_id("to Intelligence")
            if sid_i:
                flts.append({"id": sid_i, "value": {"weight": 1.5}})
        if total_str > 0 or total_dex > 0 or total_int > 0:
            sid_all = self._find_stat_id("to all Attributes")
            if sid_all:
                flts.append({"id": sid_all, "value": {"weight": 1.5}})
        if total_spirit > 0:
            sid_sp = self._find_stat_id("to Spirit")
            if sid_sp:
                flts.append({"id": sid_sp, "value": {"weight": 2.0}})
        if not flts:
            return None
        expected_weight = (
            total_ele * 1.0
            + total_chaos * 2.5
            + total_life * 0.5
            + (total_str + total_dex + total_int) * 1.5
            + total_spirit * 2.0
        )
        per_slot_min = max(20, min(140, int(expected_weight * 0.50 * scale / max(1, num_slots))))
        return {"type": "weight", "filters": flts, "value": {"min": per_slot_min}}

    def _build_slot_count_group(self, constraints: dict[str, float]) -> dict | None:
        chaos_req = float(constraints.get("chaos_res", 0) or 0)
        if chaos_req < 40 or not self.app.stat_db.entries:
            return None
        c_flts = []
        sid_ch = self._find_stat_id("to Chaos Resistance")
        if sid_ch:
            c_flts.append({"id": sid_ch, "value": {"min": max(14, min(24, int(chaos_req * 0.25)))}})
        sid_all = self._find_stat_id("to all Elemental Resistances")
        if sid_all:
            c_flts.append({"id": sid_all, "value": {"min": 12}})
        if not c_flts:
            return None
        return {"type": "count", "value": {"min": 1}, "filters": c_flts}

    def _get_extra_sockets(self) -> int:
        try:
            return max(0, int(self.var_extra_sockets.get().strip() or "0"))
        except ValueError:
            return 0

    def _stop_optimizer(self) -> None:
        self._search_cancel_event.set()
        if self.winfo_exists():
            self.lbl_status.configure(text="⏹ Zatrzymuję szukanie...", text_color=THEME["TIER_S"])

    def _build_adaptive_weight_group(self, weights: dict[str, float], num_slots: int, scale: float = 0.70) -> dict | None:
        if not weights or not self.app.stat_db.entries:
            return None
        needle_map = {
            "fire_res": "to Fire Resistance",
            "cold_res": "to Cold Resistance",
            "light_res": "to Lightning Resistance",
            "chaos_res": "to Chaos Resistance",
            "life": "to maximum Life",
            "str": "to Strength",
            "dex": "to Dexterity",
            "int": "to Intelligence",
            "spirit": "to Spirit",
        }
        flts = []
        for ck, w in weights.items():
            ndl = needle_map.get(ck)
            if not ndl or w <= 0:
                continue
            sid = self._find_stat_id(ndl)
            if sid:
                flts.append({"id": sid, "value": {"weight": round(float(w), 2)}})
        ele_w = float(weights.get("fire_res", 0.0)) + float(weights.get("cold_res", 0.0)) + float(weights.get("light_res", 0.0))
        if ele_w > 0:
            sid_all_e = self._find_stat_id("to all Elemental Resistances")
            if sid_all_e:
                flts.append({"id": sid_all_e, "value": {"weight": round(ele_w, 2)}})
        attr_w = float(weights.get("str", 0.0)) + float(weights.get("dex", 0.0)) + float(weights.get("int", 0.0))
        if attr_w > 0:
            sid_all_a = self._find_stat_id("to all Attributes")
            if sid_all_a:
                flts.append({"id": sid_all_a, "value": {"weight": round(attr_w, 2)}})
        if not flts:
            return None
        # Bezpieczny minimalny próg oparty na realnej wadze średniej
        avg_w = sum(f["value"]["weight"] for f in flts) / max(1, len(flts))
        min_v = max(15, min(140, int(avg_w * 20.0 * scale / max(1, num_slots * 0.45))))
        return {"type": "weight", "filters": flts, "value": {"min": min_v}}

    def _run_optimizer(self, deep: bool = False) -> None:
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
        any_slot_perks_full: list[tuple[str, str, float | None]] = []
        sum_perks_full: list[tuple[str, str, float]] = []
        for sid, disp, mv, sv in self.selected_perks:
            try:
                mval = float(mv.get().replace(",", ".").strip()) if mv.get().strip() else None
            except ValueError:
                mval = None
            target_lbl = sv.get()
            if sid.startswith("!"):
                if target_lbl in (ANY_SLOT_TARGET, SUM_ALL_SLOTS_TARGET, "Wszystkie"):
                    for sk in chosen_slots:
                        per_slot_filters[sk].append((sid, mval))
                else:
                    sk = lbl_to_key.get(target_lbl) or (target_lbl if target_lbl in SLOT_DEFS else None)
                    if sk in per_slot_filters:
                        per_slot_filters[sk].append((sid, mval))
            elif target_lbl == ANY_SLOT_TARGET:
                any_slot_perks_full.append((sid, disp, mval))
            elif target_lbl == SUM_ALL_SLOTS_TARGET:
                if mval is not None and mval > 0:
                    sum_perks_full.append((sid, disp, float(mval)))
            elif target_lbl == "Wszystkie":
                for sk in chosen_slots:
                    per_slot_filters[sk].append((sid, mval))
            else:
                sk = lbl_to_key.get(target_lbl) or (target_lbl if target_lbl in SLOT_DEFS else None)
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

        try:
            user_max_slot = float(self.var_max_per_slot.get().replace(",", ".").strip() or "0")
        except ValueError:
            user_max_slot = 0.0
        max_slot_div = compute_max_slot_div(budget, len(chosen_slots), self.var_mode.get(), user_max_slot)

        self._search_cancel_event.clear()
        self.running_opt = True
        self.btn_solve.configure(state="disabled", text="⏳ Szukam...")
        self.btn_deep_solve.configure(state="disabled", text="⏳ Głębokie..." if deep else "🧠 Głębokie szukanie")
        self.btn_stop_solve.configure(state="normal")

        def _is_cancelled() -> bool:
            return self.app._closing_event.is_set() or self._search_cancel_event.is_set()

        def _wait_or_cancel(sec: float) -> bool:
            waited = 0.0
            while waited < sec:
                if _is_cancelled():
                    return True
                step = min(0.1, sec - waited)
                if self.app._closing_event.wait(step):
                    return True
                waited += step
            return _is_cancelled()

        def worker():
            try:
                if not self.app.trade_client.is_alive():
                    self.after(0, lambda: self.lbl_status.configure(text="PoE Trade niepołączony — zaloguj się w ⚙️ Ustawienia.", text_color=THEME["BTN_DANGER"]) if self.winfo_exists() else None)
                    return
                res_weight_group = self._build_res_weight_group(constraints, len(chosen_slots))
                res_weight_light = self._build_res_weight_group(constraints, len(chosen_slots), scale=0.55)
                slot_count_group = self._build_slot_count_group(constraints)
                non_unique_flag = bool(self.var_non_unique.get())
                try:
                    offers_lim = max(20, min(60, int(self.var_offers_limit.get() or "40")))
                except ValueError:
                    offers_lim = 40
                life_req = float(constraints.get("life", 0) or 0)
                sid_life = self._find_stat_id("to maximum Life") if life_req >= 120 else None
                soft_life = max(40, min(85, int(life_req * 0.62 / max(1, len(chosen_slots))))) if sid_life else 0
                cur_mode = self.var_mode.get()
                if cur_mode == "max_defense":
                    sort_mode = self.var_defense_pref.get()
                elif cur_mode == "max_stats":
                    sort_mode = "weight"
                else:
                    sort_mode = "price"

                backoff_429 = (4.0, 8.0, 15.0, 30.0) if deep else (2.0, 5.0, 10.0, 20.0)

                def _query_with_retry(pl: dict, slbl_local: str) -> dict:
                    if _is_cancelled():
                        return {"error": "__CANCEL__"}
                    r = self.app.trade_client.search_items(pl, timeout=35.0, limit=offers_lim)
                    if "NetworkError" in str(r.get("error", "")):
                        self.after(0, lambda sl=slbl_local: self.lbl_status.configure(
                            text=f"⏳ Chwilowy błąd sieci dla: {sl} — ponawiam za 2s...", text_color=THEME["TIER_S"]
                        ) if self.winfo_exists() else None)
                        if _wait_or_cancel(2.0):
                            return {"error": "__CANCEL__"}
                        r = self.app.trade_client.search_items(pl, timeout=35.0, limit=offers_lim)
                    for wait_s in backoff_429:
                        if "429" not in str(r.get("error", "")):
                            break
                        self.after(0, lambda sl=slbl_local, ws=int(wait_s): self.lbl_status.configure(
                            text=f"⏳ Limit PoE Trade (429) dla: {sl} — czekam {ws}s i ponawiam...", text_color=THEME["TIER_S"]
                        ) if self.winfo_exists() else None)
                        if _wait_or_cancel(wait_s):
                            return {"error": "__CANCEL__"}
                        r = self.app.trade_client.search_items(pl, timeout=35.0, limit=offers_lim)
                    return r

                slot_offers = {}
                for idx, skey in enumerate(chosen_slots):
                    if self.app._closing_event.is_set():
                        return
                    slbl = SLOT_DEFS[skey][0]
                    self.after(0, lambda i=idx + 1, tot=len(chosen_slots), sl=slbl, lim=offers_lim: self.lbl_status.configure(
                        text=f"📡 [{i}/{tot}] Pobieram do {lim} ofert dla: {sl}...", text_color=THEME["TIER_S"]
                    ) if self.winfo_exists() else None)
                    base_filters = list(per_slot_filters.get(skey) or [])
                    strict_filters = list(base_filters)
                    added_soft_life = False
                    if sid_life and soft_life > 0 and not any(s == sid_life for s, _v in strict_filters):
                        strict_filters.append((sid_life, float(soft_life)))
                        added_soft_life = True
                    wg_slot = res_weight_light if len(base_filters) >= 2 else res_weight_group
                    payload = build_slot_search_payload(
                        skey, max_slot_div, strict_filters,
                        player_stats=player_stats,
                        weight_group=wg_slot,
                        sort_by=sort_mode,
                        count_group=slot_count_group,
                        non_unique=non_unique_flag,
                    )
                    res = _query_with_retry(payload, slbl)
                    if res.get("error") == "__CANCEL__":
                        return
                    # Auto-luzowanie: jeśli ostry filtr (soft Life + count) zwrócił <5 ofert, ponów bez nich
                    if not res.get("error") and len(res.get("items") or []) < 5 and (added_soft_life or slot_count_group):
                        self.after(0, lambda sl=slbl: self.lbl_status.configure(
                            text=f"↺ Mało ofert dla: {sl} — luzuję miękkie filtry...", text_color=THEME["TIER_S"]
                        ) if self.winfo_exists() else None)
                        if self.app._closing_event.wait(1.1):
                            return
                        relaxed_payload = build_slot_search_payload(
                            skey, max_slot_div, base_filters,
                            player_stats=player_stats,
                            weight_group=wg_slot,
                            sort_by=sort_mode,
                            non_unique=non_unique_flag,
                        )
                        res2 = _query_with_retry(relaxed_payload, slbl)
                        if res2.get("error") == "__CANCEL__":
                            return
                        if not res2.get("error") and len(res2.get("items") or []) > len(res.get("items") or []):
                            res = res2
                    if res.get("error"):
                        err = str(res["error"])
                        if "NetworkError" in err:
                            msg = "Błąd połączenia z PoE Trade (Cloudflare/sesja) — otwórz okno PoE Trade w ⚙️ Ustawienia i odśwież stronę (F5)."
                        else:
                            msg = f"Błąd PoE Trade: {err}"
                        self.after(0, lambda m=msg: self.lbl_status.configure(text=m, text_color=THEME["BTN_DANGER"]) if self.winfo_exists() else None)
                        return
                    parsed_list = []
                    for raw_it in (res.get("items") or []):
                        oi = parse_trade_offer(raw_it, skey, self.app.market)
                        if oi:
                            parsed_list.append(oi)
                    slot_offers[skey] = mark_price_fixers(parsed_list)
                    if idx + 1 < len(chosen_slots):
                        if self.app._closing_event.wait(1.3):
                            return

                # Dla perków 'Dowolny (min. 1)' dociągnij oferty na min. 2 slotach, jeśli bieżąca pula ich nie zawiera
                pref_order = ["ring_1", "ring_2", "gloves", "amulet", "helmet", "belt", "body", "boots"]
                for p_sid, p_disp, p_mval in any_slot_perks_full:
                    if self.app._closing_event.is_set():
                        return
                    matching_slots = [
                        sk for sk in chosen_slots
                        if any(offer_matches_perk(it, p_disp, p_mval) for it in slot_offers.get(sk, ()))
                    ]
                    if len(matching_slots) >= 2:
                        continue
                    for skey in pref_order:
                        if skey not in chosen_slots or skey in matching_slots:
                            continue
                        if len(matching_slots) >= 2:
                            break
                        if self.app._closing_event.wait(1.1):
                            return
                        slbl = SLOT_DEFS[skey][0]
                        self.after(0, lambda sl=slbl, pd=p_disp[:26]: self.lbl_status.configure(
                            text=f"🔎 Szukam '{pd}' na slocie: {sl}...", text_color=THEME["TIER_S"]
                        ) if self.winfo_exists() else None)
                        extra_f = list(per_slot_filters.get(skey) or [])
                        if not any(s == p_sid for s, _v in extra_f):
                            extra_f.append((p_sid, p_mval))
                        extra_pl = build_slot_search_payload(
                            skey, max_slot_div, extra_f,
                            player_stats=player_stats,
                            weight_group=res_weight_group,
                            sort_by=sort_mode,
                        )
                        extra_res = _query_with_retry(extra_pl, slbl)
                        if extra_res.get("error") == "__CANCEL__":
                            return
                        if extra_res.get("error"):
                            continue
                        seen_ids = {it.item_id for it in slot_offers.get(skey, ()) if it.item_id}
                        added_any = False
                        for raw_it in (extra_res.get("items") or []):
                            oi = parse_trade_offer(raw_it, skey, self.app.market)
                            if not oi or (oi.item_id and oi.item_id in seen_ids):
                                continue
                            slot_offers.setdefault(skey, []).append(oi)
                            if oi.item_id:
                                seen_ids.add(oi.item_id)
                            if offer_matches_perk(oi, p_disp, p_mval):
                                added_any = True
                        if added_any:
                            slot_offers[skey] = mark_price_fixers(slot_offers[skey])
                            matching_slots.append(skey)

                # Dla perków 'Suma (łącznie)' dociągnij oferty z tym perkiem na pasujących slotach, jeśli brakuje do sumy
                for p_sid, p_disp, p_req_sum in sum_perks_full:
                    if self.app._closing_event.is_set():
                        return
                    cur_max_sum = sum(
                        max((offer_perk_value(it, p_disp) for it in slot_offers.get(sk, ())), default=0.0)
                        for sk in chosen_slots
                    )
                    if cur_max_sum + 1e-6 >= p_req_sum:
                        continue
                    for skey in pref_order:
                        if skey not in chosen_slots:
                            continue
                        if cur_max_sum + 1e-6 >= p_req_sum:
                            break
                        if self.app._closing_event.wait(1.1):
                            return
                        slbl = SLOT_DEFS[skey][0]
                        self.after(0, lambda sl=slbl, pd=p_disp[:26]: self.lbl_status.configure(
                            text=f"🔎 Dociągam '{pd}' do sumy na slocie: {sl}...", text_color=THEME["TIER_S"]
                        ) if self.winfo_exists() else None)
                        extra_f = list(per_slot_filters.get(skey) or [])
                        if not any(s == p_sid for s, _v in extra_f):
                            extra_f.append((p_sid, None))
                        extra_pl = build_slot_search_payload(
                            skey, max_slot_div, extra_f,
                            player_stats=player_stats,
                            weight_group=res_weight_group,
                            sort_by=sort_mode,
                        )
                        extra_res = _query_with_retry(extra_pl, slbl)
                        if extra_res.get("error") == "__CANCEL__":
                            return
                        if extra_res.get("error"):
                            continue
                        seen_ids = {it.item_id for it in slot_offers.get(skey, ()) if it.item_id}
                        added_any = False
                        for raw_it in (extra_res.get("items") or []):
                            oi = parse_trade_offer(raw_it, skey, self.app.market)
                            if not oi or (oi.item_id and oi.item_id in seen_ids):
                                continue
                            slot_offers.setdefault(skey, []).append(oi)
                            if oi.item_id:
                                seen_ids.add(oi.item_id)
                            if offer_perk_value(oi, p_disp) > 0:
                                added_any = True
                        if added_any:
                            slot_offers[skey] = mark_price_fixers(slot_offers[skey])
                            cur_max_sum = sum(
                                max((offer_perk_value(it, p_disp) for it in slot_offers.get(sk, ())), default=0.0)
                                for sk in chosen_slots
                            )

                # Dociągnij oferty pod brakujące progi atrybutów / spiritu (str, dex, int, spirit)
                attr_pref_order = ["belt", "boots", "body", "gloves", "ring_1", "ring_2", "amulet", "helmet"]
                for ckey, needle in (
                    ("str", "to Strength"),
                    ("dex", "to Dexterity"),
                    ("int", "to Intelligence"),
                    ("spirit", "to Spirit"),
                ):
                    if self.app._closing_event.is_set():
                        return
                    req_a = float(constraints.get(ckey, 0) or 0)
                    if req_a < 15:
                        continue
                    sid_a = self._find_stat_id(needle)
                    if not sid_a:
                        continue
                    slots_with_a = sum(
                        1 for sk in chosen_slots
                        if any(it.stats.get(ckey, 0.0) > 0 for it in slot_offers.get(sk, ()))
                    )
                    cur_max_a = sum(
                        max((it.stats.get(ckey, 0.0) for it in slot_offers.get(sk, ())), default=0.0)
                        for sk in chosen_slots
                    )
                    if cur_max_a >= req_a * 1.35 and slots_with_a >= 2:
                        continue
                    attr_cap = max(1.0, min(max_slot_div, budget * 0.45))
                    attr_min_v = float(max(15, min(35, int(req_a * 0.35))))
                    fetched_attr = 0
                    for skey in attr_pref_order:
                        if skey not in chosen_slots:
                            continue
                        if fetched_attr >= 3:
                            break
                        if self.app._closing_event.wait(1.1):
                            return
                        slbl = SLOT_DEFS[skey][0]
                        self.after(0, lambda sl=slbl, ck=ckey.upper(): self.lbl_status.configure(
                            text=f"🔎 Dociągam oferty +{ck} na slocie: {sl}...", text_color=THEME["TIER_S"]
                        ) if self.winfo_exists() else None)
                        extra_f = list(per_slot_filters.get(skey) or [])
                        if not any(s == sid_a for s, _v in extra_f):
                            extra_f.append((sid_a, attr_min_v))
                        extra_pl = build_slot_search_payload(
                            skey, attr_cap, extra_f,
                            player_stats=player_stats,
                            weight_group=res_weight_group,
                            sort_by="price",
                            non_unique=non_unique_flag,
                        )
                        extra_res = _query_with_retry(extra_pl, slbl)
                        fetched_attr += 1
                        if extra_res.get("error") == "__CANCEL__":
                            return
                        if extra_res.get("error"):
                            continue
                        seen_ids = {it.item_id for it in slot_offers.get(skey, ()) if it.item_id}
                        added_any = False
                        for raw_it in (extra_res.get("items") or []):
                            oi = parse_trade_offer(raw_it, skey, self.app.market)
                            if not oi or (oi.item_id and oi.item_id in seen_ids):
                                continue
                            slot_offers.setdefault(skey, []).append(oi)
                            if oi.item_id:
                                seen_ids.add(oi.item_id)
                            added_any = True
                        if added_any:
                            slot_offers[skey] = mark_price_fixers(slot_offers[skey])

                # W trybie Max Obrona: jeśli suma najtańszych ofert zjada >70% budżetu, dociągnij tańsze na 2 najdroższych slotach
                if cur_mode == "max_defense" and all(slot_offers.get(sk) for sk in chosen_slots):
                    min_sum = sum(min(it.price_div for it in slot_offers[sk]) for sk in chosen_slots)
                    if min_sum > budget * 0.70:
                        priciest_slots = sorted(
                            chosen_slots,
                            key=lambda sk: min(it.price_div for it in slot_offers[sk]),
                            reverse=True,
                        )[:2]
                        cheap_cap = max(0.5, min(max_slot_div, budget * 0.40))
                        for skey in priciest_slots:
                            if self.app._closing_event.wait(1.1):
                                return
                            slbl = SLOT_DEFS[skey][0]
                            self.after(0, lambda sl=slbl: self.lbl_status.configure(
                                text=f"💸 Dociągam tańsze oferty dla: {sl}...", text_color=THEME["TIER_S"]
                            ) if self.winfo_exists() else None)
                            cheap_pl = build_slot_search_payload(
                                skey, cheap_cap, list(per_slot_filters.get(skey) or []),
                                player_stats=player_stats,
                                weight_group=res_weight_group,
                                sort_by="price",
                                non_unique=non_unique_flag,
                            )
                            cheap_res = _query_with_retry(cheap_pl, slbl)
                            if cheap_res.get("error") == "__CANCEL__":
                                return
                            if cheap_res.get("error"):
                                continue
                            seen_ids = {it.item_id for it in slot_offers.get(skey, ()) if it.item_id}
                            added_any = False
                            for raw_it in (cheap_res.get("items") or []):
                                oi = parse_trade_offer(raw_it, skey, self.app.market)
                                if not oi or (oi.item_id and oi.item_id in seen_ids):
                                    continue
                                slot_offers.setdefault(skey, []).append(oi)
                                if oi.item_id:
                                    seen_ids.add(oi.item_id)
                                added_any = True
                            if added_any:
                                slot_offers[skey] = mark_price_fixers(slot_offers[skey])

                any_slot_perks = [(disp, mval) for _sid, disp, mval in any_slot_perks_full]
                sum_perks = [(disp, mval) for _sid, disp, mval in sum_perks_full]
                self._last_slot_offers = slot_offers
                self._last_constraints = constraints
                self._last_budget = budget
                self._last_player_stats = player_stats
                self._last_any_slot_perks = any_slot_perks
                self._last_sum_perks = sum_perks
                self._pinned_items.clear()
                self._rejected_ids.clear()
                extra_socks = self._get_extra_sockets()
                solutions = solve_gear_combination(
                    slot_offers, constraints, max_budget_div=budget, mode=self.var_mode.get(), top_k=3,
                    allow_rune_fill=bool(self.var_rune_fill.get()),
                    player_stats=player_stats,
                    skip_price_fixers=bool(self.var_skip_fixers.get()),
                    defense_pref=self.var_defense_pref.get(),
                    any_slot_perks=any_slot_perks,
                    sum_perks=sum_perks,
                    extra_free_sockets=extra_socks,
                )

                # --- Tryb Głębokiego szukania: rotacja 4 adaptacyjnych strategii aż znajdzie zestaw ---
                stat_needle_map = {
                    "fire_res": "to Fire Resistance",
                    "cold_res": "to Cold Resistance",
                    "light_res": "to Lightning Resistance",
                    "chaos_res": "to Chaos Resistance",
                    "life": "to maximum Life",
                    "str": "to Strength",
                    "dex": "to Dexterity",
                    "int": "to Intelligence",
                    "spirit": "to Spirit",
                }
                strat_names = (
                    "adaptacyjne wagi (statgroup.0)",
                    "tani łowca COUNT na brakach",
                    "celowany AND na największym braku",
                    "tanie wypełniacze budżetu",
                )

                def _merge_raw(skey_m: str, raw_list: list) -> int:
                    seen_m = {(it.item_id or f"{it.title}|{it.price_div}") for it in slot_offers.get(skey_m, ())}
                    added_m = 0
                    for raw_it in (raw_list or []):
                        oi = parse_trade_offer(raw_it, skey_m, self.app.market)
                        if not oi:
                            continue
                        k_m = oi.item_id or f"{oi.title}|{oi.price_div}"
                        if k_m in seen_m:
                            continue
                        slot_offers.setdefault(skey_m, []).append(oi)
                        seen_m.add(k_m)
                        added_m += 1
                    if added_m > 0:
                        slot_offers[skey_m] = mark_price_fixers(slot_offers[skey_m])
                    return added_m

                if deep and not solutions and not _is_cancelled():
                    for round_num in range(2, 26):
                        if _is_cancelled():
                            break
                        nearest_r, shortfalls_r = solve_nearest_combination(
                            slot_offers, constraints, budget,
                            allow_rune_fill=bool(self.var_rune_fill.get()),
                            player_stats=player_stats,
                            skip_price_fixers=bool(self.var_skip_fixers.get()),
                            defense_pref=self.var_defense_pref.get(),
                            any_slot_perks=any_slot_perks,
                            sum_perks=sum_perks,
                            extra_free_sockets=extra_socks,
                        )
                        weights, top_deficits = compute_adaptive_weights(
                            slot_offers, constraints, nearest_r,
                            allow_rune_fill=bool(self.var_rune_fill.get()),
                        )
                        tot_pool = sum(len(v) for v in slot_offers.values())
                        strat = (round_num - 2) % 4
                        sname = strat_names[strat]
                        # Live podgląd aktualnego najbliższego zestawu
                        self._last_slot_offers = {k: list(v) for k, v in slot_offers.items()}
                        short_preview = " | ".join(shortfalls_r[:3]) if shortfalls_r else "szukam..."
                        self.after(
                            0,
                            lambda rn=round_num, tp=tot_pool, sn=sname, nr=nearest_r, sp=short_preview: (
                                self._render_solutions([], live_note=f"🧠 Runda {rn}/25 ({sn}) • Pula: {tp} ofert • Braki: {sp}", live_nearest=(nr, shortfalls_r))
                                if self.winfo_exists() else None
                            ),
                        )

                        budget_over = bool(nearest_r and nearest_r.total_div > budget + 1e-6)
                        adapt_wg = self._build_adaptive_weight_group(weights, len(chosen_slots), scale=0.65 if strat != 3 else 0.40)

                        if strat == 0:
                            cap_r = min(max_slot_div, budget * 0.55) if budget_over else max_slot_div
                            for skey in chosen_slots:
                                if _wait_or_cancel(1.7):
                                    break
                                pl_r = build_slot_search_payload(
                                    skey, max(0.5, cap_r), list(per_slot_filters.get(skey) or []),
                                    player_stats=player_stats, weight_group=adapt_wg,
                                    sort_by="weight" if adapt_wg else "price", non_unique=non_unique_flag,
                                )
                                res_r = _query_with_retry(pl_r, SLOT_DEFS[skey][0])
                                if res_r.get("error") == "__CANCEL__":
                                    break
                                if not res_r.get("error"):
                                    _merge_raw(skey, res_r.get("items") or [])
                        elif strat == 1:
                            c_flts = []
                            for dk, dv in top_deficits[:3]:
                                ndl = stat_needle_map.get(dk)
                                sid_d = self._find_stat_id(ndl) if ndl else None
                                if sid_d:
                                    min_d = max(12, min(40, int(dv * 0.35))) if dk != "life" else max(45, min(95, int(dv * 0.40)))
                                    c_flts.append({"id": sid_d, "value": {"min": min_d}})
                            cg_r = {"type": "count", "value": {"min": 1}, "filters": c_flts} if c_flts else None
                            cap_r = max(1.0, min(max_slot_div, budget * 0.42))
                            for skey in chosen_slots:
                                if _wait_or_cancel(1.7):
                                    break
                                pl_r = build_slot_search_payload(
                                    skey, cap_r, list(per_slot_filters.get(skey) or []),
                                    player_stats=player_stats, weight_group=None, count_group=cg_r,
                                    sort_by="price", non_unique=non_unique_flag,
                                )
                                res_r = _query_with_retry(pl_r, SLOT_DEFS[skey][0])
                                if res_r.get("error") == "__CANCEL__":
                                    break
                                if not res_r.get("error"):
                                    _merge_raw(skey, res_r.get("items") or [])
                        elif strat == 2 and top_deficits:
                            dk, dv = top_deficits[0]
                            ndl = stat_needle_map.get(dk)
                            sid_d = self._find_stat_id(ndl) if ndl else None
                            if sid_d:
                                min_d = max(15, min(42, int(max(dv, constraints.get(dk, 20.0)) * 0.35))) if dk != "life" else max(55, min(110, int(constraints.get(dk, 100.0) * 0.25)))
                                cap_r = max(1.0, min(max_slot_div, budget * 0.50))
                                tgt_slots = sorted(
                                    chosen_slots,
                                    key=lambda sk: max((it.stats.get(dk, 0.0) for it in slot_offers.get(sk, ())), default=0.0),
                                )[:3]
                                for skey in tgt_slots:
                                    if _wait_or_cancel(1.7):
                                        break
                                    ef = list(per_slot_filters.get(skey) or [])
                                    if not any(s == sid_d for s, _v in ef):
                                        ef.append((sid_d, float(min_d)))
                                    pl_r = build_slot_search_payload(
                                        skey, cap_r, ef, player_stats=player_stats,
                                        weight_group=adapt_wg, sort_by="price" if budget_over else ("weight" if adapt_wg else "price"),
                                        non_unique=non_unique_flag,
                                    )
                                    res_r = _query_with_retry(pl_r, SLOT_DEFS[skey][0])
                                    if res_r.get("error") == "__CANCEL__":
                                        break
                                    if not res_r.get("error"):
                                        _merge_raw(skey, res_r.get("items") or [])
                        else:
                            cap_r = max(0.5, budget / max(1, len(chosen_slots)))
                            for skey in chosen_slots:
                                if _wait_or_cancel(1.7):
                                    break
                                pl_r = build_slot_search_payload(
                                    skey, cap_r, list(per_slot_filters.get(skey) or []),
                                    player_stats=player_stats, weight_group=adapt_wg,
                                    sort_by="price", non_unique=non_unique_flag,
                                )
                                res_r = _query_with_retry(pl_r, SLOT_DEFS[skey][0])
                                if res_r.get("error") == "__CANCEL__":
                                    break
                                if not res_r.get("error"):
                                    _merge_raw(skey, res_r.get("items") or [])

                        # Przytnij dużą pulę zachowując najtańsze, najwyżej ważone i najlepsze obronowo
                        for skey in chosen_slots:
                            if len(slot_offers.get(skey, ())) > 100:
                                slot_offers[skey] = prune_slot_pool(
                                    slot_offers[skey], weights, max_keep=100, defense_pref=self.var_defense_pref.get(),
                                )
                        self._last_slot_offers = {k: list(v) for k, v in slot_offers.items()}
                        solutions = solve_gear_combination(
                            slot_offers, constraints, max_budget_div=budget, mode=self.var_mode.get(), top_k=3,
                            allow_rune_fill=bool(self.var_rune_fill.get()),
                            player_stats=player_stats,
                            skip_price_fixers=bool(self.var_skip_fixers.get()),
                            defense_pref=self.var_defense_pref.get(),
                            any_slot_perks=any_slot_perks,
                            sum_perks=sum_perks,
                            extra_free_sockets=extra_socks,
                        )
                        if solutions:
                            break

                self.after(0, lambda sol=solutions: self._render_solutions(sol) if self.winfo_exists() else None)
            except Exception as e:
                self.after(0, lambda err=str(e): self.lbl_status.configure(text=f"Błąd: {err}", text_color=THEME["BTN_DANGER"]) if self.winfo_exists() else None)
            finally:
                self.running_opt = False
                self.after(0, lambda: (
                    self.btn_solve.configure(state="normal", text="🔍 Szybkie szukanie"),
                    self.btn_deep_solve.configure(state="normal", text="🧠 Głębokie szukanie"),
                    self.btn_stop_solve.configure(state="disabled"),
                ) if self.winfo_exists() else None)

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
            defense_pref=self.var_defense_pref.get(),
            any_slot_perks=getattr(self, "_last_any_slot_perks", None),
            sum_perks=getattr(self, "_last_sum_perks", None),
            extra_free_sockets=self._get_extra_sockets(),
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

    def _render_solutions(self, solutions, live_note: str | None = None, live_nearest=None) -> None:
        for w in self.results_box.winfo_children():
            w.destroy()
        if self._pinned_items or self._rejected_ids:
            bar = ctk.CTkFrame(self.results_box, fg_color="transparent")
            bar.pack(fill="x", padx=6, pady=(4, 2))
            ctk.CTkLabel(
                bar,
                text=f"Przypięte: {len(self._pinned_items)} • Odrzucone: {len(self._rejected_ids)}",
                font=("Segoe UI", 11, "bold"), text_color=THEME["ACCENT_GOLD"],
            ).pack(side="left")
            ctk.CTkButton(
                bar, text="↺ Reset", width=74, height=26, font=("Segoe UI", 11),
                fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
                command=self._reset_pins_rejects,
            ).pack(side="right")

        if not solutions:
            if live_note:
                self.lbl_status.configure(text=live_note, text_color=THEME["TIER_S"])
                nearest, shortfalls = live_nearest if live_nearest is not None else (None, [])
            else:
                diag = diagnose_solver_failure(
                    self._last_slot_offers,
                    self._last_constraints or {},
                    self._last_budget,
                    allow_rune_fill=bool(self.var_rune_fill.get()),
                    any_slot_perks=getattr(self, "_last_any_slot_perks", None),
                    sum_perks=getattr(self, "_last_sum_perks", None),
                    extra_free_sockets=self._get_extra_sockets(),
                )
                self.lbl_status.configure(text="Brak idealnej kombinacji — pokazuję najbliższy zestaw.", text_color=THEME["TIER_S"])
                dcard = ctk.CTkFrame(self.results_box, fg_color=THEME["BG_CARD"], corner_radius=10, border_width=1, border_color=THEME["BORDER_SUBTLE"])
                dcard.pack(fill="x", padx=6, pady=8)
                ctk.CTkLabel(
                    dcard, text="ℹ️ Diagnoza wyszukiwania", font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"],
                ).pack(anchor="w", padx=12, pady=(10, 4))
                ctk.CTkLabel(
                    dcard, text=diag, font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"],
                    justify="left", wraplength=640,
                ).pack(anchor="w", padx=12, pady=(0, 10))
                nearest, shortfalls = solve_nearest_combination(
                    self._last_slot_offers,
                    self._last_constraints or {},
                    self._last_budget,
                    allow_rune_fill=bool(self.var_rune_fill.get()),
                    pinned_items=self._pinned_items,
                    rejected_ids=self._rejected_ids,
                    player_stats=getattr(self, "_last_player_stats", None),
                    skip_price_fixers=bool(self.var_skip_fixers.get()),
                    defense_pref=self.var_defense_pref.get(),
                    any_slot_perks=getattr(self, "_last_any_slot_perks", None),
                    sum_perks=getattr(self, "_last_sum_perks", None),
                    extra_free_sockets=self._get_extra_sockets(),
                )
            if nearest is not None:
                miss_txt = " | ".join(shortfalls[:4]) if shortfalls else "minimalne przekroczenie wymagań"
                self._render_solution_card(
                    1, nearest,
                    heading_override="⚠ Najbliższy zestaw",
                    border_col="#D97706",
                    shortfall_note=f"Brakuje: {miss_txt}",
                )
            return
        self.lbl_status.configure(text=f"✓ Znaleziono {len(solutions)} najlepszych zestawów!", text_color=THEME["TIER_A"])
        for idx, sol in enumerate(solutions, 1):
            self._render_solution_card(idx, sol)

    def _render_solution_card(
        self,
        idx: int,
        sol,
        heading_override: str | None = None,
        border_col: str | None = None,
        shortfall_note: str | None = None,
    ) -> None:
            card = ctk.CTkFrame(
                self.results_box, fg_color=THEME["BG_CARD"], corner_radius=10,
                border_width=1, border_color=border_col or THEME["BORDER_SUBTLE"],
            )
            card.pack(fill="x", padx=6, pady=7)
            t = sol.totals
            cons = self._last_constraints or {}
            use_runes = bool(self.var_rune_fill.get())
            rune_plan = compute_rune_plan(t, cons, sol.free_sockets) if use_runes else {"fire": 0, "cold": 0, "light": 0}
            used_runes = sum(rune_plan.values())
            left_socks = max(0, sol.free_sockets - used_runes)

            # Nagłówek zestawu
            hdr_f = ctk.CTkFrame(card, fg_color="transparent")
            hdr_f.pack(fill="x", padx=12, pady=(8, 4))
            ctk.CTkLabel(
                hdr_f, text=heading_override or f"Zestaw #{idx}", font=("Segoe UI", 13, "bold"),
                text_color="#FBBF24" if heading_override else THEME["ACCENT_GOLD"],
            ).pack(side="left")
            ctk.CTkLabel(
                hdr_f, text=f"💰 {self.app.market.format_price(sol.total_div)}",
                font=("Segoe UI", 13, "bold"), text_color="#FFD873",
            ).pack(side="left", padx=(12, 0))
            if sol.free_sockets > 0:
                ctk.CTkLabel(
                    hdr_f, text=f"💎 {sol.free_sockets} wolne sockety",
                    font=("Segoe UI", 11, "bold"), text_color=THEME["TIER_B"],
                ).pack(side="right")
            if shortfall_note:
                ctk.CTkLabel(
                    card, text=shortfall_note, font=("Segoe UI", 11, "bold"),
                    text_color="#FCA5A5", justify="left", wraplength=640,
                ).pack(anchor="w", padx=12, pady=(0, 4))

            # Wiersz 1: Kafelki głównych statystyk (Obrona / Life / STR / DEX / Spirit / DPS)
            kpi_row = ctk.CTkFrame(card, fg_color="transparent")
            kpi_row.pack(fill="x", padx=10, pady=(0, 4))

            def _add_kpi(parent_f, title: str, val_txt: str, border_col: str, val_col: str) -> None:
                tile = ctk.CTkFrame(parent_f, fg_color="#10131C", corner_radius=7, border_width=1, border_color=border_col)
                tile.pack(side="left", padx=3, pady=2)
                ctk.CTkLabel(tile, text=title, font=("Segoe UI", 9, "bold"), text_color=THEME["TEXT_MUTED"]).pack(padx=9, pady=(3, 0))
                ctk.CTkLabel(tile, text=val_txt, font=("Segoe UI", 12, "bold"), text_color=val_col).pack(padx=9, pady=(0, 4))

            for dk, dico, dlbl, bcol, vcol in (
                ("armour", "🛡", "ARMOUR", "#5C6880", "#E6ECF5"),
                ("evasion", "💨", "EVASION", "#2B6E52", "#6EE7B7"),
                ("es", "🔷", "ENERGY SHIELD", "#2A5885", "#7DD3FC"),
            ):
                dv = int(t.get(dk, 0) or 0)
                if dv > 0:
                    _add_kpi(kpi_row, f"{dico} {dlbl}", f"{dv:,}".replace(",", " "), bcol, vcol)

            req_life = int(cons.get("life", 0) or 0)
            cur_life = int(t.get("life", 0) or 0)
            life_txt = f"+{cur_life} / {req_life}" if req_life > 0 else f"+{cur_life}"
            _add_kpi(kpi_row, "❤ LIFE", life_txt, "#7D2D38", "#4ADE80" if cur_life >= req_life else "#FCA5A5")

            str_v = int(t.get("str", 0) or 0)
            dex_v = int(t.get("dex", 0) or 0)
            if str_v > 0 or dex_v > 0:
                attr_parts = []
                if str_v > 0:
                    attr_parts.append(f"+{str_v} STR")
                if dex_v > 0:
                    attr_parts.append(f"+{dex_v} DEX")
                _add_kpi(kpi_row, "💪 ATRYBUTY", " ".join(attr_parts), "#7A5928", "#FCD34D")

            sp_v = int(t.get("spirit", 0) or 0)
            if sp_v > 0:
                _add_kpi(kpi_row, "✨ SPIRIT", f"+{sp_v}", "#5E4380", "#D8B4FE")

            if sol.dps_score > 0:
                _add_kpi(kpi_row, "⚔ DPS SCORE", f"{int(sol.dps_score)}", "#6E5828", THEME["ACCENT_GOLD"])

            # Wiersz 2: Pigułki odporności (Fire / Cold / Light / Chaos) + plan run
            res_row = ctk.CTkFrame(card, fg_color="transparent")
            res_row.pack(fill="x", padx=10, pady=(0, 5))
            for rkey, r_ico, r_lbl, r_plan_k, r_col in (
                ("fire_res", "🔥", "Fire", "fire", "#F97316"),
                ("cold_res", "❄", "Cold", "cold", "#38BDF8"),
                ("light_res", "⚡", "Light", "light", "#FACC15"),
                ("chaos_res", "🟣", "Chaos", None, "#C084FC"),
            ):
                base_v = int(t.get(rkey, 0) or 0)
                n_runes = rune_plan[r_plan_k] if r_plan_k else 0
                bonus_v = n_runes * 18
                tot_v = base_v + bonus_v
                req_v = int(cons.get(rkey, 0) or 0)
                ok = (req_v <= 0) or (tot_v >= req_v)
                rune_note = f" (+{bonus_v}%R)" if n_runes > 0 else ""
                req_note = f" / {req_v}%" if req_v > 0 else ""
                mark = " ✓" if (req_v > 0 and ok) else ""
                pill = ctk.CTkFrame(
                    res_row, fg_color="#121620", corner_radius=7,
                    border_width=1, border_color=r_col if ok else "#B83232",
                )
                pill.pack(side="left", padx=3, pady=2)
                ctk.CTkLabel(
                    pill,
                    text=f"{r_ico} {r_lbl}: +{base_v}%{rune_note}{req_note}{mark}",
                    font=("Segoe UI", 10, "bold"),
                    text_color=r_col if ok else "#FCA5A5",
                ).pack(padx=9, pady=4)

            if used_runes > 0:
                rp_parts = []
                for pk, ico, lbl in (("fire", "🔥", "Fire"), ("cold", "❄", "Cold"), ("light", "⚡", "Light")):
                    if rune_plan[pk] > 0:
                        rp_parts.append(f"{rune_plan[pk]}× {ico} {lbl} (+{rune_plan[pk]*18}%)")
                ctk.CTkLabel(
                    card,
                    text=f"💎 Plan run: {', '.join(rp_parts)}  (pozostanie wolnych: {left_socks})",
                    font=("Segoe UI", 10, "bold"), text_color=THEME["TIER_B"],
                ).pack(anchor="w", padx=12, pady=(0, 5))
            for skey, item in sol.items.items():
                slbl = SLOT_DEFS.get(skey, (skey, ""))[0]
                row = ctk.CTkFrame(card, fg_color="transparent")
                row.pack(fill="x", padx=10, pady=3)
                is_pinned = skey in self._pinned_items and getattr(self._pinned_items[skey], "item_id", "") == item.item_id
                age_part = f" [{item.age_text}]" if getattr(item, "age_text", "") else ""
                warn_part = "⚠ " if getattr(item, "price_fixer_warn", False) else ""
                it_defs = []
                for dk, dico in (("armour", "🛡"), ("evasion", "💨"), ("es", "🔷")):
                    iv = int(item.stats.get(dk, 0) or 0)
                    if iv > 0:
                        it_defs.append(f"{dico}{iv}")
                def_tag = f" [{' '.join(it_defs)}]" if it_defs else ""
                ctk.CTkLabel(
                    row, text=f"{'📌 ' if is_pinned else ''}{warn_part}{slbl}: {item.title}{def_tag} ({item.price_text}{age_part})",
                    font=("Segoe UI", 11, "bold" if is_pinned else "normal"),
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
                        ctk.CTkLabel(mb, text=txt, font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"], justify="left", anchor="w", wraplength=580).pack(fill="x", padx=10, pady=5)
                        mb.pack(fill="x", padx=14, pady=(0, 4), after=rw)
                        mv["open"] = True

                if item.trade_url:
                    ctk.CTkButton(
                        row, text="🌐", width=30, height=26, font=("Segoe UI", 11),
                        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
                        command=lambda u=item.trade_url: webbrowser.open(u),
                    ).pack(side="right", padx=2)
                if item.hideout_token:
                    ctk.CTkButton(
                        row, text="🏠", width=34, height=26, font=("Segoe UI", 12),
                        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
                        command=lambda it=item: self._travel_to_item(it),
                    ).pack(side="right", padx=(3, 0))
                ctk.CTkButton(
                    row, text="ℹ", width=30, height=26, font=("Segoe UI", 11, "bold"),
                    fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
                    command=_toggle_mods,
                ).pack(side="right", padx=2)
                ctk.CTkButton(
                    row, text="✕", width=30, height=26, font=("Segoe UI", 11, "bold"),
                    fg_color=THEME["BTN_DANGER"], hover_color=THEME["BTN_DANGER_HOVER"],
                    command=lambda s=skey, it=item: self._reject_item(s, it),
                ).pack(side="right", padx=2)
                ctk.CTkButton(
                    row, text="📌", width=32, height=26, font=("Segoe UI", 11),
                    fg_color=THEME["TIER_S"] if is_pinned else THEME["BTN_SECONDARY"],
                    text_color=THEME["BG_ROOT"] if is_pinned else THEME["TEXT_MAIN"],
                    hover_color=THEME["BTN_SECONDARY_HOVER"],
                    command=lambda s=skey, it=item: self._toggle_pin_item(s, it),
                ).pack(side="right", padx=2)

    def _travel_to_item(self, item) -> None:
        if item.hideout_token:
            def worker():
                err_msg = ""
                try:
                    res = self.app.trade_client.travel_hideout(item.hideout_token, timeout=8.0)
                    if res.get("ok"):
                        self.after(0, lambda: self.lbl_status.configure(
                            text=f"✓ Teleport do Hideoutu wysłany — {item.title} podświetli się w sklepie!",
                            text_color=THEME["TIER_A"],
                        ) if self.winfo_exists() else None)
                        return
                    raw_err = str(res.get("error") or "")
                    raw_det = str(res.get("detail") or "")
                    if "403" in raw_err:
                        err_msg = "Teleport zablokowany (403) — zrestartuj aplikację / zaloguj się w ⚙️ Ustawienia → PoE Trade."
                    elif "400" in raw_err or "404" in raw_err:
                        err_msg = "Token wygasł (>5 min) lub oferta nieaktualna — kliknij Szukaj ponownie."
                    else:
                        err_msg = f"Nie udało się teleportować: {raw_err} {raw_det[:120]}".strip()
                except Exception as e:
                    err_msg = f"Błąd teleportu: {e}"
                self.after(0, lambda m=err_msg: self.lbl_status.configure(
                    text=m, text_color=THEME["BTN_DANGER"],
                ) if self.winfo_exists() else None)

            threading.Thread(target=worker, daemon=True).start()
        elif item.trade_url:
            webbrowser.open(item.trade_url)
