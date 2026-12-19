"""Run: .codex-venv/bin/python -B -m unittest misc.test_database_queries"""

import datetime
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.classes import Judge, clear_lamp, detect_mode, difficulty, play_style
from src.result import DetailedResult, OneResult, PlayOption
from src.result_database import ResultDatabase


class DatabaseQueryTests(unittest.TestCase):
    def test_history_repeated_and_invalid(self):
        db = self.database
        db.ws_server = Mock()
        with patch.object(db, 'get_history_cursong_data', return_value={'counter_play_count': 2}) as make:
            for _ in range(30):
                self.assertEqual(db.broadcast_history_cursong_data('A', play_style.sp, difficulty.another),
                                 {'counter_play_count': 2})
            db.broadcast_history_cursong_data('A', play_style.sp, None)
            self.assertEqual(make.call_count, 1)
            self.assertEqual(db.ws_server.update_history_cursong_data.call_count, 1)
            db.broadcast_history_cursong_data('A', play_style.sp, difficulty.another, False)
            self.assertEqual(make.call_count, 2)

    def test_incremental_play_keeps_level_stats_and_unrelated_edits(self):
        db = self.database
        score = self._score("A", 1000, 5, 100)
        db.persist_one(score)
        score.bp = 3  # Uncommitted editor change.
        play = self._score("A", 1000, 5, 110)
        play.detect_mode = detect_mode.play
        with patch.object(db, "get_all_best_results", return_value={}) as bests:
            db._level_stats()
            db.persist_one(play)
            db._level_stats()
            bests.assert_called_once()
        self.assertEqual(score.bp, 3)
        self.assertEqual(db.database.get_all_results()[0]["bp"], 5)
        db.save()
        db.load()
        self.assertEqual(db.results[0].bp, 3)
        self.assertEqual([r.timestamp for r in db.results], [100, 110])

    def test_detached_bpim2_update(self):
        db = self.database
        db.persist_one(self._score('A', 123, 3, 100))
        row = db.search(title='A', style=play_style.sp, difficulty=difficulty.another)[0].result
        self.assertIsNot(row, db.results[0])
        detail = SimpleNamespace(value=12.5, arena_averages=[dict(rank='A1', avg_ex_score=1800)])
        self.assertFalse(db.update_bpim2(object(), row, detail))
        self.assertTrue(db.update_bpim2(db.database, row, detail))
        db.load()
        self.assertEqual(db.results[0].bpim2, 12.5)
        self.assertEqual(db.results[0].bpim2_arena_averages[0].avg_ex_score, 1800)

    def test_retry_after_insert_failure(self):
        db = self.database
        row = self._score('A', 123, 3, 100)
        insert = db.database.insert_result

        def fail_after_insert(values):
            insert(values)
            raise OSError("full")

        with patch.object(db.database, 'insert_result', side_effect=fail_after_insert):
            with self.assertRaises(OSError):
                db.persist_one(row)
        self.assertFalse(db.results)
        self.assertIsNone(getattr(row, 'id', None))
        self.assertEqual(db.persist_one(row), 'saved')
        db.load()
        self.assertEqual(db.persist_one(row), 'duplicate')
        self.assertEqual(len(db.results), 1)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.database = ResultDatabase(
            storage_path=self.root / "daken_counter.db",
            legacy_pickle_path=self.root / "missing.infdc",
        )
        self.addCleanup(self.database.shutdown_servers)

    @staticmethod
    def _option():
        option = PlayOption(None)
        option.valid = True
        return option

    def _score(self, title, score, bp, timestamp):
        return OneResult(
            title=title,
            play_style=play_style.sp,
            difficulty=difficulty.another,
            lamp=clear_lamp.hard,
            timestamp=timestamp,
            playspeed=None,
            option=self._option(),
            detect_mode=detect_mode.result,
            score=score,
            bp=bp,
            notes=1000,
            dead=False,
            registered_at=timestamp,
        )

    def test_chart_logs_and_bests_are_queried_from_sqlite(self):
        first = self._score("TEST ☆ SONG", 1800, 30, 100)
        second = self._score("TEST ☆ SONG", 1900, 20, 200)
        self.database.results = [first, second]
        self.database.save()

        # メモリ側を空にしても、参照結果は保存済みSQLiteから取得する。
        self.database.results = []
        with patch.object(
            self.database.database,
            "query_results",
            wraps=self.database.database.query_results,
        ) as query:
            logs = self.database.search(
                title="TEST SONG",
                style=play_style.sp,
                difficulty=difficulty.another,
            )
            best = self.database.get_best(
                title="TEST SONG",
                style=play_style.sp,
                difficulty=difficulty.another,
            )
            all_bests = self.database.get_all_best_results()

        self.assertGreaterEqual(query.call_count, 3)
        self.assertEqual([detail.result.score for detail in logs], [1800, 1900])
        self.assertEqual(best, [1900, 20, clear_lamp.hard])
        only_best = next(iter(all_bests.values()))
        self.assertEqual(only_best.best_score, 1900)
        self.assertEqual(only_best.min_bp, 20)

    def test_best_last_played_uses_newer_official_csv_date(self):
        played_at = int(datetime.datetime(2026, 11, 28, 12, 0).timestamp())
        imported_at = int(datetime.datetime(2026, 11, 29, 12, 0).timestamp())
        played = self._score("TEST SONG", 1900, 20, played_at)
        official = OneResult(
            title="TEST SONG",
            play_style=play_style.sp,
            difficulty=difficulty.another,
            lamp=clear_lamp.hard,
            timestamp=0,
            playspeed=None,
            option=self._option(),
            detect_mode=detect_mode.select,
            score=1900,
            bp=20,
            notes=1000,
            dead=False,
            registered_at=imported_at,
        )
        self.database.results = [played, official]
        self.database.save()

        best = next(iter(self.database.get_all_best_results().values()))

        self.assertEqual(best.last_result.detect_mode, detect_mode.select)
        self.assertEqual(best.last_result.registered_at, imported_at)
        self.assertEqual(best.last_play_date, "2026-11-29 12:00")

    def test_period_statistics_are_queried_from_sqlite(self):
        played_at = int(datetime.datetime(2024, 1, 15, 12, 0).timestamp())
        play = OneResult(
            title="TEST SONG",
            play_style=play_style.sp,
            difficulty=difficulty.another,
            lamp=None,
            timestamp=played_at,
            playspeed=None,
            option=self._option(),
            detect_mode=detect_mode.play,
            judge=Judge(500, 300, 100, 20, 10, 25),
            notes=920,
            registered_at=played_at,
        )
        self.database.results = [play]
        self.database.save()
        self.database.results = []

        target = datetime.datetime(2024, 1, 20)
        self.assertEqual(self.database.get_monthly_notes(target), 920)
        self.assertEqual(self.database.get_yearly_notes(target), 920)
        graph = self.database.get_graph_data(
            int(datetime.datetime(2024, 1, 15).timestamp()),
            int(datetime.datetime(2024, 1, 16).timestamp()),
        )
        self.assertEqual(graph["playcount"], 1)
        self.assertEqual(graph["today_notes"], 920)

    def test_history_display_does_not_refetch_bpim2_synchronously(self):
        result = self._score("TEST SONG", 1900, 20, 200)
        result.bpim2 = 12.34
        result.bpim2_arena_averages = []
        self.database.results = [result]
        self.database.save()

        with patch.object(
            DetailedResult,
            "get_bpim2_bpi_detail",
            side_effect=AssertionError("synchronous BPIM2 fetch"),
        ):
            data = self.database.get_history_cursong_data(
                title="TEST SONG",
                style=play_style.sp,
                difficulty=difficulty.another,
            )

        self.assertEqual(data["best_bpi"], "12.34")
        self.assertNotIn("bpi_near_averages", data)

    def test_selection_uses_one_chart_query_and_the_latest_play_not_registration(self):
        played_at = int(datetime.datetime(2026, 11, 28, 12, 34).timestamp())
        played = self._score("TEST SONG", 1900, 20, played_at)
        previous = self._score("TEST SONG", 1850, 22, played_at - 60)
        other = self._score("TEST SONG", 1950, 10, played_at + 60)
        other.difficulty = difficulty.hyper
        registered = self._score("TEST SONG", 1950, 10, 0)
        registered.detect_mode = detect_mode.select
        registered.registered_at = played_at + 120
        attempt = self._score("TEST SONG", 0, 0, played_at + 180)
        attempt.detect_mode = detect_mode.play
        self.database.results = [played, previous, other, registered, attempt]
        self.database.save()

        server = Mock()
        with patch.object(self.database, "ws_server", server), patch.object(
            self.database.database, "query_results", wraps=self.database.database.query_results
        ) as query:
            history = self.database.broadcast_history_cursong_data(
                "TEST SONG", play_style.sp, difficulty.another
            )
        query.assert_called_once()
        server.update_history_cursong_data.assert_called_once_with(history, generation=server.generation)
        self.assertEqual(history["counter_play_count"], 2)
        self.assertIsNone(history["official_play_count"])
        self.assertEqual(history["last_played_at"], "2026/11/28 12:34")

        registered.official_play_count = 37
        self.database.save()
        history = self.database.broadcast_history_cursong_data(
            "TEST SONG", play_style.sp, difficulty.another
        )
        self.assertEqual(history["counter_play_count"], 2)
        self.assertEqual(history["official_play_count"], 37)
        self.assertEqual(history["last_played_at"], "2026/11/28 12:36")

    def test_selection_without_history_and_legacy_log_setting(self):
        def history():
            return self.database.broadcast_history_cursong_data(
                "TEST SONG", play_style.sp, difficulty.another
            )

        empty = history()
        self.assertEqual(empty["counter_play_count"], 0)
        self.assertEqual(empty["last_played_at"], "")
        played_at = int(datetime.datetime(2024, 1, 2, 3, 4).timestamp())
        legacy = self._score("TEST SONG", 1700, 40, played_at)
        legacy.detect_mode = detect_mode.select
        self.database.results = [legacy]
        self.database.save()
        excluded = history()
        self.assertEqual(excluded["counter_play_count"], 0)
        self.assertEqual(excluded["last_played_at"], "")
        self.database.config = SimpleNamespace(include_legacy_v2_logs=True)
        included = history()
        self.assertEqual(included["counter_play_count"], 1)
        self.assertEqual(included["last_played_at"], "2024/01/02 03:04")


if __name__ == "__main__":
    unittest.main()
