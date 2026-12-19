"""Blocked peer comparison. Run explicitly, outside unittest discovery."""
import asyncio
import json

from stream_helper_core.websocket import WebSocketPeer, WebSocketServer
from src.websocket_server import DataWebSocketServer


class Sink:
    def __init__(self, blocked=False):
        self.release = asyncio.Event()
        if not blocked:
            self.release.set()
        self.values = []
        self.active = self.peak = 0

    async def send(self, message):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await self.release.wait()
            self.values.append(json.loads(message)["data"]["n"])
        finally:
            self.active -= 1


async def until(condition):
    async with asyncio.timeout(1):
        while not condition():
            await asyncio.sleep(0)


async def compare(mode):
    fast, slow = Sink(), Sink(True)
    app = DataWebSocketServer(0)
    app.loop = asyncio.get_running_loop()
    core = WebSocketServer(0)
    if mode != "app":
        core._peers.update(map(WebSocketPeer, (fast, slow)))
    queue = asyncio.Queue()
    tasks = []

    async def broadcast(n):
        await core.broadcast_json({"type": "history_cursong", "data": {"n": n}})

    async def serial():
        for _ in range(100):
            await broadcast(await queue.get())

    if mode == "serial":
        tasks.append(asyncio.create_task(serial()))
    elif mode == "app":
        for peer in fast, slow:
            await app.register_client(peer)

    pending = 0
    try:
        async with asyncio.timeout(1.8):
            for n in range(100):
                if mode == "app":
                    await app.broadcast_history_cursong_data({"n": n})
                    pending = max(pending, len(app._queues[slow].items))
                elif mode == "serial":
                    queue.put_nowait(n)
                    if n:
                        pending = max(pending, queue.qsize())
                else:
                    tasks.append(asyncio.create_task(broadcast(n)))
                if not n:
                    await until(lambda: slow.active and fast.values)
            if mode == "stress":
                await until(lambda: slow.active == 100 and len(fast.values) == 100)
            before = fast.values[-1]
    finally:
        slow.release.set()
    await asyncio.wait_for(asyncio.gather(*tasks), 3)
    await until(lambda: slow.values and slow.values[-1] == 99 and fast.values[-1] == 99)
    writers = list(app._writers.values())
    await asyncio.wrap_future(app.stop())
    await core.stop()
    remaining = sum(not t.done() for t in tasks + writers)
    assert remaining == fast.active == slow.active == 0
    print(mode, "peak fast/slow", fast.peak, slow.peak, "waiting", pending,
          "fast before release", before, "final", fast.values[-1], slow.values[-1],
          "remaining", remaining)


async def main():
    for mode in ("app", "serial", "stress"):
        await compare(mode)


if __name__ == "__main__":
    asyncio.run(main())
