import http.server
import json
import os
import sys
import threading
import urllib.parse
import webview

TRADE_URL = "https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast"
API_SEARCH = "/api/trade2/search/poe2/Conquerors%20of%20Wraeclast"


def run_trade_bridge(port: int, storage_dir: str, show_on_start: bool = True) -> None:
    os.makedirs(storage_dir, exist_ok=True)
    win_ref = {"win": None}

    def js_lookup(name: str, gem_lvl: int | None = None) -> dict:
        win = win_ref["win"]
        if win is None:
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
            res = win.evaluate_js(js)
            return res if isinstance(res, dict) else {"error": "Pusta odpowiedź z Trade"}
        except Exception as e:
            return {"error": str(e)}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send_json(self, obj: dict, code: int = 200) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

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

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    win = webview.create_window(
        "PoE 2 Trade — Zaloguj się i zminimalizuj / schowaj",
        TRADE_URL,
        width=1100,
        height=760,
        hidden=not show_on_start,
    )
    win_ref["win"] = win

    def on_closing():
        # Zamiast zamykać proces, chowamy okno żeby sesja działała w tle
        win.hide()
        return False

    win.events.closing += on_closing
    try:
        webview.start(private_mode=False, storage_path=storage_dir, gui="edgechromium")
    except Exception as e:
        print(f"WebView2 error: {e}", file=sys.stderr)
        raise


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else 18765
    sdir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "trade_session")
    vis = (sys.argv[3] == "1") if len(sys.argv) > 3 else True
    run_trade_bridge(p, sdir, vis)
