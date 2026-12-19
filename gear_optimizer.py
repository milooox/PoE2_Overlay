"""Multi-Slot Gear Optimizer (Constraint Solver) + Live Stat Picker + PoB XML importer."""
from __future__ import annotations

import datetime
import os
import re
import statistics
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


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


def search_stat_options(stat_db, query: str, limit: int = 35) -> list[tuple[str, str]]:
    """
    Zwraca listę (stat_id, display_text) pasującą do wpisanego tekstu (multi-word substring).
    Gdy lista zawęża się w czasie rzeczywistym, duplikaty tekstu są pomijane.
    """
    tokens = [t.lower() for t in re.split(r"\s+", query.strip()) if t]
    seen_txt: set[str] = set()
    out: list[tuple[str, str]] = []
    entries = getattr(stat_db, "entries", []) or []
    for _norm, sid, raw_txt, grp in entries:
        low = raw_txt.lower()
        if tokens and not all(tok in low for tok in tokens):
            continue
        disp = f"[{grp}] {raw_txt}" if grp and grp != "explicit" else raw_txt
        if disp in seen_txt:
            continue
        seen_txt.add(disp)
        out.append((sid, disp))
        if len(out) >= limit:
            break
    return out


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
        stats=_extract_mod_stats(mods),
        free_sockets=free_socks,
        indexed=idx_iso,
        age_text=age_txt,
        age_hours=age_hrs,
        req_str=reqs["req_str"],
        req_dex=reqs["req_dex"],
        req_int=reqs["req_int"],
        req_lvl=reqs["req_lvl"],
    )


def build_slot_search_payload(
    slot_key: str,
    max_slot_div: float,
    stat_filters: list[tuple[str, float | None]] | None = None,
) -> dict:
    _lbl, cat = SLOT_DEFS.get(slot_key, ("Item", "accessory"))
    filters_arr = []
    for sid, mv in (stat_filters or []):
        entry: dict = {"id": sid}
        if mv is not None:
            entry["value"] = {"min": mv}
        filters_arr.append(entry)
    q: dict = {
        "query": {
            "status": {"option": "securable"},
            "filters": {
                "type_filters": {"filters": {"category": {"option": cat}}},
                "trade_filters": {
                    "filters": {
                        "price": {"option": "divine", "max": max(0.1, round(float(max_slot_div), 2))}
                    }
                },
            },
        },
        "sort": {"price": "asc"},
    }
    if filters_arr:
        q["query"]["stats"] = [{"type": "and", "filters": filters_arr}]
    return q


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
) -> list[SolverResult]:
    """
    Znajduje najlepsze kombinacje przedmiotów między slotami mieszczące się w budżecie
    i spełniające wszystkie wymagane progi (resy, life, spirit, atrybuty, puste sockety, wymagania itemów).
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

    # Sortuj oferty w każdym slocie od najtańszej (dla szybkiego przycinania)
    ordered: list[tuple[str, list[OfferItem]]] = [
        (s, sorted(filtered_offers[s], key=lambda it: it.price_div)) for s in slots
    ]
    n = len(ordered)

    # Sufiksowe maksima statystyk, socketów i minima cen do przycinania branch-and-bound
    min_rem_cost = [0.0] * (n + 1)
    max_rem_stats: list[dict[str, float]] = [{k: 0.0 for k, _ in req_keys} for _ in range(n + 1)]
    max_rem_socks = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        items = ordered[i][1]
        min_rem_cost[i] = min_rem_cost[i + 1] + items[0].price_div
        max_rem_socks[i] = max_rem_socks[i + 1] + max(it.free_sockets for it in items)
        for k, _ in req_keys:
            best_k = max(it.stats.get(k, 0.0) for it in items)
            max_rem_stats[i][k] = max_rem_stats[i + 1][k] + best_k

    solutions: list[SolverResult] = []
    chosen: dict[str, OfferItem] = {}
    used_ids: set[str] = set()
    cur_stats: dict[str, float] = {k: 0.0 for k, _ in req_keys}

    def dfs(idx: int, cur_cost: float, cur_socks: int) -> None:
        if cur_cost + min_rem_cost[idx] > max_budget_div + 1e-9:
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
        for it in candidates:
            if it.item_id and it.item_id in used_ids:
                continue
            chosen[slot_name] = it
            if it.item_id:
                used_ids.add(it.item_id)
            for k, _ in req_keys:
                cur_stats[k] += it.stats.get(k, 0.0)
            dfs(idx + 1, cur_cost + it.price_div, cur_socks + it.free_sockets)
            for k, _ in req_keys:
                cur_stats[k] -= it.stats.get(k, 0.0)
            if it.item_id:
                used_ids.discard(it.item_id)
            chosen.pop(slot_name, None)
            if len(solutions) >= 250:
                return

    dfs(0, 0.0, 0)
    if mode == "max_stats":
        solutions.sort(key=lambda r: (r.dps_score + sum(r.totals.values()), -r.total_div), reverse=True)
    else:
        solutions.sort(key=lambda r: (r.total_div, -(r.dps_score + sum(r.totals.values()))))
    return solutions[:top_k]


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
