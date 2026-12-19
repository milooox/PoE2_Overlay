# PoE2 Helper

Modularna aplikacja pomocnicza do **Path of Exile 2**:
- **🎯 Frenzy Overlay** — przezroczysta nakładka (click-through) przenosząca licznik Frenzy Charge na środek ekranu.
- **🖱️ Myszka PoE 2** — opcjonalne trzymanie `MMB` -> auto-klik (`LPM` / `PPM` / `LPM + PPM`), aktywne wyłącznie w oknie gry.
- **🧭 Ekspedycja & PoE Trade** — skaner *Runeshape Combinations* (30+ wbudowanych wzorców run z pergaminu), wycena na żywo z `poe.ninja` i PoE Trade, szybki Price Check ze schowka (`Alt+F`) oraz **Gear Optimizer** (wyszukiwarka ulepszeń z filtrami PoE Trade i teleportem do Hideoutu).
- **📦 Stash & Zrzut EQ** — szybki skaner zakładek Stasha (`F7`) z wyceną przez `poe.ninja` + kolejką PoE Trade w tle (obsługa `429`) oraz zrzut ekwipunku do Stasha (`F6`) z wykluczaniem wybranych slotów.
- **🎛️ Filtry** — instalacja jednym kliknięciem filtrów (`momomo_casino.filter`, `uber_casino.filter`) wraz z dźwiękami `.mp3` do folderu PoE 2.
- **🗺️ Kampania & Tracker Map** — wbudowany poradnik wszystkich aktów (dane z `poe2way.com`) z klikalną checklistą, śledzeniem `Client.txt`, opcjonalnym OCR Quest Trackera oraz **Trackerem Map** (czas na mapie + zdobyty EXP w powiadomieniu w prawym górnym rogu).
- **🔄 Auto-aktualizacja** — pobieranie nowych wydań z GitHub Releases jednym kliknięciem.

## Struktura i testy
Opis modułów i zasad rozwoju znajduje się w [AGENTS.md](AGENTS.md).
Testy jednostkowe:
```powershell
python -m unittest discover -s tests -v
```
