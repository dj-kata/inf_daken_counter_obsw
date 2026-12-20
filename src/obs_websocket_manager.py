import time
import threading
import functools
from html import escape
from typing import Callable, Optional, List, Dict, Any
from PySide6.QtCore import QObject, Signal

import logging
from src.config import Config
from src.logger import get_logger
from src.theme import semantic_text_color
from src.funcs import load_ui_text
from src.direct_window_capture import DirectWindowCapture
from src.dxcam_window_capture import DxcamWindowCapture
from src.spout_capture import SpoutCapture
from src import performance as perf

logger = get_logger(__name__)

# obsws_pythonライブラリの接続エラートレースバックを抑制
logging.getLogger('obsws_python').setLevel(logging.CRITICAL)


def _require_connection(func):
    """OBS接続が必要なメソッド用デコレータ"""
    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        client = self._current_client()
        if client is None:
            logger.warning(f"OBS not connected (calling {func.__name__})")
            return None
        try:
            return func(self, client, *args, **kwargs)
        except Exception as e:
            logger.error(f"Failed to {func.__name__}: {e}")
            return None
    return wrapper

try:
    from obsws_python import ReqClient
    OBSWS_AVAILABLE = True
except ImportError:
    ReqClient = None
    OBSWS_AVAILABLE = False
    logger.warning("obsws_python not installed. Install with: pip install obsws-python")

class OBSWebSocketManager(QObject):
    """
    OBS WebSocket接続管理クラス（改善版）
    
    機能:
    - 自動再接続
    - 切断検出
    - 接続状態変化通知(Qtシグナル)
    - 監視対象ソース設定状態チェック
    """
    
    # Qtシグナル定義
    manual_reconnect_finished = Signal(bool)
    connection_changed = Signal(bool, str)  # (is_connected, message)
    
    def __init__(self):
        super().__init__()
        self.ui = None
        
        self.config: Optional[Config] = None
        self.client: Optional[ReqClient] = None
        self.is_connected = False
        
        # 再接続設定
        self.auto_reconnect = True  # 自動再接続を有効化
        self.reconnect_interval = 5.0  # 再接続試行間隔（秒）
        self.max_reconnect_attempts = 0  # 0=無限に再試行
        
        # 接続監視スレッド
        self.monitor_thread: Optional[threading.Thread] = None
        self.monitor_running = False
        self.stop_event = threading.Event()
        self._wake_monitor = threading.Event()
        self._state_lock = threading.RLock()
        self._attempt_lock = threading.Lock()
        self._generation = 0
        self._configured_target = None
        self._client_target = None
        self._client_generation = None
        self._manual_reconnect = False
        self._setup_reconnect = False
        
        # 画面サイズ設定
        self.picw = 1920
        self.pich = 1080
        self.screen = None
        self.direct_capture: Optional[Any] = None
        self.spout_capture = SpoutCapture()
        self._next_direct_capture_probe_at = 0.0

        # 起動時シーンコレクション切り替えフラグ（disconnect後にリセット）
        self._scene_collection_applied = False
    
    def set_config(self, config: Config):
        """設定をセット"""
        ui = load_ui_text(config)
        with self._state_lock:
            self.config = config
            self.ui = ui
            self._refresh_connection_target()
        if not self.is_spout_capture() and not self.spout_capture.stop(timeout=0):
            logger.warning("Spout停止未完了。設定変更を保留します")
            return False
        if self.is_direct_capture():
            capture_cls = self._direct_capture_class()
            if self.direct_capture is None or not isinstance(self.direct_capture, capture_cls):
                if self.direct_capture and hasattr(self.direct_capture, "close"):
                    self.direct_capture.close()
                self.direct_capture = capture_cls(config)
            else:
                self.direct_capture.set_config(config)
        elif self.direct_capture and hasattr(self.direct_capture, "close"):
            self.direct_capture.close()
            self.direct_capture = None

        if self.is_spout_capture():
            import os
            rate = os.getenv("INFDC_SPOUT_HZ")
            self.spout_capture.read_interval = (
                1 / int(rate) if rate in ("15", "20") and not config.enable_random_lane_analysis else 0.0
            )
            if not self.spout_capture.start(getattr(config, "spout_sender_name", "Spout_OBS_Filter")):
                return False
        self._next_direct_capture_probe_at = 0.0
        logger.info(f"OBS WebSocket config set: {config.websocket_host}:{config.websocket_port}")
        return True

    def is_direct_capture(self) -> bool:
        return bool(
            self.config
            and getattr(self.config, 'capture_method', 'direct_window_legacy')
            in ('direct_window', 'direct_window_legacy')
        )

    def is_spout_capture(self) -> bool:
        return bool(self.config and getattr(self.config, 'capture_method', '') == 'spout')

    def set_spout_frame_callback(self, frame_callback):
        self.spout_capture.set_frame_callback(frame_callback, with_metadata=True)

    def _direct_capture_class(self):
        if self.config and getattr(self.config, 'capture_method', 'direct_window_legacy') == 'direct_window_legacy':
            return DirectWindowCapture
        return DxcamWindowCapture

    def is_obs_control_enabled(self) -> bool:
        if not self.config or not getattr(self.config, "obs_websocket_enabled", True):
            return False
        return bool(getattr(self.config, 'obs_control_settings', []))

    def uses_obs_websocket(self) -> bool:
        """OBS WebSocket接続が必要な設定か。"""
        return bool(
            self.config
            and getattr(self.config, "obs_websocket_enabled", True)
            and (
                getattr(self.config, 'capture_method', 'direct_window_legacy') == 'obs_websocket'
                or self.is_obs_control_enabled()
            )
        )

    def is_capture_ready(self) -> bool:
        """メインループがキャプチャを試行してよい状態か。"""
        if not self.config or self.spout_capture.stopping:
            return False
        if self.is_direct_capture():
            return True
        if self.is_spout_capture():
            return self.spout_capture.get_latest_frame() is not None
        return self.is_connected and self.is_monitor_source_configured()
    
    def set_connection_settings(self, config, *, enabled, host, port, password, scene_collection=None):
        """OBS設定をまとめて反映し、進行中の旧設定の試行を無効化する。"""
        with self._state_lock:
            config.obs_websocket_enabled = enabled
            config.websocket_host = host
            config.websocket_port = port
            config.websocket_password = password
            if scene_collection is not None:
                config.obs_scene_collection = scene_collection
            self._refresh_connection_target()

    def _connection_target(self):
        config = self.config
        if config is None or not getattr(config, "obs_websocket_enabled", True):
            return None
        return (config.websocket_host, config.websocket_port, config.websocket_password)

    def _refresh_connection_target(self):
        target = self._connection_target()
        if target != self._configured_target:
            self._configured_target = target
            if target is None:
                self._setup_reconnect = False
            self._generation += 1
            self.is_connected = False
            self._scene_collection_applied = False
            self._wake_monitor.set()

    def _current_client(self):
        with self._state_lock:
            if (self.is_connected and not self.stop_event.is_set()
                    and self._client_generation == self._generation
                    and self._client_target == self._connection_target()):
                return self.client
            return None

    def _detach_client(self):
        """接続を公開状態から外す。呼び出し側がロック外で切断する。"""
        client = self.client
        self.client = None
        self._client_target = None
        self._client_generation = None
        self.is_connected = False
        return client

    @staticmethod
    def _close_client(client):
        if client is not None:
            try:
                client.disconnect()
            except Exception as e:
                logger.debug("OBS disconnect failed: %s", type(e).__name__)

    def _connection_attempt(self, *, force, background, expected_generation=None, report_failure=False):
        """候補を検証してから公開する。ネットワークI/O中は状態ロックを保持しない。"""
        if not self._attempt_lock.acquire(blocking=False):
            return "busy"
        candidate = None
        try:
            with self._state_lock:
                target = self._connection_target()
                generation = self._generation
                if (target is None or self.stop_event.is_set()
                        or (expected_generation is not None and generation != expected_generation)
                        or (not force and not self.uses_obs_websocket())):
                    return "stale"
                old_client = self._detach_client()
            self._close_client(old_client)

            host, port, password = target
            with self._state_lock:
                if not self._attempt_is_current(target, generation, force):
                    return "stale"
            try:
                candidate = ReqClient(host=host, port=port, password=password, timeout=5)
                with self._state_lock:
                    if not self._attempt_is_current(target, generation, force):
                        return "stale"
                candidate.get_version()
            except Exception as e:
                with self._state_lock:
                    if not self._attempt_is_current(target, generation, force):
                        return "stale"
                    if not background or report_failure:
                        self._emit_status(
                            f"{self.ui.obs.status_connection_failed}: {type(e).__name__}", False)
                    logger.debug("OBS WebSocket connection failed: %s", type(e).__name__)
                return "failed"

            with self._state_lock:
                if not self._attempt_is_current(target, generation, force):
                    return "stale"
                self.client, candidate = candidate, None
                self._client_target = target
                self._client_generation = generation
                self.is_connected = True
                label = self.ui.obs.status_reconnected if background else self.ui.obs.status_connected
                self._emit_status(f"{label} ({host}:{port})", True)

            self._apply_scene_collection()
            return "connected"
        finally:
            self._close_client(candidate)
            self._attempt_lock.release()

    def _attempt_is_current(self, target, generation, force):
        return (generation == self._generation and not self.stop_event.is_set()
                and target == self._connection_target()
                and (force or self.uses_obs_websocket()))

    def connect(self, force: bool = False):
        """起動時の接続。監視中の通常接続は監視側に任せる。"""
        target = self._connection_target()
        if target is None or (not force and not self.uses_obs_websocket()):
            if self.stop_monitor(timeout=0):
                with self._state_lock:
                    client = self._detach_client()
                self._close_client(client)
            capture_mode = self.ui.obs.websocket_disabled
            if self.is_spout_capture():
                capture_mode = "Spout取得モード"
            elif self.is_direct_capture():
                capture_mode = "直接取得モード"
            self._emit_status(capture_mode, False)
            return False

        if not OBSWS_AVAILABLE:
            self._emit_status("obsws_python がインストールされていません", False)
            return False

        with self._state_lock:
            if self.monitor_thread is not None and self.monitor_thread.is_alive():
                if not self.monitor_running and (force or self.auto_reconnect):
                    # 停止中のワーカーが残っていれば、新規作成せず最新設定で再開する。
                    self.start_monitor()
                return self._current_client() is not None
            self.stop_event.clear()
            if force:
                self._setup_reconnect = True

        result = self._connection_attempt(force=force, background=False)
        if result == "connected" or (result == "failed" and self.auto_reconnect):
            if not self.stop_event.is_set():
                self.start_monitor()
        return result == "connected"

    def request_reconnect(self):
        """画面からの手動接続も監視スレッドに任せ、試行を重複させない。"""
        with self._state_lock:
            if not OBSWS_AVAILABLE or self._connection_target() is None:
                return False
            self._generation += 1
            self.is_connected = False
            self._scene_collection_applied = False
            self._manual_reconnect = True
            self._setup_reconnect = True
            self.start_monitor()
            self._wake_monitor.set()
            return True

    def disconnect(self, timeout=0.1):
        """OBSから切断"""
        logger.info("Disconnecting from OBS WebSocket")
        if not self.stop_monitor(timeout=timeout):
            return False

        if not self.spout_capture.stop(timeout=0):
            return False
        if self.direct_capture and hasattr(self.direct_capture, "close"):
            self.direct_capture.close()

        with self._state_lock:
            client = self._detach_client()
            self._scene_collection_applied = False
        self._close_client(client)
        self._emit_status(self.ui.obs.status_disconnected, False)
        return True

    def start_monitor(self):
        """接続監視スレッドを開始"""
        with self._state_lock:
            self.monitor_running = True
            self.stop_event.clear()
            if self.monitor_thread is not None and self.monitor_thread.is_alive():
                self._wake_monitor.set()
                return
            self.monitor_thread = threading.Thread(
                target=self._monitor_connection, daemon=True, name="OBSMonitorThread")
            self.monitor_thread.start()
            logger.info("Connection monitor thread started")

    def stop_monitor(self, timeout=0.1):
        """接続監視スレッドを停止"""
        with self._state_lock:
            self.monitor_running = False
            self.stop_event.set()
            self._wake_monitor.set()
            self._generation += 1
            self.is_connected = False
            self._manual_reconnect = False
            self._setup_reconnect = False
            thread = self.monitor_thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=timeout)
            if thread.is_alive():
                logger.warning("OBS接続監視スレッドの停止を待機しています")
                return False
        with self._state_lock:
            if self.monitor_thread is thread:
                self.monitor_thread = None
        return not self._attempt_lock.locked()

    def is_monitor_stopped(self):
        with self._state_lock:
            return (not self._attempt_lock.locked()
                    and (self.monitor_thread is None or not self.monitor_thread.is_alive()))

    def _monitor_connection(self):
        consecutive_failures = 0
        observed_generation = None
        check_interval = 2.0
        while True:
            with self._state_lock:
                self._wake_monitor.clear()
                generation = self._generation
                if observed_generation != generation:
                    observed_generation = generation
                    consecutive_failures = 0
                current_client = self._current_client()
                obsolete_client = self._detach_client() if current_client is None else None
                stopping = not self.monitor_running or self.stop_event.is_set()
                manual = self._manual_reconnect
                setup = self._setup_reconnect
                retry = (OBSWS_AVAILABLE and self.auto_reconnect
                         and self._connection_target() is not None
                         and (setup or self.uses_obs_websocket()))
            self._close_client(obsolete_client)
            if stopping:
                # A request arriving while close() is running can reuse this worker.
                with self._state_lock:
                    if self.monitor_running and not self.stop_event.is_set():
                        continue
                    logger.info("Monitor thread terminated")
                    self.monitor_thread = None
                    return

            wait = check_interval
            if current_client is not None:
                try:
                    current_client.get_version()
                    consecutive_failures = 0
                except Exception as e:
                    with self._state_lock:
                        if self._current_client() is not current_client:
                            continue
                        self._detach_client()
                        self._emit_status(self.ui.obs.status_lost, False)
                    self._close_client(current_client)
                    logger.warning("OBS connection lost: %s", type(e).__name__)
                    consecutive_failures += 1
            elif manual or retry:
                limit = self.max_reconnect_attempts
                if not manual and limit > 0 and consecutive_failures >= limit:
                    with self._state_lock:
                        if generation == self._generation:
                            self._emit_status(f"{self.ui.obs.status_reconnect_failed}（{limit}回試行）", False)
                else:
                    with self._state_lock:
                        if generation != self._generation:
                            continue
                        self._emit_status(f"{self.ui.obs.status_reconnecting} ({consecutive_failures + 1}回目)", False)
                    result = self._connection_attempt(
                        force=manual or setup, background=True, expected_generation=generation,
                        report_failure=manual)
                    with self._state_lock:
                        if generation != self._generation:
                            continue
                        if manual and result != "busy":
                            self._manual_reconnect = False
                            if not self.stop_event.is_set():
                                self.manual_reconnect_finished.emit(result == "connected")
                    if result == "connected":
                        consecutive_failures = 0
                    elif result == "failed":
                        consecutive_failures += 1
                        wait = self.reconnect_interval
            self._wake_monitor.wait(wait)

    def _emit_status(self, message: str, is_connected: bool):
        """接続状態変化を通知"""
        self.is_connected = is_connected
        # logger.info(f"OBS status: {message} (connected={is_connected})")
        try:
            self.connection_changed.emit(is_connected, message)
        except: # アプリ終了時にエラーを吐かないようにする
            pass
    
    def is_monitor_source_configured(self) -> bool:
        """監視対象ソースが設定されているかチェック"""
        if not self.config or self.spout_capture.stopping:
            return False
        if self.is_direct_capture():
            return True
        if self.is_spout_capture():
            return True
        return bool(self.config.monitor_source_name and self.config.monitor_source_name.strip())
    
    def get_status(self) -> tuple[str, bool]:
        """
        現在のステータスを取得
        
        Returns:
            tuple[str, bool]: (ステータスメッセージ, 正常状態かどうか)
                正常状態 = OBS接続済み かつ 監視対象ソース設定済み
        """
        with self._state_lock:
            target = self._client_target if self._current_client() is not None else None
        if not self.config:
            return self.ui.obs.not_configured, False
        elif self.is_spout_capture() and not self.is_obs_control_enabled():
            spout_status, spout_ready = self._spout_capture_status()
            return f'{spout_status} / OBS制御: -', spout_ready
        elif self.is_spout_capture() and self.is_obs_control_enabled():
            spout_status, spout_ready = self._spout_capture_status()
            if target is None:
                return f'{spout_status} / OBS制御: {self._status_span("未接続", "error")}', False
            return f'{spout_status} / OBS制御: {self._status_span("接続中", "success")} ({target[0]}:{target[1]})', spout_ready
        elif self.is_direct_capture() and not self.is_obs_control_enabled():
            self._probe_direct_capture_if_needed()
            direct_status, direct_ready = self._direct_capture_status()
            return f'{direct_status} / OBS制御: -', direct_ready
        elif self.is_direct_capture() and self.is_obs_control_enabled():
            self._probe_direct_capture_if_needed()
            direct_status, direct_ready = self._direct_capture_status()
            if target is None:
                return f'{direct_status} / OBS制御: {self._status_span("未接続", "error")}', False
            return f'{direct_status} / OBS制御: {self._status_span("接続中", "success")} ({target[0]}:{target[1]})', direct_ready
        elif not getattr(self.config, "obs_websocket_enabled", True):
            return self.ui.obs.websocket_disabled, False
        elif not OBSWS_AVAILABLE:
            return "obsws_python がインストールされていません", False
        elif target is None:
            return f"OBS WebSocket: {self.ui.obs.not_connected}", False
        elif not self.is_monitor_source_configured():
            return f"OBS WebSocket: {self.ui.obs.no_source}", False
        else:
            return f"OBS WebSocket: {self.ui.obs.connected} ({target[0]}:{target[1]})", True

    def compact_status_message(self, status_message: str) -> str:
        """詳細な状態メッセージから、メイン画面では冗長な接続先を除く。"""
        if not self.config:
            return status_message

        compact_message = status_message
        if self.is_spout_capture():
            sender_name = escape(str(getattr(
                self.config, "spout_sender_name", "Spout_OBS_Filter"
            )))
            compact_message = compact_message.replace(f' ({sender_name})', '', 1)

        obs_destination = f' ({self.config.websocket_host}:{self.config.websocket_port})'
        return compact_message.replace(obs_destination, '', 1)

    def _spout_capture_status(self) -> tuple[str, bool]:
        error = self.spout_capture.dependency_error()
        if error:
            return f'Spout: {self._status_span(escape(error), "error")}', False

        sender_name = escape(str(getattr(self.config, "spout_sender_name", "Spout_OBS_Filter")))
        status = self.spout_capture.current_status()
        if status and status[0] == "error":
            return f'Spout: {self._status_span(escape(status[1]), "error")}', False
        if self.spout_capture.is_connected and self.spout_capture.get_latest_frame() is not None:
            return f'Spout: {self._status_span("接続中", "success")} ({sender_name})', True
        return f'Spout: {self._status_span("送信待ち", "info")} ({sender_name})', False

    def _direct_capture_status(self) -> tuple[str, bool]:
        error = self.direct_capture.last_error if self.direct_capture else ""
        if error:
            if self.direct_capture and self.direct_capture.is_waiting_for_target():
                return f'{self._direct_capture_label()}: {self._status_span("ゲーム起動待ち", "info")} ({escape(error)})', False
            return f'{self._direct_capture_label()}: {self._status_span(escape(error), "error")}', False
        if not self.direct_capture or not self.direct_capture.has_successful_frame:
            return f'{self._direct_capture_label()}: {self._status_span("未確認", "info")}', False
        return f'{self._direct_capture_label()}: {self._status_span("OK", "success")}', True

    @staticmethod
    def _status_span(text: str, kind: str) -> str:
        return f'<span style="color:{semantic_text_color(kind)};">{text}</span>'

    def _direct_capture_label(self) -> str:
        return '直接取得'

    def _probe_direct_capture_if_needed(self):
        if not self.direct_capture:
            return
        if self.direct_capture.has_successful_frame:
            return

        now = time.monotonic()
        if self.direct_capture.last_error and not self.direct_capture.is_waiting_for_target():
            return
        if now < self._next_direct_capture_probe_at:
            return

        self._next_direct_capture_probe_at = now + 3.0
        self.direct_capture.clear_pending_error()
        self.screenshot()
    
    def get_detailed_status(self) -> Dict[str, Any]:
        """
        詳細なステータス情報を取得
        
        Returns:
            dict: {
                'is_connected': bool,  # OBS接続状態
                'is_source_configured': bool,  # 監視対象ソース設定状態
                'is_ready': bool,  # 両方が正常
                'message': str  # ステータスメッセージ
            }
        """
        message, is_ready = self.get_status()
        return {
            'is_connected': self.is_connected,
            'is_source_configured': self.is_monitor_source_configured(),
            'is_ready': is_ready,
            'message': message
        }
    
    @_require_connection
    def send_command(self, client, command_name: str, **kwargs):
        """
        OBSにコマンドを送信（汎用メソッド）

        Args:
            command_name: 実行するコマンド名
            **kwargs: コマンドのパラメータ

        Returns:
            コマンドの実行結果、またはエラー時はNone
        """
        method = getattr(client, command_name)
        result = method(**kwargs)
        logger.debug(f"OBS command executed: {command_name}")
        return result
    
    @_require_connection
    def get_scene_list(self, client) -> List[Dict]:
        """シーン一覧を取得"""
        res = client.get_scene_list()
        return res.scenes

    @_require_connection
    def get_scene_collection_list(self, client) -> List[str]:
        """シーンコレクション一覧を取得"""
        res = client.get_scene_collection_list()
        return res.scene_collections

    @_require_connection
    def set_scene_collection(self, client, name: str) -> bool:
        """シーンコレクションを切り替え"""
        client.set_current_scene_collection(name)
        logger.info(f"シーンコレクションを切り替えました: {name}")
        return True

    def _apply_scene_collection(self):
        """現在の接続にだけ起動時シーンコレクションを適用する。"""
        with self._state_lock:
            client = self._current_client()
            if client is None or self._scene_collection_applied:
                return
            name = self.config.obs_scene_collection
            if not name:
                return
        try:
            client.set_current_scene_collection(name)
        except Exception as e:
            logger.error("起動時シーンコレクション切り替えエラー: %s", type(e).__name__)
        else:
            with self._state_lock:
                if self._current_client() is client:
                    self._scene_collection_applied = True
            logger.info("起動時シーンコレクション適用: %s", name)

    @_require_connection
    def get_source_list(self, client, scene: str) -> List[str]:
        """指定シーンのソース一覧を取得"""
        ret = []
        allitem = client.get_scene_item_list(scene).scene_items
        for x in allitem:
            if x['isGroup']:
                grp = client.get_group_scene_item_list(x['sourceName']).scene_items
                for y in grp:
                    ret.append(y['sourceName'])
            ret.append(x['sourceName'])
        ret.reverse()
        return ret

    @_require_connection
    def change_scene(self, client, name: str):
        """シーンを変更"""
        client.set_current_program_scene(name)
        return True

    @_require_connection
    def change_text(self, client, source: str, text: str):
        """テキストソースを変更"""
        client.set_input_settings(source, {'text': text}, True)
        return True
    
    @perf.timed
    def screenshot(self):
        """設定された方式のキャプチャをself.screenに格納"""
        import os

        if self.is_spout_capture():
            from src.infnotebook_compat import np_image_to_screen

            if perf.enabled:
                frame, generation, seq, completed = self.spout_capture.latest_sample()
                if frame is not None:
                    repeated = getattr(self, "_last_sample", None) == (generation, seq)
                    perf.finish("frame.reused" if repeated else "frame.new", completed)
                    self._last_sample = (generation, seq)
            else:
                frame = self.spout_capture.get_latest_frame()
            self.screen = np_image_to_screen(frame, "spout_capture.png") if frame is not None else None
            return

        if self.is_direct_capture():
            from src.infnotebook_compat import pil_image_to_screen

            if self.direct_capture is None:
                self.direct_capture = self._direct_capture_class()(self.config)
            if hasattr(self.direct_capture, "read_screen"):
                self.screen = self.direct_capture.read_screen()
                return

            image = self.direct_capture.read_frame()
            self.screen = pil_image_to_screen(image) if image is not None else None
            return

        from src.infnotebook_compat import open_screenimage
        
        os.makedirs('out', exist_ok=True)
        dst = os.path.abspath('out/capture.png')
        
        try:
            if self.save_screenshot_dst(self.config.monitor_source_name, dst):
                self.screen = open_screenimage(dst)
            else:
                self.screen = None
        except Exception as e:
            # logger.error(f"Screenshot failed: {e}")
            self.screen = None
    
    @_require_connection
    def save_screenshot_dst(self, client, source: str, dst: str, disable_wh:bool=False) -> bool:
        """スクリーンショットを保存"""
        if disable_wh:
            picw = None
            pich = None
        else:
            picw = self.picw
            pich = self.pich
        client.save_source_screenshot(
            source, 'png', dst,
            picw, pich, 100
        )
        return True

    @_require_connection
    def enable_source(self, client, scenename: str, sourceid: int):
        """ソースを有効化"""
        client.set_scene_item_enabled(scenename, sourceid, enabled=True)
        return True

    @_require_connection
    def disable_source(self, client, scenename: str, sourceid: int):
        """ソースを無効化"""
        client.set_scene_item_enabled(scenename, sourceid, enabled=False)
        return True

    @_require_connection
    def search_itemid(self, client, scene: str, target: str) -> tuple[str, Optional[int]]:
        """ソースのIDを検索"""
        ret = scene, None
        allitem = client.get_scene_item_list(scene).scene_items
        for x in allitem:
            if x['sourceName'] == target:
                ret = scene, x['sceneItemId']
            if x['isGroup']:
                grp = client.get_group_scene_item_list(x['sourceName']).scene_items
                for y in grp:
                    if y['sourceName'] == target:
                        ret = x['sourceName'], y['sceneItemId']
        return ret
    
# メイン関数（テスト用）
if __name__ == "__main__":
    # テスト用のダミー設定
    class DummyConfig:
        def __init__(self):
            self.websocket_host = "localhost"
            self.websocket_port = 4455
            self.websocket_password = ""
            self.enable_register_conditions = True
    
    # テスト用のダミーOBSマネージャー
    class DummyOBSManager:
        def __init__(self):
            self.is_connected = False
        
        def get_scene_list(self):
            return None
        
        def send_command(self, command, **kwargs):
            return None
    
    root = tk.Tk()
    root.withdraw()  # メインウィンドウを非表示
    
    config = DummyConfig()
    obs_manager = DummyOBSManager()
    control_window = OBSControlWindow(root, obs_manager, config)
    
    root.mainloop()
