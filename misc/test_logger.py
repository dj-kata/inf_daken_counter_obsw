"""Run: .codex-venv/bin/python -B -m unittest misc.test_logger"""

import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.logger import get_logger


class LoggerTests(unittest.TestCase):
    def test_main_logger_rotates_existing_log_without_a_second_file_handle(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("src.logger.LOG_DIR", root))
        self.enterContext(patch("sys.argv", ["notes_counter.exe"]))
        # Isolate the application's loggers from those of the test runner.
        manager = logging.Manager(logging.root)
        self.enterContext(patch("logging.getLogger", manager.getLogger))

        path = Path(root) / "notes_counter.log"
        original = b"x" * (2 * 1024 * 1024 - 30)
        path.write_bytes(original)
        default = get_logger()
        main = get_logger("notes_counter")
        for logger in {default, main}:
            for handler in logger.handlers:
                self.addCleanup(handler.close)

        self.assertIs(main, default)
        main.info("first message after rotation")
        default.info("second message")
        self.assertEqual((Path(root) / "notes_counter.log.1").read_bytes(), original)
        contents = path.read_text(encoding="utf-8")
        self.assertEqual(contents.count("first message after rotation"), 1)
        self.assertEqual(contents.count("second message"), 1)
