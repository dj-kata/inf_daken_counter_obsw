"""Otoge Input Viewerからプレー中のリリース時間を収集する。"""

import asyncio
import json
import math
import threading
import time

import websockets

from .classes import average_release
from .logger import get_logger


logger = get_logger(__name__)


class OtogeInputViewerClient:
    """OIVの鍵盤イベントからリリース時間を10秒区間ごとに集約する。"""

    DEFAULT_URL = "ws://127.0.0.1:8765"
    BUCKET_SECONDS = 10.0
    # Otoge Input ViewerのLongNotes判定しきい値の初期値と合わせる。
    RELEASE_MAX_SECONDS = 0.225
    RECONNECT_SECONDS = 1.0

    def __init__(self, url=DEFAULT_URL, *, autostart=True):
        self.url = url
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        self._play_started_at = None
        self._buckets = []
        self._raw_release_buckets = []
        self._count_buckets = []
        self._received_release = False
        self._received_raw_release = False
        self._button_down_times = {}
        self._connected = False
        self._latest_counts = None
        self._play_count_baseline = None
        self._counts_valid = False
        if autostart:
            self.start()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="otoge-input-viewer-client",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout=2.0):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        return self._thread is None or not self._thread.is_alive()

    def start_play(self, now=None):
        with self._lock:
            self._play_started_at = time.monotonic() if now is None else now
            self._buckets = []
            self._raw_release_buckets = []
            self._count_buckets = []
            self._received_release = False
            self._received_raw_release = False
            self._button_down_times = {}
            self._play_count_baseline = (
                self._latest_counts if self._connected else None
            )
            self._counts_valid = self._play_count_baseline is not None

    def finish_play(self, now=None):
        """終了したプレーの10秒区間平均を返す。受信なしならNone。"""
        finished_at = time.monotonic() if now is None else now
        with self._lock:
            if self._play_started_at is None:
                return None
            duration = max(0.0, finished_at - self._play_started_at)
            bucket_count = max(1, math.ceil(duration / self.BUCKET_SECONDS))
            self._ensure_bucket(bucket_count - 1)
            release_buckets = (
                self._raw_release_buckets
                if self._received_raw_release
                else self._buckets
            )
            histogram = [
                round(sum(values) / len(values), 1) if values else None
                for values in release_buckets
            ]
            release_sample_counts = [len(values) for values in release_buckets]
            key_counts_cumulative = None
            other_counts_cumulative = None
            if self._counts_valid and self._play_count_baseline is not None:
                key_counts_cumulative = [0]
                other_counts_cumulative = [0]
                current_key = 0
                current_other = 0
                for count_values in self._count_buckets:
                    if count_values:
                        current_key, current_other = count_values[-1]
                    key_counts_cumulative.append(current_key)
                    other_counts_cumulative.append(current_other)
            received_release = self._received_raw_release or self._received_release
            self._play_started_at = None
            self._buckets = []
            self._raw_release_buckets = []
            self._count_buckets = []
            self._received_release = False
            self._received_raw_release = False
            self._button_down_times = {}
            self._play_count_baseline = None
            self._counts_valid = False
        if not received_release:
            return None
        return average_release(
            histogram,
            interval_seconds=self.BUCKET_SECONDS,
            key_counts_cumulative=key_counts_cumulative,
            other_counts_cumulative=other_counts_cumulative,
            release_sample_counts=release_sample_counts,
        )

    def handle_message(self, message, now=None):
        """WebSocketメッセージを処理する。公開して単体テストにも利用する。"""
        try:
            events = json.loads(message)
        except (TypeError, json.JSONDecodeError):
            return
        if not isinstance(events, list):
            return

        received_at = time.monotonic() if now is None else now
        with self._lock:
            self._connected = True
        for event in events:
            if not isinstance(event, dict):
                continue
            if event.get("type") == "notes":
                self._handle_notes_event(event, received_at)
                continue
            if event.get("type") == "button":
                self._handle_button_event(event, received_at)
                continue
            if event.get("type") != "release":
                continue
            try:
                value = float(event.get("value"))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value):
                continue
            with self._lock:
                if self._play_started_at is None:
                    continue
                elapsed = max(0.0, received_at - self._play_started_at)
                bucket_index = int(elapsed // self.BUCKET_SECONDS)
                self._ensure_bucket(bucket_index)
                self._buckets[bucket_index].append(value)
                self._received_release = True

    def _ensure_bucket(self, index):
        while len(self._buckets) <= index:
            self._buckets.append([])
            self._raw_release_buckets.append([])
            self._count_buckets.append([])

    def _handle_button_event(self, event, received_at):
        state = event.get("state")
        if state not in ("down", "up"):
            return
        try:
            button = int(event.get("button"))
            controller_side = int(event.get("controller_side", 0))
        except (TypeError, ValueError):
            return
        if button < 0 or controller_side < 0:
            return

        key = (controller_side, button)
        with self._lock:
            if self._play_started_at is None:
                return
            if state == "down":
                self._button_down_times.setdefault(key, received_at)
                return

            pressed_at = self._button_down_times.pop(key, None)
            if pressed_at is None:
                return
            release_seconds = received_at - pressed_at
            if not 0 < release_seconds < self.RELEASE_MAX_SECONDS:
                return
            elapsed = max(0.0, received_at - self._play_started_at)
            bucket_index = int(elapsed // self.BUCKET_SECONDS)
            self._ensure_bucket(bucket_index)
            self._raw_release_buckets[bucket_index].append(release_seconds * 1000)
            self._received_raw_release = True

    def _handle_notes_event(self, event, received_at):
        try:
            key_count = int(event.get("key"))
            other_count = int(event.get("other"))
        except (TypeError, ValueError):
            return
        if key_count < 0 or other_count < 0:
            return

        with self._lock:
            self._latest_counts = (key_count, other_count)
            if (
                self._play_started_at is None
                or not self._counts_valid
                or self._play_count_baseline is None
            ):
                return
            base_key, base_other = self._play_count_baseline
            if key_count < base_key or other_count < base_other:
                self._counts_valid = False
                return
            elapsed = max(0.0, received_at - self._play_started_at)
            bucket_index = int(elapsed // self.BUCKET_SECONDS)
            self._ensure_bucket(bucket_index)
            self._count_buckets[bucket_index].append(
                (key_count - base_key, other_count - base_other)
            )

    def _set_connected(self, connected):
        with self._lock:
            self._connected = connected
            if not connected:
                self._button_down_times = {}

    def _run(self):
        try:
            asyncio.run(self._receive_forever())
        except Exception:
            logger.debug("Otoge Input Viewer受信スレッドを終了しました", exc_info=True)

    async def _receive_forever(self):
        connected_once = False
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(
                    self.url,
                    open_timeout=1.0,
                    close_timeout=1.0,
                    ping_interval=20.0,
                ) as websocket:
                    self._set_connected(True)
                    if not connected_once:
                        logger.info(f"Otoge Input Viewerに接続しました: {self.url}")
                        connected_once = True
                    while not self._stop_event.is_set():
                        try:
                            message = await asyncio.wait_for(websocket.recv(), timeout=0.5)
                        except asyncio.TimeoutError:
                            continue
                        self.handle_message(message)
            except (OSError, asyncio.TimeoutError, websockets.ConnectionClosed):
                pass
            finally:
                self._set_connected(False)
            if not self._stop_event.is_set():
                await asyncio.sleep(self.RECONNECT_SECONDS)

