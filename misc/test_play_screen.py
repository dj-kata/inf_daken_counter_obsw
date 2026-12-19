"""Run: .codex-venv/bin/python -B -m unittest misc.test_play_screen"""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import imagehash
import numpy as np
from PIL import Image

from src.classes import play_mode

# Isolate play recognition from inf-notebook and Windows capture.
with patch.dict('sys.modules', {name: Mock() for name in (
    'src.infnotebook_compat', 'recog', 'resources', 'define', 'result',
)}):
    from src import screen_reader


# Binary 11x11 digits, 0 through 9. No local screenshots required.
DIGITS = """
.#########. ....###.... ##########. #########.. ....######. ########### .########## ########### .#########. .#########.
########### ....###.... ##########. ##########. ...#######. ########### ########### ########### ########### ###########
###.....### ....###.... ........### .......#### ..####.###. ###........ ###........ .......###. ###.....### ###.....###
###.....### ....###.... ........### .......#### ..###..###. #######.... ########... ......####. ###.....### ###.....###
###.....### ....###.... ....######. ...#######. .###...###. ##########. ##########. ......###.. ########### ###.....###
###.....### ....###.... .#########. ...######.. ###....###. ##########. ########### .....####.. .#########. ###########
###.....### ....###.... .########.. ....######. ##########. ........### ###.....### .....###... ########### .##########
###.....### ....###.... ###........ .......#### ##########. ........### ###.....### ....###.... ###.....### ...########
###.....### ....###.... ###........ .......#### .......###. .......#### ###.....### ...####.... ###.....### ........###
########### ....###.... ########### ##########. .......###. ##########. ########### ...###..... ########### ###########
.#########. ....###.... ########### #########.. .......###. #########.. .#########. ..####..... .#########. ##########.
""".strip().splitlines()


def digit_image(value):
    rows = [list(row.split()[int(value)]) for row in DIGITS]
    return Image.fromarray(np.array(rows) == '#').convert('RGB')


class PlayScreenTests(unittest.TestCase):
    def setUp(self):
        with patch.object(screen_reader, 'SongDatabase'):
            self.reader = screen_reader.ScreenReader()

    def test_judge_header_selects_the_matching_six_rows_mid_play(self):
        header = Image.fromarray(imagehash.hex_to_hash('105f487f5effb700').hash)
        header = header.resize((74, 16), Image.Resampling.NEAREST)
        counts = (1024, 356, 78, 9, 50, 16)
        for mode, title, (x, y) in (
            (play_mode.sp_1p_l_new,       (605, 932),  (640, 958)),
            (play_mode.sp_1p_r_new,       (1022, 932), (1057, 958)),
            (play_mode.sp_1p_nograph_new, (573, 935),  (608, 961)),
            (play_mode.sp_2p_l_new,       (826, 932),  (844, 958)),
            (play_mode.sp_2p_r_new,       (1243, 932), (1261, 958)),
            (play_mode.sp_2p_nograph_new, (1275, 935), (1293, 961)),
            (play_mode.dp_l_new,          (249, 826),  (267, 852)),
            (play_mode.dp_r_new,          (1597, 827), (1632, 853)),
            (play_mode.sp_1p_l,           (596, 943),  (632, 969)),
            (play_mode.sp_1p_r,           (1013, 943), (1049, 969)),
            (play_mode.sp_1p_nograph,     (642, 943),  (678, 969)),
            (play_mode.sp_2p_l,           (834, 943),  (852, 969)),
            (play_mode.sp_2p_r,           (1251, 943), (1269, 969)),
            (play_mode.sp_2p_nograph,     (1206, 943), (1223, 969)),
            (play_mode.dp_l,              (244, 872),  (262, 898)),
            (play_mode.dp_r,              (1607, 872), (1643, 898)),
        ):
            with self.subTest(mode=mode):
                img = Image.new('RGB', (1920, 1080))
                img.paste(header, title)
                for row, count in enumerate(counts):
                    for col, digit in enumerate(reversed(str(count))):
                        img.paste(digit_image(digit), (x + 14 * (3 - col), y + 16 * row))
                self.reader.update_screen(SimpleNamespace(original=img))
                self.assertEqual(self.reader.is_play(), mode)
                self.assertEqual(self.reader.detect_playside(), mode)
                judge = self.reader.get_judge_from_play_screen(mode)
                self.assertEqual((judge.pg, judge.gr, judge.gd, judge.bd, judge.pr, judge.cb), counts)

    def test_compression_can_reduce_zero_to_the_same_pixel_count_as_five(self):
        zero = digit_image(0)
        zero.putpixel((1, 0), (98, 98, 98))
        self.assertEqual(self.reader._read_judge_digit(np.array(zero)), '0')
        self.assertEqual(self.reader._read_judge_digit(np.array(digit_image(5))), '5')

    def test_blank_and_invalid_digits_are_distinct(self):
        digit = np.zeros((11, 11, 3), dtype=np.uint8)
        self.assertEqual(self.reader._read_judge_digit(digit), '')
        digit[:] = 255
        self.assertEqual(self.reader._read_judge_digit(digit), '?')

    def test_zero_without_judge_header_is_not_a_play_screen(self):
        img = Image.new('RGB', (1920, 1080))
        img.paste(digit_image(0), (1099, 958))
        self.reader.update_screen(SimpleNamespace(original=img))
        self.assertIsNone(self.reader.is_play())
        self.assertIsNone(self.reader.detect_playside())
