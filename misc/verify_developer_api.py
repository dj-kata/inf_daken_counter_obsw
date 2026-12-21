"""Verify local API v1 on synthetic data; --benchmark includes paced loopback runs."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack, chdir, contextmanager
from importlib.metadata import distribution
import json
import logging
from math import ceil
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BASE = "3315dd21590a0289d879b4abc44fef5ab3277814"
SUITE = (
    "misc.test_developer_api_transport", "misc.test_developer_api_state",
    "misc.test_developer_api_app_hooks", "misc.test_developer_api_config",
    "misc.test_review_probes", "misc.test_result_hash_warmup",
)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], encoding="utf-8")


def metrics(samples):
    if not samples:
        return "-"
    ordered = sorted(samples)
    return "/".join(f"{x:.4f}" for x in (
        median(ordered), ordered[ceil(len(ordered) * .95) - 1],
        ordered[ceil(len(ordered) * .99) - 1], ordered[-1],
    ))


def rss_kib():
    # Optional Linux resident memory snapshot, not per-run peak.
    p = Path("/proc/self/status")
    if p.is_file():
        return next((int(row.split()[1]) for row in p.read_text().splitlines()
                     if row.startswith("VmRSS:")), None)
    return None


async def benchmark(label, hooks, count, clients, enabled):
    from websockets.asyncio.client import connect
    from websockets.asyncio.server import serve

    from misc.test_developer_api_app_hooks import Judge, detect_mode, play_mode
    from src.developer_api_state import DeveloperApiState
    from src.developer_api_transport import DeveloperApiServer
    from src.developer_api_transport import _encode as actual_encode
    from src.websocket_server import DataWebSocketServer, TOPICS

    loop = asyncio.get_running_loop()
    encoded = []
    handoff = []
    main_times = []
    receive_times = []
    sent_at = {}
    seen = []
    legacy_seen = []
    ready = [asyncio.Event() for _ in range(clients)]

    def encode(envelope):
        encoded.append(envelope["type"])
        return actual_encode(envelope)

    class MeasuredServer(DeveloperApiServer):
        measuring = False

        def submit(self, topic, envelope, **kwargs):
            start = perf_counter_ns()
            ok = super().submit(topic, envelope, **kwargs)
            if self.measuring and topic == "play":
                handoff.append((perf_counter_ns() - start) / 1e6)
                if not ok:
                    raise AssertionError("unexpected ingress overflow")
            return ok

    legacy = DataWebSocketServer(0)
    legacy.loop = loop
    for topic in TOPICS:
        setattr(legacy, legacy._attribute(topic), {"phase": "waiting"} if topic == "random_lane" else {})

    async def legacy_consumer(ws):
        for _ in range(count):
            x = json.loads(await ws.recv())
            assert x["type"] == "graph", x
            legacy_seen.append(x["data"]["sample"])

    async def consume(ws, index):
        numbers = []
        async for message in ws:
            item = json.loads(message)
            assert item["type"] == "play", item
            score = item["data"]["judge"]
            if score is None or score["pg"] == 0:
                ready[index].set()
                continue
            n = score["pg"]
            if n < 0:
                continue
            assert item["data"]["ex_score"] == 2 * n
            numbers.append(n)
            receive_times.append((perf_counter_ns() - sent_at[n]) / 1e6)
            if n == count:
                seen.append(numbers)
                return

    win = NS(_recognizing=False, _previous_tick=0, current_mode=detect_mode.play,
             _play_sequence=1, last_play_mode=play_mode.sp_1p_l_new)
    win.result_database = NS(ws_server=legacy)
    win.current_judge = Judge()
    win.screen_reader = NS(update_screen=lambda _: None,
                           get_judge_from_play_screen=lambda _: win.synthetic_judge)
    win.obs_manager = NS(is_capture_ready=lambda: True, is_spout_capture=lambda: False,
                         screenshot=lambda: None, screen=object())
    win.detect_current_mode = lambda: detect_mode.play
    win._set_result_screen_handled = lambda _: None
    win._show_random_lane_notification = win.update_game_overlay = lambda: None
    win.process_play_mode = lambda: hooks["process_play_mode"](win)
    win.synthetic_judge = Judge()
    tasks = []
    server = MeasuredServer(0) if enabled else None
    cpu_ms = 0.0
    rss_begin = rss_end = None

    async def pace():
        nonlocal cpu_ms, rss_begin, rss_end
        rss_begin = rss_kib()
        cpu = process_time()
        next_tick = loop.time()
        if server:
            server.measuring = True
        for n in range(1, count + 1):
            await asyncio.sleep(max(0, next_tick - loop.time()))
            next_tick += .1
            win.synthetic_judge = Judge(n)
            start = sent_at[n] = perf_counter_ns()
            hooks["main_loop"](win)
            main_times.append((perf_counter_ns() - start) / 1e6)
            assert win.current_judge.pg == n
            legacy.update_graph_data({"sample": n})
        # Include delivery CPU while keeping wait times out of the producer metrics.
        async with asyncio.timeout(5):
            await asyncio.gather(*tasks)
        cpu_ms = (process_time() - cpu) * 1000
        rss_end = rss_kib()
    try:
        async with AsyncExitStack() as stack:
            # Real legacy handler and graph consumer, test-only loopback bind.
            listener = await stack.enter_async_context(serve(legacy.handler, "127.0.0.1", 0))
            old_url = f"ws://127.0.0.1:{listener.sockets[0].getsockname()[1]}/?topics=graph"
            obs = await stack.enter_async_context(connect(old_url, proxy=None))
            assert json.loads(await obs.recv())["type"] == "graph"
            tasks.append(asyncio.create_task(legacy_consumer(obs)))
            if server:
                state = DeveloperApiState(server)
                win._developer_api_state = state
                server.start(state.initial())
                async with asyncio.timeout(3):
                    while not server.bound_port:
                        assert not server.start_error, server.start_error
                        await asyncio.sleep(.01)
            for _ in range(20):
                hooks["main_loop"](win)
            if clients:
                with patch("src.developer_api_transport._encode", encode):
                    for index in range(clients):
                        peer = await stack.enter_async_context(connect(
                            f"ws://127.0.0.1:{server.bound_port}/api/v1?topics=play", proxy=None))
                        tasks.append(asyncio.create_task(consume(peer, index)))
                    async with asyncio.timeout(3):
                        await asyncio.gather(*(event.wait() for event in ready))
                    encoded.clear()
                    await pace()
            else:
                with patch("src.developer_api_transport._encode", encode):
                    await pace()
            async with asyncio.timeout(5):
                await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if server:
            assert await asyncio.to_thread(server.stop, 5), "listener failed to stop"
    expected = list(range(1, count + 1))
    assert legacy_seen == expected, "legacy graph data was dropped or changed"
    assert seen == [expected] * clients, "missing or out-of-order API samples"
    assert encoded == ["play"] * (count if clients else 0), "unexpected JSON work"
    print(f"{label}: ticks={count} main ms={metrics(main_times)} handoffs={len(handoff)} "
          f"handoff ms={metrics(handoff)} deliveries={len(receive_times)} "
          f"receive ms={metrics(receive_times)} encodes={len(encoded)} OBS={len(legacy_seen)} "
          f"CPU ms={cpu_ms:.2f} RSS KiB={rss_begin}->{rss_end}", flush=True)


async def run_benchmarks(count, trials):
    from misc.test_developer_api_app_hooks import window_methods

    try:
        old = window_methods(git("show", f"{BASE}:notes_counter.pyw"))
    except subprocess.CalledProcessError:
        raise SystemExit(f"Missing baseline {BASE}; git fetch origin {BASE}, then retry.")
    new = window_methods((ROOT / "notes_counter.pyw").read_text(encoding="utf-8-sig"))
    conditions = [("baseline", old, 0, False), ("OFF", new, 0, False),
                  ("ON/0", new, 0, True), ("ON/1", new, 1, True), ("ON/5", new, 5, True)]
    print("Paced 10 Hz, actual app loop/control code, synthetic OCR; median/p95/p99/max")
    for trial in range(trials):
        print(f"Trial {trial + 1}")
        for label, hooks, clients, enabled in conditions if trial % 2 == 0 else reversed(conditions):
            await benchmark(label, hooks, count, clients, enabled)


@contextmanager
def synthetic_notebook_result():
    # SQLite probes synthesize recognition results. Only the notebook type
    # imported by the result model is needed, not its resources.
    notebook_result = ModuleType("result")
    notebook_result.ResultOptions = type("ResultOptions", (), {})
    previous = sys.modules.get("result")
    sys.modules["result"] = notebook_result
    try:
        yield
    finally:
        if previous is None:
            del sys.modules["result"]
        else:
            sys.modules["result"] = previous


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--samples", type=int, default=200, help="Samples per paced condition")
    parser.add_argument("--trials", type=int, default=2)
    args = parser.parse_args()
    if args.samples < 1 or args.trials < 1:
        parser.error("samples and trials must be positive")
    sys.path.insert(0, str(ROOT))
    # Capture any logging created by normal imports, including failure paths.
    with TemporaryDirectory(prefix="infdc-devapi-") as temp, chdir(temp):
        try:
            from stream_helper_core import websocket
            origin = distribution("stream-helper-core").read_text("direct_url.json")
            print(f"OS={platform.platform()} Python={platform.python_version()} "
                  f"baseline={BASE} HEAD={git('rev-parse', 'HEAD').strip()}")
            print(f"sh_core={websocket.__file__} origin={origin}", flush=True)
            with synthetic_notebook_result():
                tests = unittest.defaultTestLoader.loadTestsFromNames(SUITE)
                if not unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful():
                    raise SystemExit(1)
            if args.benchmark:
                asyncio.run(run_benchmarks(args.samples, args.trials))
        finally:
            logging.shutdown()


if __name__ == "__main__":
    main()
