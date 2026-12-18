# PoE2 Helper

Modularna aplikacja pomocnicza do **Path of Exile 2**:
- **🎯 Frenzy Overlay** — przezroczysta nakładka (click-through) przenosząca licznik Frenzy Charge na środek ekranu.
- **🖱️ Myszka PoE 2** — mapowanie rolki góra/dół -> klik (`1:1`) oraz opcjonalne trzymanie `MMB` -> auto-klik, aktywne wyłącznie w oknie gry.
- **🧭 Ekspedycja & PoE Trade** — skaner *Runeshape Combinations* (30+ wbudowanych wzorców run z pergaminu), wycena na żywo z `poe.ninja` i PoE Trade.
- **🎛️ Filtry** — instalacja jednym kliknięciem filtrów (`momomo_casino.filter`, `uber_casino.filter`) wraz z dźwiękami `.mp3` do folderu PoE 2.
- **🗺️ Kampania** — wbudowany poradnik wszystkich aktów (dane z `poe2way.com`) z klikalną checklistą pod-zadań, nieinwazyjnym śledzeniem stref i dialogów NPC z `Client.txt` oraz opcjonalnym odhaczaniem z Quest Trackera (OCR).
- **🔄 Auto-aktualizacja** — pobieranie nowych wydań z GitHub Releases jednym kliknięciem.

## Struktura i testy
Opis modułów i zasad rozwoju znajduje się w [AGENTS.md](AGENTS.md).
Testy jednostkowe:
```powershell
python -m unittest discover -s tests -v
```
