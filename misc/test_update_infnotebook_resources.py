import io
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from misc.update_infnotebook_resources import update_resources


class ResourceUpdateTests(unittest.TestCase):
    def setUp(self):
        if sys.platform != "win32" and "winsound" not in sys.modules:
            sys.modules["winsound"] = Mock()
            self.addCleanup(sys.modules.pop, "winsound")
        from src.infnotebook_resources import download_latestresource
        import resources

        self.download = download_latestresource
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
        self.storage.download_resource.side_effect = lambda name, path: Path(path).write_bytes(b"new")
        self.run_update(0, "更新")
        self.assertEqual(self.path.read_bytes(), b"new")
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
