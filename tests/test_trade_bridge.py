import io
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from item_price_checker import build_trade_query, parse_poe2_clipboard
from trade_bridge import (
    TradeBridgeClient,
    is_allowed_loopback_request,
    read_validated_json_body,
)


class TestTradeBridge(unittest.TestCase):
    def test_loopback_security_blocks_csrf_and_dns_rebinding(self) -> None:
        self.assertTrue(is_allowed_loopback_request({"Host": "127.0.0.1:18765"}, 18765))
        self.assertTrue(is_allowed_loopback_request({"Host": "localhost:18765"}, 18765))
        self.assertFalse(is_allowed_loopback_request({"Host": "127.0.0.1:18765", "Origin": "https://evil.test"}, 18765))
        self.assertFalse(is_allowed_loopback_request({"Host": "127.0.0.1:18765", "Sec-Fetch-Site": "cross-site"}, 18765))
        self.assertFalse(is_allowed_loopback_request({"Host": "rebind.attacker.com:18765"}, 18765))

    def test_read_validated_json_body_rejects_oversized_and_invalid(self) -> None:
        raw_ok = b'{"query": {"status": {"option": "available"}}}'
        body, err, code = read_validated_json_body({"Content-Length": str(len(raw_ok))}, io.BytesIO(raw_ok), max_bytes=1024)
        self.assertEqual(code, 200)
        self.assertIsNone(err)
        self.assertIsNotNone(body)

        # Zamiast uciąć duży JSON, zwraca 413
        body_big, err_big, code_big = read_validated_json_body({"Content-Length": "2048"}, io.BytesIO(b"{}" * 1024), max_bytes=1024)
        self.assertIsNone(body_big)
        self.assertEqual(code_big, 413)
        self.assertIn("limit", err_big)

        # Uszkodzony JSON -> 400
        bad = b'{"query": '
        body_bad, _err_bad, code_bad = read_validated_json_body({"Content-Length": str(len(bad))}, io.BytesIO(bad), max_bytes=1024)
        self.assertIsNone(body_bad)
        self.assertEqual(code_bad, 400)

    def test_client_thread_safe_cache_and_relaxed_retry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cpath = os.path.join(td, "trade_cache.json")
            client = TradeBridgeClient(port=18765, cache_path=cpath)
            client.set_cached("u:Headhunter:Heavy Belt", 42.0, "42.00 div", persist=True)
            self.assertEqual(client.get_cached("u:Headhunter:Heavy Belt"), (42.0, "42.00 div"))

            client2 = TradeBridgeClient(port=18765, cache_path=cpath)
            self.assertEqual(client2.get_cached("u:Headhunter:Heavy Belt"), (42.0, "42.00 div"))

            item = parse_poe2_clipboard("Item Class: Rings\nRarity: Rare\nTest\nRuby Ring\n--------\n+80 to maximum Life")
            calls = []

            def fake_search(payload, timeout=15.0):
                calls.append(payload)
                if len(calls) == 1:
                    return {"total": 0, "prices": []}
                return {"total": 3, "prices": [{"amount": 2, "currency": "divine"}]}

            with patch.object(client, "search_raw", side_effect=fake_search):
                res, used_rel = client.search_raw_with_relax(
                    item,
                    [("explicit.stat_life", 70.0)],
                    build_trade_query,
                    closing_event=threading.Event(),
                    delay_sec=0.0,
                )
            self.assertTrue(used_rel)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[1]["query"]["stats"][0]["filters"][0]["value"]["min"], 63.0)
            self.assertEqual(res["prices"][0]["amount"], 2)

            # Przy błędzie 429 nie wolno wysyłać drugiego zapytania -10%
            calls_429 = []
            with patch.object(client, "search_raw", side_effect=lambda p, timeout=15.0: (calls_429.append(p) or {"error": "Search HTTP 429"})):
                res429, used429 = client.search_raw_with_relax(
                    item, [("explicit.stat_life", 70.0)], build_trade_query, delay_sec=0.0
                )
            self.assertFalse(used429)
            self.assertEqual(len(calls_429), 1)
            self.assertIn("429", res429["error"])

    def test_whisper_endpoint_sets_xmlhttprequest_header(self) -> None:
        tb_path = os.path.join(ROOT, "trade_bridge.py")
        with open(tb_path, "r", encoding="utf-8") as f:
            src = f.read()
        idx = src.find("'/api/trade2/whisper'")
        self.assertGreater(idx, 0)
        snippet = src[idx:idx + 220]
        self.assertIn("X-Requested-With", snippet)
        self.assertIn("XMLHttpRequest", snippet)

    def test_show_window_restores_and_focuses_trade_window(self) -> None:
        client = TradeBridgeClient(port=18765)
        with patch.object(client, "_get_json", return_value={"ok": True, "hwnd": 12345}) as m_get, \
                patch("trade_bridge.bring_trade_window_to_front", return_value=12345) as m_front:
            self.assertTrue(client.show_window())
        m_get.assert_called_once_with("/show", timeout=2.0)
        m_front.assert_called_once_with(hwnd=12345, title_prefix="PoE 2 Trade")

        tb_path = os.path.join(ROOT, "trade_bridge.py")
        with open(tb_path, "r", encoding="utf-8") as f:
            src = f.read()
        idx = src.find('elif parsed.path == "/show":')
        self.assertGreater(idx, 0)
        self.assertIn(".restore()", src[idx:idx + 360])


if __name__ == "__main__":
    unittest.main()
