"""打鍵カウンタのWebSocketメッセージと最新状態を管理する。"""

import asyncio
from concurrent.futures import Future
import json
import xml.etree.ElementTree as ET

from stream_helper_core.websocket import WebSocketPeer, WebSocketServer

from src.logger import get_logger

logger = get_logger(__name__)

_TOPICS = (
    "random_lane", "graph", "option", "today_updates", "history_cursong", "today_stats",
)


class DataWebSocketServer:
    """各ブラウザソース向けの情報を、既存の非同期ループで配信する。"""

    def __init__(self, port: int = 8765):
        self.port = port
        self.loop = None
        self.random_lane_data = None
        self.graph_data = None
        self.option_data = None
        self.today_updates_data = None
        self.history_cursong_data = None
        self.today_stats_data = None
        # 従来どおりLANとローカルファイルのブラウザソースも受け付ける。
        self._transport = WebSocketServer(
            port, host="0.0.0.0", origins=None,
            on_connect=self.send_latest_data, on_message=self._on_message,
        )

    @property
    def bound_port(self):
        return self._transport.bound_port

    async def send_latest_data(self, peer: WebSocketPeer):
        """ブラウザに既存と同じ順序・形式で初期状態を渡す。"""
        for topic in _TOPICS:
            data = getattr(self, f"{topic}_data")
            if data or (topic == "random_lane" and data is not None):
                await peer.send_json({"type": topic, "data": data})

    async def _on_message(self, peer: WebSocketPeer, message: str | bytes):
        try:
            data = json.loads(message)
        except (ValueError, UnicodeError):
            return
        if isinstance(data, dict) and data.get("type") == "request_snapshot":
            await self.send_latest_data(peer)

    async def _broadcast(self, topic: str, data: dict):
        setattr(self, f"{topic}_data", data)
        await self._transport.broadcast_json({"type": topic, "data": data})

    async def broadcast_graph_data(self, data: dict):
        await self._broadcast("graph", data)

    async def broadcast_option_data(self, data: dict):
        await self._broadcast("option", data)

    async def broadcast_today_updates_data(self, data: dict):
        await self._broadcast("today_updates", data)

    async def broadcast_history_cursong_data(self, data: dict):
        await self._broadcast("history_cursong", data)

    async def broadcast_today_stats_data(self, data: dict):
        await self._broadcast("today_stats", data)

    async def broadcast_random_lane_data(self, data: dict):
        await self._broadcast("random_lane", data)

    def _submit(self, fn, *args):
        loop = self.loop
        if loop is None or loop.is_closed():
            return None
        coroutine = fn(*args)
        try:
            return asyncio.run_coroutine_threadsafe(coroutine, loop)
        except RuntimeError:
            coroutine.close()
            return None

    @staticmethod
    def _log_error(future: Future):
        if not future.cancelled() and (error := future.exception()) is not None:
            logger.error("WebSocket処理エラー: %s", error)

    async def _start(self):
        await self._transport.start()
        logger.info("WebSocketサーバー起動: 0.0.0.0:%s", self.bound_port)

    def start(self, loop=None):
        self.loop = loop if loop is not None else asyncio.get_event_loop()
        future = self._submit(self._start)
        if future is not None:
            future.add_done_callback(self._log_error)
        return future

    def stop(self):
        loop = self.loop
        future = self._submit(self._transport.stop)
        self.loop = None
        if future is None:
            return None
        future.add_done_callback(self._log_error)
        try:
            currently_running = asyncio.get_running_loop()
        except RuntimeError:
            currently_running = None
        if currently_running is not loop:
            try:
                future.result(timeout=5.0)
            except TimeoutError:
                logger.error("WebSocketサーバーの停止を待っています")
            except Exception:
                pass  # _log_error で記録済み。
        return future

    def _update(self, method, data: dict):
        future = self._submit(method, data)
        if future is not None:
            future.add_done_callback(self._log_error)

    def update_graph_data(self, data: dict):
        self._update(self.broadcast_graph_data, data)

    def update_option_data(self, data: dict):
        self._update(self.broadcast_option_data, data)

    def update_today_updates_data(self, data: dict):
        self._update(self.broadcast_today_updates_data, data)

    def update_history_cursong_data(self, data: dict):
        self._update(self.broadcast_history_cursong_data, data)

    def update_today_stats_data(self, data: dict):
        self._update(self.broadcast_today_stats_data, data)

    def update_random_lane_data(self, data: dict):
        self._update(self.broadcast_random_lane_data, data)


def xml_to_dict(element: ET.Element) -> dict:
    """XMLエレメントを辞書に変換"""
    result = {}
    
    # 子要素がない場合はテキストを返す
    if len(element) == 0:
        return element.text or ""
    
    # 子要素がある場合
    for child in element:
        child_data = xml_to_dict(child)
        
        # 同じタグ名の要素が複数ある場合はリストにする
        if child.tag in result:
            if not isinstance(result[child.tag], list):
                result[child.tag] = [result[child.tag]]
            result[child.tag].append(child_data)
        else:
            result[child.tag] = child_data
    
    return result
