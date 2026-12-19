"""
メインウィンドウUI - UIレイアウトと表示更新を担当
"""

from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                               QLabel, QGroupBox, QGridLayout, QPushButton,
                               QMessageBox, QSizePolicy)
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup
from html import escape
import time

try:
    import keyboard
    KEYBOARD_AVAILABLE = True
except ImportError:
    KEYBOARD_AVAILABLE = False

import sys, os
from src.classes import detect_mode
from src.logger import get_logger
from src.funcs import load_ui_text
from src.network_info import MobileScoreDiscovery
from src.score_viewer import ScoreViewer
from src.html_catalog import HtmlCatalogWindow
from src.theme import semantic_text_color
logger = get_logger(__name__)

# UIの型チェック用
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from src.ui_jp import UIText


class ElidedLabel(QLabel):
    """幅に収まらないプレーンテキストを1行で省略表示するラベル。"""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._full_text = str(text)
        self._update_elided_text()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_elided_text()

    def _update_elided_text(self):
        available_width = max(0, self.width() - self.contentsMargins().left()
                              - self.contentsMargins().right())
        display_text = self.fontMetrics().elidedText(
            self._full_text, Qt.ElideRight, available_width
        )
        super().setText(display_text)
        self.setToolTip(self._full_text if display_text != self._full_text else "")


class MainWindowUI(QMainWindow):
    """メインウィンドウのUIレイアウトを担当するクラス"""
    def __init__(self, config):
        super().__init__()
        self.config = config

        # UIテキストをロード
        self.ui:UIText = load_ui_text(self.config)
        
        # UIコンポーネントの参照はここで定義（サブクラスから使用可能）
        self.obs_status_label = None
        self.mode_label = None
        self.uptime_label = None
        self.keystroke_label = None
        self.result_count_label = None
        self.last_song_label = None
        self.mobile_score_url_label = None
        self._mobile_score_discovery = MobileScoreDiscovery()
        self._mobile_score_refresh_failed = False
        self.account_label = None
        self.account_menu = None
        self.save_image_button = None
        self.score_viewer = None
        self.html_catalog_window = None
        self.html_catalog_server_port = None
    
    def init_ui(self):
        """UI初期化"""
        # ウィンドウタイトル設定（言語対応）
        self.setWindowTitle(self.ui.window.main_title)
        
        self.restore_window_geometry()
        
        # メニューバーの作成
        self.create_menu_bar()
        
        # 中央ウィジェット
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # メインレイアウト
        main_layout = QVBoxLayout()
        central_widget.setLayout(main_layout)
        
        # ゲーム画面取得状態グループ
        obs_group = QGroupBox(self.ui.obs.connection_state)
        obs_layout = QHBoxLayout()
        self.obs_status_label = QLabel(self.ui.obs.not_connected)
        self.obs_status_label.setStyleSheet(
            f"color: {semantic_text_color('error')}; font-weight: bold;"
        )
        self.obs_status_label.setMinimumWidth(0)
        self.obs_status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        obs_layout.addWidget(self.obs_status_label)
        obs_group.setLayout(obs_layout)
        obs_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        main_layout.addWidget(obs_group)

        self.voice_warning_label = QLabel(self.ui.main.voicevox_unavailable)
        self.voice_warning_label.setWordWrap(True)
        self.voice_warning_label.setStyleSheet(
            f"color: {semantic_text_color('error')}; font-weight: bold;"
        )
        self.voice_warning_label.hide()
        main_layout.addWidget(self.voice_warning_label)
        
        # 状態情報グループ
        status_group = QGroupBox(self.ui.main.other_info)
        status_layout = QGridLayout()
        
        # ラベル作成
        status_layout.addWidget(QLabel(self.ui.account.current), 0, 0)
        self.account_label = QLabel()
        status_layout.addWidget(self.account_label, 0, 1)

        status_layout.addWidget(QLabel(self.ui.main.current_mode), 1, 0)
        self.mode_label = QLabel(self.ui.mode.init)
        status_layout.addWidget(self.mode_label, 1, 1)
        
        status_layout.addWidget(QLabel(self.ui.main.ontime), 2, 0)
        self.uptime_label = QLabel("00:00:00")
        status_layout.addWidget(self.uptime_label, 2, 1)
        
        status_layout.addWidget(QLabel(self.ui.main.today_notes), 3, 0)
        self.keystroke_label = QLabel("0")
        status_layout.addWidget(self.keystroke_label, 3, 1)
        
        status_layout.addWidget(QLabel(self.ui.main.num_saved_results), 4, 0)
        self.result_count_label = QLabel("0")
        status_layout.addWidget(self.result_count_label, 4, 1)
        
        status_layout.addWidget(QLabel(self.ui.main.last_saved_song), 5, 0)
        self.last_song_label = ElidedLabel("---")
        status_layout.addWidget(self.last_song_label, 5, 1)

        status_layout.addWidget(QLabel(self.ui.main.random_lane), 6, 0)
        self.random_lane_label = ElidedLabel("---")
        status_layout.addWidget(self.random_lane_label, 6, 1)

        status_layout.addWidget(QLabel(self.ui.main.mobile_score_url), 7, 0)
        self.mobile_score_url_label = QLabel("---")
        self.mobile_score_url_label.setWordWrap(True)
        self.mobile_score_url_label.setOpenExternalLinks(True)
        self.mobile_score_url_label.setTextFormat(Qt.RichText)
        self.mobile_score_url_label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        status_layout.addWidget(self.mobile_score_url_label, 7, 1)

        status_row_height = self.fontMetrics().height() + 8
        for row in range(8):
            status_layout.setRowMinimumHeight(row, status_row_height)
        
        status_group.setLayout(status_layout)
        status_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        main_layout.addWidget(status_group)

        # 拡大時の余白は保存ボタンより上へ集める
        main_layout.addStretch()
        
        # 画像保存ボタン
        save_button_layout = QHBoxLayout()
        self.save_image_button = QPushButton(self.ui.main.save_image)
        self.save_image_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.save_image_button.clicked.connect(self.save_image)
        save_button_layout.addWidget(self.save_image_button)
        main_layout.addLayout(save_button_layout)

        # ステータスバー
        status_bar = self.statusBar()
        status_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        status_bar.showMessage(self.ui.main.status_ready)
        self.refresh_account_ui()
    
    def create_menu_bar(self):
        """メニューバー作成"""
        menubar = self.menuBar()
        
        # ファイルメニュー
        file_menu = menubar.addMenu(self.ui.menu.file)
        
        config_action = QAction(self.ui.menu.base_config, self)
        config_action.triggered.connect(self.open_config_dialog)
        file_menu.addAction(config_action)
        
        obs_action = QAction(self.ui.menu.obs_config, self)
        obs_action.triggered.connect(self.open_obs_dialog)
        file_menu.addAction(obs_action)

        obs_template_action = QAction(self.ui.menu.obs_template, self)
        obs_template_action.triggered.connect(self.open_html_catalog)
        file_menu.addAction(obs_template_action)

        file_menu.addSeparator() ##############################################
        
        # 画像保存アクション
        save_image_action = QAction(self.ui.menu.save_image, self)
        save_image_action.setShortcut("F6")
        save_image_action.triggered.connect(self.save_image)
        file_menu.addAction(save_image_action)

        manual_music_select_import_action = QAction(self.ui.menu.manual_music_select_import, self)
        manual_music_select_import_action.setShortcut("F7")
        manual_music_select_import_action.triggered.connect(self.manual_music_select_import)
        file_menu.addAction(manual_music_select_import_action)

        official_csv_import_action = QAction(self.ui.menu.official_csv_import, self)
        official_csv_import_action.triggered.connect(self.official_csv_import)
        file_menu.addAction(official_csv_import_action)
        
        file_menu.addSeparator() ##############################################
        
        exit_action = QAction(self.ui.menu.exit, self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # ツールメニュー
        tool_menu = menubar.addMenu(self.ui.menu.tool)
        
        tweet_action = QAction(self.ui.menu.tweet, self)
        tweet_action.triggered.connect(self.tweet)
        tool_menu.addAction(tweet_action)
        score_viewer_action = QAction(self.ui.menu.score_viewer, self)
        score_viewer_action.triggered.connect(self.open_score_viewer)
        tool_menu.addAction(score_viewer_action)
        bpi_action = QAction(self.ui.menu.write_bpi_csv, self)
        bpi_action.triggered.connect(self.write_bpi_csv)
        tool_menu.addAction(bpi_action)

        # アカウントメニュー
        self.account_menu = menubar.addMenu(self.ui.menu.account)
        self.account_menu.aboutToShow.connect(self.refresh_account_menu)
        self.refresh_account_menu()

        # 言語メニュー
        language_menu = menubar.addMenu(self.ui.menu.language)
        
        # アクショングループ（排他的選択）
        language_group = QActionGroup(self)
        language_group.setExclusive(True)
        
        # 日本語
        action_ja = QAction(self.ui.menu.japanese, self)
        action_ja.setCheckable(True)
        action_ja.setChecked(self.config.language == 'ja')
        action_ja.triggered.connect(lambda: self.change_language('ja'))
        language_group.addAction(action_ja)
        language_menu.addAction(action_ja)
        
        # English
        action_en = QAction(self.ui.menu.english, self)
        action_en.setCheckable(True)
        action_en.setChecked(self.config.language == 'en')
        action_en.triggered.connect(lambda: self.change_language('en'))
        language_group.addAction(action_en)
        language_menu.addAction(action_en)
        
        # ヘルプメニュー
        help_menu = menubar.addMenu(self.ui.menu.help)

        manual_update_action = QAction(self.ui.menu.manual_update, self)
        manual_update_action.triggered.connect(self.manual_update)
        help_menu.addAction(manual_update_action)

        help_menu.addSeparator()
        
        about_action = QAction(self.ui.menu.about, self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def open_html_catalog(self):
        """OBSへドラッグできるHTMLビューのカタログを開く。"""
        if self.html_catalog_window is None:
            self.html_catalog_window = HtmlCatalogWindow(
                self.config.obs_template_port,
                server_running=(
                    self.html_catalog_server_port == self.config.obs_template_port
                ),
                port_change_callback=self.change_html_catalog_port,
                language=self.config.language,
                parent=self,
            )
        self.html_catalog_window.show()
        self.html_catalog_window.raise_()
        self.html_catalog_window.activateWindow()

    def refresh_account_menu(self):
        if self.account_menu is None:
            return
        self.account_menu.clear()
        manage_action = QAction(self.ui.menu.manage_accounts, self)
        manage_action.triggered.connect(self.manage_accounts)
        self.account_menu.addAction(manage_action)
        self.account_menu.addSeparator()

        group = QActionGroup(self.account_menu)
        group.setExclusive(True)
        for account in self.config.accounts:
            action = QAction(account["name"], self.account_menu)
            action.setCheckable(True)
            action.setChecked(account["id"] == self.config.selected_account_id)
            action.triggered.connect(
                lambda checked=False, account_id=account["id"]: self.switch_account(account_id)
            )
            group.addAction(action)
            self.account_menu.addAction(action)
        self._account_action_group = group

    def refresh_account_ui(self):
        if self.account_label is None:
            return
        account = self.config.selected_account
        color = account.get("color", "#ffffff")
        rgb = tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))
        background = "#111111" if sum(rgb) >= 384 else "#ffffff"
        self.account_label.setText(account["name"])
        self.account_label.setStyleSheet(
            f"color: {color}; background-color: {background}; "
            f"border: 1px solid {color}; border-radius: 3px; "
            "font-weight: bold; padding: 2px 6px;"
        )
        self.refresh_account_menu()
    
    def restore_window_geometry(self):
        """ウィンドウ位置とサイズを復元"""
        self.setMinimumSize(450, 380)
        if self.config.main_window_geometry:
            import base64
            from PySide6.QtCore import QByteArray
            
            geometry_bytes = base64.b64decode(self.config.main_window_geometry)
            geometry = QByteArray(geometry_bytes)
            self.restoreGeometry(geometry)
        else:
            self.setGeometry(100, 100, 450, 380)
    
    def save_window_geometry(self):
        """ジオメトリを保存"""
        import base64
        
        geometry = self.saveGeometry()
        geometry_str = base64.b64encode(geometry.data()).decode('ascii')
        
        self.config.main_window_geometry = geometry_str
        self.config.save_config()
    
    def setup_global_hotkeys(self):
        """グローバルホットキーの設定"""
        if KEYBOARD_AVAILABLE:
            try:
                # F6キーをグローバルホットキーとして登録
                if hasattr(self, 'save_image_requested'):
                    keyboard.add_hotkey('f6', self.save_image_requested.emit, suppress=False)
                else:
                    keyboard.add_hotkey('f6', self.save_image, suppress=False)
                logger.info("グローバルホットキー (F6) を登録しました")
                if hasattr(self, 'manual_music_select_import_requested'):
                    keyboard.add_hotkey('f7', self.manual_music_select_import_requested.emit, suppress=False)
                else:
                    keyboard.add_hotkey('f7', self.manual_music_select_import, suppress=False)
                logger.info("グローバルホットキー (F7) を登録しました")
            except Exception as e:
                logger.error(f"グローバルホットキー登録エラー: {e}")
                logger.warning("グローバルホットキーの登録に失敗しました。管理者権限で実行してください。")
        else:
            logger.warning("keyboardライブラリが利用できません。グローバルホットキーは無効です。")
    
    def remove_global_hotkeys(self):
        """グローバルホットキーの解除"""
        if KEYBOARD_AVAILABLE:
            try:
                keyboard.remove_hotkey('f6')
                logger.info("グローバルホットキー (F6) を解除しました")
                keyboard.remove_hotkey('f7')
                logger.info("グローバルホットキー (F7) を解除しました")
            except Exception as e:
                logger.error(f"グローバルホットキー解除エラー: {e}")
    
    def update_voice_warning(self):
        unavailable = self.voice_guidance.poll_connection() is False
        self.voice_warning_label.setVisible(self.config.enable_voice_guidance and unavailable)

    def update_display(self):
        """表示更新"""
        try:
            # ゲーム画面取得状態
            full_status_msg, is_connected = self.obs_manager.get_status()
            status_msg = self.obs_manager.compact_status_message(full_status_msg)
            self.obs_status_label.setText(status_msg)
            self.obs_status_label.setToolTip(full_status_msg)
            if '<span' in status_msg:
                self.obs_status_label.setStyleSheet("font-weight: bold;")
            elif is_connected:
                self.obs_status_label.setStyleSheet(
                    f"color: {semantic_text_color('success')}; font-weight: bold;"
                )
            else:
                self.obs_status_label.setStyleSheet(
                    f"color: {semantic_text_color('error')}; font-weight: bold;"
                )

            # モード表示
            mode_names = {
                detect_mode.init: self.ui.mode.init,
                detect_mode.play: self.ui.mode.play,
                detect_mode.select: self.ui.mode.select,
                detect_mode.result: self.ui.mode.result,
                detect_mode.option: self.ui.mode.option
            }
            self.mode_label.setText(mode_names.get(self.current_mode, "不明"))

            # 起動時間
            elapsed = int(time.time() - self.start_time)
            hours = elapsed // 3600
            minutes = (elapsed % 3600) // 60
            seconds = elapsed % 60
            self.uptime_label.setText(f"{hours:02d}:{minutes:02d}:{seconds:02d}")

            # 統計情報
            self.today_keystroke_count = self.today_judge.notes
            self.keystroke_label.setText(str(self.today_keystroke_count))
            self.result_count_label.setText(str(self.play_count))
            self.last_song_label.setText(self.last_saved_song)
        except:
            import traceback
            logger.debug(traceback.format_exc())

        self._refresh_mobile_score_url()

    def _refresh_mobile_score_url(self):
        label = self.mobile_score_url_label
        if label is None:
            return
        try:
            text = self._mobile_score_url_text()
        except Exception:
            text = self.ui.main.mobile_score_url_unavailable
            if not self._mobile_score_refresh_failed:
                logger.debug("スマホ閲覧URLを更新できませんでした", exc_info=True)
                self._mobile_score_refresh_failed = True
        else:
            self._mobile_score_refresh_failed = False
        if label.text() != text:
            label.setText(text)

    def _mobile_score_url_text(self) -> str:
        enabled = bool(getattr(self.config, "mobile_score_server_enabled", False))
        port = getattr(self.config, "mobile_score_server_port", None)
        interface_name = getattr(self.config, "mobile_score_server_interface", "")
        url = self._mobile_score_discovery.poll(enabled, port, interface_name)
        if not enabled:
            return self.ui.main.mobile_score_url_disabled
        if not url:
            return self.ui.main.mobile_score_url_unavailable
        escaped_url = escape(url, quote=True)
        return f'<a href="{escaped_url}">{escaped_url}</a>'

    def open_score_viewer(self):
        """スコアビューワを開く"""
        try:
            # 既に開いている場合は前面に表示
            if self.score_viewer is not None and self.score_viewer.isVisible():
                self.score_viewer.raise_()
                self.score_viewer.activateWindow()
                return
            
            # result_databaseが存在するか確認
            if not hasattr(self, 'result_database') or self.result_database is None:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(
                    self,
                    "警告",
                    "プレーログデータベースが初期化されていません。"
                )
                return
            
            # スコアビューワを作成
            rival_manager = getattr(self, 'rival_manager', None)
            self.score_viewer = ScoreViewer(self.config, self.result_database, rival_manager=rival_manager, parent=self)
            self.score_viewer.show()
            
            from src.logger import get_logger
            logger = get_logger(__name__)
            logger.info("スコアビューワを起動しました")
        
        except Exception as e:
            from src.logger import get_logger
            logger = get_logger(__name__)
            logger.exception("スコアビューワ起動エラー")
            
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(
                self,
                "エラー",
                f"スコアビューワの起動に失敗しました:\n{str(e)}"
            )
    
    def on_result_updated(self):
        """
        プレーログが更新された時に呼ばれる
        （既存のメソッドに追加するか、新規作成）
        """
        # ... 既存の更新処理 ...
        
        # スコアビューワが開いている場合は更新
        if self.score_viewer is not None and self.score_viewer.isVisible():
            self.score_viewer.refresh_data()

    def change_language(self, language: str):
        """
        言語を変更してアプリケーションを再起動
        
        Args:
            language: 言語コード ('ja' or 'en')
        """
        if language == self.config.language:
            # 既に同じ言語の場合は何もしない
            return
        
        # 設定を保存
        self.config.language = language
        self.config.save_config()
        
        if language == 'en':
            QMessageBox.information(
                self,
                "Language Changed",
                "The new language will be applied when you restart the application."
            )
        else:
            QMessageBox.information(
                self,
                "言語設定変更",
                "言語設定を変更しました。\n次回起動時に反映されます。"
            )
        
    # 以下のメソッドはサブクラスで実装される
    def open_config_dialog(self):
        """設定ダイアログを開く（サブクラスで実装）"""
        raise NotImplementedError
    
    def open_obs_dialog(self):
        """OBS制御設定ダイアログを開く（サブクラスで実装）"""
        raise NotImplementedError
    
    def show_about(self):
        """バージョン情報表示（サブクラスで実装）"""
        raise NotImplementedError

    def manual_update(self):
        """手動アップデート（サブクラスで実装）"""
        raise NotImplementedError
    
    def save_image(self):
        """画像保存処理（サブクラスで実装）"""
        raise NotImplementedError

    def manual_music_select_import(self):
        """選曲画面から手動でスコア登録（サブクラスで実装）"""
        raise NotImplementedError

    def official_csv_import(self):
        """公式サイトCSVを登録（サブクラスで実装）"""
        raise NotImplementedError
    
    def tweet(self):
        """ツイート作成 (サブクラスで実装)"""
        raise NotImplementedError
    
    def write_bpi_csv(self):
        '''BPIM用csvの作成 (サブクラスで実装)'''
        raise NotImplementedError

    def manage_accounts(self):
        """アカウント登録画面を開く（サブクラスで実装）"""
        raise NotImplementedError

    def switch_account(self, account_id):
        """使用アカウントを切り替える（サブクラスで実装）"""
        raise NotImplementedError
