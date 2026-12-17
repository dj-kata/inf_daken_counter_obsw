"""打鍵カウンタの画面サイズ・状態表示をSpout受信に適用する。"""

from __future__ import annotations

import threading

import cv2

from stream_helper_core.spout import SpoutReceiver, SpoutUnavailableError

from src.logger import get_logger

logger = get_logger(__name__)

TARGET_SIZE = (1920, 1080)
_DEFAULT_SENDER = "Spout_OBS_Filter"


class SpoutCapture:
    """元フレームの受信はcoreに任せ、認識用のRGBを1920×1080に揃える。"""

    def __init__(self, frame_callback=None):
        self._frame_callback = frame_callback
        self._lock = threading.Lock()
        self._sender_name = ""
        self._receiver = None
        self._start_error = None
        self._last_status = None
        self._cached_raw_frame = None
        self._cached_frame = None

    @staticmethod
    def dependency_error():
        try:
            SpoutReceiver.check_dependencies()
        except SpoutUnavailableError as exc:
            return f"Spout入力を利用できません: {exc}"
        return None

    def start(self, sender_name: str):
        sender_name = str(sender_name or _DEFAULT_SENDER).strip() or _DEFAULT_SENDER
        if self._receiver is not None and sender_name == self._sender_name and not self._start_error:
            return False
        if not self.stop():
            self._start_error = "Spout受信スレッドを停止できませんでした"
            return False
        self._sender_name = sender_name
        self._start_error = None
        receiver = SpoutReceiver(sender_name, on_frame=self._handle_frame)
        try:
            receiver.start()
        except Exception as exc:
            self._start_error = f"Spout受信初期化エラー: {exc}"
            logger.error(self._start_error)
            return False
        self._receiver = receiver
        return True

    def stop(self, *, timeout: float = 1.0):
        receiver = self._receiver
        if receiver is not None and not receiver.stop(timeout=timeout):
            self._start_error = "Spout受信スレッドを停止できませんでした"
            return False
        self._receiver = None
        self._start_error = None
        self._last_status = None
        with self._lock:
            self._cached_raw_frame = None
            self._cached_frame = None
        return True

    def set_frame_callback(self, frame_callback):
        with self._lock:
            self._frame_callback = frame_callback

    def _normalize_frame(self, frame):
        with self._lock:
            if self._cached_raw_frame is frame:
                return self._cached_frame
        height, width = frame.shape[:2]
        normalized = (
            cv2.resize(frame, TARGET_SIZE, interpolation=cv2.INTER_AREA)
            if (width, height) != TARGET_SIZE else frame
        )
        with self._lock:
            self._cached_raw_frame = frame
            self._cached_frame = normalized
        return normalized

    def _handle_frame(self, frame):
        frame = self._normalize_frame(frame)
        with self._lock:
            callback = self._frame_callback
        if callback is not None:
            callback(frame)

    def get_latest_frame(self):
        receiver = self._receiver
        frame = receiver.latest_frame if receiver is not None else None
        return None if frame is None else self._normalize_frame(frame)

    @property
    def is_connected(self):
        receiver = self._receiver
        return receiver is not None and receiver.status.connected

    def current_status(self):
        if self._start_error:
            return "error", self._start_error
        receiver = self._receiver
        if receiver is None:
            return None
        status = receiver.status
        if status.error:
            return "error", f"Spout受信エラー: {status.error}"
        if status.connected:
            return "connected", f"Spout接続: {self._sender_name}"
        message = f"Spout送信待ち: {self._sender_name}"
        if status.senders:
            message += f"（検出: {', '.join(status.senders[:5])}）"
        return "waiting", message

    def take_status(self):
        status = self.current_status()
        if status == self._last_status:
            return None
        self._last_status = status
        return status
