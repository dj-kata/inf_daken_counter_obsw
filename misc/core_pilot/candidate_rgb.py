"""Exercise the converter hook through the native session without a driver."""
from time import perf_counter_ns

import cv2
import numpy as np
from stream_helper_core import spout

from .spout import GL


def rgb(pixels):
    return cv2.cvtColor(pixels, cv2.COLOR_RGBA2RGB)


def trial():
    native = spout._Texture(GL, np)
    native.resize(1920, 1080)
    pixels = native._pixels
    pixels[:] = np.random.default_rng(42).integers(256, size=pixels.shape, dtype=np.uint8)
    injected = spout._Texture(GL, np)
    injected._pixels = pixels
    receiver = spout.SpoutReceiver("mock", rgb_converter=rgb, read_interval=0)
    assert receiver.latest_sample is None
    receiver._stop.set()  # Configure the converter, skip the native poll loop.
    receiver._receive(spout._NativeSession(None, injected, "mock"))
    assert injected.converter is rgb
    methods = (lambda: rgb(pixels), injected.read_rgb, native.read_rgb)
    expected = pixels[:, :, :3].copy()
    previous = [fn() for fn in methods]
    pixels ^= 255
    for i, (old, fn) in enumerate(zip(previous, methods)):
        new = fn()
        np.testing.assert_array_equal(new, pixels[:, :, :3])
        np.testing.assert_array_equal(old, expected)
        if i:
            assert not old.flags.writeable and not new.flags.writeable
    times = [[], [], []]
    for step in range(-10, 100):
        for offset in range(3):
            index = (step + offset) % 3
            start = perf_counter_ns()
            frame = methods[index]()
            elapsed = perf_counter_ns() - start
            del frame
            if step >= 0:
                times[index].append(elapsed / 1e6)
    return np.percentile(times, [50, 95], axis=1).T


def run():
    print(spout.__file__, cv2.__version__, cv2.getNumThreads(), "threads")
    results = np.array([trial() for _ in range(3)])
    print("app / injected / default, p50 p95 ms", results.round(3))
    print("median", np.median(results, axis=0).round(3))
