"""CPU conversion only. No texture upload, driver or GPU transfer."""
from time import perf_counter_ns

import cv2
import numpy as np
from stream_helper_core.spout import _Texture


class GL:
    def noop(*args):
        pass

    glGenTextures = glDeleteTextures = glBindTexture = noop
    glTexParameteri = glTexImage2D = glGetTexImage = noop


def trial():
    texture = _Texture(GL, np)
    texture.resize(1920, 1080)
    rgba = texture._pixels
    rgba[:] = np.random.default_rng(42).integers(256, size=rgba.shape, dtype=np.uint8)
    methods = [lambda: cv2.cvtColor(rgba, cv2.COLOR_RGBA2RGB), texture.read_rgb]
    expected = rgba[:, :, :3].copy()
    previous = [convert() for convert in methods]
    rgba ^= 255
    for old, convert in zip(previous, methods):
        np.testing.assert_array_equal(convert(), rgba[:, :, :3])
        np.testing.assert_array_equal(old, expected)

    times = [[], []]
    for i in range(-10, 100):
        for j in (i % 2, 1 - i % 2):
            start = perf_counter_ns()
            frame = methods[j]()
            elapsed = perf_counter_ns() - start
            del frame
            if i >= 0:
                times[j].append(elapsed / 1e6)
    return np.percentile(times, [50, 95], axis=1).T


if __name__ == "__main__":
    print("OpenCV", cv2.__version__, cv2.getNumThreads(), "threads, numpy", np.__version__)
    results = np.array([trial() for _ in range(3)])
    print("pixels and previous frames OK. Rows app/core, columns p50/p95 ms")
    print(results.round(3))
    print("median", np.median(results, axis=0).round(3))
