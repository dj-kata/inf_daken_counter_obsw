"""Run: .codex-venv/bin/python -B -m unittest misc.test_html_server"""

from http.client import HTTPConnection
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from stream_helper_core.loopback_http import LoopbackHTTPServer

from src.html_server import HtmlCatalogHTTPServer


class HtmlServerSocketTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        (root / "template").mkdir()
        (root / "out").mkdir()
        (root / "template" / "overlay.html").write_text("overlay", encoding="utf-8")
        (root / "out" / "websocket.css").write_text("overlay css", encoding="utf-8")
        (root / "out" / "other.css").write_text("private", encoding="utf-8")
        (root / "config.json").write_text("{}", encoding="utf-8")
        self.server = HtmlCatalogHTTPServer(root)
        self.assertIsNotNone(self.server.start(0))
        self.addCleanup(self.server.stop)

    def test_conflict_then_restart_on_configured_port(self):
        port = self.server.httpd.server_port
        other = HtmlCatalogHTTPServer(self.server.application_root)
        self.addCleanup(other.stop)
        with self.assertLogs("src.html_server", level="ERROR"):
            self.assertIsNone(other.start(port))
        self.assertIsNone(other.httpd)
        self.assertIsNone(other.port)
        self.server.stop()
        self.server.stop()
        self.assertEqual(self.server.start(port), port)
        self.assertEqual(self.server.httpd.server_port, port)
        self.assertEqual(self.request("/template/overlay.html")[0], 200)

    def request(self, path):
        client = HTTPConnection("127.0.0.1", self.server.httpd.server_port, timeout=2.0)
        try:
            client.request("GET", path)
            response = client.getresponse()
            return response.status, response.getheader("Cache-Control"), response.read()
        finally:
            client.close()

    def test_uses_core_server_with_platform_port_reuse(self):
        self.assertIsInstance(self.server.httpd, LoopbackHTTPServer)
        self.assertEqual(self.server.httpd.server_address[0], "127.0.0.1")
        # Windows では二重待受を避けるため無効、POSIX では TIME_WAIT 中の
        # 再確保だけを許すため有効にする。
        self.assertEqual(
            self.server.httpd.allow_reuse_address, sys.platform != "win32"
        )

    @unittest.skipIf(sys.platform == "win32", "POSIX の TIME_WAIT 再確保の確認")
    def test_restart_same_port_immediately_after_request(self):
        # 配信直後に停止して同じポートへ戻しても、TIME_WAIT で
        # 再確保に失敗しないこと（ポート往復の回帰テスト）。
        port = self.server.httpd.server_port
        self.assertEqual(self.request("/template/overlay.html")[0], 200)
        self.server.stop()
        self.assertEqual(self.server.start(port), port)
        self.assertEqual(self.request("/template/overlay.html")[0], 200)

    def test_preserves_overlay_and_shared_css_paths(self):
        self.assertEqual(self.request("/template/overlay.html"), (200, "no-cache", b"overlay"))
        self.assertEqual(self.request("/out/websocket.css"), (200, "no-cache", b"overlay css"))

    def test_keeps_non_overlay_files_unavailable(self):
        self.assertEqual(self.request("/config.json")[0], 404)
        self.assertEqual(self.request("/out/other.css")[0], 404)


if __name__ == "__main__":
    unittest.main()
