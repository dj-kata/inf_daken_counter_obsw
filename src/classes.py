from enum import Enum
from src.logger import get_logger
logger = get_logger(__name__)

from typing import List, Dict

class clear_lamp(Enum):
    """クリアランプを表すための列挙型クラス"""
    noplay = 0
    """未プレイ"""
    failed = 1
    """未クリア"""
    assist = 2
    """アシストクリア。60%のゲージや皿オートなどを使う場合はすべてこちらになる。"""
    easy   = 3
    """イージークリア"""
    clear  = 4
    """ノマゲ"""
    hard   = 5
    """ハード"""
    exh     = 6
    """エクハ"""
    fc     = 7
    """フルコンボ"""

    def __lt__(self, other):
        return self.value < other.value

    def __str__(self):
        _LAMP_NAMES = {
            0: 'NO PLAY', 1: 'FAILED', 2: 'A-CLEAR', 3: 'E-CLEAR',
            4: 'CLEAR', 5: 'H-CLEAR', 6: 'EXH-CLEAR', 7: 'F-COMBO',
        }
        return _LAMP_NAMES.get(self.value, '')

class gauge(Enum):
    '''グルーブゲージの種類を表すクラス'''
    assist = 0
    '''アシストイージー'''
    easy = 1
    '''イージー'''
    normal = 2
    '''ノマゲ'''
    hard = 3
    '''ハードゲージ'''
    exh = 4
    '''エクハ'''

    course = 10
    '''段位ゲージ'''
    erosion1 = 11
    '''侵食1'''
    erosion2 = 12
    '''侵食2'''
    erosion3 = 13
    '''侵食3'''
    erosion4 = 14
    '''侵食4'''
    erosion5 = 15
    '''侵食5'''

    def __lt__(self, other):
        return self.value < other.value

    def __str__(self):
        _LAMP_NAMES = {
            0: 'assist', 1: 'easy', 2: 'normal', 3: 'hard', 4: 'exh',
            10: 'course',
            11: 'erosion lv1', 12: 'erosion lv2', 13: 'erosion lv3',
            14: 'erosion lv4', 15: 'erosion lv5',
        }
        return _LAMP_NAMES.get(self.value, '')

class play_style(Enum):
    """SP/DPのどれであるかを表す列挙型クラス。DBxはここでは考慮しない。"""
    sp  = 0
    """シングルプレイ"""
    dp  = 1
    """ダブルプレイ"""

class result_side(Enum):
    '''1P/2Pのどちらであるかを表す列挙型クラス。リザルト画面で使う。'''
    _1p = 0
    '''1p側'''
    _2p = 1
    '''2p側'''

class difficulty(Enum):
    """難易度を表すクラス"""
    beginner    = 0
    """ビギナー譜面。SPのみ。"""
    normal      = 1
    """ノーマル譜面"""
    hyper       = 2
    """ハイパー譜面"""
    another     = 3
    """アナザー譜面"""
    leggendaria = 4
    """はか譜面"""

class Judge:
    """判定内訳を格納するクラス。Judge.from_list()でListからの初期化も可能。"""
    def __init__(self, pg:int=0, gr:int=0, gd:int=0, bd:int=0, pr:int=0, cb:int=0):
        self.pg = pg
        """ピカグレ"""
        self.gr = gr
        """黄グレ"""
        self.gd = gd
        """Good"""
        self.bd = bd
        """Bad"""
        self.pr = pr
        """Poor(見逃し+空)"""
        self.cb = cb
        """ComboBreak"""

        if self.cb < self.bd:
            self.cb = self.bp

    @property
    def score(self) -> int:
        '''スコア(自動計算)'''
        return self.pg*2 + self.gr
    
    @property
    def bp(self) -> int:
        """BP（自動計算）"""
        return self.bd + self.pr
    
    @property
    def kpr(self) -> int:
        """空プア（自動計算）"""
        return self.pr - self.cb

    @classmethod
    def from_list(cls, data: List[str]):
        """
        get_judge_from_play_screenの出力をそのまま受けるためのファクトリメソッド
        Judge.from_list(data) で呼び出せる
        """
        tmp = list(map(int, data))
        # *tmp でリストを展開してメインのコンストラクタに渡す
        return cls(*tmp)

    @property
    def score_rate(self) -> float:
        """現在の判定内訳に対するスコアレート(自動計算)"""
        notes = self.pg+self.gr+self.gd+self.bd+self.pr-self.cb
        if notes == 0:
            return 0.0
        else:
            max_score = notes*2
            cur_score = self.pg*2+self.gr
            return cur_score / max_score
        
    def reset(self):
        '''判定を初期化'''
        self.pg = 0
        self.gr = 0
        self.gd = 0
        self.pr = 0
        self.bd = 0
        self.cb = 0

    @property
    def sum(self) -> int:
        '''全判定(CB以外)の合計を返す。(自動計算)'''
        return self.pg + self.gr + self.gd + self.bd + self.pr
    
    @property
    def notes(self) -> int:
        '''判定からノーツ数(pr以外の和)を返す'''
        return self.pg + self.gr + self.gd + self.bd

    def __add__(self, other):
        return Judge(self.pg+other.pg, self.gr+other.gr, self.gd+other.gd, self.bd+other.bd, self.pr+other.pr, self.cb+other.cb)

    def __eq__(self, other):
        if not isinstance(other, Judge):
            return False
        return (self.pg == other.pg and
                self.gr == other.gr and
                self.gd == other.gd and
                self.bd == other.bd and
                self.pr == other.pr and
                self.cb == other.cb)
    
    def __hash__(self):
        return hash((self.pg, self.gr, self.gd, self.bd, self.pr, self.cb))

    def __str__(self):
        return f"PG:{self.pg}, GR:{self.gr}, GD:{self.gd}, BD:{self.bd}, PR:{self.pr}, CB:{self.cb},  score:{self.score}, bp:{self.bp},  rate:{self.score_rate*100:.1f}%"

class average_release:
    '''キー入力の平均リリース時間保存用。一定時間ごとの平均値を持つ。'''
    def __init__(
        self,
        hist:List[float | None],
        *,
        interval_seconds:float,
        key_counts_cumulative:List[int] | None=None,
        other_counts_cumulative:List[int] | None=None,
        release_sample_counts:List[int] | None=None,
    ):
        if (key_counts_cumulative is None) != (other_counts_cumulative is None):
            raise ValueError('鍵盤と皿の累積値は両方指定する必要があります')
        if key_counts_cumulative is not None:
            expected_count = len(hist) + 1
            if (
                len(key_counts_cumulative) != expected_count
                or len(other_counts_cumulative) != expected_count
            ):
                raise ValueError('累積打鍵数は区間数+1要素である必要があります')
        if release_sample_counts is not None and len(release_sample_counts) != len(hist):
            raise ValueError('リリースサンプル数は区間数と同じ要素数である必要があります')
        self.histogram = hist
        '''平均リリース時間の時系列。入力のなかった区間はNone。'''
        self.interval_seconds = interval_seconds
        '''時系列1要素が表す秒数。'''
        self.key_counts_cumulative = key_counts_cumulative
        '''曲開始を0とした区間境界ごとの累積鍵盤数。'''
        self.other_counts_cumulative = other_counts_cumulative
        '''曲開始を0とした区間境界ごとの累積皿数。'''
        self.release_sample_counts = release_sample_counts
        '''各区間の平均に使った有効リリースサンプル数。'''
        values = [value for value in hist if value is not None]
        weighted_values = []
        if release_sample_counts is not None:
            weighted_values = [
                (value, count)
                for value, count in zip(hist, release_sample_counts)
                if value is not None and count > 0
            ]
        if weighted_values:
            sample_total = sum(count for _, count in weighted_values)
            self.total = (
                sum(value * count for value, count in weighted_values) / sample_total
            )
        else:
            self.total = sum(values) / len(values) if values else 0.0
        '''トータルの平均リリース時間'''

    def __str__(self):
        return f"total:{self.total:.1f}ms"

class detect_mode(Enum):
    """検出モード用のEnum"""
    init = 0
    '''初期状態'''
    play = 1
    '''プレー画面'''
    select = 2
    '''選曲画面'''
    result = 3
    '''リザルト画面'''
    option = 4
    '''オプション画面'''

class play_mode(Enum):
    """プレー画面のレイアウト。SPのl/rはBGAの位置、DPのl/rは判定欄の位置。"""
    sp_1p_l = 0
    sp_1p_r = 1
    sp_1p_nograph = 2
    sp_2p_l = 3
    sp_2p_r = 4
    sp_2p_nograph = 5
    dp_l = 6
    dp_r = 7

    # 新フレームではJUDGEの見出しと判定内訳の位置が変わる。
    sp_1p_l_new = 8
    sp_1p_r_new = 9
    sp_1p_nograph_new = 10
    sp_2p_l_new = 11
    sp_2p_r_new = 12
    sp_2p_nograph_new = 13
    dp_l_new = 14
    dp_r_new = 15

class config_autosave_image(Enum):
    '''リザルト画像の自動保存に関する設定'''
    invalid = 0
    '''保存しない'''
    all = 1
    '''全て保存'''
    only_updates = 2
    '''更新があったもののみ'''

class config_modify_rivalarea(Enum):
    '''リザルト画像のライバル欄の編集方法に関する設定'''
    invalid = 0
    '''編集しない'''
    mosaic = 1
    '''モザイク処理する'''
    cut = 2
    '''カットする'''

class music_pack(Enum):
    """楽曲パック情報"""
    unknown = 0
    '''不明'''
    default = 1
    '''デフォ解禁'''
    bit = 2
    '''bit解禁'''
    djpoint = 3
    '''DJPoint解禁'''

    # 楽曲パックvol.X (1000番台にしておく)
    pk1  = 1001
    pk2  = 1002
    pk3  = 1003
    pk4  = 1004
    pk5  = 1005
    pk6  = 1006
    pk7  = 1007
    pk8  = 1008
    pk9  = 1009
    pk10 = 1010
    pk11 = 1011
    pk12 = 1012
    pk13 = 1013
    pk14 = 1014
    pk15 = 1015
    pk16 = 1016
    pk17 = 1017
    pk18 = 1018
    pk19 = 1019
    pk20 = 1020
    pk21 = 1021
    pk22 = 1022
    pk23 = 1023
    pk24 = 1024
    pk25 = 1025
    pk26 = 1026
    pk27 = 1027
    pk28 = 1028

    # スタートアップセレクションパック (2000-)
    st1 = 2001
    st2 = 2002
    st3 = 2003

    # pop'nセレクション (3000-)
    pm1 = 3001
    pm2 = 3002
    # pm3 = 3003

    # GITADORAセレクション (4000-)
    gd1 = 4001

    # jubeat (5000-)
    jb1 = 5001

    # SDVX (6000-)
    sv1 = 6001
    sv2 = 6002


    # Ultimate mobile (7000-)
    um1 = 7001

    # BPL (8000-)
    bpl1 = 8001
    bpl2 = 8002

    # 東方 (9000-)
    th1 = 9001

class unofficial_difficulty(Enum):
    '''非公式難易度'''
    unknown = 0
    '''難易度未定'''
    jiriki_f = 1
    '''地力F'''
    kojinsa_e = 2
    '''個人差E'''
    jiriki_e = 3
    '''地力E'''
    kojinsa_d = 4
    '''個人差D'''
    jiriki_d = 5
    '''地力D'''
    kojinsa_c = 6
    '''個人差C'''
    jiriki_c = 7
    '''地力C'''
    kojinsa_b = 8
    '''個人差B'''
    jiriki_b = 9
    '''地力B'''
    kojinsa_b_plus = 10
    '''個人差B+'''
    jiriki_b_plus = 11
    '''地力B+'''
    kojinsa_a = 12
    '''個人差A'''
    jiriki_a = 13 
    '''地力A'''
    kojinsa_a_plus = 14
    '''個人差A+'''
    jiriki_a_plus = 15
    '''地力A+'''
    kojinsa_s = 16
    '''個人差S'''
    jiriki_s = 17
    '''地力S'''
    kojinsa_s_plus = 18
    '''個人差S+'''
    jiriki_s_plus = 19
    '''地力S+'''

    def __str__(self):
        if self.value == 0:
            return '難易度不明'
        else:
            tmp = self.name
            diff = tmp.split('_')[1:]
            ret = '地力' if tmp.split('_')[0] == 'jiriki' else '個人差'
            ret += diff[0].upper()
            if len(diff) == 2:
                ret += '+'
            return ret

class option_arrange(Enum):
    '''オプション画面の譜面配置取得専用'''
    off = 0
    random = 1
    r_random = 2
    s_random = 3
    mirror = 4
    sync_ran = 5
    symm_ran = 6

    def __str__(self):
        _STRS = {
            self.off: 'OFF',
            self.random: 'RANDOM',
            self.r_random: 'R-RANDOM',
            self.s_random: 'S-RANDOM',
            self.mirror: 'MIRROR',
            self.sync_ran: 'SYNC-RAN',
            self.symm_ran: 'SYMM-RAN',
        }
        return _STRS[self]

class option_gauge(Enum):
    '''オプション画面のゲージ取得専用'''
    off = 0
    a_easy = 1
    easy = 2
    hard = 3
    exh = 4

    def convert(self):
        '''option_gauge形式をclear_lamp形式にコンバート'''
        _CONVERT = {
            self.off: clear_lamp.clear,
            self.a_easy: clear_lamp.assist,
            self.easy: clear_lamp.easy,
            self.hard: clear_lamp.hard,
            self.exh: clear_lamp.exh,
        }
        return _CONVERT[self]

    def __str__(self):
        '''文字出力用'''
        _CONVERT = {
            self.off: 'normal',
            self.a_easy: 'assist',
            self.easy: 'easy',
            self.hard: 'hard',
            self.exh:  'exh',
        }
        return _CONVERT[self]

class option_assist(Enum):
    '''オプション画面のアシストプレー機能取得専用'''
    off = 0
    a_scr = 1
    legacy = 2
    key_assist = 3
    any_key = 4

class option_flip(Enum):
    '''オプション画面のflip機能取得専用'''
    off = 0
    flip = 1
