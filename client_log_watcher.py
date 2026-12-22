import os
import re
import time

from mouse_helper import get_running_poe2_exe_path


RE_ENTERED = re.compile(r"You have entered (.+?)\.\s*$")
RE_LOADING_SCREEN = re.compile(r"\[LOADING SCREEN\]\s+\((.+?)\)\s+Duration\s*=")
RE_LOG_TIMESTAMP = re.compile(r"^(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})\b")
SESSION_OPEN_MARKER = "***** LOG FILE OPENING *****"
RE_LEVEL = re.compile(r"is now level (\d+)\s*$")
RE_NPC_DIALOG = re.compile(r"\]\s+([A-Z][A-Za-z' \-]{1,34}):\s+\S")
MAX_READ_CHUNK_BYTES = 512 * 1024


def parse_log_timestamp(line: str) -> float | None:
    """Parsuje znacznik czasu 'YYYY/MM/DD HH:MM:SS' z początku linii Client.txt."""
    m = RE_LOG_TIMESTAMP.match(line.strip())
    if not m:
        return None
    try:
        return float(time.mktime(time.strptime(m.group(1), "%Y/%m/%d %H:%M:%S")))
    except (OverflowError, ValueError):
        return None


def _steam_library_client_candidates() -> list[str]:
    vdf_paths = [
        r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf",
        r"C:\Program Files\Steam\steamapps\libraryfolders.vdf",
    ]
    out: list[str] = []
    for vp in vdf_paths:
        if not os.path.isfile(vp):
            continue
        try:
            with open(vp, "r", encoding="utf-8", errors="ignore") as f:
                raw = f.read(65536)
            for m in re.finditer(r'"path"\s+"([^"]+)"', raw):
                lib_root = m.group(1).replace("\\\\", "\\")
                out.append(os.path.join(lib_root, "steamapps", "common", "Path of Exile 2", "logs", "Client.txt"))
        except OSError:
            pass
    return out


def find_default_client_txt() -> str | None:
    candidates: list[str] = []
    exe_path = get_running_poe2_exe_path()
    if exe_path:
        game_dir = os.path.dirname(exe_path)
        candidates.append(os.path.join(game_dir, "logs", "Client.txt"))
        candidates.append(os.path.join(os.path.dirname(game_dir), "logs", "Client.txt"))

    candidates.extend(_steam_library_client_candidates())
    candidates.extend([
        r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
        r"D:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"E:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"F:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"D:\Games\Path of Exile 2\logs\Client.txt",
        r"E:\Games\Path of Exile 2\logs\Client.txt",
        os.path.join(os.path.expanduser("~"), "Documents", "My Games", "Path of Exile 2", "logs", "Client.txt"),
    ])
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return None


class ClientLogWatcher:
    """Nieinwazyjny czytnik nowych zdarzeń z pliku Client.txt (tryb read-only, tail od końca)."""

    def __init__(self, path: str | None = None, auto_discover: bool = True) -> None:
        self._explicit_path = bool(path)
        self._auto_discover = bool(auto_discover)
        self._last_discover_ts = 0.0
        self.path = path or (find_default_client_txt() if auto_discover else None)
        self._offset = 0
        self._initialized = False
        if self.path and os.path.isfile(self.path):
            self.seek_to_end()

    def set_path(self, path: str | None) -> None:
        self._explicit_path = bool(path)
        self.path = path
        self._offset = 0
        self._initialized = False
        if self.path and os.path.isfile(self.path):
            self.seek_to_end()

    def is_active(self) -> bool:
        return bool(self.path and os.path.isfile(self.path))

    def seek_to_end(self) -> None:
        if not self.path or not os.path.isfile(self.path):
            return
        try:
            self._offset = os.path.getsize(self.path)
            self._initialized = True
        except OSError:
            pass

    @staticmethod
    def parse_line(line: str) -> tuple[str, str] | None:
        s = line.strip()
        if not s:
            return None
        m_ent = RE_ENTERED.search(s)
        if m_ent:
            return ("area", m_ent.group(1).strip())
        m_ls = RE_LOADING_SCREEN.search(s)
        if m_ls:
            area = m_ls.group(1).strip()
            if area and area.lower() != "(null)":
                return ("area", area)
        m_lvl = RE_LEVEL.search(s)
        if m_lvl:
            return ("level", m_lvl.group(1))
        if "has been slain" in s:
            return ("death", "1")
        # Kwestie dialogowe NPC (pomijamy czat graczy zaczynający się od $, #, @, %, &)
        m_npc = RE_NPC_DIALOG.search(s)
        if m_npc:
            speaker = m_npc.group(1).strip()
            if speaker and not speaker.startswith(("$", "#", "@", "%", "&")):
                return ("npc", speaker)
        return None

    def poll_events(self) -> list[tuple[str, str]]:
        if (not self.path or not os.path.isfile(self.path)) and self._auto_discover and not self._explicit_path:
            now = time.monotonic()
            if now - self._last_discover_ts >= 10.0:
                self._last_discover_ts = now
                found = find_default_client_txt()
                if found:
                    self.path = found
                    self.seek_to_end()
        if not self.path or not os.path.isfile(self.path):
            return []
        events: list[tuple[str, str]] = []
        try:
            size = os.path.getsize(self.path)
            if not self._initialized:
                self._offset = size
                self._initialized = True
                return []
            if size < self._offset:
                self._offset = 0
            if size == self._offset:
                return []
            skip_partial_line = False
            if size - self._offset > MAX_READ_CHUNK_BYTES:
                self._offset = size - MAX_READ_CHUNK_BYTES
                skip_partial_line = True
            with open(self.path, "r", encoding="utf-8", errors="ignore") as f:
                f.seek(self._offset)
                chunk = f.read(MAX_READ_CHUNK_BYTES + 4096)
                self._offset = f.tell()
            lines = chunk.splitlines()
            if skip_partial_line and lines:
                lines = lines[1:]
            for line in lines:
                ev = self.parse_line(line)
                if ev:
                    events.append(ev)
        except OSError:
            pass
        return events

    def read_current_session_areas(
        self,
        max_bytes: int = 1024 * 1024,
        max_age_sec: float = 18 * 3600.0,
        now: float | None = None,
    ) -> list[tuple[float, str]]:
        """Odczytuje chronologiczną listę (timestamp, nazwa_strefy) z bieżącej sesji PoE 2."""
        if not self.path or not os.path.isfile(self.path):
            return []
        cur_now = time.time() if now is None else float(now)
        try:
            size = os.path.getsize(self.path)
            start = max(0, size - max(1024, int(max_bytes)))
            with open(self.path, "r", encoding="utf-8", errors="ignore") as f:
                f.seek(start)
                chunk = f.read()
        except OSError:
            return []
        lines = chunk.splitlines()
        if start > 0 and lines:
            lines = lines[1:]

        last_open_idx = -1
        for i, line in enumerate(lines):
            if SESSION_OPEN_MARKER in line:
                last_open_idx = i
        if last_open_idx >= 0:
            lines = lines[last_open_idx + 1:]

        out: list[tuple[float, str]] = []
        for line in lines:
            ev = self.parse_line(line)
            if not ev or ev[0] != "area":
                continue
            ts = parse_log_timestamp(line)
            if ts is None:
                continue
            if (cur_now - ts) <= max_age_sec and ts <= cur_now + 60.0:
                out.append((ts, ev[1]))
        return out
