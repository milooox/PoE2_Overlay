# PoE2 Helper (Frenzy + Ekspedycja + Runy + PoE Trade)

Aplikacja pomocnicza do Path of Exile 2:
- **Frenzy Overlay** — przezroczysta nakładka (click-through) przenosząca licznik Frenzy Charge na środek ekranu.
- **Ekspedycja & PoE Trade** — skaner *Runeshape Combinations* z wyceną na żywo z `poe.ninja` (co 15 min) oraz automatycznym sprawdzaniem przedmiotów na PoE Trade (przez wbudowane okno Edge WebView2).
- **Auto-aktualizacja z GitHuba** — przycisk **🔄 Aktualizuj** w oknie aplikacji.

---

## Dla kolegi (instalacja i aktualizacja)
1. Pobierz plik **`PoE2_Helper.zip`** z zakładki **Releases** na GitHubie i rozpakuj do wybranego folderu.
2. Uruchom **`PoE2_Helper.exe`**.
3. Gdy pojawi się nowa wersja, kliknij **`🔄 Aktualizuj`** w oknie programu — aplikacja sama pobierze nową paczkę z GitHub Releases, zaktualizuje pliki (zachowując Twój `config.json`, zapisane `runes/` i sesję `trade_session/`) i uruchomi się ponownie.

---

## Dla autora (publikacja na GitHubie i wydawanie nowych wersji)
1. Utwórz puste repozytorium na GitHubie (np. `TWOJ_NICK/poe2-helper`).
2. Podłącz je i wypchnij kod:
   ```powershell
   git remote add origin https://github.com/TWOJ_NICK/poe2-helper.git
   git branch -M main
   git push -u origin main
   ```
3. Zbuduj folder aplikacji i paczkę ZIP:
   ```powershell
   .\build_app.ps1
   ```
4. Na GitHubie wejdź w **Releases -> Draft a new release**, wpisz tag (np. `v1.0.1` — wyższy niż `APP_VERSION` w `frenzy_overlay.py`) i załącz plik `dist\PoE2_Helper.zip`.
