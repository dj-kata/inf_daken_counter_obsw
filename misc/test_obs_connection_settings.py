"""OBS connection policy tests; capture backends are replaced for Linux execution."""

import importlib.util
from pathlib import Path
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

from src.config import Config
from src.funcs import load_ui_text
from src.obs_dialog import OBSControlDialog


class OBSConnectionSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backends = {}
        for module, name in (
            ('direct_window_capture', 'DirectWindowCapture'),
            ('dxcam_window_capture', 'DxcamWindowCapture'),
            ('spout_capture', 'SpoutCapture'),
        ):
            stub = types.ModuleType('src.' + module)
            setattr(stub, name, Mock())
            backends[stub.__name__] = stub
        spec = importlib.util.spec_from_file_location(
            '_obs_connection_settings_test',
            Path(__file__).resolve().parents[1] / 'src' / 'obs_websocket_manager.py',
        )
        cls.module = importlib.util.module_from_spec(spec)
        with patch.dict('sys.modules', backends):
            spec.loader.exec_module(cls.module)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = Config(str(Path(directory.name) / 'config.json'))
        self.config.websocket_password = 'saved password'
        self.config.obs_control_settings = [{'action': 'switch_scene', 'scene': 'Game'}]
        self.manager = self.module.OBSWebSocketManager()
        self.manager.spout_capture = Mock(stopping=False)
        self.manager.config = self.config
        self.manager.ui = load_ui_text(self.config)

    def test_settings_wait_for_old_receiver_before_direct_capture(self):
        self.config.capture_method = "direct_window"
        self.manager.spout_capture.stop.return_value = False
        self.manager.spout_capture.stopping = True
        with patch.object(self.manager, "_direct_capture_class") as create:
            self.assertFalse(self.manager.set_config(self.config))
            self.assertFalse(self.manager.is_capture_ready())
            create.assert_not_called()
        self.manager.spout_capture.stop.assert_called_once_with(timeout=0)

    def test_disconnect_waits_for_spout(self):
        self.manager.spout_capture.stop.side_effect = [False, False, True]
        self.assertEqual([self.manager.disconnect() for _ in range(3)], [False, False, True])

    def test_disabled_integration_blocks_all_capture_methods(self):
        for method in ('direct_window', 'direct_window_legacy', 'spout', 'obs_websocket'):
            with self.subTest(method=method):
                self.config.capture_method = method
                self.config.obs_websocket_enabled = False
                self.assertFalse(self.manager.uses_obs_websocket())
                self.assertFalse(self.manager.is_obs_control_enabled())
                self.config.obs_websocket_enabled = True
                self.assertTrue(self.manager.uses_obs_websocket())
                self.assertTrue(self.manager.is_obs_control_enabled())

    def test_spout_control_allows_obs_without_authentication(self):
        self.config.capture_method = 'spout'
        self.config.websocket_password = ''
        self.assertTrue(self.manager.is_obs_control_enabled())
        self.assertTrue(self.manager.uses_obs_websocket())

    def test_disabling_disconnects_and_stops_reconnect_without_closing_capture(self):
        self.config.obs_websocket_enabled = False
        self.manager.client = client = Mock()
        self.manager.is_connected = True
        self.manager.direct_capture = capture = Mock()
        with patch.object(self.manager, 'stop_monitor') as stop_monitor, \
                patch.object(self.module, 'ReqClient') as request_client:
            self.assertFalse(self.manager.connect())
        stop_monitor.assert_called_once()
        client.disconnect.assert_called_once()
        request_client.assert_not_called()
        capture.close.assert_not_called()
        self.manager.spout_capture.stop.assert_not_called()
        self.assertFalse(self.manager.is_connected)
        self.assertIsNone(self.manager.client)
        self.assertTrue(self.manager.is_capture_ready())

    def test_direct_capture_without_rules_does_not_connect_automatically(self):
        self.config.capture_method = 'direct_window'
        self.config.obs_control_settings = []
        with patch.object(self.manager, 'stop_monitor') as stop_monitor, \
                patch.object(self.module, 'ReqClient') as request_client:
            self.assertFalse(self.manager.connect())
        stop_monitor.assert_called_once()
        request_client.assert_not_called()

    def test_forced_setup_connection_works_without_control_rules(self):
        self.config.capture_method = 'direct_window'
        self.config.obs_control_settings = []
        client = Mock()
        with patch.object(self.module, 'OBSWS_AVAILABLE', True), \
                patch.object(self.module, 'ReqClient', return_value=client) as request_client, \
                patch.object(self.manager, 'start_monitor') as start_monitor, \
                patch.object(self.manager, '_apply_scene_collection') as apply_collection:
            self.assertTrue(self.manager.connect(force=True))
        request_client.assert_called_once_with(
            host=self.config.websocket_host,
            port=self.config.websocket_port,
            password=self.config.websocket_password,
            timeout=5,
        )
        client.get_version.assert_called_once_with()
        apply_collection.assert_called_once_with()
        start_monitor.assert_called_once_with()
        self.assertTrue(self.manager.is_connected)

    def test_forced_setup_connection_respects_disabled_integration(self):
        self.config.capture_method = 'direct_window'
        self.config.obs_control_settings = []
        self.config.obs_websocket_enabled = False
        with patch.object(self.module, 'ReqClient') as request_client:
            self.assertFalse(self.manager.connect(force=True))
        request_client.assert_not_called()

    def test_dialog_applies_connection_fields_before_reconnect(self):
        dialog = types.SimpleNamespace(
            config=self.config,
            obs_websocket_enabled_check=Mock(isChecked=Mock(return_value=True)),
            websocket_host_edit=Mock(text=Mock(return_value='127.0.0.1')),
            websocket_port_spin=Mock(value=Mock(return_value=4455)),
            websocket_password_edit=Mock(text=Mock(return_value='new password')),
        )
        OBSControlDialog._apply_websocket_settings(dialog)
        self.assertTrue(self.config.obs_websocket_enabled)
        self.assertEqual(self.config.websocket_host, '127.0.0.1')
        self.assertEqual(self.config.websocket_port, 4455)
        self.assertEqual(self.config.websocket_password, 'new password')

    def test_dialog_reconnect_forces_initial_setup_connection(self):
        dialog = types.SimpleNamespace(
            _apply_websocket_settings=Mock(),
            obs_manager=Mock(),
            update_scene_list=Mock(),
            ui=types.SimpleNamespace(
                message=types.SimpleNamespace(
                    success='success',
                    reconnected_to_obs='connected',
                    error_title='error',
                    failed_reconnection_to_obs='failed',
                ),
            ),
        )
        dialog.obs_manager.connect.return_value = True
        with patch('src.obs_dialog.QMessageBox.information') as information:
            OBSControlDialog.reconnect_obs(dialog)
        dialog._apply_websocket_settings.assert_called_once_with()
        dialog.obs_manager.disconnect.assert_called_once_with()
        dialog.obs_manager.connect.assert_called_once_with(force=True)
        dialog.update_scene_list.assert_called_once_with()
        information.assert_called_once_with(dialog, 'success', 'connected')

    def test_obs_capture_reports_disabled(self):
        self.config.capture_method = 'obs_websocket'
        self.config.obs_websocket_enabled = False
        self.assertEqual(self.manager.get_status(), (self.manager.ui.obs.websocket_disabled, False))
        self.assertFalse(self.manager.is_capture_ready())

    def test_compact_spout_status_omits_connection_details(self):
        self.config.capture_method = 'spout'
        self.config.spout_sender_name = 'Spout_OBS_Filter'
        self.config.websocket_host = 'localhost'
        self.config.websocket_port = 4455
        self.manager.is_connected = True
        self.manager.spout_capture.dependency_error.return_value = None
        self.manager.spout_capture.current_status.return_value = ('waiting', '')
        self.manager.spout_capture.is_connected = False

        full_status, _ = self.manager.get_status()
        compact_status = self.manager.compact_status_message(full_status)

        self.assertIn('(Spout_OBS_Filter)', full_status)
        self.assertIn('(localhost:4455)', full_status)
        self.assertNotIn('Spout_OBS_Filter', compact_status)
        self.assertNotIn('localhost:4455', compact_status)
        self.assertIn('Spout:', compact_status)
        self.assertIn('OBS制御:', compact_status)

    def test_settings_save_does_not_start_a_second_connection_during_retry(self):
        entered = threading.Event()
        release = threading.Event()
        first = Mock()
        second = Mock()
        def build_client(*args, **kwargs):
            if threading.current_thread() is threading.main_thread():
                return second
            entered.set()
            if not release.wait(3):
                raise AssertionError("test did not release the reconnect")
            return first

        with patch.object(self.module, 'OBSWS_AVAILABLE', True), \
                patch.object(self.module, 'ReqClient', side_effect=build_client) as request:
            self.manager.start_monitor()
            try:
                self.assertTrue(entered.wait(3))
                self.config.voice_output_device = 'changed-device'
                # The settings-save path calls connect() again while disconnected.
                self.assertFalse(self.manager.is_connected)
                connected = self.manager.connect()
                self.assertEqual(request.call_count, 1)
                self.assertFalse(connected)
                self.assertFalse(self.manager.disconnect(timeout=0))
            finally:
                self.manager.stop_event.set()
                release.set()
                self.assertTrue(self.manager.stop_monitor(timeout=3))
            self.assertTrue(self.manager.disconnect(timeout=0))

    def test_stop_monitor_interrupts_reconnect_wait(self):
        self.manager.monitor_running = True
        self.manager.stop_event.clear()
        self.manager.monitor_thread = threading.Thread(
            target=lambda: self.manager.stop_event.wait(30),
        )
        self.manager.monitor_thread.start()

        started = time.monotonic()
        self.assertTrue(self.manager.stop_monitor())

        self.assertLess(time.monotonic() - started, 1.0)
        self.assertTrue(self.manager.is_monitor_stopped())

    def test_stop_monitor_keeps_reference_to_running_thread(self):
        thread = Mock()
        thread.is_alive.return_value = True
        self.manager.monitor_running = True
        self.manager.monitor_thread = thread

        self.assertFalse(self.manager.stop_monitor())

        self.assertIs(self.manager.monitor_thread, thread)


if __name__ == '__main__':
    unittest.main()
