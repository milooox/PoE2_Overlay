import re
import cv2
import numpy as np
from PIL import Image

from item_price_checker import parse_poe2_clipboard


def default_stash_bbox(sw: int, sh: int) -> list[int]:
    """Zwraca domyślny obszar Stasha dopasowany do proporcji HUD PoE 2 (działa też na 21:9 / 16:10)."""
    hud_w = min(int(sw), int(round(sh * (16.0 / 9.0))))
    return [int(hud_w * 0.010), int(sh * 0.130), int(hud_w * 0.340), int(sh * 0.700)]


def default_inv_bbox(sw: int, sh: int) -> list[int]:
    """Zwraca domyślny obszar Ekwipunku (12x5) zakotwiczony do prawej krawędzi ekranu."""
    hud_w = min(int(sw), int(round(sh * (16.0 / 9.0))))
    return [max(0, int(sw) - int(hud_w * 0.345)), int(sh * 0.540), max(10, int(sw) - int(hud_w * 0.015)), int(sh * 0.790)]


TAB_LABELS_PL = {
    "socketable": "Runy / Socketable",
    "essence": "Esencje",
    "delirium": "Delirium",
    "gem": "Gemy",
    "currency": "Currency",
    "grid": "Zwykła / Quad",
}


def classify_stash_tab(grab: Image.Image) -> str:
    """
    Rozpoznaje układ otwartej zakładki Stasha w PoE 2 niezależnie od kolejności zakładek:
    'socketable', 'essence', 'delirium', 'gem', 'currency' lub 'grid'.
    """
    arr = np.asarray(grab.convert("RGB"))
    if arr.size == 0:
        return "grid"
    ch, cw = arr.shape[:2]
    if ch < 40 or cw < 40:
        return "grid"

    r = arr[:, :, 0].astype(np.float32)
    g = arr[:, :, 1].astype(np.float32)
    b = arr[:, :, 2].astype(np.float32)
    dark_red = float(np.mean((r > 22) & (r < 90) & (r > g * 1.35) & (r > b * 1.35)))

    cur_well = float(np.mean(arr[int(ch * 0.34):int(ch * 0.64), int(cw * 0.42):int(cw * 0.58)]))
    ess_well = float(np.mean(arr[int(ch * 0.06):int(ch * 0.36), int(cw * 0.41):int(cw * 0.59)]))
    top_edges = (
        float(np.mean(arr[int(ch * 0.02):int(ch * 0.07), :int(cw * 0.18)]))
        + float(np.mean(arr[int(ch * 0.02):int(ch * 0.07), int(cw * 0.82):]))
    )
    top_mid = float(np.mean(arr[int(ch * 0.02):int(ch * 0.07), int(cw * 0.25):int(cw * 0.75)]))

    if top_mid > top_edges * 1.35 and top_mid > 50.0:
        return "socketable"
    if cur_well < 24.0 and top_edges > 80.0:
        return "currency"
    if ess_well < 24.0 and cur_well < 28.0 and top_edges < 65.0:
        return "essence"
    if dark_red > 0.055 and cur_well < 34.0:
        return "delirium"
    if top_edges > 72.0 and cur_well > 35.0:
        return "gem"
    return "grid"


def detect_occupied_points(
    grab: Image.Image,
    bbox: tuple[int, int, int, int],
    skip_gems: bool = False,
    skip_currency: bool = False,
    tab_type: str | None = None,
) -> list[tuple[int, int]]:
    """
    Wykrywa zajęte sloty na dowolnej zakładce Stasha (zwykła 12x12, Quad 24x24, Runy, Esencje, Delirium, Currency)
    i zwraca listę współrzędnych ekranu (cx, cy) posortowaną wierszami od góry do dołu.
    """
    arr = np.asarray(grab.convert("RGB"))
    if arr.size == 0:
        return []
    h, w = arr.shape[:2]
    ttype = tab_type or classify_stash_tab(grab)
    if skip_gems and ttype == "gem":
        return []
    if skip_currency and ttype == "currency":
        return []
    hsv = cv2.cvtColor(arr, cv2.COLOR_RGB2HSV)
    # Ikony przedmiotów (w tym ciemniejsze bazy na czarnym tle) + lokalny kontrast + cyfry stacków
    v_chan = hsv[:, :, 2]
    bg_v = cv2.GaussianBlur(v_chan, (31, 31), 0)
    v_diff = cv2.subtract(v_chan, bg_v)
    m_icon = ((v_chan > 70) | ((hsv[:, :, 1] > 75) & (v_chan > 48)) | (v_diff > 36)).astype(np.uint8) * 255
    m_icon = cv2.morphologyEx(m_icon, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    m_text = (hsv[:, :, 2] > 105).astype(np.uint8) * 255
    m_text = cv2.dilate(m_text, np.ones((3, 3), np.uint8))
    mask = cv2.bitwise_or(m_icon, m_text)

    num, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask)
    min_area = max(20, int((w * h) * 0.00020))
    cands: list[tuple[float, float, int]] = []
    for i in range(1, num):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        if area >= min_area and bw >= 5 and bh >= 5:
            cx, cy = float(centroids[i][0]), float(centroids[i][1])
            cands.append((cx, cy, area))

    # Przygaszone cyfry stacków w lewym górnym rogu slotu (neutralna szarość/biel S < 45, V > 44)
    m_digit = ((hsv[:, :, 1] < 45) & (hsv[:, :, 2] > 44)).astype(np.uint8) * 255
    m_digit = cv2.dilate(m_digit, np.ones((4, 4), np.uint8))
    d_num, _dl, d_stats, d_cent = cv2.connectedComponentsWithStats(m_digit)
    shift_x, shift_y = max(8.0, w * 0.016), max(8.0, h * 0.016)
    for i in range(1, d_num):
        area = int(d_stats[i, cv2.CC_STAT_AREA])
        bw = int(d_stats[i, cv2.CC_STAT_WIDTH])
        bh = int(d_stats[i, cv2.CC_STAT_HEIGHT])
        if 35 <= area <= 2000 and 5 <= bw <= 55 and 6 <= bh <= 40:
            cx = min(w - 2.0, float(d_cent[i][0]) + shift_x)
            cy = min(h - 2.0, float(d_cent[i][1]) + shift_y)
            cands.append((cx, cy, area))

    # Tłumienie zbyt bliskich punktów (w/32 obsługuje zarówno 12x12, jak i Quad 24x24 oraz specjalne zakładki)
    min_dist = max(10, int(w / 32))
    cands.sort(key=lambda t: t[2], reverse=True)
    kept: list[tuple[int, int]] = []
    for cx, cy, _area in cands:
        if any((cx - kx) ** 2 + (cy - ky) ** 2 < min_dist ** 2 for kx, ky in kept):
            continue
        kept.append((int(round(cx)), int(round(cy))))

    row_band = max(16, int(h / 18))
    kept.sort(key=lambda p: (p[1] // row_band, p[0]))

    # Odfiltruj stałe elementy UI dla rozpoznanego układu zakładki
    filtered: list[tuple[int, int]] = []
    for px, py in kept:
        rx, ry = px / float(max(1, w)), py / float(max(1, h))
        if ttype == "socketable" and (ry < 0.095 or ry > 0.90):
            continue
        if ttype == "essence" and ((0.41 <= rx <= 0.59 and 0.06 <= ry <= 0.37) or ry > 0.90):
            continue
        if ttype == "currency" and (0.42 <= rx <= 0.58 and 0.34 <= ry <= 0.64):
            continue
        filtered.append((px, py))

    x1, y1, _x2, _y2 = bbox
    return [(x1 + px, y1 + py) for px, py in filtered]


def extract_waystone_tier(text: str) -> int | None:
    """Wyciąga tier Waystone'a (np. 15 lub 16) z tekstu Ctrl+C."""
    m = re.search(r"^Waystone Tier:\s*(\d+)", text, re.MULTILINE | re.IGNORECASE)
    if m:
        return int(m.group(1))
    m2 = re.search(r"\(Tier\s*(\d+)\)", text, re.IGNORECASE)
    if m2:
        return int(m2.group(1))
    return None


def slot_row_col(cx: int, cy: int, bbox: tuple[int, int, int, int], grid_n: int = 12) -> tuple[int, int]:
    """Zwraca 1-indeksowaną pozycję (rząd, kolumna) w siatce Stasha."""
    x1, y1, x2, y2 = bbox
    cw = max(1.0, (x2 - x1) / float(grid_n))
    ch = max(1.0, (y2 - y1) / float(grid_n))
    col = max(1, min(grid_n, int((cx - x1) // cw) + 1))
    row = max(1, min(grid_n, int((cy - y1) // ch) + 1))
    return row, col


def parse_stash_clipboard(
    text: str,
    skip_gems: bool = True,
    skip_currency: bool = True,
    min_waystone_tier: int = 15,
) -> tuple[str, int, str] | None:
    """
    Parsuje opis przedmiotu ze Stasha (Ctrl+C).
    Zwraca (nazwa_do_wyceny, ilość, item_class) albo None jeśli pominięty / nie-przedmiot.
    """
    item = parse_poe2_clipboard(text)
    if not item:
        return None
    ic_low = item.item_class.lower()
    if skip_gems and "gem" in ic_low:
        return None
    if skip_currency and ("currency" in ic_low and "socketable" not in ic_low and "rune" not in item.base_type.lower() and "essence" not in item.base_type.lower()):
        return None
    if min_waystone_tier > 1 and ("waystone" in ic_low or "waystone" in item.base_type.lower()):
        wt = extract_waystone_tier(text)
        if wt is not None and wt < min_waystone_tier:
            return None

    qty = 1
    m = re.search(r"^Stack Size:\s*(\d+)\s*/", text, re.MULTILINE | re.IGNORECASE)
    if m:
        qty = max(1, int(m.group(1)))

    name = item.base_type or item.name
    if not name:
        return None
    return name, qty, item.item_class


INV_COLS = 12
INV_ROWS = 5


def compute_inventory_dump_points(
    grab: Image.Image,
    bbox: tuple[int, int, int, int],
    excluded: set[tuple[int, int]] | None = None,
) -> list[tuple[int, int, int, int]]:
    """
    Sprawdza siatkę Ekwipunku (12x5) i zwraca listę zajętych, niewykluczonych slotów
    jako (col, row, screen_cx, screen_cy) kolumnami od lewej do prawej.
    """
    arr = np.asarray(grab.convert("RGB"))
    if arr.size == 0:
        return []
    h, w = arr.shape[:2]
    hsv = cv2.cvtColor(arr, cv2.COLOR_RGB2HSV)
    excl = excluded or set()
    x1, y1, x2, y2 = bbox
    cw = (x2 - x1) / float(INV_COLS)
    ch = (y2 - y1) / float(INV_ROWS)
    out: list[tuple[int, int, int, int]] = []
    for col in range(INV_COLS):
        for row in range(INV_ROWS):
            if (col, row) in excl:
                continue
            ix1 = max(0, int(round((col + 0.16) * (w / float(INV_COLS)))))
            ix2 = min(w, int(round((col + 0.84) * (w / float(INV_COLS)))))
            iy1 = max(0, int(round((row + 0.16) * (h / float(INV_ROWS)))))
            iy2 = min(h, int(round((row + 0.84) * (h / float(INV_ROWS)))))
            if ix2 <= ix1 or iy2 <= iy1:
                continue
            cell_hsv = hsv[iy1:iy2, ix1:ix2]
            v = cell_hsv[:, :, 2]
            s = cell_hsv[:, :, 1]
            bright_px = int(np.count_nonzero((v > 70) | ((s > 75) & (v > 48))))
            if bright_px >= 12 or float(v.mean()) > 28.0:
                cx = int(round(x1 + (col + 0.5) * cw))
                cy = int(round(y1 + (row + 0.5) * ch))
                out.append((col, row, cx, cy))
    return out
