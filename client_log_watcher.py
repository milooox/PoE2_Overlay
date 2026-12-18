import os
import re


RE_ENTERED = re.compile(r"You have entered (.+?)\.\s*$")
RE_LEVEL = re.compile(r"is now level (\d+)\s*$")
RE_NPC_DIALOG = re.compile(r"\]\s+([A-Z][A-Za-z' \-]{1,34}):\s+\S")


def find_default_client_txt() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
        r"D:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"E:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"D:\Games\Path of Exile 2\logs\Client.txt",
        os.path.join(os.path.expanduser("~"), "Documents", "My Games", "Path of Exile 2", "logs", "Client.txt"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


class ClientLogWatcher:
    """Nieinwazyjny czytnik nowych zdarzeń z pliku Client.txt (tryb read-only, tail od końca)."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or find_default_client_txt()
        self._offset = 0
        self._initialized = False
        if self.path and os.path.isfile(self.path):
            self.seek_to_end()

    def set_path(self, path: str | None) -> None:
        self.path = path
        self._offset = 0
        self._initialized = False
        if self.path and os.path.isfile(self.path):
            self.seek_to_end()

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
            with open(self.path, "r", encoding="utf-8", errors="ignore") as f:
                f.seek(self._offset)
                chunk = f.read()
                self._offset = f.tell()
            for line in chunk.splitlines():
                ev = self.parse_line(line)
                if ev:
                    events.append(ev)
        except OSError:
            pass
        return events
