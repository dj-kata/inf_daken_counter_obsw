"""
IIDX Helper - メインプログラム
OBS連携による自動リザルト保存アプリケーション
"""

import sys
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QHBoxLayout,
    QRadioButton,
    QVBoxLayout,
)
from PySide6.QtCore import QThread,QTimer,Qt,Signal
import traceback
import datetime
from dataclasses import dataclass
from pathlib import Path
import webbrowser, urllib
import copy
import time
import os
import threading
import json

try:
    import keyboard
    KEYBOARD_AVAILABLE = True
except ImportError:
    KEYBOARD_AVAILABLE = False
    print("警告: keyboardライブラリがインストールされていません。グローバルホットキーは無効です。")
    print("有効にするには: pip install keyboard")

from src.config import Config
from src.classes import average_release, config_modify_rivalarea, detect_mode, play_style, difficulty, clear_lamp
from src.developer_api_state import (
    CAPTURE_CONTINUITY_SECONDS, FRAME_TIMEOUT, RESULT_RESUME_SECONDS, capture_continues,
)
from src.funcs import *
from src.obs_websocket_manager import OBSWebSocketManager
from src.songinfo import SongDatabase, download_latest_songinfo
from src.screen_reader import ScreenReader
from src.result import OneResult, DetailedResult, bpim2_savecache
from src.result_database import ResultDatabase
from src.result_stats_writer import ResultStatsWriter
from src.result_rival_images import Placement, RivalImage, match_rival_images, paste_rival_images
from src.rival_data import RivalManager
from src.logger import get_logger
from src import performance as perf

logger = get_logger('notes_counter')

from src.config_dialog import ConfigDialog
from src.account_dialog import AccountManagerDialog
from src.obs_dialog import OBSControlDialog
from src.main_window import MainWindowUI
from src.storage import StorageAccessor
from src.update import GitHubUpdater
from src.random_lane_analysis import RandomLaneAnalysis
from src.voice_guidance import VoiceGuidance
from src.game_overlay import GameOverlay
from src.html_catalog import application_root
from src.html_server import HtmlCatalogHTTPServer
from src.official_csv_import import (
    OfficialCsvImporter,
    parse_official_csv,
    read_official_csv_file,
)
from src.otoge_input_viewer_client import OtogeInputViewerClient
from src.single_instance import SingleInstanceLock
from src.theme import apply_application_theme, semantic_text_color

from src.infnotebook_resources import update_and_reload

PLAYBOOK_URL = "https://infinitas-playbook-beta.pages.dev"

try:
    with open('version.txt', 'r') as f:
        tmp = f.readline()
        print(tmp)
        SWVER = tmp.strip()[2:] if tmp.startswith('v') else tmp.strip()
except Exception:
    SWVER = "0.0.0"


def create_updater(include_prerelease_updates=False):
    return GitHubUpdater(
        github_author='dj-kata',
        github_repo='inf_daken_counter_obsw',
        zipfile_basename='inf_daken_counter',
        current_version=SWVER,
        main_exe_name="notes_counter.exe",
        updator_exe_name="notes_counter.exe",
        include_prerelease_updates=include_prerelease_updates,
    )


class MusicSelectScoreImportDialog(QDialog):
    """選曲画面から認識したスコアを確認して手動登録するダイアログ"""

    CHART_CANDIDATES = ["SPB", "SPN", "SPH", "SPA", "SPL", "DPN", "DPH", "DPA", "DPL"]

    def __init__(self, ui, result: OneResult, parent=None):
        super().__init__(parent)
        self.ui = ui
        self.setWindowTitle(self.ui.manual_music_select_import.title)

        layout = QVBoxLayout()
        self.setLayout(layout)

        form_layout = QFormLayout()
        layout.addLayout(form_layout)

        self.title_edit = QLineEdit(result.title or "")
        form_layout.addRow(self.ui.manual_music_select_import.recognized_title, self.title_edit)

        self.chart_combo = QComboBox()
        self.chart_combo.setEditable(True)
        self.chart_combo.addItems(self.CHART_CANDIDATES)
        chart_name = get_chart_name(result.play_style, result.difficulty)
        if chart_name:
            index = self.chart_combo.findText(chart_name)
            if index >= 0:
                self.chart_combo.setCurrentIndex(index)
            else:
                self.chart_combo.setEditText(chart_name)
        form_layout.addRow(self.ui.manual_music_select_import.recognized_chart, self.chart_combo)

        lamp_text = str(result.lamp) if result.lamp else ""
        form_layout.addRow(self.ui.manual_music_select_import.recognized_lamp, QLineEdit(lamp_text))
        score_text = "" if result.score is None else str(result.score)
        form_layout.addRow(self.ui.manual_music_select_import.recognized_score, QLineEdit(score_text))
        bp_text = "" if result.bp is None else str(result.bp)
        form_layout.addRow(self.ui.manual_music_select_import.recognized_bp, QLineEdit(bp_text))

        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.button(QDialogButtonBox.Ok).setText(self.ui.manual_music_select_import.register)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

        # ランプ/スコア/BPは確認用なので編集不可にする
        for row in range(2, 5):
            widget = form_layout.itemAt(row, QFormLayout.FieldRole).widget()
            widget.setReadOnly(True)

    @property
    def edited_title(self) -> str:
        return self.title_edit.text().strip()

    @property
    def edited_chart(self) -> str:
        return self.chart_combo.currentText().strip()


class OfficialCsvTextEdit(QPlainTextEdit):
    """貼り付けに加えてローカルCSVのドロップを受け付ける入力欄。"""

    file_read_failed = Signal(str)

    def insertFromMimeData(self, source):
        urls = source.urls() if source.hasUrls() else []
        if len(urls) == 1 and urls[0].isLocalFile():
            path = Path(urls[0].toLocalFile())
            if path.suffix.lower() == ".csv":
                try:
                    self.setPlainText(read_official_csv_file(path))
                except (OSError, UnicodeError) as error:
                    self.file_read_failed.emit(str(error))
                return
        super().insertFromMimeData(source)


class OfficialCsvImportDialog(QDialog):
    """公式サイトのCSVを貼り付けるダイアログ。"""

    def __init__(self, ui, initial_style="SP", parent=None):
        super().__init__(parent)
        self.ui = ui
        self.setWindowTitle(ui.official_csv_import.title)
        self.resize(500, 360)

        layout = QVBoxLayout(self)
        description = QLabel(ui.official_csv_import.description)
        description.setWordWrap(True)
        layout.addWidget(description)

        form_layout = QFormLayout()
        style_layout = QHBoxLayout()
        self.style_button_group = QButtonGroup(self)
        self.style_sp_radio = QRadioButton("SP")
        self.style_dp_radio = QRadioButton("DP")
        self.style_button_group.addButton(self.style_sp_radio, 0)
        self.style_button_group.addButton(self.style_dp_radio, 1)
        style_layout.addWidget(self.style_sp_radio)
        style_layout.addWidget(self.style_dp_radio)
        style_layout.addStretch()
        if str(initial_style).upper() == "DP":
            self.style_dp_radio.setChecked(True)
        else:
            self.style_sp_radio.setChecked(True)
        form_layout.addRow(ui.official_csv_import.play_style, style_layout)
        layout.addLayout(form_layout)

        layout.addWidget(QLabel(ui.official_csv_import.csv_text))
        self.csv_edit = OfficialCsvTextEdit()
        self.csv_edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.csv_edit.file_read_failed.connect(self._show_file_read_error)
        layout.addWidget(self.csv_edit, 1)

        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.button(QDialogButtonBox.Ok).setText(ui.official_csv_import.import_button)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    @property
    def selected_style(self) -> play_style:
        return play_style.dp if self.style_dp_radio.isChecked() else play_style.sp

    @property
    def selected_style_name(self) -> str:
        return "DP" if self.style_dp_radio.isChecked() else "SP"

    @property
    def csv_text(self) -> str:
        return self.csv_edit.toPlainText()

    def _show_file_read_error(self, message):
        QMessageBox.warning(
            self,
            self.ui.official_csv_import.parse_error_title,
            self.ui.official_csv_import.file_read_error.format(message=message),
        )


class OfficialCsvCorrectionDialog(QDialog):
    """公式値を超える保存済みベストと削除件数を一覧表示する。"""

    def __init__(self, ui, corrections, total_logs, parent=None):
        super().__init__(parent)
        self.setWindowTitle(ui.official_csv_import.correction_title)
        self.resize(900, 500)

        layout = QVBoxLayout(self)
        message = QLabel(
            ui.official_csv_import.correction_message.format(
                charts=len(corrections), logs=total_logs
            )
        )
        message.setWordWrap(True)
        layout.addWidget(message)

        table = QTableWidget(len(corrections), 4)
        table.setHorizontalHeaderLabels(
            [
                ui.official_csv_import.correction_chart,
                ui.official_csv_import.correction_saved,
                ui.official_csv_import.correction_official,
                ui.official_csv_import.correction_logs,
            ]
        )
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setAlternatingRowColors(True)
        for row, correction in enumerate(corrections):
            chart = get_chart_name(correction.style, correction.difficulty)
            saved_bp = "---" if correction.saved_bp is None else str(correction.saved_bp)
            official_bp = "---" if correction.official_bp is None else str(correction.official_bp)
            table.setItem(row, 0, QTableWidgetItem(f"{correction.title} ({chart})"))
            table.setItem(
                row,
                1,
                QTableWidgetItem(
                    ui.official_csv_import.best_format.format(
                        score=correction.saved_score,
                        bp=saved_bp,
                        lamp=str(correction.saved_lamp),
                    )
                ),
            )
            table.setItem(
                row,
                2,
                QTableWidgetItem(
                    ui.official_csv_import.best_format.format(
                        score=correction.official_score,
                        bp=official_bp,
                        lamp=str(correction.official_lamp),
                    )
                ),
            )
            table.setItem(row, 3, QTableWidgetItem(str(correction.delete_count)))
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 4):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        layout.addWidget(table, 1)

        button_box = QDialogButtonBox(QDialogButtonBox.Yes | QDialogButtonBox.No)
        button_box.button(QDialogButtonBox.Yes).setText(ui.dialog.yes)
        button_box.button(QDialogButtonBox.No).setText(ui.dialog.no)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)


class OfficialCsvImportWorker(QThread):
    """公式CSVの登録処理をバックグラウンドで実行する。"""

    progress = Signal(int, int)
    completed = Signal(object)
    error = Signal(str)

    def __init__(self, importer, plan, parent=None):
        super().__init__(parent)
        self.importer = importer
        self.plan = plan

    def run(self):
        try:
            result = self.importer.apply(self.plan, self.progress.emit)
            self.completed.emit(result)
        except Exception as e:
            logger.error(f"公式CSVインポートエラー: {traceback.format_exc()}")
            self.error.emit(str(e))


@dataclass(frozen=True)
class ImageSaveRequest:
    """描画用の情報と、画像パスを書き戻す元のレコードを分けて保持する。"""
    filename: str
    directory: Path
    row: OneResult | None
    detail: DetailedResult | None
    cache_only: bool
    skip_save: bool
    write_statistics: bool
    katate: bool
    sp11: bool
    release: average_release | None
    rival_mode: config_modify_rivalarea
    placements: tuple[Placement, ...]


class MainWindow(MainWindowUI):
    """メインウィンドウクラス - 制御ロジックを担当"""
    songinfo_update_finished = Signal(bool, str)
    save_image_requested = Signal()
    manual_music_select_import_requested = Signal()
    bpim2_fetch_finished = Signal(object, object, object)
    
    def __init__(self, config=None, updater=None, resource_stop=None):
        # 設定とデータベースの初期化
        self.config = config or Config()
        self.updater = updater or create_updater(
            self.config.include_prerelease_updates
        )
        super().__init__(self.config)
        self.html_catalog_server = HtmlCatalogHTTPServer(application_root())
        self.html_catalog_server_port = self.html_catalog_server.start(
            self.config.obs_template_port
        )
        self.save_image_requested.connect(self.save_image)
        self.manual_music_select_import_requested.connect(self.manual_music_select_import)
        self.bpim2_fetch_finished.connect(self.on_bpim2_fetch_finished)
        self.song_database = SongDatabase()
        self.result_database = ResultDatabase(
            config=self.config,
            storage_path=self.config.account_database_path(),
            legacy_pickle_path=self.config.account_playlog_path(),
        )
        self.rival_manager = RivalManager(
            parent=self,
            database=self.result_database.database,
            legacy_cache_path=self.config.account_rival_cache_path(),
        )
        self.result_database.rival_manager = self.rival_manager
        self.rival_images = RivalImage.load_all(self.config.selected_account)
        self._broadcast_rival_images = []
        self.screen_reader = ScreenReader(warm_result_hash=True)
        self.songinfo_update_finished.connect(self.on_songinfo_update_finished)
        
        # OBS接続マネージャーの初期化
        self.obs_manager = OBSWebSocketManager()
        self.obs_manager.set_config(self.config)

        # 接続状態変化のシグナルを接続
        self.obs_manager.connection_changed.connect(self.on_obs_connection_changed)

        self.voice_guidance = VoiceGuidance(self.config)
        self.otoge_input_viewer_client = OtogeInputViewerClient()
        self._pending_average_release = None
        self._active_imports = set()
        self._switching_account = False
        self._closing = False
        self._resource_stop = resource_stop if resource_stop is not None else threading.Event()
        self._shutdown_complete = False
        self._playbook_open_attempted = False
        self._waiting_for_capture = False
        self._shutdown_pending = {}
        self._shutdown_pool = None
        self.songinfo_update_thread = None
        self.shutdown_retry_timer = None
        self._voice_obs_startup_checked = False
        self.random_lane_analysis = RandomLaneAnalysis(
            state_callback=self._on_random_lane_state,
            enabled=self.config.enable_random_lane_analysis,
            detection_bands=self.config.random_lane_detection_bands,
            template_folder=self.config.random_lane_template_folder,
        )
        self.obs_manager.set_spout_frame_callback(self._process_random_lane_spout_frame)
        self._previous_tick = 0
        self._recognizing = False

        # その他
        self.result_stats_writer = ResultStatsWriter()
        '''起動時刻を覚えておく'''

        # アプリケーション状態
        self.current_mode = detect_mode.init
        self._start_time = int(datetime.datetime.now().timestamp())
        self.result_database.app_start_time = self._start_time
        self.today_judge = Judge()
        '''本日のプレーの判定内訳'''
        self.current_judge = Judge()
        '''このプレーの判定内訳'''
        self.set_today_judge()
        self.result_timestamp = 0
        self.today_keystroke_count = 0
        self.play_count = 0
        self.last_saved_song = "---"
        self.result_pre = None # 1つ前の認識結果
        self.current_option = None
        '''最後に設定したオプション'''
        self.last_play_mode = None
        '''現在のプレーモード。playの先頭でセットし、その後の検出で使用。'''
        self._last_import = None
        self._select_retry = None
        self._bpim2_requests = {}
        self._pending_images = {}
        self._bpim2_retries = {}
        '''BPIM2取得中の譜面キー。選曲画面で同じ曲を連打しないためのガード。'''
        self._pending_select_bpim2_args = None
        '''選曲画面でカーソル停止待ち中の譜面キー。'''
        self._scheduled_select_bpim2_args = None
        '''現在タイマーに積まれている選曲画面BPI取得キー。'''
        self._select_overlay_data = {}
        '''選曲画面で認識した譜面のオーバーレイ表示用データ。'''
        self._runtime_state_file = Path("runtime_state.json")
        self._result_screen_handled = False
        '''同じリザルト画面滞在中の重複保存を防ぐ永続ガード。'''
        self._load_runtime_state()
        
        # HTMLを更新しておく
        self.result_database.broadcast_today_updates_data(self.start_time_with_offset)
        self.result_database.broadcast_graph_data(self.start_time_with_offset)
        self.result_database.broadcast_today_stats_data(self.start_time_with_offset)
        self.result_database.broadcast_option_data(self.current_option)

        # UI初期化
        self.init_ui()
        self._pending_saves = {}
        self._play_sequence = 0
        self._finished_play = None
        self._developer_api_server = None
        self._developer_api_state = None
        self._developer_api_restart_pending = False
        self._configure_developer_api()
        self._retry_action = self.menuBar().addAction("未保存の記録を再試行")
        self._retry_action.setVisible(False)
        self._retry_action.triggered.connect(self._retry_saves)
        self.game_overlay = GameOverlay(
            self.config,
            error_callback=lambda: self.statusBar().showMessage(self.ui.overlay.load_error, 10000),
        )
        # 最前面表示
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.config.keep_on_top)
        
        # OBS接続
        self.obs_manager.connect()
        
        # v2からの引き継ぎ確認（OBS設定チェックより先に実行）
        QTimer.singleShot(500, self.check_startup_migration)

        # 曲情報DBを起動後にバックグラウンド更新し、完了次第反映
        QTimer.singleShot(0, self.start_songinfo_update)

        # OBS設定チェックと警告表示（接続試行後に少し待ってからチェック）
        QTimer.singleShot(1000, self.check_obs_configuration)
        
        # アプリ起動時のOBS処理
        self.execute_obs_triggers('app_start')

        # 通常の画面認識は100ms周期。RANDOM配置認識用フレームはSpout側で受信する。
        self.main_timer = QTimer()
        self.main_timer.timeout.connect(self.main_loop)
        self._update_main_timer_interval()
        
        # 表示更新タイマー（500ms間隔）
        self.display_timer = QTimer()
        self.display_timer.timeout.connect(self.update_display)
        self.display_timer.timeout.connect(self.update_voice_warning)
        self.display_timer.timeout.connect(self._update_voice_obs_errors)
        self.display_timer.timeout.connect(self._poll_random_lane_spout_status)
        self.display_timer.timeout.connect(self.update_game_overlay)
        self._refresh_mobile_score_url()
        self.display_timer.start(500)

        # 選曲画面BPI取得はカーソルが一定時間止まってから実行する
        self.select_bpim2_timer = QTimer()
        self.select_bpim2_timer.setSingleShot(True)
        self.select_bpim2_timer.timeout.connect(self.fetch_pending_select_bpim2)
        
        # グローバルホットキーの登録
        self.setup_global_hotkeys()

        # ライバルデータ: キャッシュから即座に読み込み → バックグラウンドで最新を取得
        if self.config.rivals:
            self.rival_manager.load_cache()
            self.rival_manager.start_fetch(self.config.rivals)

        self.voice_guidance.announce("startup", "打鍵カウンタを起動しました")
        self.update_voice_warning()
        logger.info("アプリケーション起動完了")

    def _configure_developer_api(self):
        """Settings apply without blocking the Qt event loop or changing existing servers."""
        if getattr(self, "_closing", False):
            return
        server = self.__dict__.get("_developer_api_server")
        enabled = getattr(self.config, "enable_developer_api", False) is True
        port = getattr(self.config, "developer_api_port", 8769)
        if server is not None:
            if enabled and port == getattr(self, "_developer_api_port", None) and self._developer_api_state:
                return
            self._developer_api_state = None
            if not server.stop(timeout=0):
                if enabled and not self._developer_api_restart_pending:
                    self._developer_api_restart_pending = True
                    QTimer.singleShot(25, self._retry_developer_api_config)
                return
            self._developer_api_server = None
        if enabled:
            try:
                from src.developer_api_state import DeveloperApiState
                from src.developer_api_transport import DeveloperApiServer

                server = DeveloperApiServer(port)
                state = DeveloperApiState(server)
                server.start(state.initial())
                self._developer_api_server = server
                self._developer_api_state = state
                self._developer_api_port = port
            except Exception:
                logger.exception("Developer API startup failed")

    def _retry_developer_api_config(self):
        self._developer_api_restart_pending = False
        self._configure_developer_api()

    def change_html_catalog_port(self, port: int) -> bool:
        """OBSテンプレート配信用HTTPサーバーを指定ポートへ切り替える。"""
        port = int(port)
        if self.html_catalog_server.port == port:
            self.config.obs_template_port = port
            self.config.save_config()
            self.html_catalog_server_port = port
            return True

        replacement = HtmlCatalogHTTPServer(application_root())
        if replacement.start(port) is None:
            return False

        previous = self.html_catalog_server
        self.html_catalog_server = replacement
        self.html_catalog_server_port = port
        self.config.obs_template_port = port
        self.config.save_config()
        previous.stop()
        return True

    def start_songinfo_update(self):
        """songinfo.infdcの更新をバックグラウンドで開始"""
        if self.songinfo_update_thread and self.songinfo_update_thread.is_alive():
            return
        self.songinfo_update_thread = threading.Thread(
            target=self._download_songinfo_update,
            name="songinfo-update",
            daemon=True,
        )
        self.songinfo_update_thread.start()

    def _download_songinfo_update(self):
        try:
            count = download_latest_songinfo()
            self.songinfo_update_finished.emit(
                True, f"曲情報DBを更新しました ({count}譜面)"
            )
        except Exception:
            logger.error(f"曲情報DB更新エラー: {traceback.format_exc()}")
            self.songinfo_update_finished.emit(False, "曲情報DBの更新に失敗しました")

    def on_songinfo_update_finished(self, success: bool, message: str):
        """DL済みの曲情報DBを即座に再読込し、表示データへ反映"""
        if self._closing:
            logger.info("終了処理中のため曲情報DB更新の反映を省略しました")
            return
        if success:
            self.song_database.load()
            self.result_database.song_database.load()
            self.screen_reader.songinfo.load()
            self.result_database.broadcast_today_updates_data(self.start_time_with_offset)
            self.result_database.broadcast_today_stats_data(self.start_time_with_offset)
            if self.result_pre and self.result_pre.chart_id:
                option = self.result_pre.option
                self.result_database.broadcast_history_cursong_data(
                    title=self.result_pre.title,
                    style=self.result_pre.play_style,
                    difficulty=self.result_pre.difficulty,
                    battle=option.battle if option else None,
                    playspeed=self.result_pre.playspeed,
                )
            if self.score_viewer:
                self.score_viewer.refresh_data()
            logger.info(message)
        else:
            logger.warning(message)
        self.statusBar().showMessage(message, 3000)

    @property
    def start_time(self) -> int:
        '''起動時刻(read only)'''
        return self._start_time

    @property
    def start_time_with_offset(self) -> int:
        '''オフセット込みの起動時間'''
        return self._start_time - self.config.autoload_offset * 3600
    
    def check_obs_configuration(self):
        """OBS設定をチェックし、問題があれば警告ダイアログを表示"""
        self._voice_obs_startup_checked = True
        self._update_voice_obs_errors(startup=True)
        if not self.obs_manager.uses_obs_websocket():
            return

        status = self.obs_manager.get_detailed_status()
        
        warnings = []

        # TODO 英語化
        
        # OBS WebSocket接続チェック
        if not status['is_connected']:
            warnings.append("• OBS WebSocketに接続できていません")
        
        # 監視対象ソース設定チェック
        if not self.obs_manager.is_direct_capture() and not status['is_source_configured']:
            warnings.append("• 監視対象ソースが設定されていません")
        
        # 警告がある場合はダイアログを表示
        if warnings:
            warning_message = "OBS設定に問題があります:\n\n" + "\n".join(warnings)
            warning_message += "\n\nOBSが起動していること及び、本アプリの設定を確認してください。"
            warning_message += "\n(メニュー: ファイル → OBS制御設定)"
            
            msg_box = QMessageBox(self)
            msg_box.setIcon(QMessageBox.Warning)
            msg_box.setWindowTitle("OBS設定の警告")
            msg_box.setText(warning_message)
            msg_box.setStandardButtons(QMessageBox.Ok)
            msg_box.exec()
            
            logger.warning(f"OBS configuration warning: {warnings}")

    def check_startup_migration(self):
        """起動時にv2からの引き継ぎが必要か確認し、ダイアログを表示する"""
        if not Path('settings.json').exists() or self.config.v2_config_imported:
            return

        # メジャーアップデートの通知
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Information)
        msg_box.setWindowTitle(self.ui.window.major_update_title)
        msg_box.setText(self.ui.message.major_update)
        msg_box.setStandardButtons(QMessageBox.Ok)
        msg_box.exec()

        # v2設定インポートの確認
        reply = QMessageBox.question(
            self,
            self.ui.window.import_v2_config_title,
            self.ui.message.ask_import_v2_config,
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.import_v2_config()

    def import_v2_config(self):
        """v2のsettings.jsonからself.configに設定をインポートする (スケルトン)"""
        with open('settings.json', 'r') as f:
            import json
            v2_settings:dict = json.load(f)
        self.config.websocket_host = v2_settings['host'] if 'host' in v2_settings else self.config.websocket_host
        self.config.websocket_port = int(v2_settings['port']) if 'port' in v2_settings else self.config.websocket_port
        self.config.websocket_password = v2_settings['passwd'] if 'passwd' in v2_settings else self.config.websocket_password
        self.config.monitor_source_name = v2_settings['obs_source'] if 'obs_source' in v2_settings else self.config.monitor_source_name
        self.config.image_save_path = v2_settings['autosave_dir'] if 'autosave_dir' in v2_settings else self.config.image_save_path
        self.config.modify_rivalarea_mode = config_modify_rivalarea.mosaic if v2_settings.get('autosave_mosaic', False) else self.config.modify_rivalarea_mode
        self.config.enable_autotweet = v2_settings['tweet_on_exit'] if 'tweet_on_exit' in v2_settings else self.config.enable_autotweet
        self.config.autosave_image_mode = config_autosave_image.all if v2_settings.get('autosave_always', False) else self.config.autosave_image_mode
        self.config.obs_scene_collection = v2_settings['scene_collection'] if 'scene_collection' in v2_settings else self.config.obs_scene_collection
        self.config.v2_config_imported = True
        self.config.save_config()

        QMessageBox.information(
            self,
            self.ui.window.import_v2_config_title,
            self.ui.message.notify_rename_v2_config,
        )

    def current_result_image(self):
        """保存・加工やファイルからのログ取り込みを経ていない直近の取得画像。"""
        if self.current_mode != detect_mode.result or not self.obs_manager.is_capture_ready():
            return None
        return getattr(self.obs_manager.screen, 'original', None)

    def open_config_dialog(self):
        """設定ダイアログを開く"""
        old_rivals = copy.deepcopy(self.config.rivals)
        dialog = ConfigDialog(self.config, self.result_database, self.screen_reader, self,
                              live_result=self.current_result_image)
        if dialog.exec():
            # 設定が保存された場合、全てのクラスに設定を反映
            self.update_all_configs()
            # ライバル設定が変更された場合は再取得
            if self.config.rivals != old_rivals:
                self.rival_manager.start_fetch(self.config.rivals)
            logger.info("設定を更新しました")
            self.statusBar().showMessage("設定を更新しました", 3000)

    def manage_accounts(self):
        """アカウントの登録・編集画面を開く。"""
        dialog = AccountManagerDialog(self.config, self.ui, self)
        if dialog.exec() == QDialog.Accepted:
            self.refresh_account_ui()
            logger.info("アカウント設定を更新しました")

    def switch_account(self, account_id):
        """プレーログ、ライバル情報、画像保存先を指定アカウントへ切り替える。"""
        if self._switching_account or self._closing or account_id == self.config.selected_account_id:
            return
        if self._pending_saves:
            self.refresh_account_menu()
            self.statusBar().showMessage("未保存の記録を再試行してから切り替えてください", 10000)
            return
        csv_worker = getattr(self, "_official_csv_worker", None)
        if self._active_imports or self.current_mode in (detect_mode.play, detect_mode.result) or (
            csv_worker is not None and csv_worker.isRunning()
        ):
            self.refresh_account_menu()
            self.statusBar().showMessage(self.ui.account.switch_unavailable, 5000)
            return
        target = next((a for a in self.config.accounts if a["id"] == account_id), None)
        if target is None:
            return

        self.__dict__.pop("_result_save_until", None)
        self.__dict__.pop("_result_capture_sample", None)
        if self.__dict__.pop("_result_saved_in_init", False):
            self._set_result_screen_handled(False)
        if self.score_viewer is not None:
            self.score_viewer.close()
            self.score_viewer = None

        server = self.result_database.ws_server
        future = server.begin_account_switch() if server else None
        developer_barrier = None
        developer_server = self.__dict__.get("_developer_api_server")
        if self.__dict__.get("_developer_api_state") is not None and developer_server is not None:
            self._developer_api_state = None
            try:
                developer_barrier = developer_server.pause()
            except Exception:
                developer_server.stop(timeout=0)
                logger.exception("Developer API paused by shutdown after account switch error")
        self._switching_account = True
        self.rival_manager.prepare_switch()
        self._bpim2_retries.clear()
        self._bpim2_requests.clear()
        # アカウント切替・終了前に、元の保存先で待機中の画像を確定する。
        for finish in list(self.__dict__.get("_pending_images", {}).values()):
            finish(None)
        self.setEnabled(False)
        self.main_timer.stop()
        self.select_bpim2_timer.stop()
        if developer_barrier is None:
            self._continue_account_switch(target, future)
        else:
            self._continue_account_switch(target, future, developer_barrier)

    def _continue_account_switch(self, target, future, developer_barrier=None):
        if ((future and not future.done())
                or (developer_barrier and not developer_barrier.done())
                or not self.rival_manager.shutdown()):
            QTimer.singleShot(25, lambda: self._continue_account_switch(target, future, developer_barrier))
            return
        db = self.result_database
        old_id = self.config.selected_account_id
        old_storage = db.database
        message = self.ui.account.switched.format(name=target["name"])
        initial = {}
        try:
            if future:
                future.result()
            account_id = target["id"]
            if not self.config.select_account(account_id):
                raise RuntimeError("アカウントが存在しません")
            try:
                db.switch_storage(self.config.account_database_path(account_id),
                                  self.config.account_playlog_path(account_id))
            except Exception:
                if db.database is old_storage:
                    self.config.select_account(old_id)
                raise
            self.config.save_config()
        except Exception:
            message = "アカウント切替または設定保存に失敗しました"
            logger.exception(message)

        # Rebuild from the actual selection even if opening the requested DB failed.
        self._pending_select_bpim2_args = self._scheduled_select_bpim2_args = None
        self._select_retry = self._last_import = self.result_pre = None
        self.current_option = None
        self._select_overlay_data = {}
        self._broadcast_rival_images = []
        self.rival_images = []
        self.last_saved_song = "---"
        try:
            self.rival_manager.switch_database(db.database, self.config.account_rival_cache_path())
            self.rival_manager.start_fetch(self.config.rivals)
            self.rival_images = RivalImage.load_all(self.config.selected_account)
            self.set_today_judge()
            self.refresh_account_ui()
            if db.ws_server:
                start = self.start_time_with_offset
                initial["today_updates"] = db.get_today_updates_data(start)
                initial["graph"] = db.get_graph_data(start)
                initial["today_stats"] = db.get_today_stats_data(start)
        except Exception:
            message = "アカウントの表示更新に失敗しました"
            logger.exception(message)
        if developer_barrier is not None and not self._closing:
            try:
                from src.developer_api_state import DeveloperApiState

                developer_barrier.result()
                developer_server = self._developer_api_server
                state = DeveloperApiState(developer_server)
                developer_server.resume(state.initial())
                self._developer_api_state = state
            except Exception:
                logger.exception("Developer API did not resume after account switch")
        ready = db.ws_server.finish_account_switch(initial) if db.ws_server else None
        self._finish_account_switch(ready, message)

    def _finish_account_switch(self, future, message):
        if future and not future.done():
            QTimer.singleShot(25, lambda: self._finish_account_switch(future, message))
            return
        if future and future.exception():
            message = "WebSocket配信の再開に失敗しました"
            logger.error("%s: %s", message, future.exception())
        self._switching_account = False
        self.setEnabled(True)
        self.main_timer.start()
        self.statusBar().showMessage(message, 5000)
        logger.info(message)

    def open_obs_dialog(self):
        """OBS制御設定ダイアログを開く"""
        dialog = OBSControlDialog(self.config, self.obs_manager, self)
        if dialog.exec():
            # 設定が保存された場合、全てのクラスに設定を反映
            self.update_all_configs()
            logger.info("OBS制御設定を更新しました")
            self.statusBar().showMessage("OBS制御設定を更新しました", 3000)
    
    def set_today_judge(self):
        '''本日の判定内訳(play中の判定合計)を対象ログから集計'''
        self.today_judge.reset()
        self.play_count = 0
        for r in reversed(self.result_database.results):
            if r.detect_mode == detect_mode.play and r.judge:
                if r.timestamp >= self.start_time_with_offset:
                    self.play_count += 1
                    self.today_judge += r.judge
                else:
                    break

    def update_all_configs(self):
        """全てのクラスに設定を反映"""
        self.config.load_config()  # 最新の設定を読み込み
        if getattr(self.config, "enable_developer_api", False) is True or self.__dict__.get("_developer_api_server"):
            self._configure_developer_api()
        apply_application_theme(QApplication.instance(), self.config.theme)
        self.voice_warning_label.setStyleSheet(
            f"color: {semantic_text_color('error')}; font-weight: bold;"
        )
        if self.html_catalog_window is not None:
            self.html_catalog_window.update_theme()
        self.updater.include_prerelease_updates = (
            self.config.include_prerelease_updates
        )
        self.voice_guidance.set_config(self.config)
        self.update_voice_warning()
        if not self.obs_manager.set_config(self.config):
            if self.obs_manager.spout_capture.stopping:
                self.statusBar().showMessage("Spout受信の停止を待っています", 10000)
                QTimer.singleShot(100, self._retry_capture_config)
            else:
                self.statusBar().showMessage("映像入力を切り替えられません", 10000)
        self.result_database.config = self.config
        self.result_database.song_database.load()  # 必要に応じて再読み込み
        self.random_lane_analysis.set_enabled(self.config.enable_random_lane_analysis)
        self.random_lane_analysis.set_detection_bands(self.config.random_lane_detection_bands)
        self.random_lane_analysis.set_template_folder(self.config.random_lane_template_folder)
        self.game_overlay.set_config(self.config)
        self.rival_images = RivalImage.load_all(self.config.selected_account)
        self._update_main_timer_interval()
        if hasattr(self.result_database, "restart_mobile_http_server"):
            self.result_database.restart_mobile_http_server()
        self._refresh_mobile_score_url()

        self.result_database.broadcast_today_updates_data(self.start_time_with_offset)
        self.result_database.broadcast_graph_data(self.start_time_with_offset)
        self.result_database.broadcast_today_stats_data(self.start_time_with_offset)
        self.set_today_judge()

        # 最前面表示
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.config.keep_on_top)
        self.show()

        # OBS接続状態の再評価
        if not self.obs_manager.uses_obs_websocket() or not self.obs_manager.is_connected:
            self.obs_manager.connect()

        self.update_game_overlay()

    def _retry_capture_config(self):
        capture = self.obs_manager.spout_capture
        if self._closing or not capture.stopping:
            return
        if not capture.stop(timeout=0):
            QTimer.singleShot(100, self._retry_capture_config)
        elif self.obs_manager.set_config(self.config):
            self._update_main_timer_interval()
        else:
            self.statusBar().showMessage("映像入力を切り替えられません", 10000)

    def update_game_overlay(self):
        server = self.result_database.ws_server
        capture_ready = self.obs_manager.is_capture_ready() and self.obs_manager.screen is not None
        placements = []
        if (self.current_mode == detect_mode.result and capture_ready and self.rival_images
                and (self.config.broadcast_rival_images
                     or (self.config.enable_game_overlay and self.config.overlay_rival_images))):
            # 保存済みでも順位の変動・RADAR切り替えに追従する。
            placements = match_rival_images(self.obs_manager.screen.original, self.rival_images)
        broadcast = placements if self.config.broadcast_rival_images else []
        if broadcast != self._broadcast_rival_images:
            self.result_database.broadcast_rival_images(broadcast)
            self._broadcast_rival_images = broadcast
        self.game_overlay.update(
            self.current_mode,
            (server.random_lane_data or {}) if server else {},
            server.port if server else self.config.websocket_data_port,
            capture_ready=capture_ready,
            rival_images=placements,
            select_data=self._select_overlay_data,
            daily_stats={
                'playcount': self.play_count,
                'notes': self.today_judge.notes,
                'score_rate': f'{self.today_judge.score_rate * 100:.2f}%',
            },
        )

    def _on_random_lane_state(self, state):
        self.result_database.broadcast_random_lane_data(state)
        self.voice_guidance.lane_state(state)

    def _update_voice_obs_errors(self, startup=False):
        if not self._voice_obs_startup_checked or self._closing:
            return
        spout_enabled = self.obs_manager.is_spout_capture()
        self.voice_guidance.obs_status(
            startup=startup,
            obs_control_enabled=self.obs_manager.is_obs_control_enabled(),
            obs_connected=self.obs_manager.is_connected,
            spout_enabled=spout_enabled,
            spout_connected=not spout_enabled or self.obs_manager.is_capture_ready(),
        )

    def _random_lane_uses_spout(self) -> bool:
        return getattr(self.config, 'capture_method', 'direct_window') == 'spout'

    def _process_random_lane_spout_frame(self, frame, generation, sequence):
        if (
            not self._closing
            and self.config.enable_random_lane_analysis
            and self._random_lane_uses_spout()
            and getattr(self, 'current_mode', None) == detect_mode.play
        ):
            self.random_lane_analysis.process_frame(frame, generation, sequence)

    def _update_main_timer_interval(self):
        if self.config.enable_random_lane_analysis and self._random_lane_uses_spout():
            spout_capture = self.obs_manager.spout_capture
            error = spout_capture.dependency_error()
            if error:
                self.random_lane_analysis.set_capture_supported(False, error)
            elif spout_capture.is_connected:
                status = spout_capture.current_status()
                message = status[1] if status else "Spout接続中"
                self.random_lane_analysis.set_capture_supported(True, message)
            else:
                sender_name = getattr(self.config, 'spout_sender_name', 'Spout_OBS_Filter')
                self.random_lane_analysis.set_capture_supported(
                    False, f"Spout送信待ち: {sender_name}"
                )
        else:
            self.random_lane_analysis.set_capture_supported(
                False,
                "RANDOM配置認識はSpout経由で利用できます",
            )

        self.main_timer.start(100)
        self._show_random_lane_notification()

    def _poll_random_lane_spout_status(self):
        status = self.obs_manager.spout_capture.take_status()
        if not status:
            return
        if not self.config.enable_random_lane_analysis or not self._random_lane_uses_spout():
            return
        kind, message = status
        self.random_lane_analysis.set_capture_supported(kind == "connected", message)
        self._show_random_lane_notification()
    
    def show_about(self):
        """バージョン情報表示"""
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.about(self, self.ui.window.about_title, 
                         f"INFINITAS daken counter {SWVER}\n\n"
                         "author: dj-kata")

    def manual_update(self):
        """ヘルプメニューから更新を確認する。"""
        self.statusBar().showMessage(self.ui.message.checking_update)
        QApplication.processEvents()
        updated = self.updater.check_and_update(show_notes_without_asset=True)
        self.statusBar().clearMessage()
        if updated:
            QApplication.quit()
        elif self.updater.last_latest_version is None:
            QMessageBox.warning(
                self,
                self.ui.message.warning_title,
                self.ui.message.update_check_failed,
            )
        elif not self.updater.last_release_is_newer:
            QMessageBox.information(
                self,
                self.ui.message.info_title,
                self.ui.message.already_latest,
            )
    
    @perf.timed
    def save_image(self, skip_no_update:bool=False, detailed_result:DetailedResult=None, cache_only:bool=False):
        """
        ゲーム画面のキャプチャ画像を保存する。リザルト画面なら曲名などをファイル名に入れる。
        """
        try:
            if self.__dict__.get("_closing") or self.__dict__.get("_switching_account"):
                return False
            manual = detailed_result is None
            original_screen = getattr(self.screen_reader.screen, 'original', None)
            if original_screen is None:
                self.statusBar().showMessage("保存できるゲーム画面がありません", 3000)
                return False

            skip_save = False
            date = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"inf_{date}"
            is_result_screen = self.screen_reader.is_result()
            result = None
            if is_result_screen:
                if detailed_result is None:
                    try:
                        detailed_result = self.screen_reader.read_result_screen()
                    except Exception:
                        detailed_result = None
                        logger.error(
                            f"リザルト画面の読み取りエラー。"
                            f"元画像を汎用ファイル名で保存します: {traceback.format_exc()}"
                        )
                if detailed_result and detailed_result.result:
                    result = detailed_result.result
                    try:
                        # 手動保存ではprocess_result_modeより先にここへ来る場合があるため、
                        # 保存処理側でも現在のプレーで確定した配置を補完する。
                        self._apply_lane_layout_to_result(result)
                        if skip_no_update and (self.config.autosave_image_mode == config_autosave_image.only_updates): # 更新している場合のみ保存
                            if not result.is_updated():
                                logger.debug(f"skipped!, pre score:{result.pre_score}, bp:{result.pre_bp}, lamp:{result.pre_lamp}")
                                skip_save = True

                        if result.option:
                            result_filename = f"inf_{result.title}_{get_chart_name(result.play_style, result.difficulty, result.option.battle)}"
                        else:
                            result_filename = f"inf_{result.title}_{get_chart_name(result.play_style, result.difficulty)}"
                        result_filename += f"_{result.lamp.name}"
                        result_filename += f"_ex{result.score}"
                        result_filename += f"_bp{result.judge.bd + result.judge.pr}"
                        if result.playspeed:
                            result_filename += f"_x{result.playspeed}" # 速度変更時
                        filename = f'{result_filename}_{date}'
                    except Exception:
                        logger.error(
                            f"リザルト画像のファイル名生成エラー。"
                            f"汎用ファイル名で保存します: {traceback.format_exc()}"
                        )
                else:
                    logger.warning(
                        "リザルト画面の詳細を読み取れないため、"
                        "元画像を汎用ファイル名で保存します"
                    )

            config = self.config
            statistics = bool(result and config.write_statistics)
            token = None
            cached = None
            if statistics and getattr(result, "bpim2", None) is None:
                query = detailed_result.bpim2_query()
                if query:
                    key = self._bpim2_fetch_key(result)
                    # F6で再認識するとtimestampが変わるため、譜面とスコアでまとめる。
                    token = (key[:2] + key[3:], None if manual else result.timestamp)
                    if token in self._pending_images:
                        return False
                    cached = detailed_result.cached_bpim2(query)

            # 元画像で先に照合し、該当した位置と不変のPNGだけを保持する。
            mode = config.modify_rivalarea_mode
            placements = ()
            if (result and mode != config_modify_rivalarea.cut
                    and config.save_rival_images and self.rival_images):
                try:
                    placements = tuple(match_rival_images(
                        original_screen, self.rival_images, detailed_result.result_side))
                except Exception:
                    logger.exception("ライバル画像の照合に失敗しました")

            release = (getattr(result, "average_release", None)
                       or getattr(self, "_pending_average_release", None))
            wait = token is not None and cached is None
            if wait:
                original_screen = original_screen.copy()
                detailed_result, release = copy.deepcopy((detailed_result, release))

            request = ImageSaveRequest(
                filename=filename, directory=Path(config.effective_image_save_path),
                row=result, detail=detailed_result, cache_only=cache_only, skip_save=skip_save,
                write_statistics=statistics, release=release,
                katate=statistics and config.enable_katate_difficulty_display,
                sp11=statistics and config.enable_sp11_difficulty_display,
                rival_mode=mode, placements=placements,
            )
            if wait:
                return self._wait_for_image_bpi(token, request, original_screen)
            return self._write_image(request, original_screen, cached)
        except Exception as e:
            logger.exception("画像保存エラー")
            self.statusBar().showMessage(f"画像保存エラー: {e}", 3000)
            return False

    def _wait_for_image_bpi(self, token, request, original_screen):
        """同じ譜面・スコアの取得に相乗りし、応答かタイムアウトの先着で保存する。"""
        manual = token[1] is None

        def finish(answer):
            nonlocal request, original_screen
            if self._pending_images.get(token) is not finish:
                return
            del self._pending_images[token]
            # タイマーが残っていても保存済みのキャプチャとPNGは解放する。
            pending, screen = request, original_screen
            request = original_screen = None
            result = pending.detail.result
            # 通常は切替前に確定する。万一切替済みでも別アカウントには登録しない。
            account_id, storage = token[0][:2]
            same_account = (account_id == self.config.selected_account_id
                            and storage is self.result_database.database)
            saved = self._write_image(pending, screen, answer, fallback=manual and answer is None,
                                      same_account=same_account)
            if saved and same_account and not manual:
                self.last_saved_song = get_title_with_chart(
                    result.title, result.play_style, result.difficulty)

        self._pending_images[token] = finish
        if manual:
            self.statusBar().showMessage("BPI取得中… 取得後に画像を保存します")
        QTimer.singleShot(5000, lambda: finish(None))
        try:
            chart, score = token[0][:-1], token[0][-1]
            if not any(key[-1] == score for key in self._bpim2_requests.get(chart, {})):
                self.fetch_bpim2_async(request.detail)
        except Exception:
            logger.exception("画像保存用のBPIM2取得を開始できませんでした")
            finish(None)
        return False

    def _write_image(self, request: ImageSaveRequest, original_screen, bpi_detail,
                     *, fallback=False, same_account=True):
        """保存要求時のキャプチャを使い、画面遷移後も同じ画像を加工する。"""
        try:
            filename = request.filename
            detailed_result = request.detail
            result = detailed_result.result if request.row else None
            screen = original_screen

            # モザイク処理
            if result: # リザルト
                if request.write_statistics:
                    try:
                        # 統計情報ウィンドウを追加
                        sp12_clear = None
                        sp12_hard = None
                        if detailed_result.songinfo:
                            sp12_clear = detailed_result.songinfo.sp12_clear
                            sp12_hard = detailed_result.songinfo.sp12_hard
                        bpi_detail = bpi_detail or detailed_result.get_bpi_detail(allow_fetch=False)
                        screen = self.result_stats_writer.write_statistics(
                            screen,
                            title=result.title,
                            level=detailed_result.level,
                            play_style=result.play_style,
                            difficulty=result.difficulty,
                            ex_score=result.score,
                            bp=result.judge.bd + result.judge.pr,
                            max_notes=result.notes,
                            lamp=result.lamp,
                            bpi=bpi_detail.value,
                            bpi_label=bpi_detail.label,
                            bpi_arena_average_text=bpi_detail.arena_average_text,
                            bpi_arena_averages=bpi_detail.arena_averages,
                            sp12_clear=sp12_clear,
                            sp12_hard=sp12_hard,
                            songinfo=detailed_result.songinfo,
                            enable_katate_difficulty_display=request.katate,
                            enable_sp11_difficulty_display=request.sp11,
                            lane_layout=getattr(result, "lane_layout", None),
                            average_release=request.release,
                        )
                    except Exception:
                        logger.error(
                            f"リザルト統計の描画エラー。"
                            f"統計情報なしで保存します: {traceback.format_exc()}"
                        )
                try:
                    if request.rival_mode == config_modify_rivalarea.mosaic: # モザイク処理する場合
                        screen = mosaic_rival_area(screen, detailed_result.result_side)
                        screen = mosaic_other_rival_names(screen, detailed_result.result_side)
                    elif request.rival_mode == config_modify_rivalarea.cut: # カットする場合
                        screen = mosaic_other_rival_names(screen, detailed_result.result_side)
                        screen = cut_rival_area(screen, detailed_result.result_side)
                        filename += f"_cut{detailed_result.result_side.name[1:]}"
                    if request.placements:
                        screen = paste_rival_images(screen, request.placements)
                except Exception:
                    logger.error(
                        f"リザルト画像の加工エラー。"
                        f"加工前の画像を保存します: {traceback.format_exc()}"
                    )

            encoded = None
            if result and same_account:
                try:
                    encoded = self.result_database.cache_result_image(
                        result, screen, reuse=not (request.cache_only or request.skip_save)
                    )
                except Exception:
                    # 一時保存に失敗しても、従来のファイル保存は続行する。
                    logger.error(f"リザルト画像の一時保存エラー: {traceback.format_exc()}")
            if request.cache_only:
                return False
            if request.skip_save:
                self.statusBar().showMessage("伸びていないのでスキップします。", 10000)
                return False

            # 画像を保存
            filename += '.png'
            filename = escape_for_filename(filename)
            request.directory.mkdir(parents=True, exist_ok=True)
            full_path = request.directory / filename
            logger.info(f"autosaved! dst = {full_path}")
            if encoded is None:
                screen.save(full_path)
            else:
                full_path.write_bytes(encoded)
            if result and same_account:
                try:
                    self.result_database.save_image_path(request.row, str(full_path))
                except Exception:
                    # 画像ファイルは保存済みなので、DB更新失敗と分けて扱う。
                    logger.error(f"保存画像パスのDB更新エラー: {traceback.format_exc()}")
            message = "BPIを取得できなかったため、代替情報で保存しました" if fallback else "保存しました"
            self.statusBar().showMessage(f"{message} -> {filename}", 10000)
            return True
            
        except Exception as e:
            logger.error(f"画像保存エラー: {traceback.format_exc()}")
            self.statusBar().showMessage(f"画像保存エラー: {str(e)}", 3000)
            return False
    
    def on_obs_connection_changed(self, is_connected: bool, message: str):
        """
        OBS接続状態変化時のハンドラ

        Args:
            is_connected: 接続状態（True=接続中、False=切断）
            message: ステータスメッセージ
        """
        # logger.info(f"OBS connection changed: connected={is_connected}, message={message}")

        # UIを更新（スレッドセーフに）
        full_status_message, is_ready = self.obs_manager.get_status()
        status_message = self.obs_manager.compact_status_message(full_status_message)
        self.obs_status_label.setText(status_message)
        self.obs_status_label.setToolTip(full_status_message)

        if '<span' in status_message:
            self.obs_status_label.setStyleSheet("font-weight: bold;")
        elif is_ready:
            # 接続成功時
            self.obs_status_label.setStyleSheet(
                f"color: {semantic_text_color('success')}; font-weight: bold;"
            )
            logger.info("OBS接続が確立されました")

            # 必要に応じて追加の処理
            # 例: シーンリストを更新、自動制御を有効化など

        else:
            # 切断時
            self.obs_status_label.setStyleSheet(
                f"color: {semantic_text_color('error')}; font-weight: bold;"
            )
            # logger.warning("OBS接続が切断されました")

            # 必要に応じて追加の処理
            # 例: 自動制御を一時停止など

    @perf.timed
    def main_loop(self):
        """画面取得ループ。通常認識は100msごとに実行する。"""
        if self._recognizing:
            return
        server = self.result_database.ws_server
        if server and server.start_error:
            self.statusBar().showMessage(server.start_error, 30000)
            server.start_error = None
        api = self.__dict__.get("_developer_api_state")
        if api and api.transport.start_error:
            self.statusBar().showMessage(self.ui.feature.developer_api_failed.format(
                port=self._developer_api_port, reason=api.transport.start_error), 30000)
            api.transport.start_error = None
            self._developer_api_state = api = None
        self._recognizing = True
        try:
            perf.finish("timer.interval", self._previous_tick)
            self._previous_tick = perf.start()
            if not self.obs_manager.is_capture_ready():
                self.__dict__.pop("_result_save_until", None)
                self.__dict__.pop("_result_capture_sample", None)
                if api:
                    api.frame(False)
                return

            track_result = (self.current_mode == detect_mode.result
                            or self.__dict__.get("_result_save_until") is not None)
            track_spout = (api or track_result) and self.obs_manager.is_spout_capture()
            # Synchronous captures have no producer timestamp. Use the start
            # of the read so capture/decoding work cannot renew an old image.
            sample_at = time.monotonic() if track_result and not track_spout else None
            if track_spout:
                self.obs_manager.screenshot(track_sample=True)
                sample = self.obs_manager.capture_sample
            else:
                self.obs_manager.screenshot()
                sample = None
            if self.obs_manager.screen is None:
                self.__dict__.pop("_result_save_until", None)
                self.__dict__.pop("_result_capture_sample", None)
                if api:
                    api.frame(False)
                return

            capture_now = None
            if track_result or track_spout:
                capture_now = time.monotonic()
                if track_spout:
                    # completed_ns uses perf_counter_ns. Project its age onto
                    # the monotonic clock before OCR can add any delay.
                    age = max(0, time.perf_counter_ns() - self.obs_manager.capture_sample_completed_ns)
                    sample_at = capture_now - age / 1_000_000_000

            result_capture_continues = False
            if track_result:
                previous = self.__dict__.get("_result_capture_sample")
                reused = sample is not None and previous is not None and previous[0] == sample
                if reused:
                    sample_at = previous[1]
                result_capture_continues = previous is not None and capture_continues(
                    previous[1], sample_at, capture_now)
                if not result_capture_continues or (
                    reused and self.current_mode == detect_mode.init and capture_now >= sample_at + FRAME_TIMEOUT
                ):
                    self.__dict__.pop("_result_save_until", None)
                if capture_now < sample_at + CAPTURE_CONTINUITY_SECONDS:
                    self._result_capture_sample = (sample, sample_at)
                else:
                    self.__dict__.pop("_result_capture_sample", None)

            if api:
                self._developer_api_fresh = api.frame(True, sample, sampled_at=sample_at, now=capture_now)

            self.screen_reader.update_screen(self.obs_manager.screen)

            # 現在のゲーム画面状態を判定
            new_mode = self.detect_current_mode()
            if new_mode in (detect_mode.select, detect_mode.play, detect_mode.option):
                self._set_result_screen_handled(False)

            # モードが変わった場合のイベント処理
            if new_mode != self.current_mode:
                if self.current_mode == detect_mode.result and new_mode == detect_mode.init:
                    self.on_mode_changed(self.current_mode, new_mode, result_capture_continues=result_capture_continues)
                else:
                    self.on_mode_changed(self.current_mode, new_mode)
            elif api and (new_mode in (detect_mode.play, detect_mode.result) or api.mode != new_mode.name):
                api.transition(new_mode.name, getattr(self.last_play_mode, "name", None), self._play_sequence,
                               result_handled=new_mode == detect_mode.result and self._result_screen_handled)

            # 各モードでの処理
            if self.current_mode == detect_mode.select:
                self.process_select_mode()
            elif self.current_mode == detect_mode.play:
                self.process_play_mode()
            elif self.current_mode == detect_mode.result:
                # A cached Spout image after a capture outage is not a current result.
                if not track_spout or capture_now < sample_at + CAPTURE_CONTINUITY_SECONDS:
                    self.process_result_mode()
            elif self.current_mode == detect_mode.option:
                self.process_option_mode()

            self._show_random_lane_notification()
            self.update_game_overlay()
        
        except Exception as e:
            logger.error(f"メインループエラー: {traceback.format_exc()}")

        finally:
            self._recognizing = False

    def _show_random_lane_notification(self):
        message = self.random_lane_analysis.take_notification()
        if message:
            self.random_lane_label.setText(message)
            self.statusBar().showMessage(message, 5000)
    
    @perf.timed
    def detect_current_mode(self) -> detect_mode:
        """現在のゲーム画面状態を判定"""
        if self.screen_reader.is_result():
            return detect_mode.result
        elif self.screen_reader.is_select():
            return detect_mode.select
        elif self.screen_reader.is_option():
            return detect_mode.option
        else:
            play_mode = self.screen_reader.is_play()
            if play_mode:
                self.last_play_mode = play_mode
                return detect_mode.play
            else:
                return detect_mode.init

    def _load_runtime_state(self):
        """アプリ終了をまたいで保持する実行状態を読み込む。"""
        try:
            if not self._runtime_state_file.exists():
                return
            with self._runtime_state_file.open("r", encoding="utf-8") as f:
                state = json.load(f)
            self._result_screen_handled = bool(state.get("result_screen_handled", False))
        except Exception:
            logger.debug(f"runtime state load failed: {traceback.format_exc()}")

    def _save_runtime_state(self):
        """アプリ終了をまたいで保持する実行状態を書き込む。"""
        try:
            state = {
                "result_screen_handled": self._result_screen_handled,
            }
            with self._runtime_state_file.open("w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception:
            logger.debug(f"runtime state save failed: {traceback.format_exc()}")

    def _set_result_screen_handled(self, handled: bool):
        if self._result_screen_handled == handled:
            return
        self._result_screen_handled = handled
        self._save_runtime_state()
        logger.info(f"result screen save guard: {'locked' if handled else 'unlocked'}")
    
    def on_mode_changed(self, old_mode: detect_mode, new_mode: detect_mode, *, result_capture_continues=False):
        """モード変更時の処理"""
        # logger.info(f"モード変更: {old_mode.name} -> {new_mode.name}")
        if new_mode != detect_mode.select:
            self._select_overlay_data = {}
            self._last_import = None
            self.schedule_select_bpim2_fetch(None, None, None)
        
        # Use one monotonic timestamp for each result/init edge, including
        # the deadline evaluated by both the save guard and the developer API.
        result_transition_at = None
        resume_pending_result = False
        if old_mode == detect_mode.result and new_mode == detect_mode.init:
            result_transition_at = time.monotonic()
            if result_capture_continues and any(
                detail is not None and row.timestamp == self.result_timestamp
                for row, detail in self._pending_saves.values()
            ):
                self._result_save_until = result_transition_at + RESULT_RESUME_SECONDS
            else:
                self.__dict__.pop("_result_save_until", None)
                self.__dict__.pop("_result_capture_sample", None)
        elif old_mode == detect_mode.init and new_mode == detect_mode.result:
            result_transition_at = time.monotonic()
            pending_until = self.__dict__.pop("_result_save_until", None)
            resume_pending_result = pending_until is not None and result_transition_at <= pending_until
            if self.__dict__.pop("_result_saved_in_init", False) and not resume_pending_result:
                # A retry saved the old result. Do not suppress a possibly
                # different screen merely because the old row was saved.
                self._set_result_screen_handled(False)
        elif new_mode != detect_mode.init:
            self.__dict__.pop("_result_save_until", None)
            self.__dict__.pop("_result_capture_sample", None)
            self.__dict__.pop("_result_saved_in_init", None)

        api = self.__dict__.get("_developer_api_state")
        if api:
            api.transition(new_mode.name, getattr(self.last_play_mode, "name", None),
                           self._play_sequence + (new_mode == detect_mode.play),
                           result_handled=new_mode == detect_mode.result and self._result_screen_handled,
                           result_transition_at=result_transition_at)

        # OBS制御トリガーの実行
        trigger_map = {
            (detect_mode.init, detect_mode.select): "select_start",
            (detect_mode.result, detect_mode.select): "select_start",
            (detect_mode.init, detect_mode.play): "play_start",
            (detect_mode.select, detect_mode.play): "play_start",
            (detect_mode.init, detect_mode.result): "result_start",
            (detect_mode.play, detect_mode.result): "result_start",
            (detect_mode.play, detect_mode.init): "play_end",
            (detect_mode.result, detect_mode.init): "result_end",
            (detect_mode.select, detect_mode.init): "select_end",
        }
        
        trigger = trigger_map.get((old_mode, new_mode))
        if new_mode == detect_mode.play and old_mode != detect_mode.play: # プレー画面の先頭で実行
            self._play_sequence += 1
            self._pending_average_release = None
            self.otoge_input_viewer_client.start_play()
            song = self.song_database.search(
                title=self.screen_reader.last_select_title,
                play_style=self.screen_reader.last_select_style,
                difficulty=self.screen_reader.last_select_difficulty,
            )
            self.random_lane_analysis.start_play(
                title=self.screen_reader.last_select_title,
                style=(self.screen_reader.last_select_style.name
                       if self.screen_reader.last_select_style else None),
                difficulty=(self.screen_reader.last_select_difficulty.name.upper()
                            if self.screen_reader.last_select_difficulty else None),
                level=getattr(song, 'level', None),
                play_mode=self.last_play_mode.name if self.last_play_mode else None,
            )

        if old_mode == detect_mode.play and new_mode != detect_mode.play:
            sequence = self._play_sequence
            if self._finished_play == sequence:
                return
            play = (self.screen_reader.read_play_screen(self.current_judge)
                    if self.current_judge and self.current_judge.notes > 0 else None)
            self._finished_play = sequence
            if self.current_judge:
                self.current_judge.reset()
            self._pending_average_release = None
            try:
                self._pending_average_release = self.otoge_input_viewer_client.finish_play()
            except Exception:
                logger.warning("OIV終了処理に失敗", exc_info=True)
            try:
                self.random_lane_analysis.end_play()
            except Exception:
                logger.warning("レーン解析終了処理に失敗", exc_info=True)
            if play is not None:
                play.average_release = self._pending_average_release
                try:
                    self._apply_lane_layout_to_result(play)
                except Exception:
                    logger.warning("レーン配置の取得に失敗", exc_info=True)
                self._persist_record(play, key=("play", sequence))

        if trigger == 'result_start': # リザルト画面の先頭で実行
            self.result_pre = None # 1つ前の認識結果
            # Preserve the original timestamp so the save guard still
            # matches within the deadline set on entering init.
            if not resume_pending_result:
                self.result_timestamp = int(datetime.datetime.now().timestamp())

        # Enable the Spout callback before synchronous OBS scene operations.
        self.current_mode = new_mode
        if trigger:
            self.execute_obs_triggers(trigger)

    @perf.timed
    def execute_obs_triggers(self, trigger: str):
        """指定されたトリガーのOBS制御を実行"""
        # logger.debug(f"OBSトリガー実行: {trigger}")
        try:
            settings = [
                setting for setting in self.config.obs_control_settings
                if setting.get("timing") == trigger
            ]

            if not settings:
                # logger.debug(f"制御設定がないのでスキップ")
                return  # 該当する設定がない場合は何もしない
            
            if not self.obs_manager.is_connected:
                # logger.debug(f"OBS未接続のため、トリガー '{trigger}' をスキップ")
                return
            
            for setting in settings:
                try:
                    action = setting["action"]
                    # logger.debug(f"action = {action}")
                    
                    if action == "switch_scene":
                        target_scene = setting.get("scene")
                        if target_scene:
                            self.obs_manager.change_scene(target_scene)
                            print(f"シーンを切り替え: {target_scene}")
                    
                    elif action in ("show_source", "hide_source"):
                        scene_name = setting.get("scene")
                        source_name = setting.get("source")
                        if scene_name and source_name:
                            mod_scene_name, scene_item_id = self.obs_manager.search_itemid(scene_name, source_name)
                            if scene_item_id:
                                enabled = (action == "show_source")
                                if enabled:
                                    self.obs_manager.enable_source(mod_scene_name, scene_item_id)
                                else:
                                    self.obs_manager.disable_source(mod_scene_name, scene_item_id)
                                state = "表示" if enabled else "非表示"
                                print(f"ソースを{state}: {scene_name}/{source_name} (id:{scene_item_id})")

                    elif action == "autosave_source": # キャプチャを自動保存
                        scene_name = setting.get("scene")
                        source_name = setting.get("source")
                        if scene_name and source_name:
                            mod_scene_name, scene_item_id = self.obs_manager.search_itemid(scene_name, source_name)
                            if scene_item_id:
                                # 表示しておかないと最新の状態を保存できないので表示
                                # self.obs_manager.enable_source(mod_scene_name, scene_item_id)
                                filename = os.path.splitext(source_name)[0]
                                filename += f"_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.png"
                                dst = Path(self.config.effective_image_save_path).resolve() / filename
                                self.obs_manager.save_screenshot_dst(source_name, str(dst), disable_wh=True)
                                
                except Exception as e:
                    print(f"制御実行エラー (trigger: {trigger}, setting: {setting}): {e}")
                    
        except Exception as e:
            print(traceback.format_exc())
            print(f"トリガー実行エラー ({trigger}): {e}")
    
    @perf.timed
    def process_select_mode(self):
        """選曲画面での処理"""
        detailed_result = self.screen_reader.read_music_select_screen()
        result = getattr(detailed_result, "result", None)
        api = self.__dict__.get("_developer_api_state")
        if not result or not result.title or result.play_style is None or result.difficulty is None:
            if api:
                api.select()
            self._select_overlay_data = {}
            self.schedule_select_bpim2_fetch(None, None, None)
            return False
        if not getattr(detailed_result, 'music_select_difficulty_confirmed', False):
            if api:
                api.select()
            self._select_overlay_data = {}
        else:
            song = detailed_result.songinfo or self.result_database.song_database.search(
                title=result.title,
                play_style=result.play_style,
                difficulty=result.difficulty,
            )
            if api and self._developer_api_fresh:
                api.select(result, song)
            level = getattr(song, 'level', None)
            katate_band = None
            if song and level in (11, 12):
                katate_band = getattr(song, f'katate_{level}', None)
            style_name = result.play_style.name if result.play_style else None
            difficulty_name = result.difficulty.name.upper() if result.difficulty else None
            overlay_chart_key = (
                result.title, style_name, difficulty_name,
                bool(self.config.enable_random_lane_analysis),
            )
            missing_chart = self._select_overlay_data.get('missing_chart', False)
            if self._select_overlay_data.get('chart_key') != overlay_chart_key:
                missing_chart = False
            if (self._select_overlay_data.get('chart_key') != overlay_chart_key
                    and self.config.enable_random_lane_analysis and style_name == 'sp'):
                missing_chart = not self.random_lane_analysis.has_registered_chart(
                    result.title, style_name, difficulty_name
                )
            self._select_overlay_data = {
                'chart_key': overlay_chart_key,
                'title': result.title,
                'style': style_name,
                'difficulty': difficulty_name,
                'level': level,
                'missing_chart': missing_chart,
                'sp12_clear': getattr(song, 'sp12_clear', None),
                'sp12_hard': getattr(song, 'sp12_hard', None),
                'sp11_clear': getattr(song, 'sp11_clear', None),
                'sp11_hard': getattr(song, 'sp11_hard', None),
                'sp11_enabled': self.config.enable_sp11_difficulty_display,
                'dp_unofficial': getattr(song, 'dp_unofficial', None),
                'dp_ereter_easy': getattr(song, 'dp_ereter_easy', None),
                'dp_ereter_hard': getattr(song, 'dp_ereter_hard', None),
                'dp_ereter_exh': getattr(song, 'dp_ereter_exh', None),
                'katate_band': katate_band,
                'katate_enabled': self.config.enable_katate_difficulty_display,
                'sp_level_clear': getattr(song, f'sp{level}_clear', None) if level in (9, 10) else None,
                'sp_level_enabled': self.config.enable_sp_level_difficulty_display,
            }
        result.timestamp = 0 # 更新日は不明という扱いにする
        db = self.result_database
        if not self.config.enable_music_select_score_import:
            self._last_import = None
        elif getattr(detailed_result, "music_select_difficulty_confirmed", False):
            retry = self._select_retry
            delayed = retry and retry[0] == result and time.monotonic() < retry[1]
            if not delayed and self._last_import != (db.revision, result):
                try:
                    saved = db.persist_one(result) == "saved"
                except Exception:
                    saved = False
                    self._select_retry = (result, time.monotonic() + 5)
                    logger.warning("選曲スコア保存失敗。5秒後に再試行します", exc_info=True)
                else:
                    self._select_retry = None
                    self._last_import = (db.revision, result)
                if saved:
                    self.statusBar().showMessage(f"選曲画面から自己ベストを登録しました。 -> {result}", 10000)
                    if self.score_viewer:
                        self.score_viewer.refresh_data()
        history = self.result_database.broadcast_history_cursong_data(
            title=result.title, style=result.play_style, difficulty=result.difficulty
        )
        if self._select_overlay_data and result.play_style and result.difficulty and history:
            for key in ('counter_play_count', 'official_play_count', 'last_played_at'):
                self._select_overlay_data[key] = history[key]
        self.schedule_select_bpim2_fetch(result.title, result.play_style, result.difficulty)
        return False

    def _parse_manual_chart(self, chart_text: str, fallback_style: play_style = None):
        """手動登録ダイアログの譜面表記を play_style / difficulty に変換する"""
        normalized = chart_text.strip().upper().replace(" ", "").replace("　", "")
        style = fallback_style
        diff_text = normalized

        if normalized.startswith("SP"):
            style = play_style.sp
            diff_text = normalized[2:]
        elif normalized.startswith("DP"):
            style = play_style.dp
            diff_text = normalized[2:]
        elif normalized.startswith("DB"):
            style = play_style.dp
            diff_text = normalized[2:]

        diff = convert_difficulty(diff_text)
        if style is None or diff is None:
            return None, None
        return style, diff

    def _register_music_select_result(self, detailed_result: DetailedResult) -> bool:
        """選曲画面由来のリザルトを通常の選曲画面登録と同じ扱いで保存する"""
        result = detailed_result.result
        result.timestamp = 0 # 更新日は不明という扱いにする
        status = self.result_database.persist_one(result)
        if status != "saved":
            message = "登録済みのスコアです" if status == "duplicate" else self.ui.manual_music_select_import.not_registered
            self.statusBar().showMessage(message, 5000)
            return False
        try:
            self.result_database.broadcast_history_cursong_data(
                title=result.title, style=result.play_style, difficulty=result.difficulty)
            if self.score_viewer:
                self.score_viewer.refresh_data()
            self.fetch_bpim2_async(detailed_result)
        except Exception:
            logger.exception("選曲スコア保存後の表示更新に失敗")
        return True

    def _bpim2_fetch_key(self, result: OneResult):
        if not result:
            return None
        return (self.config.selected_account_id, self.result_database.database,
                getattr(result, "id", None), result.title, result.play_style, result.difficulty, result.score)

    def fetch_bpim2_async(self, detailed_result: DetailedResult):
        """BPIM2取得をUIスレッドから逃がす。登録自体は待たせない。"""
        if not detailed_result or not detailed_result.result:
            return
        result = detailed_result.result
        key = self._bpim2_fetch_key(result)
        if key is None:
            return
        chart = key[:2] + key[3:6]
        requests = self._bpim2_requests.setdefault(chart, {})
        if key in requests:
            return
        snapshot = copy.copy(detailed_result)
        snapshot.result = copy.deepcopy(result)
        requests[key] = snapshot
        if len(requests) > 1:
            return

        def worker():
            detail = None
            try:
                response = snapshot._get_bpim2_bpi_detail()
                if response and response.source == 'bpim2':
                    detail = response
            except Exception:
                logger.exception("BPIM2取得に失敗")
            finally:
                self.bpim2_fetch_finished.emit(snapshot.result, detail, key)

        threading.Thread(target=worker, daemon=True).start()

    def schedule_select_bpim2_fetch(self, title, style, difficulty):
        """選曲画面でカーソルが止まってからBPIM2を取得するよう予約する。"""
        if not title or not style or not difficulty:
            self._pending_select_bpim2_args = None
            self._scheduled_select_bpim2_args = None
            self.select_bpim2_timer.stop()
            return
        args = (title, style, difficulty)
        self._pending_select_bpim2_args = args
        if self._scheduled_select_bpim2_args == args:
            return
        self._scheduled_select_bpim2_args = args
        self.select_bpim2_timer.start(1000)

    def fetch_pending_select_bpim2(self):
        """最後に予約された選曲画面の譜面についてBPIM2取得を開始する。"""
        if not self._pending_select_bpim2_args:
            return
        title, style, difficulty = self._pending_select_bpim2_args
        self._scheduled_select_bpim2_args = self._pending_select_bpim2_args
        self.fetch_current_best_bpim2_async(title, style, difficulty)

    def fetch_current_best_bpim2_async(self, title, style, difficulty):
        """表示中譜面の保存済みベストBPIを、infnotebook側キャッシュ/APIで更新する。"""
        results = self.result_database.search(title=title, style=style, difficulty=difficulty)
        best_detail = None
        best_score = None
        for detail in results:
            score = detail.result.score
            if type(score) is not int:
                continue
            if best_score is None or score > best_score:
                best_score = score
                best_detail = detail
            elif score == best_score and best_detail:
                if getattr(detail.result, 'bpim2', None) is None:
                    best_detail = detail
                elif not getattr(detail.result, 'bpim2_arena_averages', None):
                    best_detail = detail
        if best_detail is not None:
            self.fetch_bpim2_async(best_detail)

    def on_bpim2_fetch_finished(self, result: OneResult, bpi_detail, key):
        """バックグラウンド取得したBPIM2を保存・再配信する。"""
        chart = key[:2] + key[3:6]
        requests = self._bpim2_requests.pop(chart, {})
        if self._closing or key != self._bpim2_fetch_key(result):
            return
        for (image_key, _), finish in list(self.__dict__.get("_pending_images", {}).items()):
            if image_key == chart + (key[-1],):
                finish(bpi_detail)
        # BPIM2 answers depend on score. Serialize different scores on this chart.
        for other, snapshot in requests.items():
            if other[-1] != key[-1]:
                self.fetch_bpim2_async(snapshot)
            elif other[2] is not None and bpi_detail and bpi_detail.value is not None:
                self._store_bpim2(snapshot.result, bpi_detail, other)

    def _store_bpim2(self, result, bpi_detail, key, attempt=0):
        if self._closing or key != self._bpim2_fetch_key(result):
            return
        # A newer answer for this storage and row supersedes even a failed write.
        row_key = key[1:3]
        self._bpim2_retries.pop(row_key, None)
        db = self.result_database
        try:
            if not db.update_bpim2(key[1], result, bpi_detail):
                return
        except Exception:
            logger.exception("BPIM2保存に失敗")
            if attempt < 2:
                token = object()
                self._bpim2_retries[row_key] = token

                def retry():
                    if self._bpim2_retries.get(row_key) is token:
                        del self._bpim2_retries[row_key]
                        self._store_bpim2(result, bpi_detail, key, attempt + 1)

                QTimer.singleShot(1000 << attempt, retry)
            return
        if db.current_history and db.current_history[:3] == key[3:6]:
            db.broadcast_history_cursong_data(*db.current_history)
        self.result_database.broadcast_today_updates_data(self.start_time_with_offset)
        self.result_database.broadcast_today_stats_data(self.start_time_with_offset)
        if self.score_viewer:
            self.score_viewer.refresh_data()

    def manual_music_select_import(self):
        """選曲画面から認識したスコアを確認して手動登録する"""
        if not self.screen_reader.is_select():
            return False

        detailed_result = self.screen_reader.read_music_select_screen()
        if not detailed_result:
            return False

        result = detailed_result.result
        if not (result and result.title and result.lamp and result.score is not None):
            return False

        dialog = MusicSelectScoreImportDialog(self.ui, result, self)
        if dialog.exec() != QDialog.Accepted:
            return False

        style, diff = self._parse_manual_chart(dialog.edited_chart, fallback_style=result.play_style)
        if not dialog.edited_title or style is None or diff is None:
            QMessageBox.warning(
                self,
                self.ui.manual_music_select_import.invalid_chart_title,
                self.ui.manual_music_select_import.invalid_chart_message,
            )
            return False

        result.title = dialog.edited_title
        result.play_style = style
        result.difficulty = diff

        # 曲名/譜面を編集した場合も、登録先の曲情報は編集後の内容に合わせる
        detailed_result.songinfo = self.result_database.song_database.search(
            title=result.title,
            play_style=result.play_style,
            difficulty=result.difficulty,
        ) or self.result_database.song_database.search(chart_id=result.chart_id)
        detailed_result._bpi_detail = None

        storage = self.result_database.database
        while storage is self.result_database.database:
            try:
                if not self._register_music_select_result(detailed_result):
                    return False
            except Exception:
                logger.exception("手動登録に失敗")
                if QMessageBox.warning(self, "保存失敗", "編集したスコアの保存を再試行しますか？",
                                       QMessageBox.Retry | QMessageBox.Cancel) == QMessageBox.Retry:
                    continue
                return False
            self.statusBar().showMessage(
                self.ui.manual_music_select_import.registered.format(result=result), 10000)
            return True
        return False

    def official_csv_import(self):
        """貼り付けられた公式サイトCSVを自己ベストとして登録する。"""
        worker = getattr(self, "_official_csv_worker", None)
        if worker and worker.isRunning():
            self._official_csv_progress.show()
            self._official_csv_progress.raise_()
            return False

        dialog = OfficialCsvImportDialog(
            self.ui,
            getattr(self.config, "official_csv_import_style", "SP"),
            self,
        )
        if dialog.exec() != QDialog.Accepted:
            return False

        if not dialog.csv_text.strip():
            QMessageBox.warning(
                self,
                self.ui.official_csv_import.parse_error_title,
                self.ui.official_csv_import.empty,
            )
            return False

        parsed = parse_official_csv(dialog.csv_text)
        if parsed.errors:
            details = "\n".join(parsed.errors[:10])
            if len(parsed.errors) > 10:
                details += f"\n... ({len(parsed.errors) - 10} more)"
            QMessageBox.warning(
                self,
                self.ui.official_csv_import.parse_error_title,
                details,
            )
            return False

        importer = OfficialCsvImporter(self.result_database)
        plan = importer.build_plan(parsed.bests, dialog.selected_style)
        if plan.delete_indexes:
            correction_dialog = OfficialCsvCorrectionDialog(
                self.ui,
                plan.corrections,
                len(plan.delete_indexes),
                self,
            )
            if correction_dialog.exec() != QDialog.Accepted:
                return False

        total = len(plan.results)
        self._official_csv_progress = QProgressDialog(
            self.ui.status.processing,
            "",
            0,
            max(total, 1),
            self,
        )
        self._official_csv_progress.setWindowTitle(self.ui.official_csv_import.title)
        self._official_csv_progress.setCancelButton(None)
        self._official_csv_progress.setWindowModality(Qt.WindowModal)
        self._official_csv_progress.setMinimumDuration(0)
        self._official_csv_progress.setValue(0)

        self._official_csv_worker = OfficialCsvImportWorker(importer, plan, self)
        self._official_csv_pending_style = dialog.selected_style_name
        self._official_csv_worker.progress.connect(self._on_official_csv_progress)
        self._official_csv_worker.completed.connect(self._on_official_csv_completed)
        self._official_csv_worker.error.connect(self._on_official_csv_error)
        self._official_csv_worker.start()
        return True

    def _on_official_csv_progress(self, current, total):
        self._official_csv_progress.setMaximum(max(total, 1))
        self._official_csv_progress.setValue(current)
        self._official_csv_progress.setLabelText(
            f"{self.ui.status.processing} {current}/{total}"
        )

    def _on_official_csv_completed(self, result):
        self._official_csv_progress.setValue(self._official_csv_progress.maximum())
        self._official_csv_progress.close()
        self.config.official_csv_import_style = self._official_csv_pending_style
        self.config.save_config()
        if self.score_viewer:
            self.score_viewer.refresh_data()
        current_title = self.screen_reader.last_select_title
        current_style = self.screen_reader.last_select_style
        current_difficulty = self.screen_reader.last_select_difficulty
        if current_title and current_style is not None and current_difficulty is not None:
            self.result_database.broadcast_history_cursong_data(
                title=current_title,
                style=current_style,
                difficulty=current_difficulty,
            )
        self.result_database.broadcast_today_updates_data(self.start_time_with_offset)
        self.result_database.broadcast_today_stats_data(self.start_time_with_offset)
        QMessageBox.information(
            self,
            self.ui.message.completed_title,
            self.ui.official_csv_import.completed.format(
                imported=result.imported,
                skipped=result.skipped,
                charts=result.corrected_charts,
                deleted=result.deleted,
                unknown=result.unknown_charts,
            ),
        )

    def _on_official_csv_error(self, message):
        self._official_csv_progress.close()
        QMessageBox.critical(
            self,
            self.ui.message.error_title,
            self.ui.official_csv_import.error.format(message=message),
        )
    
    @perf.timed
    def process_play_mode(self):
        """プレー画面での処理"""
        tmp = self.screen_reader.get_judge_from_play_screen(self.last_play_mode)
        # logger.debug(f"mode:{self.last_play_mode}, self.current_judge = {self.current_judge}")
        if tmp:
            self.current_judge = tmp
        api = self.__dict__.get("_developer_api_state")
        if api and self._developer_api_fresh:
            api.judge(tmp)
        # TODO 多分websocketなのでプレイ中に都度送信しても負荷が低い
        # self.result_database.broadcast_graph_data(self.start_time_with_offset)
    
    @perf.timed
    def process_result_mode(self):
        """リザルト画面での処理"""
        try:
            if self._result_screen_handled:
                api = self.__dict__.get("_developer_api_state")
                if api:
                    api.result_already_handled()
                return False
            if any(
                detail is not None and row.timestamp == self.result_timestamp
                for row, detail in self._pending_saves.values()
            ):
                return False

            detailed_result = self.screen_reader.read_result_screen()
            if not detailed_result or not detailed_result.result:
                return False
            result = detailed_result.result
            result.average_release = self._pending_average_release
            if result.option is None or not result.option.valid:
                logger.warning(f"result skipped until option is recognized: {result}")
                return False
            result.timestamp = self.result_timestamp
            if result and result.chart_id:
                if result == self.result_pre:
                    try:
                        self._reconcile_lane_chart_with_result(detailed_result)
                        self._apply_lane_layout_to_result(result)
                    except Exception:
                        logger.warning("レーン補正に失敗", exc_info=True)
                    # DBxの場合の処理
                    if result.option.battle and result.lamp == clear_lamp.assist:
                        if result.judge.cb == 0:
                            # CB0ならフルコンにする
                            result.lamp = clear_lamp.fc
                        elif self.current_option is not None and self.current_option.option_gauge is not None:
                            # ゲージを検出できていた場合、そのゲージにする
                            result.lamp = self.current_option.option_gauge.convert()
                    api = self.__dict__.get("_developer_api_state")
                    if api:
                        api.track_result(result)
                    self._persist_record(result, detailed_result)
                self.result_pre = result
        except Exception:
            logger.exception("リザルト処理エラー")

    def _retry_saves(self):
        for key, (result, detail) in list(self._pending_saves.items()):
            self._persist_record(result, detail, key=key)

    def _persist_record(self, result, detail=None, attempt=0, key=None):
        if key is None:
            key = ("result", id(result))
        try:
            status = self.result_database.persist_one(result)
        except Exception:
            self._pending_saves[key] = (result, detail)
            self._retry_action.setVisible(True)
            self.statusBar().showMessage("記録が未保存です。メニューから再試行できます")
            if attempt < 2:
                def retry():
                    if not self._closing and self._pending_saves.get(key) is pending:
                        self._persist_record(result, detail, attempt + 1, key)
                pending = self._pending_saves[key]
                QTimer.singleShot(1000 << attempt, retry)
            return

        api = self.__dict__.get("_developer_api_state")
        if api and detail is not None:
            api.result_status(result, detail, status)
        retried = self._pending_saves.pop(key, None)
        if retried and not self._pending_saves and status != "rejected":
            self.statusBar().showMessage("未保存の記録を保存しました", 5000)
        self._retry_action.setVisible(bool(self._pending_saves))
        if status == "rejected":
            return
        same_result = detail is not None and result.timestamp == self.result_timestamp
        current = same_result and self.current_mode == detect_mode.result
        pending_until = self.__dict__.get("_result_save_until")
        if current:
            self._set_result_screen_handled(True)
        elif (same_result and self.current_mode == detect_mode.init and pending_until is not None
              and time.monotonic() <= pending_until):
            self._result_saved_in_init = True
            self._set_result_screen_handled(True)
        if status != "saved":
            return

        def notify(fn, *args):
            try:
                fn(*args)
            except Exception:
                logger.exception("保存後の処理に失敗: %s", fn)

        db = self.result_database
        if detail is None:
            self.play_count += 1
            self.today_judge += result.judge
            notify(db.broadcast_graph_data, self.start_time_with_offset)
        else:
            notify(db.broadcast_today_updates_data, self.start_time_with_offset)
            notify(self.fetch_bpim2_async, detail)
            if self.score_viewer:
                notify(self.score_viewer.refresh_data)
            if current:
                notify(self.voice_guidance.personal_best, result)
                notify(self.voice_guidance.announce, 'result_saved', 'リザルトを保存しました')
                notify(self._save_current_image, detail)
                notify(db.broadcast_history_cursong_data, result.title, result.play_style,
                       result.difficulty, result.option.battle, result.playspeed)
        notify(db.broadcast_today_stats_data, self.start_time_with_offset)

    def _save_current_image(self, detailed_result):
        if self.save_image(
            skip_no_update=self.config.autosave_image_mode == config_autosave_image.only_updates,
            detailed_result=detailed_result,
            cache_only=self.config.autosave_image_mode == config_autosave_image.invalid,
        ):
            result = detailed_result.result
            self.last_saved_song = get_title_with_chart(result.title, result.play_style, result.difficulty)

    def _reconcile_lane_chart_with_result(self, detailed_result):
        """リザルトの曲情報を今回と次回のレーン解析対象へ反映する。"""
        result = detailed_result.result if detailed_result else None
        if not result or not result.title or not result.play_style or not result.difficulty:
            return False

        # クイックリスタートでは選曲画面を通らないため、次のプレー開始時は
        # 直前のリザルトで確認できた曲・譜面を引き継ぐ。
        self.screen_reader.last_select_title = result.title
        self.screen_reader.last_select_style = result.play_style
        self.screen_reader.last_select_difficulty = result.difficulty
        return self.random_lane_analysis.correct_result_chart(
            title=result.title,
            style=result.play_style.name,
            difficulty=result.difficulty.name.upper(),
            level=getattr(detailed_result, "level", None),
        )

    def _apply_lane_layout_to_result(self, result):
        if result is None:
            return
        lane_layout = self.random_lane_analysis.get_result_lane_layout()
        if lane_layout:
            result.lane_layout = lane_layout

    def process_option_mode(self):
        """オプション画面での処理"""
        self.current_option = self.screen_reader.read_option_screen()
        self.result_database.broadcast_option_data(self.current_option)
    
    def closeEvent(self, event):
        """アプリ終了時に実行する処理"""
        worker = getattr(self, "_official_csv_worker", None)
        if self._active_imports or self._switching_account:
            self.statusBar().showMessage("データ取込・アカウント切替の終了を待ってください", 5000)
            event.ignore()
            return
        if worker and worker.isRunning():
            QMessageBox.warning(
                self,
                self.ui.official_csv_import.title,
                self.ui.official_csv_import.in_progress,
            )
            event.ignore()
            return
        if self._shutdown_complete:
            event.accept()
            return
        if self._closing:
            event.ignore()
            return
        if self._pending_saves:
            answer = QMessageBox.question(
                self, "未保存の記録", "未保存の記録があります。破棄して終了しますか？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
        self._closing = True
        developer_server = self.__dict__.get("_developer_api_server")
        if developer_server is not None:
            self._developer_api_state = None
            developer_server.stop(timeout=0)
        self._mobile_score_discovery.close()
        self.rival_manager.shutdown()
        self._bpim2_retries.clear()
        self._bpim2_requests.clear()
        # アカウント切替・終了前に、元の保存先で待機中の画像を確定する。
        for finish in list(self.__dict__.get("_pending_images", {}).values()):
            finish(None)
        self._resource_stop.set()
        event.ignore()
        self.setEnabled(False)
        self.statusBar().showMessage("終了処理中...")

        # バックグラウンド処理を停止する間、画面認識を進めない。
        self.main_timer.stop()
        self.display_timer.stop()
        self.select_bpim2_timer.stop()

        self._waiting_for_capture = True
        self.shutdown_retry_timer = QTimer(self)
        self.shutdown_retry_timer.timeout.connect(self._finish_shutdown)
        self.shutdown_retry_timer.start(100)
        self._finish_shutdown()

    def _shutdown_dependencies(self):
        """Run once after Spout has released its context. Only unfinished stops are polled."""
        from concurrent.futures import ThreadPoolExecutor

        def optional(name, action, *args, **kwargs):
            try:
                action(*args, **kwargs)
            except Exception:
                logger.exception("終了時の%sに失敗", name)

        def open_playbook():
            if not webbrowser.open(PLAYBOOK_URL):
                logger.warning("既定のブラウザでPLAYBOOKを開けませんでした")

        optional("OBS終了トリガー", self.execute_obs_triggers, "app_end")
        optional("ホットキー解除", self.remove_global_hotkeys)
        optional("ウィンドウ位置保存", self.save_window_geometry)
        if self.config.enable_autotweet:
            optional("ツイート", self.tweet)
        if self.config.open_playbook_on_exit and not self._playbook_open_attempted:
            self._playbook_open_attempted = True
            optional("PLAYBOOK起動", open_playbook)
        if self.score_viewer is not None:
            optional("スコアビューワ終了", self.score_viewer.close)

        # Keep blocking file operations and server joins off the Qt event loop.
        # Serialize the export before closing the SQLite connection.
        pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shutdown")
        self._shutdown_pool = pool
        db = self.result_database
        csv_path = self.config.csv_export_path or None

        def background(action, before=None):
            future = None

            def poll():
                nonlocal future
                if future is None:
                    if before is not None and not before.done():
                        return False
                    future = pool.submit(action)
                    return False
                if not future.done():
                    return False
                done, future = future, None
                return done.result() is not False
            return poll

        export = pool.submit(optional, "CSV出力", db.write_best_csv, csv_path=csv_path)
        self._shutdown_pending = {
            "OIV": lambda: self.otoge_input_viewer_client.stop(timeout=0),
            "音声停止要求": self.voice_guidance.shutdown,
            "ライバル取得": self.rival_manager.shutdown,
            "レーン解析": lambda: self.random_lane_analysis.set_enabled(False),
            "オーバーレイ": self.game_overlay.close,
            "OBS": lambda: self.obs_manager.disconnect(timeout=0),
            "カタログ": background(self.html_catalog_server.stop),
            "CSV・配信停止": background(db.shutdown_servers, export),
        }
        developer_server = self.__dict__.get("_developer_api_server")
        if developer_server is not None:
            self._developer_api_state = None
            self._shutdown_pending["Developer API"] = lambda: developer_server.stop(timeout=0)
        if bpim2_savecache is not None:
            self._shutdown_pending["BPIM2"] = background(
                lambda: optional("BPIM2キャッシュ保存", bpim2_savecache))

    def _finish_shutdown(self):
        if self._shutdown_complete:
            return
        timer = self.shutdown_retry_timer
        if timer is not None:
            timer.stop()
        try:
            if self._waiting_for_capture:
                if not self.obs_manager.spout_capture.stop(timeout=0):
                    self.statusBar().showMessage("終了待機中: Spout")
                    return
                self._shutdown_dependencies()
                self._waiting_for_capture = False

            for name, stop in list(self._shutdown_pending.items()):
                try:
                    if stop() is not False:
                        del self._shutdown_pending[name]
                except Exception:
                    logger.exception("%sの停止に失敗。再試行します", name)

            waiting = list(self._shutdown_pending)
            thread = getattr(getattr(self, "result_database", None), "ws_thread", None)
            if thread and thread.is_alive():
                waiting.append("WebSocket")
            if not self.voice_guidance.is_finished():
                waiting.append("音声")
            if waiting:
                self.statusBar().showMessage("終了待機中: " + "、".join(waiting))
                return
            if self._shutdown_pool is not None:
                self._shutdown_pool.shutdown(wait=False)
            logger.info("アプリケーション終了")
            self._shutdown_complete = True
            self.close()
        finally:
            if timer is not None and not self._shutdown_complete:
                timer.start(100)

    def tweet(self):
        '''成果ツイート'''
        msg = f"plays:{self.play_count}, notes:{self.today_judge.notes:,}, {self.today_judge.score_rate*100:.2f}%\n"
        if self.config.enable_judge:
            msg += f"(PG:{self.today_judge.pg:,}, GR:{self.today_judge.gr:,}, GD:{self.today_judge.gd:,}, BD:{self.today_judge.bd:,}, PR:{self.today_judge.pr:,}, CB:{self.today_judge.cb:,})\n"

        ontime = datetime.datetime.now() - datetime.datetime.fromtimestamp(self.start_time)
        msg += f"uptime: {str(ontime).split('.')[0]}\n"

        if self.config.enable_folder_updates:
            msg += self._collect_today_updates()
        date = datetime.datetime.fromtimestamp(self.start_time)
        msg += f"({date.year}/{date.month:02d}: {self.result_database.get_monthly_notes():,})\n"
        msg += '#INFINITAS_daken_counter\n'
        encoded_msg = urllib.parse.quote(msg)
        webbrowser.open(f"https://twitter.com/intent/tweet?text={encoded_msg}")

    def _collect_today_updates(self) -> str:
        '''本日のリザルトからレベル別ランプ更新数・新規AA/AAA/MAX-数を集計'''
        # 本日のresultモードのリザルトを収集
        today_results = []
        for r in reversed(self.result_database.results):
            if r.detect_mode == detect_mode.result:
                if r.timestamp >= self.start_time_with_offset:
                    today_results.append(r)
                else:
                    break

        if not today_results:
            return ""

        # SP/DPそれぞれで集計
        sp_results = [r for r in today_results if r.play_style == play_style.sp]
        dp_results = [r for r in today_results if r.play_style == play_style.dp]

        has_sp = len(sp_results) > 0
        has_dp = len(dp_results) > 0
        both = has_sp and has_dp

        lines = []
        if has_sp:
            if both:
                lines.append("(SP)")
            lines.extend(self._collect_updates_for_style(sp_results))
        if has_dp:
            if both:
                lines.append("(DP)")
            lines.extend(self._collect_updates_for_style(dp_results))

        return '\n'.join(lines) + '\n' if lines else ""

    def _collect_updates_for_style(self, results) -> list:
        '''指定されたリザルト群からレベル別の成果を集計してリストで返す'''
        # ランプ更新の集計 (同一譜面は最良のもののみ)
        best_lamp_updates = {}
        for r in results:
            if r.pre_lamp and r.lamp.value > r.pre_lamp.value:
                if r.chart_id not in best_lamp_updates or r.lamp.value > best_lamp_updates[r.chart_id].lamp.value:
                    best_lamp_updates[r.chart_id] = r

        # スコアランク更新の集計 (同一譜面は最良のもののみ)
        best_scores = {}
        for r in results:
            if r.notes and r.score:
                if r.chart_id not in best_scores or r.score > best_scores[r.chart_id].score:
                    best_scores[r.chart_id] = r

        # レベル別に統合して集計: {level: {項目名: count}}
        updates_by_level = {}

        # ランプ更新を集計
        for r in best_lamp_updates.values():
            songinfo = self.result_database.song_database.search(chart_id=r.chart_id)
            lv = self._get_tweet_level_key(songinfo)
            if lv not in updates_by_level:
                updates_by_level[lv] = {}
            lamp_name = r.lamp.name.upper()
            updates_by_level[lv][lamp_name] = updates_by_level[lv].get(lamp_name, 0) + 1

        # スコアランク更新を集計
        for r in best_scores.values():
            if not r.notes or not r.score:
                continue
            rate = r.score / (r.notes * 2)
            pre_rate = r.pre_score / (r.notes * 2) if r.pre_score else 0
            rank_name = None
            if rate > 17/18 and pre_rate <= 17/18:
                rank_name = 'MAX-'
            elif rate > 16/18 and pre_rate <= 16/18:
                rank_name = 'AAA'
            elif rate > 14/18 and pre_rate <= 14/18:
                rank_name = 'AA'
            if rank_name:
                songinfo = self.result_database.song_database.search(chart_id=r.chart_id)
                lv = self._get_tweet_level_key(songinfo)
                if lv not in updates_by_level:
                    updates_by_level[lv] = {}
                updates_by_level[lv][rank_name] = updates_by_level[lv].get(rank_name, 0) + 1

        if not updates_by_level:
            return []

        # ランプ・ランクの表示順序
        display_order = ['EASY', 'CLEAR', 'HARD', 'EXH', 'FC', 'AA', 'AAA', 'MAX-']

        lines = []
        for lv in sorted(updates_by_level.keys()):
            items = updates_by_level[lv]
            parts = []
            for key in display_order:
                if key in items:
                    parts.append(f"{key}+{items[key]}")
            # display_orderに含まれないものも念のため出力
            for key in sorted(items.keys()):
                if key not in display_order:
                    parts.append(f"{key}+{items[key]}")
            if parts:
                lv_str = self._format_tweet_level_key(lv)
                lines.append(f"{lv_str} {', '.join(parts)}")

        return lines

    def _get_tweet_level_key(self, songinfo):
        """ツイート集計用のレベルキーを返す。必要なら片手難易度帯を含める。"""
        level = int(songinfo.level) if songinfo and getattr(songinfo, 'level', None) else 0
        use_katate = (
            self.config.enable_katate_difficulty_display
            and self.config.enable_katate_tweet_grouping
            and level in (11, 12)
        )
        if use_katate:
            band = getattr(songinfo, f'katate_{level}', None)
            if band:
                return (level, int(band))
        return (level, 0)

    def _format_tweet_level_key(self, level_key):
        """ツイート集計用のレベルキーを表示文字列へ変換する。"""
        level, band = level_key
        if not level:
            return "☆?"
        if band:
            return f"☆{level}-{band}"
        return f"☆{level}"

    def write_bpi_csv(self):
        '''BPI Manager用csvの出力'''
        self.result_database.write_bpi_csv(play_style.sp)
        self.result_database.write_bpi_csv(play_style.dp)
        QMessageBox.information(
            self,
            "BPI Manager用csv出力機能",
            "bpi_sp.txt, bpi_dp.txtを出力しました。ファイルを開いてコピー&ペーストしてください。"
        )


def check_resource(resource_stop):
    storage = StorageAccessor()
    storage.connect_client()
    if storage.client is None:
        logger.info("Cloud resource updates unavailable; using bundled inf-notebook resources.")
        return
    update_and_reload(storage, resource_stop)


def main(config=None, updater=None):
    """メイン関数"""
    resource_stop = threading.Event()
    threading.Thread(target=check_resource, args=(resource_stop,), daemon=True).start()

    # WebEngine is loaded lazily when a log overlay is first displayed.
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.aboutToQuit.connect(resource_stop.set)
    app.setStyle("Fusion")  # モダンなスタイルを適用
    apply_application_theme(app, config.theme if config is not None else 'system')
    
    window = MainWindow(config=config, updater=updater, resource_stop=resource_stop)
    window.setWindowIcon(QIcon('src/icon.ico'))
    window.show()
    
    return app.exec()


def show_already_running_message():
    """多重起動を拒否したことを利用者へ通知する。"""
    app = QApplication.instance() or QApplication(sys.argv)
    QMessageBox.information(
        None,
        "INFINITAS打鍵カウンタ",
        "INFINITAS打鍵カウンタはすでに起動しています。",
    )


if __name__ == "__main__":
    instance_lock = SingleInstanceLock()
    if not instance_lock.try_acquire():
        show_already_running_message()
        sys.exit(0)
    try:
        app_config = Config()
        updater = create_updater(app_config.include_prerelease_updates)
        if app_config.enable_auto_update:
            if updater.check_and_update():
                sys.exit(0)
        exit_code = main(config=app_config, updater=updater)
    finally:
        instance_lock.release()
    sys.exit(exit_code)
