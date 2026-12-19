"""Run: .codex-venv/bin/python -B -m unittest misc.test_songinfo"""

import bz2
from io import BytesIO
import pickle
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import certifi

from src.songinfo import SongDatabase, download_latest_songinfo, songinfo_download_url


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

    def test_success_uses_default_trust_store_without_retry(self):
        data = bz2.compress(pickle.dumps({"chart": "song"}))
        with tempfile.TemporaryDirectory() as root, \
                patch("urllib.request.urlopen", return_value=BytesIO(data)) as open_url:
            dst = Path(root) / "songinfo.infdc"
            self.assertEqual(download_latest_songinfo(dst=dst), 1)
            open_url.assert_called_once_with(songinfo_download_url, timeout=20)
            self.assertEqual(dst.read_bytes(), data)

    def test_certificate_error_retries_with_verified_certifi_context(self):
        data = bz2.compress(pickle.dumps({"chart": "song"}))
        error = URLError(ssl.SSLCertVerificationError("unable to get issuer certificate"))
        with tempfile.TemporaryDirectory() as root, \
                patch("urllib.request.urlopen", side_effect=[error, BytesIO(data)]) as open_url, \
                patch("ssl.create_default_context", wraps=ssl.create_default_context) as create_context:
            dst = Path(root) / "songinfo.infdc"
            with self.assertLogs("src.songinfo", level="WARNING"):
                self.assertEqual(download_latest_songinfo(dst=dst), 1)
            create_context.assert_called_once_with(cafile=certifi.where())
            self.assertEqual(open_url.call_count, 2)
            self.assertNotIn("context", open_url.call_args_list[0].kwargs)
            context = open_url.call_args.kwargs["context"]
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            self.assertEqual(dst.read_bytes(), data)

    def test_failed_download_preserves_original_and_limits_retries(self):
        cert_error = URLError(ssl.SSLCertVerificationError("untrusted certificate"))
        for error, attempts in [(cert_error, 2), (URLError("offline"), 1)]:
            with self.subTest(error=error), tempfile.TemporaryDirectory() as root, \
                    patch("urllib.request.urlopen", side_effect=error) as open_url:
                dst = Path(root) / "songinfo.infdc"
                dst.write_bytes(b"original")
                with patch("src.songinfo.logger.warning"), self.assertRaises(URLError):
                    download_latest_songinfo(dst=dst)
                self.assertEqual(open_url.call_count, attempts)
                self.assertEqual(dst.read_bytes(), b"original")
                self.assertEqual(list(dst.parent.iterdir()), [dst])


if __name__ == "__main__":
    unittest.main()
