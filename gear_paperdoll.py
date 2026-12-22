"""Interaktywna wizualizacja ekwipunku PoE 2 (paperdoll) w dużym formacie z tooltipami."""
from __future__ import annotations

import os
import sys
import tkinter as tk
from typing import Callable
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from gear_optimizer import CONSTRAINT_KEYS, SLOT_DEFS
from ui_theme import THEME


# Rozmiary ikon dla poszczególnych slotów (px)
ICON_SIZES: dict[str, tuple[int, int]] = {
    "helmet": (56, 46),
    "amulet": (38, 30),
    "ring_1": (38, 30),
    "body":   (68, 82),
    "ring_2": (38, 30),
    "gloves": (62, 58),
    "belt":   (70, 28),
    "boots":  (62, 58),
}


def render_poe_slot_icon(slot_key: str, width: int, height: int, active: bool = True) -> Image.Image:
    """
    Rysuje ostrą (4x supersampling) sylwetkę ekwipunku w stylu Path of Exile 2.
    active=True: ciepłe, postarzane złoto/stal; active=False: ciemne żelazo/łupek.
    """
    S = 4
    W, H = max(16, int(width)) * S, max(16, int(height)) * S
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if active:
        body = (212, 180, 114, 248)
        body_mid = (172, 140, 82, 248)
        body_dark = (138, 108, 56, 248)
        rim = (255, 240, 194, 255)
        shadow = (56, 42, 18, 255)
        gem = (228, 108, 66, 245)
        gem_hi = (255, 224, 178, 255)
    else:
        body = (88, 98, 122, 238)
        body_mid = (70, 79, 100, 238)
        body_dark = (52, 60, 78, 238)
        rim = (134, 148, 178, 245)
        shadow = (22, 26, 36, 255)
        gem = (68, 86, 120, 225)
        gem_hi = (150, 170, 205, 240)

    def px(fx: float, fy: float) -> tuple[float, float]:
        return (fx * W, fy * H)

    lw = max(2, int(min(W, H) * 0.028))

    if slot_key == "helmet":
        # Barbute / Great Helm z grzebieniem, przyłbicą T i naramienną krawędzią
        # Podstawa / garda dolna
        d.polygon([
            px(0.24, 0.44), px(0.26, 0.80), px(0.41, 0.94),
            px(0.50, 0.96), px(0.59, 0.94), px(0.74, 0.80), px(0.76, 0.44),
        ], fill=body_dark, outline=shadow, width=lw)
        # Główna kopuła hełmu
        d.pieslice([W * 0.22, H * 0.12, W * 0.78, H * 0.74], 180, 360, fill=body, outline=rim, width=lw)
        d.polygon([
            px(0.22, 0.43), px(0.78, 0.43), px(0.74, 0.78),
            px(0.58, 0.93), px(0.50, 0.95), px(0.42, 0.93), px(0.26, 0.78),
        ], fill=body, outline=rim, width=lw)
        # Grzebień / listwa centralna
        d.polygon([px(0.46, 0.05), px(0.54, 0.05), px(0.56, 0.34), px(0.44, 0.34)], fill=body, outline=rim, width=lw)
        d.line([px(0.50, 0.06), px(0.50, 0.43)], fill=rim, width=max(2, lw))
        # Ciemny prawy półprofil dla głębi (nieprzezroczysty odcień metalu)
        d.polygon([px(0.50, 0.14), px(0.75, 0.43), px(0.72, 0.76), px(0.50, 0.93)], fill=body_mid)
        # Przyłbica w kształcie T (ciemny otwór)
        d.polygon([
            px(0.30, 0.47), px(0.70, 0.47), px(0.68, 0.56),
            px(0.54, 0.56), px(0.54, 0.87), px(0.46, 0.87),
            px(0.46, 0.56), px(0.32, 0.56),
        ], fill=(12, 14, 20, 255), outline=shadow, width=max(2, lw - 1))
        # Łuk brwiowy / grzbiet nad wizjerem
        d.polygon([px(0.24, 0.42), px(0.50, 0.37), px(0.76, 0.42), px(0.74, 0.47), px(0.50, 0.43), px(0.26, 0.47)],
                  fill=body_dark, outline=rim, width=max(1, lw - 1))
        # Osłony policzków
        d.line([px(0.31, 0.62), px(0.42, 0.84)], fill=shadow, width=max(1, lw - 1))
        d.line([px(0.69, 0.62), px(0.58, 0.84)], fill=shadow, width=max(1, lw - 1))

    elif slot_key == "body":
        # Pełna zbroja płytowa: naramienniki, kirys z centralną granią, pas i tassets (osłony bioder)
        # Płaszcz / cień za kołnierzem
        d.polygon([px(0.34, 0.08), px(0.66, 0.08), px(0.62, 0.20), px(0.38, 0.20)], fill=shadow)
        # Naramienniki (pauldrons)
        d.polygon([px(0.26, 0.14), px(0.08, 0.21), px(0.04, 0.36), px(0.18, 0.44), px(0.28, 0.34)],
                  fill=body_dark, outline=rim, width=lw)
        d.polygon([px(0.74, 0.14), px(0.92, 0.21), px(0.96, 0.36), px(0.82, 0.44), px(0.72, 0.34)],
                  fill=body_dark, outline=rim, width=lw)
        # Druga warstwa naramienników
        d.arc([W * 0.06, H * 0.22, W * 0.32, H * 0.42], 140, 310, fill=rim, width=lw)
        d.arc([W * 0.68, H * 0.22, W * 0.94, H * 0.42], 230, 40, fill=rim, width=lw)
        # Tassets (płyty udowe / dolne)
        for tx1, tx2, ty in ((0.24, 0.47, 0.91), (0.53, 0.76, 0.91)):
            d.polygon([px(tx1, 0.66), px(tx2, 0.66), px(tx2 + (0.03 if tx1 > 0.4 else -0.01), ty), px(tx1 - (0.03 if tx1 < 0.4 else -0.01), ty)],
                      fill=body_dark, outline=rim, width=lw)
            d.line([px(tx1, 0.77), px(tx2, 0.77)], fill=shadow, width=max(2, lw - 1))
        # Środkowa płyta (fauld / fartuch)
        d.polygon([px(0.41, 0.64), px(0.59, 0.64), px(0.56, 0.93), px(0.50, 0.97), px(0.44, 0.93)],
                  fill=body, outline=rim, width=lw)
        # Główny kirys
        d.polygon([
            px(0.28, 0.14), px(0.41, 0.10), px(0.50, 0.17), px(0.59, 0.10),
            px(0.72, 0.14), px(0.78, 0.32), px(0.70, 0.63),
            px(0.50, 0.68), px(0.30, 0.63), px(0.22, 0.32),
        ], fill=body, outline=rim, width=lw)
        # Cieniowanie prawej połowy kirysu (nieprzezroczysty odcień metalu)
        d.polygon([
            px(0.50, 0.17), px(0.59, 0.10), px(0.72, 0.14),
            px(0.78, 0.32), px(0.70, 0.63), px(0.50, 0.68),
        ], fill=body_mid)
        # Wycięcie szyi
        d.polygon([px(0.38, 0.10), px(0.50, 0.19), px(0.62, 0.10), px(0.56, 0.08), px(0.44, 0.08)],
                  fill=(12, 14, 20, 255), outline=rim, width=max(2, lw - 1))
        # Anatomiczne żebra i centralna grań
        d.line([px(0.50, 0.19), px(0.50, 0.96)], fill=rim, width=max(2, lw))
        d.line([px(0.27, 0.35), px(0.50, 0.42), px(0.73, 0.35)], fill=shadow, width=max(2, lw))
        d.line([px(0.29, 0.49), px(0.50, 0.55), px(0.71, 0.49)], fill=shadow, width=max(2, lw - 1))
        # Klamra pasa na kirysie
        d.rectangle([W * 0.44, H * 0.59, W * 0.56, H * 0.69], fill=body_dark, outline=rim, width=max(2, lw - 1))
        d.ellipse([W * 0.475, H * 0.62, W * 0.525, H * 0.665], fill=gem, outline=gem_hi, width=max(1, lw - 2))

    elif slot_key == "gloves":
        # Para płytowych rękawic (gauntlets) — rozchylone mankiety + palce
        for side in (-1, 1):
            def gp(lx: float, ly: float) -> tuple[float, float]:
                cx = 0.29 if side == -1 else 0.71
                return (W * (cx + side * lx), H * ly)

            # Mankiet rozszerzany
            d.polygon([gp(-0.15, 0.90), gp(0.14, 0.87), gp(0.12, 0.56), gp(-0.11, 0.58)],
                      fill=body_dark, outline=rim, width=lw)
            # Wierzch dłoni
            d.polygon([gp(-0.12, 0.58), gp(0.12, 0.56), gp(0.15, 0.34), gp(-0.11, 0.34)],
                      fill=body, outline=rim, width=lw)
            # Osłona kłykci
            d.line([gp(-0.12, 0.38), gp(0.15, 0.38)], fill=rim, width=max(2, lw))
            # Kciuk na zewnątrz/do środka
            d.polygon([gp(0.12, 0.48), gp(0.21, 0.36), gp(0.19, 0.29), gp(0.13, 0.36)],
                      fill=body_dark, outline=rim, width=max(1, lw - 1))
            # 4 opancerzone palce
            for fi, (fx, fh) in enumerate(((-0.08, 0.14), (-0.02, 0.08), (0.04, 0.10), (0.10, 0.17))):
                d.polygon([
                    gp(fx - 0.026, 0.34), gp(fx + 0.026, 0.34),
                    gp(fx + 0.022, fh), gp(fx - 0.022, fh),
                ], fill=body if fi % 2 == 0 else body_dark, outline=rim, width=max(1, lw - 1))
            # Detal mankietu
            d.line([gp(-0.13, 0.72), gp(0.13, 0.70)], fill=shadow, width=max(2, lw - 1))
            d.ellipse([
                min(gp(-0.02, 0.79)[0], gp(0.02, 0.83)[0]),
                min(gp(-0.02, 0.79)[1], gp(0.02, 0.83)[1]),
                max(gp(-0.02, 0.79)[0], gp(0.02, 0.83)[0]),
                max(gp(-0.02, 0.79)[1], gp(0.02, 0.83)[1]),
            ], fill=rim)

    elif slot_key == "boots":
        # Para pancernych nagolenników / sabatonów (wygięte noski, osłona kolana i kostki)
        for side in (-1, 1):
            def bp(lx: float, ly: float) -> tuple[float, float]:
                cx = 0.29 if side == -1 else 0.71
                return (W * (cx + side * lx), H * ly)

            # Cholewka / nagolennik
            d.polygon([
                bp(-0.13, 0.10), bp(0.10, 0.14), bp(0.09, 0.64),
                bp(0.22, 0.79), bp(0.20, 0.89), bp(-0.14, 0.89), bp(-0.14, 0.66),
            ], fill=body, outline=rim, width=lw)
            # Cieniowanie tyłu (nieprzezroczysty odcień metalu)
            d.polygon([bp(-0.13, 0.10), bp(-0.02, 0.12), bp(-0.03, 0.89), bp(-0.14, 0.89)],
                      fill=body_mid)
            # Osłona kolana (poleyn)
            d.polygon([bp(-0.14, 0.14), bp(0.11, 0.17), bp(0.12, 0.29), bp(-0.14, 0.27)],
                      fill=body_dark, outline=rim, width=max(1, lw - 1))
            # Segmenty sabatonu (stopy)
            d.line([bp(-0.12, 0.64), bp(0.10, 0.62)], fill=shadow, width=max(2, lw - 1))
            d.line([bp(0.02, 0.70), bp(0.16, 0.77)], fill=shadow, width=max(2, lw - 1))
            d.line([bp(-0.13, 0.84), bp(0.20, 0.84)], fill=shadow, width=max(2, lw - 1))
            # Nit na kostce
            p_riv = bp(0.01, 0.68)
            d.ellipse([p_riv[0] - lw * 1.1, p_riv[1] - lw * 1.1, p_riv[0] + lw * 1.1, p_riv[1] + lw * 1.1], fill=rim)

    elif slot_key == "belt":
        # Ciężki pas bitewny z okuciami i ozdobną klamrą z klejnotem
        # Pasek główny
        d.polygon([
            px(0.04, 0.30), px(0.96, 0.30), px(0.98, 0.50),
            px(0.96, 0.70), px(0.04, 0.70), px(0.02, 0.50),
        ], fill=body_dark, outline=rim, width=lw)
        # Górny/dolny pas skórzano-metalowy
        d.line([px(0.05, 0.37), px(0.95, 0.37)], fill=shadow, width=max(2, lw - 1))
        d.line([px(0.05, 0.63), px(0.95, 0.63)], fill=shadow, width=max(2, lw - 1))
        # Metalowe nity po bokach
        for nx in (0.14, 0.25, 0.34, 0.66, 0.75, 0.86):
            d.ellipse([W * nx - lw * 1.2, H * 0.44, W * nx + lw * 1.2, H * 0.56], fill=body, outline=shadow, width=1)
        # Płytki wzmacniające przy klamrze
        d.rectangle([W * 0.38, H * 0.22, W * 0.62, H * 0.78], fill=body, outline=rim, width=lw)
        d.rectangle([W * 0.42, H * 0.31, W * 0.58, H * 0.69], fill=(16, 18, 24, 255), outline=shadow, width=max(1, lw - 1))
        # Język / klejnot klamry
        d.polygon([px(0.50, 0.28), px(0.55, 0.50), px(0.50, 0.72), px(0.45, 0.50)], fill=gem, outline=gem_hi, width=max(1, lw - 1))

    elif slot_key == "amulet":
        # Łańcuszek + fasetowany wisior w oprawie
        d.arc([W * 0.24, H * 0.04, W * 0.76, H * 0.56], 180, 360, fill=body, width=max(3, int(lw * 1.3)))
        d.line([px(0.24, 0.29), px(0.42, 0.48)], fill=body, width=max(2, lw))
        d.line([px(0.76, 0.29), px(0.58, 0.48)], fill=body, width=max(2, lw))
        # Uchwyt wisiora
        d.ellipse([W * 0.44, H * 0.38, W * 0.56, H * 0.54], fill=body_dark, outline=rim, width=max(1, lw - 1))
        # Oprawa diamentowa
        d.polygon([px(0.50, 0.42), px(0.72, 0.64), px(0.50, 0.94), px(0.28, 0.64)],
                  fill=body, outline=rim, width=lw)
        # Klejnot wewnątrz
        d.polygon([px(0.50, 0.50), px(0.64, 0.65), px(0.50, 0.86), px(0.36, 0.65)],
                  fill=gem, outline=shadow, width=max(1, lw - 1))
        d.polygon([px(0.50, 0.50), px(0.43, 0.64), px(0.50, 0.68)], fill=gem_hi)

    elif slot_key in ("ring_1", "ring_2"):
        # Sygnet / pierścień 3/4 z koroną i klejnotem
        # Tylna obręcz
        d.arc([W * 0.20, H * 0.28, W * 0.80, H * 0.86], 180, 360, fill=body_dark, width=max(4, int(lw * 1.9)))
        # Przednia gruba obręcz
        d.arc([W * 0.20, H * 0.30, W * 0.80, H * 0.88], 0, 180, fill=body, width=max(5, int(lw * 2.4)))
        d.arc([W * 0.22, H * 0.33, W * 0.78, H * 0.85], 20, 160, fill=rim, width=max(2, lw - 1))
        # Korona / oprawa klejnotu
        d.polygon([px(0.36, 0.34), px(0.50, 0.14), px(0.64, 0.34), px(0.58, 0.46), px(0.42, 0.46)],
                  fill=body, outline=rim, width=lw)
        # Klejnot
        d.polygon([px(0.50, 0.18), px(0.60, 0.31), px(0.50, 0.42), px(0.40, 0.31)],
                  fill=gem, outline=shadow, width=max(1, lw - 1))
        d.polygon([px(0.50, 0.18), px(0.45, 0.30), px(0.50, 0.32)], fill=gem_hi)

    return img.resize((max(12, int(width)), max(12, int(height))), Image.LANCZOS)


# Duży, czytelny układ wzorowany na ekranie ekwipunku PoE 2 (wymiary canvasu 500 x 320)
# key -> (x, y, w, h, short_label, icon)
PAPERDOLL_LAYOUT: dict[str, tuple[int, int, int, int, str, str]] = {
    "helmet": (200, 14, 100, 74, "Hełm", "⛑"),
    "amulet": (320, 44, 60, 52, "Amulet", "📿"),
    "ring_1": (120, 128, 60, 52, "Ring 1", "💍"),
    "body":   (200, 100, 100, 122, "Klata", "🛡"),
    "ring_2": (320, 128, 60, 52, "Ring 2", "💍"),
    "gloves": (82, 206, 98, 92, "Rękawice", "🧤"),
    "belt":   (200, 234, 100, 52, "Pasek", "🎗"),
    "boots":  (320, 206, 98, 92, "Buty", "🥾"),
}

CANVAS_W = 500
CANVAS_H = 320


def _paperdoll_bg_path() -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, "assets", "paperdoll_bg.png")
    if os.path.isfile(p):
        return p
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "paperdoll_bg.png")


def format_slot_tooltip_lines(
    slot_key: str,
    is_active: bool,
    slot_perks: list[tuple[str, str]],
    boots_ms: int,
    constraints: dict[str, float],
) -> tuple[str, list[tuple[str, str]]]:
    """
    Buduje nagłówek oraz wiersze tooltipa dla danego slotu (czysty helper pod testy bez Tk).
    Zwraca: (nagłówek, [(tekst, klucz_koloru_THEME), ...]).
    """
    slot_label = SLOT_DEFS.get(slot_key, (slot_key, ""))[0]
    status_txt = "DO WYMIANY" if is_active else "POMINIĘTY (zostaje)"
    header = f"{slot_label} — {status_txt}"
    lines: list[tuple[str, str]] = []

    if is_active:
        req_lines: list[tuple[str, str]] = []
        if slot_key == "boots" and boots_ms > 0:
            req_lines.append((f"• Movement Speed ≥ {int(boots_ms)}%", "TEXT_MAIN"))
        for perk_label, min_val in slot_perks:
            mv = str(min_val or "").strip()
            suffix = f" (min: {mv})" if mv else ""
            req_lines.append((f"• {perk_label}{suffix}", "TEXT_MAIN"))
        if req_lines:
            lines.append(("Wymagane na tym slocie:", "ACCENT_GOLD"))
            lines.extend(req_lines)
        else:
            lines.append(("Wymagane na tym slocie: brak (tylko progi łączne)", "TEXT_MUTED"))
    else:
        lines.append(("Slot nie będzie wymieniany (LPM aby włączyć).", "TEXT_MUTED"))

    active_constraints = []
    label_map = {k: lbl.replace(" (%)", "%").replace("Min ", "") for k, lbl in CONSTRAINT_KEYS}
    for k, _lbl in CONSTRAINT_KEYS:
        val = float((constraints or {}).get(k, 0) or 0)
        if val > 0:
            if k.endswith("_res"):
                active_constraints.append(f"{label_map[k].replace(' Res%', '')} {int(round(val))}%")
            else:
                active_constraints.append(f"{label_map[k]} {int(round(val))}")
    if active_constraints:
        lines.append(("Łączne progi (wszystkie aktywne sloty):", "TIER_A"))
        lines.append(("• " + " | ".join(active_constraints[:4]), "TEXT_MUTED"))
        if len(active_constraints) > 4:
            lines.append(("• " + " | ".join(active_constraints[4:]), "TEXT_MUTED"))

    lines.append(("LPM: włącz/wyłącz • PPM: cel dla nowego perka", "TEXT_MUTED"))
    return header, lines


class EquipmentPaperdoll(ctk.CTkFrame):
    """Duży, imersyjny schemat ekwipunku PoE 2 z gotyckim tłem, badge'ami i tooltipem."""

    def __init__(
        self,
        parent,
        on_toggle_slot: Callable[[str], None],
        on_select_target: Callable[[str], None],
        get_slot_info: Callable[[str], tuple[bool, list[tuple[str, str]], int, dict[str, float]]],
    ) -> None:
        super().__init__(
            parent,
            fg_color=THEME["BG_INNER"],
            corner_radius=10,
            border_width=1,
            border_color=THEME["BORDER_SUBTLE"],
        )
        self.on_toggle_slot = on_toggle_slot
        self.on_select_target = on_select_target
        self.get_slot_info = get_slot_info

        self.hovered_slot: str | None = None
        self.target_slot: str = "Wszystkie"
        self._tooltip_win: tk.Toplevel | None = None
        self._bg_photo: ImageTk.PhotoImage | None = None
        self._icon_photos: dict[tuple[str, bool], ImageTk.PhotoImage] = {}

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(8, 4))
        ctk.CTkLabel(
            hdr,
            text="🛡 Ekwipunek PoE 2 — podgląd i wybór slotów",
            font=("Segoe UI", 13, "bold"),
            text_color=THEME["ACCENT_GOLD"],
        ).pack(side="left")
        self.lbl_target = ctk.CTkLabel(
            hdr,
            text="Cel perka: Wszystkie",
            font=("Segoe UI", 11, "bold"),
            text_color=THEME["TIER_B"],
        )
        self.lbl_target.pack(side="right")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="x", padx=12, pady=(0, 8))

        self.canvas = tk.Canvas(
            body,
            width=CANVAS_W,
            height=CANVAS_H,
            bg="#090A0F",
            highlightthickness=1,
            highlightbackground="#6C582B",
            bd=0,
        )
        self.canvas.pack(side="left", padx=(2, 14), pady=2)
        self._load_bg_image()
        self._build_icon_cache()

        legend = ctk.CTkFrame(body, fg_color="transparent")
        legend.pack(side="left", fill="both", expand=True, pady=8)
        ctk.CTkLabel(
            legend, text="Sterowanie:", font=("Segoe UI", 12, "bold"),
            text_color=THEME["ACCENT_GOLD"], anchor="w",
        ).pack(fill="x", pady=(0, 6))
        for txt, col in (
            ("▪ Złota ramka — slot do wymiany", "ACCENT_GOLD"),
            ("▪ Niebieska otoczka — cel perka (PPM)", "TIER_B"),
            ("▪ Zielony badge — liczba perków", "TIER_A"),
            ("", "TEXT_MUTED"),
            ("Najedź myszą — podgląd wymagań", "TEXT_MAIN"),
            ("LPM — włącz / wyłącz slot", "TEXT_MUTED"),
            ("PPM — ustaw slot dla nowego perka", "TEXT_MUTED"),
        ):
            if not txt:
                ctk.CTkFrame(legend, fg_color="#252B3B", height=1).pack(fill="x", pady=6)
                continue
            ctk.CTkLabel(
                legend, text=txt, font=("Segoe UI", 11),
                text_color=THEME[col], anchor="w", justify="left", wraplength=240,
            ).pack(fill="x", pady=2)

        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<Button-1>", self._on_left_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.bind("<Destroy>", lambda _e: self.destroy_tooltip())

        self.refresh()

    def _load_bg_image(self) -> None:
        p = _paperdoll_bg_path()
        if not os.path.isfile(p):
            self._bg_photo = None
            return
        try:
            img = Image.open(p).convert("RGB").resize((CANVAS_W, CANVAS_H), Image.LANCZOS)
            self._bg_photo = ImageTk.PhotoImage(img)
        except Exception:
            self._bg_photo = None

    def _build_icon_cache(self) -> None:
        self._icon_photos.clear()
        for skey in PAPERDOLL_LAYOUT:
            iw, ih = ICON_SIZES.get(skey, (44, 44))
            for active_state in (True, False):
                pil_ico = render_poe_slot_icon(skey, iw, ih, active=active_state)
                self._icon_photos[(skey, active_state)] = ImageTk.PhotoImage(pil_ico)

    def set_target_slot(self, target: str) -> None:
        self.target_slot = target or "Wszystkie"
        disp = SLOT_DEFS[self.target_slot][0] if self.target_slot in SLOT_DEFS else self.target_slot
        self.lbl_target.configure(text=f"Cel perka: {disp}")
        self.refresh()

    def _hit_test(self, mx: int, my: int) -> str | None:
        for skey, (x, y, w, h, _lbl, _ico) in PAPERDOLL_LAYOUT.items():
            if x <= mx <= x + w and y <= my <= y + h:
                return skey
        return None

    def _draw_connectors(self) -> None:
        c = self.canvas
        col_line = "#4B3E22"
        # Subtelne linie łączące elementy ekwipunku
        c.create_line(250, 88, 250, 100, fill=col_line, width=2)
        c.create_line(250, 222, 250, 234, fill=col_line, width=2)
        c.create_line(180, 154, 200, 154, fill=col_line, width=2)
        c.create_line(300, 154, 320, 154, fill=col_line, width=2)
        c.create_line(300, 74, 320, 70, fill=col_line, width=2)
        c.create_line(180, 250, 200, 258, fill=col_line, width=2)
        c.create_line(300, 258, 320, 250, fill=col_line, width=2)

    def refresh(self) -> None:
        if not self.winfo_exists():
            return
        c = self.canvas
        c.delete("all")
        if self._bg_photo is not None:
            c.create_image(0, 0, image=self._bg_photo, anchor="nw")
        else:
            c.create_rectangle(0, 0, CANVAS_W, CANVAS_H, fill="#0B0D12", outline="")
        self._draw_connectors()

        target_key = self.target_slot if self.target_slot in SLOT_DEFS else None
        if not target_key:
            for k, (lbl, _cat) in SLOT_DEFS.items():
                if lbl == self.target_slot:
                    target_key = k
                    break

        for skey, (x, y, w, h, short_lbl, icon) in PAPERDOLL_LAYOUT.items():
            is_active, slot_perks, boots_ms, _cons = self.get_slot_info(skey)
            is_hover = skey == self.hovered_slot
            is_target = skey == target_key

            if is_active:
                fill = "#1B1E28" if not is_hover else "#282D3C"
                outline = "#E0B44A" if not is_hover else "#FFD873"
                inner_outline = "#6E5828"
                lw = 2
                txt_col = THEME["TEXT_MAIN"]
            else:
                fill = "#0E1016" if not is_hover else "#181C26"
                outline = "#2C3344" if not is_hover else "#4C5874"
                inner_outline = "#1A1E29"
                lw = 1
                txt_col = THEME["TEXT_MUTED"]

            if is_target:
                c.create_rectangle(x - 4, y - 4, x + w + 4, y + h + 4, outline=THEME["TIER_B"], width=2, dash=(5, 3))

            # Zewnętrzna gotycka ramka slotu
            c.create_rectangle(x, y, x + w, y + h, fill=fill, outline=outline, width=lw)
            c.create_rectangle(x + 3, y + 3, x + w - 3, y + h - 3, outline=inner_outline, width=1)

            # Złote nity w rogach aktywnych slotów
            if is_active:
                for rx, ry in ((x + 2, y + 2), (x + w - 2, y + 2), (x + 2, y + h - 2), (x + w - 2, y + h - 2)):
                    c.create_rectangle(rx - 1, ry - 1, rx + 1, ry + 1, fill="#D4AF37", outline="")

            cx, cy = x + w / 2, y + h / 2
            if h >= 110:
                icon_y, lbl_y, lbl_sz = y + 48, y + h - 16, 11
            elif h >= 88:
                icon_y, lbl_y, lbl_sz = y + 36, y + h - 15, 11
            elif h >= 70:
                icon_y, lbl_y, lbl_sz = y + 29, y + h - 14, 11
            elif h <= 54 and w >= 90:
                icon_y, lbl_y, lbl_sz = y + 18, y + h - 11, 10
            else:
                icon_y, lbl_y, lbl_sz = y + 19, y + h - 10, 10

            ico_photo = self._icon_photos.get((skey, is_active))
            if ico_photo is not None:
                c.create_image(cx, icon_y, image=ico_photo, anchor="center")
            else:
                c.create_text(cx, icon_y, text=icon, font=("Segoe UI Emoji", 14), fill=txt_col)
            c.create_text(cx, lbl_y, text=short_lbl, font=("Segoe UI", lbl_sz, "bold" if is_active else "normal"), fill=txt_col)

            # Licznik przypisanych perków (wliczając Min MS% dla butów)
            p_count = len(slot_perks) + (1 if (skey == "boots" and boots_ms > 0 and is_active) else 0)
            if p_count > 0 and is_active:
                bx1, by1, bx2, by2 = x + w - 22, y + 4, x + w - 4, y + 21
                c.create_rectangle(bx1, by1, bx2, by2, fill=THEME["TIER_A"], outline="#0B0D12", width=1)
                c.create_text((bx1 + bx2) / 2, (by1 + by2) / 2, text=str(p_count), font=("Segoe UI", 8, "bold"), fill="#0B0D12")

    def _on_motion(self, event) -> None:
        hit = self._hit_test(event.x, event.y)
        if hit != self.hovered_slot:
            self.hovered_slot = hit
            self.refresh()
            if hit:
                self._show_tooltip(hit, event.x_root, event.y_root)
            else:
                self.destroy_tooltip()
        elif hit and self._tooltip_win and self._tooltip_win.winfo_exists():
            self._position_tooltip(event.x_root, event.y_root)

    def _on_leave(self, _event) -> None:
        self.hovered_slot = None
        self.destroy_tooltip()
        self.refresh()

    def _on_left_click(self, event) -> None:
        hit = self._hit_test(event.x, event.y)
        if hit:
            self.on_toggle_slot(hit)
            self.refresh()
            self._show_tooltip(hit, event.x_root, event.y_root)

    def _on_right_click(self, event) -> None:
        hit = self._hit_test(event.x, event.y)
        if hit:
            self.on_select_target(hit)
            self.refresh()

    def _position_tooltip(self, rx: int, ry: int) -> None:
        if not self._tooltip_win or not self._tooltip_win.winfo_exists():
            return
        self._tooltip_win.update_idletasks()
        tw = self._tooltip_win.winfo_reqwidth()
        th = self._tooltip_win.winfo_reqheight()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        tx = rx + 18
        ty = ry + 16
        if tx + tw > sw - 8:
            tx = max(8, rx - tw - 14)
        if ty + th > sh - 8:
            ty = max(8, ry - th - 14)
        self._tooltip_win.geometry(f"+{tx}+{ty}")

    def _show_tooltip(self, slot_key: str, rx: int, ry: int) -> None:
        self.destroy_tooltip()
        is_active, slot_perks, boots_ms, constraints = self.get_slot_info(slot_key)
        header, lines = format_slot_tooltip_lines(slot_key, is_active, slot_perks, boots_ms, constraints)

        tw = tk.Toplevel(self)
        tw.overrideredirect(True)
        tw.attributes("-topmost", True)
        tw.configure(bg="#B89B5E" if is_active else "#3B4358")

        outer = tk.Frame(tw, bg="#0C0E14")
        outer.pack(fill="both", expand=True, padx=1, pady=1)

        # Baner w stylu Path of Exile 2
        banner_bg = "#252B4A" if is_active else "#181C26"
        banner = tk.Frame(outer, bg=banner_bg, padx=14, pady=6)
        banner.pack(fill="x")
        tk.Label(
            banner, text=header.upper(), font=("Segoe UI", 11, "bold"),
            fg="#E5C878" if is_active else THEME["TEXT_MUTED"],
            bg=banner_bg, anchor="center",
        ).pack(fill="x")

        tk.Frame(outer, bg="#7A663A" if is_active else "#2A3142", height=1).pack(fill="x")

        body = tk.Frame(outer, bg="#0C0E14", padx=14, pady=9)
        body.pack(fill="both", expand=True)

        for txt, col_key in lines:
            fg = THEME.get(col_key, THEME["TEXT_MAIN"])
            if col_key == "TEXT_MAIN":
                fg = "#98A8FF"
            tk.Label(
                body, text=txt, font=("Segoe UI", 11),
                fg=fg, bg="#0C0E14", anchor="w", justify="left", wraplength=380,
            ).pack(fill="x", pady=1)

        self._tooltip_win = tw
        self._position_tooltip(rx, ry)

    def destroy_tooltip(self) -> None:
        if self._tooltip_win is not None:
            try:
                if self._tooltip_win.winfo_exists():
                    self._tooltip_win.destroy()
            except Exception:
                pass
            self._tooltip_win = None
