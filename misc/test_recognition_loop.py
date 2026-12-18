"""Exercise MainWindow methods without importing Windows capture and Qt."""
import ast
import datetime
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.classes import detect_mode


def window_method(name):
    tree = ast.parse(Path("notes_counter.pyw").read_text(encoding="utf-8-sig"))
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
