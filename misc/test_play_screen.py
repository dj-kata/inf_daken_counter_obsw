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

    def test_clean_digits(self):
        for n in range(10):
            with self.subTest(digit=n):
                self.assertEqual(self.reader._read_judge_digit(np.array(digit_image(n))), str(n))

    def test_single_pixel_flips(self):
        unreadable = set()
        misreads = []
        correct = 0
        for n in range(10):
            original = np.array(digit_image(n))
            for y, x in np.ndindex(11, 11):
                digit = original.copy()
                digit[y, x] = 255 - digit[y, x]
                value = self.reader._read_judge_digit(digit)
                if value == str(n):
                    correct += 1
                elif value == '?':
                    unreadable.add((n, x, y))
                else:
                    misreads.append((n, x, y, value))

        # Only the central majority of 7 can drop from five white pixels to four.
        self.assertEqual(misreads, [])
        self.assertLessEqual(unreadable, {(7, 6, 4), (7, 5, 5), (7, 6, 5), (7, 5, 6), (7, 6, 6)})
        self.assertGreaterEqual(correct, 1205)

    def test_eight_is_not_misread_as_nine(self):
        for changes in range(3):
            with self.subTest(changes=changes):
                digit = digit_image(8)
                if changes >= 1:
                    digit.putpixel((1, 8), (98, 98, 98))
                if changes == 2:
                    digit.putpixel((4, 3), (101, 101, 101))
                self.assertEqual(self.reader._read_judge_digit(np.array(digit)), '8')
                self.check_layouts((8, 0, 0, 0, 0, 0), pg_image=digit)

    def test_judge_header_selects_the_matching_six_rows_at_start_and_mid_play(self):
        cases = [
            (0, 0, 0, 0, 0, 0), (1, 0, 0, 0, 0, 0),
            (1024, 356, 78, 9, 50, 16), (1234, 567, 89, 0, 6, 6),
            (999, 99, 9, 8, 7, 10), (1000, 100, 10, 8, 9, 11),
            (2586, 739, 40, 1, 55, 25), (88, 66, 99, 12, 55, 23),
        ]
        cases.extend((n * 1111, n * 111, n * 11, n, n, 2 * n) for n in range(1, 10))
        for counts in cases:
            with self.subTest(counts=counts):
                self.check_layouts(counts)

    def check_layouts(self, counts, pg_image=None):
        header = Image.fromarray(imagehash.hex_to_hash('105f487f5effb700').hash)
        header = header.resize((74, 16), Image.Resampling.NEAREST)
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
                if pg_image is not None:
                    img.paste(pg_image, (x + 42, y))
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
