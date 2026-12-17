"""Run the app's close readiness and worker delivery with a real Qt event loop."""

import ast
from pathlib import Path
from threading import Thread, get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from stream_helper_core.qt import QtRelay, QtShutdownPoll


class AppShutdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        tree = ast.parse(Path("notes_counter.pyw").read_text(encoding="utf-8"))
        window = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
        )
        names = {"_shutdown_ready", "_finish_shutdown", "_download_songinfo_update"}
        methods = [node for node in window.body if isinstance(node, ast.FunctionDef) and node.name in names]
        namespace = {"logger": Mock(), "download_latest_songinfo": Mock(return_value=42)}
        exec(
            compile(ast.Module(body=methods, type_ignores=[]), "notes_counter.pyw", "exec"),
            namespace,
        )
        for name in names:
            setattr(cls, name, staticmethod(namespace[name]))

    def test_songinfo_download_does_not_delay_shutdown(self):
        window = SimpleNamespace(
            _obs_disconnected=True,
            _rival_shutdown_complete=True,
            songinfo_update_thread=Mock(is_alive=Mock(return_value=True)),
            voice_guidance=Mock(is_finished=Mock(return_value=True)),
            _shutdown_complete=False,
            close=Mock(),
        )
        poll = QtShutdownPoll(lambda: self._shutdown_ready(window))
        poll.finished.connect(lambda: self._finish_shutdown(window))
        poll.start()
        self.assertTrue(window._shutdown_complete)
        window.close.assert_called_once_with()
        window.songinfo_update_thread.is_alive.assert_not_called()

    def test_obs_and_spout_stop_is_retried_without_waiting_on_the_gui_thread(self):
        loop = QEventLoop()
        can_stop = [False]
        manager = Mock()
        manager.is_monitor_stopped.side_effect = lambda: can_stop[0]
        manager.disconnect.return_value = True
        window = SimpleNamespace(
            _obs_disconnected=False,
            _rival_shutdown_complete=True,
            voice_guidance=Mock(is_finished=Mock(return_value=True)),
            obs_manager=manager,
            _shutdown_complete=False,
            close=loop.quit,
        )
        poll = QtShutdownPoll(lambda: self._shutdown_ready(window), interval_ms=3)
        poll.finished.connect(lambda: self._finish_shutdown(window))
        poll.start()
        self.assertFalse(window._shutdown_complete)
        QTimer.singleShot(15, lambda: can_stop.__setitem__(0, True))
        QTimer.singleShot(1000, loop.quit)
        loop.exec()
        poll.stop()
        self.assertTrue(window._shutdown_complete)
        manager.disconnect.assert_called_once_with(wait=False)

    def test_songinfo_worker_result_is_delivered_on_the_gui_thread(self):
        loop = QEventLoop()
        relay = QtRelay()
        self.addCleanup(relay.close)
        window = SimpleNamespace(_songinfo_results=relay)
        delivered = []
        relay.received.connect(lambda message: (delivered.append((get_ident(), message)), loop.quit()))
        worker = Thread(target=self._download_songinfo_update, args=(window,))
        worker.start()
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(delivered, [])
        QTimer.singleShot(1000, loop.quit)
        loop.exec()
        self.assertEqual(delivered, [(get_ident(), (True, "曲情報DBを更新しました (42譜面)"))])


if __name__ == "__main__":
    unittest.main()
