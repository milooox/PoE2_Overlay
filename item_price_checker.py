import re
from dataclasses import dataclass, field


@dataclass
class ParsedMod:
    raw: str
    section: str  # "implicit", "rune", "enchant", "explicit"
    template: str
    values: list[float] = field(default_factory=list)
    selected: bool = False
    min_val: float | None = None
    stat_id: str | None = None


@dataclass
class ParsedItem:
    rarity: str = "Rare"
    name: str = ""
    base_type: str = ""
    item_class: str = ""
    item_level: int = 0
    quality: int = 0
    gem_level: int = 0
    waystone_tier: int = 0
    corrupted: bool = False
    mods: list[ParsedMod] = field(default_factory=list)
    raw_text: str = ""


_HIGH_VALUE_PATTERNS = (
    "maximum life",
    "maximum energy shield",
    "maximum mana",
    "spirit",
    "movement speed",
    "level of all",
    "to all elemental resistances",
    "fire resistance",
    "cold resistance",
    "lightning resistance",
    "chaos resistance",
    "attack speed",
    "cast speed",
    "critical hit chance",
    "critical damage bonus",
    "increased physical damage",
    "adds ",
    "rarity of items found",
    "all attributes",
    "strength",
    "dexterity",
    "intelligence",
)


def normalize_mod_template(line: str) -> tuple[str, list[float]]:
    """Zamienia liczby w opisie moda na '#' (usuwając zakresy typu (35-39) z Alt+Ctrl+C) i zwraca (szablon_lowercase, lista_liczb)."""
    clean = re.sub(r"\s*\((?:implicit|rune|enchant|fractured|desecrated|augmented|unmet)\)\s*$", "", line.strip(), flags=re.IGNORECASE)
    # Usuń zakresy rolli z zaawansowanego opisu PoE 2, np. "39(35-39)%" -> "39%"
    clean = re.sub(r"\(\s*[+-]?\d+(?:\.\d+)?\s*-\s*[+-]?\d+(?:\.\d+)?\s*\)", "", clean)
    nums: list[float] = []

    def _repl(m: re.Match) -> str:
        try:
            nums.append(float(m.group(0)))
        except ValueError:
            pass
        return "#"

    tmpl = re.sub(r"[+-]?\d+(?:\.\d+)?", _repl, clean)
    tmpl = re.sub(r"\s+", " ", tmpl).strip().lower()
    return tmpl, nums


def is_high_value_mod(raw_mod: str) -> bool:
    low = raw_mod.lower()
    return any(p in low for p in _HIGH_VALUE_PATTERNS)


def parse_poe2_clipboard(text: str) -> ParsedItem | None:
    """Parsuje tekst przedmiotu skopiowany przez Ctrl+C w Path of Exile 2."""
    if not text or "Rarity:" not in text:
        return None
    sections = [s.strip() for s in re.split(r"-{4,}", text.replace("\r\n", "\n")) if s.strip()]
    if not sections:
        return None

    item = ParsedItem(raw_text=text)
    header_lines = [ln.strip() for ln in sections[0].splitlines() if ln.strip()]
    name_lines: list[str] = []
    for ln in header_lines:
        if ln.startswith("Item Class:"):
            item.item_class = ln.split(":", 1)[1].strip()
        elif ln.startswith("Rarity:"):
            item.rarity = ln.split(":", 1)[1].strip()
        elif not ln.startswith("--------"):
            name_lines.append(ln)

    if len(name_lines) >= 2:
        item.name = name_lines[0]
        item.base_type = name_lines[1]
    elif len(name_lines) == 1:
        item.name = name_lines[0]
        item.base_type = name_lines[0]

    # Przejdź przez pozostałe sekcje (właściwości, ilvl, mody)
    for sec in sections[1:]:
        lines = [ln.strip() for ln in sec.splitlines() if ln.strip()]
        if not lines:
            continue
        if len(lines) == 1 and lines[0].lower() == "corrupted":
            item.corrupted = True
            continue
        # Sekcja właściwości / wymagań / ilvl
        if lines[0].startswith(("Requirements:", "Requires:")):
            continue
        is_meta = False
        for ln in lines:
            if ln.startswith("Item Level:"):
                m = re.search(r"\d+", ln)
                if m:
                    item.item_level = int(m.group(0))
                is_meta = True
            elif ln.startswith("Quality:"):
                m = re.search(r"\d+", ln)
                if m:
                    item.quality = int(m.group(0))
                is_meta = True
            elif ln.startswith("Level:") and "Gem" in item.item_class:
                m = re.search(r"\d+", ln)
                if m:
                    item.gem_level = int(m.group(0))
                is_meta = True
            elif ln.startswith("Waystone Tier:"):
                m = re.search(r"\d+", ln)
                if m:
                    item.waystone_tier = int(m.group(0))
                is_meta = True
            elif ln.startswith(("Requires:", "Requirements:", "Sockets:", "Armour:", "Evasion Rating:", "Energy Shield:", "Physical Damage:", "Elemental Damage:", "Critical Hit Chance:", "Attacks per Second:", "Reload Time:", "Stack Size:", "Str:", "Dex:", "Int:")):
                is_meta = True
        if is_meta:
            continue

        # Ignoruj flavor text na Unikach (ostatnia sekcja bez liczb i tagów, gdy mamy już mody lub po Corrupted)
        if item.rarity.lower() == "unique" and all(not re.search(r"\d", ln) for ln in lines) and len(lines) <= 4 and sec == sections[-1]:
            continue

        for ln in lines:
            if ln.startswith("{") and ln.endswith("}"):
                continue
            if ln.startswith("Place into ") or ln.startswith("Right click "):
                continue
            low = ln.lower()
            sec_kind = "explicit"
            if "(implicit)" in low:
                sec_kind = "implicit"
            elif "(rune)" in low:
                sec_kind = "rune"
            elif "(enchant)" in low:
                sec_kind = "enchant"
            tmpl, vals = normalize_mod_template(ln)
            ic_low = item.item_class.lower()
            sel = (is_high_value_mod(ln) or "jewel" in ic_low or "tablet" in ic_low) and sec_kind == "explicit"
            if vals:
                v0 = vals[0]
                if "level of" in low or (v0 <= 5 and v0 == int(v0)):
                    min_v = float(int(v0))
                else:
                    min_v = round(v0 * 0.85, 1)
                    if min_v == int(min_v):
                        min_v = float(int(min_v))
            else:
                min_v = None
            item.mods.append(ParsedMod(
                raw=re.sub(r"\(\s*[+-]?\d+(?:\.\d+)?\s*-\s*[+-]?\d+(?:\.\d+)?\s*\)", "", ln),
                section=sec_kind,
                template=tmpl,
                values=vals,
                selected=sel,
                min_val=min_v,
            ))

    return item


class StatDatabase:
    """Mapuje znormalizowane teksty modyfikatorów na oficjalne stat_id z PoE 2 Trade."""

    def __init__(self) -> None:
        # (section_or_any, normalized_template) -> stat_id
        self._by_sec: dict[tuple[str, str], str] = {}
        self._any: dict[str, str] = {}
        self.entries: list[tuple[str, str, str, str]] = []
        self.loaded = False

    def load_from_trade_json(self, data: dict) -> int:
        by_sec: dict[tuple[str, str], str] = {}
        any_map: dict[str, str] = {}
        raw_entries: list[tuple[str, str, str, str]] = []
        for group in data.get("result", []):
            grp_id = str(group.get("id", "")).lower()
            for entry in group.get("entries", []):
                sid = entry.get("id")
                txt = entry.get("text")
                if not sid or not txt:
                    continue
                tmpl, _ = normalize_mod_template(txt)
                raw_entries.append((tmpl, sid, txt, grp_id))
                # Również wersja bez '+' przed '#'
                tmpl_no_plus = tmpl.replace("+#", "#")
                for t in (tmpl, tmpl_no_plus):
                    by_sec.setdefault((grp_id, t), sid)
                    any_map.setdefault(t, sid)
        self._by_sec = by_sec
        self._any = any_map
        self.entries = raw_entries
        self.loaded = bool(any_map)
        return len(any_map)

    def match_mod(self, mod: ParsedMod) -> str | None:
        t1 = mod.template
        t2 = t1.replace("+#", "#")
        t3 = re.sub(r"^#", "+#", t1) if t1.startswith("#") else t1
        for t in (t1, t2, t3):
            sid = self._by_sec.get((mod.section, t)) or self._any.get(t)
            if sid:
                mod.stat_id = sid
                return sid
        return None


_ITEM_CLASS_TO_TRADE_CAT = {
    "amulets": "accessory.amulet",
    "rings": "accessory.ring",
    "belts": "accessory.belt",
    "boots": "armour.boots",
    "gloves": "armour.gloves",
    "helmets": "armour.helmet",
    "body armours": "armour.chest",
    "shields": "armour.shield",
    "focus": "armour.focus",
    "quivers": "armour.quiver",
    "bows": "weapon.bow",
    "crossbows": "weapon.crossbow",
    "quarterstaves": "weapon.warstaff",
    "staves": "weapon.staff",
    "wands": "weapon.wand",
    "sceptres": "weapon.sceptre",
    "one hand maces": "weapon.onemace",
    "two hand maces": "weapon.twomace",
    "spears": "weapon.spear",
    "jewels": "jewel",
}


def build_trade_query(item: ParsedItem, stat_filters: list[tuple[str, float | None]]) -> dict:
    """Buduje payload JSON dla POST /api/trade2/search/poe2/..."""
    q: dict = {
        "status": {"option": "available"},
        "stats": [{"type": "and", "filters": []}],
    }
    rl = item.rarity.lower()
    cat_opt = _ITEM_CLASS_TO_TRADE_CAT.get(item.item_class.lower().strip())
    if rl == "unique" and item.name:
        q["name"] = item.name
        if item.base_type and item.base_type != item.name:
            q["type"] = item.base_type
    elif "gem" in item.item_class.lower():
        q["type"] = item.base_type or item.name
        if item.gem_level > 0:
            q["filters"] = {"misc_filters": {"filters": {"gem_level": {"min": item.gem_level}}}}
    elif rl in ("currency", "normal") and not stat_filters:
        q["term"] = item.base_type or item.name
    elif cat_opt:
        q["filters"] = {"type_filters": {"filters": {"category": {"option": cat_opt}}}}

    for sid, min_v in stat_filters:
        if not sid:
            continue
        f_obj: dict = {"id": sid}
        if min_v is not None:
            f_obj["value"] = {"min": min_v}
        q["stats"][0]["filters"].append(f_obj)

    return {"query": q, "sort": {"price": "asc"}}
