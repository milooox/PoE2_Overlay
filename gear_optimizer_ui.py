"""Okno Multi-Slot Gear Optimizer (Constraint Solver) z wyszukiwarką perków na żywo."""
from __future__ import annotations

import json
import threading
import tkinter as tk
import urllib.request
import webbrowser
from tkinter import filedialog
import customtkinter as ctk

from gear_optimizer import (
    CONSTRAINT_KEYS,
    SLOT_DEFS,
    build_slot_search_payload,
    compute_effective_constraints,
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
        self.geometry("940x640")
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

        # --- Lewy panel: Budżet, PoB, Sloty, Progi, Live Perk Picker ---
        top_r = ctk.CTkFrame(left, fg_color="transparent")
        top_r.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(top_r, text="Budżet (Div):", font=("Segoe UI", 11, "bold"), text_color=THEME["TEXT_MAIN"]).pack(side="left")
        self.var_budget = tk.StringVar(value="20")
        ctk.CTkEntry(
            top_r, textvariable=self.var_budget, width=54, height=26, justify="center",
            fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["ACCENT_GOLD"],
        ).pack(side="left", padx=(6, 10))
        self.var_mode = tk.StringVar(value="cheapest")
        ctk.CTkSegmentedButton(
            top_r, values=["Najtańsze", "Max Staty"],
            command=lambda v: self.var_mode.set("cheapest" if v == "Najtańsze" else "max_stats"),
            height=26, font=("Segoe UI", 10, "bold"),
        ).pack(side="left")
        ctk.CTkButton(
            top_r, text="📂 PoB .xml", width=82, height=26, corner_radius=7,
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
        ).pack(anchor="w", padx=12, pady=(0, 4))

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

    def _import_pob(self) -> None:
        path = filedialog.askopenfilename(title="Wybierz plik PoB 2 (.xml)", filetypes=[("PoB XML", "*.xml"), ("All", "*.*")])
        if not path:
            return
        try:
            self._pob_data = parse_pob_xml_full(path)
            self._recalc_pob_constraints()
            self.lbl_status.configure(text="✓ Wczytano braki i założone itemy z PoB (.xml).", text_color=THEME["TIER_A"])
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
                    slot_offers[skey] = parsed_list
                    if idx + 1 < len(chosen_slots):
                        self.app._closing_event.wait(1.3)

                self._last_slot_offers = slot_offers
                self._last_constraints = constraints
                self._last_budget = budget
                self._pinned_items.clear()
                self._rejected_ids.clear()
                solutions = solve_gear_combination(
                    slot_offers, constraints, max_budget_div=budget, mode=self.var_mode.get(), top_k=3,
                    allow_rune_fill=bool(self.var_rune_fill.get()),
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
                ctk.CTkLabel(
                    row, text=f"{'📌 ' if is_pinned else ''}{slbl}: {item.title} ({item.price_text})",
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
