"""Run the real account switch against temporary SQLite databases and live snapshots."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import websockets

from misc.test_recognition_loop import window_method
from src.classes import detect_mode
from src.result_database import ResultDatabase
from src.songinfo import SongDatabase
from .candidate_ws import HISTORY, IMAGE, emit, expect, packet
from .compat import collect


async def switch(pub, url):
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
