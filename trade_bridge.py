import atexit
import base64
import ctypes
import http.server
import itertools
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

TRADE_URL = "https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast"
API_SEARCH = "/api/trade2/search/poe2/Conquerors%20of%20Wraeclast"
TRADE_WINDOW_TITLE = "PoE 2 Trade — Zaloguj się i zminimalizuj / schowaj"
MAX_POST_BYTES = 131072
_CDP_SEQ = itertools.count(1)


def bring_trade_window_to_front(
    hwnd: int = 0,
    pid: int | None = None,
    title_prefix: str = "PoE 2 Trade",
) -> int:
    """Przywraca zminimalizowane/schowane okno PoE Trade i wyciąga je na wierzch (Win32)."""
    if sys.platform != "win32":
        return 0
    try:
        from ctypes import wintypes

        u32 = ctypes.windll.user32
        u32.IsWindow.argtypes = [wintypes.HWND]
        u32.IsWindow.restype = wintypes.BOOL
        u32.IsIconic.argtypes = [wintypes.HWND]
        u32.IsIconic.restype = wintypes.BOOL
        u32.IsWindowVisible.argtypes = [wintypes.HWND]
        u32.IsWindowVisible.restype = wintypes.BOOL
        u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.ShowWindow.restype = wintypes.BOOL
        u32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        u32.SetWindowPos.restype = wintypes.BOOL
        u32.BringWindowToTop.argtypes = [wintypes.HWND]
        u32.BringWindowToTop.restype = wintypes.BOOL
        u32.SetForegroundWindow.argtypes = [wintypes.HWND]
        u32.SetForegroundWindow.restype = wintypes.BOOL

        target = int(hwnd or 0)
        if not (target and u32.IsWindow(wintypes.HWND(target))):
            target = 0
            found: list[int] = []
            low_pref = (title_prefix or "").lower()
            EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def _cb(h, _lp):
                length = u32.GetWindowTextLengthW(h)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                u32.GetWindowTextW(h, buf, length + 1)
                title = buf.value or ""
                if low_pref and title.lower().startswith(low_pref):
                    found.append(int(h))
                    return False
                if pid is not None:
                    wpid = wintypes.DWORD(0)
                    u32.GetWindowThreadProcessId(h, ctypes.byref(wpid))
                    if int(wpid.value) == int(pid) and title.strip():
                        found.append(int(h))
                        return False
                return True

            u32.EnumWindows(EnumProc(_cb), 0)
            if found:
                target = found[0]

        if not target:
            return 0

        h_target = wintypes.HWND(target)
        if u32.IsIconic(h_target) or not u32.IsWindowVisible(h_target):
            u32.ShowWindow(h_target, 9)  # SW_RESTORE
        else:
            u32.ShowWindow(h_target, 5)  # SW_SHOW
        # Krótkie podbicie TOPMOST -> NOTOPMOST obchodzi ograniczenie fokusu Windows
        swp_flags = 0x0043  # SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
        u32.SetWindowPos(h_target, wintypes.HWND(-1), 0, 0, 0, 0, swp_flags)
        u32.SetWindowPos(h_target, wintypes.HWND(-2), 0, 0, 0, 0, swp_flags)
        u32.BringWindowToTop(h_target)
        u32.SetForegroundWindow(h_target)
        return target
    except Exception:
        return 0


def is_allowed_loopback_request(headers, expected_port: int) -> bool:
    """Weryfikuje, że żądanie pochodzi z lokalnego klienta, a nie z przeglądarki (CSRF / DNS Rebinding)."""
    if headers.get("Origin") or headers.get("Sec-Fetch-Site") == "cross-site":
        return False
    host = (headers.get("Host") or "").strip().lower()
    if host and host not in (
        f"127.0.0.1:{expected_port}",
        "127.0.0.1",
        f"localhost:{expected_port}",
        "localhost",
    ):
        return False
    return True


def read_validated_json_body(headers, rfile, max_bytes: int = MAX_POST_BYTES) -> tuple[str | None, str | None, int]:
    """
    Odczytuje i waliduje ciało JSON żądania POST.
    Zwraca (body_str, error_msg, http_status).
    """
    raw_len = headers.get("Content-Length", "0") or "0"
    try:
        clen = int(raw_len)
    except ValueError:
        return None, "Niepoprawny Content-Length", 400
    if clen <= 0:
        return None, "Puste ciało żądania", 400
    if clen > max_bytes:
        return None, f"Payload przekracza limit {max_bytes} bajtów", 413
    body = rfile.read(clen).decode("utf-8", errors="replace")
    try:
        parsed = json.loads(body)
    except ValueError:
        return None, "Niepoprawny format JSON", 400
    if not isinstance(parsed, dict):
        return None, "Oczekiwano obiektu JSON", 400
    return body, None, 200


class TradeBridgeClient:
    """Wątkowo bezpieczny klient HTTP do lokalnego serwera Trade Bridge z pamięcią podręczną wycen."""

    def __init__(self, port: int = 18765, cache_path: str | None = None) -> None:
        self.port = int(port)
        self.cache_path = cache_path
        self._cache_lock = threading.Lock()
        self._stats_lock = threading.Lock()
        self.cache: dict[str, tuple[float, float, str]] = {}
        if cache_path:
            self.load_cache(cache_path)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def load_cache(self, path: str | None = None, max_age_sec: float = 1800.0) -> dict[str, tuple[float, float, str]]:
        target = path or self.cache_path
        if not target or not os.path.isfile(target):
            return {}
        try:
            with open(target, "r", encoding="utf-8") as f:
                raw = json.load(f)
            now = time.time()
            loaded = {
                k: (float(v[0]), float(v[1]), str(v[2]))
                for k, v in raw.items()
                if isinstance(v, list) and len(v) == 3 and now - float(v[0]) < max_age_sec
            }
            with self._cache_lock:
                self.cache = loaded
                return dict(self.cache)
        except Exception:
            return {}

    def save_cache(self, path: str | None = None, max_age_sec: float = 1800.0) -> None:
        target = path or self.cache_path
        if not target:
            return
        try:
            now = time.time()
            with self._cache_lock:
                clean = {k: list(v) for k, v in self.cache.items() if now - v[0] < max_age_sec}
            with open(target, "w", encoding="utf-8") as f:
                json.dump(clean, f)
        except Exception:
            pass

    def get_cached(self, key: str, max_age_sec: float = 1800.0) -> tuple[float, str] | None:
        now = time.time()
        with self._cache_lock:
            entry = self.cache.get(key)
            if entry and (now - entry[0] < max_age_sec):
                return entry[1], entry[2]
        return None

    def set_cached(self, key: str, div_val: float, price_str: str, persist: bool = True) -> None:
        with self._cache_lock:
            self.cache[key] = (time.time(), float(div_val), str(price_str))
        if persist:
            self.save_cache()

    def _get_json(self, rel_path: str, timeout: float = 10.0) -> dict:
        req = urllib.request.Request(f"{self.base_url}{rel_path}", method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                err_body = json.loads(e.read().decode("utf-8", errors="ignore"))
                if isinstance(err_body, dict) and err_body.get("error"):
                    return err_body
            except Exception:
                pass
            return {"error": f"HTTP {e.code}"}

    def _post_json(self, rel_path: str, payload: dict, timeout: float = 15.0) -> dict:
        raw = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{rel_path}",
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                err_body = json.loads(e.read().decode("utf-8", errors="ignore"))
                if isinstance(err_body, dict) and err_body.get("error"):
                    return err_body
            except Exception:
                pass
            return {"error": f"HTTP {e.code}"}

    def is_alive(self, timeout: float = 1.0) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base_url}/ping", timeout=timeout) as r:
                return r.status == 200
        except Exception:
            return False

    def show_window(self, timeout: float = 2.0) -> bool:
        try:
            if sys.platform == "win32":
                try:
                    ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
                except Exception:
                    pass
            res = self._get_json("/show", timeout=timeout)
            if res.get("ok"):
                bring_trade_window_to_front(hwnd=int(res.get("hwnd") or 0), title_prefix="PoE 2 Trade")
                return True
            return False
        except Exception:
            return False

    def shutdown(self, timeout: float = 1.2) -> None:
        try:
            self._post_json("/shutdown", {"ok": True}, timeout=timeout)
        except Exception:
            pass

    def get_stats(self, timeout: float = 10.0) -> dict:
        return self._get_json("/stats", timeout=timeout)

    def ensure_stats_loaded(self, stat_db, timeout: float = 10.0) -> bool:
        if getattr(stat_db, "loaded", False):
            return True
        with self._stats_lock:
            if getattr(stat_db, "loaded", False):
                return True
            sdata = self.get_stats(timeout=timeout)
            if isinstance(sdata, dict) and sdata.get("result"):
                stat_db.load_from_trade_json(sdata)
            return bool(getattr(stat_db, "loaded", False))

    def get_characters(self, timeout: float = 6.0) -> tuple[list[dict], str]:
        try:
            data = self._get_json("/characters", timeout=timeout)
            if data.get("error"):
                return [], str(data["error"])
            chars = data.get("characters")
            return (chars if isinstance(chars, list) else []), ""
        except Exception as e:
            return [], str(e)

    def lookup(self, item_name: str, gem_lvl: int | None = None, timeout: float = 12.0) -> dict:
        q = urllib.parse.quote(item_name)
        rel = f"/lookup?q={q}"
        if gem_lvl is not None and gem_lvl > 0:
            rel += f"&gem_lvl={int(gem_lvl)}"
        return self._get_json(rel, timeout=timeout)

    def search_raw(self, payload: dict, timeout: float = 15.0) -> dict:
        return self._post_json("/search_raw", payload, timeout=timeout)

    def search_items(self, payload: dict, timeout: float = 35.0, limit: int = 40) -> dict:
        lim = max(1, min(60, int(limit)))
        return self._post_json(f"/search_items?limit={lim}", payload, timeout=timeout)

    def travel_hideout(self, token: str, timeout: float = 8.0) -> dict:
        return self._post_json("/travel_hideout", {"token": token}, timeout=timeout)

    def search_raw_with_relax(
        self,
        item,
        filters: list[tuple[str, float | None]],
        build_query_fn,
        closing_event: threading.Event | None = None,
        cancel_event: threading.Event | None = None,
        relax_factor: float = 0.9,
        delay_sec: float = 0.55,
        timeout: float = 15.0,
    ) -> tuple[dict, bool]:
        """
        Wysyła zapytanie /search_raw, a przy 0 ofert (bez błędu 429) ponawia raz z obniżonymi progami (domyślnie -10%).
        Zwraca (response_dict, used_relaxed).
        """
        def _is_stopped() -> bool:
            return (closing_event is not None and closing_event.is_set()) or (cancel_event is not None and cancel_event.is_set())

        if _is_stopped():
            return {"error": "aborted"}, False
        res = self.search_raw(build_query_fn(item, filters), timeout=timeout)
        if res.get("error"):
            return res, False
        prices = [p for p in (res.get("prices") or []) if isinstance(p, dict) and p.get("amount") is not None and p.get("currency")]
        if prices or not filters or not any(mv is not None and mv > 0 for _sid, mv in filters):
            return res, False
        if closing_event is not None or cancel_event is not None:
            waited = 0.0
            while waited < delay_sec:
                if _is_stopped():
                    return {"error": "aborted"}, False
                step = min(0.05, delay_sec - waited)
                if closing_event is not None:
                    if closing_event.wait(step):
                        return {"error": "aborted"}, False
                else:
                    time.sleep(step)
                waited += step
        else:
            time.sleep(delay_sec)
        if _is_stopped():
            return {"error": "aborted"}, False
        relaxed = [(sid, round(mv * relax_factor, 1) if (mv is not None and mv > 0) else mv) for sid, mv in filters]
        res2 = self.search_raw(build_query_fn(item, relaxed), timeout=timeout)
        if res2.get("error"):
            if "429" in str(res2.get("error", "")):
                return res2, False
            return res, False
        prices2 = [p for p in (res2.get("prices") or []) if isinstance(p, dict) and p.get("amount") is not None and p.get("currency")]
        if prices2:
            return res2, True
        return res, False


def _unblock_pythonnet_dlls() -> None:
    """Usuwa Zone.Identifier (Mark-of-the-Web) z bibliotek pythonnet po pobraniu ZIP-a z internetu."""
    if os.name != "nt":
        return
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for root, _dirs, files in os.walk(base):
        if "pythonnet" not in root.lower() and "clr_loader" not in root.lower():
            continue
        for fn in files:
            if fn.lower().endswith(".dll"):
                try:
                    ctypes.windll.kernel32.DeleteFileW(os.path.join(root, fn) + ":Zone.Identifier")
                except Exception:
                    pass


def _find_edge_exe() -> str | None:
    for p in (
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("LocalAppData", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
    ):
        if p and os.path.isfile(p):
            return p
    return shutil.which("msedge") or shutil.which("chrome")


def _cdp_eval_js(cdp_port: int, expr: str) -> dict:
    """Lekki klient CDP WebSocket (czysta biblioteka standardowa) jako fallback gdy pythonnet zawiedzie."""
    with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=3) as r:
        targets = json.loads(r.read().decode("utf-8"))
    ws_url = None
    for t in targets:
        if t.get("type") == "page" and "pathofexile.com" in str(t.get("url", "")):
            ws_url = t.get("webSocketDebuggerUrl")
            break
    if not ws_url:
        for t in targets:
            if t.get("type") == "page":
                ws_url = t.get("webSocketDebuggerUrl")
                break
    if not ws_url:
        return {"error": "Brak otwartej karty PoE Trade w Edge"}

    parsed = urllib.parse.urlparse(ws_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or cdp_port
    path = parsed.path or "/"
    req_id = next(_CDP_SEQ)

    sock = socket.create_connection((host, port), timeout=30)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(req.encode("ascii"))
        resp_buf = b""
        while b"\r\n\r\n" not in resp_buf:
            chunk = sock.recv(4096)
            if not chunk:
                return {"error": "CDP handshake failed"}
            resp_buf += chunk

        payload = json.dumps({
            "id": req_id,
            "method": "Runtime.evaluate",
            "params": {"expression": expr, "returnByValue": True},
        }).encode("utf-8")

        mask = os.urandom(4)
        header = bytearray([0x81])
        plen = len(payload)
        if plen < 126:
            header.append(0x80 | plen)
        elif plen < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", plen))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", plen))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        sock.sendall(bytes(header) + masked)

        def _recv_exact(n: int) -> bytes:
            out = bytearray()
            while len(out) < n:
                c = sock.recv(n - len(out))
                if not c:
                    raise EOFError("WS closed")
                out.extend(c)
            return bytes(out)

        while True:
            b1, b2 = _recv_exact(2)
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", _recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", _recv_exact(8))[0]
            if b2 & 0x80:
                _recv_exact(4)
            data = _recv_exact(length)
            if opcode == 0x8:
                break
            if opcode == 0x1:
                msg = json.loads(data.decode("utf-8"))
                if msg.get("id") == req_id:
                    val = msg.get("result", {}).get("result", {}).get("value")
                    return val if isinstance(val, dict) else {"error": "Pusta odpowiedź z Trade"}
        return {"error": "Brak odpowiedzi CDP"}
    finally:
        sock.close()


def run_trade_bridge(port: int, storage_dir: str, show_on_start: bool = True) -> None:
    os.makedirs(storage_dir, exist_ok=True)
    _unblock_pythonnet_dlls()
    win_ref = {"win": None, "cdp_port": None, "edge_proc": None}
    js_lock = threading.Lock()

    def _cleanup_edge_proc() -> None:
        proc = win_ref.get("edge_proc")
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    atexit.register(_cleanup_edge_proc)

    def _eval_js(js: str, empty_err: str = "Pusta odpowiedź z Trade") -> dict:
        win = win_ref["win"]
        cdp_port = win_ref["cdp_port"]
        if win is None and cdp_port is None:
            return {"error": "Brak okna WebView2"}
        with js_lock:
            try:
                if win is not None:
                    res = win.evaluate_js(js)
                    return res if isinstance(res, dict) else {"error": empty_err}
                return _cdp_eval_js(cdp_port, js)
            except Exception as e:
                return {"error": str(e)}

    def js_lookup(name: str, gem_lvl: int | None = None) -> dict:
        q_obj: dict = {
            "status": {"option": "available"},
            "term": name,
            "stats": [{"type": "and", "filters": []}],
        }
        if gem_lvl is not None and gem_lvl > 0:
            q_obj["filters"] = {
                "misc_filters": {
                    "filters": {
                        "gem_level": {"min": int(gem_lvl)},
                    }
                }
            }
        payload = json.dumps({
            "query": q_obj,
            "sort": {"price": "asc"},
        })
        js = f"""
        (function() {{
            try {{
                var xhr = new XMLHttpRequest();
                xhr.open('POST', {json.dumps(API_SEARCH)}, false);
                xhr.setRequestHeader('Content-Type', 'application/json');
                xhr.send({json.dumps(payload)});
                if (xhr.status < 200 || xhr.status >= 300) {{
                    return {{ error: 'Search HTTP ' + xhr.status, detail: (xhr.responseText || '').slice(0, 200) }};
                }}
                var sData = JSON.parse(xhr.responseText);
                var ids = (sData.result || []).slice(0, 4);
                if (!ids.length) {{
                    return {{ total: sData.total || 0, prices: [], query_id: sData.id || '' }};
                }}
                var fxhr = new XMLHttpRequest();
                fxhr.open('GET', '/api/trade2/fetch/' + ids.join(',') + '?query=' + encodeURIComponent(sData.id), false);
                fxhr.send(null);
                if (fxhr.status < 200 || fxhr.status >= 300) {{
                    return {{ error: 'Fetch HTTP ' + fxhr.status, detail: (fxhr.responseText || '').slice(0, 200) }};
                }}
                var fData = JSON.parse(fxhr.responseText);
                var prices = (fData.result || []).map(function(r) {{
                    return r && r.listing && r.listing.price;
                }}).filter(Boolean);
                return {{ total: sData.total || 0, prices: prices, query_id: sData.id || '' }};
            }} catch (e) {{
                return {{ error: String(e) }};
            }}
        }})()
        """
        return _eval_js(js)

    def js_search_raw(payload_str: str) -> dict:
        js = f"""
        (function() {{
            try {{
                var xhr = new XMLHttpRequest();
                xhr.open('POST', {json.dumps(API_SEARCH)}, false);
                xhr.setRequestHeader('Content-Type', 'application/json');
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
                xhr.send({json.dumps(payload_str)});
                if (xhr.status < 200 || xhr.status >= 300) {{
                    return {{ error: 'Search HTTP ' + xhr.status, detail: (xhr.responseText || '').slice(0, 200) }};
                }}
                var sData = JSON.parse(xhr.responseText);
                var ids = (sData.result || []).slice(0, 6);
                if (!ids.length) {{
                    return {{ total: sData.total || 0, prices: [], query_id: sData.id || '' }};
                }}
                var fxhr = new XMLHttpRequest();
                fxhr.open('GET', '/api/trade2/fetch/' + ids.join(',') + '?query=' + encodeURIComponent(sData.id), false);
                fxhr.send(null);
                if (fxhr.status < 200 || fxhr.status >= 300) {{
                    return {{ error: 'Fetch HTTP ' + fxhr.status, detail: (fxhr.responseText || '').slice(0, 200) }};
                }}
                var fData = JSON.parse(fxhr.responseText);
                var prices = (fData.result || []).map(function(r) {{
                    return r && r.listing && r.listing.price;
                }}).filter(Boolean);
                return {{ total: sData.total || 0, prices: prices, query_id: sData.id || '' }};
            }} catch (e) {{
                return {{ error: String(e) }};
            }}
        }})()
        """
        return _eval_js(js)

    def js_search_items(payload_str: str, limit: int = 20) -> dict:
        lim = max(1, min(60, int(limit)))
        js = f"""
        (function() {{
            try {{
                var xhr = new XMLHttpRequest();
                xhr.open('POST', {json.dumps(API_SEARCH)}, false);
                xhr.setRequestHeader('Content-Type', 'application/json');
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
                xhr.send({json.dumps(payload_str)});
                if (xhr.status < 200 || xhr.status >= 300) {{
                    return {{ error: 'Search HTTP ' + xhr.status, detail: (xhr.responseText || '').slice(0, 200) }};
                }}
                var sData = JSON.parse(xhr.responseText);
                var ids = (sData.result || []).slice(0, {lim});
                if (!ids.length) {{
                    return {{ total: sData.total || 0, items: [], query_id: sData.id || '' }};
                }}
                var rawRes = [];
                for (var b = 0; b < ids.length; b += 10) {{
                    var chunk = ids.slice(b, b + 10);
                    var fxhr = new XMLHttpRequest();
                    fxhr.open('GET', '/api/trade2/fetch/' + chunk.join(',') + '?query=' + encodeURIComponent(sData.id), false);
                    fxhr.send(null);
                    if (fxhr.status < 200 || fxhr.status >= 300) {{
                        if (rawRes.length > 0) break;
                        return {{ error: 'Fetch HTTP ' + fxhr.status, detail: (fxhr.responseText || '').slice(0, 200) }};
                    }}
                    var fData = JSON.parse(fxhr.responseText);
                    if (fData && fData.result) rawRes = rawRes.concat(fData.result);
                }}
                var items = rawRes.map(function(r) {{
                    if (!r || !r.item || !r.listing || !r.listing.price) return null;
                    return {{
                        id: r.id || '',
                        name: r.item.name || '',
                        typeLine: r.item.typeLine || '',
                        baseType: r.item.baseType || '',
                        price: r.listing.price,
                        whisper: r.listing.whisper || '',
                        hideout_token: r.listing.hideout_token || '',
                        indexed: r.listing.indexed || '',
                        query_id: sData.id || '',
                        requirements: r.item.requirements || [],
                        explicitMods: r.item.explicitMods || [],
                        implicitMods: r.item.implicitMods || [],
                        enchantMods: r.item.enchantMods || [],
                        runeMods: r.item.runeMods || [],
                        extended: r.item.extended || {{}},
                        properties: r.item.properties || [],
                        sockets: (r.item.sockets || []).length
                    }};
                }}).filter(Boolean);
                return {{ total: sData.total || 0, items: items, query_id: sData.id || '' }};
            }} catch (e) {{
                return {{ error: String(e) }};
            }}
        }})()
        """
        return _eval_js(js)

    def js_travel_hideout(payload_str: str) -> dict:
        js = f"""
        (function() {{
            try {{
                var xhr = new XMLHttpRequest();
                xhr.open('POST', '/api/trade2/whisper', false);
                xhr.setRequestHeader('Content-Type', 'application/json');
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
                xhr.send({json.dumps(payload_str)});
                if (xhr.status < 200 || xhr.status >= 300) {{
                    return {{ error: 'Whisper/Hideout HTTP ' + xhr.status, detail: (xhr.responseText || '').slice(0, 200) }};
                }}
                return {{ ok: true, response: xhr.responseText ? JSON.parse(xhr.responseText) : {{}} }};
            }} catch (e) {{
                return {{ error: String(e) }};
            }}
        }})()
        """
        return _eval_js(js, empty_err="Pusta odpowiedź")

    def js_get_stats() -> dict:
        js = """
        (function() {
            try {
                var xhr = new XMLHttpRequest();
                xhr.open('GET', '/api/trade2/data/stats', false);
                xhr.send(null);
                if (xhr.status < 200 || xhr.status >= 300) {
                    return { error: 'Stats HTTP ' + xhr.status };
                }
                return JSON.parse(xhr.responseText);
            } catch (e) {
                return { error: String(e) };
            }
        })()
        """
        return _eval_js(js, empty_err="Pusta odpowiedź stats")

    def js_get_characters() -> dict:
        js = """
        (function() {
            try {
                var xhr = new XMLHttpRequest();
                xhr.open('GET', '/character-window/get-characters?realm=poe2', false);
                xhr.send(null);
                if (xhr.status < 200 || xhr.status >= 300) {
                    return { error: 'Chars HTTP ' + xhr.status };
                }
                var parsed = JSON.parse(xhr.responseText);
                if (Array.isArray(parsed)) {
                    return { characters: parsed };
                }
                if (parsed && Array.isArray(parsed.characters)) {
                    return { characters: parsed.characters };
                }
                return { error: (parsed && parsed.error && parsed.error.message) || 'Brak listy postaci' };
            } catch (e) {
                return { error: String(e) };
            }
        })()
        """
        return _eval_js(js, empty_err="Pusta odpowiedź postaci")

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send_json(self, obj: dict, code: int = 200) -> None:
            raw = json.dumps(obj).encode("utf-8")
            try:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except (ConnectionResetError, BrokenPipeError, OSError):
                pass

        def do_GET(self):
            if not is_allowed_loopback_request(self.headers, port):
                self._send_json({"error": "Forbidden"}, 403)
                return
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/ping":
                self._send_json({"ok": True})
            elif parsed.path == "/show":
                if win_ref["win"]:
                    try:
                        win_ref["win"].show()
                    except Exception:
                        pass
                    try:
                        win_ref["win"].restore()
                    except Exception:
                        pass
                    hwnd = bring_trade_window_to_front(title_prefix="PoE 2 Trade")
                    self._send_json({"ok": True, "hwnd": hwnd})
                elif win_ref["edge_proc"] and win_ref["edge_proc"].poll() is None:
                    hwnd = bring_trade_window_to_front(pid=win_ref["edge_proc"].pid, title_prefix="Path of Exile")
                    self._send_json({"ok": True, "hwnd": hwnd})
                else:
                    self._send_json({"ok": False, "error": "Okno PoE Trade jest zamknięte"})
            elif parsed.path == "/hide":
                if win_ref["win"]:
                    win_ref["win"].hide()
                self._send_json({"ok": True})
            elif parsed.path == "/stats":
                self._send_json(js_get_stats())
            elif parsed.path == "/characters":
                self._send_json(js_get_characters())
            elif parsed.path == "/lookup":
                qs = urllib.parse.parse_qs(parsed.query)
                q = qs.get("q", [""])[0]
                gem_lvl_raw = qs.get("gem_lvl", [""])[0]
                gem_lvl = int(gem_lvl_raw) if gem_lvl_raw.isdigit() else None
                if not q:
                    self._send_json({"error": "Brak parametru q"}, 400)
                else:
                    self._send_json(js_lookup(q, gem_lvl=gem_lvl))
            else:
                self._send_json({"error": "Not found"}, 404)

        def do_POST(self):
            if not is_allowed_loopback_request(self.headers, port):
                self._send_json({"error": "Forbidden"}, 403)
                return
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/shutdown":
                self._send_json({"ok": True})
                _cleanup_edge_proc()
                threading.Thread(target=lambda: os._exit(0), daemon=True).start()
                return
            if parsed.path in ("/search_raw", "/search_items", "/travel_hideout"):
                body, err_msg, status_code = read_validated_json_body(self.headers, self.rfile)
                if err_msg or body is None:
                    self._send_json({"error": err_msg or "Invalid request"}, status_code)
                    return
                if parsed.path == "/search_items":
                    qs = urllib.parse.parse_qs(parsed.query)
                    try:
                        lim = int(qs.get("limit", ["20"])[0])
                    except (ValueError, TypeError):
                        lim = 20
                    self._send_json(js_search_items(body, limit=lim))
                elif parsed.path == "/travel_hideout":
                    self._send_json(js_travel_hideout(body))
                else:
                    self._send_json(js_search_raw(body))
            else:
                self._send_json({"error": "Not found"}, 404)

    class _ReusableServer(http.server.ThreadingHTTPServer):
        allow_reuse_address = True

    server = _ReusableServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    try:
        import webview
        win = webview.create_window(
            TRADE_WINDOW_TITLE,
            TRADE_URL,
            width=1100,
            height=760,
            hidden=not show_on_start,
        )
        win_ref["win"] = win

        def on_closing():
            win.hide()
            return False

        win.events.closing += on_closing
        webview.start(private_mode=False, storage_path=storage_dir, gui="edgechromium")
    except Exception as e:
        print(f"WebView2 fallback -> Edge CDP ({e})", file=sys.stderr)
        win_ref["win"] = None
        edge_exe = _find_edge_exe()
        if not edge_exe:
            raise RuntimeError(f"Brak WebView2/pythonnet oraz Microsoft Edge: {e}")
        cdp_port = port + 1
        win_ref["cdp_port"] = cdp_port
        edge_profile = os.path.join(storage_dir, "EdgeCDP")
        os.makedirs(edge_profile, exist_ok=True)
        cmd = [
            edge_exe,
            f"--app={TRADE_URL}",
            f"--user-data-dir={edge_profile}",
            f"--remote-debugging-port={cdp_port}",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        proc = subprocess.Popen(cmd)
        win_ref["edge_proc"] = proc
        proc.wait()


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else 18765
    sdir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "trade_session")
    vis = (sys.argv[3] == "1") if len(sys.argv) > 3 else True
    run_trade_bridge(p, sdir, vis)
