"""Run: .codex-venv/bin/python -B -m unittest misc.test_random_lane_websocket"""

import asyncio
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock, Mock

from src.random_lane_analysis import RandomLaneAnalysis
from src.result_database import ResultDatabase
from src.websocket_server import DataWebSocketServer


class RandomLaneWebSocketTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_client_and_publisher_are_bounded(self):
        server = DataWebSocketServer()
        server.loop = asyncio.get_running_loop()
        gate = asyncio.Event()
        slow = Mock(send=AsyncMock())
        async def blocked(message):
            await gate.wait()
        slow.send.side_effect = blocked
        fast = Mock(send=AsyncMock())
        await server.register_client(slow)
        await server.register_client(fast)
        await server.broadcast_history_cursong_data({"n": -1})
        def publish():
            for n in range(10000):
                server.update_history_cursong_data({"n": n})
            for phase in ("registered", "waiting"):
                server.update_random_lane_data({"phase": phase})
        thread = threading.Thread(target=publish)
        thread.start()
        thread.join()
        self.assertEqual(len(server._incoming.items), 3)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        self.assertEqual(slow.send.call_count, 1)
        self.assertEqual(len(server._queues[slow].items), 3)
        self.assertEqual(json.loads(fast.send.call_args_list[1].args[0])["data"]["n"], 9999)
        gate.set()
        await asyncio.wait_for(server._writers[slow], 1)
        messages = [json.loads(c.args[0])["data"] for c in slow.send.call_args_list]
        self.assertEqual(messages[1:], [{"n": 9999}, {"phase": "registered"}, {"phase": "waiting"}])
        self.assertFalse(server._writers)

    async def test_real_subscriptions_and_port_reuse(self):
        import websockets
        server = DataWebSocketServer(0)
        await asyncio.wrap_future(server.start())
        port = server.server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}/"
        try:
            other = DataWebSocketServer(port)
            await asyncio.wrap_future(other.start())
            self.assertIn(str(port), other.start_error)
            await asyncio.wrap_future(other.stop())
            await server.broadcast_history_cursong_data({})
            await server.broadcast_graph_data({"n": 1})
            async with websockets.connect(url + "?topics=history_cursong") as ws:
                self.assertEqual(json.loads(await ws.recv())["data"], {})
                await server.broadcast_graph_data({"n": 2})
                await ws.send('{"type":"request_snapshot"}')
                self.assertEqual(json.loads(await ws.recv())["type"], "history_cursong")
            async with websockets.connect(url) as ws:
                self.assertEqual(json.loads(await ws.recv())["data"], {"n": 2})
                self.assertEqual(json.loads(await ws.recv())["data"], {})
            for query in ("topics=", "topics=no", "topics=graph&topics=option"):
                async with websockets.connect(url + "?" + query) as ws:
                    await asyncio.wait_for(ws.wait_closed(), 1)
                    self.assertEqual(ws.close_code, 1008)
        finally:
            await asyncio.wrap_future(server.stop())
            await asyncio.wrap_future(server.stop())
        replacement = DataWebSocketServer(port)
        await asyncio.wrap_future(replacement.start())
        self.assertIsNone(replacement.start_error)
        await asyncio.wrap_future(replacement.stop())

    async def test_latest_state_is_sent_on_connection_and_snapshot_request(self):
        server = DataWebSocketServer()
        state = {'phase': 'confirmed', 'layout': '3172654'}
        # No browser is connected when recognition completes.
        await server.broadcast_random_lane_data(state)
        server.graph_data = {'items': []}
        client = Mock(send=AsyncMock())
        await server.register_client(client)
        messages = [json.loads(call.args[0]) for call in client.send.call_args_list]
        self.assertIn({'type': 'random_lane', 'data': state}, messages)
        self.assertIn({'type': 'graph', 'data': server.graph_data}, messages)
        client.send.reset_mock()
        await server.send_latest_data(client)
        self.assertEqual(json.loads(client.send.call_args_list[0].args[0]),
                         {'type': 'random_lane', 'data': state})

    async def test_failed_client_does_not_block_other_clients_or_latest_state(self):
        server = DataWebSocketServer()
        good = Mock(send=AsyncMock())
        bad = Mock(send=AsyncMock(side_effect=ConnectionError('disconnected')))
        server.clients.update((good, bad))
        state = {'phase': 'partial', 'layout': '???1???'}
        await server.broadcast_random_lane_data(state)
        self.assertEqual(json.loads(good.send.call_args.args[0])['data'], state)
        self.assertEqual(server.random_lane_data, state)

    async def test_capture_thread_delivers_through_database_bridge(self):
        server = DataWebSocketServer()
        server.loop = asyncio.get_running_loop()
        received = asyncio.Event()
        async def send(message):
            received.set()
        client = Mock(send=AsyncMock(side_effect=send))
        server.clients.add(client)
        # Exercise the real database wrapper without loading user data/servers.
        database = ResultDatabase.__new__(ResultDatabase)
        database.ws_server = server
        with tempfile.TemporaryDirectory() as directory:
            thread = threading.Thread(target=RandomLaneAnalysis, kwargs={
                'db_path': Path(directory) / 'charts.sqlite3',
                'state_callback': database.broadcast_random_lane_data,
            })
            thread.start()
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive())
            await asyncio.wait_for(received.wait(), timeout=2)
        message = json.loads(client.send.call_args.args[0])
        self.assertEqual(message['type'], 'random_lane')
        self.assertEqual(message['data']['phase'], 'disabled')
        self.assertEqual(server.random_lane_data, message['data'])


if __name__ == '__main__':
    unittest.main()
