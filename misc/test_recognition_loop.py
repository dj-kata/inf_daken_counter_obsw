"""Exercise MainWindow methods without importing Windows capture and Qt."""
import ast
import datetime
import unittest
import traceback
import time
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock

from src import performance as perf
from src.classes import detect_mode, play_style, difficulty
from src.developer_api_state import CAPTURE_CONTINUITY_SECONDS, FRAME_TIMEOUT, RESULT_RESUME_SECONDS, capture_continues


def window_method(name):
    tree = ast.parse((Path(__file__).resolve().parents[1] / "notes_counter.pyw").read_text(encoding="utf-8-sig"))
    node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    scope = globals().copy()
    exec(compile(ast.Module([node], type_ignores=[]), "notes_counter.pyw", "exec"), scope)
    return scope[name]


class RecognitionTests(unittest.TestCase):
    def test_play_exit(self):
        change = window_method("on_mode_changed")
        for mode, trigger in [(detect_mode.init, "play_end"), (detect_mode.result, "result_start"),
                              (detect_mode.select, None)]:
            for notes in (0, 100):
                window = Mock()
                window.current_judge.notes = notes
                change(window, detect_mode.play, mode)
                window.current_judge.reset.assert_called_once()
                window.random_lane_analysis.end_play.assert_called_once()
                window.otoge_input_viewer_client.finish_play.assert_called_once()
                self.assertEqual(window._persist_record.call_count, int(bool(notes)))
                if trigger:
                    window.execute_obs_triggers.assert_called_once_with(trigger)
                else:
                    window.execute_obs_triggers.assert_not_called()


    def test_every_timer_tick_runs_and_reentry_is_ignored(self):
        loop = window_method("main_loop")
        window = Mock(_recognizing=False, _previous_tick=0, current_mode=detect_mode.select)
        window.result_database.ws_server = None
        window.detect_current_mode.return_value = detect_mode.select
        window.obs_manager.screenshot.side_effect = lambda: loop(window)
        for _ in range(30):
            loop(window)
        self.assertEqual(window.obs_manager.screenshot.call_count, 30)
        self.assertEqual(window.process_select_mode.call_count, 30)

    def test_selection_rechecks_changed_bp_and_skips_incomplete_keys(self):
        process = window_method("process_select_mode")
        window = Mock(_last_import=None, _select_retry=None, _select_overlay_data={})
        window.config.enable_random_lane_analysis = False
        db = window.result_database
        db.revision = 1
        db.persist_one.return_value = "rejected"
        db.broadcast_history_cursong_data.return_value = {
            "counter_play_count": 8, "official_play_count": 10, "last_played_at": "yesterday"
        }
        read = window.screen_reader.read_music_select_screen
        def selection(bp=4, diff=difficulty.another):
            result = SimpleNamespace(title="A", play_style=play_style.sp, difficulty=diff, bp=bp)
            return SimpleNamespace(result=result, music_select_difficulty_confirmed=True, songinfo=Mock(level=10))
        for invalid in (None, SimpleNamespace(result=None), selection(diff=None)):
            read.return_value = invalid
            process(window)
        db.broadcast_history_cursong_data.assert_not_called()
        db.persist_one.assert_not_called()
        for _ in range(30):
            read.return_value = selection()
            process(window)
            self.assertEqual(window._select_overlay_data["counter_play_count"], 8)
        db.persist_one.assert_called_once()
        read.return_value = selection(bp=3)
        process(window)
        self.assertEqual(db.persist_one.call_count, 2)
