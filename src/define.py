"""座標など固定のデータをここに記載
"""
from src.classes import *

# プレー中の数字の左上・右上・中央・左下・右下の明暗 → (数字, 白画素数)
judge_digits = {
    (1, 1, 0, 1, 1): ('0', 82),
    (0, 0, 1, 0, 0): ('1', 33),
    (0, 1, 1, 1, 0): ('2', 77),
    (0, 1, 1, 0, 1): ('3', 73),
    (0, 1, 0, 0, 1): ('4', 67),
    (1, 0, 1, 0, 1): ('5', 81),
    (1, 0, 1, 1, 1): ('6', 91),
    (0, 1, 1, 0, 0): ('7', 53),
    (1, 1, 1, 1, 1): ('8', 95),
    (1, 1, 1, 0, 1): ('9', 91),
}
hash_digits = [
    'a800800080002000', # 0
    '9966666666666666', # 1
    'fc01d75481017faf', # 2
    'a100d500d4002d00', # 3
    'a9fe2f80d03f29d0', # 4
    'fdfa82abd50028f8', # 5
    'f45480aa85ab7faa', # 6
    'a9d4d48181557d7d', # 7
    'a800800080002800', # 8
    'a1fed501d4bd2dc0', # 9
]

class PosIsPlay:
    _COORDS = {
        play_mode.sp_1p_l:       (596,  943),
        play_mode.sp_1p_r:       (1013, 943),
        play_mode.sp_1p_nograph: (642,  943),
        play_mode.sp_2p_l:       (834,  943),
        play_mode.sp_2p_r:       (1251, 943),
        play_mode.sp_2p_nograph: (1206, 943),
        play_mode.dp_l:          (244,  872),
        play_mode.dp_r:          (1607, 872),
        play_mode.sp_1p_l_new:       (605,  932),
        play_mode.sp_1p_r_new:       (1022, 932),
        play_mode.sp_1p_nograph_new: (573,  935),
        play_mode.sp_2p_l_new:       (826,  932),
        play_mode.sp_2p_r_new:       (1243, 932),
        play_mode.sp_2p_nograph_new: (1275, 935),
        play_mode.dp_l_new:          (249,  826),
        play_mode.dp_r_new:          (1597, 827),
    }

    @classmethod
    def get(cls, mode: play_mode):
        '''モードに対するJUDGEの文字の位置を返す。img.crop()でそのまま使えるようにtupleで返す。'''
        x, y = cls._COORDS[mode]
        return (x, y, x + 74, y + 16)

class PosPlayJudge:
    '''プレー画面における詳細判定部分の座標を返すクラス。'''
    _COORDS = {
        play_mode.sp_1p_l:       (632,  969),
        play_mode.sp_1p_r:       (1049, 969),
        play_mode.sp_1p_nograph: (678,  969),
        play_mode.sp_2p_l:       (852,  969),
        play_mode.sp_2p_r:       (1269, 969),
        play_mode.sp_2p_nograph: (1223, 969),
        play_mode.dp_l:          (262,  898),
        play_mode.dp_r:          (1643, 898),
        play_mode.sp_1p_l_new:       (640,  958),
        play_mode.sp_1p_r_new:       (1057, 958),
        play_mode.sp_1p_nograph_new: (608,  961),
        play_mode.sp_2p_l_new:       (844,  958),
        play_mode.sp_2p_r_new:       (1261, 958),
        play_mode.sp_2p_nograph_new: (1293, 961),
        play_mode.dp_l_new:          (267,  852),
        play_mode.dp_r_new:          (1632, 853),
    }

    @classmethod
    def get(cls, mode: play_mode):
        '''モードに対する判定部分の位置を返す。img.crop()でそのまま使えるようにtupleで返す。'''
        x, y = cls._COORDS[mode]
        return (x, y, x + 53, y + 91)

class PosResultJudge:
    '''Result画面における詳細判定部分の座標を返すクラス。'''
    items = ['pg', 'gr', 'gd', 'bd', 'pr', 'cb']
    @classmethod
    def get(cls, mode: result_side, item: str, idx: int):
        '''モードに対する判定部分の位置を返す。img.crop()でそのまま使えるようにtupleで返す。'''
        item_idx = cls.items.index(item)
        if mode == result_side._1p:
            if item_idx <= 4:
                x = 392 + 28*idx
                y = 788 + 28*item_idx
            else: # combo break
                x = 423 + 28*idx
                y = 981
        elif mode == result_side._2p:
            if item_idx <= 4:
                x = 1741 + 28*idx
                y = 788 + 28*item_idx
            else: # combo break
                x = 1773 + 28*idx
                y = 981
        return (x, y, x+23, y+15)

class PosOption:
    _COORDS = {
        (play_style.sp, option_arrange.off):      (727, 559),
        (play_style.sp, option_arrange.random):   (727, 599),
        (play_style.sp, option_arrange.r_random): (727, 639),
        (play_style.sp, option_arrange.s_random): (727, 679),
        (play_style.sp, option_arrange.mirror):   (727, 719),
        # 
        (play_style.sp, option_gauge.off):    (935, 559),
        (play_style.sp, option_gauge.a_easy): (898, 599),
        (play_style.sp, option_gauge.easy):   (935, 639),
        (play_style.sp, option_gauge.hard):   (935, 679),
        (play_style.sp, option_gauge.exh):    (935, 719),
        # 
        (play_style.sp, option_assist.off):        (1177, 559),
        (play_style.sp, option_assist.a_scr):      (1177, 599),
        (play_style.sp, option_assist.legacy):     (1177, 639),
        (play_style.sp, option_assist.key_assist): (1177, 679),
        (play_style.sp, option_assist.any_key):    (1177, 719),
        # dp
        (play_style.dp, option_arrange.off,      True): (757, 559),
        (play_style.dp, option_arrange.random,   True): (757, 599),
        (play_style.dp, option_arrange.r_random, True): (757, 639),
        (play_style.dp, option_arrange.s_random, True): (757, 679),
        (play_style.dp, option_arrange.mirror,   True): (757, 719),
        (play_style.dp, option_arrange.off,      False): (964, 559),
        (play_style.dp, option_arrange.random,   False): (964, 599),
        (play_style.dp, option_arrange.r_random, False): (964, 639),
        (play_style.dp, option_arrange.s_random, False): (964, 679),
        (play_style.dp, option_arrange.mirror,   False): (964, 719),
        (play_style.dp, option_arrange.sync_ran):        (964, 755),
        (play_style.dp, option_arrange.symm_ran):        (964, 786),
        # 
        (play_style.dp, option_gauge.off):         (1158, 559),
        (play_style.dp, option_gauge.a_easy):      (1121, 599),
        (play_style.dp, option_gauge.easy):        (1158, 639),
        (play_style.dp, option_gauge.hard):        (1158, 679),
        (play_style.dp, option_gauge.exh):         (1158, 719),
        # 
        (play_style.dp, option_assist.off):        (1388, 559),
        (play_style.dp, option_assist.a_scr):      (1388, 599),
        (play_style.dp, option_assist.legacy):     (1388, 639),
        (play_style.dp, option_assist.key_assist): (1388, 679),
        (play_style.dp, option_assist.any_key):    (1388, 719),
        # 
        (play_style.dp, option_flip.off):          (1588, 559),
        (play_style.dp, option_flip.flip):         (1588, 599),
    }
    @classmethod
    def get(cls, style:play_style, type, is_left:bool=None) -> tuple:
        if (is_left is not None) and (style == play_style.dp):
            return cls._COORDS[(style, type, is_left)]
        else:
            return cls._COORDS[(style, type)]

class PosOptionScreen:
    '''オプション画面に関する座標とハッシュ'''
    STYLE_AREA = (1650, 840, 1730, 900)
    STYLE_HASH = '00006c242480ffff'
    
    IS_OPTION_AREA = (221, 813, 317, 831)
    IS_OPTION_HASH = '857f6f848584e6e7'
    IS_OPTION_HASH_DP = 'fb7f89a425c4ef00'

    CHECKBOX_HRAN         = (415, 898)
    CHECKBOX_BATTLE       = (409, 872)
    CHECKBOX_ALL_SCRATCH  = (408, 852)
    CHECKBOX_REGUL_SPEED  = (207, 903)

class PosMusicSelectScreen:
    '''選曲画面に関する座標とハッシュ'''
    # 下部の操作案内のアイコンで判定する。案内はコントローラー用とキーボード用の2種類がある
    _SELECT_GUIDE_HASHES = {
        'controller': '007e7e5e5a7e7c00',
        'keyboard':   '003c3c3c3c3c3c00',
    }
    _SELECT_GUIDE_COORDS = {
        ('controller', result_side._1p): (466,  1000, 27, 27),
        ('controller', result_side._2p): (1422, 1000, 27, 27),
        ('keyboard',   result_side._1p): (28,   978,  34, 47),
        ('keyboard',   result_side._2p): (1860, 980,  34, 47),
    }

    @classmethod
    def select_guides(cls):
        '''選曲画面の判定に使う(ハッシュ, img.crop()用の範囲)を全パターン分返す。'''
        for (guide, _side), (x, y, w, h) in cls._SELECT_GUIDE_COORDS.items():
            yield cls._SELECT_GUIDE_HASHES[guide], (x, y, x + w, y + h)

    END_SELECT_AREA = (0, 0, 1920, 380)
    END_SELECT_HASH = '000018082c3fbffe'

class PosResultScreen:
    '''リザルト画面に関する座標とハッシュ'''
    IS_RESULT_L = (20, 28, 60, 58)
    IS_RESULT_R = (1860, 28, 1900, 58)
    HASH_RESULT = 'e0e0fc063c62e2c3'

    END_RESULT_HASH = 'f86060d8f8783cfc'

class PosIsPlayHash:
    '''プレー画面判定用のハッシュ'''
    HASH = '105f487f5effb700'