"""Run the actual MainWindow hook bodies with synthetic recognition and storage."""
import ast
import asyncio
from collections import deque
from tempfile import TemporaryDirectory
import datetime
import logging
import time
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from src import performance as perf
from src.classes import Judge, clear_lamp, detect_mode, play_mode
from src.config import Config
from src.developer_api_transport import DeveloperApiServer
from misc.test_developer_api_transport import receive
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed
from src.developer_api_state import (
    CAPTURE_CONTINUITY_SECONDS, FRAME_TIMEOUT, DeveloperApiState, RESULT_RESUME_SECONDS, capture_continues,
)
from misc.test_developer_api_state import chart, Sink

ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger(__name__)


def window_methods(source):
    tree = ast.parse(source)
    window = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
    names = {"main_loop", "on_mode_changed", "process_play_mode", "process_result_mode", "_persist_record",
             "switch_account", "_continue_account_switch", "_finish_account_switch", "_configure_developer_api"}
    scope = globals().copy()
    module = ast.Module([n for n in window.body if isinstance(n, ast.FunctionDef) and n.name in names], [])
    exec(compile(module, "notes_counter.pyw", "exec"), scope)
    return {node.name: scope[node.name] for node in module.body}


class HookTests(unittest.TestCase):
    def test_play_samples_and_lost_capture_do_not_change_recognition_calls(self):
        methods = window_methods((ROOT / "notes_counter.pyw").read_text(encoding="utf-8-sig"))
        for layout in (play_mode.sp_1p_l, play_mode.sp_1p_l_new, play_mode.dp_r, play_mode.dp_r_new):
            with self.subTest(layout=layout.name):
                sink = Sink()
                api = DeveloperApiState(sink)
                window = Mock(_recognizing=False, _previous_tick=0, current_mode=detect_mode.play,
                              _play_sequence=1, last_play_mode=layout)
                window._developer_api_state = api
                window.result_database.ws_server = None
                window.obs_manager.is_spout_capture.return_value = False
                window.obs_manager.is_capture_ready.side_effect = (True, True, False, True)
                window.detect_current_mode.return_value = detect_mode.play
                window.screen_reader.get_judge_from_play_screen.side_effect = (Judge(4), None, Judge(4))
                window.process_play_mode.side_effect = lambda: methods["process_play_mode"](window)
                for _ in range(4):
                    methods["main_loop"](window)
                self.assertEqual(window.obs_manager.screenshot.call_count, 3)
                self.assertEqual(window.screen_reader.get_judge_from_play_screen.call_count, 3)
                self.assertEqual(window.current_judge.pg, 4)
                states = [event["data"] for name, event, _ in sink.messages if name == "play"]
                self.assertEqual([s["valid"] for s in states], [False, True, False, True])
                self.assertEqual(states[-1]["layout"], layout.name)

    def test_saved_dbx_and_retried_result_use_the_original_id_exactly_once(self):
        methods = window_methods((ROOT / "notes_counter.pyw").read_text(encoding="utf-8-sig"))
        sink = Sink()
        api = DeveloperApiState(sink)
        api.transition("play", "dp_l_new", 3)
        api.transition("result", None, 3)
        play_id = sink.last("result")["play_id"]
        row = chart(style="dp")
        row.chart_id, row.timestamp = "fixture", 1
        row.judge, row.lamp = Judge(5), clear_lamp.assist
        row.option.valid, row.option.battle = True, True
        detail = NS(result=row, songinfo=None, level=12)
        window = Mock(_pending_saves={}, _result_screen_handled=False, result_pre=None,
                      current_mode=detect_mode.result, result_timestamp=1, score_viewer=None)
        window._developer_api_state = api
        window.screen_reader.read_result_screen.return_value = detail
        window.result_database.persist_one.side_effect = (OSError("temporary"), "saved", "duplicate")
        window._persist_record.side_effect = lambda *args: methods["_persist_record"](
            window, *args, attempt=2)
        methods["process_result_mode"](window)
        self.assertEqual(window.result_database.persist_one.call_count, 0)
        methods["process_result_mode"](window)
        self.assertEqual(sink.last("result")["data"]["status"], "pending")
        pending_key = next(iter(window._pending_saves))
        api.transition("init", None, 3)
        api.transition("play", "dp_l_new", 4)
        window.current_mode = detect_mode.play
        methods["_persist_record"](window, row, detail, key=pending_key)
        methods["_persist_record"](window, row, detail, key=pending_key)
        confirmed = [x for t, x, o in sink.messages if t == "result" and x["data"]["status"] == "confirmed"]
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(confirmed[0]["play_id"], play_id)
        self.assertEqual(confirmed[0]["data"]["lamp"], "fc")
        self.assertEqual(confirmed[0]["data"]["ex_score"], 10)


class AccountHookTests(unittest.IsolatedAsyncioTestCase):
    async def test_switch_success_and_failed_storage_both_start_fresh_session(self):
        methods = window_methods((ROOT / "notes_counter.pyw").read_text(encoding="utf-8-sig"))
        for fail in (False, True):
            with self.subTest(fail=fail), TemporaryDirectory() as directory:
                config = Config(str(Path(directory) / "config.json"))
                config.accounts.append(dict(id="other", name="Private account name",
                                            image_save_path="private folder", color="#111111", rivals=[]))
                old_storage = object()
                window = Mock(config=config, current_mode=detect_mode.select, score_viewer=None,
                              _switching_account=False, _closing=False, _official_csv_worker=None,
                              _active_imports=0, _pending_saves={})
                window.result_database.ws_server = None
                window.result_database.database = old_storage
                window.rival_manager.shutdown.return_value = True
                window.ui.account.switched = "{name}"
                if fail:
                    window.result_database.switch_storage.side_effect = OSError("synthetic storage error")
                pending = deque()
                scope = methods["switch_account"].__globals__
                scope["QTimer"] = NS(singleShot=lambda _, callback: pending.append(callback))
                scope["RivalImage"] = NS(load_all=lambda _: [])
                for name in ("_continue_account_switch", "_finish_account_switch"):
                    setattr(window, name, methods[name].__get__(window))
                server = DeveloperApiServer(0)
                window._developer_api_server = server
                state = window._developer_api_state = DeveloperApiState(server)
                server.start(state.initial())
                try:
                    async with asyncio.timeout(4):
                        while not server.bound_port:
                            await asyncio.sleep(.01)
                        state.transition("select", None, 0)
                        state.select(chart("Private previous chart"))
                        url = f"ws://127.0.0.1:{server.bound_port}/api/v1?topics=select"
                        async with connect(url, proxy=None) as old:
                            self.assertEqual((await receive(old))["data"]["music"]["title"],
                                             "Private previous chart")
                            methods["switch_account"](window, "other")
                            with self.assertRaises(ConnectionClosed):
                                await receive(old)
                        while window._switching_account:
                            if pending:
                                pending.popleft()()
                            await asyncio.sleep(.01)
                        self.assertEqual(config.selected_account_id, "default" if fail else "other")
                        async with connect(url, proxy=None) as fresh:
                            snapshot = await receive(fresh)
                            self.assertIsNone(snapshot["data"]["music"])
                            self.assertNotEqual(snapshot["session_id"], state.session_id)
                            self.assertNotIn("Private", str(snapshot))
                finally:
                    self.assertTrue(await asyncio.to_thread(server.stop, 5))

    async def test_legacy_default_seven_topics_are_not_extended(self):
        from src.websocket_server import DataWebSocketServer, TOPICS
        from websockets.asyncio.server import serve
        legacy = DataWebSocketServer(0)
        legacy.loop = asyncio.get_running_loop()
        for topic in TOPICS:
            setattr(legacy, legacy._attribute(topic), {"phase": "waiting"} if topic == "random_lane" else {})
        async with serve(legacy.handler, "127.0.0.1", 0) as listener:
            port = listener.sockets[0].getsockname()[1]
            async with connect(f"ws://127.0.0.1:{port}/", proxy=None) as peer:
                self.assertEqual([(await receive(peer))["type"] for _ in TOPICS], list(TOPICS))
                with self.assertRaises(TimeoutError):
                    await asyncio.wait_for(peer.recv(), 0.05)
