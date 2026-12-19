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
        method = next(
            node
            for node in window.body
            if isinstance(node, ast.FunctionDef) and node.name == "_finish_shutdown"
        )
        namespace = {"logger": Mock()}
        exec(
            compile(
                ast.Module(body=[method], type_ignores=[]),
                "notes_counter.pyw",
                "exec",
            ),
            namespace,
        )
        cls.finish_shutdown = staticmethod(namespace["_finish_shutdown"])

    def test_capture_is_stopped_before_dependencies_and_completion(self):
        window = SimpleNamespace(
            _waiting_for_capture=True, _obs_disconnected=True, _rival_shutdown_complete=True,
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
            _obs_disconnected=True,
            _waiting_for_capture=False,
            _rival_shutdown_complete=True,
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
