"""基準版で失敗する回帰テスト。実装変更後は同じ外部の期待値を残す。"""
import copy
from pathlib import Path
import tempfile
import threading
import unittest
from types import MethodType
from unittest.mock import Mock, patch

import misc.test_database_queries as helpers
from misc import test_recognition_loop as gui
from src.classes import Judge, clear_lamp, detect_mode
from src.official_csv_import import OfficialCsvImportPlan, OfficialCsvImporter
from src.result import BpiDetail, DetailedResult
from src.result_database import ResultDatabase
from src.songinfo import OneSongInfo, SongDatabase


class ReviewProbes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("load", "save"):
            guard = patch.object(SongDatabase, name)
            guard.start()
            self.addCleanup(guard.stop)
        self.db = ResultDatabase(storage_path=Path(folder.name) / "db.sqlite",
                                 legacy_pickle_path=Path(folder.name) / "absent")
        self.addCleanup(self.db.shutdown_servers)

    def row(self, title):
        return helpers.DatabaseQueryTests()._score(title, 1500, 10, 1700000000)

    def test_bpim2_survives_image_path_update(self):
        db = self.db
        row = self.row("Test")
        db.persist_one(row)
        snapshot = copy.deepcopy(row)
        answer = BpiDetail(value=12.34, source="bpim2", arena_averages=[])
        with patch("src.result._fetch_bpim2_bpi", return_value=answer):
            _ = DetailedResult(None, row, level=12).bpi_detail
        db.save_image_path(row, "x.png")
        db.update_bpim2(db.database, snapshot, answer)
        db.load()
        self.assertEqual(db.results[0].bpim2, 12.34)

    def test_csv_rollback_keeps_independent_play(self):
        db = self.db
        rows = [self.row("CSV1"), self.row("CSV2")]
        for row in rows:
            row.detect_mode = detect_mode.select
            row.timestamp = 0
            row.option.valid = False

        def step(n, total):
            if n == 1:
                play = self.row("PLAY")
                play.detect_mode = detect_mode.play
                play.judge = Judge(pg=100)
                self.assertEqual(db.persist_one(play), "saved")
            if n == 2:
                raise OSError("synthetic CSV failure")

        with self.assertRaises(OSError):
            OfficialCsvImporter(db).apply(OfficialCsvImportPlan(results=rows), step)
        db.save()
        db.load()
        self.assertEqual([r.title for r in db.results], ["PLAY"])

    def test_stale_stats_cannot_repopulate_cache(self):
        db = self.db
        a, b = self.row("A"), self.row("B")
        for r in (a, b):
            db.song_database.add(OneSongInfo(r.title, r.play_style, r.difficulty,
                                             level=12, notes=1000))
        db.persist_one(a)
        captured, resume = threading.Event(), threading.Event()
        original = db.get_all_best_results

        def delayed_read():
            result = original()
            captured.set()
            if not resume.wait(5):
                raise TimeoutError("writer did not complete")
            return result

        from concurrent.futures import ThreadPoolExecutor
        with patch.object(db, "get_all_best_results", side_effect=delayed_read):
            with ThreadPoolExecutor(max_workers=1) as executor:
                reader = executor.submit(db._level_stats)
                try:
                    self.assertTrue(captured.wait(5))
                    db.persist_one(b)
                finally:
                    resume.set()
                reader.result(timeout=5)
        self.assertEqual(db._level_stats()["sp"]["12"]["total"], 2)

    def selection(self, title):
        row = self.row(title)
        row.detect_mode = detect_mode.select
        row.timestamp = 0
        row.option.valid = False
        return row

    def test_csv_interleaving(self):
        from concurrent.futures import ThreadPoolExecutor
        for fail in (False, True):
            paused, resume = threading.Event(), threading.Event()
            plan = OfficialCsvImportPlan(results=[self.selection(f"{fail}-{i}") for i in range(2)])

            def progress(n, total):
                if n == 1:
                    paused.set()
                    self.assertTrue(resume.wait(5))
                elif fail:
                    raise OSError

            with ThreadPoolExecutor(1) as pool:
                job = pool.submit(OfficialCsvImporter(self.db).apply, plan, progress)
                try:
                    self.assertTrue(paused.wait(5))
                    self.assertFalse(any(r.title == f"{fail}-0" for r in self.db.results))
                    play = self.row(f"play-{fail}")
                    play.detect_mode = detect_mode.play
                    self.db.persist_one(play)
                finally:
                    resume.set()
                if fail:
                    with self.assertRaises(OSError):
                        job.result()
                else:
                    job.result()
            for _ in range(2):
                self.db.load()
                titles = [r.title for r in self.db.results]
                self.assertEqual(titles.count(play.title), 1)
                self.assertEqual(sum(t.startswith(f"{fail}-") for t in titles), 0 if fail else 2)
                self.db.save()

    def window(self):
        w = Mock(result_database=self.db, current_mode=detect_mode.play, _play_sequence=1,
                 current_judge=Judge(pg=100), today_judge=Judge(), play_count=0,
                 _recognizing=False, _previous_tick=0, _pending_saves={}, _result_screen_handled=False)
        for name, value in dict(logger=Mock(), QTimer=Mock(), DetailedResult=DetailedResult,
                                clear_lamp=clear_lamp).items():
            guard = patch.object(gui, name, value, create=True)
            guard.start()
            self.addCleanup(guard.stop)
        for name in ("main_loop", "on_mode_changed", "process_result_mode", "_persist_record"):
            setattr(w, name, MethodType(gui.window_method(name), w))
        w._active_imports = set()
        w._switching_account = w._closing = False
        w._finished_play = None
        w.otoge_input_viewer_client.finish_play.return_value = None
        w.detect_current_mode.return_value = detect_mode.result
        w.obs_manager.is_spout_capture.return_value = False
        play = self.row("PLAY")
        play.detect_mode = detect_mode.play
        play.judge = Judge(pg=100)
        w.screen_reader.read_play_screen.return_value = play
        w.screen_reader.read_result_screen.return_value = DetailedResult(None, self.row("Score"))
        w._set_result_screen_handled.side_effect = lambda flag: setattr(w, "_result_screen_handled", flag)
        return w

    def _api_window(self, sink):
        from misc.test_developer_api_state import chart
        from src.classes import play_mode
        from src.developer_api_state import DeveloperApiState

        w = self.window()
        w.last_play_mode = play_mode.sp_1p_l_new
        w.obs_manager.is_spout_capture.return_value = False
        w.obs_manager.is_capture_ready.return_value = True
        w.process_play_mode = MethodType(gui.window_method("process_play_mode"), w)
        w.screen_reader.get_judge_from_play_screen.return_value = w.current_judge
        api = w._developer_api_state = DeveloperApiState(sink)
        api.seed()
        api.frame(True)
        api.transition("select", None, 0)
        api.select(chart("Score"))
        api.transition("play", w.last_play_mode.name, w._play_sequence)
        api.judge(w.current_judge)
        return w

    @staticmethod
    def _tick(w, mode):
        w.detect_current_mode.return_value = mode
        w.main_loop()

    def _result_count(self):
        self.db.load()
        return sum(r.detect_mode == detect_mode.result for r in self.db.results)

    def test_api_long_capture_gap_does_not_attach_new_result_to_old_play(self):
        from misc.test_developer_api_state import Sink

        sink = Sink()
        with patch("src.developer_api_state.monotonic", return_value=10.) as clock:
            w = self._api_window(sink)
            w.obs_manager.is_capture_ready.return_value = False
            self._tick(w, detect_mode.play)
            clock.return_value += 180
            w.obs_manager.is_capture_ready.return_value = True
            w.screen_reader.read_result_screen.return_value = DetailedResult(None, self.row("B"))
            for _ in range(2):
                self._tick(w, detect_mode.result)
        result = sink.last("result")
        self.assertEqual(self._result_count(), 1)
        self.assertEqual(result["data"]["status"], "confirmed")
        self.assertEqual(result["data"]["music"]["title"], "B")
        self.assertIsNone(result["play_id"])
        self.assertIsNone(result["data"]["chart_changed"])

    def test_api_short_loss_and_long_gap_to_play_have_different_identity(self):
        from misc.test_developer_api_state import Sink

        sink = Sink()
        with patch("src.developer_api_state.monotonic", return_value=10.) as clock:
            w = self._api_window(sink)
            original = sink.last("play")
            w.screen_reader.get_judge_from_play_screen.return_value = None
            self._tick(w, detect_mode.play)
            self.assertFalse(sink.last("play")["data"]["valid"])
            w.obs_manager.is_capture_ready.return_value = False
            self._tick(w, detect_mode.play)
            clock.return_value += .1
            w.obs_manager.is_capture_ready.return_value = True
            w.screen_reader.get_judge_from_play_screen.return_value = Judge(pg=101)
            self._tick(w, detect_mode.play)
            self.assertEqual(sink.last("play")["play_id"], original["play_id"])
            self.assertTrue(sink.last("play")["data"]["valid"])
            w.obs_manager.is_capture_ready.return_value = False
            self._tick(w, detect_mode.play)
            clock.return_value += 180
            w.obs_manager.is_capture_ready.return_value = True
            w.screen_reader.get_judge_from_play_screen.return_value = None
            self._tick(w, detect_mode.play)
            resumed = sink.last("play")
            self.assertNotEqual(resumed["play_id"], original["play_id"])
            for field in ("judge", "music", "observed_at_ms"):
                self.assertIsNone(resumed["data"][field])
            w.screen_reader.get_judge_from_play_screen.return_value = Judge(pg=2)
            self._tick(w, detect_mode.play)
            self.assertEqual(sink.last("play")["play_id"], resumed["play_id"])
            self.assertEqual(sink.last("play")["data"]["ex_score"], 4)
            self.assertEqual(w._play_sequence, 1)
            self.assertEqual(len(self.db.database.get_all_results()), 0)

    def test_api_result_init_before_confirmation_keeps_id(self):
        from misc.test_developer_api_state import Sink

        sink = Sink()
        with patch.object(gui, "time") as app_clock, patch(
            "src.developer_api_state.monotonic", return_value=10.
        ) as clock:
            app_clock.monotonic.side_effect = clock
            w = self._api_window(sink)
            play_id = sink.last("play")["play_id"]
            self._tick(w, detect_mode.result)
            self._tick(w, detect_mode.init)
            self.assertEqual(sink.last("result")["data"]["status"], "inactive")
            clock.return_value += .1
            self._tick(w, detect_mode.result)
            self._tick(w, detect_mode.result)
        self.assertEqual(self._result_count(), 1)
        self.assertEqual(sink.last("result")["data"]["status"], "confirmed")
        self.assertEqual(sink.last("result")["play_id"], play_id)

    def test_api_confirmed_result_is_restored_in_live_and_requested_snapshots(self):
        import asyncio
        from misc.test_developer_api_transport import receive
        from src.developer_api_state import DeveloperApiState
        from src.developer_api_transport import DeveloperApiServer
        from websockets.asyncio.client import connect

        async def check():
            server = DeveloperApiServer(0)
            w = self._api_window(server)
            server.start(w._developer_api_state.initial())
            try:
                async with asyncio.timeout(5):
                    while not server.bound_port:
                        await asyncio.sleep(.01)
                    url = f"ws://127.0.0.1:{server.bound_port}/api/v1?topics=result"
                    async with connect(url, proxy=None) as peer:
                        self.assertEqual((await receive(peer))["data"]["status"], "inactive")
                        self._tick(w, detect_mode.result)
                        self._tick(w, detect_mode.result)
                        pending, confirmed = await receive(peer), await receive(peer)
                        self.assertEqual(pending["data"]["status"], "pending")
                        self.assertEqual(confirmed["data"]["status"], "confirmed")
                        self.assertIsNotNone(confirmed["play_id"])
                        self._tick(w, detect_mode.init)
                        self.assertEqual((await receive(peer))["data"]["status"], "inactive")
                        self._tick(w, detect_mode.result)
                        self._tick(w, detect_mode.result)
                        restored = await receive(peer)
                        self.assertEqual(restored["data"], confirmed["data"])
                        self.assertEqual(restored["play_id"], confirmed["play_id"])
                        self.assertGreater(restored["sequence"], confirmed["sequence"])
                        self.assertEqual(restored["data"]["confirmation_sequence"], confirmed["sequence"])
                        await peer.send('{"type":"request_snapshot"}')
                        self.assertEqual(await receive(peer), restored)
                    async with connect(url, proxy=None) as fresh:
                        self.assertEqual(await receive(fresh), restored)
                    # Replacing only the API cannot prove the previous result belongs to its session.
                    from contextlib import redirect_stdout
                    from io import StringIO
                    from misc.developer_api_client import View

                    output = StringIO()
                    with redirect_stdout(output):
                        view = View()
                        seen = set()
                        for message in (confirmed, restored, restored):
                            view.update(message, seen)
                        view.update(restored, set())  # First snapshot after a reconnect.
                    lines = output.getvalue().splitlines()
                    self.assertEqual(sum(line.startswith("confirmed snapshot ") for line in lines), 2)
                    self.assertEqual(sum(line.startswith(f"confirmed {confirmed['play_id']} ") for line in lines), 1)
                self.assertTrue(await asyncio.to_thread(server.stop, 5))
                server = DeveloperApiServer(0)
                state = w._developer_api_state = DeveloperApiState(server)
                server.start(state.initial())
                async with asyncio.timeout(5):
                    while not server.bound_port:
                        await asyncio.sleep(.01)
                    url = f"ws://127.0.0.1:{server.bound_port}/api/v1?topics=result"
                    async with connect(url, proxy=None) as restarted:
                        self.assertEqual((await receive(restarted))["data"]["status"], "inactive")
                        self._tick(w, detect_mode.result)
                        unavailable = await receive(restarted)
                        self.assertEqual(unavailable["data"]["status"], "unavailable")
                        self.assertNotEqual(unavailable["session_id"], restored["session_id"])
                        self.assertIsNone(unavailable["play_id"])
                    self.assertEqual(self._result_count(), 1)
            finally:
                self.assertTrue(await asyncio.to_thread(server.stop, 5))

        asyncio.run(check())

    def _retry_result_fixture(self, api_enabled):
        from misc.test_developer_api_state import Sink

        for name in ("datetime", "time"):
            guard = patch.object(gui, name)
            self.addCleanup(guard.stop)
            guard.start()
        api_clock = patch("src.developer_api_state.monotonic", return_value=10.)
        self.addCleanup(api_clock.stop)
        clock = api_clock.start()
        gui.time.monotonic.return_value = 10.
        sink = Sink()
        w = self._api_window(sink)
        if not api_enabled:
            w._developer_api_state = None
        w.screen_reader.read_result_screen.side_effect = lambda: DetailedResult(None, self.row("Score"))

        def tick(ms, mode=detect_mode.result, offset=800):
            gui.datetime.datetime.now.return_value.timestamp.return_value = 1_700_000_000 + (offset + ms) / 1000
            gui.time.monotonic.return_value = clock.return_value = 10 + ms / 1000
            self._tick(w, mode)

        return w, sink, tick

    @staticmethod
    def _confirmations(sink):
        return [(event, options) for name, event, options in sink.messages
                if name == "result" and event["data"]["status"] == "confirmed"]

    def _check_result_retry(self, *, api_enabled, offset, succeeds_in_init=False):
        w, sink, tick_at = self._retry_result_fixture(api_enabled)

        def tick(ms, mode=detect_mode.result):
            tick_at(ms, mode, offset)

        original_id = sink.last("play")["play_id"]
        tick(0)
        with patch.object(self.db.database, "insert_result", side_effect=OSError("synthetic first save")):
            tick(100)
        self.assertEqual(len(w._pending_saves), 1)
        delay, retry = gui.QTimer.singleShot.call_args.args
        self.assertEqual(delay, 1000)
        if succeeds_in_init:
            # An init frame just before the timer fires, e.g. a capture
            # frame classification miss while the save is already queued.
            for ms in range(200, 1000, 100):
                tick(ms)
            tick(1000, detect_mode.init)
            gui.time.monotonic.return_value += .1
            retry()
            self.assertTrue(w._result_screen_handled)
        else:
            tick(200, detect_mode.init)
            for ms in range(300, 1200, 100):
                tick(ms)
            retry()
        tick(1200)
        tick(1300)
        self.assertFalse(w._pending_saves)
        confirms = self._confirmations(sink)
        if api_enabled:
            self.assertEqual({m["play_id"] for m, _ in confirms}, {original_id})
            with self.subTest("API"):
                self.assertEqual(len({m["data"]["confirmation_sequence"] for m, _ in confirms}), 1)
        with self.subTest("SQLite"):
            self.assertEqual(self._result_count(), 1)
            self.assertEqual(sum(r.detect_mode == detect_mode.play for r in self.db.results), 1)

    def test_result_retry_across_second_and_short_init(self):
        self._check_result_retry(api_enabled=True, offset=800)

    def test_result_retry_within_same_second(self):
        self._check_result_retry(api_enabled=True, offset=100)

    def test_result_retry_without_api(self):
        self._check_result_retry(api_enabled=False, offset=800)

    def test_result_retry_succeeds_while_init(self):
        self._check_result_retry(api_enabled=False, offset=800, succeeds_in_init=True)

    def _check_result_resume_limit(self, gap_ms, *, enabled=True, fail_first_retry=False, capture_lost_at=None):
        w, sink, tick = self._retry_result_fixture(enabled)
        original = sink.last("play")["play_id"]
        tick(0)
        with patch.object(self.db.database, "insert_result", side_effect=OSError("first save")):
            tick(100)
        original_timestamp = w.result_timestamp
        delay, retry = gui.QTimer.singleShot.call_args.args
        self.assertEqual(delay, 1000)
        self.assertEqual(len(w._pending_saves), 1)
        resume = 200 + gap_ms

        def run_callback(ms, callback):
            gui.time.monotonic.return_value = 10 + ms / 1000
            with patch("src.developer_api_state.monotonic", return_value=10 + ms / 1000):
                callback()

        timeline = {ms: detect_mode.init for ms in range(200, resume, 100)}
        timeline.update({resume: detect_mode.result, resume + 100: detect_mode.result,
                         resume + 200: detect_mode.result})
        if fail_first_retry:
            timeline.update({ms: detect_mode.result for ms in range(resume + 300, 3120, 100)})
        timeline[1120] = None  # Timer fires 20 ms after its scheduled time.
        if capture_lost_at is not None:
            timeline[capture_lost_at] = detect_mode.init
        transition_clock_reads = []
        for ms, mode in sorted(timeline.items()):
            if mode is None:
                if fail_first_retry:
                    with patch.object(self.db.database, "insert_result", side_effect=OSError("first retry")):
                        run_callback(ms, retry)
                    self.assertEqual(len(w._pending_saves), 1)
                else:
                    run_callback(ms, retry)
            else:
                w.obs_manager.is_capture_ready.return_value = ms != capture_lost_at
                last = gui.time.monotonic.call_count
                tick(ms, mode)
                if ms in (200, resume) and enabled and gap_ms == 1000:
                    # Capture start/end and one shared transition-time read.
                    transition_clock_reads.append(gui.time.monotonic.call_count - last)

        if fail_first_retry:
            self.assertEqual(len(w._pending_saves), 1)
            self.assertEqual(self._result_count(), 0)
            delay, second_retry = gui.QTimer.singleShot.call_args.args
            self.assertEqual(delay, 2000)
            run_callback(3120, second_retry)
            tick(3220)

        self.assertFalse(w._pending_saves)
        inside = gap_ms <= 1000 and capture_lost_at is None
        result_count = self._result_count()
        self.assertEqual(result_count, 1 if inside else 2)
        self.assertEqual(sum(r.detect_mode == detect_mode.play for r in self.db.results), 1)
        if inside:
            self.assertEqual(w.result_timestamp, original_timestamp)
        if enabled:
            confirms = self._confirmations(sink)
            keys = {(m["session_id"], m["data"]["confirmation_sequence"]) for m, _ in confirms}
            # A delayed event followed by a restored snapshot is still one
            # confirmation: the two envelopes have the same confirmation ID.
            self.assertEqual(len(keys), 1 if inside else 2)
            self.assertEqual({m["play_id"] for m, _ in confirms}, {original} if inside else {original, None})
            if not inside:
                self.assertEqual([opts["event_only"] for _, opts in confirms], [True, False])
            elif not fail_first_retry:
                self.assertEqual([opts["event_only"] for _, opts in confirms], [True, False])
                self.assertEqual(confirms[0][0]["data"], confirms[1][0]["data"])
        if transition_clock_reads:
            self.assertEqual(transition_clock_reads, [3, 3])

    def test_retry_while_init_near_resume_limit(self):
        self._check_result_resume_limit(950)

    def test_retry_while_init_near_resume_limit_with_api_off(self):
        self._check_result_resume_limit(950, enabled=False)

    def test_retry_while_init_just_before_resume_limit(self):
        self._check_result_resume_limit(990)

    def test_retry_while_init_at_resume_limit(self):
        self._check_result_resume_limit(1000)

    def test_retry_while_init_just_after_resume_limit(self):
        self._check_result_resume_limit(1001)

    def test_retry_while_init_failure_then_second_retry_saves_original(self):
        self._check_result_resume_limit(950, fail_first_retry=True)

    def test_retry_while_init_cannot_resume_across_capture_loss(self):
        self._check_result_resume_limit(950, capture_lost_at=500)

    def test_retry_while_init_capture_loss_after_success_invalidates_guard(self):
        self._check_result_resume_limit(950, capture_lost_at=1130)

    def _check_tick_delay_before_init(self, delay_ms, *, enabled=True, lose_capture=False,
                                      stale_spout=False, slow_ocr=False, short_flicker_ms=100):
        w, sink, tick = self._retry_result_fixture(enabled)
        original_id = sink.last("play")["play_id"]
        if stale_spout:
            w.obs_manager.is_spout_capture.return_value = True
            w.obs_manager.capture_sample = (1, 1)
            w.obs_manager.capture_sample_completed_ns = 10_000_000_000
            gui.time.perf_counter_ns.return_value = 10_000_000_000
        tick(0)
        if slow_ocr:
            read = w.screen_reader.read_result_screen.side_effect

            def slow_read():
                gui.time.monotonic.return_value += .3
                return read()
            w.screen_reader.read_result_screen.side_effect = slow_read
        if stale_spout:
            w.obs_manager.capture_sample = (1, 2)
            w.obs_manager.capture_sample_completed_ns = 10_100_000_000
            gui.time.perf_counter_ns.return_value = 10_100_000_000
        with patch.object(self.db.database, "insert_result", side_effect=OSError("first save")):
            tick(100)
        original_timestamp = w.result_timestamp
        delay, retry = gui.QTimer.singleShot.call_args.args
        self.assertEqual(delay, 1000)
        self.assertEqual(len(w._pending_saves), 1)
        if lose_capture:
            w.obs_manager.is_capture_ready.return_value = False
            tick(200)
            w.obs_manager.is_capture_ready.return_value = True
        if stale_spout:
            # Same sample read again; its completion timestamp never changes.
            gui.time.perf_counter_ns.return_value = 11_200_000_000
            tick(1200)

        enter = 100 + delay_ms
        if stale_spout:
            gui.time.perf_counter_ns.return_value = (10_000 + enter) * 1_000_000
        tick(enter, detect_mode.init)
        retry_ms = max(1120, enter + 10)
        gui.time.monotonic.return_value = 10 + retry_ms / 1000
        with patch("src.developer_api_state.monotonic", return_value=10 + retry_ms / 1000):
            retry()
        if short_flicker_ms > 100:
            for ms in range(enter + 100, enter + short_flicker_ms, 100):
                tick(ms, detect_mode.init)
        allowed = delay_ms < 2000 and not lose_capture and not stale_spout and short_flicker_ms <= 1000
        after = enter + short_flicker_ms
        for index, ms in enumerate((after, after + 100, after + 200), 3):
            if stale_spout:
                ns = (10_000 + ms) * 1_000_000
                gui.time.perf_counter_ns.return_value = ns
                w.obs_manager.capture_sample = (1, index)
                w.obs_manager.capture_sample_completed_ns = ns
            tick(ms)
        self.assertFalse(w._pending_saves)
        if enabled:
            confirms = [m for m, _ in self._confirmations(sink)]
            ids = {m["play_id"] for m in confirms}
            self.assertEqual(ids, {original_id} if allowed else {original_id, None})
            self.assertEqual(len({m["data"]["confirmation_sequence"] for m in confirms}), 1 if allowed else 2)
        with self.subTest("SQLite"):
            self.assertEqual(self._result_count(), 1 if allowed else 2)
        with self.subTest("timestamp"):
            self.assertEqual(w.result_timestamp == original_timestamp, allowed)
        self.assertEqual(w.obs_manager.screenshot.call_count, 6 + int(stale_spout)
                         + ((short_flicker_ms - 1) // 100 if short_flicker_ms > 100 else 0))

    def test_retry_after_tick_delay_before_first_init(self):
        self._check_tick_delay_before_init(1010)

    def test_retry_after_tick_delay_before_first_init_with_api_off(self):
        self._check_tick_delay_before_init(1010, enabled=False)

    def test_retry_after_exactly_one_second_before_first_init(self):
        self._check_tick_delay_before_init(1000)

    def test_retry_after_one_second_and_one_ms_before_first_init(self):
        self._check_tick_delay_before_init(1001)

    def test_retry_after_1999_ms_before_first_init(self):
        self._check_tick_delay_before_init(1999)

    def test_retry_after_2000_ms_before_first_init(self):
        self._check_tick_delay_before_init(2000)

    def test_retry_after_2000_ms_before_first_init_even_if_ocr_finishes_late(self):
        self._check_tick_delay_before_init(2000, slow_ocr=True)

    def test_retry_cannot_bridge_explicit_capture_loss_before_first_init(self):
        self._check_tick_delay_before_init(1010, lose_capture=True)

    def test_retry_cannot_bridge_reused_spout_before_first_init(self):
        self._check_tick_delay_before_init(2000, enabled=False, stale_spout=True)

    def test_retry_cannot_bridge_reused_spout_with_api_on(self):
        self._check_tick_delay_before_init(2000, stale_spout=True)

    def test_retry_cannot_extend_init_itself_past_one_second_after_tick_delay(self):
        self._check_tick_delay_before_init(1010, short_flicker_ms=1001)

    def _warming_result_window(self, enabled):
        from misc.test_result_hash_warmup import reader_method
        from types import SimpleNamespace

        w, sink, tick = self._retry_result_fixture(enabled)
        ready = threading.Event()
        reader = SimpleNamespace(_result_hash_ready=ready, screen=None)
        recog = Mock()
        recog.get_result.return_value = None
        read = reader_method("read_result_screen", recog=recog)

        def read_result():
            previously = recog.get_result.call_count
            reader.screen = w.obs_manager.screen
            read(reader)
            if recog.get_result.call_count > previously:
                row = self.row("Score")
                row.judge = Judge(pg=700, gr=100)
                return DetailedResult(None, row)

        w.screen_reader.read_result_screen.side_effect = read_result
        w.obs_manager.is_spout_capture.return_value = True

        def capture(ms, mode=detect_mode.result, *, new=True):
            now_ns = (10_000 + ms) * 1_000_000
            gui.time.perf_counter_ns.return_value = now_ns
            if new:
                w.obs_manager.capture_sample = (1, ms + 1)
                w.obs_manager.capture_sample_completed_ns = now_ns
                w.obs_manager.screen = object()
            tick(ms, mode)

        return w, sink, capture, ready, recog

    def _finish_after_warmup(self, enabled):
        w, sink, capture, ready, recog = self._warming_result_window(enabled)
        original_id = sink.last("play")["play_id"]
        for ms in range(0, 3800, 100):
            capture(ms)
        self.assertEqual(w.obs_manager.screenshot.call_count, 38)
        recog.get_result.assert_not_called()
        self.assertIsNone(w.result_pre)
        self.assertEqual(self._result_count(), 0)
        if enabled:
            pending = sink.last("result")
            self.assertEqual((pending["data"]["status"], pending["play_id"]), ("pending", original_id))
        ready.set()
        for ms in (3800, 3900, 4000):
            capture(ms)
        self.assertEqual(recog.get_result.call_count, 2)
        self.assertEqual(self._result_count(), 1)
        self.assertFalse(w._pending_saves)
        if enabled:
            confirms = [m for m, _ in self._confirmations(sink)]
            self.assertEqual(len(confirms), 1)
            self.assertEqual(confirms[0]["play_id"], original_id)
            self.assertIsNotNone(confirms[0]["data"]["confirmation_sequence"])
            self.assertEqual(confirms[0]["data"]["judge"]["pg"], 700)
            self.assertEqual(confirms[0]["data"]["judge"]["gr"], 100)
            self.assertEqual(confirms[0]["data"]["ex_score"], 1500)

    def test_first_result_waits_without_losing_id(self):
        self._finish_after_warmup(True)

    def test_first_result_waits_and_saves_once_with_api_off(self):
        self._finish_after_warmup(False)

    def test_warmup_completion_does_not_save_a_result_already_left(self):
        w, sink, capture, ready, recog = self._warming_result_window(True)
        capture(0)
        capture(100, detect_mode.select)
        ready.set()
        capture(3800, detect_mode.select)
        recog.get_result.assert_not_called()
        self.assertEqual(self._result_count(), 0)
        self.assertFalse(self._confirmations(sink))
        self.assertEqual(sink.last("result")["data"]["status"], "inactive")

    def test_account_switch_during_warmup_does_not_restore_old_play(self):
        from concurrent.futures import Future
        from types import SimpleNamespace
        from misc.test_developer_api_app_hooks import ROOT, window_methods

        w, sink, capture, ready, recog = self._warming_result_window(True)
        original = sink.last("play")
        capture(0)
        capture(100, detect_mode.select)
        old_path = self.db.database.db_path
        new_path = Path(old_path).parent / "new-account.sqlite"
        barrier = Future()
        barrier.set_result(None)
        sink.pause = Mock(return_value=barrier)
        sink.resume = Mock()
        w._developer_api_server = sink
        w._official_csv_worker = None
        w.score_viewer = None
        w.rival_manager.shutdown.return_value = True
        w.config.selected_account_id = "old"
        w.config.accounts = [{"id": "new", "name": "new"}]
        w.config.account_database_path.return_value = new_path
        w.config.account_playlog_path.return_value = new_path.with_suffix(".pkl")
        w.ui.account.switched = "{name}"
        methods = window_methods((ROOT / "notes_counter.pyw").read_text(encoding="utf-8-sig"))
        methods["switch_account"].__globals__["RivalImage"] = SimpleNamespace(load_all=lambda _: [])
        for name in ("_continue_account_switch", "_finish_account_switch"):
            setattr(w, name, MethodType(methods[name], w))

        methods["switch_account"](w, "new")
        sink.pause.assert_called_once()
        sink.resume.assert_called_once()
        self.assertFalse(w._switching_account)
        self.assertNotEqual(w._developer_api_state.session_id, original["session_id"])
        self.assertEqual(Path(self.db.database.db_path), new_path)
        recog.get_result.assert_not_called()
        ready.set()
        capture(3800, detect_mode.select)
        self.assertEqual(self._result_count(), 0)
        capture(3900, detect_mode.play)
        capture(4000)
        capture(4100)
        self.assertEqual(self._result_count(), 1)
        confirmed = self._confirmations(sink)[0][0]
        self.assertNotEqual(confirmed["session_id"], original["session_id"])
        self.assertNotEqual(confirmed["play_id"], original["play_id"])
        self.assertIsNotNone(confirmed["play_id"])

    def _finish_warmup_after_spout_outage(self, enabled):
        w, sink, capture, ready, recog = self._warming_result_window(enabled)
        original_id = sink.last("play")["play_id"]
        capture(0)
        capture(100)
        ready.set()
        # The capture backend can still report ready while returning an old image.
        capture(2100, new=False)
        capture(2200, new=False)
        recog.get_result.assert_not_called()
        self.assertEqual(self._result_count(), 0)
        capture(2300)
        capture(2400)
        self.assertEqual(self._result_count(), 1)
        if enabled:
            self.assertEqual([m["play_id"] for m, _ in self._confirmations(sink)], [None])
            self.assertNotEqual(original_id, sink.last("result")["play_id"])

    def test_warmup_completion_never_uses_expired_spout_image(self):
        self._finish_warmup_after_spout_outage(True)

    def test_warmup_completion_never_uses_expired_spout_image_with_api_off(self):
        self._finish_warmup_after_spout_outage(False)

    def test_same_score_for_next_play_is_distinct_from_late_retry(self):
        w, sink, tick = self._retry_result_fixture(True)
        one = sink.last("play")["play_id"]
        tick(0)
        with patch.object(self.db.database, "insert_result", side_effect=OSError("synthetic first save")):
            tick(100)
        _, retry = gui.QTimer.singleShot.call_args.args
        tick(200, detect_mode.init)
        # The next play can finish before a manual retry of the old result.
        tick(300, detect_mode.play)
        two = sink.last("play")["play_id"]
        self.assertNotEqual(one, two)
        w.screen_reader.read_play_screen.return_value = None
        for ms in range(400, 60_000, 100):
            tick(ms, detect_mode.play)
        tick(60_000)
        tick(60_100)
        self.assertEqual(sink.last("result")["play_id"], two)
        self.assertEqual(sink.last("result")["data"]["status"], "confirmed")
        retry()
        self.assertFalse(w._pending_saves)
        confirms = self._confirmations(sink)
        self.assertEqual([m["play_id"] for m, _ in confirms], [two, one])
        self.assertFalse(confirms[0][1]["event_only"])
        self.assertTrue(confirms[1][1]["event_only"])
        self.assertEqual(self._result_count(), 2)
        self.assertEqual({(r.title, r.score) for r in self.db.results if r.detect_mode == detect_mode.result},
                         {("Score", 1500)})

    def test_lane_failure_three_ticks(self):
        w = self.window()
        w.random_lane_analysis.end_play.side_effect = OSError
        w._reconcile_lane_chart_with_result.side_effect = OSError
        for _ in range(3):
            w.main_loop()
        self.assertEqual(w.current_mode, detect_mode.result)
        self.assertEqual(w.today_judge.notes, 100)
        self.assertEqual(w.current_judge.notes, 0)
        self.assertEqual(w.play_count, 1)
        w.execute_obs_triggers.assert_called_once_with("result_start")
        self.db.load()
        self.assertEqual([r.title for r in self.db.results], ["PLAY", "Score"])

    def test_oiv_and_database_failure(self):
        w = self.window()
        w.otoge_input_viewer_client.finish_play.side_effect = OSError
        with patch.object(self.db.database, "insert_result", side_effect=OSError):
            w.main_loop()
        self.assertEqual(w.current_mode, detect_mode.result)
        self.assertIn(("play", 1), w._pending_saves)
        gui.window_method("_retry_saves")(w)
        self.assertEqual(w.today_judge.notes, 100)
        self.assertFalse(w._pending_saves)

    def test_manual_retry(self):
        w = self.window()
        register = gui.window_method("_register_music_select_result")
        detail = DetailedResult(None, self.selection("Edited"))
        with patch.object(self.db.database, "insert_result", side_effect=OSError):
            with self.assertRaises(OSError):
                register(w, detail)
        self.assertFalse(self.db.results)
        self.assertFalse(self.db.database.get_all_results())
        self.assertTrue(register(w, detail))
        w.fetch_bpim2_async.assert_called_once()
        w.voice_guidance.announce.assert_not_called()
        self.assertEqual(w.play_count, 0)
        self.db.load()
        self.assertEqual([r.title for r in self.db.results], ["Edited"])

    def test_csv_correction_rechecks_id_and_expected_score(self):
        from src.official_csv_import import OfficialCsvBest
        db = self.db
        row = self.row("A")
        db.persist_one(row)
        db.persist_one(self.row("B"))
        db.song_database.add(OneSongInfo(row.title, row.play_style, row.difficulty, level=12, notes=1000))
        importer = OfficialCsvImporter(db)
        best = OfficialCsvBest("A", row.difficulty, 1400, row.bp, row.lamp)
        plan = importer.build_plan([best], row.play_style)
        self.assertEqual(plan.delete_indexes, {0})
        db.results.reverse()
        row.score += 1
        db.save()
        with self.assertRaises(RuntimeError):
            importer.apply(plan)
        db.load()
        self.assertEqual(db.results[0].score, 1501)
        plan = importer.build_plan([best], row.play_style)
        db.results.reverse()
        with patch.object(db.database, "insert_result", side_effect=OSError):
            with self.assertRaises(OSError):
                importer.apply(plan)
        self.assertCountEqual([r.score for r in db.results], [1501, 1500])
        db.load()
        self.assertCountEqual([r.score for r in db.results], [1501, 1500])
        db.results.reverse()
        importer.apply(plan)
        db.save()
        db.load()
        self.assertEqual({r.title: r.score for r in db.results}, {"A": 1400, "B": 1500})

    def test_csv_same_chart_concurrent_better_score(self):
        def register(n, total):
            better = self.row("A")
            better.score += 10
            self.db.persist_one(better)
        plan = OfficialCsvImportPlan(results=[self.selection("A")])
        summary = OfficialCsvImporter(self.db).apply(plan, register)
        self.assertEqual(summary.skipped, 1)
        self.db.load()
        self.assertEqual([r.score for r in self.db.results], [1510])

    def test_csv_blocks_account_switch_and_rejects_stale_storage(self):
        w = self.window()
        w.current_mode = detect_mode.select
        w._official_csv_worker.isRunning.return_value = True
        with patch.object(self.db, "switch_storage") as switch:
            gui.window_method("switch_account")(w, 2)
            switch.assert_not_called()
            w.refresh_account_menu.assert_called_once()
        plan = OfficialCsvImportPlan(results=[self.selection("A")], storage=self.db.database)
        self.db.switch_storage(self.db.storage_path.with_name("other.sqlite"))
        with self.assertRaises(RuntimeError):
            OfficialCsvImporter(self.db).apply(plan)
        self.assertFalse(self.db.results)

    def test_image_uses_local_or_cached_bpi_and_does_not_fetch(self):
        row = self.row("A")
        self.db.persist_one(row)
        detail = DetailedResult(None, row, level=12)
        with patch("src.result._fetch_bpim2_bpi") as fetch:
            self.assertEqual(detail.get_bpi_detail(allow_fetch=False).source, "local")
            row.bpim2 = 12.34
            self.assertEqual(detail.get_bpi_detail(allow_fetch=False).value, 12.34)
            fetch.assert_not_called()

    def test_bpim2_retries_and_ignores_previous_storage_after_round_trip(self):
        db = self.db
        row = self.row("A")
        db.persist_one(row)
        original = db.database
        answer = BpiDetail(value=12.34, source="bpim2", arena_averages=[])
        with patch.object(db.database, "update_result", side_effect=OSError):
            with self.assertRaises(OSError):
                db.update_bpim2(original, row, answer)
        self.assertIsNone(row.bpim2)
        self.assertTrue(db.update_bpim2(original, row, answer))
        self.assertFalse(db.update_bpim2(original, row, answer))
        path = db.storage_path
        db.switch_storage(path.with_name("other.sqlite"))
        db.switch_storage(path)
        answer.value = 10.0
        self.assertFalse(db.update_bpim2(original, row, answer))
        self.assertEqual(db.results[0].bpim2, 12.34)

    def test_level_cache_restarts_after_storage_change(self):
        db = self.db
        row = self.row("A")
        db.song_database.add(OneSongInfo(row.title, row.play_style, row.difficulty, level=12, notes=1000))
        db.persist_one(row)
        original = db.get_all_best_results
        def read():
            old = original()
            if old:
                db.switch_storage(db.storage_path.with_name("other.sqlite"))
            return old
        with patch.object(db, "get_all_best_results", side_effect=read):
            self.assertFalse(db._level_stats()["sp"])

    def test_same_chart_fetch_is_serialized_and_current_history_is_preserved(self):
        from src.result import OneResult
        w = self.window()
        w._closing = False
        w._bpim2_requests = {}
        w._bpim2_retries = {}
        w.config.selected_account_id = 1
        thread = Mock()
        for name, value in dict(OneResult=OneResult, copy=copy, threading=thread).items():
            guard = patch.object(gui, name, value, create=True)
            guard.start()
            self.addCleanup(guard.stop)
        for name in ("_bpim2_fetch_key", "fetch_bpim2_async", "on_bpim2_fetch_finished", "_store_bpim2"):
            setattr(w, name, MethodType(gui.window_method(name), w))
        db = self.db
        db.current_history = ("other", None, None)
        for i in range(3):
            row = self.row("A")
            row.timestamp += i
            row.score += int(i == 2)
            db.persist_one(row)
            w.fetch_bpim2_async(DetailedResult(None, row, level=12))
        thread.Thread.assert_called_once()
        answer = BpiDetail(value=12.34, source="bpim2", arena_averages=[])
        with patch.object(db, "broadcast_history_cursong_data") as history:
            first = db.results[0]
            w.on_bpim2_fetch_finished(first, answer, w._bpim2_fetch_key(first))
            self.assertEqual(thread.Thread.call_count, 2)
            w.on_bpim2_fetch_finished(row, None, w._bpim2_fetch_key(row))
            self.assertFalse(w._bpim2_requests)
            history.assert_not_called()
        db.load()
        self.assertEqual([r.bpim2 for r in db.results], [12.34, 12.34, None])

    def test_uncommitted_add_is_not_flushed_by_play(self):
        db = self.db
        db.add(self.row("uncommitted"))
        play = self.row("play")
        play.detect_mode = detect_mode.play
        db.persist_one(play)
        self.assertEqual([r["title"] for r in db.database.get_all_results()], ["play"])

    def test_automatic_selection_retries_without_repeated_writes(self):
        w = self.window()
        w._last_import = w._select_retry = None
        w._select_overlay_data = {}
        w.config.enable_random_lane_analysis = False
        detail = DetailedResult(None, self.selection("A"), level=12)
        detail.music_select_difficulty_confirmed = True
        w.screen_reader.read_music_select_screen.return_value = detail
        process = gui.window_method("process_select_mode")
        with patch.object(self.db, "persist_one", side_effect=OSError) as save:
            for _ in range(30):
                process(w)
            save.assert_called_once()
        self.assertIsNone(w._last_import)
        with patch("time.monotonic", return_value=w._select_retry[1]):
            process(w)
        self.assertEqual(len(self.db.results), 1)
