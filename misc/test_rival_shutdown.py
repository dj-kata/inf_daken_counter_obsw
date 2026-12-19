"""Run: .codex-venv/bin/python -B -m unittest misc.test_rival_shutdown"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from threading import Event, Thread
import time
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from src.rival_data import RivalManager, RivalFetchWorker, RivalData


class RivalShutdownTests(unittest.TestCase):
    def test_shutdown_waits_for_running_worker(self):
        manager = RivalManager()
        manager._worker = worker = Mock()
        worker.isRunning.return_value = True

        self.assertFalse(manager.shutdown())

        worker.request_cancel.assert_called_once_with()
        self.assertIs(manager._worker, worker)

    def test_shutdown_releases_stopped_worker(self):
        manager = RivalManager()
        manager._worker = worker = Mock()
        worker.isRunning.return_value = False

        self.assertTrue(manager.shutdown())

        worker.request_cancel.assert_called_once_with()
        worker.deleteLater.assert_called_once_with()
        self.assertIsNone(manager._worker)


class RivalNetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.arrived = Event()
        self.release = Event()
        self.paths = []
        test = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                test.paths.append(self.path)
                if self.path == '/redirect':
                    self.send_response(302)
                    self.send_header('Location', '/ok')
                    self.end_headers()
                    return
                if self.path == '/error':
                    self.send_error(404)
                    return
                if self.path == '/headers':
                    test.arrived.set()
                    test.release.wait(5)
                    return
                self.send_response(200)
                self.end_headers()
                if self.path == "/bpi":
                    self.wfile.write(test.bpi)
                    return
                self.wfile.write('LV,Title,mode,Lamp,Score,rate,BP\n1,曲,SPA,CLEAR,123,,4\n'.encode())
                if self.path == '/body':
                    test.arrived.set()
                    test.release.wait(5)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{server.server_port}/'
        Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.manager = RivalManager()
        self.manager.rivals = [RivalData('old')]
        self.manager._save_cache = Mock()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(self.until, self.manager.shutdown)
        self.addCleanup(self.release.set)

    def until(self, condition, timeout=2):
        deadline = time.monotonic() + timeout
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            self.app.processEvents()
            time.sleep(0.005)

    def fetch(self, *names):
        self.manager.start_fetch([dict(name=n, url=self.url + n) for n in names])

    def check_cancel(self, *paths):
        with patch.object(RivalFetchWorker, '_parse_csv', autospec=True,
                          side_effect=RivalFetchWorker._parse_csv) as parse:
            self.fetch(*paths, 'never')
            self.assertTrue(self.arrived.wait(3))
            start = time.monotonic()
            self.until(self.manager.shutdown, 0.5)
            self.assertLess(time.monotonic() - start, 0.5)
            self.assertTrue(self.manager.shutdown())
            self.assertFalse(self.release.is_set())
            self.app.processEvents()
            self.assertEqual(parse.call_count, len(paths) - 1)
            self.assertEqual(self.paths, ['/' + p for p in paths])
            self.assertEqual(self.manager.rivals[0].name, 'old')
            self.manager._save_cache.assert_not_called()

    def test_before_headers(self):
        self.check_cancel('headers')

    def test_second_body(self):
        self.check_cancel('ok', 'body')

    def test_refetch_latest_only(self):
        self.fetch('headers')
        self.assertTrue(self.arrived.wait(3))
        self.fetch('never')
        self.fetch('redirect', 'error')
        self.until(lambda: self.manager._worker is None)
        self.assertEqual(self.paths, ['/headers', '/redirect', '/ok', '/error'])
        first, second = self.manager.rivals
        self.assertEqual(first.scores['曲', 'SPA'].score, 123)
        self.assertTrue(second.error)
        self.manager._save_cache.assert_called_once()

    def test_bpi_cp932(self):
        row = [""] * 40
        row[1], row[6], row[10] = "曲", "123", "CLEAR"
        self.bpi = ("バージョン,タイトル\n" + ",".join(row)).encode("cp932")
        self.manager.start_fetch([dict(name="bpi", url=self.url + "bpi", style="DP")])
        self.until(lambda: self.manager._worker is None)
        self.assertEqual(self.manager.rivals[0].scores["曲", "DPB"].score, 123)

    def test_remove_all(self):
        self.fetch('body')
        self.assertTrue(self.arrived.wait(3))
        self.fetch()
        self.until(lambda: self.manager._worker is None)
        self.assertEqual(self.manager.rivals, [])
        self.manager._save_cache.assert_called_once()

    def test_switch_before_queued_completion(self):
        self.fetch('ok')
        self.assertTrue(self.manager._worker.wait(3000))
        self.manager.switch_database(None)
        self.until(lambda: self.manager._worker is None)
        self.manager._save_cache.assert_not_called()

    def test_cancel_during_parse(self):
        def convert(lamp):
            self.arrived.set()
            self.release.wait(3)

        with patch('src.rival_data.convert_lamp', side_effect=convert) as convert_mock:
            with patch.object(RivalFetchWorker, '_download', return_value='header\n' + '1,x,SPA,CLEAR,1,,2\n' * 100):
                self.fetch('ok', 'never')
                self.assertTrue(self.arrived.wait(3))
                self.assertFalse(self.manager.shutdown())
                self.release.set()
                self.until(self.manager.shutdown)
                convert_mock.assert_called_once()
                self.manager._save_cache.assert_not_called()


if __name__ == "__main__":
    unittest.main()
