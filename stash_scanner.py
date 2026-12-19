import ctypes
import re
import threading
import time
import cv2
import numpy as np
from PIL import Image, ImageGrab

from item_price_checker import ParsedItem, build_trade_query, parse_poe2_clipboard
from mouse_helper import (
    focus_poe2_window,
    get_clipboard_seq,
    is_poe2_elevated_uipi_block,
    is_poe2_foreground,
    read_win32_clipboard_text,
    send_key_combo,
    send_key_input,
    send_key_tap,
    send_mouse_click_at,
    wait_for_keys_released,
)


def default_stash_bbox(sw: int, sh: int) -> list[int]:
    """Zwraca domyślny obszar Stasha dopasowany do proporcji HUD PoE 2 (działa też na 21:9 / 16:10)."""
    hud_w = min(int(sw), int(round(sh * (16.0 / 9.0))))
    return [int(hud_w * 0.010), int(sh * 0.130), int(hud_w * 0.340), int(sh * 0.785)]


def _make_wait_fn(closing_event: threading.Event, cancel_event: threading.Event | None = None):
    """Zwraca funkcję wait_stop(sec) reagującą natychmiast na zamknięcie aplikacji lub anulowanie skanu."""
    def _is_stopped() -> bool:
        return closing_event.is_set() or (cancel_event is not None and cancel_event.is_set())

    def _wait(sec: float) -> bool:
        remaining = max(0.0, float(sec))
        if remaining == 0.0:
            return _is_stopped()
        while remaining > 0.0:
            if _is_stopped():
                return True
            step = min(0.05, remaining)
            if closing_event.wait(step):
                return True
            remaining -= step
        return _is_stopped()

    return _wait, _is_stopped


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


def stash_trade_cache_key(item: ParsedItem) -> tuple[str | None, str]:
    """
    Wyznacza klucz cache PoE Trade dla przedmiotu ze Stasha.
    Zwraca (cache_key, skip_reason_if_none).
    """
    rl = item.rarity.lower()
    if rl not in ("unique", "rare", "magic"):
        return None, "normal_baza"
    if rl == "unique":
        return f"u:{item.name}:{item.base_type}", ""
    mods_sig = "|".join(f"{m.template}:{m.min_val}" for m in item.mods if m.selected)
    if not mods_sig:
        return None, "brak_perkow"
    return f"r:{item.item_class}:{mods_sig}", ""


def format_stash_report(
    totals: dict[str, dict],
    unpriced: list[str],
    reasons: dict[str, int],
    market,
    prefix: str = "",
    valuable_locs: list[tuple[float, str]] | None = None,
) -> tuple[str, list[str]]:
    """Formatuje czytelne podsumowanie i listę pozycji skanera Stasha."""
    sum_div = sum(v["div"] for v in totals.values())
    sorted_items = sorted(totals.items(), key=lambda kv: kv[1]["div"], reverse=True)
    lines = [
        f"{v['qty']:>4}x {k:<32} {market.format_price(v['div'])}"
        for k, v in sorted_items
    ]
    if valuable_locs:
        lines.append("")
        lines.append("--- 📍 Pozycje cennych itemów (Rząd / Kolumna) ---")
        for _dv, loc_txt in sorted(valuable_locs, key=lambda x: x[0], reverse=True)[:25]:
            lines.append(f"  • {loc_txt}")
    if unpriced:
        rsn_txt = ", ".join(f"{k}: {v}" for k, v in sorted(reasons.items(), key=lambda x: -x[1]))
        lines.append("")
        lines.append(f"--- Niewycenione ({len(unpriced)}) [{rsn_txt}] ---")
        lines.append(", ".join(unpriced[:20]) + ("..." if len(unpriced) > 20 else ""))
    summary = f"{prefix}💰 Suma Stasha: {market.format_price(sum_div)} ({sum_div:.2f} div, {len(sorted_items)} wycenionych)"
    return summary, lines


def price_stash_item_on_trade(
    raw: str,
    trade_client,
    stat_db,
    market,
    closing_event: threading.Event,
    trade_alive: bool = True,
    sleep_on_ok: float = 1.25,
    log_fn=None,
    cancel_event: threading.Event | None = None,
) -> tuple[float | None, str | None, str]:
    """Wycenia pojedynczy Unique / Rare / Jewel / Tablet ze Stasha przez TradeBridgeClient (z ochroną przed 429)."""
    wait_stop, is_stopped = _make_wait_fn(closing_event, cancel_event)
    if is_stopped():
        return None, None, "aborted"
    if not trade_alive:
        return None, None, "trade_offline"
    item = parse_poe2_clipboard(raw)
    if not item:
        return None, None, "nie_item"
    ckey, skip_rsn = stash_trade_cache_key(item)
    if not ckey:
        return None, None, skip_rsn

    cached = trade_client.get_cached(ckey, max_age_sec=1800.0)
    if cached is not None:
        return cached[0], cached[1], "cache"

    rl = item.rarity.lower()
    filters: list[tuple[str, float | None]] = []
    if rl != "unique":
        if not trade_client.ensure_stats_loaded(stat_db, timeout=10.0):
            return None, None, "stats_err"
        for m in item.mods:
            if not m.selected:
                continue
            sid = m.stat_id or stat_db.match_mod(m)
            if sid:
                filters.append((sid, m.min_val))
        if not filters:
            return None, None, "brak_stat_id"

    try:
        res, _used_relaxed = trade_client.search_raw_with_relax(
            item,
            filters,
            build_trade_query,
            closing_event=closing_event,
            cancel_event=cancel_event,
            relax_factor=0.9,
            delay_sec=0.6,
            timeout=10.0,
        )
        err_txt = str(res.get("error", ""))
        if err_txt == "aborted" or is_stopped():
            return None, None, "aborted"
        if "429" in err_txt:
            return None, None, "429_limit"
        if err_txt:
            return None, None, "trade_err"
        prices = [p for p in (res.get("prices") or []) if isinstance(p, dict) and p.get("amount") is not None and p.get("currency")]
        if not prices:
            if sleep_on_ok > 0:
                wait_stop(min(sleep_on_ok, 1.0))
            return None, None, "0_ofert"
        dval = market.trade_price_to_div(float(prices[0]["amount"]), str(prices[0]["currency"]))
        pstr = market.format_price(dval)
        trade_client.set_cached(ckey, dval, pstr, persist=True)
        if sleep_on_ok > 0:
            wait_stop(sleep_on_ok)
        return dval, pstr, "ok"
    except TimeoutError as e:
        if log_fn:
            log_fn(f"[Stash Trade] Timeout ({item.name or item.base_type}): {e}")
        return None, None, "timeout"
    except Exception as e:
        if log_fn:
            log_fn(f"[Stash Trade] Błąd ({item.name or item.base_type}): {e}")
        return None, None, "exc"


def run_inventory_dump_worker(
    bbox: tuple[int, int, int, int],
    excluded: set[tuple[int, int]],
    closing_event: threading.Event,
    on_status,
    on_cleanup,
    trigger_vks: list[int] | None = None,
) -> None:
    """Roboczy wątek zrzutu siatki 12x5 Ekwipunku do otwartego Stasha (Ctrl + LPM)."""
    u32 = ctypes.windll.user32
    ctrl_down = False
    try:
        wait_for_keys_released(trigger_vks or [0x75], stop_fn=closing_event.is_set, max_wait=0.35)
        if not is_poe2_foreground():
            on_status("⏳ Przełączam fokus na PoE 2...", "progress")
            focus_poe2_window()
            if closing_event.wait(0.25):
                return
        for _sec in range(20):
            if closing_event.is_set():
                return
            if u32.GetAsyncKeyState(0x1B) & 0x8000:
                on_status("⏹ Przerwano zrzut (Esc).", "warn")
                return
            if is_poe2_foreground():
                break
            if closing_event.wait(0.1):
                return
        if not is_poe2_foreground():
            on_status("Nie wykryto aktywnego okna PoE 2 — kliknij grę i naciśnij F6.", "warn")
            return
        if is_poe2_elevated_uipi_block():
            on_status("⚠ PoE 2 działa jako Administrator — uruchom PoE2 Helper jako Administrator!", "warn")
            return

        grab = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
        pts = compute_inventory_dump_points(grab, bbox, excluded)
        if not pts:
            on_status("Brak przedmiotów do zrzucenia (poza wykluczonymi).", "warn")
            return

        on_status(f"⏳ Zrzucanie {len(pts)} slotów do Stasha (Esc przerywa)...", "progress")
        for vk_rel in (0x12, 0xA4, 0xA5, 0x10, 0xA0, 0xA1):
            if u32.GetAsyncKeyState(vk_rel) & 0x8000:
                send_key_input(vk_rel, key_up=True)

        send_key_input(0x11, key_up=False)  # Ctrl down
        ctrl_down = True
        if closing_event.wait(0.015):
            return
        moved = 0
        aborted_esc = False
        for _col, _row, cx, cy in pts:
            if closing_event.is_set():
                break
            if u32.GetAsyncKeyState(0x1B) & 0x8000:
                aborted_esc = True
                break
            if not is_poe2_foreground():
                on_status(f"⏸ Zatrzymano (utracono fokus PoE 2) — przerzucono {moved}/{len(pts)}.", "warn")
                return
            if not send_mouse_click_at(cx, cy, pre_delay=0.020, hold_sec=0.015, wait_fn=closing_event.wait):
                break
            moved += 1
            if closing_event.wait(0.022):
                break

        if aborted_esc:
            on_status(f"⏹ Przerwano zrzut (Esc) — przerzucono {moved}/{len(pts)}.", "warn")
        else:
            on_status(f"✓ Przerzucono {moved}/{len(pts)} slotów do Stasha.", "ok")
    finally:
        if ctrl_down:
            try:
                send_key_input(0x11, key_up=True)  # Ctrl up
            except Exception:
                pass
        on_cleanup()


def _copy_slot_clipboard_win32(wait_stop, is_stopped, read_clipboard_fn=None) -> str:
    """Kopiuje opis przedmiotu pod kursorem bez blokowania głównego wątku Tk."""
    before_seq = get_clipboard_seq()
    send_key_combo(0x11, 0x43, hold_sec=0.014)
    if before_seq > 0:
        waited = 0.0
        changed = False
        while waited < 0.150:
            if is_stopped():
                return ""
            if wait_stop(0.010):
                return ""
            waited += 0.010
            if get_clipboard_seq() != before_seq:
                changed = True
                break
        if not changed:
            return ""
        text = read_win32_clipboard_text()
        if text or read_clipboard_fn is None:
            return text
        return read_clipboard_fn()
    if wait_stop(0.045):
        return ""
    if read_clipboard_fn is not None:
        return read_clipboard_fn()
    return read_win32_clipboard_text()


def run_stash_scan_worker(
    *,
    bbox: tuple[int, int, int, int],
    tabs_count: int,
    skip_gems: bool,
    skip_currency: bool,
    use_trade: bool,
    min_waystone_tier: int,
    market,
    trade_client,
    stat_db,
    closing_event: threading.Event,
    read_clipboard_fn,
    on_progress,
    on_report,
    on_retry_queue_updated,
    on_cleanup,
    log_fn=None,
    debug_overlay=None,
    safe_ui_fn=None,
    cancel_event: threading.Event | None = None,
    trigger_vks: list[int] | None = None,
) -> None:
    """
    Wielofazowy worker skanera Stasha (Faza 1: myszka + schowek Win32; Faza 2: kolejka PoE Trade w tle; Faza 3: backoff 429).
    on_report(summary, lines, is_final) jest gwarantowane z is_final=True na zakończenie wątku.
    """
    wait_stop, is_stopped = _make_wait_fn(closing_event, cancel_event)

    def _ui(fn) -> None:
        if safe_ui_fn is not None:
            safe_ui_fn(fn)
        elif not closing_event.is_set():
            fn()

    final_sent = False
    last_progress_ts = 0.0

    def _emit_progress(msg: str, force: bool = False) -> None:
        nonlocal last_progress_ts
        now = time.monotonic()
        if not force and (now - last_progress_ts) < 0.12:
            return
        last_progress_ts = now
        _ui(lambda m=msg: on_progress(m))

    def _emit_report(summary: str, lines: list[str], is_final: bool) -> None:
        nonlocal final_sent
        if is_final:
            final_sent = True
        _ui(lambda s=summary, ln=list(lines), fin=is_final: on_report(s, ln, fin))

    try:
        u32 = ctypes.windll.user32
        wait_for_keys_released(trigger_vks or [0x76], stop_fn=is_stopped, max_wait=0.35)
        if not is_poe2_foreground():
            _emit_progress("⏳ Przełączam fokus na PoE 2...", force=True)
            focus_poe2_window()
            if wait_stop(0.25):
                _emit_report("Przerwano.", [], True)
                return
        for _sec in range(25):
            if closing_event.is_set():
                return
            if cancel_event is not None and cancel_event.is_set():
                _emit_report("Przerwano skanowanie.", [], True)
                return
            if u32.GetAsyncKeyState(0x1B) & 0x8000:
                _emit_report("Przerwano (Esc).", [], True)
                return
            if is_poe2_foreground():
                break
            if wait_stop(0.1):
                return
        if not is_poe2_foreground():
            _emit_report("Nie wykryto aktywnego okna PoE 2 — kliknij grę i spróbuj ponownie.", [], True)
            return
        if is_poe2_elevated_uipi_block():
            _emit_report("⚠ PoE 2 działa jako Administrator — uruchom PoE2 Helper jako Administrator!", [], True)
            return

        trade_alive = use_trade and trade_client.is_alive()
        totals: dict[str, dict] = {}
        unpriced: list[str] = []
        reasons: dict[str, int] = {}
        trade_queue: list[dict] = []
        retry_queue: list[dict] = []
        valuable_locs: list[tuple[float, str]] = []
        aborted_reason = ""
        total_detected = 0
        total_copied = 0
        cell_w = max(1.0, (bbox[2] - bbox[0]) / 12.0)
        cell_h = max(1.0, (bbox[3] - bbox[1]) / 12.0)

        # Faza 1: Szybki odczyt zakładek myszką i schowkiem Win32
        for t_idx in range(tabs_count):
            if closing_event.is_set():
                aborted_reason = "Zamknięto"
                break
            if cancel_event is not None and cancel_event.is_set():
                aborted_reason = "Przerwano"
                break
            if u32.GetAsyncKeyState(0x1B) & 0x8000:
                aborted_reason = "Esc"
                break
            if not is_poe2_foreground():
                aborted_reason = "utracono fokus PoE 2"
                break

            u32.SetCursorPos(max(0, int(bbox[0]) - 15), max(0, int(bbox[1]) - 15))
            if debug_overlay is not None:
                _ui(debug_overlay.hide)
                if wait_stop(0.08):
                    aborted_reason = "Zamknięto" if closing_event.is_set() else "Przerwano"
                    break
            elif wait_stop(0.04):
                aborted_reason = "Zamknięto" if closing_event.is_set() else "Przerwano"
                break

            grab = ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
            if debug_overlay is not None:
                _ui(lambda: debug_overlay.show(bbox))

            tab_type = classify_stash_tab(grab)
            tab_lbl = TAB_LABELS_PL.get(tab_type, tab_type)
            pts = detect_occupied_points(grab, bbox, skip_gems=skip_gems, skip_currency=skip_currency, tab_type=tab_type)
            total_detected += len(pts)
            if not pts and ((skip_gems and tab_type == "gem") or (skip_currency and tab_type == "currency")):
                _emit_progress(f"Zakładka {t_idx + 1}/{tabs_count} [{tab_lbl}] — pominięto", force=True)
            else:
                _emit_progress(f"Zakładka {t_idx + 1}/{tabs_count} [{tab_lbl}]: wykryto {len(pts)} slotów...", force=True)

            seen_nonstackable: dict[str, list[tuple[int, int]]] = {}
            for s_idx, (cx, cy) in enumerate(pts):
                if closing_event.is_set():
                    aborted_reason = "Zamknięto"
                    break
                if cancel_event is not None and cancel_event.is_set():
                    aborted_reason = "Przerwano"
                    break
                if u32.GetAsyncKeyState(0x1B) & 0x8000:
                    aborted_reason = "Esc"
                    break
                if not is_poe2_foreground():
                    aborted_reason = "utracono fokus PoE 2"
                    break

                u32.SetCursorPos(int(cx), int(cy))
                if wait_stop(0.032):
                    aborted_reason = "Zamknięto" if closing_event.is_set() else "Przerwano"
                    break

                raw = _copy_slot_clipboard_win32(wait_stop, is_stopped, read_clipboard_fn=read_clipboard_fn)
                if is_stopped():
                    aborted_reason = "Zamknięto" if closing_event.is_set() else "Przerwano"
                    break
                if not raw:
                    continue
                total_copied += 1

                # Przestrzenna deduplikacja wieloslotowych itemów (np. broń 2x4, zbroja 2x3)
                if "Stack Size:" not in raw:
                    prev_positions = seen_nonstackable.get(raw) or []
                    if any(abs(cx - px) <= cell_w * 2.6 and abs(cy - py) <= cell_h * 4.2 for px, py in prev_positions):
                        continue
                    prev_positions.append((cx, cy))
                    seen_nonstackable[raw] = prev_positions

                parsed = parse_stash_clipboard(
                    raw,
                    skip_gems=skip_gems,
                    skip_currency=skip_currency,
                    min_waystone_tier=min_waystone_tier,
                )
                slot_tag = f"slot_{t_idx}_{s_idx}"
                if not parsed:
                    if debug_overlay is not None:
                        _ui(lambda x=cx, y=cy, tg=slot_tag: debug_overlay.draw_slot(bbox, x, y, "#E74C3C", tg))
                    continue

                name, qty, _ic = parsed
                wt = extract_waystone_tier(raw) if "waystone" in (_ic + name).lower() else None
                row_i, col_i = slot_row_col(cx, cy, bbox, grid_n=24 if len(pts) > 144 else 12)
                loc_str = f"Zakł. {t_idx + 1}, R{row_i}/K{col_i}"
                info = market.parse_and_price_line(f"{qty}x {name}")
                if info:
                    entry = totals.setdefault(name, {"qty": 0, "div": 0.0})
                    entry["qty"] += qty
                    item_div = float(info["total_div"])
                    entry["div"] += item_div
                    if item_div >= 0.15 or (wt is not None and wt >= 15):
                        valuable_locs.append((item_div, f"[{loc_str}] {name} — {market.format_price(item_div)}"))
                    if debug_overlay is not None:
                        _ui(lambda x=cx, y=cy, tg=slot_tag: debug_overlay.draw_slot(bbox, x, y, "#2ECC71", tg))
                elif use_trade:
                    item_chk = parse_poe2_clipboard(raw)
                    ckey, skip_rsn = stash_trade_cache_key(item_chk) if item_chk else (None, "nie_item")
                    if not ckey:
                        reasons[skip_rsn] = reasons.get(skip_rsn, 0) + 1
                        unpriced.append(name)
                        if debug_overlay is not None:
                            _ui(lambda x=cx, y=cy, tg=slot_tag: debug_overlay.draw_slot(bbox, x, y, "#E74C3C", tg))
                    else:
                        cached = trade_client.get_cached(ckey, max_age_sec=1800.0)
                        if cached is not None:
                            dval = float(cached[0])
                            entry = totals.setdefault(f"{name} [Trade]", {"qty": 0, "div": 0.0})
                            entry["qty"] += qty
                            item_div = dval * qty
                            entry["div"] += item_div
                            if item_div >= 0.15 or (wt is not None and wt >= 15):
                                valuable_locs.append((item_div, f"[{loc_str}] {name} — {market.format_price(item_div)}"))
                            if debug_overlay is not None:
                                _ui(lambda x=cx, y=cy, tg=slot_tag: debug_overlay.draw_slot(bbox, x, y, "#2ECC71", tg))
                        elif not trade_alive:
                            reasons["trade_offline"] = reasons.get("trade_offline", 0) + 1
                            unpriced.append(name)
                            if debug_overlay is not None:
                                _ui(lambda x=cx, y=cy, tg=slot_tag: debug_overlay.draw_slot(bbox, x, y, "#E74C3C", tg))
                        else:
                            if debug_overlay is not None:
                                _ui(lambda x=cx, y=cy, tg=slot_tag: debug_overlay.draw_slot(bbox, x, y, "#F39C12", tg))
                            trade_queue.append({"name": name, "qty": qty, "raw": raw, "tag": slot_tag, "tab": t_idx, "loc": loc_str, "wt": wt})
                else:
                    unpriced.append(name)
                    if debug_overlay is not None:
                        _ui(lambda x=cx, y=cy, tg=slot_tag: debug_overlay.draw_slot(bbox, x, y, "#E74C3C", tg))

                if (s_idx + 1) % 3 == 0 or (s_idx + 1) == len(pts):
                    _emit_progress(f"Zakładka {t_idx + 1}/{tabs_count} • Slot {s_idx + 1}/{len(pts)}")

            if aborted_reason or t_idx + 1 >= tabs_count:
                break
            send_key_tap(0x27, hold_sec=0.018)
            if wait_stop(0.55):
                aborted_reason = "Zamknięto" if closing_event.is_set() else "Przerwano"
                break

        # Faza 2: Wycena kolejki PoE Trade w tle (bez blokowania myszki)
        if trade_queue and trade_alive and not aborted_reason and not is_stopped():
            total_tq = len(trade_queue)
            consecutive_net_errors = 0
            for q_idx, item_q in enumerate(trade_queue):
                if closing_event.is_set():
                    aborted_reason = "Zamknięto"
                    break
                if cancel_event is not None and cancel_event.is_set():
                    aborted_reason = "Przerwano"
                    break
                if u32.GetAsyncKeyState(0x1B) & 0x8000:
                    aborted_reason = "Esc"
                    break
                nm = item_q["name"]
                _emit_progress(f"📡 [{q_idx + 1}/{total_tq}] PoE Trade: {nm}...", force=True)
                dval, pstr, rsn = price_stash_item_on_trade(
                    item_q["raw"], trade_client, stat_db, market, closing_event,
                    trade_alive=True, log_fn=log_fn, cancel_event=cancel_event,
                )
                if rsn == "aborted":
                    aborted_reason = "Zamknięto" if closing_event.is_set() else "Przerwano"
                    break
                if rsn == "429_limit":
                    for rem_q in trade_queue[q_idx:]:
                        reasons["429_limit"] = reasons.get("429_limit", 0) + 1
                        unpriced.append(rem_q["name"])
                        retry_queue.append(rem_q)
                    _emit_progress(f"⚠ PoE Trade: limit 429 przy {nm} (kolejka: {len(retry_queue)})", force=True)
                    break
                if rsn in ("timeout", "exc", "trade_offline"):
                    consecutive_net_errors += 1
                    reasons[rsn] = reasons.get(rsn, 0) + 1
                    unpriced.append(nm)
                    if debug_overlay is not None and item_q.get("tag"):
                        _ui(lambda tg=item_q["tag"]: debug_overlay.update_slot(tg, "#E74C3C"))
                    if consecutive_net_errors >= 3 or not trade_client.is_alive():
                        for rem_q in trade_queue[q_idx + 1:]:
                            reasons["trade_offline"] = reasons.get("trade_offline", 0) + 1
                            unpriced.append(rem_q["name"])
                        aborted_reason = "PoE Trade nie odpowiada — zatrzymano kolejkę"
                        _emit_progress(f"⚠ {aborted_reason}", force=True)
                        break
                    _emit_progress(f"✕ [{q_idx + 1}/{total_tq}] {nm} ({rsn})", force=True)
                    continue

                consecutive_net_errors = 0
                if dval is not None:
                    entry = totals.setdefault(f"{nm} [Trade]", {"qty": 0, "div": 0.0})
                    entry["qty"] += item_q["qty"]
                    item_div = dval * item_q["qty"]
                    entry["div"] += item_div
                    if (item_div >= 0.15 or (item_q.get("wt") is not None and item_q["wt"] >= 15)) and item_q.get("loc"):
                        valuable_locs.append((item_div, f"[{item_q['loc']}] {nm} — {market.format_price(item_div)}"))
                    if debug_overlay is not None and item_q.get("tag"):
                        _ui(lambda tg=item_q["tag"]: debug_overlay.update_slot(tg, "#2ECC71"))
                    _emit_progress(f"✓ [{q_idx + 1}/{total_tq}] {nm} → {pstr}", force=True)
                else:
                    reasons[rsn] = reasons.get(rsn, 0) + 1
                    unpriced.append(nm)
                    if debug_overlay is not None and item_q.get("tag"):
                        _ui(lambda tg=item_q["tag"]: debug_overlay.update_slot(tg, "#E74C3C"))
                    _emit_progress(f"✕ [{q_idx + 1}/{total_tq}] {nm} ({rsn})", force=True)

        will_retry = bool(retry_queue and trade_alive and not aborted_reason and not is_stopped())
        if aborted_reason:
            status_prefix = f"Przerwano ({aborted_reason}) • "
        elif total_detected > 0 and total_copied == 0:
            status_prefix = f"Nie skopiowano itemów (0/{total_detected} slotów — sprawdź obszar Stasha lub uprawnienia Admin) • "
        else:
            status_prefix = ""
        summary, lines = format_stash_report(totals, unpriced, reasons, market, prefix=status_prefix, valuable_locs=valuable_locs)
        on_retry_queue_updated([{"name": q["name"], "qty": q["qty"], "raw": q["raw"]} for q in retry_queue])
        _emit_report(summary, lines, is_final=not will_retry)

        # Faza 3: Ponawianie kolejki 429 z adaptacyjnym odstępem (1s -> 2s -> 4s -> 8s -> 15s -> 30s -> 60s)
        if will_retry:
            backoff_steps = [1.0, 2.0, 4.0, 8.0, 15.0, 30.0, 60.0]
            b_idx = 0
            rem = list(retry_queue)
            total_retry = len(retry_queue)
            done_cnt = 0
            retry_aborted = False

            for item_q in retry_queue:
                if is_stopped() or (u32.GetAsyncKeyState(0x1B) & 0x8000):
                    retry_aborted = True
                    break
                placed = False
                while b_idx < len(backoff_steps):
                    wait_s = int(backoff_steps[b_idx])
                    for left_s in range(wait_s, 0, -1):
                        if is_stopped() or (u32.GetAsyncKeyState(0x1B) & 0x8000):
                            retry_aborted = True
                            break
                        _emit_progress(
                            f"⏳ Czekam {left_s}s • Zrobiono: {done_cnt}/{total_retry} • Czeka: {len(rem)} ({item_q['name']})",
                            force=True,
                        )
                        if wait_stop(1.0):
                            retry_aborted = True
                            break
                    if retry_aborted:
                        break
                    _emit_progress(
                        f"📡 Wysyłam do PoE Trade: {item_q['name']} • Zrobiono: {done_cnt}/{total_retry} • Czeka: {len(rem)}",
                        force=True,
                    )
                    dval, pstr, rsn = price_stash_item_on_trade(
                        item_q["raw"], trade_client, stat_db, market, closing_event,
                        trade_alive=True, sleep_on_ok=0.0, log_fn=log_fn, cancel_event=cancel_event,
                    )
                    if rsn == "aborted":
                        retry_aborted = True
                        break
                    if rsn == "429_limit":
                        b_idx += 1
                        nxt = int(backoff_steps[b_idx]) if b_idx < len(backoff_steps) else 60
                        _emit_progress(
                            f"⚠ Brak odpowiedzi (429) dla {item_q['name']} → zwiększam czekanie do {nxt}s • Zrobiono: {done_cnt}/{total_retry}, czeka: {len(rem)}",
                            force=True,
                        )
                        continue
                    if reasons.get("429_limit", 0) > 0:
                        reasons["429_limit"] -= 1
                        if reasons["429_limit"] == 0:
                            reasons.pop("429_limit", None)
                    done_cnt += 1
                    if dval is not None:
                        entry = totals.setdefault(f"{item_q['name']} [Trade]", {"qty": 0, "div": 0.0})
                        entry["qty"] += item_q["qty"]
                        item_div = dval * item_q["qty"]
                        entry["div"] += item_div
                        if (item_div >= 0.15 or (item_q.get("wt") is not None and item_q["wt"] >= 15)) and item_q.get("loc"):
                            valuable_locs.append((item_div, f"[{item_q['loc']}] {item_q['name']} — {market.format_price(item_div)}"))
                        if item_q["name"] in unpriced:
                            unpriced.remove(item_q["name"])
                        if debug_overlay is not None and item_q.get("tag"):
                            _ui(lambda tg=item_q["tag"]: debug_overlay.update_slot(tg, "#2ECC71"))
                        _emit_progress(
                            f"✓ Odpowiedział: {item_q['name']} → {pstr} • Zrobiono: {done_cnt}/{total_retry} • Czeka: {max(0, len(rem) - 1)}",
                            force=True,
                        )
                    else:
                        reasons[rsn] = reasons.get(rsn, 0) + 1
                        if debug_overlay is not None and item_q.get("tag"):
                            _ui(lambda tg=item_q["tag"]: debug_overlay.update_slot(tg, "#E74C3C"))
                        _emit_progress(
                            f"✕ Odpowiedział ({rsn}): {item_q['name']} • Zrobiono: {done_cnt}/{total_retry} • Czeka: {max(0, len(rem) - 1)}",
                            force=True,
                        )
                    placed = True
                    break

                if retry_aborted:
                    on_retry_queue_updated([{"name": q["name"], "qty": q["qty"], "raw": q["raw"]} for q in rem])
                    s_ab, l_ab = format_stash_report(
                        totals, unpriced, reasons, market,
                        prefix=f"Przerwano ponawianie 429 ({done_cnt}/{total_retry}) • ",
                        valuable_locs=valuable_locs,
                    )
                    _emit_report(s_ab, l_ab, is_final=True)
                    break

                if not placed:
                    on_retry_queue_updated([{"name": q["name"], "qty": q["qty"], "raw": q["raw"]} for q in rem])
                    s_stop, l_stop = format_stash_report(
                        totals, unpriced, reasons, market,
                        prefix=f"⏸ Limit PoE Trade (429) utrzymuje się (zrobiono {done_cnt}/{total_retry}, czeka {len(rem)}) • ",
                        valuable_locs=valuable_locs,
                    )
                    _emit_report(s_stop, l_stop, is_final=True)
                    break

                rem = rem[1:]
                on_retry_queue_updated([{"name": q["name"], "qty": q["qty"], "raw": q["raw"]} for q in rem])
                s2, l2 = format_stash_report(
                    totals, unpriced, reasons, market,
                    prefix=f"Ponawianie 429 (zrobiono {done_cnt}/{total_retry}, czeka {len(rem)}) • " if rem else "",
                    valuable_locs=valuable_locs,
                )
                _emit_report(s2, l2, is_final=(len(rem) == 0))
    except Exception as e:
        if log_fn:
            log_fn(f"[Stash] Błąd skanera: {e}")
        if not final_sent:
            _emit_report(f"Błąd skanera: {e}", [], True)
    finally:
        if debug_overlay is not None:
            _ui(debug_overlay.hide)
        on_cleanup()
        if not final_sent:
            _emit_report("Przerwano skanowanie.", [], True)
