"""StatePublisher acceptance checks, independent of the generic broadcast probes."""
import asyncio
import base64
from contextlib import asynccontextmanager
import json
import logging
from time import perf_counter_ns

import numpy as np
import websockets
from stream_helper_core import state_publisher, websocket
from src.websocket_server import subscriptions

from .compat import ALL
from .load import Sink, until

HISTORY = "history_cursong"
IMAGE = "rival_images"
LANE = "random_lane"


def packet(key, data):
    return {"type": key, "data": data}


def emit(pub, key, data):
    ordered = key == LANE
    group = data.get("phase") if ordered else None
    if group not in ("recording", "analyzing", "partial"):
        group = None
    return pub.publish(key, packet(key, data), ordered=ordered, group=group)


@asynccontextmanager
async def publisher(**kwargs):
    pub = state_publisher.StatePublisher(ALL, **kwargs)
    try:
        yield pub
    finally:
        await pub.aclose()
        await asyncio.sleep(0)
        assert not pub._tasks and not pub.client_count and not pub._pending.items


@asynccontextmanager
async def live(pub, race=False, **options):
    sent = asyncio.Event()

    async def connect(peer):
        try:
            keys = subscriptions(peer.path)
        except ValueError:
            await peer.close(1008, "invalid topics")
            return
        if race:
            original = peer.send

            async def send(raw):
                await original(raw)
                if not sent.is_set():
                    assert server.client_count == 0
                    assert json.loads(raw) == packet("graph", {"n": 0})
                    assert emit(pub, "graph", {"n": 1})
                    sent.set()

            peer.send = send
        pub.attach(peer, keys)
        if race:
            await sent.wait()

    async def message(peer, raw):
        if json.loads(raw).get("type") == "request_snapshot":
            pub.replay(peer)

    async with websocket.WebSocketServer(
        0, on_connect=connect, on_disconnect=pub.detach, on_message=message, **options
    ) as server:
        yield f"ws://127.0.0.1:{server.bound_port}/"
    assert pub.client_count == 0


async def expect(ws, messages):
    for expected in messages:
        actual = json.loads(await asyncio.wait_for(ws.recv(), 2))
        assert actual == expected, (actual, expected)
    try:
        extra = await asyncio.wait_for(ws.recv(), 0.1)
    except TimeoutError:
        return
    raise AssertionError(f"unexpected extra message {extra!r}")


async def protocol():
    async with publisher() as pub, live(pub) as url:
        initial = [packet(t, {"n": n}) for n, t in enumerate(ALL)]
        for item in initial:
            assert emit(pub, item["type"], item["data"])
        async with websockets.connect(url, proxy=None) as ws:
            await expect(ws, initial)
            assert emit(pub, "option", {})
            await expect(ws, [packet("option", {})])
            initial[3] = packet("option", {})
            await ws.send('{"type":"request_snapshot"}')
            await expect(ws, initial)
        await until(lambda: not pub.client_count)
        assert emit(pub, "graph", {"n": 99})
        initial[2] = packet("graph", {"n": 99})
        async with websockets.connect(url + "?topics=graph", proxy=None) as ws:
            await expect(ws, [initial[2]])
            assert emit(pub, IMAGE, {})
            await ws.send('{"type":"request_snapshot"}')
            await expect(ws, [initial[2]])
        async with websockets.connect(url + "?topics=invalid", proxy=None) as ws:
            await ws.wait_closed()
            assert ws.close_code == 1008
    async with publisher() as pub, live(pub, race=True) as url:
        assert emit(pub, "graph", {"n": 0})
        async with websockets.connect(url, proxy=None) as ws:
            await expect(ws, [packet("graph", {"n": i}) for i in (0, 1)])
    print("PASS topics, replay, clear, reconnect, 1008, initial race")


async def ordering():
    async with publisher(limit=16) as pub, live(pub) as url:
        async with websockets.connect(url, proxy=None) as ws:
            await until(lambda: pub.client_count == 1)
            expected = []
            for phase in ("registered", "waiting", "recording", "analyzing", "partial"):
                for i in range(2):
                    data = {"phase": phase, "n": i}
                    assert emit(pub, LANE, data)
                    if i or phase in ("registered", "waiting"):
                        expected.append(packet(LANE, data))
            assert emit(pub, "graph", {})
            assert emit(pub, LANE, {"phase": "partial", "n": 2})
            await expect(ws, expected + [packet("graph", {}), packet(LANE, {"phase": "partial", "n": 2})])
            for i in range(17):
                assert emit(pub, LANE, {"n": i}) == (i < 16)
            await expect(ws, [packet(LANE, {"n": 16})])
            assert emit(pub, LANE, {"phase": "waiting"})
            await expect(ws, [packet(LANE, {"phase": "waiting"})])
    print("PASS lane ordering, adjacent groups, interleaving, producer overflow")


class Blocked(Sink):
    code = None

    async def close(self, code, reason):
        self.code = code


async def blocked():
    fast, slow = Sink(), Blocked(True)
    async with publisher() as pub:
        for peer in (fast, slow):
            pub.attach(peer, [HISTORY])
        async with asyncio.timeout(1.8):
            assert emit(pub, HISTORY, {"n": 0})
            await until(lambda: slow.active and fast.values == [0])
            peak = 0
            for i in range(1, 100):
                assert emit(pub, HISTORY, {"n": i})
                await asyncio.sleep(0)
                peak = max(peak, len(pub._subscriptions[slow].queue.items))
            await until(lambda: fast.values[-1] == 99)
            assert not slow.values and peak == 1
            slow.release.set()
        await until(lambda: slow.values == [0, 99])
        assert fast.peak == slow.peak == 1
    assert fast.active == slow.active == 0
    async with publisher(limit=2) as pub:
        peer = Blocked(True)
        pub.attach(peer, [LANE])
        assert emit(pub, LANE, {"n": 0})
        await until(lambda: peer.active)
        for i in range(1, 4):
            assert emit(pub, LANE, {"n": i})
            await asyncio.sleep(0)
        await until(lambda: peer.code == 1013)
        assert not peer.active and not pub.client_count
        fresh = Sink()
        pub.attach(fresh, [LANE])
        await until(lambda: fresh.values == [3])
    print("PASS fast=99 before release, slow=[0,99], peak=1 waiting=1, overflow 1013/reconnect")


async def origins():
    def catalog(port):
        return f"http://127.0.0.1:{port}"

    for port in (None, 8768, 9876):
        options = {} if port is None else {"origins": (None, catalog(port))}
        async with publisher() as pub, live(pub, **options) as url:
            for origin in (None, catalog(8768), catalog(9876), "null"):
                try:
                    async with websockets.connect(url, origin=origin, proxy=None) as ws:
                        code = ws.response.status_code
                except websockets.exceptions.InvalidStatus as error:
                    code = error.response.status_code
                expected = 101 if origin is None or (port and origin == catalog(port)) else 403
                assert code == expected, (port, origin, code)
                print("HTTP", port, "Origin", origin, code)


class Counter:
    def __init__(self):
        self.count = 0

    async def send(self, raw):
        self.count += 1


async def cost():
    history = {"history": [{"score": i, "bp": 10, "title": "Sample"} for i in range(500)]}
    png = base64.b64encode(bytes(32768)).decode()
    images = {"items": [{"x": i, "y": 0, "png": png} for i in range(4)]}
    for key, data in ((HISTORY, history), (IMAGE, images)):
        for size in (0, 1, 4):
            calls = 0

            def encode(topic, value):
                nonlocal calls
                calls += 1
                return json.dumps(value, ensure_ascii=False, allow_nan=False)

            async with publisher(encode=encode) as pub:
                peers = [Counter() for _ in range(size)]
                for peer in peers:
                    pub.attach(peer, [key])
                times = []
                for i in range(100):
                    start = perf_counter_ns()
                    assert emit(pub, key, data)
                    times.append((perf_counter_ns() - start) / 1e6)
                    await until(lambda: all(p.count == i + 1 for p in peers))
                    await asyncio.sleep(0)
                assert calls == 100
                print(key, len(json.dumps(packet(key, data))), "bytes", size, "clients",
                      calls, "encodes, publish ms", np.percentile(times, [50, 95]).round(3))


async def run(mode):
    print(state_publisher.__file__, websocket.__file__)
    logging.getLogger("websockets.server").setLevel(logging.CRITICAL)
    async with asyncio.timeout(30):
        if mode == "switch":
            from .candidate_switch import switch
            async with publisher() as pub, live(pub) as url:
                await switch(pub, url)
        else:
            await protocol()
            await ordering()
            await blocked()
            await origins()
            await cost()
    await asyncio.sleep(0)
    remaining = asyncio.all_tasks() - {asyncio.current_task()}
    assert not remaining, remaining
    print("PASS remaining tasks=0")
