import ctypes
from ctypes import wintypes
import os
import threading
import time


VK_MBUTTON = 0x04
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ACCESS_DENIED = 5
CF_UNICODETEXT = 13

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

_BROWSER_EXES = frozenset({
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "opera.exe",
    "brave.exe",
    "vivaldi.exe",
})


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def is_poe2_process_or_title(exe_name: str, title: str) -> bool:
    exe_l = (exe_name or "").lower()
    title_l = (title or "").lower()
    if "pathofexile" in exe_l:
        return True
    if exe_l in _BROWSER_EXES:
        return False
    if "path of exile" in title_l:
        return True
    return False


def _inspect_window_process(hwnd: int) -> tuple[str, str, str]:
    """Zwraca (exe_basename, full_exe_path, window_title) w trybie wyłącznie do odczytu metadanych okna."""
    if not hwnd or os.name != "nt":
        return "", "", ""
    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    buf = ctypes.create_unicode_buffer(256)
    u32.GetWindowTextW(hwnd, buf, 256)
    title = buf.value or ""

    pid = wintypes.DWORD(0)
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    full_path = ""
    exe_name = ""
    if pid.value:
        hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if hproc:
            try:
                pbuf = ctypes.create_unicode_buffer(512)
                psize = wintypes.DWORD(512)
                if k32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(psize)):
                    full_path = pbuf.value or ""
                    exe_name = os.path.basename(full_path)
            finally:
                k32.CloseHandle(hproc)
    return exe_name, full_path, title


def is_poe2_foreground() -> bool:
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return False
        exe_name, _full_path, title = _inspect_window_process(hwnd)
        return is_poe2_process_or_title(exe_name, title)
    except Exception:
        return False


def is_poe2_elevated_uipi_block() -> bool:
    """Wykrywa sytuację, gdy PoE 2 działa jako Administrator (UIPI blokuje SendInput ze zwykłego procesu)."""
    if os.name != "nt":
        return False
    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return False
        exe_name, _full_path, title = _inspect_window_process(hwnd)
        if not is_poe2_process_or_title(exe_name, title):
            return False
        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return False
        hproc = k32.OpenProcess(PROCESS_QUERY_INFORMATION, False, pid.value)
        if hproc:
            k32.CloseHandle(hproc)
            return False
        return int(k32.GetLastError()) == ERROR_ACCESS_DENIED
    except Exception:
        return False


def get_running_poe2_exe_path() -> str | None:
    """Wykrywa pełną ścieżkę pliku wykonywalnego uruchomionego PoE 2 (np. do lokalizacji logs/Client.txt)."""
    if os.name != "nt":
        return None
    try:
        u32 = ctypes.windll.user32
        found_path: list[str] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd, _lp):
            if not u32.IsWindowVisible(hwnd):
                return True
            exe_name, full_path, title = _inspect_window_process(hwnd)
            if full_path and is_poe2_process_or_title(exe_name, title):
                found_path.append(full_path)
                return False
            return True

        u32.EnumWindows(_enum_cb, 0)
        return found_path[0] if found_path else None
    except Exception:
        return None


def focus_poe2_window() -> bool:
    """Przełącza fokus na okno Path of Exile 2 (priorytet nazwy exe, AttachThreadInput)."""
    if os.name != "nt":
        return False
    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        exe_matches: list[int] = []
        title_matches: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd, _lp):
            if not u32.IsWindowVisible(hwnd):
                return True
            exe_name, _full_path, title = _inspect_window_process(hwnd)
            if "pathofexile" in (exe_name or "").lower():
                exe_matches.append(hwnd)
                return False
            if is_poe2_process_or_title(exe_name, title):
                title_matches.append(hwnd)
            return True

        u32.EnumWindows(_enum_cb, 0)
        targets = exe_matches or title_matches
        if not targets:
            return False
        hwnd = targets[0]
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, 9)  # SW_RESTORE

        fg_hwnd = u32.GetForegroundWindow()
        cur_tid = int(k32.GetCurrentThreadId())
        fg_tid = int(u32.GetWindowThreadProcessId(fg_hwnd, None)) if fg_hwnd else 0
        attached = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached = bool(u32.AttachThreadInput(fg_tid, cur_tid, True))
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                u32.AttachThreadInput(fg_tid, cur_tid, False)
        return True
    except Exception:
        return False


def send_mouse_click(button: str = "left") -> None:
    u32 = ctypes.windll.user32
    if button == "right":
        down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    else:
        down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
    arr = (INPUT * 2)()
    arr[0].type = INPUT_MOUSE
    arr[0].union.mi = MOUSEINPUT(0, 0, 0, down, 0, 0)
    arr[1].type = INPUT_MOUSE
    arr[1].union.mi = MOUSEINPUT(0, 0, 0, up, 0, 0)
    u32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(INPUT))


def send_mouse_click_at(
    cx: int,
    cy: int,
    pre_delay: float = 0.022,
    hold_sec: float = 0.015,
    wait_fn=None,
) -> bool:
    """Przesuwa kursor i wysyła kliknięcie LPM przez SendInput z realistycznym czasem przytrzymania."""
    if os.name != "nt":
        return False
    u32 = ctypes.windll.user32
    _wait = wait_fn or (lambda s: (time.sleep(s), False)[1])
    u32.SetCursorPos(int(cx), int(cy))
    if pre_delay > 0 and _wait(pre_delay):
        return False

    down_sent = False
    try:
        arr_down = (INPUT * 1)()
        arr_down[0].type = INPUT_MOUSE
        arr_down[0].union.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, 0)
        if u32.SendInput(1, ctypes.byref(arr_down), ctypes.sizeof(INPUT)) != 1:
            return False
        down_sent = True
        if hold_sec > 0:
            time.sleep(hold_sec)
        return True
    finally:
        if down_sent:
            arr_up = (INPUT * 1)()
            arr_up[0].type = INPUT_MOUSE
            arr_up[0].union.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, 0)
            u32.SendInput(1, ctypes.byref(arr_up), ctypes.sizeof(INPUT))


def send_key_input(vk: int, key_up: bool = False) -> bool:
    """Wysyła zdarzenie klawiatury przez SendInput z kodem skanowania (bezpieczne dla gier DirectX/Vulkan)."""
    if os.name != "nt":
        return False
    u32 = ctypes.windll.user32
    scan = int(u32.MapVirtualKeyW(int(vk), 0))
    flags = KEYEVENTF_KEYUP if key_up else 0
    if scan:
        flags |= KEYEVENTF_SCANCODE
    arr = (INPUT * 1)()
    arr[0].type = INPUT_KEYBOARD
    arr[0].union.ki = KEYBDINPUT(int(vk), scan, flags, 0, 0)
    return u32.SendInput(1, ctypes.byref(arr), ctypes.sizeof(INPUT)) == 1


def send_key_tap(vk: int, hold_sec: float = 0.014) -> bool:
    """Wciska i zwalnia pojedynczy klawisz z gwarantowanym KEYUP."""
    ok = False
    try:
        ok = send_key_input(vk, key_up=False)
        if hold_sec > 0:
            time.sleep(hold_sec)
        return ok
    finally:
        send_key_input(vk, key_up=True)


def send_key_combo(vk_mod: int, vk_key: int, hold_sec: float = 0.014) -> bool:
    """Wysyła kombinację (np. Ctrl+C) przez SendInput, najpierw zwalniając kolidujące Alt/Shift."""
    if os.name != "nt":
        return False
    u32 = ctypes.windll.user32
    for vk_rel in (0x12, 0xA4, 0xA5, 0x10, 0xA0, 0xA1):
        if vk_rel != vk_mod and (u32.GetAsyncKeyState(vk_rel) & 0x8000):
            send_key_input(vk_rel, key_up=True)
    ok = False
    try:
        send_key_input(vk_mod, key_up=False)
        time.sleep(0.008)
        ok = send_key_tap(vk_key, hold_sec=hold_sec)
        return ok
    finally:
        send_key_input(vk_mod, key_up=True)


def wait_for_keys_released(vks: list[int], stop_fn=None, max_wait: float = 0.35) -> None:
    """Czeka krótką chwilę, aż użytkownik puści klawisze wyzwalające (np. F6/F7)."""
    if os.name != "nt" or not vks:
        return
    u32 = ctypes.windll.user32
    deadline = time.monotonic() + max(0.0, float(max_wait))
    while time.monotonic() < deadline:
        if stop_fn is not None and stop_fn():
            return
        if not any(u32.GetAsyncKeyState(int(vk)) & 0x8000 for vk in vks if vk):
            return
        time.sleep(0.010)


def get_clipboard_seq() -> int:
    """Zwraca licznik zmian schowka Win32 (wątkowo bezpieczny, bez dostępu do Tk)."""
    if os.name != "nt":
        return 0
    try:
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())
    except Exception:
        return 0


def read_win32_clipboard_text(retries: int = 6, retry_delay: float = 0.008) -> str:
    """Bezpośredni, wątkowo bezpieczny odczyt tekstu Unicode ze schowka Win32 (bez blokowania głównego wątku Tk)."""
    if os.name != "nt":
        return ""
    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.OpenClipboard.restype = wintypes.BOOL
    u32.GetClipboardData.argtypes = [wintypes.UINT]
    u32.GetClipboardData.restype = ctypes.c_void_p
    u32.CloseClipboard.argtypes = []
    u32.CloseClipboard.restype = wintypes.BOOL
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    k32.GlobalUnlock.restype = wintypes.BOOL

    for attempt in range(max(1, int(retries))):
        if not u32.OpenClipboard(None):
            if attempt + 1 < retries:
                time.sleep(retry_delay)
            continue
        try:
            handle = u32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = k32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr) or ""
            finally:
                k32.GlobalUnlock(handle)
        except Exception:
            return ""
        finally:
            u32.CloseClipboard()
    return ""


class MouseScrollClicker:
    """
    Obsługa makra myszy aktywnego wyłącznie w oknie Path of Exile 2:
    - hold_mmb_click: przytrzymanie kółka (MMB) -> szybkie klikanie (LPM / PPM / naprzemiennie)
    """

    def __init__(self) -> None:
        self.hold_mmb_enabled = False
        self.button_mode = "left"  # "left", "right", "both"
        self.interval_ms = 45
        self._running = False
        self._worker_thread: threading.Thread | None = None
        self._alt_toggle = False

    def configure(self, hold_mmb_enabled: bool, button_mode: str = "left", interval_ms: int = 45) -> None:
        self.hold_mmb_enabled = bool(hold_mmb_enabled)
        self.button_mode = button_mode if button_mode in ("left", "right", "both") else "left"
        self.interval_ms = max(20, min(250, int(interval_ms)))
        if self.hold_mmb_enabled and not self._running:
            self.start()
        elif not self.hold_mmb_enabled and self._running:
            self.stop()

    def _next_button(self) -> str:
        if self.button_mode == "right":
            return "right"
        if self.button_mode == "both":
            self._alt_toggle = not self._alt_toggle
            return "left" if self._alt_toggle else "right"
        return "left"

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()

    def stop(self) -> None:
        self._running = False

    def _worker_loop(self) -> None:
        u32 = ctypes.windll.user32
        last_hold_ts = 0.0
        while self._running:
            did_work = False
            if self.hold_mmb_enabled and (u32.GetAsyncKeyState(VK_MBUTTON) & 0x8000):
                now = time.perf_counter()
                if (now - last_hold_ts) * 1000.0 >= self.interval_ms:
                    if is_poe2_foreground():
                        if self.button_mode == "both":
                            send_mouse_click(self._next_button())
                        else:
                            send_mouse_click(self.button_mode)
                        last_hold_ts = now
                        did_work = True
            if not did_work:
                time.sleep(0.012)
