"""Run: .codex-venv/bin/python -B -m unittest misc.test_songinfo"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.songinfo import SongDatabase, songinfo_download_url


class SongInfoTests(unittest.TestCase):
    def test_read_does_not_rewrite_and_failed_save_preserves_original(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'songs'
            with patch("src.songinfo.dbfile", path):
                SongDatabase()
                original = path.read_bytes()
                modified = path.stat().st_mtime_ns
                with patch("src.songinfo.os.replace", side_effect=PermissionError):
                    db = SongDatabase()
                    self.assertEqual(path.stat().st_mtime_ns, modified)
                    with self.assertRaises(PermissionError):
                        db.save()
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(list(path.parent.iterdir()), [path])
                path.write_bytes(b'corrupt')
                with self.assertLogs('src.songinfo', level='ERROR'):
                    SongDatabase()
                self.assertEqual(path.read_bytes(), b'corrupt')

    def test_download_url_uses_main_branch(self):
        self.assertEqual(
            songinfo_download_url,
            "https://github.com/dj-kata/inf_daken_counter_obsw/raw/refs/heads/main/songinfo.infdc",
        )


if __name__ == "__main__":
    unittest.main()
