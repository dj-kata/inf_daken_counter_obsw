"""Run the real account switch against temporary SQLite databases and live snapshots."""

import asyncio
from contextlib import AsyncExitStack
import json
import logging
from types import MethodType, SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import websockets

from misc.test_recognition_loop import window_method
from src.classes import detect_mode
from src.result_database import ResultDatabase
from src.songinfo import SongDatabase
from src.websocket_server import DataWebSocketServer
from .candidate_ws import HISTORY, IMAGE, emit, expect, packet
from .compat import collect


async def switch(pub, url):
    if hasattr(DataWebSocketServer, "begin_account_switch"):
        await current_switch(None, None)
        await current_switch(pub, url)
        return

    # PR #71 alone and revisions before the async account-switch protocol.
    method = window_method("switch_account")
    method.__globals__.update(RivalImage=Mock(), logger=Mock())
    with TemporaryDirectory() as folder, patch.object(SongDatabase, "load"), patch.object(SongDatabase, "save"):
        root = Path(folder)
        db = ResultDatabase(storage_path=root / "old.sqlite", legacy_pickle_path=root / "old.log")
        try:
            w = Mock(result_database=db, current_mode=detect_mode.select, score_viewer=None,
                     _pending_saves=[], _official_csv_worker=None)
            w.config.accounts = [{"id": 2, "name": "new"}]
            w.config.selected_account_id = 1
            w.config.account_database_path.return_value = root / "new.sqlite"
            w.config.account_playlog_path.return_value = root / "new.log"
            w.config.select_account.return_value = True
            for name in ("graph", "today_updates", "today_stats"):
                setattr(db, f"broadcast_{name}_data", Mock())
            db.ws_server = Mock()
            db.ws_server.update_history_cursong_data.side_effect = lambda data: emit(pub, HISTORY, data)
            db.ws_server.update_rival_images.side_effect = lambda data: emit(pub, IMAGE, data)
            w._broadcast_rival_images = [(0, 0, b"old")]
            db.broadcast_rival_images(w._broadcast_rival_images)
            db.ws_server.update_history_cursong_data({"title": "old"})
            url += "?topics=rival_images,history_cursong"
            async with websockets.connect(url, proxy=None) as ws:
                await expect(ws, [packet(IMAGE, {"items": [{"x": 0, "y": 0, "png": "b2xk"}]}),
                                  packet(HISTORY, {"title": "old"})])
                method(w, 2)
                assert db.storage_path == root / "new.sqlite"
                w.config.select_account.assert_called_once_with(2)
                changes = await collect(ws)
                await ws.send(json.dumps({"type": "request_snapshot"}))
                replay = await collect(ws)
            async with websockets.connect(url, proxy=None) as ws:
                reconnect = await collect(ws)
            for label, batch in (("live", changes), ("replay", replay), ("reconnect", reconnect)):
                print(label, batch)
            for batch in changes, replay, reconnect:
                assert packet(HISTORY, {}) in batch, "missing history clear"
                assert all(m["data"] == {} for m in batch if m["type"] == HISTORY)
            for batch in changes, replay, reconnect:
                assert packet(IMAGE, {"items": []}) in batch, "missing rival image clear"
                assert all(not m["data"]["items"] for m in batch if m["type"] == IMAGE)
        finally:
            db.ws_server = None
            db.shutdown_servers()


QUERY = "?topics=rival_images,history_cursong"
EMPTY = {"rival_images": {"items": []}, "history_cursong": {}}


async def expect_states(ws, desired):
    received = {}
    for _ in desired:
        msg = json.loads(await asyncio.wait_for(ws.recv(), 2))
        assert msg["type"] not in received, msg
        received[msg["type"]] = msg["data"]
    assert received == desired, (received, desired)


async def replay(ws, expected):
    await ws.send(json.dumps({"type": "request_snapshot"}))
    await expect_states(ws, expected)


async def current_switch(pub, candidate_url):
    """Check the app on its own and, separately, via the candidate relay.

    The relay only passes through events emitted by the app. It must not
    fabricate a clear or fill an initial value. During the switch we test
    the app socket directly. This is not a production core cutover.
    """
    loop = asyncio.get_running_loop()
    server = DataWebSocketServer(0)
    server.loop = loop
    timer = SimpleNamespace(singleShot=lambda ms, f: loop.call_later(ms / 1000, f))
    with (
        TemporaryDirectory() as dirname,
        patch.object(SongDatabase, "load"),
        patch.object(SongDatabase, "save"),
    ):
        root = Path(dirname)
        db = ResultDatabase(
            storage_path=root / "old.sqlite", legacy_pickle_path=root / "absent"
        )
        db.ws_server = server
        w = Mock(
            result_database=db,
            current_mode=detect_mode.select,
            score_viewer=None,
            _active_imports=set(),
            _closing=False,
            _switching_account=False,
            _pending_saves={},
            _official_csv_worker=None,
            _bpim2_requests={},
            _bpim2_retries={},
            start_time_with_offset=0,
        )
        w.rival_manager.shutdown.return_value = False
        w.config.selected_account_id = 1
        w.config.accounts = [{"id": 2, "name": "next"}]
        w.config.account_database_path.return_value = root / "new.sqlite"
        w.config.account_playlog_path.return_value = root / "absent2"

        def select(i):
            w.config.selected_account_id = i
            return True

        w.config.select_account.side_effect = select
        for name in (
            "get_graph_data",
            "get_today_updates_data",
            "get_today_stats_data",
        ):
            setattr(db, name, Mock(return_value={"account": "new"}))
        for name in (
            "switch_account",
            "_continue_account_switch",
            "_finish_account_switch",
        ):
            fn = window_method(name)
            fn.__globals__.update(
                RivalImage=Mock(), logger=logging.getLogger("switch"), QTimer=timer
            )
            setattr(w, name, MethodType(fn, w))
        try:
            async with AsyncExitStack() as stack:
                listener = await stack.enter_async_context(
                    websockets.serve(server.handler, "127.0.0.1", 0)
                )
                native = f"ws://127.0.0.1:{listener.sockets[0].getsockname()[1]}/"
                url = native
                if pub is not None:
                    url = candidate_url

                    class Relay:
                        request = SimpleNamespace(path="/" + QUERY)

                        async def send(self, raw):
                            msg = json.loads(raw)
                            assert emit(pub, msg["type"], msg["data"])

                    mirror = Relay()
                    await server.register_client(mirror)
                    stack.push_async_callback(server.unregister_client, mirror)

                def connect(address):
                    return websockets.connect(
                        address + QUERY, proxy=None, open_timeout=2
                    )

                before = {
                    "rival_images": {"items": [{"x": 0, "y": 0, "png": "b2xk"}]},
                    "history_cursong": {"title": "old"},
                }
                generation = server.generation
                w._broadcast_rival_images = [(0, 0, b"old")]
                db.broadcast_rival_images(w._broadcast_rival_images)
                server.update_history_cursong_data(before["history_cursong"])
                ws = await stack.enter_async_context(connect(url))
                await expect_states(ws, before)
                w.switch_account(2)
                assert w._switching_account
                during = await stack.enter_async_context(connect(native))
                await during.send('{"type":"request_snapshot"}')
                try:
                    stale = await asyncio.wait_for(during.recv(), 0.1)
                except TimeoutError:
                    pass
                else:
                    raise AssertionError(("stale while switching", stale))
                w.rival_manager.shutdown.return_value = True
                async with asyncio.timeout(3):
                    while w._switching_account:
                        await asyncio.sleep(0.005)
                assert (
                    w.config.selected_account_id == 2
                    and db.storage_path == root / "new.sqlite"
                )
                assert not w._broadcast_rival_images and server.generation != generation
                await expect_states(ws, EMPTY)
                await expect_states(during, EMPTY)
                server.update_rival_images(
                    before["rival_images"], generation=generation
                )
                server.update_history_cursong_data(
                    before["history_cursong"], generation=generation
                )
                await asyncio.sleep(0.03)
                await replay(ws, EMPTY)
                async with connect(url) as late:
                    await expect_states(late, EMPTY)
                    new = {
                        "rival_images": {"items": [{"x": 0, "y": 0, "png": "bmV3"}]},
                        "history_cursong": {"title": "new"},
                    }
                    db.broadcast_rival_images([(0, 0, b"new")])
                    server.update_history_cursong_data(new["history_cursong"])
                    await expect_states(late, new)
                    await expect_states(ws, new)
                w.main_timer.start.assert_called_once()
            assert not server.clients and not server._writers
            print(
                "PASS",
                "app with post-switch relay to candidate" if pub is not None else "app",
                "live, during (app), replay, reconnect, stale rejection, new delivery",
            )
        finally:
            db.ws_server = None
            db.shutdown_servers()
