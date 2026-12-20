"""Run: python -m misc.benchmark_mobile_score_discovery (synthetic 10 ms lookup)."""

import time
from statistics import median, quantiles
from threading import Thread

from stream_helper_core import network_info as core_network
from unittest.mock import patch

from src import network_info as net


def run(background, enabled):
    calls = 0
    elapsed = []
    current = 0.0

    def lookup():
        nonlocal calls
        calls += 1
        time.sleep(0.010)
        return [net.NetworkInterface("LAN", "10.0.0.1")]

    workers = []
    def make_worker(*args, **kwargs):
        worker = Thread(*args, **kwargs)
        workers.append(worker)
        return worker

    discovery = net.MobileScoreDiscovery(clock=lambda: current, enumerate_interfaces=lookup)
    with patch.object(net, "get_local_ipv4_interfaces", lookup), patch.object(core_network, "Thread", make_worker):
        for tick in range(120):
            current = tick * 0.5
            if workers:
                workers[-1].join()  # Advance the simulation outside the timed UI call.
            start = time.perf_counter()
            if background:
                discovery.poll(enabled, 8787, "")
            elif enabled:
                net.get_mobile_score_url(8787)
            elapsed.append((time.perf_counter() - start) * 1000)
    if workers:
        workers[-1].join()
    discovery.close()
    return calls, median(elapsed), quantiles(elapsed, n=100)[94]


if __name__ == "__main__":
    for enabled in (True, False):
        for background in (False, True):
            calls, p50, p95 = run(background, enabled)
            print(f"enabled={enabled} background={background}: {calls} calls; "
                  f"p50={p50:.4f} ms, p95={p95:.4f} ms")
