from .classes import *
from .funcs import *
from .logger import get_logger
logger = get_logger(__name__)
import bz2, pickle
import os
import ssl
import tempfile
import urllib.error
import urllib.request
import certifi
from typing import List, Dict
import traceback
from pathlib import Path

# dbfile = Path('src')/'songinfo.infdc'
dbfile = Path('.')/'songinfo.infdc'
songinfo_download_url = "https://github.com/dj-kata/inf_daken_counter_obsw/raw/refs/heads/main/songinfo.infdc"

class OneSongInfo:
    """1譜面分の曲情報を表すクラス"""
    def __init__(self,
                    title:str,
                    play_style:play_style,
                    difficulty:difficulty,
                    level:int,
                    notes:int=None,
                    version:int=None,
                    min_bpm:int=None,
                    max_bpm:int=None,
                    music_pack:str=None,
                    rader_notes:float=None,
                    rader_peak:float=None,
                    rader_scratch:float=None,
                    rader_soflan:float=None,
                    rader_charge:float=None,
                    rader_chord:float=None,
                    sp12_hard:unofficial_difficulty=None,
                    sp12_clear:unofficial_difficulty=None,
                    sp12_title:str=None,
                    sp11_hard:unofficial_difficulty=None,
                    sp11_clear:unofficial_difficulty=None,
                    cpi_easy:float=None,
                    cpi_clear:float=None,
                    cpi_hard:float=None,
                    cpi_exh:float=None,
                    cpi_fc:float=None,
                    katate_12:int=None,
                    katate_11:int=None,
                    sp10_clear:str=None,
                    sp9_clear:str=None,
                    bpi_ave:int=None,
                    bpi_top:int=None,
                    bpi_coef:float=None,
                    bpi_title:str=None,
                    bpim2_title:str=None,
                    dp_unofficial:str=None,
                    dp_ereter_easy:str=None,
                    dp_ereter_hard:str=None,
                    dp_ereter_exh:str=None,
                ):
        self.title          = title
        """曲名。inf-notebookから貰うものをここにつける"""
        self.play_style     = play_style
        """SP/DP"""
        self.difficulty     = difficulty
        """難易度"""
        self.level          = level
        """譜面のLevel(1-12)"""
        self.notes          = notes
        """ノーツ数"""
        self.version        = version
        """収録バージョン。INF初出はなるべくINFとしたい。(inf=99999999にする)"""
        self.music_pack     = music_pack
        """楽曲パック"""
        self.min_bpm        = min_bpm
        self.max_bpm        = max_bpm
        # ノーツレーダー
        self.rader_notes    = rader_notes
        self.rader_peak     = rader_peak
        self.rader_scratch  = rader_scratch
        self.rader_soflan   = rader_soflan
        self.rader_charge   = rader_charge
        self.rader_chord    = rader_chord
        # 非公式の難易度
        self.sp12_hard      = sp12_hard
        self.sp12_clear     = sp12_clear
        self.sp12_title     = sp12_title
        '''非公式難易度表側の曲名。表記ゆれ対策'''
        self.sp11_hard      = sp11_hard
        self.sp11_clear     = sp11_clear
        self.cpi_easy       = cpi_easy
        self.cpi_clear      = cpi_clear
        self.cpi_hard       = cpi_hard
        self.cpi_exh        = cpi_exh
        self.cpi_fc         = cpi_fc
        self.katate_12      = katate_12
        self.katate_11      = katate_11
        self.sp10_clear     = sp10_clear
        self.sp9_clear      = sp9_clear
        self.bpi_ave        = bpi_ave
        """BPI計算用 皆伝平均"""
        self.bpi_top        = bpi_top
        """BPI計算用 歴代全1"""
        self.bpi_coef       = bpi_coef
        """BPI計算用 補正係数"""
        self.bpi_title      = bpi_title
        """BPI用db上の曲名"""
        self.bpim2_title    = bpim2_title
        """BPIM2 API問い合わせ用の曲名。表記ゆれ対策"""
        self.dp_unofficial  = dp_unofficial
        """DP非公式難易度"""
        self.dp_ereter_easy = dp_ereter_easy
        self.dp_ereter_hard = dp_ereter_hard
        self.dp_ereter_exh  = dp_ereter_exh

    @property
    def chart_id(self) -> str:
        """譜面ID（自動計算）"""
        return calc_chart_id(self.title, self.play_style, self.difficulty)

    def __str__(self):
        """内部情報を表示"""
        ret = f"title:{get_title_with_chart(self.title, self.play_style, self.difficulty)}"
        if self.sp12_clear:
            ret += f", {self.sp12_clear}/{self.sp12_hard}"
        if self.bpi_ave:
            ret += f", bpi_ave:{self.bpi_ave}, bpi_top:{self.bpi_top}, bpi_coef:{self.bpi_coef}"
        ret += f", Lv:{self.level}, notes:{self.notes}, version:{self.version}"
        return ret

class SongDatabase:
    """全曲の情報を保持するクラス。検索もできる。"""
    def __init__(self):
        self.songs:Dict[str, OneSongInfo] = {}
        """曲情報(OneSongInfo)を格納するリスト.keyはchart_idとする。"""
        self.lookup_keys:Dict[tuple, str] = {}
        """軽微な表記差を吸収する検索用キーからchart_idへの索引。"""
        self.revision = 0
        if dbfile.exists():
            self.load()
        else:
            self.save()

    def _rebuild_lookup_keys(self):
        """songinfo更新前のログ表記でも現在のsonginfoを引けるように索引を作る。"""
        self.lookup_keys = {}
        for chart_id, song in self.songs.items():
            key = calc_chart_lookup_key(song.title, song.play_style, song.difficulty)
            if key and key not in self.lookup_keys:
                self.lookup_keys[key] = chart_id

    def search(self,
               title:str=None, play_style:play_style=None, difficulty:difficulty=None, chart_id:str=None,
        ) -> OneSongInfo:
        """指定されたchart_idに対応する曲情報を返す。見つからない場合はNoneを返す。"""
        key = ''
        if chart_id:
            key = chart_id
        elif title is not None and play_style is not None and difficulty is not None:
            key = calc_chart_id(title, play_style, difficulty)
        ret = self.songs.get(key, None)
        if ret is None and title is not None and play_style is not None and difficulty is not None:
            lookup_key = calc_chart_lookup_key(title, play_style, difficulty)
            fallback_chart_id = self.lookup_keys.get(lookup_key)
            if fallback_chart_id:
                ret = self.songs.get(fallback_chart_id, None)
        # logger.debug(f"title:{title}, {play_style}, {difficulty}, key:{key}, ret:{ret}")
        return ret
    
    def filter(self, title:str=None, play_style:play_style=None, difficulty:difficulty=None, level:int=None) -> List[OneSongInfo]:
        '''条件に合う曲情報を検索し、結果をリストで返す'''
        ret:List[OneSongInfo] = []
        for v in self.songs.values():
            if title and v.title != title:
                continue
            if play_style and v.play_style != play_style:
                continue
            if difficulty and v.difficulty != difficulty:
                continue
            if level and v.level and level != v.level:
                continue
            ret.append(v)
        return ret


    def add(self, songinfo:OneSongInfo):
        '''曲情報を追加'''
        self.songs[songinfo.chart_id] = songinfo
        self.revision += 1
        lookup_key = calc_chart_lookup_key(songinfo.title, songinfo.play_style, songinfo.difficulty)
        if lookup_key:
            self.lookup_keys[lookup_key] = songinfo.chart_id

    def load(self):
        """pklファイルから曲情報を読み出す"""
        previous = self.songs, self.lookup_keys
        try:
            with bz2.BZ2File(dbfile, 'rb') as f:
                self.songs = pickle.load(f)
            self._rebuild_lookup_keys()
            self.revision += 1
        except Exception:
            self.songs, self.lookup_keys = previous
            logger.exception("曲情報の読込に失敗しました")

    def save(self):
        """Replace the file only after compression and close both succeed."""
        with tempfile.NamedTemporaryFile(dir=dbfile.parent, delete=False) as stream:
            tmp = Path(stream.name)
        try:
            with bz2.BZ2File(tmp, 'wb', compresslevel=9) as f:
                pickle.dump(self.songs, f)
            os.replace(tmp, dbfile)
            self.revision += 1
        finally:
            tmp.unlink(missing_ok=True)

    def __str__(self):
        '''全データを表示'''
        ret = ''
        for v in self.songs.values():
            ret += v.__str__()+'\n'
        return ret


def _open_songinfo(url: str):
    """既定の証明書で検証できない場合だけ、同梱のCA証明書で再試行する。"""
    try:
        return urllib.request.urlopen(url, timeout=20)
    except urllib.error.URLError as exc:
        if not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
        logger.warning("曲情報DBの証明書検証に失敗。certifiで再試行します: %s", exc.reason)
        context = ssl.create_default_context(cafile=certifi.where())
        return urllib.request.urlopen(url, timeout=20, context=context)


def download_latest_songinfo(url: str = songinfo_download_url, dst: Path = dbfile) -> int:
    """最新のsonginfo.infdcをダウンロードし、検証できた場合だけ差し替える"""
    dst = Path(dst)
    tmp = dst.with_name(f"{dst.name}.download")

    try:
        with _open_songinfo(url) as response:
            with open(tmp, "wb") as f:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)

        with bz2.BZ2File(tmp, "rb", compresslevel=9) as f:
            songs = pickle.load(f)

        if not isinstance(songs, dict) or not songs:
            raise ValueError("downloaded songinfo is empty or invalid")

        os.replace(tmp, dst)
        return len(songs)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            logger.error(traceback.format_exc())


if __name__ == '__main__':
    a = OneSongInfo('AA', play_style.sp, difficulty.another, 12, 1834)
    a.disp()
    a = OneSongInfo('AA -rebuild-', play_style.sp, difficulty.another, 12, 1834)
    a.disp()
