import re


_STOPWORDS = {
    "speak", "talk", "to", "travel", "enter", "find", "and", "activate",
    "defeat", "slay", "the", "of", "in", "at", "for", "with", "optional",
    "receive", "from", "return", "town", "portal", "wp", "check", "chest",
}


def extract_keywords(subtask: str) -> list[str]:
    """Wyciąga znaczące słowa kluczowe (np. imiona bossów, NPC, nazwy obiektów) z opisu pod-zadania."""
    clean = re.sub(r"\([^)]*\)", " ", subtask)
    words = re.findall(r"[A-Za-z]{4,}", clean.lower())
    return [w for w in words if w not in _STOPWORDS]


class QuestOcrTracker:
    """
    Opcjonalny tracker postępu z Quest Trackera gry (OCR prawej krawędzi ekranu).
    Śledzi frazy widziane w Quest Trackerze: gdy cel dla pod-zadania był widoczny,
    a następnie zniknął (albo pojawiło się 'complete'/'return'), odhacza pod-zadanie.
    """

    def __init__(self) -> None:
        self.seen_subtasks: set[str] = set()

    def reset(self) -> None:
        self.seen_subtasks.clear()

    def process_ocr_lines(self, lines: list[str], guide) -> list[str]:
        st = guide.current_step()
        if not st or not lines:
            return []
        full_text = " ".join(lines).lower()
        checked: list[str] = []

        for idx, sub in enumerate(guide.subtasks_for_step(st)):
            if guide.is_subtask_done(st, idx):
                continue
            kws = extract_keywords(sub)
            if not kws:
                continue
            key = guide.subtask_key(st, idx)
            matched_now = any(kw in full_text for kw in kws)
            if matched_now:
                self.seen_subtasks.add(key)
                # Jeśli w tej samej linii pojawia się 'complete', odhaczamy od razu
                for ln in lines:
                    ln_l = ln.lower()
                    if "complete" in ln_l and any(kw in ln_l for kw in kws):
                        guide.mark_subtask_done(st, idx)
                        checked.append(sub)
                        break
            elif key in self.seen_subtasks:
                # Cel był widoczny na ekranie i zniknął z Quest Trackera -> ukończony
                guide.mark_subtask_done(st, idx)
                self.seen_subtasks.discard(key)
                checked.append(sub)
        return checked
