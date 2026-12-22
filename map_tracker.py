from dataclasses import dataclass
import threading
import time


HUB_AREA_EXACT = frozenset({
    "clearfell encampment",
    "the ardura caravan",
    "the ziggurat encampment",
    "ziggurat encampment",
    "the ziggurat refuge",
    "the hideaway",
    "all that remains",
    "kingsmarch",
    "the refuge",
    "monastery of the keepers",
    "vaal ruins",
    "sanctuary",
})


def is_hub_area(area: str) -> bool:
    """Zwraca True, jeśli strefa jest miastem lub kryjówką (Hideout)."""
    low = (area or "").strip().lower()
    if not low:
        return False
    if "hideout" in low:
        return True
    return low in HUB_AREA_EXACT


def format_duration(seconds: float) -> str:
    """Formatuje czas trwania jako MM:SS (lub H:MM:SS powyżej godziny)."""
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def format_xp_compact(xp: int) -> str:
    """Formatuje nieujemną liczbę XP czytelnie (np. 1.42M, 420.0k, 850)."""
    val = abs(int(xp))
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}k"
    return f"{val:,}".replace(",", " ")


def extract_char_xp_map(characters: list[dict] | None) -> dict[str, tuple[int, int, str]]:
    """Zamienia listę postaci z /characters na słownik {name_lower: (xp, level, display_name)}."""
    out: dict[str, tuple[int, int, str]] = {}
    for ch in characters or []:
        if not isinstance(ch, dict):
            continue
        raw_name = str(ch.get("name") or "").strip()
        xp = ch.get("experience")
        if not raw_name or xp is None:
            continue
        try:
            out[raw_name.lower()] = (int(xp), int(ch.get("level") or 0), raw_name)
        except (TypeError, ValueError):
            continue
    return out


def resolve_xp_from_snapshots(
    finished: dict,
    end_characters: list[dict] | None,
    preferred_char: str = "",
) -> tuple[int | None, int | None, int | None, str]:
    """
    Dopasowuje początkowy i końcowy EXP postaci.
    Jeśli wybrana postać nie zmieniła XP, a inna postać na koncie zdobyła/straciła XP (gracz gra altem),
    automatycznie wybiera aktywną postać.
    Zwraca (start_xp, end_xp, end_level, resolved_char_name).
    """
    end_map = extract_char_xp_map(end_characters)
    if not end_map:
        return finished.get("start_xp"), None, None, preferred_char

    start_snap: dict[str, tuple[int, int, str]] = finished.get("start_snapshot") or {}
    pref_key = (preferred_char or "").strip().lower()

    # 1. Jeśli preferowana postać zmieniła XP — używamy jej bezpośrednio
    if pref_key and pref_key in end_map:
        end_xp, end_lvl, disp = end_map[pref_key]
        s_xp = start_snap[pref_key][0] if pref_key in start_snap else finished.get("start_xp")
        if s_xp is not None and end_xp != int(s_xp):
            return int(s_xp), end_xp, end_lvl, disp

    # 2. Sprawdź, czy jakakolwiek postać ze snapshotu startowego zmieniła XP (np. przelogowanie na alta)
    best_delta = 0
    best_match: tuple[int, int, int, str] | None = None
    for k, (end_xp, end_lvl, disp) in end_map.items():
        if k in start_snap:
            s_xp = start_snap[k][0]
            delta = abs(end_xp - s_xp)
            if delta > best_delta:
                best_delta = delta
                best_match = (s_xp, end_xp, end_lvl, disp)
    if best_match is not None:
        return best_match

    # 3. Fallback na preferowaną postać (nawet jeśli delta == 0, np. max level lub przed aktualizacją serwera)
    if pref_key and pref_key in end_map:
        end_xp, end_lvl, disp = end_map[pref_key]
        s_xp = start_snap[pref_key][0] if pref_key in start_snap else finished.get("start_xp")
        return (int(s_xp) if s_xp is not None else None), end_xp, end_lvl, disp

    return finished.get("start_xp"), None, None, preferred_char


@dataclass
class MapRunResult:
    area: str
    duration_sec: float
    xp_gained: int | None = None
    xp_per_hour: int | None = None
    level: int | None = None
    run_id: int = 0
    resumed: bool = False
    character: str = ""

    @property
    def duration_str(self) -> str:
        return format_duration(self.duration_sec)

    @property
    def xp_str(self) -> str:
        if self.xp_gained is None:
            return "brak danych XP"
        if self.xp_gained < 0:
            return f"-{format_xp_compact(abs(self.xp_gained))} XP (zgon)"
        base = f"+{format_xp_compact(self.xp_gained)} XP"
        if self.xp_per_hour is not None and self.xp_per_hour > 0:
            return f"{base} ({format_xp_compact(self.xp_per_hour)}/h)"
        return base


class MapTracker:
    """
    Śledzi czas spędzony na mapie oraz zyskany EXP między wejściem a powrotem do Hideoutu.
    Obsługuje szybki wypad do Hideoutu na trade i powrót na tę samą mapę (w oknie resume_window_sec)
    bez naliczania czasu spędzonego w Hideoucie i bez utraty początkowego snapshotu XP.
    """

    def __init__(self, min_duration_sec: float = 10.0, resume_window_sec: float = 90.0) -> None:
        self._lock = threading.Lock()
        self.min_duration_sec = float(min_duration_sec)
        self.resume_window_sec = max(0.0, float(resume_window_sec))
        self._run_seq: int = 0
        self.active_run_id: int = 0
        self.active_map: str | None = None
        self.sub_area: str | None = None
        self.visited_areas: set[str] = set()
        self._last_event_ts: float | None = None
        self.map_start_ts: float | None = None
        self.accumulated_sec: float = 0.0
        self.resumed_count: int = 0
        self.start_xp: int | None = None
        self.start_level: int | None = None
        self.start_snapshot: dict[str, tuple[int, int, str]] = {}
        self._resumable: dict | None = None
        self.history: list[MapRunResult] = []

    def on_area_entered(self, area: str, now: float | None = None) -> tuple[str | None, dict | None]:
        """
        Przetwarza zmianę strefy z Client.txt.
        Zwraca (started_map_name, finished_map_dict).
        Gdy mapa jest wznawiana po szybkim powrocie z Hideoutu i ma już snapshot XP, started_map_name jest None.
        """
        clean = (area or "").strip()
        if not clean:
            return None, None
        ts = time.time() if now is None else float(now)

        with self._lock:
            if is_hub_area(clean):
                finished = self._pause_or_finish_locked(ts, save_resumable=True)
                return None, finished

            if self.active_map is not None:
                # Stara porzucona sesja (> 2h bez przejścia) -> rozpocznij nową mapę
                if self._last_event_ts is not None and (ts - self._last_event_ts) > 7200.0:
                    self._clear_active_locked()
                else:
                    self._last_event_ts = ts
                    if clean == self.active_map:
                        self.sub_area = None
                    else:
                        # Zejście do podziemi / bocznej areny bossa w ramach tej samej mapy
                        self.sub_area = clean
                        self.visited_areas.add(clean)
                    return None, None

            # Sprawdź, czy gracz wraca z Hideoutu na tę samą mapę (lub do jej podziemi po trade / zrzucie)
            if (
                self.active_map is None
                and self._resumable is not None
                and self.resume_window_sec > 0.0
                and (
                    self._resumable["area"] == clean
                    or clean in self._resumable.get("visited_areas", ())
                )
                and (ts - self._resumable["paused_ts"]) <= self.resume_window_sec
            ):
                snap = self._resumable
                self._resumable = None
                self.active_run_id = int(snap["run_id"])
                self.active_map = str(snap["area"])
                self.visited_areas = set(snap.get("visited_areas") or {self.active_map})
                self.sub_area = None if clean == self.active_map else clean
                self._last_event_ts = ts
                self.map_start_ts = ts
                self.accumulated_sec = float(snap["accumulated_sec"])
                self.resumed_count = int(snap["resumed_count"]) + 1
                self.start_xp = snap["start_xp"]
                self.start_level = snap["start_level"]
                self.start_snapshot = dict(snap["start_snapshot"])
                need_xp_fetch = self.start_xp is None and not self.start_snapshot
                return (self.active_map if need_xp_fetch else None), None

            # Wejście na zupełnie nową mapę (lub po wygaśnięciu okna wznowienia)
            self._resumable = None
            finished = self._pause_or_finish_locked(ts, save_resumable=False) if self.active_map else None
            self._run_seq += 1
            self.active_run_id = self._run_seq
            self.active_map = clean
            self.sub_area = None
            self.visited_areas = {clean}
            self._last_event_ts = ts
            self.map_start_ts = ts
            self.accumulated_sec = 0.0
            self.resumed_count = 0
            self.start_xp = None
            self.start_level = None
            self.start_snapshot = {}
            return clean, finished

    def _pause_or_finish_locked(self, ts: float, save_resumable: bool) -> dict | None:
        if not self.active_map or self.map_start_ts is None:
            self._clear_active_locked()
            return None
        seg_dur = max(0.0, ts - self.map_start_ts)
        total_dur = self.accumulated_sec + seg_dur
        snap_copy = dict(self.start_snapshot)
        if save_resumable and self.resume_window_sec > 0.0:
            self._resumable = {
                "run_id": self.active_run_id,
                "area": self.active_map,
                "visited_areas": set(self.visited_areas),
                "paused_ts": ts,
                "accumulated_sec": total_dur,
                "resumed_count": self.resumed_count,
                "start_xp": self.start_xp,
                "start_level": self.start_level,
                "start_snapshot": snap_copy,
            }
        finished = {
            "run_id": self.active_run_id,
            "area": self.active_map,
            "duration_sec": total_dur,
            "start_xp": self.start_xp,
            "start_level": self.start_level,
            "start_snapshot": snap_copy,
            "resumed": self.resumed_count > 0,
        }
        self._clear_active_locked()
        return finished if total_dur >= self.min_duration_sec else None

    def _clear_active_locked(self) -> None:
        self.active_map = None
        self.sub_area = None
        self.visited_areas = set()
        self._last_event_ts = None
        self.map_start_ts = None
        self.accumulated_sec = 0.0
        self.resumed_count = 0
        self.start_xp = None
        self.start_level = None
        self.start_snapshot = {}

    def set_start_xp(
        self,
        area: str,
        xp: int,
        level: int | None = None,
        run_id: int | None = None,
    ) -> None:
        with self._lock:
            if run_id is not None and self.active_run_id != run_id:
                # Jeśli gracz zdążył już wyjść na chwilę do Hideoutu, uzupełnij też bufor wznowienia
                if self._resumable and self._resumable.get("run_id") == run_id and self._resumable.get("start_xp") is None:
                    self._resumable["start_xp"] = int(xp)
                    self._resumable["start_level"] = int(level) if level is not None else None
                return
            if self.active_map == area and self.start_xp is None:
                self.start_xp = int(xp)
                self.start_level = int(level) if level is not None else None

    def set_start_snapshot(
        self,
        area: str,
        characters: list[dict] | None,
        preferred_char: str = "",
        run_id: int | None = None,
    ) -> None:
        snap = extract_char_xp_map(characters)
        if not snap:
            return
        pref_key = (preferred_char or "").strip().lower()
        pref_entry = snap.get(pref_key) if pref_key else None
        with self._lock:
            if run_id is not None and self.active_run_id != run_id:
                if self._resumable and self._resumable.get("run_id") == run_id and not self._resumable.get("start_snapshot"):
                    self._resumable["start_snapshot"] = snap
                    if pref_entry and self._resumable.get("start_xp") is None:
                        self._resumable["start_xp"] = pref_entry[0]
                        self._resumable["start_level"] = pref_entry[1]
                return
            if self.active_map == area and not self.start_snapshot:
                self.start_snapshot = snap
                if pref_entry and self.start_xp is None:
                    self.start_xp = pref_entry[0]
                    self.start_level = pref_entry[1]

    def finalize_run(
        self,
        finished: dict,
        end_xp: int | None = None,
        end_level: int | None = None,
        character: str = "",
    ) -> MapRunResult:
        s_xp = finished.get("start_xp")
        dur = float(finished.get("duration_sec", 0.0))
        run_id = int(finished.get("run_id", 0) or 0)
        xp_gained: int | None = None
        xp_per_h: int | None = None
        if s_xp is not None and end_xp is not None:
            xp_gained = int(end_xp) - int(s_xp)
            if dur > 0 and xp_gained > 0:
                xp_per_h = int(round(xp_gained * 3600.0 / dur))
        res = MapRunResult(
            area=str(finished["area"]),
            duration_sec=dur,
            xp_gained=xp_gained,
            xp_per_hour=xp_per_h,
            level=end_level if end_level is not None else finished.get("start_level"),
            run_id=run_id,
            resumed=bool(finished.get("resumed", False)),
            character=character,
        )
        with self._lock:
            if run_id > 0:
                self.history = [r for r in self.history if r.run_id != run_id]
            self.history.insert(0, res)
            del self.history[50:]
        return res

    def get_active_status(self, now: float | None = None) -> dict:
        """Zwraca aktualny stan stopera mapy (wątkowo bezpiecznie): active / paused / idle."""
        ts = time.time() if now is None else float(now)
        with self._lock:
            if self.active_map and self.map_start_ts is not None:
                elapsed = self.accumulated_sec + max(0.0, ts - self.map_start_ts)
                disp = f"{self.active_map} ({self.sub_area})" if self.sub_area else self.active_map
                return {
                    "state": "active",
                    "area": self.active_map,
                    "sub_area": self.sub_area,
                    "display_area": disp,
                    "elapsed_sec": elapsed,
                    "resumed": self.resumed_count > 0,
                }
            if (
                self._resumable is not None
                and self.resume_window_sec > 0.0
                and (ts - self._resumable["paused_ts"]) <= self.resume_window_sec
            ):
                left = max(0.0, self.resume_window_sec - (ts - self._resumable["paused_ts"]))
                area = str(self._resumable["area"])
                return {
                    "state": "paused",
                    "area": area,
                    "sub_area": None,
                    "display_area": area,
                    "elapsed_sec": float(self._resumable["accumulated_sec"]),
                    "resume_left_sec": left,
                }
            return {
                "state": "idle",
                "area": "",
                "sub_area": None,
                "display_area": "",
                "elapsed_sec": 0.0,
                "resumed": False,
            }

    def get_session_stats(self) -> dict:
        """Zwraca zbiorcze statystyki bieżącej sesji oraz kopię historii map."""
        with self._lock:
            hist = list(self.history)
        maps_count = len(hist)
        total_sec = sum(max(0.0, r.duration_sec) for r in hist)
        avg_sec = (total_sec / maps_count) if maps_count > 0 else 0.0
        xp_runs = [r for r in hist if r.xp_gained is not None]
        if xp_runs:
            total_xp: int | None = sum(int(r.xp_gained or 0) for r in xp_runs)
            xp_dur = sum(max(0.0, r.duration_sec) for r in xp_runs)
            avg_xp_per_hour: int | None = int(round(total_xp * 3600.0 / xp_dur)) if (xp_dur > 0 and total_xp > 0) else None
        else:
            total_xp = None
            avg_xp_per_hour = None
        return {
            "maps_count": maps_count,
            "total_sec": total_sec,
            "avg_sec": avg_sec,
            "total_xp": total_xp,
            "avg_xp_per_hour": avg_xp_per_hour,
            "history": hist,
        }

    def reset_session(self) -> None:
        """Czyści historię ukończonych map w bieżącej sesji (nie przerywa aktualnej mapy)."""
        with self._lock:
            self.history.clear()

    def load_session_events(
        self,
        events: list[tuple[float, str]],
        now: float | None = None,
        max_active_age_sec: float = 7200.0,
    ) -> int:
        """Odtwarza historię map z chronologicznej listy (timestamp, area) bieżącej sesji Client.txt."""
        cur_now = time.time() if now is None else float(now)
        for ts, area in events:
            _started, finished = self.on_area_entered(area, now=ts)
            if finished is not None:
                self.finalize_run(finished)
        with self._lock:
            if (
                self.active_map
                and self.map_start_ts is not None
                and (cur_now - self.map_start_ts) > max_active_age_sec
            ):
                self._clear_active_locked()
            if (
                self._resumable is not None
                and (cur_now - self._resumable["paused_ts"]) > self.resume_window_sec
            ):
                self._resumable = None
            return len(self.history)
