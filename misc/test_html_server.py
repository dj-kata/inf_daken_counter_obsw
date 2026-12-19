"""Run: .codex-venv/bin/python -B -m unittest misc.test_html_server"""

from http.client import HTTPConnection
from pathlib import Path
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

    def test_uses_core_server_without_port_reuse(self):
        self.assertIsInstance(self.server.httpd, LoopbackHTTPServer)
        self.assertEqual(self.server.httpd.server_address[0], "127.0.0.1")
        self.assertFalse(self.server.httpd.allow_reuse_address)

    def test_preserves_overlay_and_shared_css_paths(self):
        self.assertEqual(self.request("/template/overlay.html"), (200, "no-cache", b"overlay"))
        self.assertEqual(self.request("/out/websocket.css"), (200, "no-cache", b"overlay css"))

    def test_keeps_non_overlay_files_unavailable(self):
        self.assertEqual(self.request("/config.json")[0], 404)
        self.assertEqual(self.request("/out/other.css")[0], 404)


if __name__ == "__main__":
    unittest.main()
