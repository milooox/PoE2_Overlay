"""Warstwa pływających nakładek ekranowych (Toplevel + Win32 click-through) oraz selektora obszaru."""
from __future__ import annotations

import ctypes
import tkinter as tk
from PIL import Image, ImageTk

from map_tracker import MapRunResult
from ui_theme import THEME


# Windows API constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080


def enable_dpi_awareness() -> None:
    if not hasattr(ctypes, "windll"):
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_screen_size() -> tuple[int, int]:
    u32 = ctypes.windll.user32
    return int(u32.GetSystemMetrics(0)), int(u32.GetSystemMetrics(1))


def set_click_through(hwnd: int, enable: bool) -> None:
    if not hwnd or not hasattr(ctypes, "windll"):
        return
    u32 = ctypes.windll.user32
    style = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if enable:
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    else:
        style = (style & ~WS_EX_TRANSPARENT) | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
    u32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


class RegionSelector(tk.Toplevel):
    """Pełnoekranowy selektor prostokąta myszką."""

    def __init__(self, master: tk.Misc, title_text: str, on_done):
        super().__init__(master)
        self.on_done = on_done
        sw, sh = get_screen_size()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.35)
        self.configure(bg="black", cursor="crosshair")
        self.geometry(f"{sw}x{sh}+0+0")

        self.canvas = tk.Canvas(self, bg="black", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_text(
            sw // 2,
            60,
            text=f"{title_text}\n(Przeciągnij myszką prostokąt | ESC = anuluj)",
            fill="#2ecc71",
            font=("Segoe UI", 18, "bold"),
            justify="center",
        )

        self.start_x = 0
        self.start_y = 0
        self.rect_id = None

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.focus_force()

    def _on_press(self, event) -> None:
        self.start_x = event.x_root
        self.start_y = event.y_root
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(
            self.start_x, self.start_y, self.start_x, self.start_y,
            outline="#2ecc71", width=3,
        )

    def _on_drag(self, event) -> None:
        if self.rect_id:
            self.canvas.coords(self.rect_id, self.start_x, self.start_y, event.x_root, event.y_root)

    def _on_release(self, event) -> None:
        x1, x2 = sorted([int(self.start_x), int(event.x_root)])
        y1, y2 = sorted([int(self.start_y), int(event.y_root)])
        self.destroy()
        if x2 - x1 >= 10 and y2 - y1 >= 10:
            self.on_done((x1, y1, x2, y2))


class FrenzyOverlay:
    """Przezroczysta nakładka powiększająca licznik Frenzy Charge."""

    def __init__(self, root: tk.Misc, alpha: float, on_move) -> None:
        self.root = root
        self.on_move = on_move
        self.edit_mode = False
        self._drag_off = (0, 0)
        self.photo = None
        self.visible = False
        self.out_w = 88
        self.out_h = 128

        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", alpha)
        self.window.configure(bg="black")

        self.label = tk.Label(
            self.window, bg="black", fg="#2ecc71", font=("Segoe UI", 10, "bold"),
            bd=0, highlightthickness=2, highlightbackground="#2ecc71",
        )
        self.label.pack(fill="both", expand=True)
        self.label.bind("<ButtonPress-1>", self._drag_start)
        self.label.bind("<B1-Motion>", self._drag_move)

        self.window.update_idletasks()
        self.hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
        set_click_through(self.hwnd, True)
        self.window.withdraw()

    def set_alpha(self, alpha: float) -> None:
        try:
            self.window.attributes("-alpha", alpha)
        except Exception:
            pass

    def update_geometry(self, target_x: int, target_y: int, half_w: int, top: int, bottom: int, zoom: float) -> None:
        out_w = max(40, int(round((half_w * 2) * zoom)))
        out_h = max(40, int(round((bottom - top) * zoom)))
        px = int(target_x) - out_w // 2
        py = int(target_y) - out_h // 2
        self.out_w, self.out_h = out_w, out_h
        self.window.geometry(f"{out_w}x{out_h}+{px}+{py}")

    def _drag_start(self, event) -> None:
        if self.edit_mode:
            self._drag_off = (event.x, event.y)

    def _drag_move(self, event) -> None:
        if not self.edit_mode:
            return
        nx = self.window.winfo_x() + (event.x - self._drag_off[0])
        ny = self.window.winfo_y() + (event.y - self._drag_off[1])
        self.window.geometry(f"{self.out_w}x{self.out_h}+{nx}+{ny}")
        cx = nx + self.out_w // 2
        cy = ny + self.out_h // 2
        self.on_move(cx, cy)

    def set_edit_mode(self, enabled: bool, keep_visible: bool = False) -> None:
        self.edit_mode = enabled
        if enabled:
            self.label.configure(image="", text="PRZECIĄGNIJ\nFRENZY\nTUTAJ")
            self.photo = None
            self.window.deiconify()
            set_click_through(self.hwnd, False)
            self.visible = True
        else:
            self.label.configure(text="")
            set_click_through(self.hwnd, True)
            if not keep_visible:
                self.hide()

    def show_crop(self, crop: Image.Image) -> None:
        resized = crop.resize((self.out_w, self.out_h), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(resized)
        self.label.configure(image=photo, text="")
        self.photo = photo
        if not self.visible:
            self.window.deiconify()
            set_click_through(self.hwnd, True)
            self.visible = True

    def hide(self) -> None:
        try:
            self.window.withdraw()
        except Exception:
            pass
        self.visible = False

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except Exception:
            pass


class ExpeditionOverlay:
    """Przezroczysta nakładka wyników skanera Ekspedycji i Run."""

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.visible = False
        self.hide_after_id = None
        self.watch_id = None

        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.92)
        self.window.configure(bg="#010101")
        self.window.attributes("-transparentcolor", "#010101")

        self.canvas = tk.Canvas(self.window, bg="#010101", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.window.update_idletasks()
        self.hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
        set_click_through(self.hwnd, True)
        self.window.withdraw()

    def cancel_timers(self) -> None:
        if self.watch_id is not None:
            try:
                self.root.after_cancel(self.watch_id)
            except Exception:
                pass
            self.watch_id = None
        if self.hide_after_id is not None:
            try:
                self.root.after_cancel(self.hide_after_id)
            except Exception:
                pass
            self.hide_after_id = None

    def hide(self) -> None:
        self.visible = False
        self.cancel_timers()
        try:
            self.window.withdraw()
        except Exception:
            pass

    def show_loader(self, bbox: tuple[int, int, int, int]) -> None:
        x1, y1, _x2, _y2 = bbox
        self.window.geometry(f"156x30+{x1 + 10}+{y1 + 8}")
        try:
            self.window.attributes("-alpha", 0.90)
        except Exception:
            pass
        self.canvas.delete("all")
        self.canvas.create_rectangle(1, 1, 154, 28, fill=THEME["BG_ROOT"], outline="#2B3245")
        self.canvas.create_rectangle(1, 1, 5, 28, fill=THEME["TIER_S"], outline=THEME["TIER_S"])
        self.canvas.create_text(13, 14, text="⏳ Skanowanie...", fill=THEME["TIER_S"], anchor="w", font=("Segoe UI Semibold", 9))
        self.window.deiconify()
        set_click_through(self.hwnd, True)
        self.visible = True

    def render_results(
        self,
        bbox: tuple[int, int, int, int],
        priced: list[dict],
        rune_boxes: list[dict],
        rune_tiers: dict,
        auto_hide_sec: int | None = None,
        watch_fn=None,
    ) -> None:
        self.cancel_timers()
        x1, y1, x2, y2 = bbox
        w, h = x2 - x1, y2 - y1
        self.window.geometry(f"{w}x{h}+{x1}+{y1}")
        try:
            self.window.attributes("-alpha", 0.90)
        except Exception:
            pass
        self.canvas.delete("all")

        for idx, item in enumerate(priced):
            rx1, ry1, rx2, ry2 = item["rect"]
            is_best = idx == 0
            bar_col = THEME["TIER_S"] if is_best else THEME["TIER_A"]
            tag = f"★ {item['price_str']}" if is_best else item["price_str"]
            self.canvas.create_rectangle(rx1 - 3, ry1 - 2, rx2 + 3, ry2 + 2, outline=bar_col, width=2 if is_best else 1)
            tx = max(4, rx1)
            ty = max(12, ry1 - 13)
            pill_w = max(56, len(tag) * 7 + 16)
            self.canvas.create_rectangle(tx, ty - 9, tx + pill_w, ty + 9, fill=THEME["BG_ROOT"], outline="#2B3245")
            self.canvas.create_rectangle(tx, ty - 9, tx + 4, ty + 9, fill=bar_col, outline=bar_col)
            self.canvas.create_text(
                tx + 9, ty, text=tag,
                fill=THEME["TEXT_MAIN"] if not is_best else THEME["TIER_S"],
                anchor="w", font=("Segoe UI Semibold", 9),
            )

        for rb in rune_boxes:
            bx1, by1, bx2, by2 = rb["rect"]
            if rb["name"]:
                tier_info = rune_tiers.get(rb["name"].lower(), ("RUNA", THEME["TIER_A"], ""))
                color = tier_info[1]
                rtag = f"{rb['name']}"
                pill_w = max(40, len(rtag) * 6 + 14)
                self.canvas.create_rectangle(bx1, by1, bx2, by2, outline=color, width=2)
                self.canvas.create_rectangle(bx1, by2 + 1, bx1 + pill_w, by2 + 16, fill=THEME["BG_ROOT"], outline="#2B3245")
                self.canvas.create_rectangle(bx1, by2 + 1, bx1 + 4, by2 + 16, fill=color, outline=color)
                self.canvas.create_text(bx1 + 8, by2 + 8, text=rtag, fill=THEME["TEXT_MAIN"], anchor="w", font=("Segoe UI Semibold", 7))
            else:
                self.canvas.create_rectangle(bx1, by1, bx2, by2, outline="#e67e22", width=1)
                self.canvas.create_rectangle(bx1, by1, bx1 + 13, by1 + 13, fill=THEME["BG_ROOT"], outline="#e67e22")
                self.canvas.create_text(bx1 + 6, by1 + 6, text="?", fill="#e67e22", anchor="center", font=("Segoe UI Semibold", 7))

        self.window.deiconify()
        set_click_through(self.hwnd, True)
        self.visible = True
        if watch_fn is not None:
            self.watch_id = self.root.after(500, watch_fn)
        if auto_hide_sec is not None and auto_hide_sec > 0:
            self.hide_after_id = self.root.after(int(auto_hide_sec) * 1000, self.hide)

    def schedule_watch(self, watch_fn, delay_ms: int = 450) -> None:
        if self.visible:
            self.watch_id = self.root.after(delay_ms, watch_fn)

    def destroy(self) -> None:
        self.cancel_timers()
        try:
            self.window.destroy()
        except Exception:
            pass


class StashDebugOverlay:
    """Przezroczysta siatka podglądu slotów skanera Stasha (wyłącznie w pamięci RAM)."""

    def __init__(self, root: tk.Misc) -> None:
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.90)
        self.window.configure(bg="#010101")
        self.window.attributes("-transparentcolor", "#010101")
        self.canvas = tk.Canvas(self.window, bg="#010101", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.window.update_idletasks()
        self.hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
        set_click_through(self.hwnd, True)
        self.window.withdraw()

    def show(self, bbox: tuple[int, int, int, int]) -> None:
        x1, y1, x2, y2 = bbox
        self.window.geometry(f"{x2 - x1}x{y2 - y1}+{x1}+{y1}")
        self.canvas.delete("all")
        self.window.deiconify()
        set_click_through(self.hwnd, True)

    def hide(self) -> None:
        try:
            self.window.withdraw()
        except Exception:
            pass

    def draw_slot(self, bbox: tuple[int, int, int, int], cx: int, cy: int, color: str, tag: str = "") -> int | None:
        x1, y1, _x2, _y2 = bbox
        lx, ly = cx - x1, cy - y1
        r = 13
        return self.canvas.create_rectangle(
            lx - r, ly - r, lx + r, ly + r,
            outline=color, width=2, tags=tag or (),
        )

    def update_slot(self, tag: str, color: str) -> None:
        if tag:
            try:
                self.canvas.itemconfig(tag, outline=color)
            except Exception:
                pass

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except Exception:
            pass


class MapToastOverlay:
    """Pływające powiadomienie (toast) podsumowujące ukończoną mapę w prawym górnym rogu ekranu."""

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self._after_id = None
        self.visible: bool = False

        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.90)
        self.window.configure(bg=THEME["BORDER_SUBTLE"])

        inner = tk.Frame(self.window, bg=THEME["BG_ROOT"], padx=14, pady=10)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self._lbl_title = tk.Label(
            inner, text="", font=("Segoe UI", 11, "bold"), fg=THEME["ACCENT_GOLD"], bg=THEME["BG_ROOT"], anchor="w",
        )
        self._lbl_title.pack(fill="x")
        self._lbl_time = tk.Label(
            inner, text="", font=("Segoe UI Semibold", 10), fg=THEME["TEXT_MAIN"], bg=THEME["BG_ROOT"], anchor="w",
        )
        self._lbl_time.pack(fill="x", pady=(3, 0))
        self._lbl_xp = tk.Label(
            inner, text="", font=("Segoe UI Semibold", 10), fg=THEME["TIER_A"], bg=THEME["BG_ROOT"], anchor="w",
        )
        self._lbl_xp.pack(fill="x", pady=(2, 0))

        self.window.update_idletasks()
        self.hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
        set_click_through(self.hwnd, True)
        self.window.withdraw()

    def cancel_timers(self) -> None:
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def hide(self) -> None:
        self.visible = False
        self.cancel_timers()
        try:
            self.window.withdraw()
        except Exception:
            pass

    def show(self, res: MapRunResult, screen_w: int, duration_ms: int = 7000) -> None:
        self.cancel_timers()
        self._lbl_title.configure(text=f"🗺️ {res.area}")
        resumed_sfx = " (wznowiono)" if getattr(res, "resumed", False) else ""
        self._lbl_time.configure(text=f"⏱ Czas na mapie: {res.duration_str}{resumed_sfx}")
        if res.xp_gained is not None:
            xp_col = THEME["BTN_DANGER_HOVER"] if res.xp_gained < 0 else THEME["TIER_A"]
            self._lbl_xp.configure(text=f"✨ Zdobyty EXP: {res.xp_str}", fg=xp_col)
            self._lbl_xp.pack(fill="x", pady=(2, 0))
        else:
            self._lbl_xp.pack_forget()
        self.window.update_idletasks()
        w = max(250, self.window.winfo_reqwidth())
        h = self.window.winfo_reqheight()
        x = max(10, int(screen_w) - w - 24)
        self.window.geometry(f"{w}x{h}+{x}+24")
        self.window.deiconify()
        set_click_through(self.hwnd, True)
        self.visible = True
        self._after_id = self.root.after(duration_ms, self.hide)

    def destroy(self) -> None:
        self.visible = False
        self.cancel_timers()
        try:
            self.window.destroy()
        except Exception:
            pass


class MapLiveTimerOverlay:
    """Kompaktowy, click-through licznik czasu bieżącej mapy w prawym górnym rogu ekranu."""

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.visible: bool = False
        self._last_text: str = ""
        self._last_accent: str = ""
        self._last_pos: tuple[int, int] = (-1, -1)

        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.88)
        self.window.configure(bg=THEME["BORDER_SUBTLE"])

        outer = tk.Frame(self.window, bg=THEME["BG_ROOT"])
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        self._accent = tk.Frame(outer, bg=THEME["TIER_A"], width=4)
        self._accent.pack(side="left", fill="y")
        self._lbl = tk.Label(
            outer, text="", font=("Consolas", 11, "bold"),
            fg=THEME["TEXT_MAIN"], bg=THEME["BG_ROOT"], padx=10, pady=5, anchor="w",
        )
        self._lbl.pack(side="left", fill="both", expand=True)

        self.window.update_idletasks()
        self.hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
        set_click_through(self.hwnd, True)
        self.window.withdraw()

    def update_live(self, state: str, area: str, elapsed_sec: float, screen_w: int, y_offset: int = 18) -> None:
        from map_tracker import format_duration
        if state == "active":
            txt = f"🗺️ {area[:22]}   ⏱ {format_duration(elapsed_sec)}"
            accent = THEME["TIER_A"]
            fg = THEME["TEXT_MAIN"]
        elif state == "paused":
            txt = f"⏸ {area[:18]}  {format_duration(elapsed_sec)} (HO)"
            accent = THEME["TIER_S"]
            fg = THEME["TIER_S"]
        else:
            self.hide()
            return

        if txt != self._last_text or accent != self._last_accent:
            self._lbl.configure(text=txt, fg=fg)
            self._accent.configure(bg=accent)
            self._last_text = txt
            self._last_accent = accent
            self.window.update_idletasks()

        w = max(210, self.window.winfo_reqwidth())
        h = max(30, self.window.winfo_reqheight())
        x = max(10, int(screen_w) - w - 18)
        y = max(8, int(y_offset))
        if (x, y) != self._last_pos or not self.visible:
            self.window.geometry(f"{w}x{h}+{x}+{y}")
            self._last_pos = (x, y)
        if not self.visible:
            self.window.deiconify()
            set_click_through(self.hwnd, True)
            self.visible = True

    def hide(self) -> None:
        if not self.visible:
            return
        self.visible = False
        try:
            self.window.withdraw()
        except Exception:
            pass

    def destroy(self) -> None:
        self.visible = False
        try:
            self.window.destroy()
        except Exception:
            pass


class CampaignOverlay:
    """ Kompaktowa nakładka aktywnego kroku kampanii (przeciągana myszką)."""

    def __init__(self, root: tk.Misc, x: int, y: int, on_prev, on_next, on_close, on_drag_saved) -> None:
        self._drag_origin = (0, 0)
        self._on_drag_saved = on_drag_saved

        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.85)
        self.window.configure(bg=THEME["BG_ROOT"], highlightbackground="#2B3245", highlightthickness=1)
        self.window.geometry(f"370x135+{int(x)}+{int(y)}")

        top = tk.Frame(self.window, bg=THEME["BG_ROOT"])
        top.pack(fill="x", padx=6, pady=(4, 2))
        self.lbl_title = tk.Label(
            top, text="Akt 1 • Clearfell", bg=THEME["BG_ROOT"], fg=THEME["ACCENT_GOLD"],
            font=("Segoe UI Semibold", 10), anchor="w", padx=4, pady=2,
        )
        self.lbl_title.pack(side="left", fill="x", expand=True)

        tk.Button(top, text="◀", bg=THEME["BG_ROOT"], fg=THEME["TEXT_MUTED"], bd=0, padx=5, command=on_prev).pack(side="left")
        tk.Button(top, text="▶", bg=THEME["BG_ROOT"], fg=THEME["TEXT_MUTED"], bd=0, padx=5, command=on_next).pack(side="left")
        tk.Button(top, text="✕", bg=THEME["BG_ROOT"], fg=THEME["BTN_DANGER"], bd=0, padx=5, command=on_close).pack(side="left")

        self.list_frame = tk.Frame(self.window, bg=THEME["BG_ROOT"])
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=(2, 6))

        for w in (top, self.lbl_title):
            w.bind("<Button-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<ButtonRelease-1>", self._end_drag)

    def _start_drag(self, ev) -> None:
        self._drag_origin = (ev.x, ev.y)

    def _on_drag(self, ev) -> None:
        nx = self.window.winfo_x() + (ev.x - self._drag_origin[0])
        ny = self.window.winfo_y() + (ev.y - self._drag_origin[1])
        self.window.geometry(f"+{nx}+{ny}")
        self._on_drag_saved(nx, ny, persist=False)

    def _end_drag(self, _ev) -> None:
        self._on_drag_saved(self.window.winfo_x(), self.window.winfo_y(), persist=True)

    def refresh(self, act_lbl: str, step_idx: int, total: int, step: dict, subs: list[str], is_done_fn, on_toggle) -> None:
        self.lbl_title.configure(text=f"{act_lbl} • {step['area']} ({step_idx + 1}/{total})")
        for w in self.list_frame.winfo_children():
            w.destroy()
        pending = [(i, s) for i, s in enumerate(subs) if not is_done_fn(step, i)]
        to_show = pending[:3]
        if not to_show and subs:
            to_show = [(len(subs) - 1, subs[-1])]
        for idx, sub in to_show:
            done = is_done_fn(step, idx)
            prefix = "✓" if done else "•"
            col = "#5C6475" if done else THEME["TEXT_MAIN"]
            lbl = tk.Label(
                self.list_frame, text=f"{prefix} {sub}", bg=THEME["BG_ROOT"], fg=col,
                font=("Segoe UI Semibold", 10), anchor="w", justify="left", wraplength=346,
            )
            lbl.pack(fill="x", anchor="w", pady=1)
            lbl.bind("<Button-1>", lambda _e, s=step, i=idx: on_toggle(s, i))
        if step.get("rewards"):
            tk.Label(
                self.list_frame, text=f"★ {step['rewards']}", bg=THEME["BG_INNER"], fg=THEME["TIER_A"],
                font=("Segoe UI Semibold", 9), anchor="w", padx=6, pady=2,
            ).pack(anchor="w", pady=(4, 0))

    def show(self) -> None:
        self.window.deiconify()

    def hide(self) -> None:
        try:
            self.window.withdraw()
        except Exception:
            pass

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except Exception:
            pass
