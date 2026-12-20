"""Mobile score response contracts through the actual application HTTP server."""

from contextlib import chdir
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from src.mobile_http_server import MobileScoreHTTPServer


class MobileResponseTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(chdir(temp.name))
        Path("template").mkdir()
        Path("template/mobile_score_viewer.html").write_text("曲目一覧", encoding="utf-8")
        Path("template/private.txt").write_text("not public", encoding="utf-8")
        Path("result.png").write_bytes(b"file-png")

        self.db = Mock(spec=[
            "get_mobile_folders_data", "get_mobile_history_data",
            "get_mobile_chart_detail_data", "get_mobile_result_image_data",
            "get_mobile_result_image_path", "generate_mobile_combined_result_image",
        ])
        self.db.get_mobile_folders_data.return_value = {"曲": ["曲目"]}
        self.db.get_mobile_history_data.return_value = {"history": []}
        self.db.get_mobile_chart_detail_data.side_effect = (
            lambda chart: {"chart": chart} if chart == "曲" else None
        )
        self.db.get_mobile_result_image_data.side_effect = lambda ts: b"memory-png" if ts == 1 else None
        self.db.get_mobile_result_image_path.side_effect = {
            2: Path("result.png"), 3: Path("missing.png"), 4: Path("template"),
        }.get
        self.db.generate_mobile_combined_result_image.side_effect = (
            lambda ids: b"memory-jpeg" if ids else None
        )
        self.server = MobileScoreHTTPServer(self.db, host="127.0.0.1", port=0)
        self.assertTrue(self.server.start())
        self.addCleanup(self.server.stop)

    def request(self, path):
        connection = HTTPConnection("127.0.0.1", self.server.httpd.server_port, timeout=2)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            body = response.read()
            self.assertEqual(response.getheader("Content-Length"), str(len(body)))
            return response.status, response.getheader("Content-Type"), response.getheader("Cache-Control"), body
        finally:
            connection.close()

    def test_html_and_json_cache_policy_and_utf8(self):
        html = (200, "text/html; charset=utf-8", "no-cache", "曲目一覧".encode())
        self.assertEqual(self.request("/"), html)
        self.assertEqual(self.request("/index.html"), html)
        json_type = "application/json; charset=utf-8"
        self.assertEqual(self.request("/api/folders"), (200, json_type, "no-store", '{"曲": ["曲目"]}'.encode()))
        self.assertEqual(self.request("/api/charts/%E6%9B%B2"), (200, json_type, "no-store", '{"chart": "曲"}'.encode()))
        self.assertEqual(self.request("/api/folders/history?limit=7&offset=2")[0], 200)
        self.db.get_mobile_history_data.assert_called_once_with(7, 2)

    def test_memory_and_file_image_cache_policy(self):
        self.assertEqual(self.request("/api/result-images/1"), (200, "image/png", "no-store", b"memory-png"))
        self.assertEqual(self.request("/api/result-images/2"), (200, "image/png", "no-cache", b"file-png"))
        self.assertEqual(
            self.request("/api/combined-result-image?ids=one,two"),
            (200, "image/jpeg", "no-store", b"memory-jpeg"),
        )
        self.db.generate_mobile_combined_result_image.assert_called_once_with(["one", "two"])

    def test_missing_routes_files_and_non_files_remain_404(self):
        for path, message in (
            ("/api/result-images/3", "file not found"),
            ("/api/result-images/4", "file not found"),
            ("/api/result-images/5", "image not found"),
            ("/api/charts/missing", "chart not found"),
            ("/api/unknown", "api not found"),
            ("/template/private.txt", "not found"),
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    self.request(path),
                    (404, "application/json; charset=utf-8", None, f'{{"error": "{message}"}}'.encode()),
                )

    def test_disconnect_during_normal_or_stopping_response(self):
        handler_type = self.server._make_handler()
        for error in (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            with self.subTest(error=error.__name__):
                handler = handler_type.__new__(handler_type)
                handler.path = "/api/folders"
                handler.send_response = Mock()
                handler.send_header = Mock()
                handler.end_headers = Mock()
                handler.wfile = Mock()
                handler.wfile.write.side_effect = error

                self.server._stopping.clear()
                handler.do_GET()
                handler.send_response.assert_called_once_with(200)
                handler.wfile.write.assert_called_once()

                handler.send_response.reset_mock()
                handler.wfile.write.reset_mock()
                self.server._stopping.set()
                handler.do_GET()
                handler.send_response.assert_called_once_with(503)
                handler.wfile.write.assert_called_once()

    def test_errors_and_server_restart(self):
        self.assertEqual(
            self.request("/api/folders/history?limit=invalid"),
            (500, "application/json; charset=utf-8", None, b'{"error": "internal error"}'),
        )
        self.server._stopping.set()
        self.assertEqual(
            self.request("/"),
            (503, "application/json; charset=utf-8", None, b'{"error": "server stopping"}'),
        )
        self.server.stop()
        self.assertTrue(self.server.start())
        self.assertEqual(self.request("/")[0], 200)


if __name__ == "__main__":
    unittest.main()
