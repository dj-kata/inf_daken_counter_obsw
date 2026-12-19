"""Loopback protocol probes. Core adapter supplies only JSON and snapshot state."""
import asyncio
import json
from contextlib import asynccontextmanager

import websockets
from stream_helper_core.websocket import WebSocketServer
from src.websocket_server import DataWebSocketServer

ALL = ("random_lane", "rival_images", "graph", "option", "today_updates",
       "history_cursong", "today_stats")


class Adapter:
    def __init__(self, race):
        self.state = {}
        self.race = race
        self.server = WebSocketServer(0, on_connect=self.connect, on_message=self.message)

    async def publish(self, topic, data):
        self.state[topic] = data
        await self.server.broadcast_json({"type": topic, "data": data})

    async def snapshot(self, peer):
        for topic, data in list(self.state.items()):
            await peer.send_json({"type": topic, "data": data})

    async def connect(self, peer):
        await self.snapshot(peer)
        if self.race:
            assert not self.server.client_count
            await self.publish("graph", {"n": 1})

    async def message(self, peer, raw):
        if json.loads(raw).get("type") == "request_snapshot":
            await self.snapshot(peer)


@asynccontextmanager
async def fixture(mode, race):
    if mode == "app":
        app = DataWebSocketServer(0)
        app.loop = asyncio.get_running_loop()

        class Connection(websockets.ServerConnection):
            async def send(self, message, **kwargs):
                await super().send(message, **kwargs)
                if race and json.loads(message)["data"] == {"n": 0}:
                    # First writer runs while register_client awaits sleep(0).
                    assert not registered
                    app._deliver("graph", {"n": 1})

        registered = False
        original = app.register_client

        async def register(client):
            nonlocal registered
            await original(client)
            registered = True

        app.register_client = register
        async with websockets.serve(app.handler, "127.0.0.1", 0, create_connection=Connection) as server:
            port = server.sockets[0].getsockname()[1]
            yield port, app._deliver, lambda: len(app.clients)
    else:
        adapter = Adapter(race)
        async with adapter.server as server:
            yield server.bound_port, adapter.publish, lambda: server.client_count


async def collect(ws):
    messages = []
    try:
        while True:
            messages.append(json.loads(await asyncio.wait_for(ws.recv(), 0.15)))
    except TimeoutError:
        return messages
    except websockets.ConnectionClosed as error:
        return error.rcvd.code if error.rcvd else None


async def check(mode, race=False):
    async with fixture(mode, race) as (port, emit, count):
        async def publish(topic, data):
            if mode == "app":
                emit(topic, data)
            else:
                await emit(topic, data)

        def connect(query=""):
            return websockets.connect(f"ws://127.0.0.1:{port}/{query}", proxy=None)

        def packet(topic, data):
            return {"type": topic, "data": data}

        if race:
            await publish("graph", {"n": 0})
            async with connect() as ws:
                initial = await collect(ws)
                await ws.send('{"type":"request_snapshot"}')
                snapshot = await collect(ws)
                print(mode, "sync", initial, "snapshot", snapshot)
            return

        expected = [packet(t, {"n": i}) for i, t in enumerate(ALL)]
        for item in expected:
            await publish(item["type"], item["data"])
        async with connect() as ws:
            print(mode, "all incl rival_images", await collect(ws) == expected)
            await publish("option", {})
            print("clear", await collect(ws) == [packet("option", {})])
            for phase in ("registered", "waiting"):
                await publish("random_lane", {"phase": phase})
            print("order", await collect(ws) == [
                packet("random_lane", {"phase": p}) for p in ("registered", "waiting")])
            expected[0] = packet("random_lane", {"phase": "waiting"})
            expected[3] = packet("option", {})
            await ws.send('{"type":"request_snapshot"}')
            print("snapshot", await collect(ws) == expected)
        async with asyncio.timeout(1):
            while count():
                await asyncio.sleep(0)
        await publish("graph", {"n": 99})
        expected[2] = packet("graph", {"n": 99})
        async with connect() as ws:
            print("reconnect", await collect(ws) == expected)
        async with connect("?topics=graph") as ws:
            print("graph query", [m["type"] for m in await collect(ws)])
        async with connect("?topics=invalid") as ws:
            print("invalid closed 1008", await collect(ws) == 1008)


async def main():
    for mode in ("app", "core"):
        await check(mode)
        await check(mode, True)


if __name__ == "__main__":
    asyncio.run(main())
