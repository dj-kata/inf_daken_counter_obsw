import asyncio
import json
import threading
import xml.etree.ElementTree as ET
from collections import OrderedDict
from urllib.parse import parse_qs, urlsplit

import websockets

from src.logger import get_logger
from src import performance as perf

logger = get_logger(__name__)

TOPICS = ("random_lane", "rival_images", "graph", "option", "today_updates",
          "history_cursong", "today_stats")


def subscriptions(path):
    values = parse_qs(urlsplit(path).query, keep_blank_values=True).get("topics")
    if values is None:
        return TOPICS
    selected = values[0].split(",")
    if len(values) != 1 or not set(selected).issubset(TOPICS):
        raise ValueError("invalid topics")
    return tuple(t for t in TOPICS if t in selected)


class Pending:
    """Keep FIFO topic order. Lane transitions need distinct slots."""
    def __init__(self):
        self.items = OrderedDict()
        self.lane_seq = 0
        self.phase = None

    def put(self, topic, data, message=None):
        key = topic
        if topic == "random_lane":
            phase = data.get("phase")
            if phase != self.phase or phase not in ("recording", "analyzing", "partial"):
                self.lane_seq += 1
            self.phase = phase
            key = self.lane_seq
            if sum(isinstance(k, int) for k in self.items) >= 16 and key not in self.items:
                return False
        if key in self.items and perf.enabled:
            perf.count("ws.coalesced." + topic)
        self.items[key] = (topic, data, message)
        return True


class DataWebSocketServer:
    def __init__(self, port=8765):
        self.port = port
        self.clients = set()
        self.server = self.loop = None
        self._lock = threading.Lock()
        self._incoming = Pending()
        self._writers = {}
        self._queues = {}
        self._topics = {}
        self._encoded = {}
        self._stopping = False
        self.generation = 0
        self._switching = False
        self._startup = self._shutdown = None
        self.start_error = None
        for topic in TOPICS:
            setattr(self, self._attribute(topic), None)

    @staticmethod
    def _attribute(topic):
        return topic if topic == "rival_images" else topic + "_data"

    def begin_account_switch(self):
        """Freeze producers immediately. The returned future fences in-flight sends."""
        with self._lock:
            if self._switching or self._stopping:
                raise RuntimeError("WebSocketの切替または終了処理中です")
            self._switching = True
            self.generation += 1
            self._incoming = Pending()
        return asyncio.run_coroutine_threadsafe(self._quiesce(), self.loop)

    async def _quiesce(self):
        self._encoded.clear()
        for topic in TOPICS:
            setattr(self, self._attribute(topic), None)
        for queue in self._queues.values():
            queue.items.clear()
        writers = tuple(self._writers.values())
        for writer in writers:
            writer.cancel()
        await asyncio.gather(*writers, return_exceptions=True)
        # Tasks cancelled before their first turn never enter _write's finally.
        self._queues.clear()
        self._writers.clear()

    def finish_account_switch(self, initial=None):
        return asyncio.run_coroutine_threadsafe(self._resume(initial or {}), self.loop)

    async def _resume(self, initial):
        states = {
            "random_lane": {"phase": "waiting"}, "rival_images": {"items": []},
            "option": {"option": "", "gauge": "", "play_style": ""},
            "history_cursong": {}, "today_updates": {"items": []},
            "today_stats": {}, "graph": {},
        }
        states.update(initial)
        with self._lock:
            if self._stopping or not self._switching:
                return
            for topic in TOPICS:
                setattr(self, self._attribute(topic), states[topic])
            self.generation += 1
            self._switching = False
        # No await between installing the new state and queuing subscriptions.
        for client in tuple(self.clients):
            self._queue_snapshot(client)

    def _publish(self, topic, data, generation=None):
        # Producers hand over completed snapshots and never mutate them.
        with self._lock:
            if self._stopping or self._switching or self.loop is None:
                return
            if generation is not None and generation != self.generation:
                return
            schedule = not self._incoming.items
            overflow = not self._incoming.put(topic, data)
            if overflow:
                items = self._incoming.items
                for key in list(items):
                    if isinstance(key, int):
                        del items[key]
                self._incoming.put(topic, data)
            if schedule:
                self.loop.call_soon_threadsafe(self._drain)
        if overflow:
            logger.warning("RANDOM配置の配信待ち上限を超過。最新状態に同期します")

    def _drain(self):
        with self._lock:
            batch, self._incoming = self._incoming, Pending()
        for topic, data, _ in batch.items.values():
            self._deliver(topic, data)

    def _deliver(self, topic, data):
        if self._stopping or self._switching:
            return
        if perf.enabled:
            perf.count("ws.generated." + topic)
        setattr(self, self._attribute(topic), data)
        self._encoded.pop(topic, None)
        for client in tuple(self.clients):
            if topic in self._topics.get(client, TOPICS):
                self._enqueue(client, topic, data)

    def _enqueue(self, client, topic, data):
        if topic not in self._encoded:
            try:
                self._encoded[topic] = json.dumps({"type": topic, "data": data})
                if perf.enabled:
                    perf.count("ws.json_bytes." + topic, len(self._encoded[topic]))
            except (TypeError, ValueError):
                logger.exception("WebSocket JSON変換失敗: %s", topic)
                return
        if client not in self._queues:
            self._queues[client] = Pending()
        queue = self._queues[client]
        if not queue.put(topic, data, self._encoded[topic]):
            self.clients.discard(client)
            queue.items.clear()
            perf.count("ws.overflow")
            logger.warning("RANDOM配置の送信待ち上限を超過。接続を終了します")
            # The sole writer closes after its current bounded send.
        if client not in self._writers:
            self._writers[client] = asyncio.create_task(self._write(client, queue))

    async def _write(self, client, queue):
        try:
            while queue.items and not self._switching:
                topic, _, message = queue.items.popitem(last=False)[1]
                began = perf.start()
                async with asyncio.timeout(2):
                    await client.send(message)
                perf.finish("ws.send." + topic, began)
            if client not in self.clients:
                await client.close(code=1013)
        except Exception:
            perf.count("ws.send_failed")
            logger.warning("WebSocket送信失敗: %s", topic, exc_info=True)
            self.clients.discard(client)
            if isinstance(client, websockets.ServerConnection):
                await client.close(code=1013)
        finally:
            self._writers.pop(client, None)
            self._queues.pop(client, None)

    async def register_client(self, websocket):
        path = getattr(getattr(websocket, "request", None), "path", "/")
        self._topics[websocket] = subscriptions(path if isinstance(path, str) else "/")
        self.clients.add(websocket)
        await self.send_latest_data(websocket)

    async def send_latest_data(self, websocket):
        self._queue_snapshot(websocket)
        await asyncio.sleep(0)

    def _queue_snapshot(self, websocket):
        if self._switching or self._stopping or websocket not in self.clients:
            return
        for topic in self._topics.get(websocket, TOPICS):
            data = getattr(self, self._attribute(topic))
            if data is not None:
                self._enqueue(websocket, topic, data)

    async def unregister_client(self, websocket):
        self.clients.discard(websocket)
        self._topics.pop(websocket, None)
        writer = self._writers.get(websocket)
        if writer:
            writer.cancel()
            await asyncio.gather(writer, return_exceptions=True)
            self._writers.pop(websocket, None)
        self._queues.pop(websocket, None)

    async def handler(self, websocket):
        try:
            await self.register_client(websocket)
            async for message in websocket:
                try:
                    data = json.loads(message)
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("type") == "request_snapshot":
                    await self.send_latest_data(websocket)
        except ValueError:
            await websocket.close(code=1008, reason="invalid topics")
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            await self.unregister_client(websocket)

    async def _start(self):
        try:
            self.server = await websockets.serve(self.handler, "0.0.0.0", self.port, close_timeout=1)
            logger.info("WebSocketサーバー起動: ポート %s", self.port)
        except Exception:
            self.start_error = f"WebSocketポート {self.port} を開けません。設定を確認して再起動してください"
            logger.exception(self.start_error)

    def start(self, loop=None):
        self.loop = loop or asyncio.get_event_loop()
        self._startup = asyncio.run_coroutine_threadsafe(self._start(), self.loop)
        return self._startup

    async def _stop(self):
        if self._startup:
            await asyncio.wrap_future(self._startup)
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        for client in tuple(self._writers):
            await self.unregister_client(client)

    def stop(self):
        with self._lock:
            if not self._stopping and self.loop:
                self._stopping = True
                self._incoming = Pending()
                self._shutdown = asyncio.run_coroutine_threadsafe(self._stop(), self.loop)
            return self._shutdown

    def update_graph_data(self, data, *, generation=None):
        self._publish("graph", data, generation)

    async def broadcast_graph_data(self, data):
        self._deliver("graph", data)
        await asyncio.sleep(0)

    def update_option_data(self, data, *, generation=None):
        self._publish("option", data, generation)

    async def broadcast_option_data(self, data):
        self._deliver("option", data)
        await asyncio.sleep(0)

    def update_today_updates_data(self, data, *, generation=None):
        self._publish("today_updates", data, generation)

    async def broadcast_today_updates_data(self, data):
        self._deliver("today_updates", data)
        await asyncio.sleep(0)

    def update_history_cursong_data(self, data, *, generation=None):
        self._publish("history_cursong", data, generation)

    async def broadcast_history_cursong_data(self, data):
        self._deliver("history_cursong", data)
        await asyncio.sleep(0)

    def update_today_stats_data(self, data, *, generation=None):
        self._publish("today_stats", data, generation)

    async def broadcast_today_stats_data(self, data):
        self._deliver("today_stats", data)
        await asyncio.sleep(0)

    def update_random_lane_data(self, data, *, generation=None):
        self._publish("random_lane", data, generation)

    async def broadcast_random_lane_data(self, data):
        self._deliver("random_lane", data)
        await asyncio.sleep(0)

    def update_rival_images(self, data, *, generation=None):
        self._publish("rival_images", data, generation)

    async def broadcast_rival_images(self, data):
        self._deliver("rival_images", data)
        await asyncio.sleep(0)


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
