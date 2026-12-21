"""Exercise the production warmup and reader without game resources."""
import ast
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import imagehash
import numpy as np
from PIL import Image

from src.classes import Judge, result_side
from src.define import PosResultJudge, hash_digits
from src import result_hash_warmup as warmup


def reader_method(name, **overrides):
    path = Path(__file__).resolve().parents[1] / "src" / "screen_reader.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    scope = {**globals(), "DetailedResult": object, **overrides}
    exec(compile(ast.Module([node], type_ignores=[]), str(path), "exec"), scope)
    return scope[name]


class ResultHashWarmupTests(unittest.TestCase):
    def test_live_reader_is_nonblocking_and_reads_current_screen_only(self):
        started, release, finished = Event(), Event(), Event()
        real_thread = warmup.Thread
        workers = []

        def slow_phash(image):
            self.assertEqual((image.mode, image.size), ("1", (23, 15)))
            started.set()
            if not release.wait(3):
                raise TimeoutError("fixture cleanup")

        def thread_factory(*, target, **options):
            def run():
                try:
                    target()
                finally:
                    finished.set()
            thread = real_thread(target=run, **options)
            workers.append(thread)
            return thread

        recog = Mock()
        recog.get_result.return_value = None
        init = reader_method("__init__", SongDatabase=Mock(),
                             start_result_hash_warmup=warmup.start_result_hash_warmup)
        read = reader_method("read_result_screen", recog=recog)
        reader = SimpleNamespace()
        with patch.object(warmup, "Thread", side_effect=thread_factory), patch.object(
            warmup.imagehash, "phash", side_effect=slow_phash
        ) as phash:
            try:
                init(reader, warm_result_hash=True)
                self.assertTrue(started.wait(1))
                self.assertTrue(workers[0].daemon)
                reader.screen = object()
                self.assertIsNone(read(reader))
                recog.get_result.assert_not_called()
                self.assertFalse(finished.is_set())
                release.set()
                self.assertTrue(finished.wait(1))
                reader.screen = object()
                self.assertIsNone(read(reader))
                recog.get_result.assert_called_once_with(reader.screen)
                phash.assert_called_once()
            finally:
                release.set()
                for thread in workers:
                    thread.join(3)

    def test_background_failure_is_bounded_and_transient_failure_recovers(self):
        def run_inline(**args):
            return SimpleNamespace(start=args["target"])

        for restored in (False, True):
            with self.subTest(restored=restored), patch.object(warmup, "Thread", side_effect=run_inline), patch.object(
                warmup.imagehash, "phash", side_effect=[OSError("backend"), None if restored else OSError("backend")]
            ) as phash, patch.object(warmup, "logger") as logger:
                self.assertEqual(warmup.start_result_hash_warmup().is_set(), restored)
                self.assertEqual(phash.call_count, 2)
                self.assertEqual(logger.exception.call_count, int(not restored))

    def test_thread_start_failure_does_not_run_phash_inline(self):
        with patch.object(warmup, "Thread") as thread, patch.object(
            warmup.imagehash, "phash"
        ) as phash, patch.object(warmup, "logger") as logger:
            thread.return_value.start.side_effect = RuntimeError("thread unavailable")
            self.assertFalse(warmup.start_result_hash_warmup().is_set())
            phash.assert_not_called()
            logger.exception.assert_called_once()

    def test_process_exits_with_warmup_still_in_progress(self):
        root = Path(__file__).resolve().parents[1]
        program = """
from threading import Event
from src import result_hash_warmup as worker
started = Event()
def block(image):
    started.set()
    Event().wait()
worker.imagehash.phash = block
ready = worker.start_result_hash_warmup()
assert started.wait(3) and not ready.is_set()
"""
        # Exit without releasing the worker; no Qt or executor shutdown waits on it.
        subprocess.run([sys.executable, "-c", program],
                       env={**os.environ, "PYTHONPATH": str(root)}, check=True, timeout=10)

    def test_offline_reader_keeps_synchronous_behavior(self):
        init = reader_method("__init__", SongDatabase=Mock(), start_result_hash_warmup=Mock())
        reader = SimpleNamespace()
        init(reader)
        recog = Mock()
        recog.get_result.return_value = None
        read = reader_method("read_result_screen", recog=recog)
        self.assertIsNone(read(reader))
        recog.get_result.assert_called_once_with(None)
        init.__globals__["start_result_hash_warmup"].assert_not_called()
