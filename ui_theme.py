"""Paleta kolorów i helpery stylów pod CustomTkinter (bez rgba / CSS)."""
import ctypes
from PIL import Image, ImageFilter

THEME = {
    "BG_ROOT": "#0C0F11",
    "BG_CARD": "#161B22",
    "BG_INNER": "#1C222D",
    "BG_HOVER": "#252C3B",
    "BORDER_SUBTLE": "#2B3342",
    "ACCENT_GOLD": "#D4AF37",
    "BTN_PRIMARY": "#1E8E5A",
    "BTN_PRIMARY_HOVER": "#25A86B",
    "BTN_DANGER": "#B83232",
    "BTN_DANGER_HOVER": "#D13B3B",
    "BTN_SECONDARY": "#1F2433",
    "BTN_SECONDARY_HOVER": "#2B3245",
    "TEXT_MAIN": "#EAECEF",
    "TEXT_MUTED": "#8B94A6",
    "TIER_S": "#E0B44A",
    "TIER_A": "#2ECC71",
    "TIER_B": "#4DA3FF",
}

MODULE_DEFS = [
    ("maps", "🗺️ Mapy", "Licznik czasu na mapce & XP"),
    ("trade", "⚖️ Handel & Gear", "Rynek poe.ninja, Gear Optimizer & Price Check"),
    ("exp", "🧭 Ekspedycja", "Skaner Ekspedycji & Tier Run"),
    ("stash", "📦 Stash & EQ", "Skaner Stasha + Zrzut EQ"),
    ("frenzy", "🎯 Frenzy & Mysz", "Frenzy Charge + Auto-kliker MMB"),
    ("camp", "📜 Kampania", "Poradnik Kampanii (poe2way)"),
    ("filters", "🎛️ Filtry", "Filtry kasynowe PoE 2"),
]


def make_glass_card_image(bg_pil: Image.Image, x: int, y: int, w: int, h: int, tint=(14, 18, 26, 175)) -> tuple[Image.Image, str]:
    """Tworzy półprzezroczystą (frosted glass) teksturę karty z wycinka tła i zwraca (PIL.Image, avg_hex)."""
    crop = bg_pil.crop((x, y, x + w, y + h)).convert("RGBA")
    blurred = crop.filter(ImageFilter.GaussianBlur(radius=6))
    overlay = Image.new("RGBA", (w, h), tint)
    glass = Image.alpha_composite(blurred, overlay).convert("RGB")
    small = glass.resize((1, 1), Image.Resampling.BILINEAR)
    r, g, b = small.getpixel((0, 0))
    return glass, f"#{r:02X}{g:02X}{b:02X}"


def enable_dark_titlebar(window) -> None:
    """Włącza ciemny pasek tytułu Windows 10/11 przez DWM API (bezpieczny no-op poza Windows)."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        val = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass
