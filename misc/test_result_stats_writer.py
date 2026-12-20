"""Run: .codex-venv/bin/python -B -m unittest misc.test_result_stats_writer"""

import unittest

from PIL import Image, ImageDraw
from stream_helper_core import image_draw

from src.classes import average_release, clear_lamp, difficulty, play_style, unofficial_difficulty
from src.result_stats_writer import ResultStatsWriter
from src.songinfo import OneSongInfo


class ResultStatsWriterReleaseGraphTests(unittest.TestCase):
    def setUp(self):
        self.writer = ResultStatsWriter()
        self.release = average_release(
            [55.0, 61.0, None, 78.0],
            interval_seconds=10.0,
            key_counts_cumulative=[0, 10, 25, 25, 40],
            other_counts_cumulative=[0, 2, 5, 6, 10],
            release_sample_counts=[9, 14, 0, 13],
        )

    def test_writer_uses_the_four_installed_helpers_directly(self):
        for name in ("load_font", "truncate_text", "draw_rounded_rectangle", "draw_text_with_glow"):
            with self.subTest(name=name):
                self.assertIs(getattr(self.writer, "_" + name), getattr(image_draw, name))

    def test_converts_cumulative_counts_to_interval_counts(self):
        data = self.writer._release_graph_data(self.release)

        self.assertEqual(data["values"], [55.0, 61.0, None, 78.0])
        self.assertEqual(data["key_counts"], [10, 15, 0, 15])
        self.assertEqual(data["other_counts"], [2, 3, 1, 4])
        self.assertEqual(data["average"], self.release.total)

    def test_axis_labels_are_multiples_of_ten_only(self):
        _, _, ticks = self.writer._release_axis_range_and_ticks(
            [55.0, 61.0, 78.0], self.release.total
        )

        self.assertEqual(ticks, [60, 70, 80])
        self.assertTrue(all(tick % 10 == 0 for tick in ticks))

    def test_draws_release_average_and_stacked_bar_colors(self):
        image = Image.new("RGBA", (790, 190), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)

        self.writer._draw_release_graph(
            draw,
            0,
            0,
            790,
            190,
            self.writer._release_graph_data(self.release),
        )

        colors = set(image.get_flattened_data())
        self.assertIn((65, 225, 255, 255), colors)
        self.assertIn((255, 220, 75, 255), colors)
        self.assertIn((55, 145, 255, 230), colors)
        self.assertIn((255, 105, 75, 230), colors)

    def test_release_graph_is_drawn_automatically_when_data_exists(self):
        image = self.writer.write_statistics(
            Image.new("RGB", (1920, 1080), (0, 0, 0)),
            title="PROMISE FOR LIFE",
            level=8,
            play_style=play_style.sp,
            difficulty=difficulty.another,
            ex_score=175,
            bp=757,
            max_notes=875,
            lamp=clear_lamp.failed,
            average_release=self.release,
        )

        self.assertIn((65, 225, 255), set(image.get_flattened_data()))

    def test_release_graph_is_not_drawn_without_data(self):
        image = self.writer.write_statistics(
            Image.new("RGB", (1920, 1080), (0, 0, 0)),
            title="PROMISE FOR LIFE",
            level=8,
            play_style=play_style.sp,
            difficulty=difficulty.another,
            ex_score=175,
            bp=757,
            max_notes=875,
            lamp=clear_lamp.failed,
            average_release=None,
        )

        self.assertNotIn((65, 225, 255), set(image.get_flattened_data()))

    def test_sp11_difficulty_respects_display_setting(self):
        song = OneSongInfo(
            "Alpha", play_style.sp, difficulty.another, 11,
            sp11_clear="地力B", sp11_hard="個人差A",
        )
        self.assertEqual(
            self.writer._format_extra_level_text(
                play_style.sp, song, None, None, enable_sp11=True
            ),
            "(地力B/個人差A)",
        )
        self.assertEqual(
            self.writer._format_extra_level_text(
                play_style.sp, song, None, None, enable_sp11=False
            ),
            "",
        )
        self.assertEqual(
            self.writer._format_sp_extra_parts(
                play_style.sp, song, None, None, enable_sp11=True
            ),
            [
                ("(地力B", (182, 255, 112)),
                ("/", (235, 245, 255)),
                ("個人差A)", (255, 176, 96)),
            ],
        )


    def test_sp12_uses_history_colors_for_both_grades_and_unknown(self):
        self.assertEqual(
            self.writer._format_sp_extra_parts(
                play_style.sp, None, unofficial_difficulty.jiriki_a, "個人差A+"
            ),
            [
                ("(地力A", (158, 231, 255)),
                ("/", (235, 245, 255)),
                ("個人差A+)", (255, 134, 180)),
            ],
        )
        self.assertEqual(
            self.writer._format_sp_extra_parts(play_style.sp, None, None, "地力B"),
            [
                ("(?", (158, 231, 255)),
                ("/", (235, 245, 255)),
                ("地力B)", (255, 134, 180)),
            ],
        )
        self.assertEqual(
            self.writer._format_sp_extra_parts(play_style.sp, None, None, None), []
        )
        dp = OneSongInfo(
            "Alpha", play_style.dp, difficulty.another, 12, dp_unofficial="12.4"
        )
        self.assertEqual(
            self.writer._format_sp_extra_parts(play_style.dp, dp, "地力A", "地力B"), []
        )
        self.assertEqual(
            self.writer._format_extra_level_text(play_style.dp, dp, None, None),
            "(12.4)",
        )

    def test_sp_result_statistics_image_draws_level_11_and_12_in_color(self):
        cases = (
            (11, True, {}, ((182, 255, 112), (255, 176, 96))),
            (11, False, {}, ()),
            (12, False, {"sp12_clear": "地力A", "sp12_hard": "個人差A+"},
             ((158, 231, 255), (255, 134, 180))),
        )
        for level, enable_sp11, extra, expected in cases:
            with self.subTest(level=level, enable_sp11=enable_sp11):
                song = OneSongInfo(
                    "Alpha", play_style.sp, difficulty.another, level,
                    sp11_clear="地力A", sp11_hard="個人差A+",
                )
                image = self.writer.write_statistics(
                    Image.new("RGB", (1920, 1080), (0, 0, 0)),
                    title="Alpha", level=level, play_style=play_style.sp,
                    difficulty=difficulty.another, ex_score=1100, bp=4,
                    max_notes=700, lamp=clear_lamp.hard, songinfo=song,
                    enable_sp11_difficulty_display=enable_sp11, **extra,
                )
                colors = set(image.get_flattened_data())
                for color in expected:
                    self.assertIn(color, colors)
                for color in ((158, 231, 255), (255, 134, 180),
                              (182, 255, 112), (255, 176, 96)):
                    if color not in expected:
                        self.assertNotIn(color, colors)


if __name__ == "__main__":
    unittest.main()
