# AGENTS.md — Przewodnik architektury i standardów dla agentów oraz deweloperów

## 1. Architektura modularna (mapa odpowiedzialności)
Projekt `PoE2_Overlay` jest podzielony na wyspecjalizowane, niezależne moduły. **Nie dopisuj nowej logiki biznesowej, zapytań HTTP ani klas nakładek bezpośrednio do `frenzy_overlay.py`** — rozwijaj je we właściwym module i spinaj w głównym oknie wyłącznie cienką warstwą callbacków:

- `frenzy_overlay.py` (`PoE2HelperApp`) — główna powłoka UI (`CustomTkinter`), przełączanie zakładek, globalna pętla skrótów (`_poll_hotkeys` sterowana przez `self.hotkeys_active`), bezpieczne wątkowo logowanie w pamięci (`_log`, `_safe_ui`, `_schedule_after`) oraz spięcie modułów i cyklu życia (`_quit`).
- `main_tabs.py` — wydzielone kreatory 7 zakładek głównego okna w układzie z bocznym menu (`Mapy`, `Handel & Gear`, `Ekspedycja`, `Stash & EQ`, `Frenzy & Mysz`, `Kampania`, `Filtry`).
- `overlays.py` — wszystkie pływające nakładki ekranowe `tk.Toplevel` (`FrenzyOverlay`, `ExpeditionOverlay`, `StashDebugOverlay`, `MapToastOverlay`, `MapLiveTimerOverlay`, `CampaignOverlay`), pełnoekranowy `RegionSelector` oraz helpery Win32 (`set_click_through`, `enable_dpi_awareness`, `get_screen_size`).
- `ui_theme.py` — centralna paleta kolorów (`THEME`), definicje modułów (`MODULE_DEFS`), ciemny pasek tytułu DWM (`enable_dark_titlebar`) i generowanie kart *frosted glass*.
- `settings_window.py` — okna modalne i narzędziowe: `SettingsWindow` (⚙️), `ChangelogWindow`, `ItemPriceWindow` (wycena `Alt+F` z licznikiem sekwencji `_search_seq`) oraz `StashScannerWindow`.
- `trade_bridge.py` — dwa komponenty w jednym module:
  - `run_trade_bridge` — podproces lokalnego serwera HTTP (`127.0.0.1`) + okno Edge WebView2 (z fallbackiem Edge CDP i automatycznym zamykaniem potomnego `msedge.exe`), zsynchronizowany przez `js_lock` i chroniony przed CSRF / DNS Rebinding (`is_allowed_loopback_request`, `read_validated_json_body`).
  - `TradeBridgeClient` — jedyny wątkowo bezpieczny klient HTTP + cache (`trade_cache.json`) do komunikacji z PoE Trade (`/ping`, `/show`, `/shutdown`, `/stats`, `/lookup`, `/search_raw`, `/search_items`, `/travel_hideout`, `/characters` oraz wspólne ponowienie `-10%` `search_raw_with_relax`).
- `stash_scanner.py` — klasyfikacja zakładek Stasha (`classify_stash_tab`), detekcja zajętych slotów (`detect_occupied_points`), parser schowka (`parse_stash_clipboard`), wycena pojedynczych itemów (`price_stash_item_on_trade`), trójfazowy silnik skanera (`run_stash_scan_worker`: myszka -> kolejka Trade w tle -> adaptacyjny backoff 429) oraz worker zrzutu EQ 12×5 (`run_inventory_dump_worker`).
- `map_tracker.py` (`MapTracker`) — bezpieczny wątkowo pomiar czasu na mapie i zdobytego/straconego EXP między wejściem na mapę a powrotem do Hideoutu. Obsługuje wznawianie mapy po szybkim wypadzie na trade (`resume_window_sec`), identyfikatory uruchomień (`run_id`) oraz auto-detekcję aktywnej postaci (altów) po delcie XP (`resolve_xp_from_snapshots`).
- `client_log_watcher.py` (`ClientLogWatcher`) — pasywny czytnik `Client.txt` (`read-only`, `seek` na koniec, limit odczytu `MAX_READ_CHUNK_BYTES`, auto-odkrywanie ścieżki z uruchomionego procesu PoE 2 oraz bibliotek Steam `libraryfolders.vdf`).
- `item_price_checker.py` — parser schowka PoE 2 (`parse_poe2_clipboard`), baza statystyk (`StatDatabase`) i generator zapytań (`build_trade_query`).
- `gear_optimizer.py`, `gear_paperdoll.py` & `gear_optimizer_ui.py` — constraint solver, interaktywna wizualizacja ekwipunku PoE 2 (paperdoll z tooltipami wymagań) i UI doboru wieloslotowych ulepszeń EQ (presety, progi, puste sockety run, wymagania atrybutów, detekcja price-fixerów, skan EQ i import PoB `.xml` z limitem rozmiaru).
- `rune_scanner.py` (`RuneScanner`) — bezstanowe wykrywanie siatki kafelków run, konsensus dla całego okna i dopasowywanie wzorców z `runes/`.
- `market_prices.py` (`MarketDatabase`) — odporne na częściowe błędy pobieranie kursów i cen z `poe.ninja` (z `threading.Lock`) oraz parsowanie nagród.
- `filters_manager.py` (`FiltersManager`) — instalacja paczek `.filter` i `.mp3` z `filters/` do folderu PoE 2.
- `mouse_helper.py` (`MouseScrollClicker`) — przytrzymanie `MMB` -> auto-klik oraz inspekcja okna aktywnego procesu PoE 2 (`is_poe2_foreground`, `get_running_poe2_exe_path`, `focus_poe2_window`).
- `campaign_guide.py` (`CampaignGuide`) & `quest_ocr_tracker.py` (`QuestOcrTracker`) — checklista kroków kampanii z `assets/campaign_guide.json` oraz opcjonalne odhaczanie celów przez OCR Quest Trackera.
- `updater.py` — bezpieczne sprawdzanie i pobieranie aktualizacji z GitHub Releases (biała lista hostów HTTPS + ochrona przed Zip Slip i symlinkami).

---

## 2. Twarde zasady projektu (BEZ WYJĄTKÓW)
1. **Brak logów i zrzutów na dysku:** nie zapisywać `overlay.log`, `scan_debug.log`, `stash_retry_queue.json`, zrzutów PNG do `scan_logs/` ani wycinków `unrecognized_runes/` na dysk użytkownika. Logi sesji i kolejki ponowień istnieją **wyłącznie w pamięci RAM** (`self.log_box`, `self.stash_retry_queue`). Jedynymi plikami stanu użytkownika na dysku są `config.json`, `*_cache.json`, `custom_frenzy.png`, `runes/*.png` oraz profil `trade_session/`.
2. **Wydania (Releases):** na co dzień wykonywać wyłącznie zwykłe commity i `git push origin main`. Tag `v*` (uruchamiający `.github/workflows/release.yml`) tworzyć **tylko** na wyraźną prośbę użytkownika o wydanie nowej wersji.
3. **Bezpieczeństwo gry (zgodność z ToS GGG):** absolutny zakaz odczytu/zapisu pamięci procesu gry, hookowania DLL gry czy modyfikowania plików klienta PoE 2. Plik `Client.txt` otwieramy wyłącznie w trybie `read-only`, a proces gry sprawdzamy wyłącznie przez metadane okna (`PROCESS_QUERY_LIMITED_INFORMATION`).
4. **Spójność `APP_VERSION`:** przed utworzeniem taga wydania `vX.Y.Z` zawsze podbić `APP_VERSION` (oraz w razie potrzeby opis nowości `RELEASE_NOTES_*`) w `frenzy_overlay.py`.

---

## 3. Wzorce kodowania dla agentów — jak pisać nowy kod bez regresji

### A. Wątkowość Tkinter / CustomTkinter i cykl życia zasobów
- **Nigdy nie modyfikuj widgetów Tk spoza wątku głównego:** wewnątrz wątków `threading.Thread` nie wywołuj `.configure()`, `.insert()`, `.deiconify()` ani konstruktorów okien. Zawsze przekazuj aktualizacje UI przez `self._safe_ui(lambda: ...)` (lub `self.after(0, ...)` z kontrolą `if not self.winfo_exists(): return` w oknach potomnych).
- **Logowanie z tła:** używaj `self._log("...")` — metoda automatycznie przekierowuje wpisy z wątków roboczych na wątek główny Tk.
- **Zakaz `time.sleep(...)` w wątkach roboczych:** do wszelkich opóźnień (rate-limit, odliczanie backoffu, oczekiwanie na serwer) używaj `if self._closing_event.wait(sekundy): return`. Dzięki temu zamknięcie aplikacji (`F10` / `✕`) kończy wszystkie wątki natychmiast, bez zawieszania procesu.
- **Rejestracja timerów i okien `Toplevel`:**
  - W `PoE2HelperApp` planuj cykliczne zadania przez `self._schedule_after(ms, fn)` zamiast surowego `self.root.after(...)`, a w pętlach cyklicznych sprawdzaj `if self._closing_event.is_set(): return`.
  - Każde nowe okno `CTkToplevel` / nakładka z `overlays.py` musi mieć referencję na instancji `PoE2HelperApp` (wzorzec singletona z `.winfo_exists()` + `.focus_force()`) oraz zostać dopisane do listy niszczenia w `_quit()`.
- **Ochrona przed wyścigiem odpowiedzi asynchronicznych (stale callbacks):** gdy użytkownik może wyzwolić kolejne zapytanie przed ukończeniem poprzedniego (jak filtry w `ItemPriceWindow` lub wejście na nową mapę w `MapTracker`), numeruj żądania licznikiem (`_search_seq`, `run_id`) i odrzucaj przeterminowane odpowiedzi.

### B. Komunikacja z PoE Trade i zewnętrznymi API
- **Jeden klient HTTP:** wszystkie odwołania do `trade_bridge` realizuj przez `self.trade_client` (`TradeBridgeClient`), nigdy przez ręczne `urllib.request.urlopen("http://127.0.0.1:...")` w kodzie UI.
- **Szacunek dla limitów GGG (HTTP 429):** nigdy nie odpytuj PoE Trade równolegle z wielu wątków naraz. Po wykryciu błędu `429` natychmiast przerywaj serię zapytań (nie wysyłaj nawet ponowienia `-10%`) i odkładaj resztę do kolejki z rosnącym backoffem.
- **Bezpieczeństwo lokalnego serwera (`trade_bridge.py`):** każdy nowy endpoint w `Handler` musi przechodzić przez `is_allowed_loopback_request(self.headers, port)` (blokada `Origin`, `Sec-Fetch-Site: cross-site` oraz obcych nagłówków `Host`), a każdy endpoint `POST` przez `read_validated_json_body(...)` (odrzucenie `>128 KB` kodem `413` zamiast cichego ucinania JSON-a).

### C. Automatyzacja wejścia (mysz / klawiatura) i Computer Vision
- **Bezpieczniki makr (`SetCursorPos`, `keybd_event`, `SendInput`):**
  1. Działaj wyłącznie wtedy, gdy `is_poe2_foreground()` zwraca `True`.
  2. W każdej iteracji pętli sprawdzaj przerwanie przez użytkownika: `self._closing_event.is_set() or (u32.GetAsyncKeyState(0x1B) & 0x8000)` (`Esc`).
  3. Każdy wciśnięty programowo klawisz modyfikatora (`Ctrl`, `Alt`, `Shift`) **musi** mieć zagwarantowane zwolnienie (`KEYEVENTF_KEYUP`) w bloku `finally:`.
- **Skalowanie HUD i Ultrawide (21:9 / 32:9):** interfejs PoE 2 (Stash, Inventory) zakotwicza panele do proporcji `16:9`. Wyliczając domyślne współrzędne ekranu, używaj `hud_w = min(sw, round(sh * 16 / 9))` (jak w `default_stash_bbox` i `default_inv_bbox`), a w `ImageGrab.grab` zawsze przekazuj `all_screens=True`.

### D. Styl i UX interfejsu
- Korzystaj wyłącznie ze stałych kolorystycznych z `ui_theme.THEME` zamiast zahardkodowanych wartości hex.
- Komunikaty w UI i logach pisz po polsku, zwięźle i jednoznacznie (informując gracza, którym klawiszem może przerwać akcję, np. `Esc przerywa`).

---

## 4. Testy i budowanie
- **Obowiązkowe uruchomienie pełnego zestawu testów przed każdym commitem i na końcu każdego zadania agenta:**
  ```powershell
  python -m unittest discover -s tests -v
  ```
- **Jak pisać nowe testy (`tests/test_*.py`):**
  - Testy muszą być szybkie (<1 s na cały zestaw), deterministyczne, bez dostępu do sieci i bez wywoływania `root.mainloop()` / otwierania prawdziwych okien WebView2.
  - Logikę czystą (parsery, solvery, CV na syntetycznych obrazach `PIL.Image`, maszyny stanów `MapTracker`, walidatory HTTP) testuj bezpośrednio na funkcjach/klasach modułów; integrację z `PoE2HelperApp` testuj przez `PoE2HelperApp.__new__(PoE2HelperApp)` z mockami `unittest.mock`.
- **Budowanie lokalnej paczki produkcyjnej (opcjonalnie — wydania buduje GitHub Actions):**
  ```powershell
  .\build_app.ps1
  ```
