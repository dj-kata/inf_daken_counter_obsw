"""Main-window label behavior tests."""

import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from src.config import Config
from src.main_window import ElidedLabel, MainWindowUI, detect_mode
from src.network_info import MobileScoreDiscovery, NetworkInterface
from src.result_database import ResultDatabase


class ElidedLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_long_text_is_single_line_and_available_as_tooltip(self):
        full_text = "とても長い曲名 " * 20
        label = ElidedLabel()
        label.resize(120, 24)
        label.setText(full_text)

        self.assertNotEqual(label.text(), full_text)
        self.assertIn("…", label.text())
        self.assertNotIn("\n", label.text())
        self.assertEqual(label.toolTip(), full_text)

    def test_short_text_does_not_need_tooltip(self):
        label = ElidedLabel()
        label.resize(300, 24)
        label.setText("短い曲名")

        self.assertEqual(label.text(), "短い曲名")
        self.assertEqual(label.toolTip(), "")


class MobileScorePortLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self, port):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = str(Path(directory.name) / "config.json")
        cfg = Config(path)
        cfg.mobile_score_server_enabled = True
        cfg.mobile_score_server_interface = "LAN"
        cfg.mobile_score_server_port = port
        cfg.save_config()

        window = MainWindowUI(Config(path))
        self.addCleanup(window.deleteLater)
        for field in ("mobile_score_url", "obs_status", "keystroke", "mode",
                      "uptime", "result_count", "last_song"):
            setattr(window, field + "_label", QLabel("pending", window))
        window.obs_manager = Mock()
        window.obs_manager.get_status.return_value = ("ready", True)
        window.obs_manager.compact_status_message.return_value = "ready"
        window.current_mode = detect_mode.init
        window.start_time = time.time()
        window.today_judge = SimpleNamespace(notes=987)
        window.play_count, window.last_saved_song = 1, "test"
        discovery = MobileScoreDiscovery(
            enumerate_interfaces=lambda: [NetworkInterface("LAN", "192.168.1.2")],
        )
        window._mobile_score_discovery = discovery
        self.addCleanup(discovery.close)
        return window, discovery

    def assert_regular_labels_refresh(self, window):
        self.assertEqual(window.obs_status_label.text(), "ready")
        self.assertEqual(window.mode_label.text(), window.ui.mode.init)
        self.assertRegex(window.uptime_label.text(), r"^\d{2}:\d{2}:\d{2}$")
        self.assertEqual(window.keystroke_label.text(), "987")
        self.assertEqual(window.result_count_label.text(), "1")
        self.assertEqual(window.last_song_label.text(), "test")

    def test_saved_port_and_http_signature_agree_and_other_labels_refresh(self):
        for value, expected in (("invalid", 8787), (None, 8787), (" 9888 ", 9888)):
            with self.subTest(value=value):
                window, discovery = self.make_window(value)
                self.assertEqual(ResultDatabase._mobile_config_signature(window), (True, "0.0.0.0", expected))
                window._refresh_mobile_score_url()
                self.assertIsNotNone(discovery._job)
                worker = discovery._job[1]
                worker.join(2)
                self.assertFalse(worker.is_alive())
                window.update_display()
                self.assert_regular_labels_refresh(window)
                self.assertIn(f'href="http://192.168.1.2:{expected}/"', window.mobile_score_url_label.text())

    def test_unexpected_url_error_clears_link_without_stopping_other_labels_or_relogging(self):
        window, _ = self.make_window(8787)
        window.mobile_score_url_label.setText('<a href="http://old/">old</a>')
        with patch.object(window, "_mobile_score_url_text", side_effect=RuntimeError("test")) as url, \
                patch("src.main_window.logger") as logger:
            window.update_display()
            window.update_display()
            self.assert_regular_labels_refresh(window)
            self.assertEqual(window.mobile_score_url_label.text(), window.ui.main.mobile_score_url_unavailable)
            logger.debug.assert_called_once()
            # A good refresh resets the suppression, so a later failure is diagnosed.
            url.side_effect = None
            url.return_value = "recovered"
            window.update_display()
            self.assertEqual(window.mobile_score_url_label.text(), "recovered")
            url.side_effect = RuntimeError("again")
            window.update_display()
            self.assertEqual(logger.debug.call_count, 2)
            self.assertEqual(window.mobile_score_url_label.text(), window.ui.main.mobile_score_url_unavailable)


if __name__ == "__main__":
    unittest.main()
