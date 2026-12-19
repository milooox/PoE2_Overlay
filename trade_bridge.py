import base64
import ctypes
import hashlib
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

TRADE_URL = "https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast"
API_SEARCH = "/api/trade2/search/poe2/Conquerors%20of%20Wraeclast"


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

    sock = socket.create_connection((host, port), timeout=12)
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
            "id": 1,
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
                if msg.get("id") == 1:
                    val = msg.get("result", {}).get("result", {}).get("value")
                    return val if isinstance(val, dict) else {"error": "Pusta odpowiedź z Trade"}
        return {"error": "Brak odpowiedzi CDP"}
    finally:
        sock.close()


def run_trade_bridge(port: int, storage_dir: str, show_on_start: bool = True) -> None:
    os.makedirs(storage_dir, exist_ok=True)
    _unblock_pythonnet_dlls()
    win_ref = {"win": None, "cdp_port": None}

    def js_lookup(name: str, gem_lvl: int | None = None) -> dict:
        win = win_ref["win"]
        cdp_port = win_ref["cdp_port"]
        if win is None and cdp_port is None:
            return {"error": "Brak okna WebView2"}

        # Używamy synchronicznego XMLHttpRequest wewnątrz zalogowanej sesji Edge WebView2
        # (pywebview evaluate_js nie czeka na async Promise)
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
        try:
            if win is not None:
                res = win.evaluate_js(js)
                return res if isinstance(res, dict) else {"error": "Pusta odpowiedź z Trade"}
            return _cdp_eval_js(cdp_port, js)
        except Exception as e:
            return {"error": str(e)}

    def js_search_raw(payload_str: str) -> dict:
        win = win_ref["win"]
        cdp_port = win_ref["cdp_port"]
        if win is None and cdp_port is None:
            return {"error": "Brak okna WebView2"}
        js = f"""
        (function() {{
            try {{
                var xhr = new XMLHttpRequest();
                xhr.open('POST', {json.dumps(API_SEARCH)}, false);
                xhr.setRequestHeader('Content-Type', 'application/json');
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
        try:
            if win is not None:
                res = win.evaluate_js(js)
                return res if isinstance(res, dict) else {"error": "Pusta odpowiedź z Trade"}
            return _cdp_eval_js(cdp_port, js)
        except Exception as e:
            return {"error": str(e)}

    def js_search_items(payload_str: str, limit: int = 20) -> dict:
        win = win_ref["win"]
        cdp_port = win_ref["cdp_port"]
        if win is None and cdp_port is None:
            return {"error": "Brak okna WebView2"}
        lim = max(1, min(20, int(limit)))
        js = f"""
        (function() {{
            try {{
                var xhr = new XMLHttpRequest();
                xhr.open('POST', {json.dumps(API_SEARCH)}, false);
                xhr.setRequestHeader('Content-Type', 'application/json');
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
                        sockets: (r.item.sockets || []).length
                    }};
                }}).filter(Boolean);
                return {{ total: sData.total || 0, items: items, query_id: sData.id || '' }};
            }} catch (e) {{
                return {{ error: String(e) }};
            }}
        }})()
        """
        try:
            if win is not None:
                res = win.evaluate_js(js)
                return res if isinstance(res, dict) else {"error": "Pusta odpowiedź z Trade"}
            return _cdp_eval_js(cdp_port, js)
        except Exception as e:
            return {"error": str(e)}

    def js_travel_hideout(payload_str: str) -> dict:
        win = win_ref["win"]
        cdp_port = win_ref["cdp_port"]
        if win is None and cdp_port is None:
            return {"error": "Brak okna WebView2"}
        js = f"""
        (function() {{
            try {{
                var xhr = new XMLHttpRequest();
                xhr.open('POST', '/api/trade2/whisper', false);
                xhr.setRequestHeader('Content-Type', 'application/json');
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
        try:
            if win is not None:
                res = win.evaluate_js(js)
                return res if isinstance(res, dict) else {"error": "Pusta odpowiedź"}
            return _cdp_eval_js(cdp_port, js)
        except Exception as e:
            return {"error": str(e)}

    def js_get_stats() -> dict:
        win = win_ref["win"]
        cdp_port = win_ref["cdp_port"]
        if win is None and cdp_port is None:
            return {"error": "Brak okna WebView2"}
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
        try:
            if win is not None:
                res = win.evaluate_js(js)
                return res if isinstance(res, dict) else {"error": "Pusta odpowiedź stats"}
            return _cdp_eval_js(cdp_port, js)
        except Exception as e:
            return {"error": str(e)}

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
            if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site") == "cross-site":
                self._send_json({"error": "Forbidden"}, 403)
                return
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/ping":
                self._send_json({"ok": True})
            elif parsed.path == "/show":
                if win_ref["win"]:
                    win_ref["win"].show()
                self._send_json({"ok": True})
            elif parsed.path == "/hide":
                if win_ref["win"]:
                    win_ref["win"].hide()
                self._send_json({"ok": True})
            elif parsed.path == "/stats":
                self._send_json(js_get_stats())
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
            if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site") == "cross-site":
                self._send_json({"error": "Forbidden"}, 403)
                return
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/search_raw", "/search_items", "/travel_hideout"):
                try:
                    clen = max(0, min(int(self.headers.get("Content-Length", "0") or 0), 131072))
                except ValueError:
                    clen = 0
                body = self.rfile.read(clen).decode("utf-8", errors="ignore")
                if parsed.path == "/search_items":
                    self._send_json(js_search_items(body))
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
            "PoE 2 Trade — Zaloguj się i zminimalizuj / schowaj",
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
        proc.wait()


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else 18765
    sdir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "trade_session")
    vis = (sys.argv[3] == "1") if len(sys.argv) > 3 else True
    run_trade_bridge(p, sdir, vis)
