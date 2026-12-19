"""Run: .codex-venv/bin/python -B -m unittest misc.test_logger"""

from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
import logging
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from stream_helper_core.logging_utils import attach_rotating_file_handler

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


    def isolate_loggers(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("src.logger.LOG_DIR", str(root)))
        manager = logging.Manager(logging.RootLogger(logging.WARNING))
        self.enterContext(patch("logging.getLogger", manager.getLogger))
        console = StringIO()
        self.enterContext(patch("sys.stderr", console))
        return root, manager, console

    def test_aliases_share_one_file_under_concurrent_setup(self):
        root, _, console = self.isolate_loggers()
        names = ["src.example", "example"] * 4
        barrier = Barrier(len(names))

        def configure(name):
            barrier.wait(timeout=5)
            return get_logger(name)

        with ThreadPoolExecutor(max_workers=len(names)) as pool:
            loggers = list(pool.map(configure, names))
        first, second = loggers[:2]
        self.assertIsNot(first, second)
        self.assertIs(first.handlers[0], second.handlers[0])
        for logger in {first, second}:
            for handler in logger.handlers:
                self.addCleanup(handler.close)
            self.assertEqual(len(logger.handlers), 2)
            self.assertFalse(logger.propagate)
            self.assertEqual(logger.level, logging.DEBUG)

        first.debug("first")
        second.debug("second")
        self.assertIs(first, get_logger("src.example"))
        first.debug("third")
        lines = (root / "example.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines, console.getvalue().splitlines())
        self.assertEqual([line.rsplit(" - ", 1)[1] for line in lines],
                         ["first", "second", "third"])

    def test_existing_console_and_json_output_are_preserved(self):
        root, manager, console = self.isolate_loggers()
        logger = manager.getLogger("example")
        stream = logging.StreamHandler(console)
        logger.addHandler(stream)
        self.addCleanup(stream.close)

        class JsonFormatter(logging.Formatter):
            def format(self, record):
                return json.dumps(vars(record), ensure_ascii=False)

        self.assertIs(logger, get_logger("example"))
        self.assertIs(logger, get_logger("example"))
        path = root / "output.jsonl"
        # JSON must see the same record after it has passed through the text handler.
        json_handler = attach_rotating_file_handler(logger, path, max_bytes=4096,
                                                    backup_count=1, formatter=JsonFormatter())
        for handler in logger.handlers:
            self.addCleanup(handler.close)
        self.assertIn(stream, logger.handlers)
        self.assertIn(json_handler, logger.handlers)
        self.assertEqual(len(logger.handlers), 3)
        logger.info("日本語")
        (text_line,) = (root / "example.log").read_text(encoding="utf-8").splitlines()
        (json_line,) = path.read_text(encoding="utf-8").splitlines()
        self.assertTrue(text_line.endswith(" - 日本語"))
        self.assertEqual(console.getvalue().splitlines(), ["日本語"])
        payload = json.loads(json_line)
        self.assertEqual(payload["msg"], "日本語")
        self.assertNotIn("_sh_core_log_deliveries", payload)

    def test_rotation_preserves_three_generations_and_shared_file_reopens(self):
        root, _, console = self.isolate_loggers()
        path = root / "example.log"
        original = b"x" * (2 * 1024 * 1024 - 30)
        path.write_bytes(original)
        for i in (1, 2, 3):
            path.with_suffix(f".log.{i}").write_text(str(i), encoding="utf-8")

        first = get_logger("example")
        alias = get_logger("src.example")
        handler = first.handlers[0]
        self.assertIs(handler, alias.handlers[0])
        self.addCleanup(handler.close)
        first.info("before reopening")
        self.assertEqual(path.with_suffix(".log.1").read_bytes(), original)
        self.assertEqual(path.with_suffix(".log.2").read_bytes(), b"1")
        self.assertEqual(path.with_suffix(".log.3").read_bytes(), b"2")
        self.assertFalse(path.with_suffix(".log.4").exists())

        # Model restarting from the same log, without reopening on each emit.
        handler.close()
        self.assertNotIn(handler, first.handlers)
        self.assertNotIn(handler, alias.handlers)
        self.assertIs(first, get_logger("example"))
        self.assertIs(alias, get_logger("src.example"))
        reopened = next(h for h in alias.handlers if isinstance(h, logging.FileHandler))
        self.assertIsNot(reopened, handler)
        self.assertIn(reopened, first.handlers)
        for logger in (first, alias):
            self.assertEqual(len(logger.handlers), 2)
            for h in logger.handlers:
                self.addCleanup(h.close)

        alias.info("after reopening")
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines, console.getvalue().splitlines())
        self.assertEqual([line.rsplit(" - ", 1)[1] for line in lines],
                         ["before reopening", "after reopening"])
