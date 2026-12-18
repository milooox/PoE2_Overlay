"""Paleta kolorów i helpery stylów pod CustomTkinter (bez rgba / CSS)."""
import ctypes

THEME = {
    "BG_ROOT": "#111518",
    "BG_CARD": "#161B22",
    "BG_INNER": "#1C222D",
    "BG_HOVER": "#252C3B",
    "BORDER_SUBTLE": "#262D3B",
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


def enable_dark_titlebar(window) -> None:
    """Włącza ciemny pasek tytułu Windows 10/11 przez DWM API (bezpieczny no-op poza Windows)."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        val = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass
