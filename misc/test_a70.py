"""Regression cases for account boundaries, shutdown and delayed saves."""
import asyncio
import copy
import json
import os
from pathlib import Path
import threading
import time
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from PySide6.QtWidgets import QApplication
from misc import test_review_probes as probes
from misc.test_recognition_loop import window_method
from src import config_dialog as dialogs
from src.classes import detect_mode, Judge
from src.result import BpiArenaAverage, BpiDetail, OneResult
from src.websocket_server import DataWebSocketServer


class AccountTests(unittest.TestCase):
    setUp = probes.ReviewProbes.setUp
    row = probes.ReviewProbes.row
    selection = probes.ReviewProbes.selection

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def run_worker(self, worker, paused, resume, action):
        worker.start()
        try:
            self.assertTrue(paused.wait(5))
            action()
        finally:
            resume.set()
            self.assertTrue(worker.wait(5000))
            self.app.processEvents()

    def test_v2_account_change(self):
        db = self.db
        path = db.storage_path
        paused, resume = threading.Event(), threading.Event()
        worker = dialogs.PklImportWorker("unused", db)
        original = db.persist_one

        def save(row, **kwargs):
            if row.title == "S2":
                paused.set()
                if not resume.wait(5):
                    raise TimeoutError
            return original(row, **kwargs)

        def switch():
            play = self.row("PLAY")
            play.detect_mode, play.judge = detect_mode.play, Judge(pg=100)
            original(play)
            db.switch_storage(path.with_name("second.sqlite"))

        rows = [self.selection("S1"), self.selection("S2")]
        with patch.object(dialogs, "load_v2_results", return_value=(rows, 2)), patch.object(db, "persist_one", save):
            self.run_worker(worker, paused, resume, switch)
        db.load()
        self.assertEqual([r.title for r in db.results], [])
        db.switch_storage(path)
        self.assertEqual([r.title for r in db.results], ["S1", "PLAY"])

    def test_image_isolation(self):
        paused, resume = threading.Event(), threading.Event()
        path = self.db.storage_path.with_name("file.png")
        path.touch()
        os.utime(path, (1681000000, 1681000000))
        make_row = self.row

        class Reader:
            screen = "LIVE"

            def update_screen_from_file(self, name):
                self.screen = "FILE"
                paused.set()
                if not resume.wait(5):
                    raise TimeoutError

            def is_result(self):
                return True

            def read_result_screen(self):
                return SimpleNamespace(result=make_row(self.screen))

        live = Reader()
        seen = []
        def update():
            seen.append(live.screen)
            live.screen = "LIVE"

        with patch.object(dialogs, "ScreenReader", Reader):
            worker = dialogs.ImageImportWorker(str(path.parent), self.db)
            self.run_worker(worker, paused, resume, update)
        self.db.load()
        self.assertEqual([(r.title, r.timestamp) for r in self.db.results], [("FILE", 1681000000)])
        self.assertEqual(seen, ["LIVE"])

    def test_round_trip_and_cancelled_prefix(self):
        db = self.db
        path = db.storage_path
        rows = [self.selection("A"), self.selection("B")]
        path.with_name("file.png").touch()
        image = dialogs.ImageImportWorker(str(path.parent), db)
        v2 = dialogs.PklImportWorker("unused", db)
        db.switch_storage(path.with_name("other.sqlite"))
        db.switch_storage(path)
        with patch.object(dialogs, "ScreenReader") as reader, patch.object(
                dialogs, "load_v2_results", return_value=(rows, 2)):
            reader.return_value.read_result_screen.return_value.result = self.row("FILE")
            for worker in (image, v2):
                worker.start()
                self.assertTrue(worker.wait(5000))
                self.assertIsNotNone(worker.failure)
                self.assertEqual(worker.registered, 0)
            self.assertFalse(db.results)

            worker = dialogs.PklImportWorker("unused", db)
            save = db.persist_one
            def cancel(row, **kwargs):
                result = save(row, **kwargs)
                worker.cancel()
                return result
            with patch.object(db, "persist_one", cancel):
                worker.start()
                self.assertTrue(worker.wait(5000))
            db.load()
            self.assertEqual([r.title for r in db.results], ["A"])
            retry = dialogs.PklImportWorker("unused", db)
            retry.start()
            self.assertTrue(retry.wait(5000))
            self.assertEqual(retry.registered, 1)
            db.load()
            self.assertEqual([r.title for r in db.results], ["A", "B"])

    def test_dialog_cannot_close_during_import(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from src.config import Config
        from PySide6.QtWidgets import QWidget
        parent = QWidget()
        parent._active_imports = set()
        dialog = dialogs.ConfigDialog(Config(str(self.db.storage_path.with_suffix(".json"))),
                                      self.db, parent=parent)
        paused, resume = threading.Event(), threading.Event()
        def load(path):
            paused.set()
            resume.wait(5)
            return [], 0
        dialog.show()
        with patch.object(dialogs, "load_v2_results", load):
            worker = dialog.pkl_import_worker = dialogs.PklImportWorker("unused", self.db)
            dialog._start_import(worker)
            try:
                self.assertTrue(paused.wait(5))
                self.assertIn(worker, parent._active_imports)
                dialog.accept()
                dialog.reject()
                QTest.keyClick(dialog, Qt.Key_Escape)
                self.assertFalse(dialog.close())
                self.assertTrue(dialog.isVisible())
            finally:
                resume.set()
                self.assertTrue(worker.wait(5000))
        self.app.processEvents()
        self.assertFalse(parent._active_imports)
        self.assertTrue(dialog.close())

    def test_csv_failure_allows_shutdown(self):
        w = Mock(_closing=True, _waiting_for_capture=True, _shutdown_complete=False,
                 _obs_disconnected=False, _rival_shutdown_complete=False, score_viewer=None)
        w.obs_manager.spout_capture.stop.side_effect = [False, False, True]
        w.result_database.ws_thread = None
        path = self.db.storage_path.with_name("bad.csv")
        path.touch()
        w.config.csv_export_path = str(path)
        w.result_database.write_best_csv = Mock(wraps=self.db.write_best_csv)
        w.save_window_geometry.side_effect = PermissionError
        cache = Mock(side_effect=PermissionError)
        w.result_database.shutdown_servers.side_effect = [OSError, None]
        w._shutdown_dependencies = MethodType(window_method("_shutdown_dependencies"), w)
        w._shutdown_dependencies.__func__.__globals__.update(logger=Mock(), bpim2_savecache=cache)
        finish = window_method("_finish_shutdown")
        finish.__globals__["logger"] = Mock()
        w.voice_guidance.is_finished.return_value = False
        w.result_database.ws_thread = Mock()
        w.result_database.ws_thread.is_alive.return_value = True
        w.obs_manager.disconnect.side_effect = [False, True]
        for _ in range(3):
            finish(w)
        self.assertFalse(w._shutdown_complete)
        deadline = time.monotonic() + 5
        while w._shutdown_pending and time.monotonic() < deadline:
            self.app.processEvents()
            finish(w)
        self.assertFalse(w._shutdown_pending)
        w.close.assert_not_called()
        w.result_database.ws_thread.is_alive.return_value = False
        finish(w)
        w.close.assert_not_called()
        w.voice_guidance.is_finished.return_value = True
        finish(w)
        finish(w)
        cache.assert_called_once()
        w.save_window_geometry.assert_called_once()
        w.result_database.write_best_csv.assert_called_once()
        w.tweet.assert_called_once()
        self.assertEqual(w.result_database.shutdown_servers.call_count, 2)
        w.execute_obs_triggers.assert_called_once_with("app_end")
        w.close.assert_called_once()

    def test_expired_retry(self):
        db = self.db
        row = self.row("A")
        db.persist_one(row)
        key = (1, db.database, row.id, "A", row.play_style, row.difficulty, row.score)
        w = Mock(_closing=False, result_database=db, _bpim2_retries={}, score_viewer=None)
        w._bpim2_fetch_key.return_value = key
        timer = Mock()
        w._store_bpim2 = MethodType(window_method("_store_bpim2"), w)
        w._store_bpim2.__func__.__globals__.update(logger=Mock(), QTimer=timer)
        old = BpiDetail(12.34, "bpim2", [BpiArenaAverage("A1", 1000)])
        new = BpiDetail(21.50, "bpim2", [BpiArenaAverage("A1", 1100)])
        with patch.object(db.database, "update_result", side_effect=OSError):
            w._store_bpim2(copy.deepcopy(row), old, key)
        retry = timer.singleShot.call_args.args[1]
        with patch.object(db, "broadcast_today_stats_data") as publish:
            w._store_bpim2(copy.deepcopy(row), new, key)
            retry()
            db.load()
            self.assertEqual(db.results[0].bpim2, 21.5)
            self.assertEqual(db.results[0].bpim2_arena_averages, new.arena_averages)
            publish.assert_called_once()
        self.assertFalse(w._bpim2_retries)

        revised = BpiDetail(21.50, "bpim2", [BpiArenaAverage("A1", 1200)])
        with patch.object(db.database, "update_result", side_effect=OSError) as write:
            w._store_bpim2(copy.deepcopy(row), new, key)
            write.assert_not_called()
            w._store_bpim2(copy.deepcopy(row), old, key)
            stale = timer.singleShot.call_args.args[1]
            w._store_bpim2(copy.deepcopy(row), revised, key)
            latest = timer.singleShot.call_args.args[1]
        with patch.object(db, "broadcast_today_stats_data") as publish:
            stale()
            publish.assert_not_called()
            latest()
            publish.assert_called_once()
        db.load()
        self.assertEqual(db.results[0].bpim2_arena_averages, revised.arena_averages)
        self.assertFalse(w._bpim2_retries)

    def test_uncommitted_match(self):
        row = self.selection("pending")
        self.assertTrue(self.db.add(row))
        self.assertEqual(self.db.persist_one(copy.deepcopy(row)), "rejected")
        self.db.load()
        self.assertFalse(self.db.results)

    def test_duplicate_scan(self):
        rows = [self.selection(str(i)) for i in range(250)]
        for row in rows:
            self.db.persist_one(row)
        self.db.load()
        with patch.object(OneResult, "__eq__", autospec=True, side_effect=OneResult.__eq__) as eq:
            for row in rows:
                self.assertEqual(self.db.persist_one(row), "duplicate")
            self.assertLessEqual(eq.call_count, 31375)
        self.assertEqual(len(self.db.results), 250)


class AccountSocketTests(unittest.IsolatedAsyncioTestCase):
    async def test_switch_discards_running_pending_and_late_messages(self):
        server = DataWebSocketServer()
        server.loop = asyncio.get_running_loop()
        started = asyncio.Event()
        received = []

        async def send(message):
            if "running" in message:
                started.set()
                await asyncio.Event().wait()
            received.append(json.loads(message))

        slow = Mock(send=AsyncMock(side_effect=send))
        await server.register_client(slow)
        server._deliver("history_cursong", "old-running")
        await started.wait()
        server._deliver("rival_images", "old-image")
        server.update_option_data("old-pending")
        old = server.generation
        await asyncio.wrap_future(server.begin_account_switch())
        client = Mock(send=AsyncMock(side_effect=send))
        await server.register_client(client)
        self.assertFalse(received)
        await asyncio.wrap_future(server.finish_account_switch())
        server.update_history_cursong_data("old-late", generation=old)
        await server.send_latest_data(client)
        await asyncio.sleep(0)
        self.assertNotIn("old", str(received))
        self.assertIn({"type": "history_cursong", "data": {}}, received)
        self.assertIn({"type": "rival_images", "data": {"items": []}}, received)
        server.update_history_cursong_data("fresh")
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        self.assertIn("fresh", str(received))
        self.assertFalse(server._writers)

    async def test_no_clients_delayed_stats_and_filtered_reconnect(self):
        server = DataWebSocketServer()
        server.loop = asyncio.get_running_loop()
        db = probes.ResultDatabase.__new__(probes.ResultDatabase)
        db.ws_server = server
        started, resume = threading.Event(), threading.Event()

        def delayed(start_time):
            started.set()
            if not resume.wait(5):
                raise TimeoutError
            return {"account": "old"}

        db.get_today_stats_data = delayed
        task = asyncio.create_task(asyncio.to_thread(db.broadcast_today_stats_data, 0))
        try:
            self.assertTrue(await asyncio.to_thread(started.wait, 5))
            for topic in ("history_cursong", "option", "rival_images", "today_stats", "graph"):
                server._deliver(topic, {"account": "old"})
            await asyncio.wrap_future(server.begin_account_switch())
            await asyncio.wrap_future(server.finish_account_switch({"graph": {"account": "new"}}))
        finally:
            resume.set()
            await task
        await asyncio.sleep(0)
        for path, count in (("/", 7), ("/?topics=graph", 1)):
            socket = Mock(send=AsyncMock(), request=SimpleNamespace(path=path))
            await server.register_client(socket)
            await server.send_latest_data(socket)
            self.assertEqual(socket.send.await_count, count * 2)
            self.assertNotIn("old", str(socket.send.await_args_list))
            self.assertIn("new", str(socket.send.await_args_list))
            await server.unregister_client(socket)
        self.assertFalse(server._queues)
        self.assertFalse(server._writers)
