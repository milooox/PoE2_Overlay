"""Multi-Slot Gear Optimizer (Constraint Solver) + Live Stat Picker + PoB XML importer."""
from __future__ import annotations

import re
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


@dataclass
class SolverResult:
    items: dict[str, OfferItem]
    total_div: float
    totals: dict[str, float]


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


def _extract_mod_stats(mods: list[str]) -> dict[str, float]:
    st: dict[str, float] = {k: 0.0 for k, _lbl in CONSTRAINT_KEYS}
    for line in mods:
        t = line.strip()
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
        mods.extend(str(m) for m in (raw_entry.get(k) or []))
    name = str(raw_entry.get("name") or "").strip()
    base = str(raw_entry.get("baseType") or raw_entry.get("typeLine") or "").strip()
    title = f"{name} ({base})" if name and base else (name or base or "Przedmiot")
    qid = str(raw_entry.get("query_id") or "").strip()
    turl = f"https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast/{qid}" if qid else ""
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
) -> list[SolverResult]:
    """
    Znajduje najlepsze kombinacje przedmiotów między slotami mieszczące się w budżecie
    i spełniające wszystkie wymagane progi (resy, life, spirit, atrybuty).
    """
    slots = [s for s, items in slot_offers.items() if items]
    if not slots:
        return []

    req_keys = [(k, float(v)) for k, v in constraints.items() if float(v or 0) > 0]

    # Sortuj oferty w każdym slocie od najtańszej (dla szybkiego przycinania)
    ordered: list[tuple[str, list[OfferItem]]] = [
        (s, sorted(slot_offers[s], key=lambda it: it.price_div)) for s in slots
    ]
    n = len(ordered)

    # Sufiksowe maksima statystyk i minima cen do przycinania branch-and-bound
    min_rem_cost = [0.0] * (n + 1)
    max_rem_stats: list[dict[str, float]] = [{k: 0.0 for k, _ in req_keys} for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        items = ordered[i][1]
        min_rem_cost[i] = min_rem_cost[i + 1] + items[0].price_div
        for k, _ in req_keys:
            best_k = max(it.stats.get(k, 0.0) for it in items)
            max_rem_stats[i][k] = max_rem_stats[i + 1][k] + best_k

    solutions: list[SolverResult] = []
    chosen: dict[str, OfferItem] = {}
    used_ids: set[str] = set()
    cur_stats: dict[str, float] = {k: 0.0 for k, _ in req_keys}

    def dfs(idx: int, cur_cost: float) -> None:
        if cur_cost + min_rem_cost[idx] > max_budget_div + 1e-9:
            return
        for k, req_v in req_keys:
            if cur_stats[k] + max_rem_stats[idx][k] + 1e-9 < req_v:
                return
        if idx == n:
            all_totals = {k: 0.0 for k, _ in CONSTRAINT_KEYS}
            for it in chosen.values():
                for k, v in it.stats.items():
                    all_totals[k] = all_totals.get(k, 0.0) + v
            solutions.append(SolverResult(items=dict(chosen), total_div=cur_cost, totals=all_totals))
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
            dfs(idx + 1, cur_cost + it.price_div)
            for k, _ in req_keys:
                cur_stats[k] -= it.stats.get(k, 0.0)
            if it.item_id:
                used_ids.discard(it.item_id)
            chosen.pop(slot_name, None)
            if len(solutions) >= 250:
                return

    dfs(0, 0.0)
    if mode == "max_stats":
        solutions.sort(key=lambda r: (sum(r.totals.values()), -r.total_div), reverse=True)
    else:
        solutions.sort(key=lambda r: (r.total_div, -sum(r.totals.values())))
    return solutions[:top_k]


def parse_pob_xml_gaps(xml_path: str) -> dict[str, float]:
    """Odczytuje statystyki postaci z pliku PoB 2 (.xml) i zwraca braki do capa 75% resów."""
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
    return {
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
