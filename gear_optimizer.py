"""Multi-Slot Gear Optimizer (Constraint Solver) + Live Stat Picker + PoB XML importer."""
from __future__ import annotations

import datetime
import os
import re
import statistics
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


ANY_SLOT_TARGET = "Dowolny (min. 1)"
SUM_ALL_SLOTS_TARGET = "Suma (łącznie)"

SLOT_DEFS: dict[str, tuple[str, str]] = {
    "ring_1": ("Ring 1", "accessory.ring"),
    "ring_2": ("Ring 2", "accessory.ring"),
    "amulet": ("Amulet", "accessory.amulet"),
    "belt": ("Pas (Belt)", "accessory.belt"),
    "boots": ("Buty (Boots)", "armour.boots"),
    "gloves": ("Rękawice (Gloves)", "armour.gloves"),
    "helmet": ("Hełm (Helmet)", "armour.helmet"),
    "body": ("Zbroja (Body)", "armour.chest"),
}

CONSTRAINT_KEYS = [
    ("fire_res", "Fire Res (%)"),
    ("cold_res", "Cold Res (%)"),
    ("light_res", "Lightning Res (%)"),
    ("chaos_res", "Chaos Res (%)"),
    ("life", "Min Life"),
    ("spirit", "Min Spirit"),
    ("str", "Min Strength"),
    ("dex", "Min Dexterity"),
    ("int", "Min Intelligence"),
]


DEFAULT_GEAR_PRESETS: dict[str, dict] = {
    "miloooox 4-Slot (Giant's Blood)": {
        "budget": "15",
        "mode": "cheapest",
        "defense_pref": "armour",
        "slots": ["body", "boots", "gloves", "belt"],
        "constraints": {
            "fire_res": "107",
            "cold_res": "89",
            "light_res": "75",
            "chaos_res": "42",
            "life": "350",
            "spirit": "0",
            "str": "0",
            "dex": "0",
            "int": "0",
        },
        "player_req": {"lvl": "89", "str": "188", "dex": "101", "int": "21"},
        "boots_ms": "30",
        "perks": [
            ["explicit.stat_9187492", "+# to Level of all Melee Skills", "2", "Rękawice (Gloves)"],
        ],
    },
    "miloooox 5-Slot (zostaw Grim Nail)": {
        "budget": "15",
        "mode": "max_defense",
        "defense_pref": "armour",
        "slots": ["body", "boots", "gloves", "belt", "ring_2"],
        "constraints": {
            "fire_res": "107",
            "cold_res": "89",
            "light_res": "75",
            "chaos_res": "71",
            "life": "420",
            "spirit": "0",
            "str": "0",
            "dex": "0",
            "int": "0",
        },
        "player_req": {"lvl": "89", "str": "188", "dex": "101", "int": "21"},
        "boots_ms": "30",
        "perks": [
            ["explicit.stat_9187492", "+# to Level of all Melee Skills", "2", "Rękawice (Gloves)"],
            ["explicit.stat_3032590688", "Adds # to # Physical Damage to Attacks", "22", SUM_ALL_SLOTS_TARGET],
        ],
    },
    "miloooox 6-Slot + Ringi (Giant's Blood)": {
        "budget": "20",
        "mode": "max_defense",
        "defense_pref": "armour",
        "slots": ["body", "boots", "gloves", "belt", "ring_1", "ring_2"],
        "constraints": {
            "fire_res": "107",
            "cold_res": "89",
            "light_res": "107",
            "chaos_res": "71",
            "life": "500",
            "spirit": "0",
            "str": "0",
            "dex": "0",
            "int": "0",
        },
        "player_req": {"lvl": "89", "str": "188", "dex": "101", "int": "21"},
        "boots_ms": "30",
        "perks": [
            ["explicit.stat_9187492", "+# to Level of all Melee Skills", "2", "Rękawice (Gloves)"],
            ["explicit.stat_3032590688", "Adds # to # Physical Damage to Attacks", "10", "Ring 1"],
            ["explicit.stat_707457662", "Leech #% of Physical Attack Damage as Mana", "4", "Ring 1"],
            ["explicit.stat_3032590688", "Adds # to # Physical Damage to Attacks", "10", "Ring 2"],
        ],
    },
}


@dataclass
class OfferItem:
    slot: str
    item_id: str
    title: str
    price_div: float
    price_text: str
    whisper: str
    hideout_token: str = ""
    trade_url: str = ""
    mods: list[str] = field(default_factory=list)
    stats: dict[str, float] = field(default_factory=dict)
    free_sockets: int = 0
    indexed: str = ""
    age_text: str = ""
    age_hours: float = 0.0
    req_str: int = 0
    req_dex: int = 0
    req_int: int = 0
    req_lvl: int = 0
    price_fixer_warn: bool = False


def equipped_slot_points(sw: int, sh: int) -> dict[str, tuple[int, int]]:
    """Zwraca przybliżone współrzędne (cx, cy) 8 slotów założonego ekwipunku w oknie Inventory PoE 2."""
    hud_w = min(float(sw), float(sh) * (16.0 / 9.0))
    rw = hud_w * 0.345
    rx0 = float(sw) - rw
    ratios = {
        "helmet": (0.485, 0.145),
        "amulet": (0.640, 0.220),
        "body": (0.485, 0.275),
        "ring_1": (0.330, 0.275),
        "ring_2": (0.640, 0.275),
        "gloves": (0.315, 0.370),
        "belt": (0.485, 0.388),
        "boots": (0.655, 0.370),
    }
    return {k: (int(round(rx0 + fx * rw)), int(round(fy * float(sh)))) for k, (fx, fy) in ratios.items()}


def format_listing_age(indexed_iso: str, now_utc: datetime.datetime | None = None) -> tuple[str, float]:
    """Konwertuje znacznik czasu PoE Trade (ISO 8601) na czytelny wiek oferty i liczbę godzin."""
    if not indexed_iso:
        return "", 0.0
    try:
        dt = datetime.datetime.fromisoformat(indexed_iso.replace("Z", "+00:00"))
        now = now_utc or datetime.datetime.now(datetime.timezone.utc)
        hours = max(0.0, (now - dt).total_seconds() / 3600.0)
        if hours < 1.0:
            return f"{max(1, int(hours * 60))}m", hours
        if hours < 48.0:
            return f"{int(hours)}h", hours
        return f"{int(hours // 24)}d", hours
    except Exception:
        return "", 0.0


def _parse_requirements(reqs: list[dict]) -> dict[str, int]:
    out = {"req_str": 0, "req_dex": 0, "req_int": 0, "req_lvl": 0}
    for r in reqs or []:
        if not isinstance(r, dict):
            continue
        name = str(r.get("name") or "").lower()
        vals = r.get("values") or []
        if not vals or not isinstance(vals[0], (list, tuple)) or not vals[0]:
            continue
        try:
            num = int(re.sub(r"[^\d]", "", str(vals[0][0])) or 0)
        except ValueError:
            num = 0
        if "level" in name:
            out["req_lvl"] = num
        elif "str" in name:
            out["req_str"] = num
        elif "dex" in name:
            out["req_dex"] = num
        elif "int" in name:
            out["req_int"] = num
    return out


def mark_price_fixers(offers: list[OfferItem]) -> list[OfferItem]:
    """Oznacza oferty podejrzanie tanie (<40% mediany #3..#10) lub bardzo stare (>4 dni)."""
    if len(offers) >= 4:
        sample = sorted(o.price_div for o in offers)[2:10]
        med = statistics.median(sample) if sample else 0.0
    else:
        med = 0.0
    for o in offers:
        too_cheap = med > 0 and o.price_div < med * 0.40
        too_old = o.age_hours > 96.0
        o.price_fixer_warn = bool(too_cheap or too_old)
    return offers


@dataclass
class SolverResult:
    items: dict[str, OfferItem]
    total_div: float
    totals: dict[str, float]
    dps_score: float = 0.0
    free_sockets: int = 0


# Popularne staty PoE 2 — dostępne od razu jako podpowiedzi (również przed załadowaniem /stats z Trade)
COMMON_POE2_STATS: list[tuple[str, str, str]] = [
    ("explicit.stat_3639275092", "#% increased Attribute Requirements", "explicit"),
    ("explicit.stat_9187492", "+# to Level of all Melee Skills", "explicit"),
    ("explicit.stat_2250533757", "#% increased Movement Speed", "explicit"),
    ("explicit.stat_3299347043", "+# to maximum Life", "explicit"),
    ("explicit.stat_3032590688", "Adds # to # Physical Damage to Attacks", "explicit"),
    ("explicit.stat_707457662", "Leech #% of Physical Attack Damage as Mana", "explicit"),
    ("explicit.stat_681332047", "#% increased Attack Speed", "explicit"),
    ("explicit.stat_4080418644", "+# to Strength", "explicit"),
    ("explicit.stat_3261801346", "+# to Dexterity", "explicit"),
    ("explicit.stat_1379411836", "+# to all Attributes", "explicit"),
    ("explicit.stat_3981240776", "+# to Spirit", "explicit"),
    ("explicit.stat_3372524247", "+#% to Fire Resistance", "explicit"),
    ("explicit.stat_4220027924", "+#% to Cold Resistance", "explicit"),
    ("explicit.stat_1671376347", "+#% to Lightning Resistance", "explicit"),
    ("explicit.stat_2923486259", "+#% to Chaos Resistance", "explicit"),
    ("explicit.stat_2901986750", "+#% to all Elemental Resistances", "explicit"),
    ("explicit.stat_3917489142", "#% increased Rarity of Items found", "explicit"),
]

# Synonimy / skróty PL+EN dla intuicyjnego wyszukiwania perków
STAT_SYNONYMS: dict[str, list[str]] = {
    "reduced": ["reduced", "increased attribute requirements", "increased strength requirement"],
    "lower": ["reduced", "less", "increased attribute requirements", "increased strength requirement"],
    "low": ["reduced", "increased attribute requirements", "increased strength requirement"],
    "zmniejsz": ["reduced", "increased attribute requirements", "increased strength requirement"],
    "obniz": ["reduced", "increased attribute requirements", "increased strength requirement"],
    "req": ["requirements"],
    "requi": ["requirements"],
    "wymag": ["requirements"],
    "wymagania": ["requirements"],
    "atryb": ["attribute"],
    "attr": ["attribute"],
    "hp": ["maximum life"],
    "zycie": ["maximum life"],
    "ms": ["movement speed"],
    "speed": ["speed"],
    "szybkosc": ["speed"],
    "phys": ["physical"],
    "fiz": ["physical"],
    "leech": ["leech"],
    "str": ["strength"],
    "sila": ["strength"],
    "dex": ["dexterity"],
    "zrecznosc": ["dexterity"],
    "int": ["intelligence"],
    "elem": ["elemental"],
    "ele": ["elemental"],
    "res": ["resistance"],
    "resist": ["resistance"],
    "resy": ["resistance"],
    "odp": ["resistance"],
    "rarity": ["rarity"],
    "mf": ["rarity"],
    "as": ["attack speed"],
    "melee": ["melee"],
    "spirit": ["spirit"],
    "duch": ["spirit"],
}


def _token_matches(tok: str, low_txt: str) -> bool:
    if tok in low_txt:
        return True
    for syn in STAT_SYNONYMS.get(tok, ()):
        if syn in low_txt:
            return True
    # Dopasowanie po prefiksie dłuższego synonimu (np. "requir" -> "req" -> "requirements")
    for key, syns in STAT_SYNONYMS.items():
        if len(tok) >= 3 and (tok.startswith(key) or key.startswith(tok)):
            if any(s in low_txt for s in syns):
                return True
    return False


def compute_rune_plan(
    totals: dict[str, float],
    constraints: dict[str, float],
    free_sockets: int,
    rune_val: float = 18.0,
) -> dict[str, int]:
    """
    Wylicza ile run Fire / Cold / Light (+rune_val% każda) włożyć w wolne sockety,
    aby domknąć brakujące odporności żywiołów.
    """
    import math
    plan = {"fire": 0, "cold": 0, "light": 0}
    left = max(0, int(free_sockets or 0))
    if left <= 0 or rune_val <= 0:
        return plan
    deficits = [
        ("fire", max(0.0, float(constraints.get("fire_res", 0) or 0) - float(totals.get("fire_res", 0) or 0))),
        ("cold", max(0.0, float(constraints.get("cold_res", 0) or 0) - float(totals.get("cold_res", 0) or 0))),
        ("light", max(0.0, float(constraints.get("light_res", 0) or 0) - float(totals.get("light_res", 0) or 0))),
    ]
    deficits.sort(key=lambda x: -x[1])
    for name, deficit in deficits:
        if deficit <= 1e-6 or left <= 0:
            continue
        need = int(math.ceil(deficit / rune_val))
        take = min(need, left)
        plan[name] = take
        left -= take
    return plan


def search_stat_options(stat_db, query: str, limit: int = 35) -> list[tuple[str, str]]:
    """
    Zwraca listę (stat_id, display_text) pasującą do wpisanego tekstu (multi-word + synonimy PL/EN).
    Zawsze uzupełnia wyniki o COMMON_POE2_STATS, gdy /stats z Trade nie jest jeszcze załadowany.
    """
    cleaned_q = re.sub(r"^(?:not\s+|!\s*)", "", query.strip(), flags=re.I)
    tokens = [t.lower() for t in re.split(r"\s+", cleaned_q) if t]
    seen_txt: set[str] = set()
    seen_sid: set[str] = set()
    ranked: list[tuple[int, str, str]] = []

    sources: list[tuple[str, str, str]] = []
    db_entries = getattr(stat_db, "entries", []) or []
    if db_entries:
        for _norm, sid, raw_txt, grp in db_entries:
            sources.append((sid, raw_txt, grp))
    else:
        sources.extend(COMMON_POE2_STATS)

    for sid, raw_txt, grp in sources:
        if sid in seen_sid:
            continue
        low = raw_txt.lower()
        if tokens and not all(_token_matches(tok, low) for tok in tokens):
            continue
        disp = f"[{grp}] {raw_txt}" if grp and grp != "explicit" else raw_txt
        if disp in seen_txt:
            continue
        seen_txt.add(disp)
        seen_sid.add(sid)
        # Priorytet: exact token match > explicit group > synonym match
        exact_hits = sum(1 for tok in tokens if tok in low)
        score = (0 if grp == "explicit" else 1, -exact_hits, len(raw_txt))
        ranked.append((score[0] * 10000 + score[1] * 100 + min(99, score[2]), sid, disp))

    ranked.sort(key=lambda t: t[0])
    return [(sid, disp) for _sc, sid, disp in ranked[:limit]]


def _clean_poe2_mod_text(raw_mod) -> str:
    """Normalizuje mod z PoE 2 Trade API (obsługuje zarówno string, jak i dict z polem description i tagami [Key|Label])."""
    if isinstance(raw_mod, dict):
        txt = str(raw_mod.get("description") or raw_mod.get("text") or "")
    else:
        txt = str(raw_mod or "")
    txt = re.sub(r"\[[^|\]]+\|([^\]]+)\]", r"\1", txt)
    txt = re.sub(r"\[([^\]]+)\]", r"\1", txt)
    return txt.strip()


def _extract_mod_stats(mods: list) -> dict[str, float]:
    st: dict[str, float] = {k: 0.0 for k, _lbl in CONSTRAINT_KEYS}
    st["dps_score"] = 0.0
    for raw_line in mods:
        t = _clean_poe2_mod_text(raw_line)
        # All Elemental Resistances
        m = re.search(r"([+-]?\d+(?:\.\d+)?)%\s+to all Elemental Resistances", t, re.I)
        if m:
            v = float(m.group(1))
            st["fire_res"] += v
            st["cold_res"] += v
            st["light_res"] += v
            continue
        for key, pat in (
            ("fire_res", r"([+-]?\d+(?:\.\d+)?)%\s+to Fire Resistance"),
            ("cold_res", r"([+-]?\d+(?:\.\d+)?)%\s+to Cold Resistance"),
            ("light_res", r"([+-]?\d+(?:\.\d+)?)%\s+to Lightning Resistance"),
            ("chaos_res", r"([+-]?\d+(?:\.\d+)?)%\s+to Chaos Resistance"),
            ("life", r"([+-]?\d+(?:\.\d+)?)\s+to maximum Life"),
            ("spirit", r"([+-]?\d+(?:\.\d+)?)\s+to Spirit"),
            ("str", r"([+-]?\d+(?:\.\d+)?)\s+to Strength"),
            ("dex", r"([+-]?\d+(?:\.\d+)?)\s+to Dexterity"),
            ("int", r"([+-]?\d+(?:\.\d+)?)\s+to Intelligence"),
        ):
            mm = re.search(pat, t, re.I)
            if mm:
                st[key] += float(mm.group(1))
        ma = re.search(r"([+-]?\d+(?:\.\d+)?)\s+to all Attributes", t, re.I)
        if ma:
            v = float(ma.group(1))
            st["str"] += v
            st["dex"] += v
            st["int"] += v
        # DPS & użytkowe bonusy (do trybu Max Staty)
        mlvl = re.search(r"\+(\d+)\s+to Level of all .+ Skills", t, re.I)
        if mlvl:
            st["dps_score"] += float(mlvl.group(1)) * 40.0
        mflat = re.search(r"Adds\s+(\d+)\s+to\s+(\d+)\s+(?:Physical|Fire|Cold|Lightning)\s+Damage", t, re.I)
        if mflat:
            st["dps_score"] += (float(mflat.group(1)) + float(mflat.group(2))) * 0.5
        mspd = re.search(r"(\d+(?:\.\d+)?)%\s+increased\s+(?:Attack|Cast|Movement)\s+Speed", t, re.I)
        if mspd:
            st["dps_score"] += float(mspd.group(1)) * 2.0
        mcrit = re.search(r"(\d+(?:\.\d+)?)%\s+increased\s+(?:Critical|Rarity)", t, re.I)
        if mcrit:
            st["dps_score"] += float(mcrit.group(1)) * 0.5
    return st


def compute_missing_from_stripped(
    current_res: dict[str, float],
    ele_cap: float = 75.0,
    chaos_cap: float = 75.0,
) -> dict[str, float]:
    """Oblicza brakujące odporności na podstawie wartości widocznych po zdjęciu wymienianego EQ."""
    return {
        "fire_res": max(0.0, float(ele_cap) - float(current_res.get("fire_res", 0.0) or 0.0)),
        "cold_res": max(0.0, float(ele_cap) - float(current_res.get("cold_res", 0.0) or 0.0)),
        "light_res": max(0.0, float(ele_cap) - float(current_res.get("light_res", 0.0) or 0.0)),
        "chaos_res": max(0.0, float(chaos_cap) - float(current_res.get("chaos_res", 0.0) or 0.0)),
    }


def _extract_item_defenses(raw_entry: dict) -> dict[str, float]:
    """Wyciąga całkowity Armour, Evasion i Energy Shield z extended/properties PoE 2 Trade."""
    ext = raw_entry.get("extended") or {}
    out = {
        "armour": float(ext.get("ar") or 0.0),
        "evasion": float(ext.get("ev") or 0.0),
        "es": float(ext.get("es") or 0.0),
    }
    if out["armour"] > 0 or out["evasion"] > 0 or out["es"] > 0:
        return out
    for prop in (raw_entry.get("properties") or []):
        if not isinstance(prop, dict):
            continue
        pname = str(prop.get("name") or "").strip().lower()
        vals = prop.get("values") or []
        if not vals or not isinstance(vals[0], (list, tuple)) or not vals[0]:
            continue
        m = re.search(r"(\d+(?:\.\d+)?)", str(vals[0][0]))
        if not m:
            continue
        num = float(m.group(1))
        if pname == "armour":
            out["armour"] = num
        elif pname in ("evasion rating", "evasion"):
            out["evasion"] = num
        elif pname == "energy shield":
            out["es"] = num
    return out


def parse_trade_offer(raw_entry: dict, slot_key: str, market_db) -> OfferItem | None:
    if not isinstance(raw_entry, dict):
        return None
    price = raw_entry.get("price") or {}
    amt = price.get("amount")
    cur = price.get("currency")
    if amt is None or not cur:
        return None
    dval = float(market_db.trade_price_to_div(float(amt), str(cur)))
    pstr = market_db.format_price(dval)
    mods: list[str] = []
    for k in ("implicitMods", "explicitMods", "enchantMods", "runeMods"):
        for m in (raw_entry.get(k) or []):
            cm = _clean_poe2_mod_text(m)
            if cm:
                mods.append(cm)
    name = str(raw_entry.get("name") or "").strip()
    base = str(raw_entry.get("baseType") or raw_entry.get("typeLine") or "").strip()
    title = f"{name} ({base})" if name and base else (name or base or "Przedmiot")
    qid = str(raw_entry.get("query_id") or "").strip()
    turl = f"https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast/{qid}" if qid else ""
    total_sockets = int(raw_entry.get("sockets") or 0)
    used_runes = len(raw_entry.get("runeMods") or [])
    free_socks = max(0, total_sockets - used_runes)
    idx_iso = str(raw_entry.get("indexed") or "")
    age_txt, age_hrs = format_listing_age(idx_iso)
    reqs = _parse_requirements(raw_entry.get("requirements") or [])
    stats = _extract_mod_stats(mods)
    defs = _extract_item_defenses(raw_entry)
    for dk, dv in defs.items():
        if dv > 0:
            stats[dk] = dv
    return OfferItem(
        slot=slot_key,
        item_id=str(raw_entry.get("id") or ""),
        title=title,
        price_div=dval,
        price_text=pstr,
        whisper=str(raw_entry.get("whisper") or ""),
        hideout_token=str(raw_entry.get("hideout_token") or ""),
        trade_url=turl,
        mods=mods,
        stats=stats,
        free_sockets=free_socks,
        indexed=idx_iso,
        age_text=age_txt,
        age_hours=age_hrs,
        req_str=reqs["req_str"],
        req_dex=reqs["req_dex"],
        req_int=reqs["req_int"],
        req_lvl=reqs["req_lvl"],
    )


def compute_max_slot_div(
    budget_div: float,
    num_slots: int,
    mode: str,
    user_max_per_slot: float = 0.0,
) -> float:
    """Oblicza maksymalną cenę na pojedynczy slot w zapytaniu PoE 2 Trade (ochrona przed ofertami za mirrory)."""
    b = max(0.1, float(budget_div))
    if user_max_per_slot and float(user_max_per_slot) > 0:
        return max(0.1, round(min(b, float(user_max_per_slot)), 2))
    if mode in ("max_defense", "max_armour") and int(num_slots) >= 2:
        divisor = max(1.5, float(num_slots) * 0.45)
        cap = min(b, max(0.5, b / divisor))
        return max(0.1, round(cap, 2))
    return max(0.1, round(b, 2))


def build_slot_search_payload(
    slot_key: str,
    max_slot_div: float,
    stat_filters: list[tuple[str, float | None]] | None = None,
    player_stats: dict[str, float] | None = None,
    weight_group: dict | None = None,
    sort_by: str = "price",
    count_group: dict | None = None,
    non_unique: bool = False,
) -> dict:
    _lbl, cat = SLOT_DEFS.get(slot_key, ("Item", "accessory"))
    filters_arr = []
    not_filters = []
    for sid, mv in (stat_filters or []):
        if not sid:
            continue
        if sid.startswith("!"):
            real_sid = sid[1:].strip()
            if real_sid:
                n_entry: dict = {"id": real_sid}
                if mv is not None and mv > 1:
                    n_entry["value"] = {"min": mv}
                not_filters.append(n_entry)
            continue
        entry: dict = {"id": sid}
        if mv is not None:
            if sid.endswith(".stat_3639275092") and mv != 0:
                entry["value"] = {"max": -abs(mv)}
            else:
                entry["value"] = {"min": mv}
        filters_arr.append(entry)
    type_flts: dict = {"category": {"option": cat}}
    if non_unique:
        type_flts["rarity"] = {"option": "nonunique"}
    flt_dict: dict = {
        "type_filters": {"filters": type_flts},
        "trade_filters": {
            "filters": {
                "price": {"option": "divine", "max": max(0.1, round(float(max_slot_div), 2))}
            }
        },
    }
    req_flt: dict = {}
    for rk in ("str", "dex", "int"):
        rv = float((player_stats or {}).get(rk, 0) or 0)
        if rv > 0:
            req_flt[rk] = {"max": int(rv)}
    if req_flt and cat.startswith("armour."):
        flt_dict["req_filters"] = {"filters": req_flt}
    has_weight = bool(weight_group and weight_group.get("filters"))
    sort_obj: dict = {"price": "asc"}
    if cat.startswith("armour.") and sort_by in ("armour", "evasion", "armour_evasion", "es"):
        if sort_by == "armour":
            sort_obj = {"ar": "desc"}
            flt_dict.setdefault("equipment_filters", {"filters": {}})["filters"].setdefault("ar", {"min": 1})
        elif sort_by == "evasion":
            sort_obj = {"ev": "desc"}
            flt_dict.setdefault("equipment_filters", {"filters": {}})["filters"].setdefault("ev", {"min": 1})
        elif sort_by == "armour_evasion":
            sort_obj = {"ar": "desc"}
            flt_dict.setdefault("equipment_filters", {"filters": {}})["filters"].setdefault("es", {"max": 0})
        elif sort_by == "es":
            sort_obj = {"es": "desc"}
            flt_dict.setdefault("equipment_filters", {"filters": {}})["filters"].setdefault("es", {"min": 1})
    elif has_weight and sort_by in ("armour", "evasion", "armour_evasion", "es", "weight"):
        sort_obj = {"statgroup.0": "desc"}
    q: dict = {
        "query": {
            "status": {"option": "securable"},
            "filters": flt_dict,
        },
        "sort": sort_obj,
    }
    # Kolejność grup jest krytyczna: weight_group jako indeks 0 dla sortowania statgroup.0
    stats_groups: list[dict] = []
    if has_weight:
        stats_groups.append(weight_group)
    if filters_arr:
        stats_groups.append({"type": "and", "filters": filters_arr})
    if count_group and count_group.get("filters"):
        stats_groups.append(count_group)
    if not_filters:
        stats_groups.append({"type": "not", "filters": not_filters})
    if stats_groups:
        q["query"]["stats"] = stats_groups
    return q


def _compile_perk_regex(perk_text: str) -> tuple[re.Pattern[str] | None, bool, bool]:
    clean = re.sub(r"^\[[^\]]+\]\s*", "", str(perk_text or "")).strip()
    if not clean:
        return None, False, False
    low_clean = clean.lower()
    is_reduced = "reduced" in low_clean
    is_req_mod = "requirement" in low_clean
    placeholder = "__NUM__"
    pat = re.escape(clean.replace("#", placeholder))
    pat = pat.replace(re.escape(placeholder), r"([+-]?\d+(?:\.\d+)?)")
    pat = re.sub(r"\bleech\b", r"leech(?:es)?", pat, flags=re.I)
    if is_req_mod:
        pat = re.sub(r"\b(?:increased|reduced)\b", r"(?:increased|reduced)", pat, flags=re.I)
    pat = pat.replace(r"\+", r"\+?")
    return re.compile(pat, re.I), is_reduced, is_req_mod


def offer_perk_value(item: OfferItem, perk_text: str) -> float:
    """Zwraca zsumowaną wartość liczbową danego perka na jednym przedmiocie (0.0 jeśli brak)."""
    rx, is_reduced, _is_req_mod = _compile_perk_regex(perk_text)
    if rx is None:
        return 0.0
    total = 0.0
    for raw_mod in (item.mods or ()):
        mod_txt = _clean_poe2_mod_text(raw_mod)
        m = rx.search(mod_txt)
        if not m:
            continue
        nums = [float(g) for g in m.groups() if g is not None]
        if not nums:
            continue
        val = (sum(nums[:2]) / 2.0) if len(nums) >= 2 else (abs(nums[0]) if is_reduced else nums[0])
        total += val
    return total


def offer_matches_perk(item: OfferItem, perk_text: str, min_val: float | None = None) -> bool:
    """Sprawdza, czy oferta spełnia wybrany perk (np. 'Leech #% ... as Mana' -> 'Leeches 6.87% ... as Mana')."""
    rx, is_reduced, is_req_mod = _compile_perk_regex(perk_text)
    if rx is None:
        return False

    for raw_mod in (item.mods or ()):
        mod_txt = _clean_poe2_mod_text(raw_mod)
        m = rx.search(mod_txt)
        if not m:
            continue
        if min_val is None or float(min_val) == 0:
            return True
        nums = [float(g) for g in m.groups() if g is not None]
        if not nums:
            return True
        val = (sum(nums[:2]) / 2.0) if len(nums) >= 2 else (abs(nums[0]) if is_reduced else nums[0])
        mv = float(min_val)
        if is_req_mod and "reduced" in mod_txt.lower():
            if abs(val) + 1e-6 >= abs(mv):
                return True
        elif val + 1e-6 >= mv:
            return True
    return False


def diagnose_solver_failure(
    slot_offers: dict[str, list[OfferItem]],
    constraints: dict[str, float],
    max_budget_div: float,
    allow_rune_fill: bool = True,
    rune_res_value: float = 18.0,
    any_slot_perks: list[tuple[str, float | None]] | None = None,
    sum_perks: list[tuple[str, float]] | None = None,
    extra_free_sockets: int = 0,
) -> str:
    """Tworzy czytelną diagnozę, dlaczego solver nie znalazł żadnej kombinacji."""
    if not slot_offers:
        return "Brak pobranych ofert z PoE Trade."
    empty_slots = [SLOT_DEFS.get(s, (s, ""))[0] for s, items in slot_offers.items() if not items]
    if empty_slots:
        return f"Brak ofert spełniających filtry dla slotów: {', '.join(empty_slots)}."

    total_items = sum(len(items) for items in slot_offers.values())
    min_cost = sum(min(it.price_div for it in items) for items in slot_offers.values())
    if min_cost > max_budget_div + 1e-6:
        return (
            f"Najtańszy zestaw z pobranych {total_items} ofert kosztuje ok. {min_cost:.1f} div, "
            f"co przekracza budżet {max_budget_div:g} div. Zwiększ budżet lub obniż Max/slot."
        )

    ele_keys = ("fire_res", "cold_res", "light_res")
    base_socks = max(0, int(extra_free_sockets or 0))
    max_socks = base_socks + sum(max((it.free_sockets for it in items), default=0) for items in slot_offers.values())
    rune_bonus = (max_socks * rune_res_value) if allow_rune_fill else 0.0
    label_map = {k: lbl for k, lbl in CONSTRAINT_KEYS}

    shortfalls: list[str] = []
    for k, req_raw in constraints.items():
        req_v = float(req_raw or 0.0)
        if req_v <= 0:
            continue
        best_sum = sum(max((it.stats.get(k, 0.0) for it in items), default=0.0) for items in slot_offers.values())
        eff_max = best_sum + (rune_bonus if k in ele_keys else 0.0)
        if eff_max + 1e-6 < req_v:
            lbl = label_map.get(k, k)
            unit = "%" if k.endswith("_res") else ""
            if k in ele_keys and rune_bonus > 0:
                shortfalls.append(f"{lbl}: maks. {int(round(best_sum))}{unit} (+{int(round(rune_bonus))}{unit} z run) / wym. {int(round(req_v))}{unit}")
            else:
                shortfalls.append(f"{lbl}: maks. {int(round(best_sum))}{unit} / wym. {int(round(req_v))}{unit}")
    for disp, mv in (any_slot_perks or []):
        if not str(disp or "").strip():
            continue
        found = any(offer_matches_perk(it, disp, mv) for items in slot_offers.values() for it in items)
        if not found:
            shortfalls.append(f"{disp} (min. 1 slot): brak pasujących ofert")
    for disp, req_v in (sum_perks or []):
        if not str(disp or "").strip() or float(req_v or 0) <= 0:
            continue
        best_perk_sum = sum(max((offer_perk_value(it, disp) for it in items), default=0.0) for items in slot_offers.values())
        if best_perk_sum + 1e-6 < float(req_v):
            shortfalls.append(f"{disp} (suma łącznie): maks. {best_perk_sum:g} / wym. {float(req_v):g}")
    if shortfalls:
        return (
            f"W pobranych {total_items} ofertach nie da się uzbierać progów:\n• "
            + "\n• ".join(shortfalls)
            + "\nWskazówka: obniż brakujący próg, zwiększ Max/slot albo wyłącz część wymagań."
        )
    return (
        f"Pobrano {total_items} ofert (najtańsze od {min_cost:.1f} div), ale żaden zestaw nie domyka "
        f"wszystkich progów naraz w budżecie {max_budget_div:g} div. "
        f"Zwiększ budżet / Max/slot lub lekko obniż Chaos Res / Life."
    )


def solve_gear_combination(
    slot_offers: dict[str, list[OfferItem]],
    constraints: dict[str, float],
    max_budget_div: float,
    mode: str = "cheapest",
    top_k: int = 3,
    allow_rune_fill: bool = True,
    rune_res_value: float = 18.0,
    pinned_items: dict[str, OfferItem] | None = None,
    rejected_ids: set[str] | None = None,
    player_stats: dict[str, float] | None = None,
    skip_price_fixers: bool = False,
    defense_pref: str = "armour",
    any_slot_perks: list[tuple[str, float | None]] | None = None,
    sum_perks: list[tuple[str, float]] | None = None,
    extra_free_sockets: int = 0,
) -> list[SolverResult]:
    """
    Znajduje najlepsze kombinacje przedmiotów między slotami mieszczące się w budżecie
    i spełniające wszystkie wymagane progi (resy, life, spirit, atrybuty, puste sockety, wymagania itemów, perki 'min. 1 slot').
    """
    pinned = pinned_items or {}
    rejected = rejected_ids or set()
    pstats = player_stats or {}
    p_lvl = float(pstats.get("lvl", 0) or 0)
    filtered_offers: dict[str, list[OfferItem]] = {}
    for s, items in slot_offers.items():
        if s in pinned:
            filtered_offers[s] = [pinned[s]]
        else:
            avail = [
                it for it in items
                if not (it.item_id and it.item_id in rejected)
                and not (skip_price_fixers and it.price_fixer_warn)
                and not (p_lvl > 0 and it.req_lvl > p_lvl)
            ]
            if avail:
                filtered_offers[s] = avail

    slots = [s for s, items in filtered_offers.items() if items]
    if not slots:
        return []

    req_keys = [(k, float(v)) for k, v in constraints.items() if float(v or 0) > 0]
    ele_keys = ("fire_res", "cold_res", "light_res")
    ele_reqs = {k: float(constraints.get(k, 0.0) or 0.0) for k in ele_keys}

    if mode == "max_armour":
        mode = "max_defense"
        defense_pref = "armour"

    def _item_def_val(it: OfferItem) -> float:
        if defense_pref == "evasion":
            return it.stats.get("evasion", 0.0)
        if defense_pref == "armour_evasion":
            return it.stats.get("armour", 0.0) + it.stats.get("evasion", 0.0)
        if defense_pref == "es":
            return it.stats.get("es", 0.0)
        return it.stats.get("armour", 0.0)

    # Sortuj oferty w każdym slocie (max obrona -> malejąco po obronie; inaczej od najtańszej)
    if mode == "max_defense":
        ordered: list[tuple[str, list[OfferItem]]] = [
            (s, sorted(filtered_offers[s], key=lambda it: (-_item_def_val(it), it.price_div))) for s in slots
        ]
    else:
        ordered = [
            (s, sorted(filtered_offers[s], key=lambda it: it.price_div)) for s in slots
        ]
    n = len(ordered)

    any_perks = [(str(txt), mv) for txt, mv in (any_slot_perks or []) if str(txt or "").strip()]
    full_any_mask = (1 << len(any_perks)) - 1 if any_perks else 0
    cand_masks: list[list[int]] = []
    for _s, items in ordered:
        s_masks: list[int] = []
        for it in items:
            m = 0
            for p_idx, (ptxt, pmv) in enumerate(any_perks):
                if offer_matches_perk(it, ptxt, pmv):
                    m |= 1 << p_idx
            s_masks.append(m)
        cand_masks.append(s_masks)
    rem_any_mask = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        slot_or = 0
        for m in cand_masks[i]:
            slot_or |= m
        rem_any_mask[i] = rem_any_mask[i + 1] | slot_or

    s_perks = [(str(txt), float(mv)) for txt, mv in (sum_perks or []) if str(txt or "").strip() and float(mv or 0) > 0]
    cand_sum_vals: list[list[list[float]]] = []
    max_rem_sum_perks: list[list[float]] = [[0.0] * len(s_perks) for _ in range(n + 1)]
    if s_perks:
        for _s, items in ordered:
            s_vals: list[list[float]] = []
            for it in items:
                s_vals.append([offer_perk_value(it, ptxt) for ptxt, _pmv in s_perks])
            cand_sum_vals.append(s_vals)
        for i in range(n - 1, -1, -1):
            for p_idx in range(len(s_perks)):
                best_p = max(cand_sum_vals[i][c_idx][p_idx] for c_idx in range(len(ordered[i][1])))
                max_rem_sum_perks[i][p_idx] = max_rem_sum_perks[i + 1][p_idx] + best_p

    # Sufiksowe maksima statystyk, socketów i minima cen do przycinania branch-and-bound
    min_rem_cost = [0.0] * (n + 1)
    max_rem_stats: list[dict[str, float]] = [{k: 0.0 for k, _ in req_keys} for _ in range(n + 1)]
    max_rem_socks = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        items = ordered[i][1]
        min_rem_cost[i] = min_rem_cost[i + 1] + min(it.price_div for it in items)
        max_rem_socks[i] = max_rem_socks[i + 1] + max(it.free_sockets for it in items)
        for k, _ in req_keys:
            best_k = max(it.stats.get(k, 0.0) for it in items)
            max_rem_stats[i][k] = max_rem_stats[i + 1][k] + best_k

    solutions: list[SolverResult] = []
    chosen: dict[str, OfferItem] = {}
    used_ids: set[str] = set()
    cur_stats: dict[str, float] = {k: 0.0 for k, _ in req_keys}
    cur_sum_perks: list[float] = [0.0] * len(s_perks)
    deadline = time.monotonic() + 1.5

    def dfs(idx: int, cur_cost: float, cur_socks: int, cur_any_mask: int) -> None:
        if time.monotonic() > deadline:
            return
        if cur_cost + min_rem_cost[idx] > max_budget_div + 1e-9:
            return
        if full_any_mask and (cur_any_mask | rem_any_mask[idx]) != full_any_mask:
            return
        for p_idx, (_ptxt, req_sum) in enumerate(s_perks):
            if cur_sum_perks[p_idx] + max_rem_sum_perks[idx][p_idx] + 1e-6 < req_sum:
                return
        max_rune_bonus = ((cur_socks + max_rem_socks[idx]) * rune_res_value) if allow_rune_fill else 0.0
        for k, req_v in req_keys:
            bonus = max_rune_bonus if k in ele_keys else 0.0
            if cur_stats[k] + max_rem_stats[idx][k] + bonus + 1e-9 < req_v:
                return
        if allow_rune_fill and any(ele_reqs.values()):
            min_ele_deficit = sum(
                max(0.0, ele_reqs[ek] - (cur_stats.get(ek, 0.0) + max_rem_stats[idx].get(ek, 0.0)))
                for ek in ele_keys
                if ele_reqs[ek] > 0
            )
            if min_ele_deficit > max_rune_bonus + 1e-9:
                return
        if idx == n:
            if full_any_mask and cur_any_mask != full_any_mask:
                return
            if allow_rune_fill and any(ele_reqs.values()):
                final_deficit = sum(
                    max(0.0, ele_reqs[ek] - cur_stats.get(ek, 0.0))
                    for ek in ele_keys
                    if ele_reqs[ek] > 0
                )
                if final_deficit > cur_socks * rune_res_value + 1e-9:
                    return
            all_totals = {k: 0.0 for k, _ in CONSTRAINT_KEYS}
            dps_tot = 0.0
            for it in chosen.values():
                for k, v in it.stats.items():
                    if k == "dps_score":
                        dps_tot += v
                    else:
                        all_totals[k] = all_totals.get(k, 0.0) + v
            if pstats:
                tot_str = float(pstats.get("str", 0) or 0) + all_totals.get("str", 0.0)
                tot_dex = float(pstats.get("dex", 0) or 0) + all_totals.get("dex", 0.0)
                tot_int = float(pstats.get("int", 0) or 0) + all_totals.get("int", 0.0)
                if any(
                    (it.req_str > 0 and tot_str < it.req_str)
                    or (it.req_dex > 0 and tot_dex < it.req_dex)
                    or (it.req_int > 0 and tot_int < it.req_int)
                    for it in chosen.values()
                ):
                    return
            solutions.append(
                SolverResult(
                    items=dict(chosen),
                    total_div=cur_cost,
                    totals=all_totals,
                    dps_score=dps_tot,
                    free_sockets=cur_socks,
                )
            )
            return

        slot_name, candidates = ordered[idx]
        s_masks = cand_masks[idx]
        s_sums = cand_sum_vals[idx] if s_perks else None
        for c_idx, it in enumerate(candidates):
            if it.item_id and it.item_id in used_ids:
                continue
            chosen[slot_name] = it
            if it.item_id:
                used_ids.add(it.item_id)
            for k, _ in req_keys:
                cur_stats[k] += it.stats.get(k, 0.0)
            if s_sums is not None:
                c_sums = s_sums[c_idx]
                for p_idx in range(len(s_perks)):
                    cur_sum_perks[p_idx] += c_sums[p_idx]
            dfs(idx + 1, cur_cost + it.price_div, cur_socks + it.free_sockets, cur_any_mask | s_masks[c_idx])
            if s_sums is not None:
                c_sums = s_sums[c_idx]
                for p_idx in range(len(s_perks)):
                    cur_sum_perks[p_idx] -= c_sums[p_idx]
            for k, _ in req_keys:
                cur_stats[k] -= it.stats.get(k, 0.0)
            if it.item_id:
                used_ids.discard(it.item_id)
            chosen.pop(slot_name, None)
            if len(solutions) >= 1000 or time.monotonic() > deadline:
                return

    base_socks = max(0, int(extra_free_sockets or 0))
    dfs(0, 0.0, base_socks, 0)

    def _def_score(r: SolverResult) -> float:
        if defense_pref == "evasion":
            return r.totals.get("evasion", 0.0)
        if defense_pref == "armour_evasion":
            return r.totals.get("armour", 0.0) + r.totals.get("evasion", 0.0)
        if defense_pref == "es":
            return r.totals.get("es", 0.0)
        return r.totals.get("armour", 0.0)

    if mode == "max_defense":
        solutions.sort(key=lambda r: (-_def_score(r), -r.totals.get("life", 0.0), -r.dps_score, r.total_div))
    elif mode == "max_stats":
        solutions.sort(key=lambda r: (r.dps_score + sum(r.totals.values()), -r.total_div), reverse=True)
    else:
        solutions.sort(key=lambda r: (r.total_div, -(r.dps_score + sum(r.totals.values()))))
    return solutions[:top_k]


def solve_nearest_combination(
    slot_offers: dict[str, list[OfferItem]],
    constraints: dict[str, float],
    max_budget_div: float,
    allow_rune_fill: bool = True,
    rune_res_value: float = 18.0,
    pinned_items: dict[str, OfferItem] | None = None,
    rejected_ids: set[str] | None = None,
    player_stats: dict[str, float] | None = None,
    skip_price_fixers: bool = False,
    defense_pref: str = "armour",
    any_slot_perks: list[tuple[str, float | None]] | None = None,
    sum_perks: list[tuple[str, float]] | None = None,
    extra_free_sockets: int = 0,
) -> tuple[SolverResult | None, list[str]]:
    """
    Gdy brak zestawu spełniającego 100% progów, znajduje najbliższą kombinację metodą
    coordinate descent z 4 punktów startowych i zwraca (SolverResult, lista_braków).
    """
    pinned = pinned_items or {}
    rejected = rejected_ids or set()
    pstats = player_stats or {}
    p_lvl = float(pstats.get("lvl", 0) or 0)
    filtered: dict[str, list[OfferItem]] = {}
    for s, items in slot_offers.items():
        if s in pinned:
            filtered[s] = [pinned[s]]
        else:
            avail = [
                it for it in items
                if not (it.item_id and it.item_id in rejected)
                and not (skip_price_fixers and it.price_fixer_warn)
                and not (p_lvl > 0 and it.req_lvl > p_lvl)
            ]
            if avail:
                filtered[s] = avail
    slots = [s for s, items in filtered.items() if items]
    if not slots:
        return None, []

    ele_keys = ("fire_res", "cold_res", "light_res")
    req_items = [(k, float(v)) for k, v in constraints.items() if float(v or 0) > 0]
    any_perks = [(str(txt), mv) for txt, mv in (any_slot_perks or []) if str(txt or "").strip()]
    s_perks = [(str(txt), float(mv)) for txt, mv in (sum_perks or []) if str(txt or "").strip() and float(mv or 0) > 0]
    label_map = {k: lbl for k, lbl in CONSTRAINT_KEYS}

    def _def_val(it: OfferItem) -> float:
        if defense_pref == "evasion":
            return it.stats.get("evasion", 0.0)
        if defense_pref == "armour_evasion":
            return it.stats.get("armour", 0.0) + it.stats.get("evasion", 0.0)
        if defense_pref == "es":
            return it.stats.get("es", 0.0)
        return it.stats.get("armour", 0.0)

    def _score_combo(combo: dict[str, OfferItem]) -> tuple[float, float]:
        tot_cost = sum(it.price_div for it in combo.values())
        free_socks = max(0, int(extra_free_sockets or 0)) + sum(it.free_sockets for it in combo.values())
        totals: dict[str, float] = {}
        for it in combo.values():
            for k, v in it.stats.items():
                if k != "dps_score":
                    totals[k] = totals.get(k, 0.0) + v
        budget_over = max(0.0, tot_cost - max_budget_div)
        penalty = budget_over * 50.0
        rune_pool = (free_socks * rune_res_value) if allow_rune_fill else 0.0
        for k, req_v in req_items:
            def_v = max(0.0, req_v - totals.get(k, 0.0))
            if k in ele_keys and rune_pool > 0 and def_v > 0:
                used = min(def_v, rune_pool)
                def_v -= used
                rune_pool -= used
            if def_v > 0:
                penalty += def_v / max(10.0, req_v)
        for ptxt, pmv in any_perks:
            if not any(offer_matches_perk(it, ptxt, pmv) for it in combo.values()):
                penalty += 1.5
        for ptxt, req_sum in s_perks:
            cur_sum = sum(offer_perk_value(it, ptxt) for it in combo.values())
            if cur_sum + 1e-6 < req_sum:
                penalty += (req_sum - cur_sum) / max(1.0, req_sum)
        if pstats:
            tot_str = float(pstats.get("str", 0) or 0) + totals.get("str", 0.0)
            tot_dex = float(pstats.get("dex", 0) or 0) + totals.get("dex", 0.0)
            tot_int = float(pstats.get("int", 0) or 0) + totals.get("int", 0.0)
            for it in combo.values():
                if it.req_str > 0 and tot_str < it.req_str:
                    penalty += 1.0 + (it.req_str - tot_str) / max(1.0, it.req_str)
                if it.req_dex > 0 and tot_dex < it.req_dex:
                    penalty += 1.0 + (it.req_dex - tot_dex) / max(1.0, it.req_dex)
                if it.req_int > 0 and tot_int < it.req_int:
                    penalty += 1.0 + (it.req_int - tot_int) / max(1.0, it.req_int)
        return (penalty, tot_cost)

    seed_fns = (
        lambda it: (it.price_div,),
        lambda it: (-(it.stats.get("fire_res", 0.0) + it.stats.get("cold_res", 0.0) + it.stats.get("light_res", 0.0) + it.stats.get("chaos_res", 0.0) * 2.0), it.price_div),
        lambda it: (-(it.stats.get("life", 0.0) * 0.2 + it.stats.get("str", 0.0) + it.stats.get("dex", 0.0) + it.stats.get("int", 0.0) + it.stats.get("spirit", 0.0)), it.price_div),
        lambda it: (-_def_val(it), it.price_div),
    )
    best_combo: dict[str, OfferItem] | None = None
    best_score: tuple[float, float] = (float("inf"), float("inf"))
    for sfn in seed_fns:
        combo: dict[str, OfferItem] = {}
        used: set[str] = set()
        for sk in slots:
            cands = sorted(filtered[sk], key=sfn)
            picked = next((it for it in cands if not (it.item_id and it.item_id in used)), cands[0])
            combo[sk] = picked
            if picked.item_id:
                used.add(picked.item_id)
        cur_sc = _score_combo(combo)
        for _pass in range(3):
            improved = False
            for sk in slots:
                if sk in pinned or len(filtered[sk]) <= 1:
                    continue
                other_ids = {it.item_id for s2, it in combo.items() if s2 != sk and it.item_id}
                orig = combo[sk]
                for cand in filtered[sk]:
                    if cand.item_id and cand.item_id in other_ids:
                        continue
                    combo[sk] = cand
                    sc = _score_combo(combo)
                    if sc < cur_sc:
                        cur_sc = sc
                        orig = cand
                        improved = True
                combo[sk] = orig
            if not improved:
                break
        if cur_sc < best_score:
            best_score = cur_sc
            best_combo = dict(combo)

    if not best_combo:
        return None, []

    all_totals = {k: 0.0 for k, _ in CONSTRAINT_KEYS}
    dps_tot = 0.0
    tot_cost = 0.0
    free_socks = max(0, int(extra_free_sockets or 0))
    for it in best_combo.values():
        tot_cost += it.price_div
        free_socks += it.free_sockets
        for k, v in it.stats.items():
            if k == "dps_score":
                dps_tot += v
            else:
                all_totals[k] = all_totals.get(k, 0.0) + v

    shortfalls: list[str] = []
    if tot_cost > max_budget_div + 1e-6:
        shortfalls.append(f"Budżet: {tot_cost:.1f} / {max_budget_div:g} div (+{tot_cost - max_budget_div:.1f})")
    rune_pool = (free_socks * rune_res_value) if allow_rune_fill else 0.0
    for k, req_v in req_items:
        cur_v = all_totals.get(k, 0.0)
        def_v = max(0.0, req_v - cur_v)
        used_r = 0.0
        if k in ele_keys and rune_pool > 0 and def_v > 0:
            used_r = min(def_v, rune_pool)
            def_v -= used_r
            rune_pool -= used_r
        if def_v > 1e-6:
            lbl = label_map.get(k, k)
            unit = "%" if k.endswith("_res") else ""
            shortfalls.append(f"{lbl}: {int(round(cur_v + used_r))}{unit} / {int(round(req_v))}{unit} (-{int(round(def_v))}{unit})")
    for ptxt, pmv in any_perks:
        if not any(offer_matches_perk(it, ptxt, pmv) for it in best_combo.values()):
            shortfalls.append(f"{ptxt[:28]} (min. 1 slot): brak")
    for ptxt, req_sum in s_perks:
        cur_sum = sum(offer_perk_value(it, ptxt) for it in best_combo.values())
        if cur_sum + 1e-6 < req_sum:
            shortfalls.append(f"{ptxt[:28]} (suma): {cur_sum:g} / {req_sum:g} (-{req_sum - cur_sum:g})")

    return (
        SolverResult(
            items=best_combo,
            total_div=tot_cost,
            totals=all_totals,
            dps_score=dps_tot,
            free_sockets=free_socks,
        ),
        shortfalls,
    )


def compute_adaptive_weights(
    slot_offers: dict[str, list[OfferItem]],
    constraints: dict[str, float],
    nearest_result: SolverResult | None = None,
    allow_rune_fill: bool = True,
    rune_res_value: float = 18.0,
) -> tuple[dict[str, float], list[tuple[str, float]]]:
    """
    Oblicza adaptacyjne wagi dla PoE 2 Trade na podstawie rzadkości statu w pobranej puli
    oraz pozostałego deficytu z najbliższego zestawu. Zwraca (wagi, top_deficits).
    """
    base_map = {
        "fire_res": 1.0,
        "cold_res": 1.0,
        "light_res": 1.0,
        "chaos_res": 2.5,
        "life": 0.5,
        "str": 1.5,
        "dex": 1.5,
        "int": 1.5,
        "spirit": 2.0,
    }
    ele_keys = ("fire_res", "cold_res", "light_res")
    all_items = [it for items in slot_offers.values() for it in items]
    n_items = len(all_items)
    rune_pool = (nearest_result.free_sockets * rune_res_value) if (nearest_result is not None and allow_rune_fill) else 0.0

    weights: dict[str, float] = {}
    deficits: list[tuple[str, float]] = []
    rarity_rank: list[tuple[str, float]] = []
    for k, req_raw in constraints.items():
        req_v = float(req_raw or 0.0)
        if req_v <= 0 or k not in base_map:
            continue
        freq = (sum(1 for it in all_items if it.stats.get(k, 0.0) > 0.0) / n_items) if n_items > 0 else 0.0
        rarity_mult = min(3.5, max(1.0, 1.0 + (1.0 - freq) * 2.2))
        if nearest_result is not None:
            raw_def = max(0.0, req_v - nearest_result.totals.get(k, 0.0))
            if k in ele_keys and rune_pool > 0 and raw_def > 0:
                used = min(raw_def, rune_pool)
                raw_def -= used
                rune_pool -= used
            if raw_def > 1e-6:
                deficit_mult = min(3.5, 1.5 + (raw_def / max(10.0, req_v)) * 2.5)
                deficits.append((k, raw_def))
            else:
                deficit_mult = 0.75
        else:
            deficit_mult = 1.0
            rarity_rank.append((k, 1.0 - freq))
        weights[k] = round(base_map[k] * rarity_mult * deficit_mult, 2)

    if deficits:
        deficits.sort(key=lambda x: -x[1])
        return weights, deficits
    rarity_rank.sort(key=lambda x: -x[1])
    return weights, rarity_rank


def prune_slot_pool(
    items: list[OfferItem],
    weights: dict[str, float],
    max_keep: int = 100,
    defense_pref: str = "armour",
) -> list[OfferItem]:
    """Przycina dużą pulę ofert slotu zachowując najtańsze, najwyżej ważone i najlepsze obronowo."""
    if len(items) <= max_keep:
        return list(items)

    def _wscore(it: OfferItem) -> float:
        return sum(it.stats.get(k, 0.0) * w for k, w in weights.items())

    def _def_val(it: OfferItem) -> float:
        if defense_pref == "evasion":
            return it.stats.get("evasion", 0.0)
        if defense_pref == "armour_evasion":
            return it.stats.get("armour", 0.0) + it.stats.get("evasion", 0.0)
        if defense_pref == "es":
            return it.stats.get("es", 0.0)
        return it.stats.get("armour", 0.0)

    n_each = max(1, max_keep // 3)
    by_price = sorted(items, key=lambda it: it.price_div)
    by_weight = sorted(items, key=lambda it: (-_wscore(it), it.price_div))
    by_def = sorted(items, key=lambda it: (-_def_val(it), it.price_div))

    out: list[OfferItem] = []
    seen: set[str] = set()

    def _add(it: OfferItem) -> None:
        key = it.item_id or f"{it.title}|{it.price_div}"
        if key not in seen and len(out) < max_keep:
            seen.add(key)
            out.append(it)

    for bucket in (by_price[:n_each], by_weight[:n_each], by_def[:n_each]):
        for it in bucket:
            _add(it)
    for it in by_weight:
        if len(out) >= max_keep:
            break
        _add(it)
    return out


_POB_SLOT_MAP = {
    "Ring 1": "ring_1",
    "Ring 2": "ring_2",
    "Amulet": "amulet",
    "Belt": "belt",
    "Boots": "boots",
    "Gloves": "gloves",
    "Helmet": "helmet",
    "Body Armour": "body",
}


def parse_pob_xml_full(xml_path: str, max_bytes: int = 5 * 1024 * 1024) -> dict:
    """Odczytuje braki do capa 75% oraz statystyki obecnie założonych przedmiotów z PoB 2 (.xml)."""
    if os.path.getsize(xml_path) > max_bytes:
        raise ValueError("Plik PoB XML przekracza dopuszczalny rozmiar 5 MB.")
    tree = ET.parse(xml_path)
    root = tree.getroot()
    stats: dict[str, float] = {}
    for ps in root.findall(".//PlayerStat"):
        k = ps.attrib.get("stat")
        v = ps.attrib.get("value")
        if k and v is not None:
            try:
                stats[k] = float(v)
            except ValueError:
                pass
    gaps = {
        "fire_res": max(0.0, 75.0 - stats.get("FireResist", 75.0)),
        "cold_res": max(0.0, 75.0 - stats.get("ColdResist", 75.0)),
        "light_res": max(0.0, 75.0 - stats.get("LightningResist", 75.0)),
        "chaos_res": max(0.0, 75.0 - stats.get("ChaosResist", 75.0)),
        "life": 0.0,
        "spirit": 0.0,
        "str": 0.0,
        "dex": 0.0,
        "int": 0.0,
    }

    items_by_id: dict[str, list[str]] = {}
    for it_el in root.findall(".//Items/Item"):
        iid = it_el.attrib.get("id")
        if iid:
            lines = [ln.strip() for ln in (it_el.text or "").splitlines() if ln.strip()]
            items_by_id[iid] = lines

    equipped: dict[str, dict[str, float]] = {}
    for sl_el in root.findall(".//Items//Slot"):
        sname = sl_el.attrib.get("name", "")
        iid = sl_el.attrib.get("itemId", "")
        if sname in _POB_SLOT_MAP and iid in items_by_id:
            equipped[_POB_SLOT_MAP[sname]] = _extract_mod_stats(items_by_id[iid])

    build_el = root.find(".//Build")
    lvl = float(build_el.attrib.get("level", 0) or 0) if build_el is not None else 0.0
    player = {
        "lvl": lvl,
        "str": float(stats.get("Str", 0.0)),
        "dex": float(stats.get("Dex", 0.0)),
        "int": float(stats.get("Int", 0.0)),
    }
    return {"gaps": gaps, "equipped": equipped, "player": player}


def parse_clipboard_equipped_item(raw: str) -> tuple[str | None, dict[str, float]]:
    """Parsuje tekst Ctrl+C założonego przedmiotu i zwraca (slot_key, statystyki)."""
    from item_price_checker import parse_poe2_clipboard
    item = parse_poe2_clipboard(raw)
    if not item:
        return None, {}
    ic = item.item_class.lower()
    slot_key = None
    if "helmet" in ic:
        slot_key = "helmet"
    elif "amulet" in ic:
        slot_key = "amulet"
    elif "body" in ic:
        slot_key = "body"
    elif "belt" in ic:
        slot_key = "belt"
    elif "boot" in ic:
        slot_key = "boots"
    elif "glove" in ic:
        slot_key = "gloves"
    elif "ring" in ic:
        slot_key = "ring_1"
    mods = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    return slot_key, _extract_mod_stats(mods)


def compute_effective_constraints(
    base_gaps: dict[str, float],
    equipped_by_slot: dict[str, dict[str, float]],
    replaced_slots: list[str],
    include_replaced: bool = True,
) -> dict[str, float]:
    """Dolicza statystyki zdejmowanych przedmiotów do braków bazowych."""
    out = {k: float(base_gaps.get(k, 0.0)) for k, _ in CONSTRAINT_KEYS}
    if include_replaced:
        for skey in replaced_slots:
            eq = equipped_by_slot.get(skey) or {}
            for k, _ in CONSTRAINT_KEYS:
                out[k] += float(eq.get(k, 0.0))
    return out


def parse_pob_xml_gaps(xml_path: str) -> dict[str, float]:
    """Zwraca braki odporności do capa 75% z pliku PoB 2 (.xml)."""
    return parse_pob_xml_full(xml_path)["gaps"]
