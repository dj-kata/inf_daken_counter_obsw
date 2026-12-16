"""Exercise the app's WebSocket protocol against the shared localhost transport."""

import asyncio
import json
from pathlib import Path
import tempfile
import threading
import unittest

from websockets.asyncio.client import connect

from src.random_lane_analysis import RandomLaneAnalysis
from src.result_database import ResultDatabase
from src.websocket_server import DataWebSocketServer


class RandomLaneWebSocketTests(unittest.IsolatedAsyncioTestCase):
    async def start_server(self):
        server = DataWebSocketServer(0)
        await asyncio.wrap_future(server.start(asyncio.get_running_loop()))
        self.addAsyncCleanup(self.stop_server, server)
        return server, f"ws://127.0.0.1:{server.bound_port}"

    async def stop_server(self, server):
        await asyncio.wrap_future(server.stop())

    async def get_message(self, client):
        return json.loads(await asyncio.wait_for(client.recv(), timeout=2))

    async def test_latest_state_is_sent_on_connection_and_snapshot_request(self):
        server, uri = await self.start_server()
        state = {"phase": "confirmed", "layout": "3172654"}
        await server.broadcast_random_lane_data(state)
        server.graph_data = {"items": []}
        expected = {"type": "random_lane", "data": state}
        # Existing OBS local-file browser sources send Origin: null.
        async with connect(uri, origin="null") as client:
            self.assertEqual(await self.get_message(client), expected)
            self.assertEqual(await self.get_message(client), {"type": "graph", "data": server.graph_data})
            await client.send("not JSON")
            await client.send("[]")
            await client.send('{"type":"request_snapshot"}')
            self.assertEqual(await self.get_message(client), expected)

    async def test_disconnected_peer_does_not_block_other_clients_or_latest_state(self):
        server, uri = await self.start_server()
        async with connect(uri) as good, connect(uri) as bad:
            await bad.close()
            state = {"phase": "partial", "layout": "???1???"}
            await server.broadcast_random_lane_data(state)
            self.assertEqual((await self.get_message(good))["data"], state)
            self.assertEqual(server.random_lane_data, state)

    async def test_capture_thread_delivers_through_database_bridge(self):
        server, uri = await self.start_server()
        database = ResultDatabase.__new__(ResultDatabase)
        database.ws_server = server
        server.graph_data = {"ready": True}
        async with connect(uri) as client:
            # Receiving a seeded topic verifies initial sync has completed.
            self.assertEqual((await self.get_message(client))["type"], "graph")
            with tempfile.TemporaryDirectory() as directory:
                thread = threading.Thread(target=RandomLaneAnalysis, kwargs={
                    "db_path": Path(directory) / "charts.sqlite3",
                    "state_callback": database.broadcast_random_lane_data,
                })
                thread.start()
                await asyncio.to_thread(thread.join, 2)
                self.assertFalse(thread.is_alive())
                message = await self.get_message(client)
            self.assertEqual(message["type"], "random_lane")
            self.assertEqual(message["data"]["phase"], "disabled")
            self.assertEqual(server.random_lane_data, message["data"])


if __name__ == "__main__":
    unittest.main()
