"""リザルトの名前の字形と、各行の右端に重ねる画像を管理する。"""

import base64
from dataclasses import dataclass
from io import BytesIO
from typing import NamedTuple

import numpy as np
from PIL import Image, ImageOps

from src.classes import result_side


# 1920×1080基準。2Pでもパネルの中身は左右反転しない。
PANEL_X = {result_side._1p: 1340, result_side._2p: 0}
ROW_STEP = 106
ICON_SIZE = (116, 128)
LEGACY_ICON_SIZES = ((72, 88), (104, 104))
ICON_X = 461
ICON_TOP_OFFSET = -30
NAME_SIZE = (78, 20)  # 13px × 6文字


def _blue_border(image, box):
    rgb = np.asarray(image.crop(box).convert('RGB'), dtype=np.int16)
    red, green, blue = rgb.transpose(2, 0, 1)
    return ((green > 135) & (blue > 175) & (blue - red > 90)).mean() > .8


def rival_rows(image, side=None):
    """RIVAL表示中の埋まっている行だけ、貼付位置と名前マスクを返す。"""
    if image is None or image.size != (1920, 1080):
        return
    for player, x in PANEL_X.items():
        if side is not None and side != player:
            continue
        # BIT獲得通知がタブやYOUR RANKを隠すので、青い枠の下辺・右辺を見る。
        if not (_blue_border(image, (x + 45, 221, x + 535, 225))
                and _blue_border(image, (x + 556, 97, x + 560, 212))):
            continue
        for row in range(6):
            y = 269 + ROW_STEP * row
            # 空欄・モザイクではDJ LEVELのFとAAAの白文字がない。
            bar = np.asarray(image.crop((x + 103, y + 57, x + 459, y + 72)).convert('L'))
            if (bar[:, :14] > 185).sum() < 25 or (bar[:, -14:] > 185).sum() < 25:
                continue
            # スコアや順位のエフェクト、文字の輪郭の薄い部分は比較に含めない。
            left, top = x + 155, y + 18
            name = image.crop((left, top, left + NAME_SIZE[0], top + NAME_SIZE[1]))
            mask = np.asarray(name.convert('L')) > 175
            if mask.sum() >= 6:
                # 点数欄の右に置き、足元を保ったまま行の上側へ張り出す。
                yield x + ICON_X, y + ICON_TOP_OFFSET, mask
        return


def same_name(left, right):
    """圧縮ノイズを許容しつつ、末尾1文字やピリオドの違いも区別する。"""
    different = (left != right).reshape(NAME_SIZE[1], 6, 13).sum(axis=(0, 2))
    ink = (left | right).reshape(NAME_SIZE[1], 6, 13).sum(axis=(0, 2))
    return bool(np.all(different <= np.maximum(3, ink * .10)))


def icon_png(image):
    """縦横比と透過を保ち、貼付用の小さなPNGだけを設定に保存する。"""
    image = ImageOps.exif_transpose(image).convert('RGBA')
    # 透過PNGの余白でキャラクター本体が小さくならないようにする。
    bounds = image.getchannel('A').getbbox()
    if bounds:
        image = image.crop(bounds)
    icon = ImageOps.pad(image, ICON_SIZE, method=Image.Resampling.LANCZOS)
    icon.info.clear()
    buffer = BytesIO()
    icon.save(buffer, 'PNG')
    return buffer.getvalue()


@dataclass(frozen=True, eq=False)
class RivalImage:
    mask: np.ndarray
    png: bytes = b''

    def to_config(self):
        return {
            'name_mask': np.packbits(self.mask).tobytes().hex(),
            'image_png': base64.b64encode(self.png).decode('ascii'),
        }

    @classmethod
    def load_all(cls, account):
        entries = []
        for data in account.get('result_rival_images', []):
            try:
                packed = bytes.fromhex(data['name_mask'])
                mask = np.unpackbits(np.frombuffer(packed, dtype=np.uint8))
                mask = mask.reshape(NAME_SIZE[1], NAME_SIZE[0]).astype(bool)
                png = base64.b64decode(data['image_png'], validate=True)
                if png:
                    with Image.open(BytesIO(png), formats=['PNG']) as icon:
                        if icon.size not in (ICON_SIZE, *LEGACY_ICON_SIZES) or icon.mode != 'RGBA':
                            continue
                        icon.load()
                        if icon.size in LEGACY_ICON_SIZES:
                            png = icon_png(icon)
                entries.append(cls(mask, png))
            except (KeyError, TypeError, ValueError, OSError, Image.DecompressionBombError):
                # 壊れた1件があっても残りの登録は使用できるようにする。
                continue
        return entries


class Placement(NamedTuple):
    x: int
    y: int
    png: bytes


def match_rival_images(image, entries, side=None):
    if not any(entry.png for entry in entries):
        return []
    placements = []
    for x, y, mask in rival_rows(image, side):
        matches = [entry for entry in entries if same_name(mask, entry.mask)]
        if len(matches) == 1 and matches[0].png:
            placements.append(Placement(x, y, matches[0].png))
    return placements


def paste_rival_images(image, placements):
    if not placements:
        return image
    output = image.copy()
    for x, y, png in placements:
        with Image.open(BytesIO(png)) as icon:
            if output.mode == 'RGBA':
                output.alpha_composite(icon, (x, y))
            else:
                output.paste(icon, (x, y), icon)
    return output
