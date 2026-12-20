"""Background discovery checks without Windows, a real NIC, or wall-clock polling."""

from threading import Event, Thread
from unittest import TestCase
from unittest.mock import Mock, patch
from subprocess import TimeoutExpired
from types import SimpleNamespace

from stream_helper_core import network_info as core_network

from src import network_info as net


class DiscoveryWorkerTests(TestCase):
    def setUp(self):
        self.workers = []

        def make_worker(*args, **kwargs):
            worker = Thread(*args, **kwargs)
            self.workers.append(worker)
            return worker

        self.enterContext(patch.object(core_network, "Thread", side_effect=make_worker))

    def finish_job(self):
        if self.workers and self.workers[-1].ident is not None:
            worker = self.workers[-1]
            worker.join(2)
            self.assertFalse(worker.is_alive())


class MobileScoreDiscoveryTests(DiscoveryWorkerTests):
    def test_only_twelve_lookups_for_120_display_updates(self):
        for enabled, expected in ((True, 12), (False, 0)):
            with self.subTest(enabled=enabled):
                clock = Mock(return_value=0.0)
                enumerate_interfaces = Mock(return_value=[net.NetworkInterface("LAN", "10.0.0.1")])
                discovery = net.MobileScoreDiscovery(clock=clock, enumerate_interfaces=enumerate_interfaces)
                self.addCleanup(discovery.close)
                for tick in range(120):
                    self.finish_job()
                    clock.return_value = tick * 0.5
                    discovery.poll(enabled, 8787, "")
                self.finish_job()
                self.assertEqual(enumerate_interfaces.call_count, expected)

    def test_timeout_empty_and_disconnection_recover_without_changing_nic(self):
        old = net.NetworkInterface("Wi-Fi", "10.0.0.1")
        other = net.NetworkInterface("VPN", "10.1.0.1")
        changed = net.NetworkInterface("Wi-Fi", "10.0.0.2")
        clock = Mock(return_value=0)
        lookup = Mock(side_effect=[
            [other, old], TimeoutExpired("ipconfig", 3), [], [other], [other, changed],
        ])
        discovery = net.MobileScoreDiscovery(clock=clock, enumerate_interfaces=lookup)
        self.addCleanup(discovery.close)
        for i, expected in enumerate(("10.0.0.1", None, None, None, "10.0.0.2")):
            clock.return_value = i * 5
            discovery.poll(True, 8787, "Wi-Fi")
            self.finish_job()
            clock.return_value += 0.5
            result = discovery.poll(True, 8787, "Wi-Fi")
            self.assertEqual(result, f"http://{expected}:8787/" if expected else None)
            self.assertEqual(lookup.call_count, i + 1)

    def test_slow_lookup_returns_before_release_and_stale_settings_are_discarded(self):
        old = net.NetworkInterface("A", "10.0.0.1")
        new = net.NetworkInterface("B", "10.0.0.2")
        entered, release = Event(), Event()

        def delayed():
            entered.set()
            if not release.wait(2):
                raise AssertionError("lookup was not released")
            return [old, net.NetworkInterface("B", "10.0.0.9")]

        clock = Mock(return_value=0.0)
        results = iter([delayed, lambda: [new], lambda: [new]])
        lookup = Mock(side_effect=lambda: next(results)())
        discovery = net.MobileScoreDiscovery(clock=clock, enumerate_interfaces=lookup)
        self.addCleanup(discovery.close)
        try:
            self.assertIsNone(discovery.poll(True, 8787, "A"))
            self.assertFalse(release.is_set())
            self.assertTrue(entered.wait(1))
            clock.return_value = 7
            self.assertIsNone(discovery.poll(True, 9999, "B"))
            self.assertEqual(lookup.call_count, 1)
        finally:
            release.set()
            self.finish_job()

        self.assertIsNone(discovery.poll(True, 9999, "B"))
        self.finish_job()
        self.assertEqual(discovery.poll(True, 9999, "B"), "http://10.0.0.2:9999/")
        # A port change alone invalidates the displayed URL and starts a refresh now.
        self.assertIsNone(discovery.poll(True, 7777, "B"))
        self.finish_job()
        self.assertEqual(discovery.poll(True, 7777, "B"), "http://10.0.0.2:7777/")
        self.assertEqual(lookup.call_count, 3)

    def test_disabled_during_lookup_discards_result_and_reenable_fetches_now(self):
        entered, release = Event(), Event()
        old = net.NetworkInterface("LAN", "10.0.0.1")
        new = net.NetworkInterface("LAN", "10.0.0.2")

        def delayed():
            entered.set()
            release.wait(2)
            return [old]

        clock = Mock(return_value=0.0)
        results = iter([delayed, lambda: [new]])
        lookup = Mock(side_effect=lambda: next(results)())
        discovery = net.MobileScoreDiscovery(clock=clock, enumerate_interfaces=lookup)
        self.addCleanup(discovery.close)
        try:
            discovery.poll(True, 8787, "")
            self.assertTrue(entered.wait(1))
            self.assertIsNone(discovery.poll(False, 8787, ""))
        finally:
            release.set()
            self.finish_job()
        self.assertIsNone(discovery.poll(False, 8787, ""))
        self.assertEqual(lookup.call_count, 1)
        self.assertIsNone(discovery.poll(True, 8787, ""))
        self.finish_job()
        self.assertEqual(discovery.poll(True, 8787, ""), "http://10.0.0.2:8787/")

    def test_reenabled_before_old_worker_exits_discards_old_result(self):
        entered, release = Event(), Event()
        old = net.NetworkInterface("LAN", "10.0.0.1")
        new = net.NetworkInterface("LAN", "10.0.0.2")

        def delayed():
            entered.set()
            release.wait(2)
            return [old]

        responses = iter([delayed, lambda: [new]])
        lookup = Mock(side_effect=lambda: next(responses)())
        discovery = net.MobileScoreDiscovery(clock=lambda: 0.0, enumerate_interfaces=lookup)
        self.addCleanup(discovery.close)
        try:
            discovery.poll(True, 8787, "LAN")
            self.assertTrue(entered.wait(1))
            self.assertIsNone(discovery.poll(False, 8787, "LAN"))
            self.assertIsNone(discovery.poll(False, 8787, "LAN"))
            self.assertIsNone(discovery.poll(True, 8787, "LAN"))
            self.assertEqual(len(self.workers), 1)
        finally:
            release.set()
            self.finish_job()

        self.assertIsNone(discovery.poll(True, 8787, "LAN"))
        self.finish_job()
        self.assertEqual(discovery.poll(True, 8787, "LAN"), "http://10.0.0.2:8787/")
        self.assertEqual(lookup.call_count, 2)

    def test_thread_start_failure_respects_retry_interval(self):
        clock = Mock(return_value=0.0)
        lookup = Mock(return_value=[net.NetworkInterface("LAN", "10.0.0.1")])
        discovery = net.MobileScoreDiscovery(clock=clock, enumerate_interfaces=lookup)
        self.addCleanup(discovery.close)
        with patch.object(Thread, "start", side_effect=RuntimeError) as start:
            self.assertIsNone(discovery.poll(True, 8787, ""))
            clock.return_value = 0.5
            self.assertIsNone(discovery.poll(True, 8787, ""))
            start.assert_called_once()
            lookup.assert_not_called()
        clock.return_value = 5
        discovery.poll(True, 8787, "")
        self.finish_job()
        self.assertEqual(discovery.poll(True, 8787, ""), "http://10.0.0.1:8787/")
        lookup.assert_called_once()

    def test_unchanged_snapshot_and_normalized_settings_reuse_url(self):
        clock = Mock(return_value=0.0)
        lan = net.NetworkInterface("LAN", "10.0.0.1")
        lookup = Mock(side_effect=[[lan], [lan], [net.NetworkInterface("LAN", "10.0.0.2")]])
        discovery = net.MobileScoreDiscovery(clock=clock, enumerate_interfaces=lookup)
        self.addCleanup(discovery.close)
        with patch.object(net, "_mobile_score_url", wraps=net._mobile_score_url) as format_url:
            discovery.poll(True, "8787", "LAN")
            self.finish_job()
            self.assertEqual(discovery.poll(True, 8787, "LAN"), "http://10.0.0.1:8787/")
            formatted = format_url.call_count
            clock.return_value = 5.0
            self.assertEqual(discovery.poll(True, 8787, "LAN"), "http://10.0.0.1:8787/")
            self.finish_job()
            self.assertEqual(discovery.poll(True, "8787", "LAN"), "http://10.0.0.1:8787/")
            self.assertEqual(format_url.call_count, formatted)
            clock.return_value = 10.0
            discovery.poll(True, 8787, "LAN")
            self.finish_job()
            self.assertEqual(discovery.poll(True, 8787, "LAN"), "http://10.0.0.2:8787/")
            self.assertEqual(format_url.call_count, formatted + 1)
            self.assertIsNone(discovery.poll(True, 8787, "not LAN"))
            self.finish_job()

    def test_close_does_not_wait_or_publish_late_result(self):
        entered, release = Event(), Event()

        def delayed():
            entered.set()
            release.wait(2)
            return [net.NetworkInterface("LAN", "10.0.0.1")]

        lookup = Mock(side_effect=delayed)
        discovery = net.MobileScoreDiscovery(enumerate_interfaces=lookup)
        discovery.poll(True, 8787, "")
        worker = self.workers[-1]
        try:
            self.assertTrue(entered.wait(1))
            discovery.close()
            discovery.close()
            self.assertTrue(worker.is_alive())
            self.assertTrue(worker.daemon)
            self.assertIsNone(discovery.poll(True, 8787, ""))
        finally:
            release.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertIsNone(discovery.poll(True, 8787, ""))
        self.assertEqual(lookup.call_count, 1)


class MobileScoreDisplayTests(DiscoveryWorkerTests):
    def test_label_is_updated_in_gui_and_old_url_cleared_on_disable(self):
        from PySide6.QtWidgets import QApplication, QLabel
        from src.main_window import MainWindowUI

        app = QApplication.instance() or QApplication([])
        self.addCleanup(app.processEvents)
        config = SimpleNamespace(mobile_score_server_enabled=True, mobile_score_server_port=8787)
        ui = SimpleNamespace(main=SimpleNamespace(
            mobile_score_url_disabled="disabled", mobile_score_url_unavailable="unavailable",
        ))
        with patch("src.main_window.load_ui_text", return_value=ui):
            window = MainWindowUI(config)
        lookup = Mock(return_value=[net.NetworkInterface("LAN", "10.0.0.1")])
        discovery = net.MobileScoreDiscovery(enumerate_interfaces=lookup)
        self.addCleanup(discovery.close)
        window._mobile_score_discovery = discovery
        window.mobile_score_url_label = QLabel(parent=window)
        window._refresh_mobile_score_url()
        self.assertEqual(window.mobile_score_url_label.text(), "unavailable")
        self.finish_job()
        window._refresh_mobile_score_url()
        self.assertIn('href="http://10.0.0.1:8787/"', window.mobile_score_url_label.text())
        config.mobile_score_server_enabled = False
        window._refresh_mobile_score_url()
        self.assertEqual(window.mobile_score_url_label.text(), "disabled")
