import ctypes
from ctypes import wintypes
import os
import threading
import time


VK_MBUTTON = 0x04
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def is_poe2_process_or_title(exe_name: str, title: str) -> bool:
    exe_l = (exe_name or "").lower()
    title_l = (title or "").lower()
    if "pathofexile" in exe_l:
        return True
    if "path of exile" in title_l:
        return True
    return False


def is_poe2_foreground() -> bool:
    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return False

        buf = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(hwnd, buf, 256)
        title = buf.value or ""

        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe_name = ""
        if pid.value:
            hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if hproc:
                try:
                    pbuf = ctypes.create_unicode_buffer(512)
                    psize = wintypes.DWORD(512)
                    if k32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(psize)):
                        exe_name = os.path.basename(pbuf.value)
                finally:
                    k32.CloseHandle(hproc)
        return is_poe2_process_or_title(exe_name, title)
    except Exception:
        return False


def focus_poe2_window() -> bool:
    """Przełącza fokus na okno Path of Exile 2 (jeśli jest otwarte)."""
    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        found = [0]

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd, _lp):
            if not u32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(hwnd, buf, 256)
            title = buf.value or ""
            pid = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe_name = ""
            if pid.value:
                hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
                if hproc:
                    try:
                        pbuf = ctypes.create_unicode_buffer(512)
                        psize = wintypes.DWORD(512)
                        if k32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(psize)):
                            exe_name = os.path.basename(pbuf.value)
                    finally:
                        k32.CloseHandle(hproc)
            if is_poe2_process_or_title(exe_name, title):
                found[0] = hwnd
                return False
            return True

        u32.EnumWindows(_enum_cb, 0)
        if not found[0]:
            return False
        hwnd = found[0]
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, 9)  # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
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
