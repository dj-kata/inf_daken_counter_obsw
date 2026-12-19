"""ライバルスコアデータの取得・管理モジュール"""
import bz2
import csv
import io
import os
import pickle
import re
from threading import Event
import traceback
from typing import Dict, List, Tuple, Optional

from PySide6.QtCore import QObject, QThread, Signal, QEventLoop, QUrl, Qt, Slot
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from src.classes import clear_lamp
from src.funcs import convert_lamp
from src.logger import get_logger
logger = get_logger(__name__)

# BPI (e-amusement) CSV形式のランプ名マッピング
_BPI_LAMP_MAP = {
    'NO PLAY': clear_lamp.noplay,
    'FAILED': clear_lamp.failed,
    'ASSIST CLEAR': clear_lamp.assist,
    'EASY CLEAR': clear_lamp.easy,
    'CLEAR': clear_lamp.clear,
    'HARD CLEAR': clear_lamp.hard,
    'EX HARD CLEAR': clear_lamp.exh,
    'FULLCOMBO CLEAR': clear_lamp.fc,
}

# BPI CSV内の難易度ブロックの開始列インデックスとモードサフィックスの対応
_BPI_DIFF_BLOCKS = [
    (5, 'B'),   # BEGINNER
    (12, 'N'),  # NORMAL
    (19, 'H'),  # HYPER
    (26, 'A'),  # ANOTHER
    (33, 'L'),  # LEGGENDARIA
]


class RivalScoreEntry:
    """1譜面分のライバルスコア"""
    __slots__ = ('lamp', 'score', 'bp', 'last_played', 'option')

    def __init__(self):
        self.lamp: clear_lamp = clear_lamp.noplay
        self.score: int = 0
        self.bp: int = 99999999
        self.last_played: str = ""
        self.option: Optional[str] = None


class RivalData:
    """1ライバルの全スコアデータ"""
    def __init__(self, name: str):
        self.name: str = name
        self.scores: Dict[Tuple[str, str], RivalScoreEntry] = {}
        self.error: Optional[str] = None


class RivalFetchWorker(QThread):
    """バックグラウンドでライバルCSVを取得するワーカー"""

    cancel_requested = Signal()

    def __init__(self, rival_configs: List[Dict[str, str]]):
        super().__init__()
        self.rival_configs = rival_configs
        self.cancelled = Event()
        self.results = []

    def request_cancel(self):
        if not self.cancelled.is_set():
            self.cancelled.set()
            self.cancel_requested.emit()

    def _download(self, network, url):
        # reply とイベントループはどちらも取得スレッドで生成・操作する。
        loop = QEventLoop()
        self.cancel_requested.connect(loop.quit, Qt.QueuedConnection)
        request = QNetworkRequest(QUrl(self._convert_to_direct_url(url)))
        request.setTransferTimeout(15000)
        if self.cancelled.is_set():
            return None
        reply = network.get(request)
        try:
            reply.finished.connect(loop.quit)
            if not self.cancelled.is_set() and not reply.isFinished():
                loop.exec()
            if self.cancelled.is_set():
                reply.abort()
                return None
            if reply.error() != QNetworkReply.NoError:
                raise RuntimeError(reply.errorString())
            data = bytes(reply.readAll())
            content_type = str(reply.header(QNetworkRequest.ContentTypeHeader))
            charset = re.search(r'charset="?([\w.-]+)', content_type, re.I)
            if charset and charset[1].lower() not in ('utf-8', 'utf8'):
                return data.decode(charset[1], errors='replace')
            try:
                return data.decode('utf-8-sig')
            except UnicodeDecodeError:
                return data.decode('cp932', errors='replace')
        finally:
            reply.deleteLater()

    def run(self):
        network = QNetworkAccessManager()
        for config in self.rival_configs:
            if self.cancelled.is_set():
                return
            rival = RivalData(config["name"])
            try:
                text = self._download(network, config["url"])
                if self.cancelled.is_set():
                    return
                self._parse_csv(text, rival, config.get("style", "SP").upper())
            except Exception as e:
                if self.cancelled.is_set():
                    return
                rival.error = str(e)
                logger.warning(f"ライバル '{rival.name}' のCSV取得に失敗: {e}")
            self.results.append(rival)

    @staticmethod
    def _convert_to_direct_url(url: str) -> str:
        """Google Drive共有URLまたはファイルIDを直接ダウンロードURLに変換"""
        # フルURL形式: https://drive.google.com/file/d/{ID}/...
        match = re.search(r'/file/d/([^/]+)', url)
        if match:
            file_id = match.group(1)
            return f"https://drive.google.com/uc?export=download&id={file_id}"
        # IDのみ (英数字・ハイフン・アンダースコアのみで構成)
        if re.fullmatch(r'[\w-]+', url):
            return f"https://drive.google.com/uc?export=download&id={url}"
        return url

    def _parse_csv(self, csv_text: str, rival: RivalData, style: str = "SP"):
        """CSVフォーマットを自動判別してパースしRivalDataに格納

        対応フォーマット:
        - inf_score.csv: LV, Title, mode, Lamp, Score, (rate), BP, ...
        - BPI CSV (e-amusement形式): バージョン, タイトル, ... 難易度ブロック×5 ..., 最終プレー日時
        """
        reader = csv.reader(io.StringIO(csv_text))
        header = next(reader, None)
        if header is None:
            return

        # BPI (e-amusement) CSV形式の判定
        if header[0].strip() == 'バージョン':
            self._parse_bpi_csv(reader, rival, style)
            return

        # inf_score.csv形式
        for row in reader:
            if self.cancelled.is_set():
                return
            if len(row) < 7:
                continue
            try:
                title = row[1]
                mode = row[2]
                lamp_str = row[3]
                score_str = row[4]
                bp_str = row[6]
                last_played = row[9] if len(row) > 9 else ""

                entry = RivalScoreEntry()
                entry.lamp = convert_lamp(lamp_str)
                entry.score = int(score_str) if score_str else 0
                entry.bp = int(bp_str) if bp_str else 99999999
                entry.last_played = str(last_played)
                entry.option = row[7] if len(row) > 7 and row[7] else None

                rival.scores[(title, mode)] = entry
            except (ValueError, IndexError):
                continue

    def _parse_bpi_csv(self, reader: csv.reader, rival: RivalData, style: str):
        """BPI (e-amusement) CSV形式をパースしてRivalDataに格納

        各行に1曲分のデータがあり、難易度ごとにBEGINNER〜LEGGENDARIAの
        7列ブロック(難易度,スコア,PGreat,Great,ミスカウント,クリアタイプ,DJ LEVEL)が並ぶ。
        styleはCSV外から指定する (デフォルト "SP")。
        """
        for row in reader:
            if self.cancelled.is_set():
                return
            if len(row) < 40:
                continue
            try:
                title = row[1]
                last_played = row[40] if len(row) > 40 else ""

                for base_col, diff_suffix in _BPI_DIFF_BLOCKS:
                    score_str = row[base_col + 1]
                    bp_str = row[base_col + 4]
                    lamp_str = row[base_col + 5]

                    score = int(score_str) if score_str and score_str != '---' else 0
                    if score == 0 and lamp_str in ('NO PLAY', '---', ''):
                        continue

                    mode = style + diff_suffix  # e.g. "SPA", "SPH"
                    entry = RivalScoreEntry()
                    entry.lamp = _BPI_LAMP_MAP.get(lamp_str, clear_lamp.noplay)
                    entry.score = score
                    if bp_str and bp_str != '---':
                        entry.bp = int(bp_str)
                    entry.last_played = str(last_played)

                    rival.scores[(title, mode)] = entry
            except (ValueError, IndexError):
                continue


class RivalManager(QObject):
    """ライバルデータの取得・保持を管理するクラス"""

    CACHE_PATH = os.path.join('out', 'rival_log.infdc')

    rivals_loaded = Signal()

    def __init__(self, parent=None, database=None, legacy_cache_path=None):
        super().__init__(parent)
        self.database = database
        self.legacy_cache_path = legacy_cache_path or self.CACHE_PATH
        self.rivals: List[RivalData] = []
        self.prev_rivals: List[RivalData] = []
        self._worker: Optional[RivalFetchWorker] = None
        self._shutting_down = False
        self._pending_fetch = None

    def load_cache(self):
        """SQLiteからライバルデータを読み込み、初回だけpickleを移行する。"""
        try:
            if self.database is None:
                return
            rows = self.database.get_all_rival_scores()
            if (
                not rows
                and self.database.get_metadata("rival_pickle_migrated") != "1"
                and os.path.exists(self.legacy_cache_path)
            ):
                with bz2.BZ2File(self.legacy_cache_path, 'rb') as stream:
                    self.rivals = pickle.load(stream)
                self._save_cache()
                logger.info(
                    f"ライバルpickle移行完了。元ファイルは保持します: {self.legacy_cache_path}"
                )
                rows = self.database.get_all_rival_scores()

            rivals_by_name = {}
            for row in rows:
                rival = rivals_by_name.setdefault(row["rival_name"], RivalData(row["rival_name"]))
                entry = RivalScoreEntry()
                entry.lamp = clear_lamp(row["lamp"])
                entry.score = row["score"]
                entry.bp = row["bp"]
                entry.last_played = row["last_played"] or ""
                entry.option = row["option"]
                rival.scores[(row["title"], row["mode"])] = entry
            self.rivals = list(rivals_by_name.values())
            self.database.set_metadata("rival_pickle_migrated", "1")
            self.database.commit()
            rival_count = len([r for r in self.rivals if not r.error])
            logger.info(f"ライバルキャッシュを読み込みました ({rival_count}人)")
            self.rivals_loaded.emit()
        except Exception:
            logger.error(f"ライバルDB読み込みエラー: {traceback.format_exc()}")

    def _save_cache(self):
        """ライバルデータをSQLiteへ保存する。"""
        try:
            if self.database is None:
                return
            with self.database.transaction():
                self.database.replace_rival_scores(self.rivals)
                self.database.set_metadata("rival_pickle_migrated", "1")
            logger.info("ライバルDBを保存しました")
        except Exception:
            logger.error(f"ライバルDB保存エラー: {traceback.format_exc()}")

    def prepare_switch(self):
        """DB切替前に実行中の取得を止める。"""
        self._pending_fetch = None
        if self._worker:
            self._worker.request_cancel()

    def shutdown(self) -> bool:
        """取得ワーカーへ終了を通知し、停止済みならTrueを返す。"""
        self._shutting_down = True
        self.prepare_switch()
        worker = self._worker
        if worker is None:
            return True
        if worker.isRunning():
            return False
        worker.deleteLater()
        self._worker = None
        return True

    def switch_database(self, database, legacy_cache_path=None):
        """別アカウントのSQLiteへ切り替える。"""
        self.prepare_switch()
        self._shutting_down = False
        self.database = database
        self.legacy_cache_path = legacy_cache_path or self.CACHE_PATH
        self.rivals = []
        self.prev_rivals = []
        self.load_cache()

    def start_fetch(self, rival_configs: List[Dict[str, str]]):
        """全ライバルのCSVをバックグラウンドで取得開始"""
        if self._shutting_down:
            return
        self.prepare_switch()
        if not rival_configs:
            self.rivals = []
            self._save_cache()
            self.rivals_loaded.emit()
            return
        if self._worker:
            # 終了通知まで旧ワーカーを保持し、最新の設定だけを予約する。
            self._pending_fetch = rival_configs
            return

        self._worker = RivalFetchWorker(rival_configs)
        self._worker.finished.connect(self._on_fetch_finished, Qt.QueuedConnection)
        self._worker.start()

    @Slot()
    def _on_fetch_finished(self):
        worker = self.sender()
        if worker is None or worker is not self._worker:
            return
        self._worker = None
        worker.deleteLater()
        if self._shutting_down:
            return
        if self._pending_fetch:
            self.start_fetch(self._pending_fetch)
            return
        if worker.cancelled.is_set() or len(worker.results) != len(worker.rival_configs):
            return
        self.prev_rivals = self.rivals
        self.rivals = worker.results
        self._save_cache()
        self.rivals_loaded.emit()

    @staticmethod
    def _lookup_scores(rivals: List[RivalData], title: str, mode: str) -> List[Tuple[str, RivalScoreEntry]]:
        results = []
        for rival in rivals:
            if rival.error:
                continue
            entry = rival.scores.get((title, mode))
            if entry is None and mode.startswith('DP'):
                battle_mode = 'DB' + mode[-1]
                entry = rival.scores.get((title, battle_mode))
            if entry:
                results.append((rival.name, entry))
        return results

    def get_rival_scores(self, title: str, mode: str) -> List[Tuple[str, RivalScoreEntry]]:
        """指定譜面の全ライバルスコアを返す"""
        return self._lookup_scores(self.rivals, title, mode)

    def get_prev_rival_scores(self, title: str, mode: str) -> List[Tuple[str, RivalScoreEntry]]:
        """前回取得時の指定譜面の全ライバルスコアを返す"""
        return self._lookup_scores(self.prev_rivals, title, mode)
