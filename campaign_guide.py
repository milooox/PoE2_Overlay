import json
import os
import re


ACT_ORDER = ["1", "2", "3", "4", "10", "11"]
ACT_LABELS = {
    "1": "Akt 1",
    "2": "Akt 2",
    "3": "Akt 3",
    "4": "Akt 4",
    "10": "Akt 5 (Oriath)",
    "11": "Akt 6 (Dream)",
}


def _norm_area(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


class CampaignGuide:
    """Stan i logika poradnika kampanii PoE 2 oparta o dane z poe2way.com."""

    def __init__(self, json_path: str, act_id: str = "1", step_idx: int = 0) -> None:
        self.json_path = json_path
        self.acts: dict[str, list[dict]] = {}
        self.load()
        self.act_id = str(act_id) if str(act_id) in self.acts else (ACT_ORDER[0] if ACT_ORDER[0] in self.acts else next(iter(self.acts), "1"))
        self.step_idx = max(0, min(int(step_idx), max(0, len(self.acts.get(self.act_id, [])) - 1)))

    def load(self) -> None:
        if os.path.isfile(self.json_path):
            with open(self.json_path, "r", encoding="utf-8") as f:
                self.acts = json.load(f)
        else:
            self.acts = {}

    def available_acts(self) -> list[str]:
        ordered = [a for a in ACT_ORDER if a in self.acts]
        for a in self.acts:
            if a not in ordered:
                ordered.append(a)
        return ordered

    def current_steps(self) -> list[dict]:
        return self.acts.get(self.act_id, [])

    def current_step(self) -> dict | None:
        steps = self.current_steps()
        if not steps:
            return None
        idx = max(0, min(self.step_idx, len(steps) - 1))
        return steps[idx]

    def set_act(self, act_id: str, step_idx: int = 0) -> None:
        if str(act_id) in self.acts:
            self.act_id = str(act_id)
            steps = self.current_steps()
            self.step_idx = max(0, min(int(step_idx), max(0, len(steps) - 1)))

    def prev_step(self) -> dict | None:
        if self.step_idx > 0:
            self.step_idx -= 1
        else:
            avail = self.available_acts()
            if self.act_id in avail:
                pos = avail.index(self.act_id)
                if pos > 0:
                    self.act_id = avail[pos - 1]
                    self.step_idx = max(0, len(self.current_steps()) - 1)
        return self.current_step()

    def next_step(self) -> dict | None:
        steps = self.current_steps()
        if self.step_idx + 1 < len(steps):
            self.step_idx += 1
        else:
            avail = self.available_acts()
            if self.act_id in avail:
                pos = avail.index(self.act_id)
                if pos + 1 < len(avail):
                    self.act_id = avail[pos + 1]
                    self.step_idx = 0
        return self.current_step()

    def on_area_entered(self, area_name: str) -> dict | None:
        """Automatycznie przeskakuje do kroku odpowiadającego strefie z Client.txt."""
        target = _norm_area(area_name)
        if not target:
            return None
        # 1. Szukaj w bieżącym akcie od aktualnego kroku w przód, potem od początku bieżącego aktu
        steps = self.current_steps()
        for idx in range(self.step_idx, len(steps)):
            if _norm_area(steps[idx].get("area", "")) == target:
                self.step_idx = idx
                return steps[idx]
        for idx in range(0, self.step_idx):
            if _norm_area(steps[idx].get("area", "")) == target:
                self.step_idx = idx
                return steps[idx]
        # 2. Szukaj w pozostałych aktach (np. po wejściu do nowego aktu)
        for act in self.available_acts():
            if act == self.act_id:
                continue
            ast = self.acts[act]
            for idx, st in enumerate(ast):
                if _norm_area(st.get("area", "")) == target:
                    self.act_id = act
                    self.step_idx = idx
                    return st
        return None
