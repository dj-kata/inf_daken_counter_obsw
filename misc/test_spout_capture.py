"""Spout-to-counter adapter tests; native recovery tests live in stream_helper_core."""

import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from stream_helper_core.spout import SpoutStatus, SpoutUnavailableError

from src.spout_capture import SpoutCapture


class SpoutCaptureTests(unittest.TestCase):
    def setUp(self):
        self.backend = Mock()
        self.backend.start.return_value = True
        self.backend.stop.return_value = True
        self.backend.latest_frame = None
        self.backend.status = SpoutStatus()
        patcher = patch("src.spout_capture.SpoutReceiver", return_value=self.backend)
        self.receiver_class = patcher.start()
        self.addCleanup(patcher.stop)
        self.capture = SpoutCapture()
        self.addCleanup(self.capture.stop)

    def test_blank_name_uses_original_obs_default_and_start_is_idempotent(self):
        self.assertTrue(self.capture.start("  "))
        self.assertFalse(self.capture.start("Spout_OBS_Filter"))
        self.assertEqual(self.receiver_class.call_args.args, ("Spout_OBS_Filter",))
        self.backend.start.assert_called_once_with()

    def test_rgb_is_resized_and_reused_for_callback_and_screen_reader(self):
        callback = Mock()
        self.capture.set_frame_callback(callback)
        self.capture.start("OBS")
        on_frame = self.receiver_class.call_args.kwargs["on_frame"]
        raw = np.array([[[20, 0, 0]], [[0, 0, 30]]], dtype=np.uint8)
        self.backend.latest_frame = raw
        with patch("src.spout_capture.TARGET_SIZE", (2, 2)), \
                patch("src.spout_capture.cv2.resize", wraps=cv2.resize) as resize:
            on_frame(raw)
            normalized = self.capture.get_latest_frame()
        resize.assert_called_once()
        self.assertIs(callback.call_args.args[0], normalized)
        self.assertEqual(normalized.tolist(), [
            [[20, 0, 0], [20, 0, 0]], [[0, 0, 30], [0, 0, 30]],
        ])
        self.backend.latest_frame = None
        self.assertIsNone(self.capture.get_latest_frame())

    def test_native_size_is_not_resized(self):
        self.capture.start("OBS")
        raw = np.zeros((1080, 1920, 3), dtype=np.uint8)
        self.backend.latest_frame = raw
        self.assertIs(self.capture.get_latest_frame(), raw)

    def test_reconnect_and_waiting_status_stay_visible(self):
        self.capture.start("OBS")
        self.backend.status = SpoutStatus(senders=("Different sender",))
        self.assertEqual(self.capture.take_status()[0], "waiting")
        self.assertIsNone(self.capture.take_status())
        self.assertIn("Different sender", self.capture.current_status()[1])
        self.backend.status = SpoutStatus(error="texture unavailable")
        self.assertEqual(self.capture.take_status(), ("error", "Spout受信エラー: texture unavailable"))
        self.backend.status = SpoutStatus(connected=True)
        self.assertTrue(self.capture.is_connected)
        self.assertEqual(self.capture.take_status(), ("connected", "Spout接続: OBS"))

    def test_failed_stop_does_not_start_second_receiver(self):
        self.capture.start("old")
        self.backend.stop.return_value = False
        self.assertFalse(self.capture.start("new"))
        self.assertEqual(self.capture.current_status()[0], "error")
        self.receiver_class.assert_called_once()
        self.backend.stop.return_value = True
        self.assertTrue(self.capture.start("new"))
        self.assertEqual(self.receiver_class.call_args.args, ("new",))

    def test_backend_unavailable_is_a_reported_capture_error(self):
        self.receiver_class.check_dependencies.side_effect = SpoutUnavailableError("no Spout")
        self.assertIn("no Spout", self.capture.dependency_error())
        self.backend.start.side_effect = SpoutUnavailableError("no Spout")
        self.assertFalse(self.capture.start("OBS"))
        self.assertIn("no Spout", self.capture.current_status()[1])


if __name__ == "__main__":
    unittest.main()
