"""Run: .codex-venv/bin/python -B -m unittest misc.test_app_shutdown"""

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


class AppShutdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(Path("notes_counter.pyw").read_text(encoding="utf-8"))
        window = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
        )
        methods = [
            node
            for node in window.body
            if isinstance(node, ast.FunctionDef) and node.name in ("_finish_shutdown", "closeEvent")
        ]
        cls.message_box = Mock()
        namespace = {"logger": Mock(), "QMessageBox": cls.message_box, "QTimer": Mock()}
        exec(
            compile(
                ast.Module(body=methods, type_ignores=[]),
                "notes_counter.pyw",
                "exec",
            ),
            namespace,
        )
        cls.finish_shutdown = staticmethod(namespace["_finish_shutdown"])
        cls.close_event = staticmethod(namespace["closeEvent"])

    def test_cancel_fetch_only_after_close_confirmed(self):
        window = Mock(_active_imports=False, _switching_account=False, _official_csv_worker=None,
                      _shutdown_complete=False, _closing=False, _pending_saves=True)
        self.message_box.Yes, self.message_box.No = 1, 2
        self.message_box.question.side_effect = [2, 1]
        self.close_event(window, Mock())
        window.rival_manager.shutdown.assert_not_called()
        window._mobile_score_discovery.close.assert_not_called()
        self.assertFalse(window._closing)
        window._finish_shutdown.side_effect = lambda: window.rival_manager.shutdown.assert_called_once()
        self.close_event(window, Mock())
        window._finish_shutdown.assert_called_once()
        window._mobile_score_discovery.close.assert_called_once()

    def test_capture_is_stopped_before_dependencies_and_completion(self):
        window = SimpleNamespace(
            _waiting_for_capture=True, _shutdown_pending={}, _shutdown_pool=None, statusBar=Mock(),
            _shutdown_complete=False, shutdown_retry_timer=Mock(), close=Mock(),
            obs_manager=Mock(), voice_guidance=Mock(), _shutdown_dependencies=Mock(),
        )
        window.obs_manager.spout_capture.stop.side_effect = [False, False, True]
        for _ in range(2):
            self.finish_shutdown(window)
            window._shutdown_dependencies.assert_not_called()
            window.close.assert_not_called()
        self.finish_shutdown(window)
        self.finish_shutdown(window)
        window._shutdown_dependencies.assert_called_once()
        window.close.assert_called_once()
        window.obs_manager.spout_capture.stop.assert_called_with(timeout=0)

    def test_songinfo_download_does_not_delay_shutdown(self):
        window = SimpleNamespace(
            _shutdown_pending={}, _shutdown_pool=None,
            _waiting_for_capture=False,
            songinfo_update_thread=Mock(is_alive=Mock(return_value=True)),
            voice_guidance=Mock(is_finished=Mock(return_value=True)),
            shutdown_retry_timer=None,
            _shutdown_complete=False,
            close=Mock(),
        )

        self.finish_shutdown(window)

        self.assertTrue(window._shutdown_complete)
        window.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
