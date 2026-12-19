import json
import os
import re
import threading
import time
import urllib.request

LEAGUE = "Conquerors+of+Wraeclast"
CATEGORIES = [
    "Currency",
    "Fragments",
    "Runes",
    "SoulCores",
    "Essences",
    "Delirium",
    "Ritual",
    "Expedition",
    "Verisium",
    "Idols",
    "UncutGems",
]

# Tier list run Ekspedycji (Verisium Remnants) w PoE 2 1.0
EXPEDITION_RUNE_TIERS = {
    "opulent": ("S-TIER", "#f1c40f", "NAJLEPSZA! Ogromny mnożnik waluty i dropu"),
    "power": ("S-TIER", "#f1c40f", "Mnożnik pozostałych nagród w łańcuchu"),
    "bond": ("A-TIER", "#2ecc71", "Świetna synergia gęstości paczek i nagród"),
    "time": ("A-TIER", "#2ecc71", "Przyspiesza fale i podbija nagrody"),
    "death": ("A-TIER", "#2ecc71", "Wysoki tier nagród (trudniejsi wrogowie)"),
    "soul": ("A-TIER", "#2ecc71", "Wysoki tier nagród (trudniejsi wrogowie)"),
    "oath": ("A-TIER", "#2ecc71", "Wysoki tier nagród (trudniejsi wrogowie)"),
    "rebirth": ("B-TIER", "#3498db", "Średnia wartość (dodatkowe fale/miniony)"),
    "vision": ("B-TIER", "#3498db", "Średnia wartość"),
    "celestial": ("B-TIER", "#3498db", "Średnia wartość"),
}


def normalize_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


class MarketDatabase:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.ex_per_div = 200.0
        self.chaos_per_div = 28.0
        # norm_name -> (display_name, div_value, category)
        self.items: dict[str, tuple[str, float, str]] = {}
        self.last_error: str | None = None

    def refresh(self) -> int:
        new_items: dict[str, tuple[str, float, str]] = {}
        ex_rate = self.ex_per_div
        chaos_rate = self.chaos_per_div
        errors: list[str] = []

        for cat in CATEGORIES:
            url = f"https://poe.ninja/poe2/api/economy/exchange/current/overview?league={LEAGUE}&type={cat}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception as e:
                errors.append(f"{cat}: {e}")
                continue
            if not isinstance(data, dict):
                errors.append(f"{cat}: niepoprawna odpowiedź JSON")
                continue

            if cat == "Currency":
                rates = (data.get("core") or {}).get("rates") or {}
                if rates.get("exalted"):
                    ex_rate = float(rates["exalted"])
                if rates.get("chaos"):
                    chaos_rate = float(rates["chaos"])

            id_to_name: dict[str, str] = {}
            for it in (data.get("core") or {}).get("items") or []:
                if isinstance(it, dict) and it.get("id") and it.get("name"):
                    id_to_name[it["id"]] = it["name"]
            for it in data.get("items") or []:
                if isinstance(it, dict) and it.get("id") and it.get("name"):
                    id_to_name[it["id"]] = it["name"]

            for line in data.get("lines") or []:
                if not isinstance(line, dict):
                    continue
                iid = line.get("id")
                val = line.get("primaryValue")
                name = id_to_name.get(iid)
                if name and val is not None:
                    nkey = normalize_name(name)
                    new_items[nkey] = (name, float(val), cat)

        if not new_items and errors:
            self.last_error = "; ".join(errors[:3])
            raise RuntimeError(self.last_error)

        # Upewnijmy się, że Divine Orb = 1.0
        new_items["divineorb"] = ("Divine Orb", 1.0, "Currency")
        with self._lock:
            self.ex_per_div = ex_rate
            self.chaos_per_div = chaos_rate
            self.items = new_items
            self.last_error = "; ".join(errors[:3]) if errors else None
            return len(self.items)

    def save_cache(self, path: str) -> None:
        try:
            with self._lock:
                payload = {
                    "ts": time.time(),
                    "ex_per_div": self.ex_per_div,
                    "chaos_per_div": self.chaos_per_div,
                    "items": {k: list(v) for k, v in self.items.items()},
                }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
        except Exception:
            pass

    def load_cache(self, path: str, max_age_sec: float = 900.0) -> tuple[bool, int]:
        """Wczytuje cache poe.ninja z dysku. Zwraca (czy_świeży, liczba_itemów)."""
        if not os.path.isfile(path):
            return False, 0
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            items_raw = data.get("items") or {}
            if not items_raw:
                return False, 0
            loaded = {k: (str(v[0]), float(v[1]), str(v[2])) for k, v in items_raw.items() if len(v) == 3}
            with self._lock:
                self.ex_per_div = float(data.get("ex_per_div", self.ex_per_div))
                self.chaos_per_div = float(data.get("chaos_per_div", self.chaos_per_div))
                self.items = loaded
                cnt = len(self.items)
            age = time.time() - float(data.get("ts", 0))
            return age <= max_age_sec, cnt
        except Exception:
            return False, 0

    def format_price(self, div_val: float) -> str:
        if div_val >= 0.5:
            return f"{div_val:.2f} div"
        chaos_val = div_val * self.chaos_per_div
        if chaos_val >= 0.95:
            return f"{chaos_val:.1f} chaos"
        ex_val = div_val * self.ex_per_div
        return f"{ex_val:.1f} ex"

    def trade_price_to_div(self, amount: float, currency: str) -> float:
        cur = currency.lower().strip()
        if cur in ("divine", "div", "divine-orb"):
            return float(amount)
        if cur in ("chaos", "c", "chaos-orb"):
            return float(amount) / max(1.0, self.chaos_per_div)
        if cur in ("exalted", "ex", "exalted-orb"):
            return float(amount) / max(1.0, self.ex_per_div)
        alias_map = {
            "alch": "orbofalchemy",
            "alchemy": "orbofalchemy",
            "orb-of-alchemy": "orbofalchemy",
            "transmute": "orboftransmutation",
            "orb-of-transmutation": "orboftransmutation",
            "aug": "orbofaugmentation",
            "orb-of-augmentation": "orbofaugmentation",
            "regal": "regalorb",
            "regal-orb": "regalorb",
            "vaal": "vaalorb",
            "vaal-orb": "vaalorb",
            "annul": "orbofannulment",
            "orb-of-annulment": "orbofannulment",
        }
        nkey = alias_map.get(cur) or normalize_name(cur)
        if nkey in self.items:
            return float(amount) * self.items[nkey][1]
        return float(amount) / max(1.0, self.ex_per_div)

    def parse_and_price_line(self, raw_text: str) -> dict | None:
        # Wyciągnij mnożnik ilości, np. "2x Greater Chaos Orb" lub "1xGreaterExalted Orb"
        qty = 1
        clean = raw_text.strip()
        m = re.match(r"^\s*(\d+)\s*[x×]\s*(.+)$", clean, re.IGNORECASE)
        if m:
            qty = max(1, int(m.group(1)))
            clean = m.group(2).strip()

        nkey = normalize_name(clean)
        if not nkey or len(nkey) < 4:
            return None

        # 1. Dokładne dopasowanie w bazie poe.ninja
        if nkey in self.items:
            name, unit_div, cat = self.items[nkey]
            total_div = unit_div * qty
            return {
                "kind": "item",
                "name": name,
                "qty": qty,
                "unit_div": unit_div,
                "total_div": total_div,
                "price_str": self.format_price(total_div),
                "category": cat,
                "raw": raw_text,
            }

        # 2. Szukanie częściowe (gdy OCR dokleił coś z lewej/prawej)
        best_match = None
        best_len = 0
        for k, (name, unit_div, cat) in self.items.items():
            if len(k) >= 6 and k in nkey and len(k) > best_len:
                best_len = len(k)
                best_match = (name, unit_div, cat)
        if best_match:
            name, unit_div, cat = best_match
            total_div = unit_div * qty
            return {
                "kind": "item",
                "name": name,
                "qty": qty,
                "unit_div": unit_div,
                "total_div": total_div,
                "price_str": self.format_price(total_div),
                "category": cat,
                "raw": raw_text,
            }

        # 3. Sprawdzenie słów kluczowych cennych run Ekspedycji (np. Opulent, Power, Bond)
        low = clean.lower()
        for rkey, (tier, color, desc) in EXPEDITION_RUNE_TIERS.items():
            if re.search(rf"\b{rkey}\b", low):
                return {
                    "kind": "rune",
                    "name": f"Runa: {rkey.capitalize()}",
                    "qty": 1,
                    "tier": tier,
                    "color": color,
                    "desc": desc,
                    "total_div": 100.0 if tier == "S-TIER" else (10.0 if tier == "A-TIER" else 1.0),
                    "price_str": f"{tier}",
                    "category": "Expedition Rune",
                    "raw": raw_text,
                }

        return None
