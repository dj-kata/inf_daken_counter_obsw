"""
スコアビューワ（修正版）
全プレーログを集計して自己ベスト情報をテーブル表示
"""

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QCheckBox, QRadioButton, QButtonGroup, QLineEdit, QLabel, QGroupBox, QMessageBox
)
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QBrush, QPainter, QFont, QPen
from datetime import datetime
from typing import Dict, List, Optional
import traceback

from src.result import OneResult, DetailedResult, OneBestData
from src.result_database import ResultDatabase
from src.classes import play_style, difficulty, clear_lamp, detect_mode
from src.config import Config
from src.logger import get_logger
from src.funcs import *
from src.theme import set_item_background

logger = get_logger(__name__)


def format_average_release(release) -> tuple[str, str]:
    """平均リリース時間をプレーログ一覧用の概要と詳細へ整形する。"""
    histogram = getattr(release, 'histogram', None)
    if not isinstance(histogram, list) or not histogram:
        return "", ""

    values = [value for value in histogram if isinstance(value, (int, float))]
    if not values:
        return "", ""

    average = getattr(release, 'total', sum(values) / len(values))
    interval_seconds = getattr(release, 'interval_seconds', None)
    if not isinstance(interval_seconds, (int, float)) or interval_seconds <= 0:
        return "", ""

    def format_seconds(value):
        return f"{value:g}"

    summary = f"{average:.1f} / {len(histogram)}区間"
    lines = [
        f"平均: {average:.1f} ms",
        f"記録区間: {len(histogram)}（1区間{format_seconds(interval_seconds)}秒）",
        "",
    ]
    for index, value in enumerate(histogram):
        value_text = f"{value:.1f} ms" if isinstance(value, (int, float)) else "---"
        start = format_seconds(index * interval_seconds)
        end = format_seconds((index + 1) * interval_seconds)
        lines.append(f"{start}–{end}秒: {value_text}")
    return summary, "\n".join(lines)


class SortableItem(QTableWidgetItem):
    '''UserRoleに渡された数値でソートするための表アイテム。表示とソートを分ける時に使う。'''
    def __lt__(self, other):
        data1 = self.data(Qt.UserRole)
        data2 = other.data(Qt.UserRole)
        if data1 is not None and data2 is not None:
            return data1 < data2
            
        # データがない場合はデフォルトの比較（文字列比較）を行う
        return super().__lt__(other)

class WinLossBar(QWidget):
    """勝敗割合バー（クリックで勝ち/負けフィルタ切り替え）"""
    side_clicked = Signal(str)  # "my_wins", "rival_wins", "draws"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.my_wins = 0
        self.rival_wins = 0
        self.draws = 0
        self.rival_name = ""
        self.setFixedHeight(24)
        self.setMinimumWidth(200)
        self.setCursor(Qt.PointingHandCursor)
        self.hide()

    def set_data(self, my_wins: int, rival_wins: int, draws: int, rival_name: str):
        self.my_wins = my_wins
        self.rival_wins = rival_wins
        self.draws = draws
        self.rival_name = rival_name
        if my_wins + rival_wins + draws > 0:
            self.show()
        else:
            self.hide()
        self.update()

    def mousePressEvent(self, event):
        total = self.my_wins + self.rival_wins + self.draws
        if total == 0:
            return
        x = event.position().x()
        w = self.width()
        my_w = int(w * self.my_wins / total)
        draw_w = int(w * self.draws / total)
        if x < my_w:
            self.side_clicked.emit("my_wins")
        elif x >= my_w + draw_w:
            self.side_clicked.emit("rival_wins")
        else:
            self.side_clicked.emit("draws")

    def paintEvent(self, event):
        total = self.my_wins + self.rival_wins + self.draws
        if total == 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()

        # 割合の計算
        my_w = int(w * self.my_wins / total)
        draw_w = int(w * self.draws / total)
        rival_w = w - my_w - draw_w

        # MY BEST側（青系）
        if my_w > 0:
            painter.fillRect(0, 0, my_w, h, QColor(70, 130, 220))
        # 引き分け（灰色）
        if draw_w > 0:
            painter.fillRect(my_w, 0, draw_w, h, QColor(160, 160, 160))
        # ライバル側（赤系）
        if rival_w > 0:
            painter.fillRect(my_w + draw_w, 0, rival_w, h, QColor(220, 70, 70))

        # テキスト描画
        painter.setPen(QPen(QColor(255, 255, 255)))
        font = QFont()
        font.setBold(True)
        font.setPointSize(9)
        painter.setFont(font)

        # 左: MY BEST 勝数
        left_text = f"ME: {self.my_wins}"
        painter.drawText(4, 0, w, h, Qt.AlignLeft | Qt.AlignVCenter, left_text)

        # 右: ライバル勝数
        right_text = f"{self.rival_name}: {self.rival_wins}"
        painter.drawText(0, 0, w - 4, h, Qt.AlignRight | Qt.AlignVCenter, right_text)

        # 中央: 引き分け（スペースがあれば）
        if self.draws > 0 and draw_w > 30:
            painter.drawText(my_w, 0, draw_w, h, Qt.AlignCenter, f"{self.draws}")

        painter.end()


class ScoreViewer(QMainWindow):
    """スコアビューワウィンドウ"""
    
    # データ更新シグナル
    data_updated = Signal()
    
    def __init__(self, config: Config, result_database: ResultDatabase, rival_manager=None, parent=None):
        super().__init__(parent)

        self.config = config
        self.result_database = result_database
        self.rival_manager = rival_manager
        self.scores: Dict[tuple, OneBestData] = {}  # key: (title, style, difficulty, battle)
        self.current_selected_score: Optional[OneBestData] = None  # 現在選択中の譜面
        self._rival_win_filter: Optional[str] = None  # "my_wins", "rival_wins", "draws", or None
        self._rival_win_filter_name: str = ""  # フィルタ対象のライバル名
        self._challenges: Dict[tuple, str] = {}  # {(title, mode): rival_name}

        if self.rival_manager:
            self.rival_manager.rivals_loaded.connect(self._on_rivals_loaded)
        
        # ウィンドウ設定
        self.setWindowTitle("INFINITAS daken counter - Score Viewer")
        geo = self.config.score_viewer_geometry
        if geo and len(geo) == 4:
            self.setGeometry(geo[0], geo[1], geo[2], geo[3])
        else:
            self.setGeometry(100, 100, 1600, 800)
        
        # UI初期化
        self.init_ui()
        
        # データ読み込み
        self.load_scores()
        
        # 設定から選択状態を復元
        self.restore_filter_state()
        
        # テーブル更新
        self.update_table()
        
        logger.info("スコアビューワを起動しました")
    
    def init_ui(self):
        """UI初期化"""
        # 中央ウィジェット
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # メインレイアウト
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(5, 5, 5, 5)  # 最小限のマージン
        main_layout.setSpacing(5)  # 要素間のスペースを小さく
        central_widget.setLayout(main_layout)
        
        # 上部エリア（左右分割）
        top_widget = self.create_top_widget()
        main_layout.addWidget(top_widget)

        # ライバル勝敗フィルター表示ラベル
        self._rival_filter_label = QLabel()
        self._rival_filter_label.setStyleSheet(
            "color: white; background-color: #D04040; padding: 4px 8px; font-weight: bold;"
        )
        self._rival_filter_label.setCursor(Qt.PointingHandCursor)
        self._rival_filter_label.mousePressEvent = lambda e: self._clear_rival_win_filter()
        self._rival_filter_label.hide()
        main_layout.addWidget(self._rival_filter_label)

        # メインテーブル
        self.table = QTableWidget()
        self.setup_table()
        main_layout.addWidget(self.table)
        
        # テーブル選択イベント
        self.table.itemSelectionChanged.connect(self.on_table_selection_changed)
        
        # ステータスバー
        self.statusBar().showMessage("準備完了")
    
    def create_top_widget(self) -> QWidget:
        """上部ウィジェットを作成（左:フィルタ、中央:プレーログ、右:ライバル欄）"""
        widget = QWidget()
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)  # マージンを0に
        layout.setSpacing(10)  # 左右の要素間のスペース
        widget.setLayout(layout)
        
        # 左側: フィルターエリア
        filter_widget = self.create_filter_widget()
        layout.addWidget(filter_widget, alignment=Qt.AlignTop)  # 上揃え
        
        # 中央: プレーログ表示部
        playlog_widget = self.create_playlog_widget()
        layout.addWidget(playlog_widget, alignment=Qt.AlignTop)  # 上揃え
        
        # 右側: ライバル欄
        rival_widget = self.create_rival_widget()
        layout.addWidget(rival_widget, alignment=Qt.AlignTop)  # 上揃え
        
        return widget
    
    def create_filter_widget(self) -> QWidget:
        """フィルターウィジェットを作成"""
        # QFrameで囲む
        from PySide6.QtWidgets import QFrame
        frame = QFrame()
        # 枠線なし（デフォルト）
        
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)  # マージンを0に
        layout.setSpacing(5)  # 要素間のスペースを小さく
        frame.setLayout(layout)
        
        # サイズポリシーを設定（縦方向に伸びないように）
        from PySide6.QtWidgets import QSizePolicy
        frame.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        
        # 挑戦状モードチェックボックス
        self.challenge_checkbox = QCheckBox("挑戦状モード")
        self.challenge_checkbox.stateChanged.connect(self._on_challenge_mode_changed)
        layout.addWidget(self.challenge_checkbox)

        # 1行目: Style選択（ラジオボタン）
        style_layout = QHBoxLayout()
        style_group = QGroupBox("Play Style")
        
        # サイズポリシーを設定（必要最小限の高さ）
        style_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        
        style_group_layout = QHBoxLayout()
        style_group_layout.setContentsMargins(5, 5, 5, 5)  # グループボックス内のマージン
        style_group_layout.setSpacing(5)  # 要素間のスペース
        style_group.setLayout(style_group_layout)
        
        self.style_button_group = QButtonGroup()
        self.style_buttons = {}
        
        for idx, style in enumerate(['SP', 'DP', 'Battle']):
            rb = QRadioButton(style)
            self.style_button_group.addButton(rb, idx)
            rb.toggled.connect(self.on_filter_changed)
            self.style_buttons[style] = rb
            style_group_layout.addWidget(rb)
        
        # デフォルトでSPを選択
        self.style_buttons['SP'].setChecked(True)
        
        style_layout.addWidget(style_group)
        style_layout.addStretch()
        layout.addLayout(style_layout)
        
        # 2行目: レベル選択
        level_layout = QHBoxLayout()
        level_group = QGroupBox("Level")
        
        # サイズポリシーを設定（必要最小限の高さ）
        level_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        
        level_group_layout = QHBoxLayout()
        level_group_layout.setContentsMargins(5, 5, 5, 5)  # グループボックス内のマージン
        level_group_layout.setSpacing(5)  # 要素間のスペース
        level_group.setLayout(level_group_layout)
        
        # ALLチェックボックス
        self.level_all_checkbox = QCheckBox("ALL")
        self.level_all_checkbox.setChecked(True)
        self.level_all_checkbox.stateChanged.connect(self.on_level_all_changed)
        level_group_layout.addWidget(self.level_all_checkbox)
        
        # 各レベルのチェックボックス
        self.level_checkboxes = {}
        for level in range(1, 13):
            cb = QCheckBox(f"☆{level}")
            cb.setChecked(True)
            cb.stateChanged.connect(self.on_level_checkbox_changed)
            self.level_checkboxes[level] = cb
            level_group_layout.addWidget(cb)
        
        level_layout.addWidget(level_group)
        layout.addLayout(level_layout)
        
        # 3行目: 検索ボックス
        search_layout = QHBoxLayout()
        search_layout.setSpacing(5)  # 要素間のスペース
        search_label = QLabel("検索:")
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("曲名で検索...")
        self.search_box.setClearButtonEnabled(True)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._refresh_filters)
        self.search_box.textChanged.connect(self._on_search_changed)
        self.search_box.returnPressed.connect(self._apply_pending_search)
        
        search_layout.addWidget(search_label)
        search_layout.addWidget(self.search_box)
        search_layout.addStretch()
        layout.addLayout(search_layout)
        
        return frame
    
    def create_playlog_widget(self) -> QWidget:
        """プレーログ表示部ウィジェットを作成"""
        from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy
        frame = QFrame()
        
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        frame.setLayout(layout)
        
        # サイズポリシーを設定
        frame.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        
        # 上部：曲名と難易度 + 削除ボタン
        header_layout = QHBoxLayout()
        header_layout.setSpacing(5)
        
        # 曲名と難易度表示ラベル（必ず1行に収める）
        self.playlog_title_label = QLabel("")
        self.playlog_title_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        self.playlog_title_label.setWordWrap(False)  # 折り返し無効
        self.playlog_title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # 横方向は無視して省略
        header_layout.addWidget(self.playlog_title_label, 1)  # ストレッチファクター1
        
        # 削除ボタン
        self.delete_playlog_button = QPushButton("削除")
        self.delete_playlog_button.setMaximumWidth(80)
        self.delete_playlog_button.clicked.connect(self.on_delete_playlog)
        header_layout.addWidget(self.delete_playlog_button)
        
        layout.addLayout(header_layout)
        
        # プレーログテーブル
        self.playlog_table = QTableWidget()
        self.setup_playlog_table()
        
        # テーブルの高さを制限
        self.playlog_table.setMaximumHeight(120)
        
        layout.addWidget(self.playlog_table)
        
        return frame
    
    def setup_playlog_table(self):
        """プレーログテーブルの初期設定"""
        # 列定義
        columns = [
            'プレー/登録日時', 'ランプ', 'スコア', 'BP', 'playspeed',
            'プレーオプション', 'リリース(ms)',
        ]
        
        self.playlog_table.setColumnCount(len(columns))
        self.playlog_table.setHorizontalHeaderLabels(columns)
        
        # ヘッダー設定
        header = self.playlog_table.horizontalHeader()
        header.setStretchLastSection(True)
        
        # 列幅設定
        self.playlog_table.setColumnWidth(0, 150)  # プレー日時
        self.playlog_table.setColumnWidth(1, 100)  # ランプ
        self.playlog_table.setColumnWidth(2, 100)  # スコア
        self.playlog_table.setColumnWidth(3, 100)  # BP
        self.playlog_table.setColumnWidth(4, 80)   # playspeed
        self.playlog_table.setColumnWidth(5, 180)  # option
        self.playlog_table.setColumnWidth(6, 120)  # average release
        
        # 編集不可
        self.playlog_table.setEditTriggers(QTableWidget.NoEditTriggers)
        
        # 選択設定（行全体を選択）
        self.playlog_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.playlog_table.setSelectionMode(QTableWidget.SingleSelection)
        self.playlog_table.cellDoubleClicked.connect(self.on_playlog_double_clicked)
    
    def create_rival_widget(self) -> QWidget:
        """ライバル欄ウィジェットを作成"""
        from PySide6.QtWidgets import QFrame, QSizePolicy

        frame = QFrame()
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        frame.setLayout(layout)

        frame.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

        # 勝敗バー
        self.win_loss_bar = WinLossBar()
        self.win_loss_bar.side_clicked.connect(self._on_win_loss_bar_clicked)
        layout.addWidget(self.win_loss_bar)

        # ライバルテーブル
        self.rival_table = QTableWidget()
        self.setup_rival_table()
        self.rival_table.setMaximumHeight(250)

        layout.addWidget(self.rival_table)

        return frame
    
    def setup_rival_table(self):
        """ライバルテーブルの初期設定"""
        # 列定義
        columns = ['rank', 'player', 'lamp', 'score', 'BP', 'last played']

        self.rival_table.setColumnCount(len(columns))
        self.rival_table.setHorizontalHeaderLabels(columns)

        # ヘッダー設定
        header = self.rival_table.horizontalHeader()
        header.setStretchLastSection(True)

        # 列幅設定
        self.rival_table.setColumnWidth(0, 40)   # 順位
        self.rival_table.setColumnWidth(1, 150)  # プレーヤー名
        self.rival_table.setColumnWidth(2, 100)  # ランプ
        self.rival_table.setColumnWidth(3, 100)  # スコア
        self.rival_table.setColumnWidth(4, 100)  # ミスカウント
        self.rival_table.setColumnWidth(5, 150)  # 最終プレー日
        
        # 編集不可
        self.rival_table.setEditTriggers(QTableWidget.NoEditTriggers)

        # 選択モード（行単位）
        self.rival_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.rival_table.setSelectionMode(QTableWidget.SingleSelection)
        self.rival_table.itemSelectionChanged.connect(self._on_rival_selection_changed)
    
    def setup_table(self):
        """メインテーブルの初期設定"""
        # 列定義
        columns = [
            '挑戦者',
            'Lv',
            '非公式Lv',
            'Title',
            'difficulty',
            'lamp',
            'BPI',
            'score',
            'rate',
            'BP',
            'Option(best score)',
            'Option(min BP)',
            'last played'
        ]

        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)

        # ヘッダー設定
        header = self.table.horizontalHeader()
        header.setStretchLastSection(True)
        header.sectionClicked.connect(lambda _: self.save_filter_state())

        # 列幅設定
        self.table.setColumnWidth(0, 100)  # 挑戦者
        self.table.setColumnWidth(1, 60)   # Lv
        self.table.setColumnWidth(2, 80)   # 非公式Lv
        self.table.setColumnWidth(3, 600)  # Title
        self.table.setColumnWidth(4, 80)   # 譜面
        self.table.setColumnWidth(5, 100)  # ランプ
        self.table.setColumnWidth(6, 80)   # BPI
        self.table.setColumnWidth(7, 100)  # ベストスコア
        self.table.setColumnWidth(8, 100)  # スコアレート
        self.table.setColumnWidth(9, 80)   # 最小BP
        self.table.setColumnWidth(10, 200) # ベストスコア時オプション
        self.table.setColumnWidth(11, 200) # 最小BP時オプション
        self.table.setColumnWidth(12, 150) # 最終プレー日

        # 初期状態では非表示の列
        self.table.setColumnHidden(0, True)  # 挑戦者
        self.table.setColumnHidden(2, True)  # 非公式Lv
        self.table.setColumnHidden(6, True)  # BPI
        
        # ソート有効化
        self.table.setSortingEnabled(True)
        
        # 選択モード
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        
        # 編集不可
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setStyleSheet("font-size: 14px;")
    
    def load_scores(self):
        """全スコアを読み込んで集計。result_database.get_all_best_results()を使用。"""
        try:
            self.scores.clear()

            if not self.result_database:
                return

            # result_databaseの共通処理で全譜面の自己べを取得
            all_bests = self.result_database.get_all_best_results()
            if not all_bests:
                logger.warning("プレーログが空です")
                return

            # BattleはDBxとして別譜面扱いにする。通常プレーのNone/Falseだけマージする。
            for (title, style, diff, battle), best in all_bests.items():
                key = (title, style, diff, bool(battle))
                if key not in self.scores:
                    self.scores[key] = best
                else:
                    existing = self.scores[key]
                    # ベストスコアが高い方を採用
                    if best.best_score > existing.best_score:
                        existing.best_score_result = best.best_score_result
                    # 最小BPが低い方を採用
                    if best.min_bp < existing.min_bp:
                        existing.min_bp_result = best.min_bp_result
                    # ベストランプが高い方を採用
                    if best.lamp.value > existing.lamp.value:
                        existing.best_lamp_result = best.best_lamp_result
                    # 最終プレー日が新しい方を採用
                    if best.last_result and (not existing.last_result or best.last_result.timestamp > existing.last_result.timestamp):
                        existing.last_result = best.last_result

            logger.info(f"{len(self.scores)}件の譜面データを読み込みました")

        except Exception as e:
            logger.error(f"スコア読み込みエラー: {e}")
            logger.error(traceback.format_exc())

    
    def restore_filter_state(self):
        """設定から選択状態を復元"""
        try:
            # 全てのシグナルを一時的にブロック
            for button in self.style_buttons.values():
                button.blockSignals(True)
            for cb in self.level_checkboxes.values():
                cb.blockSignals(True)
            if hasattr(self, 'level_all_checkbox'):
                self.level_all_checkbox.blockSignals(True)

            # Play Style復元
            style = self.config.score_viewer_style
            if style in self.style_buttons:
                self.style_buttons[style].setChecked(True)
            else:
                self.style_buttons['SP'].setChecked(True)

            # Level復元
            levels = self.config.score_viewer_levels

            # 空リストや不正な値の場合は全レベルをチェック
            valid_levels = [lv for lv in levels if lv in self.level_checkboxes]
            if not valid_levels:
                valid_levels = list(self.level_checkboxes.keys())
                logger.warning(f"保存されたレベル設定が無効です。全レベルに復元します: {levels}")

            # まず全てのチェックを外す
            for cb in self.level_checkboxes.values():
                cb.setChecked(False)

            # 保存されているレベルをチェック
            for level in valid_levels:
                self.level_checkboxes[level].setChecked(True)

            # ALLチェックボックスの状態を更新
            if hasattr(self, 'level_all_checkbox'):
                all_checked = all(cb.isChecked() for cb in self.level_checkboxes.values())
                self.level_all_checkbox.setChecked(all_checked)

            # 挑戦状モード復元
            if hasattr(self, 'challenge_checkbox'):
                self.challenge_checkbox.blockSignals(True)
                self.challenge_checkbox.setChecked(self.config.score_viewer_challenge_mode)
                self.challenge_checkbox.blockSignals(False)
                if hasattr(self, 'table'):
                    self.table.setColumnHidden(0, not self.config.score_viewer_challenge_mode)

            # ソート状態復元
            sort_col = self.config.score_viewer_sort_column
            sort_order = Qt.SortOrder(self.config.score_viewer_sort_order)
            if hasattr(self, 'table'):
                self.table.horizontalHeader().setSortIndicator(sort_col, sort_order)

            # シグナルのブロックを解除
            for button in self.style_buttons.values():
                button.blockSignals(False)
            for cb in self.level_checkboxes.values():
                cb.blockSignals(False)
            if hasattr(self, 'level_all_checkbox'):
                self.level_all_checkbox.blockSignals(False)

        except Exception as e:
            logger.error(f"フィルター状態復元エラー: {e}")
            # 復元に失敗した場合は全レベルをチェック
            for cb in self.level_checkboxes.values():
                cb.blockSignals(True)
                cb.setChecked(True)
                cb.blockSignals(False)
    
    def save_filter_state(self):
        """選択状態を設定に保存"""
        try:
            # 属性が存在するかチェック
            if not hasattr(self, 'style_buttons') or not hasattr(self, 'level_checkboxes'):
                return
            
            # Play Style保存
            for style, button in self.style_buttons.items():
                if button.isChecked():
                    self.config.score_viewer_style = style
                    break
            
            # Level保存
            selected_levels = [
                level for level, cb in self.level_checkboxes.items()
                if cb.isChecked()
            ]
            self.config.score_viewer_levels = selected_levels

            # 挑戦状モード保存
            if hasattr(self, 'challenge_checkbox'):
                self.config.score_viewer_challenge_mode = self.challenge_checkbox.isChecked()

            # ソート状態保存
            if hasattr(self, 'table'):
                header = self.table.horizontalHeader()
                self.config.score_viewer_sort_column = header.sortIndicatorSection()
                self.config.score_viewer_sort_order = header.sortIndicatorOrder().value

            # 設定を保存
            self.config.save_config()
        
        except Exception as e:
            logger.error(f"フィルター状態保存エラー: {e}")
    
    def update_table(self):
        """テーブルを更新"""
        try:
            # ソートを一時無効化
            self.table.setSortingEnabled(False)
            
            # 選択されているレベルをチェック（11か12が含まれているか）
            selected_levels = [
                level for level, cb in self.level_checkboxes.items()
                if cb.isChecked()
            ]
            show_bpi = 11 in selected_levels or 12 in selected_levels
            
            # 選択されているスタイルをチェック（DPか）
            selected_style = None
            is_battle = None
            for style, button in self.style_buttons.items():
                if button.isChecked():
                    if style == 'SP':
                        selected_style = play_style.sp
                    elif style == 'DP':
                        selected_style = play_style.dp
                    elif style == 'Battle':
                        selected_style = play_style.dp
                        is_battle = True
                    break
            
            # 非公式Lv列の表示判定（DPかつBattleでない場合のみ表示）
            show_unofficial = (selected_style == play_style.dp and not is_battle)
            
            # 列の表示/非表示を切り替え
            is_challenge = hasattr(self, 'challenge_checkbox') and self.challenge_checkbox.isChecked()
            self.table.setColumnHidden(0, not is_challenge)  # 挑戦者
            self.table.setColumnHidden(2, not show_unofficial)  # 非公式Lv
            self.table.setColumnHidden(6, not show_bpi)  # BPI
            
            # フィルター適用
            filtered_scores = self.apply_filters()
            
            self.table.setRowCount(0)
            self.table.setRowCount(len(filtered_scores))
            failed_rows = []
            for row, score in enumerate(filtered_scores):
                try:
                    self._fill_table_row(row, score, show_bpi)
                except Exception as e:
                    failed_rows.append(row)
                    logger.error(
                        f"譜面行の表示エラー ({getattr(score, 'title', '')}): {e}"
                    )
                    logger.debug(traceback.format_exc())

            # 不正な1件が後続の全行を空欄にしないよう、その行だけ除外する。
            for row in reversed(failed_rows):
                self.table.removeRow(row)

            # ステータス更新
            displayed_count = len(filtered_scores) - len(failed_rows)
            status = f"{displayed_count}件の譜面を表示中"
            if failed_rows:
                status += f"（表示できないデータ: {len(failed_rows)}件）"
            self.statusBar().showMessage(status)
        
        except Exception as e:
            logger.error(f"テーブル更新エラー: {e}")
            logger.error(traceback.format_exc())
        finally:
            self.table.setSortingEnabled(True)

    def _get_basic_filtered_scores(self) -> List[OneBestData]:
        """基本フィルタ（Style/Level/検索）のみを適用したスコアリストを返す"""
        filtered = []

        # 選択されたstyle
        selected_style = None
        is_battle      = None
        for style, button in self.style_buttons.items():
            if button.isChecked():
                if style == 'SP':
                    selected_style = play_style.sp
                elif style == 'DP':
                    selected_style = play_style.dp
                elif style == 'Battle':
                    selected_style = play_style.dp
                    is_battle = True
                break

        # 選択されたレベル
        selected_levels = [
            str(level) for level, cb in self.level_checkboxes.items()
            if cb.isChecked()
        ]

        # 検索キーワード（大文字小文字を区別しない）
        search_text = self.search_box.text().strip().lower()

        # フィルター適用
        for score in self.scores.values():
            # Style フィルター
            if selected_style and score.style != selected_style:
                continue

            # Level フィルター (songinfoがない曲はレベル不明なので全選択時のみ表示)
            if score.level:
                if score.level not in selected_levels:
                    continue
            else:
                if len(selected_levels) < len(self.level_checkboxes):
                    continue

            # Battleフィルタ
            if is_battle and not score.is_battle:
                continue

            # 検索フィルター（大文字小文字を区別せず部分一致）
            if len(search_text) > 0:
                if search_text not in score.title.lower():
                    continue

            filtered.append(score)

        return filtered

    def apply_filters(self) -> List[OneBestData]:
        """全フィルター（基本 + ライバル勝敗）を適用してスコアリストを返す"""
        filtered = self._get_basic_filtered_scores()

        # ライバル勝敗フィルター
        if self._rival_win_filter and self._rival_win_filter_name and self.rival_manager:
            result = []
            for score in filtered:
                if score.best_score <= 0:
                    continue
                mode = score.chart
                rival_scores = self.rival_manager.get_rival_scores(score.title, mode)
                for name, entry in rival_scores:
                    if name != self._rival_win_filter_name:
                        continue
                    if not entry.score:
                        break
                    if self._rival_win_filter == "my_wins" and score.best_score > entry.score:
                        result.append(score)
                    elif self._rival_win_filter == "rival_wins" and score.best_score < entry.score:
                        result.append(score)
                    elif self._rival_win_filter == "draws" and score.best_score == entry.score:
                        result.append(score)
                    break
            filtered = result

        # 挑戦状フィルター（挑戦状モードON時は挑戦状のみ表示、0件なら全て非表示）
        if hasattr(self, 'challenge_checkbox') and self.challenge_checkbox.isChecked():
            filtered = [s for s in filtered if (s.title, s.chart) in self._challenges]

        return filtered
    
    def _fill_table_row(self, row: int, score: OneBestData, show_bpi: bool):
        # 挑戦者 (column 0)
        challenger_key = (score.title, score.chart)
        challenger_name = self._challenges.get(challenger_key, "")
        item = QTableWidgetItem(challenger_name)
        item.setTextAlignment(Qt.AlignCenter)
        if challenger_name:
            set_item_background(item, QColor(255, 200, 200))
        self.table.setItem(row, 0, item)

        # Lv (column 1)
        level = int(score.level) if score.level else 0
        item = SortableItem(f"☆{level}" if level else "☆?")
        item.setData(Qt.UserRole, level)
        item.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row, 1, item)

        # 非公式Lv (column 2)
        unofficial_str = ""
        unofficial_value = None
        if score.style == play_style.dp and not score.is_battle:
            value = getattr(score.songinfo, 'dp_unofficial', None)
            if isinstance(value, float):
                unofficial_str = str(value)
                unofficial_value = value

        item = SortableItem(unofficial_str)
        if unofficial_value is not None:
            item.setData(Qt.UserRole, unofficial_value)
        else:
            item.setData(Qt.UserRole, level - 0.001)
        item.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row, 2, item)

        # Title (column 3)
        item = QTableWidgetItem(score.title)
        item.setData(Qt.UserRole, score)
        self.table.setItem(row, 3, item)

        # 譜面 (column 4)
        chart = score.chart or "?"
        _, chart_color = self.get_chart_info(chart)
        item = SortableItem(chart)
        item.setData(Qt.UserRole, getattr(score.difficulty, 'value', -1))
        item.setTextAlignment(Qt.AlignCenter)
        if chart_color:
            set_item_background(item, chart_color)
        self.table.setItem(row, 4, item)

        # ランプ (column 5)
        lamp_name, lamp_color = self.get_lamp_info(score.lamp)
        item = SortableItem(lamp_name)
        item.setTextAlignment(Qt.AlignCenter)
        if lamp_color:
            set_item_background(item, lamp_color)
        item.setData(Qt.UserRole, getattr(score.lamp, 'value', -1))
        self.table.setItem(row, 5, item)

        # BPI (column 6)
        bpi_str = ""
        bpi_value = None
        is_legacy_bpi = False
        if show_bpi:
            try:
                if score.best_score_result and score.songinfo:
                    bpim2 = getattr(score.best_score_result, 'bpim2', None)
                    if bpim2 is not None:
                        bpi = bpim2
                        bpi_str = f"{bpi:.2f}"
                    else:
                        detailed = DetailedResult(score.songinfo, score.best_score_result)
                        bpi = detailed.get_local_bpi()
                        if bpi is not None:
                            bpi_str = f"{bpi:.2f}"
                            is_legacy_bpi = True
                    if bpi is not None:
                        bpi_value = bpi
            except Exception as e:
                logger.debug(f"BPI計算エラー ({score.title}): {e}")

        item = SortableItem(bpi_str)
        if bpi_value is not None:
            item.setData(Qt.UserRole, bpi_value)
        else:
            item.setData(Qt.UserRole, -16)
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if is_legacy_bpi:
            set_item_background(item, QColor(230, 230, 230))
        self.table.setItem(row, 6, item)

        # ベストスコア (column 7)
        item = SortableItem(str(score.best_score))
        item.setData(Qt.UserRole, score.best_score)
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(row, 7, item)

        # スコアレート (column 8)
        rate_value = score.score_rate * 100
        rate_str = f"{score.score_rate * 100:.2f}%" if score.score_rate > 0 else ""
        if score.notes:
            rate_value = score.best_score * 50 / score.notes
            rate_str = f"{rate_value:.2f}"
        item = SortableItem(rate_str)
        item.setData(Qt.UserRole, rate_value)
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(row, 8, item)

        # 最小BP (column 9)
        bp_str = str(score.min_bp) if score.min_bp < 99999 else ""
        item = SortableItem(bp_str)
        item.setData(Qt.UserRole, score.min_bp)
        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(row, 9, item)

        # ベストスコア時オプション (column 10)
        item = QTableWidgetItem(score.best_score_option)
        self.table.setItem(row, 10, item)

        # 最小BP時オプション (column 11)
        item = QTableWidgetItem(score.min_bp_option)
        self.table.setItem(row, 11, item)

        # 最終プレー日 (column 12)
        item = QTableWidgetItem(score.last_play_date)
        item.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(row, 12, item)

    def get_chart_info(self, diff:str) -> tuple:
        '''譜面情報を送信(名前,色)'''
        try:
            if diff[-1] == 'B':
                return (diff, QColor(150, 255, 150))
            elif diff[-1] == 'N':
                return (diff, QColor(150, 150, 255))
            elif diff[-1] == 'H':
                return (diff, QColor(255, 255, 155))
            elif diff[-1] == 'A':
                return (diff, QColor(255, 150, 150))
            elif diff[-1] == 'L':
                return (diff, QColor(255, 150, 255))
            else:
                return ("", QColor(255,255,255))
        except:
            return ("", QColor(255,255,255))

    def get_lamp_info(self, lamp: clear_lamp) -> tuple:
        """ランプ情報を取得（名前, 色）"""
        # clear_lamp enumを使用
        try:
            if lamp == clear_lamp.noplay:
                return ("NO PLAY", QColor(200, 200, 200))
            elif lamp == clear_lamp.failed:
                return ("FAILED", QColor(128, 128, 128))
            elif lamp == clear_lamp.assist:
                return ("ASSIST", QColor(255, 150, 255))  # 紫
            elif lamp == clear_lamp.easy:
                return ("EASY", QColor(150, 255, 150))     # 赤
            elif lamp == clear_lamp.clear:
                return ("CLEAR", QColor(76, 175, 255))    # 緑
            elif lamp == clear_lamp.hard:
                return ("HARD", QColor(255, 70, 70))     # 黄色
            elif lamp == clear_lamp.exh:
                return ("EXH-CLEAR", QColor(255, 255, 120))  # 白
            elif lamp == clear_lamp.fc:
                return ("FULLCOMBO", QColor(255, 170, 100)) 
            else:
                return ("NO PLAY", QColor(200, 200, 200))
        except:
            return ("NO PLAY", QColor(200, 200, 200))
    
    def update_rival_table(self, score: Optional[OneBestData]):
        """ライバル欄を更新（自己ベスト + ライバルスコアをスコア降順で表示）"""
        try:
            self.rival_table.setRowCount(0)

            if not score:
                return

            # MY BEST エントリを作成
            my_best_entry = {
                'name': '(MY BEST)',
                'lamp': score.lamp,
                'score': score.best_score,
                'bp_str': str(score.min_bp) if score.min_bp < 99999 else "",
                'last_played': score.last_play_date,
                'is_my_best': True,
            }

            # ライバルエントリを収集
            rival_entries = []
            if self.rival_manager:
                mode = score.chart  # "SPA", "DPN" 等
                rival_scores = self.rival_manager.get_rival_scores(score.title, mode)
                for rival_name, entry in rival_scores:
                    rival_entries.append({
                        'name': rival_name,
                        'lamp': entry.lamp,
                        'score': entry.score or 0,
                        'bp_str': str(entry.bp) if entry.bp < 99999999 else "",
                        'last_played': entry.last_played,
                        'is_my_best': False,
                    })

            # 全エントリをスコア降順でソート（同点の場合はMY BESTを上に）
            all_entries = [my_best_entry] + rival_entries
            all_entries.sort(key=lambda x: (x['score'], x['is_my_best']), reverse=True)

            # 順位を計算（同点は同じ順位、標準競技ランキング: 1,1,3,4...）
            ranks = []
            rank = 1
            for i, entry in enumerate(all_entries):
                if i == 0:
                    ranks.append(1)
                else:
                    if entry['score'] < all_entries[i - 1]['score']:
                        rank = i + 1
                    ranks.append(rank)

            # MY BEST行の背景色
            my_best_bg = QColor(60, 80, 120)  # 落ち着いた青

            # テーブルに追加
            for row, (entry, rank) in enumerate(zip(all_entries, ranks)):
                self.rival_table.insertRow(row)

                is_my = entry['is_my_best']
                row_bg = my_best_bg if is_my else None
                row_fg = QColor(255, 255, 255) if is_my else None  # MY BEST行は白文字

                def make_item(text, alignment=None):
                    it = QTableWidgetItem(text)
                    if alignment:
                        it.setTextAlignment(alignment)
                    if row_bg:
                        it.setBackground(QBrush(row_bg))
                    if row_fg:
                        it.setForeground(QBrush(row_fg))
                    return it

                # 順位 (column 0)
                rank_item = make_item(str(rank), Qt.AlignCenter)
                self.rival_table.setItem(row, 0, rank_item)

                # プレーヤー名 (column 1)
                name_item = make_item(entry['name'])
                if is_my:
                    font = name_item.font()
                    font.setBold(True)
                    name_item.setFont(font)
                self.rival_table.setItem(row, 1, name_item)

                # ランプ (column 2) — 常にランプ色を使用
                lamp_name, lamp_color = self.get_lamp_info(entry['lamp'])
                lamp_item = QTableWidgetItem(lamp_name)
                lamp_item.setTextAlignment(Qt.AlignCenter)
                set_item_background(lamp_item, lamp_color)
                self.rival_table.setItem(row, 2, lamp_item)

                # スコア (column 3)
                score_str = str(entry['score']) if entry['score'] else ""
                self.rival_table.setItem(row, 3, make_item(score_str, Qt.AlignRight | Qt.AlignVCenter))

                # BP (column 4)
                self.rival_table.setItem(row, 4, make_item(entry['bp_str'], Qt.AlignRight | Qt.AlignVCenter))

                # 最終プレー日 (column 5)
                self.rival_table.setItem(row, 5, make_item(entry['last_played'], Qt.AlignCenter))

        except Exception as e:
            logger.error(f"ライバル欄更新エラー: {e}")
    
    def update_playlog_table(self, score: Optional[OneBestData]):
        """プレーログ欄を更新（選択中の曲のプレーログを表示）"""
        try:
            self.playlog_table.setRowCount(0)
            
            if not score:
                # 曲が選択されていない場合は曲名ラベルをクリア
                if hasattr(self, 'playlog_title_label'):
                    self.playlog_title_label.setText("")
                return
            
            # 曲名と難易度を表示
            if hasattr(self, 'playlog_title_label'):
                chart_info = f"{score.title} ({score.chart})"
                if score.level:
                    chart_info += f" ☆{score.level}"
                self.playlog_title_label.setText(chart_info)
            
            # 選択中の曲をSQLiteから取得（全てのdetect_modeを対象）
            playlogs = [
                detail.result
                for detail in self.result_database.search(
                    title=score.title,
                    style=score.style,
                    difficulty=score.difficulty,
                    battle=bool(score.is_battle),
                )
                if detail.result.detect_mode != detect_mode.play
            ]
            
            # selectは実プレー日時が不明なため、登録日時で並べる。
            playlogs.sort(key=self._playlog_display_timestamp, reverse=True)
            
            # テーブルに表示
            for row, log in enumerate(playlogs):
                self.playlog_table.insertRow(row)
                
                # resultはプレー日時、selectは登録日時
                display_timestamp = self._playlog_display_timestamp(log)
                date_str = (
                    datetime.fromtimestamp(display_timestamp).strftime('%Y/%m/%d %H:%M')
                    if display_timestamp
                    else '不明'
                )
                item = QTableWidgetItem(date_str)
                item.setTextAlignment(Qt.AlignCenter)
                # OneResultオブジェクトを保持（削除時に使用）
                item.setData(Qt.UserRole, log)
                self.playlog_table.setItem(row, 0, item)
                
                # ランプ（色付き）
                lamp_name, lamp_color = self.get_lamp_info(log.lamp)
                item = QTableWidgetItem(lamp_name)
                item.setTextAlignment(Qt.AlignCenter)
                if lamp_color:
                    set_item_background(item, lamp_color)
                self.playlog_table.setItem(row, 1, item)
                
                # スコア
                score_str = str(log.score) if log.score else ""
                item = QTableWidgetItem(score_str)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.playlog_table.setItem(row, 2, item)
                
                # BP
                bp_str = str(log.bp) if log.bp is not None else ""
                item = QTableWidgetItem(bp_str)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.playlog_table.setItem(row, 3, item)

                # playspeed
                playspeed_str = str(log.playspeed if log.playspeed is not None else 1.0)
                item = QTableWidgetItem(playspeed_str)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.playlog_table.setItem(row, 4, item)

                # プレーオプション
                option_str = str(log.option) if log.option else ""
                item = QTableWidgetItem(option_str)
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                self.playlog_table.setItem(row, 5, item)

                # 平均リリース時間（詳細はツールチップとダブルクリックで確認）
                release_summary, release_detail = format_average_release(
                    getattr(log, 'average_release', None)
                )
                item = QTableWidgetItem(release_summary)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if release_detail:
                    item.setToolTip(f"{release_detail}\n\nダブルクリックで表示")
                self.playlog_table.setItem(row, 6, item)
        
        except Exception as e:
            logger.error(f"プレーログ欄更新エラー: {e}")
            logger.error(traceback.format_exc())

    @staticmethod
    def _playlog_display_timestamp(result: OneResult) -> int:
        """resultはプレー日時、selectは登録日時を表示用に返す。"""
        if result.detect_mode == detect_mode.select:
            return getattr(result, 'registered_at', None) or 0
        return result.timestamp or 0

    @Slot(int, int)
    def on_playlog_double_clicked(self, row: int, column: int):
        """平均リリース時間がある行をダブルクリックしたら全区間を表示する。"""
        result_item = self.playlog_table.item(row, 0)
        result = result_item.data(Qt.UserRole) if result_item else None
        _, detail = format_average_release(getattr(result, 'average_release', None))
        if not detail:
            return
        QMessageBox.information(
            self,
            "平均リリース時間",
            f"{result.title}\n"
            f"{get_chart_name(result.play_style, result.difficulty)}\n\n"
            f"{detail}",
        )
    
    @Slot()
    def on_delete_playlog(self):
        """プレーログ削除ボタンがクリックされた時"""
        try:
            # 選択されている行を取得
            selected_items = self.playlog_table.selectedItems()
            if not selected_items:
                QMessageBox.warning(self, "警告", "削除するプレーログを選択してください。")
                return
            
            # 選択された行からOneResultオブジェクトを取得
            row = selected_items[0].row()
            item = self.playlog_table.item(row, 0)
            if not item:
                return
            
            result_to_delete = item.data(Qt.UserRole)
            if not result_to_delete:
                return
            
            # 確認ダイアログ
            display_timestamp = self._playlog_display_timestamp(result_to_delete)
            date_str = (
                datetime.fromtimestamp(display_timestamp).strftime('%Y/%m/%d %H:%M')
                if display_timestamp
                else '不明'
            )
            
            reply = QMessageBox.question(
                self,
                "確認",
                f"以下のプレーログを削除しますか?\n\n"
                f"曲名: {result_to_delete.title}\n"
                f"譜面: {get_chart_name(result_to_delete.play_style, result_to_delete.difficulty)}\n"
                f"日時: {date_str}\n"
                f"スコア: {result_to_delete.score}\n"
                f"BP: {result_to_delete.bp}",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                # プレーログを削除
                delete_index = next(
                    (
                        index
                        for index, result in enumerate(self.result_database.results)
                        if getattr(result, "id", None) == getattr(result_to_delete, "id", None)
                    ),
                    None,
                )
                if delete_index is not None:
                    self.result_database.results.pop(delete_index)
                    
                    # データベースを保存
                    self.result_database.save()
                    
                    self.refresh_data()

                    QMessageBox.information(self, "完了", "プレーログを削除しました。")
                    logger.info(f"プレーログを削除: {result_to_delete.title} {date_str}")
                else:
                    QMessageBox.warning(self, "エラー", "プレーログの削除に失敗しました。")
        
        except Exception as e:
            logger.error(f"プレーログ削除エラー: {e}")
            logger.error(traceback.format_exc())
            QMessageBox.critical(self, "エラー", f"プレーログの削除中にエラーが発生しました:\n{e}")
    
    @Slot()
    def on_table_selection_changed(self):
        """テーブルの選択が変更された時"""
        try:
            selected_items = self.table.selectedItems()
            if not selected_items:
                return
            
            # Title列（列3）からScoreDataを取得
            row = selected_items[0].row()
            item = self.table.item(row, 3)
            if item:
                score = item.data(Qt.UserRole)
                if score:
                    self.current_selected_score = score
                    self.update_playlog_table(score)
                    self.update_rival_table(score)
                    self.result_database.broadcast_history_cursong_data(
                        title=score.title,
                        style=score.style,
                        difficulty=score.difficulty,
                        allscratch=False, # スコアビューワではとりあえずOFF固定
                        regularspeed=False # スコアビューワではとりあえずOFF固定
                    )
        
        except Exception as e:
            logger.error(f"選択変更エラー: {e}")
    
    @Slot()
    def _on_challenge_mode_changed(self):
        """挑戦状モード切り替え"""
        self.update_table()
        self.save_filter_state()

    @Slot(str)
    def _on_search_changed(self, text: str):
        if text:
            self._search_timer.start()
        else:
            self._refresh_filters()

    @Slot()
    def _apply_pending_search(self):
        if self._search_timer.isActive():
            self._refresh_filters()

    @Slot(bool)
    def on_filter_changed(self, checked=True):
        """スタイルの選択時とレベル変更時だけ設定を保存する。"""
        if checked and hasattr(self, 'table'):
            self._refresh_filters()
            self.save_filter_state()

    def _refresh_filters(self):
        self._search_timer.stop()
        self.update_table()

        # 勝敗バーが表示中なら数値を再計算
        if self.win_loss_bar.isVisible() and self.win_loss_bar.rival_name:
            my_wins, rival_wins, draws = self._compute_win_loss(self.win_loss_bar.rival_name)
            self.win_loss_bar.set_data(my_wins, rival_wins, draws, self.win_loss_bar.rival_name)
    
    @Slot()
    def on_level_all_changed(self):
        """ALLチェックボックス変更時"""
        # 属性が存在するかチェック
        if not hasattr(self, 'level_all_checkbox') or not hasattr(self, 'level_checkboxes'):
            return
        
        # ALLチェックボックスの現在の状態を取得
        checked = self.level_all_checkbox.isChecked()
        
        # 全てのレベルチェックボックスを変更（シグナルをブロックして一括変更）
        for cb in self.level_checkboxes.values():
            cb.blockSignals(True)
            cb.setChecked(checked)
            cb.blockSignals(False)
        
        # フィルター更新を明示的に呼び出す
        self.on_filter_changed()
    
    @Slot()
    def on_level_checkbox_changed(self):
        """レベルチェックボックス変更時"""
        # 属性が存在するかチェック
        if not hasattr(self, 'level_checkboxes') or not hasattr(self, 'level_all_checkbox'):
            return
        
        # ALLチェックボックスの状態を更新
        self.update_level_all_checkbox()
        
        # フィルター更新
        self.on_filter_changed()
    
    def update_level_all_checkbox(self):
        """ALLチェックボックスの状態を更新"""
        # 属性が存在するかチェック
        if not hasattr(self, 'level_checkboxes') or not hasattr(self, 'level_all_checkbox'):
            return
        
        all_checked = all(cb.isChecked() for cb in self.level_checkboxes.values())
        
        # stateChangedシグナルを一時的にブロック
        self.level_all_checkbox.blockSignals(True)
        self.level_all_checkbox.setChecked(all_checked)
        self.level_all_checkbox.blockSignals(False)
    
    @Slot()
    def refresh_data(self):
        """データを再読み込み（外部から呼ばれる）"""
        logger.info("スコアビューワのデータを更新します")
        self.load_scores()
        self.update_table()
        
        # 現在選択中の譜面があればプレーログとライバル欄も更新
        if self.current_selected_score:
            score = self.current_selected_score
            key = (score.title, score.style, score.difficulty, bool(score.is_battle))
            self.current_selected_score = self.scores.get(key)
            self.update_playlog_table(self.current_selected_score)
            self.update_rival_table(self.current_selected_score)

    @Slot()
    def _on_rivals_loaded(self):
        """ライバルデータ取得完了"""
        # 挑戦状を計算
        self._compute_challenges()
        # ライバルデータ反映
        if self.current_selected_score:
            self.update_rival_table(self.current_selected_score)
        # テーブル更新（勝敗フィルタ or 挑戦状モード）
        if self._rival_win_filter or (hasattr(self, 'challenge_checkbox') and self.challenge_checkbox.isChecked()):
            self.update_table()
        # ステータスバーに通知
        rival_count = len([r for r in self.rival_manager.rivals if not r.error]) if self.rival_manager else 0
        if rival_count > 0:
            msg = f"ライバルデータを更新しました ({rival_count}人)"
            if self._challenges:
                msg += f" / 挑戦状: {len(self._challenges)}件"
            self.statusBar().showMessage(msg, 5000)

    def _compute_challenges(self):
        """挑戦状を計算: ライバルのスコアが前回より上がり、かつ自己ベストを超えた譜面を検出"""
        self._challenges.clear()
        if not self.rival_manager or not self.rival_manager.prev_rivals:
            return

        for score in self.scores.values():
            if score.best_score <= 0:
                continue
            mode = score.chart
            current_rivals = self.rival_manager.get_rival_scores(score.title, mode)
            prev_rivals = self.rival_manager.get_prev_rival_scores(score.title, mode)
            prev_lookup = {name: entry for name, entry in prev_rivals}

            for rival_name, current_entry in current_rivals:
                if not current_entry.score or current_entry.score <= score.best_score:
                    continue
                prev_entry = prev_lookup.get(rival_name)
                if prev_entry is None:
                    continue
                if current_entry.score > prev_entry.score:
                    self._challenges[(score.title, mode)] = rival_name
                    break  # 1譜面につき1人

        if self._challenges:
            logger.info(f"挑戦状検出: {len(self._challenges)}件")

    @Slot()
    def _on_rival_selection_changed(self):
        """ライバルテーブルの選択が変更された時 — 勝敗バーを更新"""
        try:
            selected = self.rival_table.selectedItems()
            if not selected:
                self.win_loss_bar.hide()
                return

            row = selected[0].row()
            rival_name_item = self.rival_table.item(row, 1)  # column 1: player name
            if not rival_name_item:
                return
            rival_name = rival_name_item.text()

            if rival_name == '(MY BEST)':
                # MY BEST行が選択された場合はバーを非表示
                self.win_loss_bar.hide()
                return

            # ライバルが変わったらフィルターをリセット
            if self._rival_win_filter_name and self._rival_win_filter_name != rival_name:
                self._rival_win_filter = None
                self._rival_win_filter_name = ""
                self._rival_filter_label.hide()
                self.update_table()

            my_wins, rival_wins, draws = self._compute_win_loss(rival_name)
            self.win_loss_bar.set_data(my_wins, rival_wins, draws, rival_name)

        except Exception as e:
            logger.error(f"ライバル選択変更エラー: {e}")

    def _compute_win_loss(self, rival_name: str):
        """指定ライバルとの現在のフィルタ条件での勝敗を集計（スコア比較）"""
        my_wins = 0
        rival_wins = 0
        draws = 0

        if not self.rival_manager:
            return my_wins, rival_wins, draws

        filtered = self._get_basic_filtered_scores()
        for score in filtered:
            if score.best_score <= 0:
                continue

            mode = score.chart
            rival_scores = self.rival_manager.get_rival_scores(score.title, mode)

            for name, entry in rival_scores:
                if name != rival_name:
                    continue
                if not entry.score:
                    break
                if score.best_score > entry.score:
                    my_wins += 1
                elif score.best_score < entry.score:
                    rival_wins += 1
                else:
                    draws += 1
                break

        return my_wins, rival_wins, draws

    @Slot(str)
    def _on_win_loss_bar_clicked(self, side: str):
        """勝敗バーのクリック時 — 勝ち/負け/引き分け曲のみ表示"""
        rival_name = self.win_loss_bar.rival_name
        if not rival_name:
            return

        # 同じ側をクリックしたらフィルタ解除
        if self._rival_win_filter == side and self._rival_win_filter_name == rival_name:
            self._clear_rival_win_filter()
            return

        self._rival_win_filter = side
        self._rival_win_filter_name = rival_name

        if side == "my_wins":
            self._rival_filter_label.setText(f"  {rival_name} に勝っている曲のみ表示中  [×]")
            self._rival_filter_label.setStyleSheet(
                "color: white; background-color: #4682DC; padding: 4px 8px; font-weight: bold;"
            )
        elif side == "rival_wins":
            self._rival_filter_label.setText(f"  {rival_name} に負けている曲のみ表示中  [×]")
            self._rival_filter_label.setStyleSheet(
                "color: white; background-color: #D04040; padding: 4px 8px; font-weight: bold;"
            )
        else:
            self._rival_filter_label.setText(f"  {rival_name} と引き分けの曲のみ表示中  [×]")
            self._rival_filter_label.setStyleSheet(
                "color: white; background-color: #808080; padding: 4px 8px; font-weight: bold;"
            )
        self._rival_filter_label.show()
        self.update_table()

    def _clear_rival_win_filter(self):
        """ライバル勝敗フィルターをクリア"""
        self._rival_win_filter = None
        self._rival_win_filter_name = ""
        self._rival_filter_label.hide()
        self.update_table()

    def closeEvent(self, event):
        """ウィンドウを閉じる時"""
        geo = self.geometry()
        self.config.score_viewer_geometry = [geo.x(), geo.y(), geo.width(), geo.height()]
        self.save_filter_state()
        logger.info("スコアビューワを終了しました")
        event.accept()

if __name__ == '__main__':
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    class MyWindow(QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("検証用ウィンドウ")
            self.resize(600, 400)
            # ここにテーブル作成などのロジックがある想定

    window = MyWindow()
    rdb = ResultDatabase()
    app.setQuitOnLastWindowClosed(True)
    config = Config()
    sv = ScoreViewer(config, rdb, window)
    sv.show()
    sys.exit(app.exec())
