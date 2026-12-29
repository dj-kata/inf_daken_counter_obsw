"""QT_QPA_PLATFORM=offscreen .codex-venv/bin/python -B -m unittest misc.test_playbook_on_exit"""

import ast
import datetime
import json
from pathlib import Path
import sys
import tempfile
import time
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.parse

from src.config import Config


URL = "https://infinitas-playbook-beta.pages.dev"


class PlaybookSettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'config.json'

    def test_default_and_legacy_settings_are_off(self):
        self.assertIs(Config(str(self.path)).open_playbook_on_exit, False)
        for data in ({"enable_autotweet": True}, {"open_playbook_on_exit": "false"}):
            self.path.write_text(json.dumps(data), encoding='utf-8')
            self.assertIs(Config(str(self.path)).open_playbook_on_exit, False)

    def test_global_setting_round_trip(self):
        config = Config(str(self.path))
        config.accounts.append(dict(config._default_account(), id='second', name='Second'))
        for enabled, target in [(True, 'second'), (False, 'default')]:
            config.open_playbook_on_exit = enabled
            self.assertTrue(config.select_account(target))
            self.assertIs(config.open_playbook_on_exit, enabled)
            config.save_config()
            config = Config(str(self.path))
            self.assertEqual(config.selected_account_id, target)
            self.assertIs(config.open_playbook_on_exit, enabled)
            for account in config.accounts:
                self.assertNotIn('open_playbook_on_exit', account)

    @patch('webbrowser.open')
    def test_dialog_labels_position_cancel_and_apply(self, browser):
        from PySide6.QtWidgets import QApplication, QTabWidget
        # The settings dialog does not need Windows screen capture or OCR.
        with patch.dict(sys.modules, {'src.screen_reader': Mock()}):
            from src.config_dialog import ConfigDialog
        app = QApplication.instance() or QApplication([])
        for lang, title, label in [('ja', '外部サービス', '終了時にPLAYBOOKを開く'),
                                   ('en', 'External Services', 'Open PLAYBOOK on exit')]:
            with self.subTest(lang=lang):
                config = Config(str(self.path.with_name(lang + '.json')))
                config.language = lang
                dialog = ConfigDialog(config)
                tabs = dialog.findChild(QTabWidget)
                tabs.setCurrentIndex(1)
                dialog.resize(dialog.minimumSize())
                dialog.show()
                app.processEvents()
                check = dialog.open_playbook_on_exit_check
                group = check.parentWidget()
                layout = tabs.currentWidget().widget().layout()
                self.assertEqual(layout.indexOf(group), 1)
                self.assertEqual(layout.indexOf(dialog.enable_autotweet_check.parentWidget()), 0)
                self.assertEqual(group.title(), title)
                self.assertEqual(check.text(), label)
                self.assertTrue(check.isVisible())
                self.assertGreaterEqual(check.width(), check.sizeHint().width())
                self.assertGreaterEqual(group.width(), group.fontMetrics().horizontalAdvance(title))
                self.assertFalse(check.isChecked())
                check.setChecked(True)
                dialog.reject()
                self.assertFalse(config.open_playbook_on_exit)
                self.assertFalse(Config(config.config_file).open_playbook_on_exit)
                dialog = ConfigDialog(config)
                dialog.open_playbook_on_exit_check.setChecked(True)
                dialog.accept()
                self.assertTrue(config.open_playbook_on_exit)
                reopened = ConfigDialog(Config(config.config_file))
                self.assertTrue(reopened.open_playbook_on_exit_check.isChecked())
                reopened.open_playbook_on_exit_check.setChecked(False)
                reopened.accept()
                self.assertFalse(Config(config.config_file).open_playbook_on_exit)
        browser.assert_not_called()


class PlaybookShutdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Exercise the production close path without importing Windows capture.
        path = Path(__file__).resolve().parents[1] / 'notes_counter.pyw'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        window = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')
        cls.methods = ['closeEvent', '_finish_shutdown', '_shutdown_dependencies', 'tweet']
        nodes = [n for n in tree.body if isinstance(n, ast.Assign)
                 and any(getattr(t, 'id', None) == 'PLAYBOOK_URL' for t in n.targets)]
        nodes.extend(n for n in window.body if isinstance(n, ast.FunctionDef) and n.name in cls.methods)
        cls.code = compile(ast.Module(nodes, type_ignores=[]), str(path), 'exec')

    def setUp(self):
        self.browser = Mock()
        self.log = Mock()
        self.box = Mock(Yes=1, No=2)
        ns = dict(webbrowser=SimpleNamespace(open=self.browser), logger=self.log,
                  QMessageBox=self.box, QTimer=Mock(), datetime=datetime, urllib=urllib, bpim2_savecache=None)
        exec(self.code, ns)
        w = self.window = Mock(_closing=False, _shutdown_complete=False, _playbook_open_attempted=False,
                               _active_imports=set(), _switching_account=False, _official_csv_worker=None,
                               _pending_saves={}, play_count=0, start_time=time.time())
        for name in self.methods:
            setattr(w, name, MethodType(ns[name], w))
        w.config = SimpleNamespace(enable_autotweet=False, open_playbook_on_exit=True,
                                   enable_judge=False, enable_folder_updates=False, csv_export_path='')
        w.today_judge = SimpleNamespace(notes=0, score_rate=0)
        w.result_database.get_monthly_notes.return_value = 0
        w.result_database.ws_thread = None
        w.obs_manager.spout_capture.stop.side_effect = [False, True]
        w.obs_manager.disconnect.side_effect = [False, True]

    def wait_for_completion(self):
        deadline = time.monotonic() + 5
        while not self.window._shutdown_complete and time.monotonic() < deadline:
            time.sleep(.001)
            self.window._finish_shutdown()
        self.assertTrue(self.window._shutdown_complete)

    def shutdown(self):
        w = self.window
        w.closeEvent(Mock())
        self.browser.assert_not_called()  # Still waiting for Spout.
        w._finish_shutdown()
        w.closeEvent(Mock())  # Reentry while waiting for OBS.
        self.wait_for_completion()
        w.closeEvent(Mock())
        w._finish_shutdown()
        w.execute_obs_triggers.assert_called_once_with('app_end')
        w.save_window_geometry.assert_called_once()
        w.result_database.write_best_csv.assert_called_once_with(csv_path=None)
        w.result_database.shutdown_servers.assert_called_once()
        w.voice_guidance.shutdown.assert_called_once()
        w.close.assert_called_once()
        self.box.warning.assert_not_called()

    def test_zero_plays_and_retries_open_only_once(self):
        self.shutdown()
        self.browser.assert_called_once_with(URL)

    def test_retry_after_interrupted_dependency_setup(self):
        w = self.window
        w.closeEvent(Mock())
        # Simulate a failure after the browser was called, before stop jobs exist.
        with patch('concurrent.futures.ThreadPoolExecutor', side_effect=RuntimeError('pool')):
            with self.assertRaisesRegex(RuntimeError, 'pool'):
                w._finish_shutdown()
        self.browser.assert_called_once_with(URL)
        w.obs_manager.spout_capture.stop.side_effect = None
        w.obs_manager.spout_capture.stop.return_value = True
        self.wait_for_completion()
        self.browser.assert_called_once_with(URL)

    def test_both_off(self):
        self.window.config.open_playbook_on_exit = False
        self.shutdown()
        self.browser.assert_not_called()

    def test_tweet_only(self):
        self.window.config.open_playbook_on_exit = False
        self.window.config.enable_autotweet = True
        self.shutdown()
        self.browser.assert_called_once()
        self.assertTrue(self.browser.call_args.args[0].startswith('https://twitter.com/intent/tweet?'))

    def test_both_enabled_open_tweet_first(self):
        self.window.config.enable_autotweet = True
        self.shutdown()
        first, second = self.browser.call_args_list
        self.assertTrue(first.args[0].startswith('https://twitter.com/intent/tweet?'))
        self.assertEqual(second.args, (URL,))

    def test_tweet_before_playbook_even_if_tweet_fails(self):
        self.window.config.enable_autotweet = True
        self.browser.side_effect = [OSError('tweet'), True]
        self.shutdown()
        first, second = self.browser.call_args_list
        self.assertTrue(first.args[0].startswith('https://twitter.com/intent/tweet?'))
        self.assertEqual(second.args, (URL,))
        self.log.exception.assert_called_once()

    def test_playbook_exception_does_not_interrupt_shutdown(self):
        self.window.config.enable_autotweet = True
        self.browser.side_effect = [True, OSError('browser')]
        self.shutdown()
        first, second = self.browser.call_args_list
        self.assertTrue(first.args[0].startswith('https://twitter.com/intent/tweet?'))
        self.assertEqual(second.args, (URL,))
        self.log.exception.assert_called_once()

    def test_browser_false_is_logged_without_retry(self):
        self.browser.return_value = False
        self.shutdown()
        self.browser.assert_called_once_with(URL)
        self.log.warning.assert_called_once()

    def test_blocked_and_cancelled_close(self):
        w = self.window
        w._active_imports.add('import')
        w.closeEvent(Mock())
        w._active_imports.clear()
        w._switching_account = True
        w.closeEvent(Mock())
        w._switching_account = False
        w._pending_saves = {'row': 1}
        self.box.question.return_value = self.box.No
        w.closeEvent(Mock())
        self.assertFalse(w._closing)
        w.execute_obs_triggers.assert_not_called()
        self.browser.assert_not_called()
