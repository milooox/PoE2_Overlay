"""Wydzielone widoki (zakładki) głównego okna PoE2 Helper w układzie z bocznym menu."""
from __future__ import annotations

import base64
import io
import os
import tkinter as tk
import customtkinter as ctk
from PIL import Image

from campaign_guide import ACT_LABELS
from filters_manager import AVAILABLE_FILTERS
from stash_scanner import INV_COLS, INV_ROWS
from ui_theme import THEME

CONTENT_X = 210
CONTENT_Y = 70
CONTENT_W = 750
CONTENT_H = 506


def build_maps_tab(app) -> None:
    """Zakładka 🗺️ Mapy: stoper mapy na żywo (HUD + Client.txt), statystyki sesji i historia."""
    f_live = app._make_card(app.root, "⏱️ Licznik czasu na mapce (Client.txt)")
    f_live.configure(width=CONTENT_W, height=202)
    app._apply_glass(f_live, CONTENT_X, CONTENT_Y, CONTENT_W, 202)
    f_live.pack_propagate(False)

    top_row = ctk.CTkFrame(f_live, fg_color="transparent")
    top_row.pack(fill="x", padx=14, pady=(0, 6))

    timer_box = ctk.CTkFrame(top_row, fg_color=THEME["BG_INNER"], corner_radius=10, width=215, height=74)
    timer_box.pack(side="left")
    timer_box.pack_propagate(False)
    app.lbl_map_live_timer = ctk.CTkLabel(
        timer_box, text="00:00", font=("Consolas", 28, "bold"), text_color=THEME["ACCENT_GOLD"],
    )
    app.lbl_map_live_timer.pack(pady=(8, 0))
    app.lbl_map_live_state = ctk.CTkLabel(
        timer_box, text="Oczekiwanie na mapę...", font=("Segoe UI", 9, "bold"), text_color=THEME["TEXT_MUTED"],
    )
    app.lbl_map_live_state.pack(pady=(0, 6))

    info_col = ctk.CTkFrame(top_row, fg_color="transparent")
    info_col.pack(side="left", fill="both", expand=True, padx=(14, 0))
    app.lbl_map_live_area = ctk.CTkLabel(
        info_col, text="Strefa: —", font=("Segoe UI", 13, "bold"), text_color=THEME["TEXT_MAIN"], anchor="w",
    )
    app.lbl_map_live_area.pack(fill="x", pady=(2, 2))
    has_log = app.log_watcher.is_active()
    app.lbl_map_client_status = ctk.CTkLabel(
        info_col,
        text="● Client.txt: podłączony" if has_log else "● Client.txt: oczekiwanie na uruchomienie PoE 2",
        font=("Segoe UI", 10),
        text_color=THEME["TIER_A"] if has_log else THEME["TIER_S"],
        anchor="w",
    )
    app.lbl_map_client_status.pack(fill="x", pady=(0, 4))
    ctk.CTkButton(
        info_col, text="👁 Testuj stoper & toast", width=165, height=28, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10, "bold"),
        command=app._test_map_live_and_toast,
    ).pack(anchor="w")

    opts_row = ctk.CTkFrame(f_live, fg_color="transparent")
    opts_row.pack(side="bottom", fill="x", padx=14, pady=(4, 14))
    app.var_map_live_hud = tk.BooleanVar(value=bool(app.cfg.get("map_live_hud", True)))
    app.var_map_toast = tk.BooleanVar(value=bool(app.cfg.get("map_tracker_enabled", True)))
    app.var_map_xp_tab = tk.BooleanVar(value=bool(app.cfg.get("map_xp_enabled", True)))
    ctk.CTkSwitch(
        opts_row, text="Nakładka stopera na żywo (HUD)", variable=app.var_map_live_hud,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 10), text_color=THEME["TEXT_MAIN"], command=app._on_map_tab_opts_changed,
    ).pack(side="left", padx=(0, 16))
    ctk.CTkSwitch(
        opts_row, text="Toast po mapie", variable=app.var_map_toast,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 10), text_color=THEME["TEXT_MAIN"], command=app._on_map_tab_opts_changed,
    ).pack(side="left", padx=(0, 16))
    ctk.CTkSwitch(
        opts_row, text="Śledzenie XP", variable=app.var_map_xp_tab,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 10), text_color=THEME["TEXT_MAIN"], command=app._on_map_tab_opts_changed,
    ).pack(side="left")

    f_hist = app._make_card(app.root)
    f_hist.configure(width=CONTENT_W, height=294)
    app._apply_glass(f_hist, CONTENT_X, CONTENT_Y + 212, CONTENT_W, 294)
    f_hist.pack_propagate(False)

    h_hdr = ctk.CTkFrame(f_hist, fg_color="transparent")
    h_hdr.pack(fill="x", padx=14, pady=(10, 6))
    ctk.CTkLabel(
        h_hdr, text="📊 Sesja i historia ukończonych map",
        font=("Segoe UI", 13, "bold"), text_color=THEME["ACCENT_GOLD"],
    ).pack(side="left")
    ctk.CTkButton(
        h_hdr, text="🗑 Resetuj sesję", width=118, height=26, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10), command=app._reset_map_session,
    ).pack(side="right")

    kpi_row = ctk.CTkFrame(f_hist, fg_color="transparent")
    kpi_row.pack(fill="x", padx=14, pady=(0, 8))
    for col in range(4):
        kpi_row.grid_columnconfigure(col, weight=1, uniform="mkpi")

    def _make_kpi(col: int, title: str, init: str, col_hex: str):
        box = ctk.CTkFrame(kpi_row, fg_color=THEME["BG_INNER"], corner_radius=8)
        box.grid(row=0, column=col, sticky="ew", padx=3)
        ctk.CTkLabel(box, text=title, font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"]).pack(pady=(6, 1))
        lbl = ctk.CTkLabel(box, text=init, font=("Segoe UI", 12, "bold"), text_color=col_hex)
        lbl.pack(pady=(0, 6))
        return lbl

    app.lbl_map_kpi_count = _make_kpi(0, "Ukończone mapy", "0", THEME["TEXT_MAIN"])
    app.lbl_map_kpi_avg = _make_kpi(1, "Średni czas", "—", THEME["ACCENT_GOLD"])
    app.lbl_map_kpi_xp = _make_kpi(2, "XP w sesji", "—", THEME["TIER_A"])
    app.lbl_map_kpi_xph = _make_kpi(3, "Średnie XP / h", "—", THEME["TIER_B"])

    app.map_history_frame = ctk.CTkScrollableFrame(
        f_hist, fg_color=THEME["BG_INNER"], corner_radius=8, border_width=0,
    )
    app.map_history_frame.pack(fill="both", expand=True, padx=14, pady=(0, 10))

    app._tab_widgets["maps"] = [
        (f_live, {"x": CONTENT_X, "y": CONTENT_Y}),
        (f_hist, {"x": CONTENT_X, "y": CONTENT_Y + 212}),
    ]


def build_trade_tab(app) -> None:
    """Zakładka ⚖️ Handel & Gear: kursy poe.ninja, Gear Optimizer i szybki Price Check."""
    f_mkt = app._make_card(app.root, "⚖️ Status rynku (poe.ninja & PoE Trade)")
    f_mkt.configure(width=CONTENT_W, height=218)
    app._apply_glass(f_mkt, CONTENT_X, CONTENT_Y, CONTENT_W, 218)
    f_mkt.pack_propagate(False)

    cur_row = ctk.CTkFrame(f_mkt, fg_color="transparent")
    cur_row.pack(fill="x", padx=14, pady=(0, 6))
    cur_row.grid_columnconfigure(0, weight=1, uniform="c")
    cur_row.grid_columnconfigure(1, weight=1, uniform="c")
    cur_row.grid_columnconfigure(2, weight=1, uniform="c")

    def _make_cur_tile(col_idx: int, icon_name: str, title: str, init_val: str):
        box = ctk.CTkFrame(cur_row, fg_color=THEME["BG_INNER"], corner_radius=8, border_width=0)
        box.grid(row=0, column=col_idx, sticky="ew", padx=4)
        ip = app._asset_path(icon_name)
        if os.path.exists(ip):
            cimg = ctk.CTkImage(light_image=Image.open(ip), dark_image=Image.open(ip), size=(24, 24))
            ctk.CTkLabel(box, image=cimg, text="").pack(pady=(7, 2))
        ctk.CTkLabel(box, text=title, font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"]).pack()
        lbl = ctk.CTkLabel(box, text=init_val, font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"])
        lbl.pack(pady=(0, 7))
        return lbl

    app.lbl_mkt_chaos = _make_cur_tile(0, "divine.png", "1 Div = Chaos", "...")
    app.lbl_mkt_exalted = _make_cur_tile(1, "exalted.png", "1 Div = Exalted", "...")
    app.lbl_mkt_divine = _make_cur_tile(2, "chaos.png", "1 Chaos = Ex", "...")

    app.lbl_market = ctk.CTkLabel(f_mkt, text="Ładowanie cen z poe.ninja...", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"])
    app.lbl_market.pack(anchor="w", padx=14, pady=(0, 2))

    trow = ctk.CTkFrame(f_mkt, fg_color="transparent")
    trow.pack(side="bottom", fill="x", padx=14, pady=(2, 10))
    app.lbl_trade_status = ctk.CTkLabel(
        trow, text="● PoE Trade: niepołączono", text_color=THEME["TEXT_MUTED"], font=("Segoe UI", 10, "bold"),
    )
    app.lbl_trade_status.pack(side="left")
    ctk.CTkButton(
        trow, text="↻ Odśwież ceny", width=112, height=26, corner_radius=6,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10), command=app._refresh_market_async,
    ).pack(side="right")
    ctk.CTkButton(
        trow, text="🌐 Okno PoE Trade", width=128, height=26, corner_radius=6,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["ACCENT_GOLD"], font=("Segoe UI", 10, "bold"), command=app._open_trade_login,
    ).pack(side="right", padx=(0, 8))

    f_opt = app._make_card(app.root, "🧠 Multi-Slot Gear Optimizer")
    f_opt.configure(width=369, height=278)
    app._apply_glass(f_opt, CONTENT_X, CONTENT_Y + 228, 369, 278)
    f_opt.pack_propagate(False)
    ctk.CTkLabel(
        f_opt,
        text="Dobiera najlepszy zestaw itemów (klata, buty, rękawice, pasek, ringi) pod Twój budżet, resy, Life, STR/DEX/INT oraz wolne sockety na runy.",
        font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"], wraplength=335, justify="left", anchor="w",
    ).pack(fill="x", padx=14, pady=(4, 10))
    ctk.CTkLabel(
        f_opt,
        text="• Tryby: Najtańsze / Max Obrona / Max Staty\n• Głębokie szukanie z adaptacyjnymi wagami\n• Teleport do Hideoutu (🏠) jednym kliknięciem",
        font=("Segoe UI", 10), text_color=THEME["TEXT_MAIN"], justify="left", anchor="w",
    ).pack(fill="x", padx=14, pady=(0, 8))
    ctk.CTkButton(
        f_opt, text="🧠 Otwórz Gear Optimizer", height=40, corner_radius=9,
        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 12, "bold"),
        command=app._open_gear_optimizer,
    ).pack(side="bottom", fill="x", padx=14, pady=(6, 12))

    f_pc = app._make_card(app.root, "💎 Szybki Price Check")
    f_pc.configure(width=369, height=278)
    app._apply_glass(f_pc, CONTENT_X + 381, CONTENT_Y + 228, 369, 278)
    f_pc.pack_propagate(False)
    item_hk = str(app.cfg.get("item_hotkey", "Alt + F"))
    ctk.CTkLabel(
        f_pc,
        text="Najedź w grze na przedmiot i wciśnij skrót — aplikacja odczyta mody ze schowka i sprawdzi aktualne oferty na PoE 2 Trade (z opcją -10% tolerancji).",
        font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"], wraplength=335, justify="left", anchor="w",
    ).pack(fill="x", padx=14, pady=(4, 10))
    hk_box = ctk.CTkFrame(f_pc, fg_color=THEME["BG_INNER"], corner_radius=8)
    hk_box.pack(fill="x", padx=14, pady=(0, 8))
    ctk.CTkLabel(hk_box, text="Aktywny skrót:", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=10, pady=8)
    app.lbl_trade_item_hk = ctk.CTkLabel(hk_box, text=item_hk, font=("Consolas", 11, "bold"), text_color=THEME["ACCENT_GOLD"])
    app.lbl_trade_item_hk.pack(side="right", padx=10, pady=8)

    pc_btns = ctk.CTkFrame(f_pc, fg_color="transparent")
    pc_btns.pack(side="bottom", fill="x", padx=14, pady=(6, 12))
    ctk.CTkButton(
        pc_btns, text="⌨️ Zmień skrót", height=34, corner_radius=8,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 11, "bold"),
        command=lambda: app._start_hotkey_capture(target="item"),
    ).pack(side="left", fill="x", expand=True, padx=(0, 6))
    ctk.CTkButton(
        pc_btns, text="⚙️ Ustawienia Trade", height=34, corner_radius=8,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 11, "bold"),
        command=app._open_settings,
    ).pack(side="left", fill="x", expand=True)

    app._tab_widgets["trade"] = [
        (f_mkt, {"x": CONTENT_X, "y": CONTENT_Y}),
        (f_opt, {"x": CONTENT_X, "y": CONTENT_Y + 228}),
        (f_pc, {"x": CONTENT_X + 381, "y": CONTENT_Y + 228}),
    ]


def build_expedition_tab(app, builtin_rune_b64: dict[str, str]) -> None:
    """Zakładka 🧭 Ekspedycja: wyłącznie skaner tablicy Ekspedycji i ściągawka run."""
    f_ctrl = app._make_card(app.root, "✦ Skaner Ekspedycji")
    f_ctrl.configure(width=CONTENT_W, height=218)
    app._apply_glass(f_ctrl, CONTENT_X, CONTENT_Y, CONTENT_W, 218)
    f_ctrl.pack_propagate(False)

    hk = app.cfg.get("exp_hotkey", "F8")
    app.btn_scan_now = ctk.CTkButton(
        f_ctrl, text=f"▶  Skanuj teraz ({hk})", height=48, corner_radius=10,
        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"], border_width=0,
        font=("Segoe UI", 14, "bold"), command=app._trigger_exp_scan,
    )
    app.btn_scan_now.pack(fill="x", padx=14, pady=(6, 14))

    crow3 = ctk.CTkFrame(f_ctrl, fg_color="transparent")
    crow3.pack(fill="x", padx=14, pady=(0, 12))
    app.var_exp_auto_hide = tk.BooleanVar(value=not bool(app.cfg.get("exp_pin", False)))
    ctk.CTkSwitch(
        crow3, text="Auto-ukrywanie wyników", variable=app.var_exp_auto_hide,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"], command=app._toggle_exp_pin,
    ).pack(side="left")
    ctk.CTkButton(
        crow3, text="Ukryj teraz", width=110, height=28, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10), command=app._hide_exp_overlay,
    ).pack(side="right")

    app.var_exp_auto_scan = tk.BooleanVar(value=bool(app.cfg.get("exp_auto_scan", True)))
    ctk.CTkSwitch(
        f_ctrl, text="Auto-skan po otwarciu Ekspedycji", variable=app.var_exp_auto_scan,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"], command=app._toggle_exp_auto_scan,
    ).pack(anchor="w", padx=14, pady=(0, 10))

    f_sum = app._make_card(app.root, "◆ Ściągawka Tierów Run (ikony Ekspedycji)")
    f_sum.configure(width=CONTENT_W, height=278)
    app._apply_glass(f_sum, CONTENT_X, CONTENT_Y + 228, CONTENT_W, 278)
    f_sum.pack_propagate(False)

    runes_row = ctk.CTkFrame(f_sum, fg_color="transparent")
    runes_row.pack(fill="x", padx=14, pady=(4, 14))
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
        pill = ctk.CTkFrame(runes_row, fg_color=THEME["BG_INNER"], corner_radius=8, border_width=0, height=70)
        pill.grid(row=0, column=idx, sticky="ew", padx=3)
        pill.pack_propagate(False)
        ctk.CTkFrame(pill, fg_color=rcol, width=3, corner_radius=2).pack(side="left", fill="y", pady=6, padx=(4, 2))
        b64 = builtin_rune_b64.get(rname)
        if b64:
            rim = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA").resize((24, 24), Image.Resampling.LANCZOS)
            rimg = ctk.CTkImage(light_image=rim, dark_image=rim, size=(24, 24))
            ctk.CTkLabel(pill, image=rimg, text="").pack(side="left", padx=(4, 4), pady=4)
        tbox = ctk.CTkFrame(pill, fg_color="transparent")
        tbox.pack(side="left", pady=4)
        ctk.CTkLabel(tbox, text=rname, font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MAIN"]).pack(anchor="w")
        ctk.CTkLabel(tbox, text=rtier, font=("Segoe UI", 8, "bold"), text_color=rcol).pack(anchor="w")

    app.lbl_exp_summary = ctk.CTkLabel(
        f_sum, text="Kalibracja skrótu, okna i wzorców run dostępna pod ikoną ⚙️ Ustawienia.",
        text_color=THEME["TEXT_MUTED"], font=("Segoe UI", 10), anchor="w", wraplength=690, justify="left",
    )
    app.lbl_exp_summary.pack(fill="x", padx=14, pady=(0, 8))

    app._tab_widgets["exp"] = [
        (f_ctrl, {"x": CONTENT_X, "y": CONTENT_Y}),
        (f_sum, {"x": CONTENT_X, "y": CONTENT_Y + 228}),
    ]


def build_stash_tab(app) -> None:
    """Zakładka 📦 Stash & EQ: skaner zakładek Stasha oraz zrzut ekwipunku 12×5."""
    f_scan = app._make_card(app.root, "◆ Skaner Stasha")
    f_scan.configure(width=376, height=CONTENT_H)
    app._apply_glass(f_scan, CONTENT_X, CONTENT_Y, 376, CONTENT_H)
    f_scan.pack_propagate(False)

    r1 = ctk.CTkFrame(f_scan, fg_color="transparent")
    r1.pack(fill="x", padx=12, pady=(0, 6))
    ctk.CTkLabel(r1, text="Zakładki (→):", font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MAIN"]).pack(side="left")
    app.var_stash_tabs = tk.StringVar(value="1")
    ctk.CTkEntry(
        r1, textvariable=app.var_stash_tabs, width=40, height=26, justify="center",
        fg_color=THEME["BG_INNER"], border_color=THEME["BORDER_SUBTLE"], text_color=THEME["ACCENT_GOLD"],
    ).pack(side="left", padx=(6, 6))
    ctk.CTkButton(
        r1, text="📐 Zaznacz Stash", width=128, height=26, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        font=("Segoe UI", 10, "bold"), command=app._select_stash_area,
    ).pack(side="right")

    r2 = ctk.CTkFrame(f_scan, fg_color="transparent")
    r2.pack(fill="x", padx=12, pady=(0, 4))
    app.var_stash_skip_gems = tk.BooleanVar(value=True)
    app.var_stash_skip_cur = tk.BooleanVar(value=True)
    ctk.CTkCheckBox(
        r2, text="Pomiń Gemy", variable=app.var_stash_skip_gems,
        fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
    ).pack(side="left", padx=(0, 12))
    ctk.CTkCheckBox(
        r2, text="Pomiń Currency", variable=app.var_stash_skip_cur,
        fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
    ).pack(side="left")

    app.var_stash_use_trade = tk.BooleanVar(value=True)
    app.var_stash_only_t15 = tk.BooleanVar(value=True)
    r3_st = ctk.CTkFrame(f_scan, fg_color="transparent")
    r3_st.pack(fill="x", padx=12, pady=(0, 8))
    ctk.CTkCheckBox(
        r3_st, text="Uniki / Rare (Trade)",
        variable=app.var_stash_use_trade,
        fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
    ).pack(side="left", padx=(0, 10))
    ctk.CTkCheckBox(
        r3_st, text="Waystony T15+",
        variable=app.var_stash_only_t15,
        fg_color=THEME["BTN_PRIMARY"], border_color=THEME["BORDER_SUBTLE"], font=("Segoe UI", 10),
    ).pack(side="left")

    app.btn_stash_start = ctk.CTkButton(
        f_scan, text="▶ Skanuj otwarty Stash (F7 / Esc)", height=32, corner_radius=8,
        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
        font=("Segoe UI", 11, "bold"), command=app._start_stash_scan_from_tab,
    )
    app.btn_stash_start.pack(fill="x", padx=12, pady=(0, 6))

    app.lbl_stash_status = ctk.CTkLabel(
        f_scan, text="Otwórz pierwszą zakładkę w PoE 2 i kliknij Skanuj (F7).",
        font=("Segoe UI", 10, "bold"), text_color=THEME["ACCENT_GOLD"],
        fg_color=THEME["BG_INNER"], corner_radius=7, height=28, wraplength=336,
    )
    app.lbl_stash_status.pack(fill="x", padx=12, pady=(0, 6))

    app.stash_list_box = ctk.CTkTextbox(
        f_scan, fg_color=THEME["BG_INNER"], text_color=THEME["TEXT_MAIN"],
        font=("Consolas", 9), corner_radius=8, border_width=1, border_color=THEME["BORDER_SUBTLE"],
        state="disabled",
    )
    app.stash_list_box.pack(fill="both", expand=True, padx=12, pady=(0, 10))
    if getattr(app, "last_stash_scan", None):
        s_sum, s_lines = app.last_stash_scan
        app._on_stash_tab_done(s_sum, s_lines, True)

    f_inv = app._make_card(app.root, "◆ Zrzut EQ → Stash (12×5)")
    f_inv.configure(width=362, height=CONTENT_H)
    app._apply_glass(f_inv, CONTENT_X + 388, CONTENT_Y, 362, CONTENT_H)
    f_inv.pack_propagate(False)

    ir1 = ctk.CTkFrame(f_inv, fg_color="transparent")
    ir1.pack(fill="x", padx=12, pady=(0, 8))
    ctk.CTkButton(
        ir1, text="📐 Obszar EQ", width=136, height=28, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        font=("Segoe UI", 10, "bold"), command=app._select_inv_area,
    ).pack(side="left")
    ctk.CTkButton(
        ir1, text="⌨️ Zmień skrót", width=124, height=28, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        font=("Segoe UI", 10, "bold"), command=lambda: app._start_hotkey_capture(target="inv"),
    ).pack(side="right")

    inv_hk = str(app.cfg.get("inv_dump_hotkey", "F6"))
    app.btn_inv_dump = ctk.CTkButton(
        f_inv, text=f"▶ Zrzuć EQ do Stasha ({inv_hk})", height=34, corner_radius=8,
        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"],
        font=("Segoe UI", 11, "bold"), command=app._trigger_inv_dump,
    )
    app.btn_inv_dump.pack(fill="x", padx=12, pady=(0, 6))

    app.lbl_inv_status = ctk.CTkLabel(
        f_inv, text="", font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"],
        fg_color=THEME["BG_INNER"], corner_radius=7, height=26,
    )
    app.lbl_inv_status.pack(fill="x", padx=12, pady=(0, 10))

    ctk.CTkLabel(
        f_inv, text="Wykluczone sloty (kliknij, aby pominąć):",
        font=("Segoe UI", 10, "bold"), text_color=THEME["TEXT_MAIN"], anchor="w",
    ).pack(fill="x", padx=12, pady=(0, 6))

    grid_wrap = tk.Frame(f_inv, bg=THEME["BG_INNER"], highlightthickness=1, highlightbackground=THEME["BORDER_SUBTLE"])
    grid_wrap.pack(padx=12, pady=(0, 10))
    app._inv_slot_btns = {}
    for row in range(INV_ROWS):
        for col in range(INV_COLS):
            btn = tk.Button(
                grid_wrap, text="", width=2, height=1, relief="flat", bd=0,
                font=("Segoe UI", 8, "bold"), cursor="hand2",
                command=lambda c=col, r=row: app._toggle_inv_excluded(c, r),
            )
            btn.grid(row=row, column=col, padx=1, pady=1, ipadx=1, ipady=2)
            app._inv_slot_btns[(col, row)] = btn
    app._refresh_inv_grid()

    ir_bot = ctk.CTkFrame(f_inv, fg_color="transparent")
    ir_bot.pack(fill="x", padx=12, pady=(2, 10))
    ctk.CTkButton(
        ir_bot, text="🗑 Wyczyść", width=105, height=26, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        font=("Segoe UI", 10), command=app._clear_inv_excluded,
    ).pack(side="left")
    ctk.CTkLabel(
        ir_bot, text="Czerwony = pominięty", font=("Segoe UI", 9), text_color=THEME["TEXT_MUTED"],
    ).pack(side="right")

    app._tab_widgets["stash"] = [
        (f_scan, {"x": CONTENT_X, "y": CONTENT_Y}),
        (f_inv, {"x": CONTENT_X + 388, "y": CONTENT_Y}),
    ]


def build_frenzy_tab(app) -> None:
    """Zakładka 🎯 Frenzy & Mysz: nakładka ładunków oraz auto-kliker pod MMB."""
    app.var_bbox = [tk.IntVar(value=v) for v in app.cfg["scan_bbox"]]
    app.var_thresh = tk.DoubleVar(value=app.cfg["threshold"])
    app.var_tx = tk.IntVar(value=app.cfg["target_x"])
    app.var_ty = tk.IntVar(value=app.cfg["target_y"])
    app.var_alpha = tk.DoubleVar(value=app.cfg["alpha"])
    app.var_zoom = tk.DoubleVar(value=app.cfg["zoom"])
    app.var_fps = tk.IntVar(value=app.cfg["fps"])

    app.btn_toggle = ctk.CTkButton(
        app.root, text="▶  Uruchom nakładkę", width=564, height=44, corner_radius=10,
        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"], border_width=0,
        font=("Segoe UI", 14, "bold"), command=app._toggle_running,
    )
    app.btn_edit = ctk.CTkButton(
        app.root, text="✥  Przesuń okienko", width=174, height=44, corner_radius=10,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], border_width=1, border_color=THEME["BORDER_SUBTLE"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 12, "bold"), command=app._toggle_edit_mode,
    )

    f_disp = app._make_card(app.root, "🖥 Wygląd nakładki")
    f_disp.configure(width=369, height=450)
    app._apply_glass(f_disp, CONTENT_X, CONTENT_Y + 56, 369, 450)
    f_disp.pack_propagate(False)

    s1 = ctk.CTkFrame(f_disp, fg_color="transparent")
    s1.pack(fill="x", padx=14, pady=(8, 10))
    app._add_slider(s1, "Przezroczystość", app.var_alpha, 0.20, 1.00, 0.02, compact=True, fmt=lambda v: f"{int(round(v*100))}%")

    s2 = ctk.CTkFrame(f_disp, fg_color="transparent")
    s2.pack(fill="x", padx=14, pady=(4, 14))
    app._add_slider(s2, "Powiększenie (Zoom)", app.var_zoom, 1.0, 3.0, 0.1, compact=True, fmt=lambda v: f"{v:.1f}x")

    arow = ctk.CTkFrame(f_disp, fg_color=THEME["BG_INNER"], corner_radius=8)
    arow.pack(fill="x", padx=14, pady=(8, 14))
    bb = app.cfg["scan_bbox"]
    app.lbl_scan_area_summary = ctk.CTkLabel(
        arow, text=f"Buff: {bb[0]},{bb[1]} – {bb[2]},{bb[3]}",
        font=("Consolas", 10), text_color=THEME["TEXT_MUTED"],
    )
    app.lbl_scan_area_summary.pack(side="left", padx=10, pady=8)
    ctk.CTkButton(
        arow, text="Zaznacz", width=96, height=26, corner_radius=6,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10, "bold"), command=app._select_scan_area,
    ).pack(side="right", padx=6, pady=6)

    f_mouse = app._make_card(app.root, "🖱️ Myszka PoE 2 (w oknie gry)")
    f_mouse.configure(width=369, height=450)
    app._apply_glass(f_mouse, CONTENT_X + 381, CONTENT_Y + 56, 369, 450)
    f_mouse.pack_propagate(False)

    app.var_mouse_hold = tk.BooleanVar(value=bool(app.cfg.get("mouse_hold_mmb", False)))
    btn_map_rev = {"left": "LPM", "right": "PPM", "both": "LPM + PPM"}
    app.var_mouse_btn = tk.StringVar(value=btn_map_rev.get(str(app.cfg.get("mouse_btn_mode", "left")), "LPM"))

    ctk.CTkSwitch(
        f_mouse, text="Trzymaj Scroll (MMB) → Auto-klik", variable=app.var_mouse_hold,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"], command=app._on_mouse_setting_changed,
    ).pack(anchor="w", padx=14, pady=(16, 18))

    brow = ctk.CTkFrame(f_mouse, fg_color="transparent")
    brow.pack(fill="x", padx=14, pady=(0, 14))
    ctk.CTkLabel(brow, text="Przycisk:", font=("Segoe UI", 11), text_color=THEME["TEXT_MUTED"]).pack(side="left", padx=(0, 10))
    ctk.CTkSegmentedButton(
        brow, values=["LPM", "PPM", "LPM + PPM"], variable=app.var_mouse_btn,
        fg_color=THEME["BG_INNER"], selected_color=THEME["BTN_PRIMARY"],
        selected_hover_color=THEME["BTN_PRIMARY_HOVER"], unselected_color=THEME["BG_INNER"],
        font=("Segoe UI", 10, "bold"), command=lambda _v: app._on_mouse_setting_changed(),
    ).pack(side="left", fill="x", expand=True)

    app._tab_widgets["frenzy"] = [
        (app.btn_toggle, {"x": CONTENT_X, "y": CONTENT_Y}),
        (app.btn_edit, {"x": CONTENT_X + 576, "y": CONTENT_Y}),
        (f_disp, {"x": CONTENT_X, "y": CONTENT_Y + 56}),
        (f_mouse, {"x": CONTENT_X + 381, "y": CONTENT_Y + 56}),
    ]


def build_campaign_tab(app) -> None:
    """Zakładka 📜 Kampania: poradnik poe2way.com z auto-śledzeniem Client.txt."""
    f_ctrl = app._make_card(app.root)
    f_ctrl.configure(width=CONTENT_W, height=54)
    app._apply_glass(f_ctrl, CONTENT_X, CONTENT_Y, CONTENT_W, 54)
    f_ctrl.pack_propagate(False)
    crow = ctk.CTkFrame(f_ctrl, fg_color="transparent")
    crow.pack(fill="x", padx=14, pady=10)

    app.var_camp_auto = tk.BooleanVar(value=bool(app.cfg.get("camp_auto_log", True)))
    ctk.CTkSwitch(
        crow, text="Auto-śledzenie (Client.txt)", variable=app.var_camp_auto,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"],
        command=app._on_camp_setting_changed,
    ).pack(side="left")

    has_log = app.log_watcher.is_active()
    app.lbl_client_txt = ctk.CTkLabel(
        crow, text="●", font=("Segoe UI", 12),
        text_color=THEME["TIER_A"] if has_log else THEME["TIER_S"],
    )
    app.lbl_client_txt.pack(side="left", padx=(6, 14))

    app.var_camp_ocr = tk.BooleanVar(value=bool(app.cfg.get("camp_quest_ocr", False)))
    ctk.CTkSwitch(
        crow, text="OCR Quest Tracker", variable=app.var_camp_ocr,
        progress_color=THEME["BTN_PRIMARY"], button_color=THEME["TEXT_MAIN"],
        font=("Segoe UI", 11), text_color=THEME["TEXT_MAIN"],
        command=app._on_camp_ocr_changed,
    ).pack(side="left")

    app.btn_camp_ov = ctk.CTkButton(
        crow, text="👁 Pokaż nakładkę", width=155, height=32, corner_radius=8,
        fg_color=THEME["BTN_PRIMARY"], hover_color=THEME["BTN_PRIMARY_HOVER"], border_width=0,
        font=("Segoe UI", 11, "bold"), command=app._toggle_campaign_overlay,
    )
    app.btn_camp_ov.pack(side="right")

    f_step = app._make_card(app.root, "Checklista (poe2way.com)")
    f_step.configure(width=CONTENT_W, height=442)
    app._apply_glass(f_step, CONTENT_X, CONTENT_Y + 64, CONTENT_W, 442)
    f_step.pack_propagate(False)
    sbar = ctk.CTkFrame(f_step, fg_color="transparent")
    sbar.pack(fill="x", padx=14, pady=(0, 8))

    act_vals = [ACT_LABELS.get(a, f"Akt {a}") for a in app.campaign.available_acts()]
    cur_label = ACT_LABELS.get(app.campaign.act_id, f"Akt {app.campaign.act_id}")
    app.var_camp_act = tk.StringVar(value=cur_label)
    app._camp_label_to_id = {ACT_LABELS.get(a, f"Akt {a}"): a for a in app.campaign.available_acts()}
    ctk.CTkOptionMenu(
        sbar, values=act_vals, variable=app.var_camp_act, width=150, height=28,
        fg_color=THEME["BG_INNER"], button_color=THEME["BTN_SECONDARY"], button_hover_color=THEME["BTN_SECONDARY_HOVER"],
        dropdown_fg_color=THEME["BG_CARD"], text_color=THEME["TEXT_MAIN"],
        command=app._on_camp_act_selected,
    ).pack(side="left")

    ctk.CTkButton(
        sbar, text="◀", width=36, height=28, corner_radius=8,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], border_width=0,
        command=app._camp_prev,
    ).pack(side="left", padx=(8, 4))
    ctk.CTkButton(
        sbar, text="▶", width=36, height=28, corner_radius=8,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"], border_width=0,
        command=app._camp_next,
    ).pack(side="left")

    app.lbl_camp_area = ctk.CTkLabel(sbar, text="", font=("Segoe UI", 12, "bold"), text_color=THEME["ACCENT_GOLD"])
    app.lbl_camp_area.pack(side="right")

    app.camp_tasks_frame = ctk.CTkScrollableFrame(
        f_step, height=180, fg_color=THEME["BG_INNER"], corner_radius=8, border_width=0,
    )
    app.camp_tasks_frame.pack(fill="both", expand=True, padx=14, pady=(0, 6))

    app.lbl_camp_reward = ctk.CTkLabel(
        f_step, text="", font=("Segoe UI", 10, "bold"), text_color=THEME["TIER_A"], anchor="w", wraplength=695, justify="left",
    )
    app.lbl_camp_reward.pack(fill="x", padx=14, pady=(0, 10))

    app._tab_widgets["camp"] = [
        (f_ctrl, {"x": CONTENT_X, "y": CONTENT_Y}),
        (f_step, {"x": CONTENT_X, "y": CONTENT_Y + 64}),
    ]


def build_filters_tab(app) -> None:
    """Zakładka 🎛️ Filtry: instalacja paczek filtrów dźwiękowych PoE 2."""
    top_bar = ctk.CTkFrame(
        app.root, fg_color=THEME["BG_CARD"], corner_radius=10,
        border_width=1, border_color=THEME["BORDER_SUBTLE"], width=CONTENT_W, height=48,
    )
    app._apply_glass(top_bar, CONTENT_X, CONTENT_Y, CONTENT_W, 48)
    top_bar.pack_propagate(False)
    app.lbl_poe2_dir = ctk.CTkLabel(
        top_bar, text=f"Folder docelowy: {app._poe2_filters_dir()}",
        text_color=THEME["TEXT_MUTED"], font=("Consolas", 10), anchor="w",
    )
    app.lbl_poe2_dir.pack(side="left", fill="x", expand=True, padx=(14, 8))
    ctk.CTkButton(
        top_bar, text="📂 Otwórz", width=90, height=28, corner_radius=7,
        fg_color=THEME["BTN_SECONDARY"], hover_color=THEME["BTN_SECONDARY_HOVER"],
        text_color=THEME["TEXT_MAIN"], font=("Segoe UI", 10), command=app._open_poe2_filters_dir,
    ).pack(side="right", padx=(0, 12))

    f_list = app._make_card(app.root, "🎛️ Filtry kasynowe PoE 2")
    f_list.configure(width=CONTENT_W, height=448)
    app._apply_glass(f_list, CONTENT_X, CONTENT_Y + 58, CONTENT_W, 448)
    f_list.pack_propagate(False)
    app.filter_install_btns = {}
    dst_dir = app._poe2_filters_dir()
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
            text_color=THEME["TEXT_MAIN"], fg_color=THEME["BTN_SECONDARY"], corner_radius=6, padx=7, pady=1,
        ).pack(side="left", padx=(8, 0))
        ctk.CTkLabel(left, text=desc, font=("Segoe UI", 10), text_color=THEME["TEXT_MUTED"], wraplength=455, justify="left").pack(anchor="w", pady=(4, 0))

        installed = os.path.exists(os.path.join(dst_dir, fname))
        btn_txt = "✓ Zainstalowano / Przeinstaluj" if installed else "📥 Zainstaluj"
        btn_col = THEME["BTN_SECONDARY"] if installed else THEME["BTN_PRIMARY"]
        btn_hov = THEME["BTN_SECONDARY_HOVER"] if installed else THEME["BTN_PRIMARY_HOVER"]
        btn = ctk.CTkButton(
            box, text=btn_txt, width=178, height=34, corner_radius=8,
            fg_color=btn_col, hover_color=btn_hov, border_width=0,
            font=("Segoe UI", 11, "bold"),
            command=lambda fn=fname: app._install_filter_pack(fn),
        )
        btn.pack(side="right", padx=14, pady=12)
        app.filter_install_btns[fname] = btn

    app.lbl_filter_status = ctk.CTkLabel(
        f_list,
        text="Po instalacji wejdź w PoE 2: Options -> Game -> Item Filter i wybierz zainstalowany filtr.",
        text_color=THEME["TEXT_MUTED"], font=("Segoe UI", 10),
    )
    app.lbl_filter_status.pack(anchor="w", padx=14, pady=(0, 12))

    app._tab_widgets["filters"] = [
        (top_bar, {"x": CONTENT_X, "y": CONTENT_Y}),
        (f_list, {"x": CONTENT_X, "y": CONTENT_Y + 58}),
    ]
