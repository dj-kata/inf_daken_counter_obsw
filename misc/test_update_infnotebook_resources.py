import gzip
import os
import pickle
import subprocess
import threading
import io
from contextlib import chdir, redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from misc.update_infnotebook_resources import update_resources


NEW = gzip.compress(pickle.dumps({"version": 2}))


def load_updater():
    # Resource() opens a Windows application image at import time.
    mock_sound = sys.platform != "win32" and "winsound" not in sys.modules
    if mock_sound:
        sys.modules["winsound"] = Mock()
    try:
        with tempfile.TemporaryDirectory() as folder, chdir(folder), patch("PIL.Image.open"):
            from src import infnotebook_resources
        return infnotebook_resources
    finally:
        if mock_sound:
            sys.modules.pop("winsound")


class ResourceUpdateTests(unittest.TestCase):
    def setUp(self):
        self.updater = load_updater()
        resources = self.updater.resources
        self.download = self.updater.download_latestresource
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(resources, "resources_dirname", folder.name))
        self.path = Path(folder.name) / "test.res"
        self.path.write_bytes(b"old")
        self.storage = Mock()
        self.storage.get_resource_timestamp.return_value = "v2"

    def run_update(self, expected_code, expected_status):
        with redirect_stdout(io.StringIO()) as output:
            code = update_resources(self.storage, [(self.path.name, None)], self.download)
        self.assertEqual(code, expected_code)
        self.assertIn(f"[{expected_status}] test.res", output.getvalue())

    def test_update_then_skip(self):
        self.storage.download_resource.side_effect = lambda name, path: Path(path).write_bytes(NEW)
        self.run_update(0, "更新")
        self.assertEqual(self.path.read_bytes(), NEW)
        self.run_update(0, "最新")
        self.storage.download_resource.assert_called_once()

    def test_timestamp_unavailable(self):
        self.storage.get_resource_timestamp.return_value = None
        self.run_update(1, "失敗")
        self.storage.download_resource.assert_not_called()

    def test_failed_download_restores_original(self):
        self.storage.download_resource.side_effect = ConnectionError
        self.run_update(1, "失敗")
        self.assertEqual(self.path.read_bytes(), b"old")

    def test_missing_body_with_current_timestamp(self):
        self.path.unlink()
        self.path.with_suffix(".res.timestamp").write_text("v2")
        self.storage.download_resource.side_effect = lambda name, path: Path(path).write_bytes(NEW)
        self.run_update(0, "更新")
        self.assertEqual(self.path.read_bytes(), NEW)

    def test_invalid_data_and_download_failure(self):
        for payload in (NEW[:-1], gzip.compress(b"invalid"), b""):
            with self.subTest(payload=payload):
                self.storage.download_resource.side_effect = lambda name, path: Path(path).write_bytes(payload)
                self.run_update(1, "失敗")
                self.assertEqual(self.path.read_bytes(), b"old")
                self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_music_name_changes(self):
        name = self.updater.musicnamechanges_filename
        for data, valid in [('["bad"]', False), ('[["旧","新"]]', True)]:
            self.storage.download_resource.side_effect = lambda n, p: Path(p).write_text(data, encoding="utf-8")
            if valid:
                self.assertTrue(self.download(self.storage, name))
            else:
                with self.assertRaises(ValueError):
                    self.download(self.storage, name)
            self.assertEqual(self.path.with_name(name).exists(), valid)

    def test_replace_failure(self):
        self.storage.download_resource.side_effect = lambda name, path: Path(path).write_bytes(NEW)
        with patch("os.replace", side_effect=PermissionError):
            self.run_update(1, "失敗")
        self.assertEqual(self.path.read_bytes(), b"old")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_timestamp_failure_retries_and_preserves_other_files(self):
        timestamp = self.path.with_suffix(".res.timestamp")
        timestamp.write_text("v1")
        others = [self.path.with_suffix(s) for s in (".res.tmp", ".res.other.part")]
        for path in others:
            path.write_bytes(b"other")
        self.storage.download_resource.side_effect = lambda name, path: Path(path).write_bytes(NEW)
        replace = os.replace

        def fail_timestamp(src, dst):
            if dst == timestamp:
                raise PermissionError
            replace(src, dst)

        with patch("os.replace", fail_timestamp):
            self.run_update(1, "失敗")
        self.assertEqual(self.path.read_bytes(), NEW)
        self.assertEqual(timestamp.read_text(), "v1")
        self.run_update(0, "更新")
        self.assertEqual(timestamp.read_text(), "v2")
        for path in others:
            self.assertEqual(path.read_bytes(), b"other")
        self.assertCountEqual(self.path.parent.iterdir(), [self.path, timestamp, *others])

    def test_gui_resource_stop_only_on_confirmed_close(self):
        from misc.test_recognition_loop import window_method

        close_event = window_method("closeEvent")
        messages = Mock(Yes=1, No=2)
        messages.question.side_effect = [messages.No, messages.Yes]
        close_event.__globals__.update(QMessageBox=messages, QTimer=Mock())
        stop = threading.Event()
        window = Mock(_active_imports=False, _switching_account=False,
                      _official_csv_worker=None, _shutdown_complete=False,
                      _closing=False, _pending_saves=True, _resource_stop=stop)

        close_event(window, Mock())
        self.assertFalse(stop.is_set())
        window._finish_shutdown.assert_not_called()
        window._finish_shutdown.side_effect = lambda: self.assertTrue(stop.is_set())
        close_event(window, Mock())
        window._finish_shutdown.assert_called_once()

    def test_unreadable_pickle_preserves_previous_resource(self):
        previous = gzip.compress(pickle.dumps({"version": 1}))
        timestamp = self.path.with_suffix(".res.timestamp")
        valid_pickle = pickle.dumps({"version": 2}, protocol=4)
        for raw in (b".", b"N0.", b"(.", b"N.N", bytes([128, 255]) + valid_pickle[2:]):
            with self.subTest(prefix=raw[:2]):
                self.path.write_bytes(previous)
                timestamp.write_text("v1")
                self.storage.download_resource.side_effect = (
                    lambda name, path: Path(path).write_bytes(gzip.compress(raw))
                )
                self.run_update(1, "失敗")
                self.assertEqual(self.path.read_bytes(), previous)
                self.assertEqual(timestamp.read_text(), "v1")
                self.storage.download_resource.side_effect = (
                    lambda name, path: Path(path).write_bytes(NEW)
                )
                self.run_update(0, "更新")
                self.assertEqual(timestamp.read_text(), "v2")

    def test_cli_invalid_memo_and_frame_never_replace(self):
        previous = gzip.compress(pickle.dumps({"version": 1}))
        timestamp = self.path.with_suffix(".res.timestamp")
        raw = pickle.dumps({"version": 2}, protocol=4)
        self.assertEqual(raw[2:3], pickle.FRAME)
        bad_frame = raw[:3] + len(raw).to_bytes(8, "little") + raw[11:]
        for bad in (b"h\x01.", bad_frame):
            for existing in (True, False):
                with self.subTest(data=bad[:3], existing=existing):
                    if existing:
                        self.path.write_bytes(previous)
                        timestamp.write_text("v1")
                    else:
                        self.path.unlink(missing_ok=True)
                        timestamp.unlink(missing_ok=True)
                    self.storage.download_resource.side_effect = (
                        lambda n, p: Path(p).write_bytes(gzip.compress(bad))
                    )
                    self.run_update(1, "失敗")
                    if existing:
                        self.assertEqual(self.path.read_bytes(), previous)
                        self.assertEqual(timestamp.read_text(), "v1")
                    else:
                        self.assertFalse(self.path.exists())
                        self.assertFalse(timestamp.exists())
                    self.storage.download_resource.side_effect = (
                        lambda n, p: Path(p).write_bytes(NEW)
                    )
                    self.run_update(0, "更新")
                    self.assertEqual(self.path.read_bytes(), NEW)
                    self.assertEqual(timestamp.read_text(), "v2")
                    self.run_update(0, "最新")

    def test_invalid_first_download_leaves_no_resource(self):
        self.path.unlink()
        self.storage.download_resource.side_effect = lambda n, p: Path(p).write_bytes(gzip.compress(b"N0."))
        self.run_update(1, "失敗")
        self.assertEqual(list(self.path.parent.iterdir()), [])
        self.storage.download_resource.side_effect = lambda n, p: Path(p).write_bytes(NEW)
        self.run_update(0, "更新")

    def test_failed_gui_reload_preserves_previous_or_leaves_first_absent(self):
        timestamp = self.path.with_suffix(".res.timestamp")
        previous = gzip.compress(pickle.dumps({"version": 1}))
        self.storage.download_resource.side_effect = lambda name, path: Path(path).write_bytes(NEW)
        for existing in (True, False):
            with self.subTest(existing=existing):
                if existing:
                    self.path.write_bytes(previous)
                    timestamp.write_text("v1")
                else:
                    self.path.unlink(missing_ok=True)
                    timestamp.unlink(missing_ok=True)
                reload = Mock(side_effect=ValueError("unreadable"))
                with patch.object(self.updater, "RESOURCE_FILES", [(self.path.name, reload)]), \
                        self.assertLogs(self.updater.__name__):
                    self.updater.update_and_reload(self.storage, threading.Event())
                reload.assert_called_once()
                if existing:
                    self.assertEqual(self.path.read_bytes(), previous)
                    self.assertEqual(timestamp.read_text(), "v1")
                else:
                    self.assertFalse(self.path.exists())
                    self.assertFalse(timestamp.exists())
                self.run_update(0, "更新")

    def test_gui_upstream_reader_before_publish(self):
        timestamp = self.path.with_suffix(".res.timestamp")
        timestamp.write_text("v1")
        previous = gzip.compress(pickle.dumps({"version": 1}))
        self.path.write_bytes(previous)
        loader = self.updater._loader("musictable")
        files = [(self.path.name, loader)]
        stop = threading.Event()
        with patch.object(self.updater, "RESOURCE_FILES", files), \
                patch.object(self.updater.resource, "musictable", {"version": 1}):
            # A missing memo reference passes stack checks but fails in the real reader.
            invalid = gzip.compress(b"h\x01.")
            self.storage.download_resource.side_effect = lambda n, p: Path(p).write_bytes(invalid)
            with self.assertLogs(self.updater.__name__):
                self.updater.update_and_reload(self.storage, stop)
            self.assertEqual(self.path.read_bytes(), previous)
            self.assertEqual(timestamp.read_text(), "v1")
            self.assertEqual(self.updater.resource.musictable, {"version": 1})
            self.storage.download_resource.side_effect = lambda n, p: Path(p).write_bytes(NEW)
            self.updater.update_and_reload(self.storage, stop)
            self.assertEqual(self.updater.resource.musictable, {"version": 2})
            self.assertEqual(self.path.read_bytes(), NEW)
            self.assertEqual(timestamp.read_text(), "v2")
            with patch.object(self.updater, "_validate") as validate:
                self.updater.update_and_reload(self.storage, stop)
                validate.assert_not_called()

    def test_first_timestamp_failure_retries(self):
        self.path.unlink()
        self.storage.download_resource.side_effect = lambda n, p: Path(p).write_bytes(NEW)
        replace = os.replace

        def fail_timestamp(src, dst):
            if dst.suffix == ".timestamp":
                raise PermissionError
            replace(src, dst)

        with patch("os.replace", fail_timestamp):
            self.run_update(1, "失敗")
        self.assertEqual(self.path.read_bytes(), NEW)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.run_update(0, "更新")

    def test_gui_reload_and_stop(self):
        stop = threading.Event()
        reload = Mock()
        files = [(self.path.name, reload), ("next.res", None)]

        def download(name, path):
            Path(path).write_bytes(NEW)
            if name == "next.res":
                stop.set()
            return True

        self.storage.download_resource.side_effect = download
        with patch.object(self.updater, "RESOURCE_FILES", files + [("last.res", None)]):
            self.updater.update_and_reload(self.storage, stop)
        reload.assert_called_once()
        self.assertEqual(self.storage.get_resource_timestamp.call_count, 2)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()),
                         ["test.res", "test.res.timestamp"])

    def test_stop_before_reload(self):
        stop = threading.Event()
        reload = Mock()

        self.storage.download_resource.side_effect = lambda n, p: Path(p).write_bytes(NEW)
        with patch.object(self.updater, "RESOURCE_FILES", [(self.path.name, reload)]), \
                patch.object(self.updater, "_validate", side_effect=lambda *args, **kwargs: stop.set()):
            self.updater.update_and_reload(self.storage, stop)
        reload.assert_not_called()

    def test_abrupt_exit_and_restart(self):
        for phase in ("query", "partial", "first", "reload", "first_reload", "body", "timestamp"):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as folder:
                args = [sys.executable, "-m", "misc.test_update_infnotebook_resources", folder, phase]
                result = subprocess.run(args, timeout=20)
                self.assertEqual(result.returncode, 42)
                subprocess.run(args + ["restart"], check=True, timeout=20)


def simulate(folder, phase, restart=False):
    updater = load_updater()
    updater.resources.resources_dirname = folder
    path = Path(folder) / "test.res"
    timestamp = path.with_suffix(".res.timestamp")
    storage = Mock()
    storage.get_resource_timestamp.return_value = "v2"
    storage.download_resource.side_effect = lambda name, p: Path(p).write_bytes(NEW)

    first = phase in ("first", "first_reload")
    if restart:
        expected = None if first else {"version": 2 if phase in ("body", "timestamp") else 1}
        assert updater.resources.load_resource_serialized("test", True) == expected
        assert updater.download_latestresource(storage, path.name) == (phase != "timestamp")
        assert updater.resources.load_resource_serialized("test", True) == {"version": 2}
        assert timestamp.read_text() == "v2"
        return

    if not first:
        path.write_bytes(gzip.compress(pickle.dumps({"version": 1})))
        timestamp.write_text("v1")

    def interrupt_download(name, p):
        Path(p).write_bytes(NEW[:10])
        os._exit(42)

    replace = os.replace

    def interrupt_replace(src, dst):
        replace(src, dst)
        if dst == (timestamp if phase == "timestamp" else path):
            os._exit(42)

    if phase in ("reload", "first_reload"):
        updater.download_latestresource(storage, path.name, load_func=lambda staged: os._exit(42))
        return

    if phase == "query":
        storage.get_resource_timestamp.side_effect = lambda name: os._exit(42)
    elif phase in ("partial", "first"):
        storage.download_resource.side_effect = interrupt_download
    with patch("os.replace", interrupt_replace):
        updater.download_latestresource(storage, path.name)


if __name__ == "__main__":
    simulate(*sys.argv[1:])
