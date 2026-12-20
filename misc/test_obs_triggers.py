"""Run the actual trigger method with an OBS client double and temporary data."""

import ast
import builtins
import datetime
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import traceback
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from src import performance as perf


TIMINGS = (
    "app_start", "app_end", "select_start", "select_end",
    "play_start", "play_end", "result_start", "result_end",
)


class FixedDateTime(datetime.datetime):
    @classmethod
    def now(cls):
        return cls(2026, 12, 20, 10, 34)


def load_trigger():
    path = Path(__file__).resolve().parents[1] / "notes_counter.pyw"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    node = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "execute_obs_triggers"
    )
    scope = {
        "perf": perf, "datetime": SimpleNamespace(datetime=FixedDateTime),
        "os": os, "Path": Path, "traceback": traceback,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), scope)
    return scope["execute_obs_triggers"]


def rule(timing, action, scene="Game", source="Capture.png"):
    return {"timing": timing, "action": action, "scene": scene, "source": source}


class OBSTriggerTests(unittest.TestCase):
    def setUp(self):
        self.run_trigger = load_trigger()
        directory = self.enterContext(TemporaryDirectory())
        self.output_dir = Path(directory).resolve()
        self.obs = Mock(is_connected=True)
        self.obs.search_itemid.return_value = ("Group", 42)
        self.window = SimpleNamespace(
            obs_manager=self.obs,
            config=SimpleNamespace(obs_control_settings=[], effective_image_save_path=directory),
        )
        real_import = builtins.__import__

        def no_legacy_import(name, *args, **kwargs):
            if name == "src.obs_control":
                raise AssertionError("trigger must not use the removed Tkinter module")
            return real_import(name, *args, **kwargs)

        self.enterContext(patch("builtins.__import__", side_effect=no_legacy_import))

    def test_real_triggers_preserve_order_duplicates_and_group_source(self):
        rows = []
        for trigger in TIMINGS:
            rows.extend([
                rule(trigger, "switch_scene", trigger),
                rule(trigger, "show_source"),
                rule(trigger, "hide_source"),
                rule(trigger, "autosave_source"),
                rule(trigger, "switch_scene", trigger),
            ])
        self.window.config.obs_control_settings = rows

        for trigger in TIMINGS:
            with self.subTest(trigger=trigger):
                self.obs.reset_mock()
                with redirect_stdout(StringIO()) as output:
                    self.run_trigger(self.window, trigger)
                self.assertEqual(self.obs.mock_calls, [
                    call.change_scene(trigger),
                    call.search_itemid("Game", "Capture.png"), call.enable_source("Group", 42),
                    call.search_itemid("Game", "Capture.png"), call.disable_source("Group", 42),
                    call.search_itemid("Game", "Capture.png"),
                    call.save_screenshot_dst(
                        "Capture.png",
                        str(self.output_dir / "Capture_20261220_1034.png"),
                        disable_wh=True,
                    ),
                    call.change_scene(trigger),
                ])
                self.assertEqual(output.getvalue().splitlines(), [
                    f"シーンを切り替え: {trigger}",
                    "ソースを表示: Game/Capture.png (id:42)",
                    "ソースを非表示: Game/Capture.png (id:42)",
                    f"シーンを切り替え: {trigger}",
                ])

    def test_missing_rule_disconnected_or_unavailable_source_makes_no_mutation(self):
        with redirect_stdout(StringIO()) as output:
            self.run_trigger(self.window, "app_start")
            self.window.config.obs_control_settings = [rule("app_end", "switch_scene")]
            self.run_trigger(self.window, "app_start")
            self.obs.is_connected = False
            self.run_trigger(self.window, "app_end")
            self.assertEqual(self.obs.mock_calls, [])

            self.obs.is_connected = True
            self.obs.search_itemid.return_value = ("Game", None)
            self.window.config.obs_control_settings = [
                rule("app_end", "switch_scene", ""), rule("app_end", "hide_source", source=""),
                rule("app_end", "show_source"), rule("app_end", "autosave_source"),
            ]
            self.run_trigger(self.window, "app_end")
        self.assertEqual(self.obs.mock_calls, [call.search_itemid("Game", "Capture.png")] * 2)
        self.assertEqual(output.getvalue(), "")

    def test_error_does_not_stop_followup_and_selection_is_snapshotted(self):
        trigger = "result_start"
        rules = [rule(trigger, "switch_scene", "First"), rule(trigger, "switch_scene", "Next")]
        self.window.config.obs_control_settings = rules

        def change_scene(scene):
            if scene == "First":
                rules[:] = [rule(trigger, "switch_scene", "Later")]
                raise RuntimeError("OBS test failure")

        self.obs.change_scene.side_effect = change_scene
        with redirect_stdout(StringIO()) as output:
            self.run_trigger(self.window, trigger)
            self.run_trigger(self.window, trigger)
        self.assertEqual(self.obs.mock_calls, [
            call.change_scene("First"), call.change_scene("Next"), call.change_scene("Later"),
        ])
        self.assertIn("OBS test failure", output.getvalue())
        self.assertTrue(output.getvalue().endswith("シーンを切り替え: Next\nシーンを切り替え: Later\n"))


if __name__ == "__main__":
    unittest.main()
