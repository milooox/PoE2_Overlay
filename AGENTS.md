# AGENTS.md — Przewodnik dla agentów i deweloperów

## Architektura modularna
Projekt `PoE2_Overlay` jest podzielony na niezależne moduły. Nowe funkcje należy rozwijać w odpowiednim module zamiast dopisywać logikę bezpośrednio do `frenzy_overlay.py`:

- `frenzy_overlay.py` — warstwa UI (`CustomTkinter`), nakładki (`Toplevel`), globalne skróty (`_poll_hotkeys` kontrolowane przez `self.hotkeys_active`, nie `self.running`) oraz spięcie modułów.
- `rune_scanner.py` (`RuneScanner`) — bezstanowe wykrywanie siatki kafelków run, konsensus dla całego okna i dopasowywanie wzorców z `runes/`.
- `market_prices.py` (`MarketDatabase`) — pobieranie kursów i cen z `poe.ninja` oraz parsowanie wierszy nagród.
- `trade_bridge.py` — lokalny serwer HTTP + okno Edge WebView2 do zapytań na PoE Trade (w tym filtr `gem_level`).
- `filters_manager.py` (`FiltersManager`) — instalacja paczek `.filter` i `.mp3` z `filters/` do folderu gry PoE 2.
- `mouse_helper.py` (`MouseScrollClicker`) — obsługa rolki myszy (1:1 `WH_MOUSE_LL`) oraz przytrzymania `MMB`, aktywna wyłącznie gdy `is_poe2_foreground()` zwraca `True`.
- `client_log_watcher.py` (`ClientLogWatcher`) — pasywny, nieinwazyjny czytnik `Client.txt` (tryb `read-only`, `seek` na koniec pliku, parsuje zmiany stref, dialogi NPC, awanse i zgony).
- `campaign_guide.py` (`CampaignGuide`) — checklista kroków kampanii z `assets/campaign_guide.json` (źródło: `poe2way.com`), przełączanie kroków i odhaczanie pod-zadań po strefach i dialogach NPC.
- `quest_ocr_tracker.py` (`QuestOcrTracker`) — opcjonalne automatyczne odhaczanie pod-zadań na podstawie OCR wycinka Quest Trackera po prawej stronie ekranu.
- `updater.py` — sprawdzanie i instalacja aktualizacji z GitHub Releases.

## Twarde zasady projektu
1. **Brak logów i zrzutów na dysku:** nie zapisywać `overlay.log`, `scan_log.txt`, zrzutów debugowych ani wycinków `unrecognized_runes/` na dysk użytkownika. Logi sesji istnieją wyłącznie w pamięci (`self.log_box`).
2. **Wydania (Releases):** na co dzień robić wyłącznie zwykłe commity i `git push origin main`. Tag `v*` (uruchamiający `.github/workflows/release.yml`) tworzyć **tylko** wtedy, gdy użytkownik wyraźnie poprosi o wydanie nowej wersji.
3. **Bezpieczeństwo gry:** żadnych ingerencji w pamięć procesu gry ani pliki gry; `Client.txt` czytamy wyłącznie w trybie `read-only`.
4. **Spójność `APP_VERSION`:** przy wydaniu podbić `APP_VERSION` w `frenzy_overlay.py` przed utworzeniem taga `vX.Y.Z`.

## Testy i budowanie
- Uruchomienie pełnego zestawu testów przed każdym commitem:
  ```powershell
  python -m unittest discover -s tests -v
  ```
- Budowanie lokalnej paczki (opcjonalnie, bo wydania buduje też GitHub Actions):
  ```powershell
  .\build_app.ps1
  ```
