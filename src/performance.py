"""Opt-in, bounded timing summaries. No frame or song data is retained."""
import functools
import os
import threading
import time
from collections import Counter, defaultdict, deque

from src.logger import get_logger

enabled = os.getenv("INFDC_PERF") == "1"
logger = get_logger(__name__)
_lock = threading.Lock()
_counts = Counter()
_samples = defaultdict(lambda: deque(maxlen=4096))
_next_report = time.perf_counter_ns() + 10_000_000_000


def start():
    return time.perf_counter_ns() if enabled else 0


def count(name, amount=1):
    if enabled:
        with _lock:
            _counts[name] += amount


def finish(stage, began):
    global _samples, _next_report
    if not began:
        return
    now = time.perf_counter_ns()
    with _lock:
        elapsed = (now - began) / 1e6
        _samples[stage].append(elapsed)
        if elapsed > 100:
            _counts[stage + ".over100ms"] += 1
        if now < _next_report:
            return
        batch, _samples = _samples, defaultdict(lambda: deque(maxlen=4096))
        totals = dict(_counts)
        _counts.clear()
        _next_report = now + 10_000_000_000
    logger.info("perf counts %s", totals)
    for name, samples in batch.items():
        values = sorted(samples)
        logger.info("perf %s n=%d ms p50=%.3f p95=%.3f p99=%.3f max=%.3f", name,
                    len(values), *(values[(len(values)-1)*q//100] for q in (50, 95, 99, 100)))


def timed(fn):
    if not enabled:
        return fn

    @functools.wraps(fn)
    def measure(*args, **kwargs):
        began = start()
        try:
            return fn(*args, **kwargs)
        finally:
            finish(fn.__name__, began)
    return measure
