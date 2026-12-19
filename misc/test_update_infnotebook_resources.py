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
        reload.assert_called_once_with()
        self.assertEqual(self.storage.get_resource_timestamp.call_count, 2)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()),
                         ["test.res", "test.res.timestamp"])

    def test_stop_before_reload(self):
        stop = threading.Event()
        reload = Mock()

        def finish(*args):
            stop.set()
            return True

        with patch.object(self.updater, "RESOURCE_FILES", [(self.path.name, reload)]), \
                patch.object(self.updater, "download_latestresource", side_effect=finish):
            self.updater.update_and_reload(self.storage, stop)
        reload.assert_not_called()

    def test_abrupt_exit_and_restart(self):
        for phase in ("query", "partial", "first", "body", "timestamp"):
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

    if restart:
        expected = None if phase == "first" else {"version": 2 if phase in ("body", "timestamp") else 1}
        assert updater.resources.load_resource_serialized("test", True) == expected
        assert updater.download_latestresource(storage, path.name) == (phase != "timestamp")
        assert updater.resources.load_resource_serialized("test", True) == {"version": 2}
        assert timestamp.read_text() == "v2"
        return

    if phase != "first":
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

    if phase == "query":
        storage.get_resource_timestamp.side_effect = lambda name: os._exit(42)
    elif phase in ("partial", "first"):
        storage.download_resource.side_effect = interrupt_download
    with patch("os.replace", interrupt_replace):
        updater.download_latestresource(storage, path.name)


if __name__ == "__main__":
    simulate(*sys.argv[1:])
